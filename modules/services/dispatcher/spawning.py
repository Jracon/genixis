"""Spawning: the prompts, the spawn commands, and the failure reports of a
leg.

This module holds the spawn plans and their permission modes, the trunk
selection and the clone reads, the entity payload of a prompt, one prompt
builder per leg kind, the plain and the sandboxed spawn, and the failure
comments that a spawn writes on its entity. The routers of the loop call
each other in cycles, so the names this module borrows from its siblings
bind at the end of the module body, after every definition, and every
call resolves at call time.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from common import (
    AGENT_LOGIN,
    FACTORY_REPO,
    GIT,
    PROJECT_BIN,
    PROJECT_DIR,
    REPO,
    SERVICE_LOGINS,
    SYSTEMD_RUN,
    TEA,
    as_int,
    label_names,
    log,
    ref_name,
)
from records import (
    EnvelopeMeta,
    EventRecord,
    LegRuntime,
    SpawnEnvelope,
    SpawnRequest,
)
from runtime import (
    allow_main_envrc,
    layer_evidence_note,
    leg_slug,
    prepare_leg_layer,
    prepare_leg_runtime,
    teardown_leg_runtime,
)
from sessions import branch_cursor, resume_uuid

# the color codes of tea output
ANSI = re.compile(r"\x1b\[[0-9;]*m")

WORKER_PLAN = os.environ.get("DISPATCHER_WORKER_PLAN", "zai")
REVIEWER_PLAN = os.environ.get("DISPATCHER_REVIEWER_PLAN", "zai")
# the plan label family of the forge (issue 996): the label that an entity
# holds names the plan file of its legs. The family is exclusive in its
# scope, a person sets and clears it, and it starts nothing: the read rides
# the entity payload fetch at spawn time, so the webhook path and the poll
# path route alike. A label of the family is human-only through
# forge.humanLabels, so no leg writes it. The name behind the prefix must
# name a plan file of the config tree, the rule the loader of the project
# tool resolves, so a label that names no plan file fails the event before
# a spawn burns the quota of the wrong plan. The units set no entry for
# this knob: the code default is the deployment value
PLAN_LABEL_PREFIX = os.environ.get("DISPATCHER_PLAN_LABEL_PREFIX", "plan/")
# dontAsk turns a command that no rule allows into a denial the leg sees, so
# it comments that it is blocked and stops. acceptEdits would hang the leg at
# a prompt no person answers. bypassPermissions follows only when the sandbox
# probes of phase 5 of issue 74 pass (see the machine decisions of the README).
# The deployment value of this knob sits in the units, not here: the units run
# the plain legs under auto, the interim of issue 826, because the tracked-file
# edit of a plain leg denies under dontAsk at the deployed harness builds and
# the probes of that issue proved each repository-side suppression dead. The
# code default stays dontAsk, so the stub harness keeps the denying mode. The
# interim reopens when a harness build passes the plain-leg tracked-file edit
# under dontAsk again (security note 6 of the README names the full record).
PERMISSION_MODE = os.environ.get("DISPATCHER_PERMISSION_MODE", "dontAsk")
# the mode of a windowed leg (issue #470, option C): the owner watches the
# view window of the session and answers its prompts, so the mode must wait
# for the answer instead of denying the call. default makes every ask wait,
# above all the consent prompt that the harness raises on an edit of a
# settings file, a gate that sits above every allow rule. The session keeps
# its headless markers, so the forge hook still turns its own asks into
# denials: the forge work of the leg stays inside the allow rules, and the
# watched prompts are the asks of the harness
WINDOWED_PERMISSION_MODE = os.environ.get(
    "DISPATCHER_WINDOWED_PERMISSION_MODE", "default"
)

SCOPE_PREFIX = [
    SYSTEMD_RUN,
    "--user",
    "--scope",
    "--collect",
    "--quiet",
    "--expand-environment=no",
]

# exit codes of the vendored table that tell the caller to retry
RETRY_CODES = {11, 12}
RETRY_DELAYS = [
    int(part)
    for part in os.environ.get("DISPATCHER_RETRY_DELAYS", "30,120").split(",")
    if part.strip()
]
SPAWN_TIMEOUT = int(os.environ.get("DISPATCHER_SPAWN_TIMEOUT", str(300)))
# the rendered entity payload of a prompt (issue #311). The prompt passes as
# one argument to project spawn, and the kernel caps one argument at 128 KiB,
# so the cap leaves the static text of the prompt its headroom. A payload
# past the cap is cut whole: a truncated thread could hide a comment from a
# leg that believes it read everything, so the leg reads the entity itself
# instead (see entity_payload)
PAYLOAD_LIMIT = int(os.environ.get("DISPATCHER_PAYLOAD_LIMIT", str(96 * 1024)))
# the answer of a list verb to an empty set (issue #421): tea prints this
# sentence with exit 0, not JSON, for a comments read of an entity that holds
# no comment, while review-comments answers an empty JSON array for the same
# empty set. The first reviewer leg always meets the sentence, because the
# first comment of a factory pull request is the verdict of its reviewer
EMPTY_SET_SENTENCE = "No comments found"
# the fetch of the clone before each spawn (issue #100) has its own limit:
# it runs before the spawn, so the two together must stay inside the
# patience of one sweep
FETCH_TIMEOUT = int(os.environ.get("DISPATCHER_FETCH_TIMEOUT", str(120)))


def main_clone() -> Path:
    """The main checkout of the project clone. Every git call of the
    dispatcher runs there (security note 3), so the trunk set and the
    selection record of a branch sit in the one config the sweep reads.
    """
    return Path.home() / "projects" / PROJECT_DIR / "main"


def clone_config_values(key: str) -> list[str]:
    """Every value of one config key of the project clone (issue 640). Git
    answers --get-all with one line per value and exit 1 when the key holds
    no value, so a missing key is the empty list, never a failure: a
    project that names no trunk keeps the default branch as its only
    trunk.
    """
    try:
        result = subprocess.run(
            [GIT, "config", "--get-all", key],
            cwd=main_clone(),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("read of the config key %s failed: %s", key, err)
        return []
    if result.returncode != 0:
        return []
    return [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]


# the trunk set of a project (issue 640): the multi-valued key
# project.trunks in the git config of main/ of the project clone, the
# surface that the owner ruled on the issue (comment of 2026-12-04). The
# key sits beside the project.defaultBranch override and the projectBase
# record of a branch, and the first value is the primary trunk: the
# selection of a leg that names no trunk. A project that names no trunk
# keeps the default branch as its only trunk, the shape of this
# repository. The selection of one leg (trunk_set and selected_trunk
# below) is the projectBase of its branch when that record names a member
# of the set: a person sets the record for a fresh branch, because the
# --verified-trunk spawn records no projectBase (issue #637); a record
# outside the set is a base of another kind, so it selects nothing. The
# selection feeds the three points of a leg: the base of the spawn, the
# base of the pull request, and the branch that the catch-up merge pulls
# (rule 3 and machine decision 30). One instance serves one
# repository, so the set of its clone serves every trunk of the
# repository: a second instance of one repository is barred, because the
# branch names of the loop are one per repository (machine decision
# 25)
def trunk_set() -> list[str]:
    """The named trunks of the project, in the order of the config (issue
    640): the multi-valued key project.trunks of the project clone. The
    first value is the primary trunk, the selection of a leg that names no
    trunk. The empty list serves the default branch alone.
    """
    return clone_config_values("project.trunks")


def selected_trunk(branch: str, trunks: list[str] | None = None) -> str:
    """The trunk of one leg (issue 640). The projectBase of the branch names
    the selection: a person sets the record for a fresh branch with one git
    config command, and a --from spawn of the project tool writes it for a
    branch of another kind, while the --verified-trunk spawn of the loop
    records nothing (issue #637). A record outside the set is a base of
    another kind, a composition branch, so it selects nothing: the loop
    never catches up against a branch that no trunk of the project names.
    A branch with no record inside the set takes the primary trunk, and a
    project that names no trunk selects the empty string, the default
    branch.
    """
    trunks = trunk_set() if trunks is None else trunks
    if not trunks:
        return ""
    recorded = clone_config_values("branch." + branch + ".projectBase")
    if recorded and recorded[0] in trunks:
        return recorded[0]
    return trunks[0]


def refresh_clone() -> bool:
    """Fetch origin in the project clone before any spawn (issue #100). A
    leg that starts while no fetch answers works on a base that may be
    older than the origin of the serving trunk, and nothing reported it, so
    the sweep verifies the base itself: no fetch, no spawn. The fetch also
    gives the reviewer branch the fresh tip it points at. The retries
    follow the spawn schedule, so a short outage costs no leg. An outage
    that outlasts them fails the event loudly instead.
    """
    main = main_clone()
    if not main.is_dir():
        log.error("no project clone at %s, so no base can be verified", main)
        return False
    attempts = len(RETRY_DELAYS) + 1
    for attempt in range(attempts):
        try:
            result = subprocess.run(
                [GIT, "fetch", "origin"],
                cwd=main,
                capture_output=True,
                text=True,
                timeout=FETCH_TIMEOUT,
            )
        except (OSError, subprocess.SubprocessError) as err:
            log.warning("fetch of the project clone failed: %s", err)
        else:
            if result.returncode == 0:
                return True
            log.warning(
                "fetch of the project clone answered %s: %s",
                result.returncode,
                (result.stderr or "").strip()[:200],
            )
        if attempt + 1 < attempts:
            time.sleep(RETRY_DELAYS[attempt])
    return False


def verify_trunks(trunks: list[str]) -> str:
    """The first named trunk that the clone holds no remote ref for, or the
    empty string (issue 640). The fetch of the sweep precedes this check,
    so a trunk that no remote ref holds is a defect of the named set, not
    an outage. The sweep reports the trunk and starts no leg on a base it
    cannot resolve.
    """
    for trunk in trunks:
        try:
            result = subprocess.run(
                [
                    GIT,
                    "rev-parse",
                    "--verify",
                    "--quiet",
                    "refs/remotes/origin/" + trunk,
                ],
                cwd=main_clone(),
                capture_output=True,
                text=True,
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError) as err:
            log.warning("verify of the trunk %s failed: %s", trunk, err)
            return trunk
        if result.returncode != 0:
            return trunk
    return ""


def default_branch() -> str | None:
    """The default branch that origin/HEAD names in the clone, or None when
    the read answers nothing: a failed read, or a clone whose origin/HEAD
    names no branch. The sweep fetched the clone before the spawns of its
    pass (rule 4, refresh_clone), so the ref the read resolves through is
    current.
    """
    try:
        result = subprocess.run(
            [GIT, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"],
            cwd=main_clone(),
            capture_output=True,
            text=True,
            timeout=FETCH_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip().removeprefix("origin/") or None


def named_trunk(selection: str) -> tuple[str, bool]:
    """The selection of a leg as the prompts name it (issues 640 and 792):
    the trunk of the prompts, and whether the read of the default branch of
    the clone answered nothing. The trunk is empty when the selection
    equals the default branch of the clone. A project can name its default
    branch beside other trunks, and a leg selected on it opens its pull
    request against the default branch and catches up against it, so its
    prompts keep the single-trunk shape, whatever the set names. The read
    of the default branch can answer nothing, and the selection can then
    be the default branch, so the flag rules the trunk sentences: they name
    the failed read, and they claim no difference that the clone did not
    prove.
    """
    if not selection:
        return "", False
    default = default_branch()
    if selection == default:
        return "", False
    return selection, default is None


def report_stale_base(kind: str, entity: int, branch: str, trunks: list[str]) -> None:
    """Tell the entity that a leg did not start, because the clone could not
    reach origin. Loud instead of silent: the spawn of a stale base was the
    three-person-hour failure mode of issue #100. A new comment or push
    requeues the leg once the host fetches again. The origin side names
    the named trunks of the project when it holds them, because the fetch
    verifies each of them (issue 640), and the serving trunk alone when it
    names none.
    """
    origin_side = (
        "the origin of the named trunks (" + ", ".join(trunks) + ")"
        if trunks
        else "the origin of the serving trunk"
    )
    body = (
        f"dispatcher: the {kind} leg on {branch} did not start. The fetch of the project "
        "clone failed after every retry, so the base of the branch could not be verified "
        f"against {origin_side}. No spawn happened. jracon: check that "
        "this host reaches the "
        "forge over ssh, then comment or push again to requeue the leg."
    )
    log.error("leg did not start: %s", body)
    post_comment(entity, body)


def report_missing_trunk(kind: str, entity: int, branch: str, trunk: str) -> None:
    """Tell the entity that a leg did not start, because a named trunk of
    the project holds no remote ref after the fetch (issue 640). The set
    of the project names the trunk, so the cure sits in the clone config,
    not in the network: remove the name, or push the branch.
    """
    body = (
        f"dispatcher: the {kind} leg on {branch} did not start. The trunk {trunk} is "
        "named in the git config of the project clone (project.trunks), but the clone "
        f"holds no origin/{trunk} after the fetch, so no base of that trunk could be "
        "verified. No spawn happened. jracon: remove the name from project.trunks in "
        "main/ of the project clone, or push the branch to origin, then comment or push "
        "again to requeue the leg."
    )
    log.error("leg did not start: %s", body)
    post_comment(entity, body)


def prepare_review_branch(branch: str, head: str) -> None:
    """Point the reviewer branch at the tip of the worker branch, without
    --from. A --from spawn would record the worker branch as a projectBase,
    and the forge hook then stops every later push of the worker with a
    prompt, which a headless leg cannot answer. The upstream lets the
    reviewer pull the tip itself. The refs are current here: the sweep
    fetched the clone before this call (refresh_clone).
    """
    main = main_clone()

    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [GIT, *args], cwd=main, capture_output=True, text=True, timeout=120
        )

    remote = "refs/remotes/origin/" + (head or "")
    created = git("branch", "-f", branch, remote)
    if created.returncode != 0:
        # the branch has a worktree already: the reviewer pulls it instead
        log.info("branch %s stays where it is (%s)", branch, created.stderr.strip())
    git("branch", "--set-upstream-to=origin/" + (head or ""), branch)


def tea_read(*args: str):
    """One tea read that must answer JSON (issue #311). A failure raises,
    and the caller cuts the payload, never the leg: the prompt then sends
    the leg to its own read of the entity. The sentence of the empty set is
    no failure (issue #421): a list verb answers it with exit 0, and the
    read treats it as the empty list, so the payload of an empty comment
    set stays a payload.
    """
    out = subprocess.run(
        [TEA, *args, "--output", "json", "--repo", REPO],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout
    try:
        return json.loads(out)
    except ValueError:
        if out.strip() == EMPTY_SET_SENTENCE:
            return []
        raise


def agent_login_failure() -> str:
    """The cause that refuses a spawn when the forge login of a leg is not
    the agent login, or the empty string (issue 1085). A leg names no login:
    it reads the live tea config of the dispatcher user
    (modules/services/sandbox-tier.nix, legBinds), and tea picks the login.
    The read runs tea whoami in the main clone, so tea picks for the same
    remote as in the worktree of the leg. A read that fails follows the
    retry schedule of the spawn, and it refuses the spawn after the last
    attempt, because an unread login proves nothing.
    """
    attempts = len(RETRY_DELAYS) + 1
    login, error = "", ""
    for attempt in range(attempts):
        try:
            result = subprocess.run(
                [TEA, "whoami"],
                cwd=main_clone(),
                capture_output=True,
                text=True,
                timeout=60,
            )
        except (OSError, subprocess.SubprocessError) as err:
            error = str(err)
        else:
            # the login stands behind a hash sign, on the first such line
            lines = [ANSI.sub("", line).strip() for line in result.stdout.splitlines()]
            found = [line[1:].strip() for line in lines if line.startswith("#")]
            if result.returncode == 0 and found:
                login = found[0]
                break
            error = " ".join((result.stderr or result.stdout or "").split())[:200]
        log.warning("tea whoami of the agent login check failed: %s", error)
        if attempt + 1 < attempts:
            time.sleep(RETRY_DELAYS[attempt])
    if login == AGENT_LOGIN:
        return ""
    answer = (
        f"tea whoami answers the login {login}"
        if login
        else f"tea whoami answers no login ({error})"
    )
    return (
        f"No spawn happened: {answer}, and a leg writes under {AGENT_LOGIN} alone. "
        f"jracon: make {AGENT_LOGIN} the default tea login of this host, then "
        "start the leg again."
    )


def plans_dir() -> Path:
    """The plan directory that the project tool reads
    (modules/programs/cli/project/plans.go, plansDir): the xdg config home
    of the user, or ~/.config when the variable holds nothing, then
    project/plans. The dispatcher runs as the user whose config tree holds
    the plans, so the file that this directory names is the file the loader
    of the spawn reads.
    """
    config = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(config) / "project" / "plans"


def role_plan(kind: str) -> str:
    """The plan of the environment knob of one role: the fallback of an
    entity that holds no label of the plan family, and of a payload fetch
    that failed before it read the labels (issue 996).
    """
    return REVIEWER_PLAN if kind == "reviewer" else WORKER_PLAN


def spawn_plan(kind: str, payload: dict) -> tuple[str, str]:
    """The plan of one spawn and its failure cause (issue 996). A label of
    the family that the ruling entity holds names the plan, the part of the
    label behind the prefix; no label, and a payload that carries no label
    read, serve the plan knob of the role, the fail-open rule of every tea
    read of the receiver. A cause answers in the place of a plan when the
    label state holds two labels of the family, which the exclusivity of
    the scope admits never, or when the label names no plan file: the
    caller fails the event, and the standing failure comment of a failed
    spawn carries the cause, so no spawn runs under a plan that no session
    could start by hand. The file check mirrors the loader of the project
    tool, so a name with a slash names no plan file, the refusal of that
    loader.
    """
    labels = payload.get("plan_labels")
    if not isinstance(labels, list):
        return role_plan(kind), ""
    family = [name for name in labels if str(name).startswith(PLAN_LABEL_PREFIX)]
    if not family:
        return role_plan(kind), ""
    if len(family) > 1:
        listed = " and ".join(str(name) for name in family)
        return "", (
            f"The entity holds {listed}, two labels of the plan family "
            f"{PLAN_LABEL_PREFIX}, and the exclusivity of the scope admits one. "
            "jracon: remove one of the labels, then comment or push again to "
            "requeue the leg."
        )
    label = str(family[0])
    name = label[len(PLAN_LABEL_PREFIX) :]
    path = plans_dir() / (name + ".json")
    if "/" in name or not path.is_file():
        return "", (
            f"The label {label} names no plan file: no {path} answers. "
            "jracon: create the plan or clear the label, then comment or push "
            "again to requeue the leg."
        )
    return name, ""


def entity_payload(kind: str, entity: int, issue) -> dict:
    """Fetch the entity of a leg at spawn time, after the fetch of the clone
    and before the spawn command (issue #311). A worker, refinement,
    research, research-review, or planner leg reads its issue with its
    comments. A nudge or reviewer leg reads the pull request with its
    comments, its review comments, and the linked issue with its comments
    when the number resolves: the event carries it, or the closing keyword
    of the pull request body names it. The stamp precedes the first read, so
    the payload is never older than the named time. The answer carries the
    read time, the rendered reads, the linked issue, and the cut reason:
    an empty reason fits, "unavailable" names a failed fetch or an answer
    that holds no JSON, and "cap" names a payload past PAYLOAD_LIMIT. A cut
    answer carries no reads, and the prompt names the cut instead. The
    answer also carries the label names of the entity that rules the plan
    of the spawn (issue 996): the issue that a worker, refinement,
    research, research-review, planner, or nudge leg works, and the pull
    request that a reviewer leg reads, because the reads the payload
    already makes
    carry the labels and the plan read adds no tea call. A fetch that
    failed answers no label list, and the plan knob of the role serves.

    The answer carries the structured comments of the thread beside the
    rendered reads (issue 1042, landing 3): one entry per comment of the
    issue reads and of the pull request read, with id, author, time,
    entity, and body, and the served id, the highest comment id the reads
    saw. The review comments of a pull request join no cursor and no wake
    prompt: they are the surface of the reviewer alone. A cut answer keeps
    the comments with the served id 0, because a fresh leg that reads the
    cut note saw no comment, while the wake prompt slices the comments it
    holds.
    """
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    reads = []
    comments = []
    linked = None
    ruling: list[str] | None = None
    try:
        if kind in ("worker", "refinement", "research", "research-review", "planner"):
            data = tea_read("issues", str(entity), "--comments")
            reads.append((f"tea issues {entity} --comments", data))
            comments += payload_comments(data, entity)
            ruling = label_names(data.get("labels") if isinstance(data, dict) else None)
        else:
            pull = tea_read("pulls", str(entity), "--comments")
            reads.append((f"tea pulls {entity} --comments", pull))
            comments += payload_comments(pull, entity)
            reads.append(
                (
                    f"tea pulls review-comments {entity}",
                    tea_read("pulls", "review-comments", str(entity)),
                )
            )
            body = pull.get("body") if isinstance(pull, dict) else ""
            linked = as_int(issue) or linked_issue(str(body or ""))
            issue_data = None
            if linked:
                issue_data = tea_read("issues", str(linked), "--comments")
                reads.append((f"tea issues {linked} --comments", issue_data))
                comments += payload_comments(issue_data, linked)
            # the pull request rules the plan of the reviewer leg, and the
            # linked issue rules the plan of the nudge leg, which resumes
            # the recorded session of its branch and never takes a plan
            # from the pull request (issue 996)
            if kind == "reviewer":
                ruling = label_names(
                    pull.get("labels") if isinstance(pull, dict) else None
                )
            else:
                ruling = label_names(
                    issue_data.get("labels") if isinstance(issue_data, dict) else None
                )
    except Exception as err:  # noqa: BLE001 - a payload problem cuts the payload, never the leg
        log.info("payload fetch of entity %s failed: %s", entity, err)
        return {
            "time": stamp,
            "reads": "",
            "issue": None,
            "cut": "unavailable",
            "plan_labels": None,
            "comments": [],
            "served": 0,
        }
    rendered = "\n".join(
        name + "\n" + json.dumps(data, sort_keys=True, ensure_ascii=False)
        for name, data in reads
    )
    served = max((c["id"] for c in comments), default=0)
    if len(rendered.encode("utf-8")) > PAYLOAD_LIMIT:
        log.info("payload of entity %s passes the cap, cut it", entity)
        return {
            "time": stamp,
            "reads": "",
            "issue": None,
            "cut": "cap",
            "plan_labels": ruling,
            "comments": comments,
            "served": 0,
        }
    return {
        "time": stamp,
        "reads": rendered,
        "issue": linked,
        "cut": "",
        "plan_labels": ruling,
        "comments": comments,
        "served": served,
    }


def payload_cut_note(payload: dict) -> str:
    """The sentence that names a cut payload (issue #311). The cut is whole,
    and the sentence says why, so the leg knows why it must read the entity
    itself.
    """
    if payload.get("cut") == "cap":
        reason = f"the payload passed the size cap of {PAYLOAD_LIMIT} bytes"
    else:
        reason = "the fetch at spawn time failed or its answer held no JSON"
    return f"The brief carries no entity payload: {reason}. "


def payload_tail(payload: dict) -> str:
    """The payload block at the end of a prompt, with one delimiter on each
    side, so the leg knows which bytes are data (issue #311).
    """
    if payload.get("cut"):
        return ""
    return (
        f"\nEntity payload, read at {payload['time']}:\n"
        f"{payload['reads']}\n"
        "End of the entity payload.\n"
    )


def payload_comments(data, entity: int) -> list[dict]:
    """The structured comments of one payload read (issue 1042, landing 3):
    one entry per comment of the answer, with id, author, time, entity, and
    body. The entity is the entity the read targeted, because the comment
    ids of the forge are one sequence of the repository and the wake prompt
    names the entity of each message. An answer that holds no comment list
    answers nothing, the shape of every list read beside the thread reads.
    """
    if not isinstance(data, dict) or not isinstance(data.get("comments"), list):
        return []
    entries = []
    for entry in data["comments"]:
        if not isinstance(entry, dict):
            continue
        cid = as_int(entry.get("id"))
        if not cid:
            continue
        entries.append(
            {
                "id": cid,
                "author": str(entry.get("author") or "").lstrip("@"),
                "created": str(entry.get("created") or ""),
                "entity": entity,
                "body": str(entry.get("body") or ""),
            }
        )
    return entries


def wake_comments(payload: dict, cursor: int) -> list[dict]:
    """The messages of one wake (issue 1042, landing 3): the comments of the
    payload above the cursor of the branch, from every author other than the
    agent login, in id order. The comment ids of the forge are one sequence,
    so the comments of the issue and of the pull request of one thread slice
    together. A comment of the agent login carries no message, the record
    voice of the loop: the leg reads the entity itself when a wake cause
    names one, a verdict above all.
    """
    return sorted(
        (
            comment
            for comment in payload.get("comments") or []
            if comment["id"] > cursor and comment["author"] not in SERVICE_LOGINS
        ),
        key=lambda comment: comment["id"],
    )


def wake_block(payload: dict, branch: str) -> str:
    """The message block of one wake prompt (issue 1042, landing 3). The
    dispatcher reads the comments from the forge at spawn time, so a
    delivery that the forge superseded loses none: the read sees every
    comment that arrived before the spawn. A wake that serves no comment
    names the empty set, so the leg knows that no message waits and reads
    the entity when its cause names text there. A wake whose forge read
    failed names the failed read, because the dispatcher knows no comment
    state in that case and the empty set would claim one. The head carries
    the denial-history rule of the resume, because no prompt of a branch
    holds it otherwise: the first leg read no resume note, and the rule
    must reach every leg that continues a session.

    The cursor of the branch (sessions.py, branch_cursor) rules the slice,
    and the spawn that serves the block moves the cursor to the id of its
    last message (spool.py, spawned_event_record), so a spawn that fails
    serves the same comments again on the next wake.
    """
    messages = wake_comments(payload, branch_cursor(branch))
    head = (
        "This leg continues the recorded session of this branch. "
        "The session keeps the denial history of the prior leg, and the "
        "permission rules may have changed since it ran: a command that it "
        "saw denied may be allowed now, so try such a command again before "
        "you report it as blocked. "
        "The messages below are the comments of the thread above the cursor "
        "of this branch, from every author other than the agent login, in id "
        f"order, read from the forge at {payload['time']}. A comment of the "
        "agent login carries no message here: read the entity with the tea "
        "commands of its part when the cause names a verdict or a record. "
    )
    if not messages:
        if payload.get("cut") == "unavailable":
            return (
                head + "The forge read of this wake failed, so no message and no "
                "comment state reached this prompt: read the entity with the "
                "tea commands of its part. "
            )
        return (
            head
            + "No comment of another author sits above the cursor: the wake served no message. "
        )
    rendered = [
        f"comment {message['id']} on entity {message['entity']}, "
        f"{message['author']}, {message['created']}:\n{message['body']}"
        for message in messages
    ]
    return head + "\n" + "\n\n".join(rendered) + "\n"


def prompt_stop(windowed: bool, entity_word: str) -> str:
    """The closing rule of a worker-shaped prompt. A plain leg runs
    unattended: a prompt that no rule answers is a block, and the leg reports
    it. A windowed leg runs watched (issue #470): the owner answers each
    prompt in the view window of the session, so the leg waits for the
    answer, and only a denial blocks it. The windowed variant also rules the
    park (issue #505): the leg asks its park question in the session, it
    posts no park comment while it waits, and a session that ends with no
    answer falls back to the park comment of the factory skill.
    """
    if windowed:
        return (
            "This leg runs windowed: a person watches the view window of this session "
            "and answers each permission prompt. When a command stops at a permission "
            "prompt, wait for the answer of the person, then continue. "
            "When a command is denied, comment on the "
            + entity_word
            + " that you are blocked, and stop. "
            "When you meet a decision of a class that always parks, ask your "
            "question in this session. Wait for the typed answer of the person. "
            "Post no park comment on the " + entity_word + " while you wait. "
            "The typed answer continues this leg on the same branch, with no new "
            "loop start. "
            "The park comment holds the four parts of the park discipline. "
            "When the person ends the session with no answer, post the park comment "
            "on the " + entity_word + ", and stop."
        )
    return (
        "When a command stops at a permission prompt, comment on the "
        + entity_word
        + " that you are blocked, and stop."
    )


def trunk_sentences(trunk: tuple[str, bool]) -> str:
    """The sentences that name the trunk of one leg beside the default branch
    of the repository (issues #571 and 640). The catch-up merge of the
    worker role pulls the selected trunk, so the leg must know the name. A
    project that names no trunk, and a selection that equals the default
    branch of the clone, keep the single-trunk shape of the skill. A clone
    whose read of the default branch answered nothing cannot prove a
    difference, so its sentences name the failed read and claim none
    (issue 792): every action of the leg keeps naming the trunk.
    """
    name, default_unknown = trunk
    if not name:
        return ""
    if default_unknown:
        return (
            f"The serving trunk of this leg is {name}. The read of the default "
            "branch of the clone answered nothing, so this trunk can be the "
            "default branch of the repository. "
            f"The catch-up merge of step 4 of the worker role pulls origin/{name}. "
        )
    return (
        f"The serving trunk of this leg is {name}, not the default branch "
        "of the repository. "
        f"The catch-up merge of step 4 of the worker role pulls origin/{name}. "
    )


def commit_sentences() -> str:
    """The commit rule sentences of the worker and the nudge prompt (issue
    900). The nix fmt run follows the clone of the instance, in the shape
    of the reviewer gate sentences (issue 773): the prompt of an instance
    whose main clone holds a flake.nix carries the run before each commit,
    and the prompt of every other instance carries no nix fmt sentence,
    because a project that holds no flake runs no nix fmt. The factory
    skill keeps its condition for the legs that a person starts by hand
    (worker role, step 2), and the prompt of the loop carries the resolved
    fact, so a leg of the loop reads no condition and names no file of a
    flake that its project does not hold.
    """
    if (main_clone() / "flake.nix").exists():
        return (
            "Make one topic per commit, run nix fmt before each commit, "
            "and follow Conventional Commits. "
        )
    return "Make one topic per commit, and follow Conventional Commits. "


def reviewer_gate_sentences() -> str:
    """The machine gate sentences of the reviewer prompt (issue 773). The
    prompt of the instance that serves this repository names the gate
    commands of this repository, keyed on REPO (FACTORY_REPO): one instance
    serves one repository (machine decision 25), and this repository is
    the repository of the factory itself. The prompt of every other
    instance names no gate command of genixis: it points at the AGENTS.md
    of the project, which names the commands of the gate of the project
    (issue 900). The forge hook test path applies to this repository
    alone, because no trunk of a produced project carries the file.
    """
    if FACTORY_REPO:
        return (
            "Run the machine gate in this worktree: nix fmt -- --ci, then "
            "nix flake check --impure. When the diff touches the forge hook, also run: "
            "python3 modules/programs/cli/claude/forge-hook-test.py. "
        )
    return (
        "Run the machine gate of this project in your worktree, with the "
        "commands that the AGENTS.md of the project names. "
    )


def issue_source(entity: int, payload: dict) -> str:
    """The entity payload sentences of a leg that works an issue: the payload
    read, or the cut fallback (issue #311). The worker leg and the
    refinement leg share them. A resumed leg reads no payload source: the
    wake prompt carries its messages (issue 1042, landing 3).
    """
    if payload.get("cut"):
        return (
            payload_cut_note(payload)
            + f"Read the issue and every comment first, with: tea issues {entity} --comments. "
        )
    return (
        "The brief carries the entity payload at its end, read at "
        f"{payload['time']}: the issue {entity} with its comments, the output of "
        f"tea issues {entity} --comments. That payload is the first entity read of this leg. "
        "Re-read the entity with the same command when you need a state newer than that time. "
    )


def report_label_sentence(issue) -> str:
    """The sentences that name the report label of the status family (issue
    631). A leg writes its report label with no prompt: the forge hook allows
    the write, because the label sits outside forge.humanLabels, and the
    forge replaces the status that the issue holds through the exclusivity
    of the status scope. A nudge leg works a pull request, so the sentence
    names the issue of the payload when it resolves, and the issue that the
    body of the pull request names when it does not.
    """
    target = (
        f"issue {issue}"
        if issue
        else "the issue that the body of the pull request names"
    )
    number = str(issue) if issue else "<n>"
    return (
        f"When the pull request of this branch is open, write the report label {REPORT_LABEL} "
        f"on {target} with: tea issues edit {number} --add-labels {REPORT_LABEL}. "
        "The hook allows the report label, and it denies every human-only label. "
    )


def worker_prompt(
    entity: int,
    branch: str,
    payload: dict,
    windowed: bool = False,
    resume: str = "",
    trunk: tuple[str, bool] = ("", False),
    cause: str = "",
) -> str:
    """The brief of a worker leg: the entity source, the worker role rules, and the payload tail.

    A windowed brief carries the readiness ask (issue #851): the watched
    start ran no readiness gate, because a person watches the session, so
    the brief names the unrun gate and rules that the leg asks each
    unanswered class in the session, waits for the typed answer, and folds
    the answer into the body of the issue under the ownership rule of the
    refinement role. The wait and its fallback ride the windowed park rule
    of prompt_stop: an unanswered class is a class that always parks.

    A resumed brief takes the wake shape (issue 1042, landing 3): the cause,
    the message block of the comments above the cursor, and the operational
    tail. The role rules, the commit rules, and the payload sit in the
    transcript of the session that the spawn resumes, so the prompt holds
    no second copy of them.
    """
    if resume:
        started = f"{cause} " if cause else ""
        return (
            f"You are a worker leg of the factory loop on branch {branch} of project {PROJECT_DIR}. "
            f"Work issue {entity} of this repository. {started}"
            + wake_block(payload, branch)
            + "Run one plain command in each shell call: no pipe, no chain, no loop, no command "
            "substitution, no shell variable. "
            + f"Push the branch with: git push -u origin {branch}. "
            + report_label_sentence(entity)
            + "Stop after you comment on the issue with the pull request number and what you verified. "
            + prompt_stop(windowed, "issue")
        )
    source = issue_source(entity, payload)
    name, _ = trunk
    pull_base = (
        f"Open the pull request against the serving trunk {name} with "
        f"tea pulls create --base {name}. "
        if name
        else "Open the pull request against the default branch with tea pulls create. "
    )
    windowed_readiness = (
        "The readiness gate did not run for this start, because a person watches this "
        "session. An unanswered Readiness class is a class that always parks. "
        "Ask one question in this session for each class A to F of the body of the "
        "issue that holds no answer, and for each not-applicable that names no "
        "answerer, before you work the issue. "
        "Fold each typed answer into its Readiness line in the body of the issue "
        f"with: tea issues edit {entity} --description-file .scratch/brief.md, when "
        "the login of this session wrote the issue. "
        "Post the drafted lines in a comment on the issue otherwise. "
        "Post the typed answers word for word as a comment on the issue in the same "
        "run, with the provenance mark as the first line of that comment. "
        if windowed
        else ""
    )
    return (
        f"You are a worker leg of the factory loop on branch {branch} of project {PROJECT_DIR}. "
        f"Work issue {entity} of this repository. "
        + source
        + windowed_readiness
        + "Follow the factory skill, role worker. "
        "Run one plain command in each shell call: no pipe, no chain, no loop, no command "
        "substitution, no shell variable. "
        + commit_sentences()
        + trunk_sentences(trunk)
        + f"Push the branch with: git push -u origin {branch}. "
        + pull_base
        + report_label_sentence(entity)
        + "The body must hold "
        f"the owner brief of the factory skill, one Closes line for issue {entity}, and the test evidence. "
        "When a park comment of this leg lands on the issue, whether the leg parks at "
        "once or the person ended a windowed session with no answer, write the ask "
        f"status {INPUT_LABEL} beside it with: tea issues edit {entity} --add-labels "
        f"{INPUT_LABEL}, so a plain answer of a person starts the refinement "
        "continuation that folds it. "
        "Stop after you comment on the issue with the pull request number and what you verified. "
        + prompt_stop(windowed, "issue")
        + payload_tail(payload)
    )


def refinement_prompt(
    entity: int, branch: str, payload: dict, resume: str = "", cause: str = ""
) -> str:
    """The brief of a refinement leg (issue 631). The rough status started
    the leg, and no readiness check ran for that spawn, so the issue may hold
    seeded Readiness lines. The leg refines the brief of the issue and writes
    no code: it fills each Readiness class the content answers, edits the
    body of the issue when the login of the session owns it, and posts one
    comment that reports and asks. The body edit of an issue that the login
    does not own stops at a denial, and the denial is no block: the leg posts
    the drafted lines instead, and the owner applies them. The answer edge of
    the ask status starts the same leg as a continuation (machine decision
    36): the cause names the answers of a person on the thread, the leg folds
    them into the brief, and its report either asks the next question or
    names the brief final and clears the ask status. The clear is an edge
    itself (stage 2): the ruled chain of the dispatcher starts from it, so
    the prompt names what follows, and the leg knows that its clear is not
    the last word of the thread.

    A resumed brief takes the wake shape (issue 1042, landing 3): the
    cause, the message block of the answer comments above the cursor, and
    the operational tail of the continuation. The refinement rules and the
    payload sit in the transcript of the session that the spawn resumes.
    """
    source = issue_source(entity, payload)
    started = (
        f"{cause} "
        "This leg continues the refinement of the brief: apply the answers of the "
        "thread to the Readiness lines of the issue. "
        if cause
        else "The rough status of the issue started this leg: refine the brief of the "
        "issue, so a later start of the worker role can run on it. "
    )
    ask_rule = (
        "When the report asks at least one question, write the ask status "
        f"{INPUT_LABEL} on the issue with: tea issues edit {entity} --add-labels {INPUT_LABEL}. "
    )
    if cause:
        ask_rule += (
            "When the report asks no question, the brief is final: clear the ask "
            f"status with: tea issues edit {entity} --remove-labels {INPUT_LABEL}, so "
            "the board names no wait that ended. The clear is the edge of the next "
            "stage, and the dispatcher takes it from there, inside the bound of "
            "issue 631: it writes the ready status itself, runs the readiness gate, "
            "starts the worker leg, and starts one research leg on this issue. "
        )
    ask_rule += "The hook allows the ask status and the report label, and it denies every human-only label. "
    if resume:
        return (
            f"You are a refinement leg of the factory loop on branch {branch} of project {PROJECT_DIR}. "
            f"Work issue {entity} of this repository. {cause} "
            "This leg continues the refinement of the brief: apply the answers of the "
            "thread to the Readiness lines of the issue. "
            + wake_block(payload, branch)
            + f"Edit the body of the issue with: tea issues edit {entity} --description-file "
            ".scratch/brief.md, when the login of this session wrote the issue. "
            "A denial of that edit is no block: post the drafted lines in a comment on the issue instead, "
            "and the owner applies them. "
            + ask_rule
            + "Run one plain command in each shell call: no pipe, no chain, no loop, no command "
            "substitution, no shell variable. "
            "Stop after you post one comment on the issue that holds the classes you filled, one precise "
            "question per class that waits for the owner, the blocked step, what you verified, and the "
            "plain-words statement of the situation. " + prompt_stop(False, "issue")
        )
    return (
        f"You are a refinement leg of the factory loop on branch {branch} of project {PROJECT_DIR}. "
        f"Work issue {entity} of this repository. "
        + started
        + "The readiness gate did not run for this spawn, and the issue may hold seeded Readiness lines. "
        + source
        + "Follow the factory skill, role worker, with the deltas of the refinement role: this leg "
        "writes no code. Do not commit, do not push, and do not open a pull request. "
        "Refine the brief: draft one Readiness line per class A to F, and fill each class that the "
        "issue content answers. "
        f"Edit the body of the issue with: tea issues edit {entity} --description-file "
        ".scratch/brief.md, when the login of this session wrote the issue. "
        "A denial of that edit is no block: post the drafted lines in a comment on the issue instead, "
        "and the owner applies them. "
        + ask_rule
        + "Run one plain command in each shell call: no pipe, no chain, no loop, no command "
        "substitution, no shell variable. "
        "Stop after you post one comment on the issue that holds the classes you filled, one precise "
        "question per class that waits for the owner, the blocked step, what you verified, and the "
        "plain-words statement of the situation. "
        + prompt_stop(False, "issue")
        + payload_tail(payload)
    )


def research_prompt(entity: int, branch: str, payload: dict, cause: str = "") -> str:
    """The brief of a research leg (issue 631, stage 2). The cleared ask
    status of a final refinement started the leg inside the breed bound, and
    the leg writes no code: it outlines the implementation and its
    feasibility of the refined brief as one record comment on its issue.
    The record is a plain comment (issue 1042, landing 2): the end act of
    the leg is the wake label on its own issue, whose consume frees the
    research entry and starts one adversarial review of the approaches,
    inside the same bound. The leg resumes no session, so a repeated
    research run reads the issue fresh, and it runs never windowed, because
    a chained start names no permission mode.
    """
    source = issue_source(entity, payload)
    started = (
        cause + " "
        if cause
        else f"The final refinement of issue {entity} started this leg. "
        "Outline the implementation and its feasibility of the refined brief. "
    )
    return (
        f"You are a research leg of the factory loop on branch {branch} of project {PROJECT_DIR}. "
        f"Work issue {entity} of this repository. "
        + started
        + "This leg writes no code. Do not commit, do not push, and do not open a pull request. "
        "Read the refined brief of the issue and its thread, then outline each viable approach "
        "for the implementation: what the approach builds on, what it costs, and where it risks "
        "failure. Keep the record short enough that a person reads it in one sitting. "
        + source
        + "Follow the factory skill, role worker, with the deltas of the research role: "
        "no code, one record. "
        "Post one record comment on the issue that holds your approaches, then end the leg "
        f"with its wake label: set the label wake on issue {entity} with: tea issues edit "
        f"{entity} --add-labels wake. A label name that the label set of the repository "
        f"holds not fails its write, so create the label first with: tea labels create "
        f"--name wake --color 70c24a. The hook allows the write on this issue alone, and "
        "the dispatcher frees the research entry of this branch, starts the adversarial "
        "review of your approaches, and removes the label, so a person reads record and "
        "verdict. "
        "Run one plain command in each shell call: no pipe, no chain, no loop, no command "
        "substitution, no shell variable. "
        "Stop after the record comment and the wake label. "
        + prompt_stop(False, "issue")
        + payload_tail(payload)
    )


def research_review_prompt(
    entity: int, branch: str, payload: dict, cause: str = ""
) -> str:
    """The brief of the adversarial review of a research record (issue 631,
    stage 2). The wake label of the research leg started this leg inside the
    breed bound. The review attacks each approach of the record and posts
    one verdict comment as a plain comment (issue 1042, landing 2): the
    review sets no wake label, its session ends on its own, and the sweep
    frees the entry of the branch, so the person reads record and verdict as
    the last words of the thread. The review writes no code and fixes
    nothing: it names what breaks each approach, what it costs, and what it
    misses. The leg resumes no session, because an adversarial review reads
    independently of the author it attacks.
    """
    source = issue_source(entity, payload)
    started = (
        cause + " "
        if cause
        else f"The research record of issue {entity} started this leg. "
        "Attack each approach of the record comment. "
    )
    return (
        f"You are an adversarial review leg of the factory loop on branch {branch} of project {PROJECT_DIR}. "
        f"Work issue {entity} of this repository. "
        + started
        + "This leg writes no code and fixes nothing. Do not commit, do not push, and do not "
        "open a pull request. "
        "Read the research record comment of the issue, the comment that outlines the "
        "approaches of the brief, then attack each approach it outlines: name what "
        "breaks it, what it costs, and what it misses. Weigh the approaches against each "
        "other, and name the one you would implement and why. "
        + source
        + "Follow the factory skill, role worker, with the deltas of the review of research: "
        "no code, one verdict. "
        "Post one verdict comment on the issue that holds your findings, and set no wake "
        "label: this review chains nothing, its session ends on its own, and the sweep "
        "frees the entry of this branch. "
        "Run one plain command in each shell call: no pipe, no chain, no loop, no command "
        "substitution, no shell variable. "
        "Stop after the verdict comment. "
        + prompt_stop(False, "issue")
        + payload_tail(payload)
    )


def planner_prompt(
    entity: int,
    branch: str,
    payload: dict,
    cause: str = "",
    windowed: bool = False,
) -> str:
    """The brief of a planner leg (issue 1006, stage 3). The room issue of a
    campaign holds its discoveries, rulings, and questions, and the graph of
    campaign.json routes the work of its nodes. The leg promotes the ruled
    prose of the room into the graph through the write verbs of the project
    tool, one mutation commit per promotion, each citing the comment it
    promotes. The leg writes no other code of the repository, it opens no
    pull request, because the campaign branch is the artifact and the merge
    of every change stays with the owner. The append-only toolkit rules what
    the leg may mutate, and the classes the issue rules out escalate to the
    owner in one comment that names them. The leg resumes no session, so a
    repeated planner run reads the room fresh.
    """
    source = issue_source(entity, payload)
    started = (
        cause + " "
        if cause
        else f"A person asked for planning work on issue {entity}, the room of "
        f"the campaign on branch {branch}. "
    )
    return (
        f"You are a planner leg of the factory loop on branch {branch} of project {PROJECT_DIR}. "
        + started
        + f"Work the room issue {entity}: read its thread, and promote into "
        "campaign.json the discoveries that the room rules. "
        + source
        + "Follow the factory skill, role worker, with the deltas of the planner "
        "role. This leg plans and mutates the graph, and it writes no other "
        "code. "
        "Mutate the graph only through the write verbs of the project tool: "
        "project campaign add-node and project campaign add-edge, in the "
        "worktree of this branch. Every write leaves a valid artifact, and a "
        "refused write changes no file. "
        "The promotion door: prose becomes routing only through a graph "
        "mutation commit that cites the forge comment it promotes. Make one "
        "commit per promotion. The message of each commit that changes "
        "campaign.json names the comment it promotes with one line in its "
        f"body: Promotes comment <id> of issue {entity}. "
        "Regenerate the view with project campaign view in the same commit, so "
        f"{CAMPAIGN_VIEW} lands with the data. "
        "The append-only toolkit rules what you may mutate: you add nodes and "
        "edges. A semantics change, a budget change, and the removal of "
        "anything from the graph are not yours to make: post one comment on "
        "the room issue that names the requested change, names jracon, and "
        "says that the owner makes the re-plan, then stop and push nothing of "
        "it. "
        f"The mutation bound: at most {MUTATION_LIMIT} commits that change "
        "campaign.json land on this branch between commits of a person. Count "
        "the window with git log before you commit, and when the next mutation "
        "would pass the bound, post the escalation comment on the room issue "
        "instead: name jracon, name the bound, and stop. "
        "Bring the branch level with the default branch before the push: run "
        "git fetch origin, then git merge --no-ff origin/main -m "
        f'"chore: merge origin/main into {branch}". '
        "Run one plain command in each shell call: no pipe, no chain, no loop, no "
        "command substitution, no shell variable. "
        + commit_sentences()
        + f"Push the branch with: git push -u origin {branch}. "
        "Open no pull request on this branch: the branch is the artifact, and "
        "the review of every change stays with the owner. "
        "Stop after you comment on the room issue with what you changed and "
        "what you verified. " + prompt_stop(windowed, "issue") + payload_tail(payload)
    )


def nudge_prompt(
    entity: int,
    branch: str,
    cause: str,
    payload: dict,
    windowed: bool = False,
    resume: str = "",
    trunk: tuple[str, bool] = ("", False),
) -> str:
    """The brief of a nudge leg: the cause, the entity source of the pull
    request, and the nudge rules. A resumed brief takes the wake shape
    (issue 1042, landing 3): the cause, the message block of the comments
    above the cursor, and the operational tail of the nudge role. The role
    rules, the commit rules, and the payload sit in the transcript of the
    session that the spawn resumes, so the wake prompt holds no second copy
    of the brief.
    """
    cause = cause or f"A person asked for more work on pull request {entity}. "
    if resume:
        return (
            f"You are a worker leg of the factory loop on branch {branch} of project {PROJECT_DIR}. "
            f"{cause}"
            + wake_block(payload, branch)
            + "Address each blocking finding by name. "
            "Land the fix of each absorbed finding as its own commit. "
            "Name each absorbed finding in the final comment. "
            "Run one plain command in each shell call: no pipe, no chain, no loop, no command "
            "substitution, no shell variable. "
            + f"Push the branch with: git push -u origin {branch}. "
            "A pull request for this branch already exists: do not open a second one. "
            + report_label_sentence(payload.get("issue"))
            + "Stop after you comment on the pull request with what you changed and what you verified. "
            + prompt_stop(windowed, "pull request")
        )
    if payload.get("cut"):
        source = (
            payload_cut_note(payload)
            + f"Read the pull request with its comments with: tea pulls {entity} --comments. "
            f"Read its review comments with: tea pulls review-comments {entity}. "
            "Read the issue that its body names, with its comments. "
        )
    else:
        issue_part = (
            f", and its issue {payload['issue']} with its comments"
            if payload.get("issue")
            else ""
        )
        source = (
            "The brief carries the entity payload at its end, read at "
            f"{payload['time']}: the pull request {entity}, its comments, its review "
            f"comments{issue_part}, the output of the tea commands named in each part. "
            "That payload is the first entity read of this leg. "
        )
        if not payload.get("issue"):
            source += (
                "The payload names no issue: read the issue that the body of the "
                "pull request names, with its comments. "
            )
        source += "Re-read an entity with its command when you need a state newer than that time. "
    return (
        f"You are a worker leg of the factory loop on branch {branch} of project {PROJECT_DIR}. "
        f"{cause}"
        + source
        + "Follow the factory skill, role worker. Address the blocking findings by name. "
        "Land the fix of each absorbed finding as its own commit. "
        "Name each absorbed finding in the final comment. "
        "Run one plain command in each shell call: no pipe, no chain, no loop, no command "
        "substitution, no shell variable. "
        + commit_sentences()
        + trunk_sentences(trunk)
        + f"Push the branch with: git push -u origin {branch}. "
        "A pull request for this branch already exists: do not open a second one. "
        + report_label_sentence(payload.get("issue"))
        + "Stop after you comment on the pull request with what you changed and what you verified. "
        + prompt_stop(windowed, "pull request")
        + payload_tail(payload)
    )


def reviewer_prompt(entity: int, branch: str, issue, payload: dict) -> str:
    """The brief of a reviewer leg: the read steps of the entity, the review rules, and the verdict form."""
    if payload.get("cut"):
        issue_part = (
            f"its issue {issue}, with: tea issues {issue} --comments"
            if issue
            else "the issue that its body names"
        )
        source = (
            payload_cut_note(payload)
            + f"Read the pull request with its comments with: tea pulls {entity} --comments. "
            f"Read its review comments with: tea pulls review-comments {entity}. Read {issue_part}. "
        )
    else:
        payload_issue = (
            f", and its issue {payload['issue']} with its comments"
            if payload.get("issue")
            else ""
        )
        source = (
            "The brief carries the entity payload at its end, read at "
            f"{payload['time']}: the pull request, its comments, its review "
            f"comments{payload_issue}, the output of the tea commands named in each part. "
            "That payload is the first entity read of this leg. The reads immediately before "
            "the verdict comment are re-reads: make them with the tea commands of the entity, "
            "whatever the payload holds. "
        )
    return (
        f"You are a reviewer leg of the factory loop on branch {branch} of project {PROJECT_DIR}. "
        "Hold the tip of the pull request in your worktree before you read the entity: "
        "run git fetch origin, then compare git rev-parse HEAD with git rev-parse @{u}. "
        "Run git pull --ff-only only when the two commands print different commits. "
        f"Review pull request {entity}. "
        + source
        + "Follow the factory skill, role reviewer. Verify that the pull request body names its issue "
        "with a closing keyword. Challenge the brief of the worker. "
        "Run one plain command in each shell call: no pipe, no chain, no loop, no command "
        "substitution, no shell variable. "
        + reviewer_gate_sentences()
        + "Walk the five risk signals of the skill as the checklist of the review. "
        "Read the pull request, its comments, and its issue again immediately before the verdict "
        "comment: the worker leg can write its closing comment after your first read, so name no "
        "comment as missing that the entity holds at that moment. "
        "Comment your verdict on the pull request. "
        "Stop after the verdict comment. When a command stops at a permission prompt, comment on "
        "the pull request that you are blocked, and stop." + payload_tail(payload)
    )


def render_prompt(kind: str, entity: int, windowed: bool = False) -> str | None:
    """Render the brief of one role for one entity, or answer None when the
    entity read fails. The rendering is the one brief of the role: the hand
    route and the looped route deliver the same text (issue #388). The
    worker role takes an issue number, and its payload fetch owns the cut
    fallback of the looped path. The windowed variant of the worker role
    renders the brief of a watched leg (issue #470). The nudge and reviewer
    roles take a pull request number. One pull read resolves the linked
    issue of both and the nudge branch, the same fields the event path
    records at enqueue time. A pull read that fails answers None, because
    the nudge prompt would name no branch: the hand spawner must see the
    failure, not paste a broken brief.
    """
    if kind == "worker":
        payload = entity_payload(kind, entity, None)
        branch = WORKER_BRANCH.format(n=entity)
        return worker_prompt(
            entity,
            branch,
            payload,
            windowed,
            trunk=named_trunk(selected_trunk(branch)),
        )
    if kind == "refinement":
        payload = entity_payload(kind, entity, None)
        return refinement_prompt(entity, WORKER_BRANCH.format(n=entity), payload)
    if kind == "research":
        payload = entity_payload(kind, entity, None)
        return research_prompt(entity, RESEARCH_BRANCH.format(n=entity), payload)
    if kind == "research-review":
        payload = entity_payload(kind, entity, None)
        return research_review_prompt(entity, RESEARCH_BRANCH.format(n=entity), payload)
    if kind == "planner":
        # the planner branch comes from the campaign store, the same read the
        # route of the looped path makes: the hand route and the looped route
        # deliver the same brief (issue 1006, stage 3)
        store = campaign_store()
        if store is None:
            log.error("could not read the campaign store for the planner prompt")
            return None
        if campaign_nodes(store, entity):
            log.error("issue %s is a node of a campaign, not its room", entity)
            return None
        ref, _campaign = campaign_room(store, entity)
        if ref is None:
            log.error("no campaign names issue %s as its room", entity)
            return None
        payload = entity_payload(kind, entity, None)
        return planner_prompt(entity, campaign_branch(ref), payload)
    try:
        pull = tea_read("pulls", str(entity))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.error("could not read pull request %s for the prompt: %s", entity, err)
        return None
    body = str(pull.get("body") or "") if isinstance(pull, dict) else ""
    issue = linked_issue(body)
    payload = entity_payload(kind, entity, issue)
    if kind == "nudge":
        branch = ref_name(pull.get("head")) if isinstance(pull, dict) else ""
        if not branch:
            log.error("pull request %s names no head branch", entity)
            return None
        return nudge_prompt(
            entity, branch, "", payload, trunk=named_trunk(selected_trunk(branch))
        )
    return reviewer_prompt(entity, REVIEWER_BRANCH.format(n=entity), issue, payload)


def print_prompt(
    kind: str, entity: int, windowed: bool = False, out_file: str = ""
) -> int:
    """Print the brief of one role for one entity, with the entity payload
    rendered and its read time named, and start no leg (issue #388). Without
    a file path the brief lands on stdout, and a hand spawner passes the
    printed text to project spawn, so a hand-spawned leg and a looped leg
    receive the same brief shape. With a file path (issue #764) the brief
    lands in that file instead, and stdout names the path and the
    --prompt-file flag that takes it: a brief that holds a backtick cannot
    ride the command line of the spawning shell, so the spawner writes it
    under .scratch/ of the checkout that runs the spawn and passes the file.
    A render or a write that fails answers 1, and the hand spawner sees the
    failure, not a broken brief. The command writes one line to stderr that
    names the repository and the clone that the reads targeted (issue 767).
    A hand run that names no instance targets the first one, so the name
    keeps a wrong-instance run visible. The brief alone stays on stdout,
    so the hand route and the looped route keep the same brief shape.
    """
    print(
        f"the reads of this prompt targeted the repository {REPO} and the "
        f"clone at {main_clone()}",
        file=sys.stderr,
    )
    text = render_prompt(kind, entity, windowed)
    if text is None:
        return 1
    if not out_file:
        sys.stdout.write(text)
        return 0
    try:
        parent = os.path.dirname(out_file)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(out_file, "w", encoding="utf-8") as handle:
            handle.write(text)
    except OSError as err:
        log.error("could not write the brief to %s: %s", out_file, err)
        return 1
    print(f"wrote the brief to {out_file}")
    print(f"pass --prompt-file {out_file} to project spawn")
    return 0


def build_worker_prompt(
    entity: int,
    branch: str,
    cause: str,
    issue,
    payload: dict,
    windowed: bool,
    resume: str,
    trunk: tuple[str, bool],
) -> str:
    """The worker row of the prompt table: the worker brief."""
    return worker_prompt(entity, branch, payload, windowed, resume, trunk, cause)


def build_nudge_prompt(
    entity: int,
    branch: str,
    cause: str,
    issue,
    payload: dict,
    windowed: bool,
    resume: str,
    trunk: tuple[str, bool],
) -> str:
    """The nudge row of the prompt table: the nudge brief."""
    return nudge_prompt(entity, branch, cause, payload, windowed, resume, trunk)


def build_refinement_prompt(
    entity: int,
    branch: str,
    cause: str,
    issue,
    payload: dict,
    windowed: bool,
    resume: str,
    trunk: tuple[str, bool],
) -> str:
    """The refinement row of the prompt table: the refinement brief."""
    return refinement_prompt(entity, branch, payload, resume, cause)


def build_research_prompt(
    entity: int,
    branch: str,
    cause: str,
    issue,
    payload: dict,
    windowed: bool,
    resume: str,
    trunk: tuple[str, bool],
) -> str:
    """The research row of the prompt table: the research brief."""
    return research_prompt(entity, branch, payload, cause)


def build_research_review_prompt(
    entity: int,
    branch: str,
    cause: str,
    issue,
    payload: dict,
    windowed: bool,
    resume: str,
    trunk: tuple[str, bool],
) -> str:
    """The research-review row of the prompt table: the review brief."""
    return research_review_prompt(entity, branch, payload, cause)


def build_planner_prompt(
    entity: int,
    branch: str,
    cause: str,
    issue,
    payload: dict,
    windowed: bool,
    resume: str,
    trunk: tuple[str, bool],
) -> str:
    """The planner row of the prompt table (issue 1006, stage 3): the
    planner brief, with the cause of the route and the windowed flag of the
    start. The resume and trunk parameters serve the uniform signature alone:
    the planner leg resumes no session, and its branch is the campaign
    branch, which no trunk of the project names.
    """
    return planner_prompt(entity, branch, payload, cause, windowed)


def build_reviewer_prompt(
    entity: int,
    branch: str,
    cause: str,
    issue,
    payload: dict,
    windowed: bool,
    resume: str,
    trunk: tuple[str, bool],
) -> str:
    """The reviewer row of the prompt table: the review brief."""
    return reviewer_prompt(entity, branch, issue, payload)


# the dispatch table of the spawn: one prompt builder per leg kind. The
# plan of the spawn resolves at spawn time from the label of the entity
# that rules it (spawn_plan, issue 996), so the table carries the brief
# alone. The worker row serves a kind the table names not, the shape of
# the condition chain it replaces
PROMPT_BUILDERS = {
    "worker": build_worker_prompt,
    "nudge": build_nudge_prompt,
    "refinement": build_refinement_prompt,
    "research": build_research_prompt,
    "research-review": build_research_review_prompt,
    "planner": build_planner_prompt,
    "reviewer": build_reviewer_prompt,
}


def unit_state_line(unit: str) -> str:
    """One sentence that names the state of one leg unit after a start that
    answered no envelope (issues 883 and 886, the rule of issue 621): the
    start job holds phases that print no line on either stream of the leg
    state, above all the namespace setup of the sandbox binds and the exit
    of the initial process, and the unit itself is the record that stays:
    is-active and the LoadState, InvocationID, Result, ExecMainStatus, and
    SubState properties name which phase ended the unit, within the reach
    of the dev login. The invocation record tells a start that ran nothing
    from a start that ran (issue 886): the manager stamps one invocation id
    at every start that runs, so a unit that holds none never ran, whatever
    its Result says, and a start job that answered success over such a unit
    skipped the unit. The show read parses the key of each answer line,
    because systemctl show answers the properties in its own order and not
    in the order of the request. The read of 2026-12-12 proved the drift on
    services: the request Result,ExecMainStatus,SubState answered SubState,
    Result, ExecMainStatus, so the failure comment of issue 874 named the
    value of each property with the name of another. A read that fails
    answers the empty string, so the cause keeps the line it already holds.
    """
    state = ""
    try:
        result = subprocess.run(
            [SYSTEMCTL_BIN, "is-active", unit],
            capture_output=True,
            text=True,
            timeout=30,
        )
        state = (result.stdout or "").strip() or f"exit {result.returncode}"
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("is-active read of %s failed: %s", unit, err)
        return ""
    try:
        result = subprocess.run(
            [
                SYSTEMCTL_BIN,
                "show",
                unit,
                "--property=LoadState,InvocationID,Result,ExecMainStatus,SubState",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        properties = {}
        for line in (result.stdout or "").splitlines():
            key, sep, value = line.partition("=")
            if sep:
                properties[key.strip()] = value.strip()
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("show read of %s failed: %s", unit, err)
        return f"The leg unit {unit} answers is-active {state}."
    details = (
        f", LoadState {properties.get('LoadState') or 'unreadable'}"
        f", Result {properties.get('Result') or 'unreadable'}"
        f", ExecMainStatus {properties.get('ExecMainStatus') or 'unreadable'}"
        f", SubState {properties.get('SubState') or 'unreadable'}"
        f", InvocationID {properties.get('InvocationID') or 'none'}"
    )
    verdict = (
        " The show read named no property, so the state of the unit stays unreadable."
    )
    if properties.get("LoadState") == "not-found":
        verdict = " The manager holds no unit of this name."
    elif properties.get("InvocationID"):
        verdict = " The unit ran and ended in this state."
    elif properties.get("LoadState") == "loaded":
        verdict = (
            " The unit holds no invocation record, so no start ran ExecStart of it:"
            " a start job that answered success over this unit skipped it (issue 886)."
        )
    return f"The leg unit {unit} answers is-active {state}{details}.{verdict}"


def spawn_plain_scope(
    spawn_args: list[str], branch: str
) -> tuple[int, SpawnEnvelope | None, LegRuntime | None, str]:
    """Run one spawn of the code before the tier: the plain transient scope
    keeps the envelope on the pipe and the exit code of the spawn itself.
    The retry schedule of the spawn applies, and the runtime half of the
    answer stays None, because no sandbox state exists.
    """
    command = [*SCOPE_PREFIX, *spawn_args]
    attempts = len(RETRY_DELAYS) + 1
    code, envelope, failure_cause = 1, None, ""
    for attempt in range(attempts):
        code, envelope, failure_cause = run_spawn(command, branch)
        if code not in RETRY_CODES:
            return code, envelope, None, failure_cause
        if attempt + 1 < attempts:
            delay = RETRY_DELAYS[attempt]
            log.warning(
                "spawn of %s answered %s (%s), retry in %ss",
                branch,
                code,
                ((envelope or {}).get("error") or {}).get("code"),
                delay,
            )
            time.sleep(delay)
    return code, envelope, None, failure_cause


def unit_active(unit: str) -> bool:
    """True when one named unit of the system manager holds an active
    instance. A read that fails answers active, because each caller warns
    about a leftover: a wrong inactive would hide the hazard, and a wrong
    active only keeps a warning that the next read corrects.
    """
    try:
        result = subprocess.run(
            [SYSTEMCTL_BIN, "is-active", "--quiet", unit],
            capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("is-active read of %s failed: %s", unit, err)
        return True
    return result.returncode == 0


def stop_leg_units(unit: str, agent_unit: str, branch: str) -> None:
    """Stop the two instances of one branch before the spawn starts them,
    each through its own stop call (issue 883): one call that names both
    units reaches no stop of the second unit when the manager answers an
    error for the first, and the not-loaded leg unit of a collected leg is
    exactly the unit that answers the error, so the agent instance of the
    earlier leg stayed active and the agent start answered it without
    running anything, the class of issue 652 on the agent unit. The stop
    clears a leftover of a crashed leg, because the start of an active unit
    would run nothing and the envelope read would answer the old spawn. A
    stop that answers an error on a unit that holds no active instance is
    benign: the manager collected the unit, the stop has nothing to clear,
    and the start runs fresh, so the log names that cause instead of the
    hazard of a leftover.
    """
    for name in (unit, agent_unit):
        try:
            result = subprocess.run(
                [SYSTEMCTL_BIN, "stop", name],
                capture_output=True,
                text=True,
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError) as err:
            log.warning("pre-spawn stop of %s of %s failed: %s", name, branch, err)
            continue
        if result.returncode != 0 and unit_active(name):
            log.warning(
                "pre-spawn stop of %s of %s answered %s and the unit still "
                "holds an active instance, so the start of the spawn can run "
                "nothing",
                name,
                branch,
                result.returncode,
            )
        elif result.returncode != 0:
            log.info(
                "pre-spawn stop of %s of %s answered %s and the unit holds no "
                "active instance, so the start of the spawn runs fresh",
                name,
                branch,
                result.returncode,
            )


def stop_retry_unit(unit: str, branch: str) -> None:
    """Stop the leg unit of one branch before the retry start (issue 652):
    the cgroup exit type of the template keeps the unit active while one
    process of the failed spawn stays, and a start of an active unit
    answers success without running ExecStart, so a retry that starts the
    live unit runs nothing and reads the envelope of the failed attempt as
    its own outcome. The stop gives the retry the clear that the pre-spawn
    stop gives a fresh spawn, and it names no agent unit, because the
    agent of the leg holds the push key of the retry. The envelope files
    empty with the stop, so a start that still runs nothing (a stop that
    failed) answers no envelope of an earlier attempt: the read names no
    code, and the spawn reports a plain failure.
    """
    try:
        result = subprocess.run(
            [SYSTEMCTL_BIN, "stop", unit],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("retry stop of the unit of %s failed: %s", branch, err)
    else:
        if result.returncode != 0:
            log.warning(
                "retry stop of the unit of %s answered %s, so the "
                "start of the retry can run nothing",
                branch,
                result.returncode,
            )


def stop_failed_agent(unit: str, branch: str) -> None:
    """Stop the agent instance of one branch when the agent phase of its
    spawn fails (issue 684). The failure return sits before the retry
    loop, so no teardown of the spawn runs on this path. The instance
    that the phase started stays active, and the leftover agent holds no
    key, because the phase that loads the key is the phase that failed.
    The next spawn of the branch clears the instance with the pre-spawn
    stop. But a branch whose event moved to `failed/` starts no next
    spawn on its own, so the idle instance can outlive the failure by
    days. A unit that never started answers the stop with success, so
    one call covers each cause of the phase.
    """
    try:
        result = subprocess.run(
            [SYSTEMCTL_BIN, "stop", unit],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("agent stop of %s failed: %s", branch, err)
    else:
        if result.returncode != 0:
            log.warning(
                "agent stop of %s answered %s, so the instance of the "
                "failed phase stays active until the next spawn of the branch",
                branch,
                result.returncode,
            )


def spawn_tier_leg(
    spawn_args: list[str], runtime: LegRuntime, branch: str
) -> tuple[int, SpawnEnvelope | None, LegRuntime | None, str]:
    """Run one spawn under the sandbox tier (issue 607): the spawn starts an
    instance of the leg-unit template pair of this dispatcher instance on
    the system manager, whose properties the tier module authored
    (modules/services/sandbox-tier.nix, generated from
    lib/dispatcher-instances.nix). The per-spawn argv and env ride the
    request file of the leg state, and the ExecStart of the template execs
    them (modules/services/dispatcher/leg-run.py), so no property travels
    through the spawn call. The template name carries the project segment
    (PROJECT_UNIT_SEGMENT), so the spawn starts the root-authored pair
    whose bounds carry this instance's project, and the polkit grant
    answers those template names alone. The instance name is the branch
    slug alone, because the state directory of the branch is the only path
    the template can hand its executor (%i is the whole instance string),
    and one branch holds one leg at a time (claim_slot). The forking type
    and the cgroup exit type of the template make the unit outlive the
    spawn: the initial process exits after the envelope, and the
    supervisor of the leg and its sessions stay in the cgroup. The unit
    ends when the last process leaves (systemd.service(5), ExitType=).
    The stdout and stderr of the unit land in files of the leg state,
    because the envelope carries the exit code in meta, so the file
    replaces the pipe for both.
    """
    slug = leg_slug(branch)
    agent_unit = f"leg-agent-{PROJECT_UNIT_SEGMENT}@{slug}"
    unit = f"leg-unit-{PROJECT_UNIT_SEGMENT}@{slug}"
    stop_leg_units(unit, agent_unit, branch)
    # the overlay layer of the branch builds after the stop: the mounts of
    # the template read the layer directory that this call leaves behind,
    # and a layer that the stop of a leftover unit still holds must not
    # carry into the fresh view (issue 827, runtime.py, prepare_leg_layer)
    prepare_leg_layer(branch)
    # the clear before the first start (issue 653) gives the first start the
    # clear that each retry start holds, because the pre-spawn stop reads no
    # second chance: the docstring of the clear names the stale-envelope
    # hazard it answers
    clear_spawn_envelopes(runtime, branch)
    agent_cause = start_leg_agent(agent_unit, runtime)
    if agent_cause:
        # the failed agent phase leaves the instance that it started
        # active, because the return sits before every teardown of the
        # spawn. The stop ends the instance before the failure comment
        # (issue 684).
        stop_failed_agent(agent_unit, branch)
        return 1, None, None, agent_cause
    units = [agent_unit]
    # the request file of the spawn: the argv runs as the user the template
    # names, so the request carries no privilege, and the env entries are
    # the per-leg ones of leg_unit_environment, as the mapping the request
    # executor merges into the unit environment
    request: SpawnRequest = {
        "argv": spawn_args,
        "env": {
            entry.partition("=")[0]: entry.partition("=")[2]
            for entry in leg_unit_environment(runtime)
        },
    }
    request_path = Path(runtime["base"]) / "request.json"
    request_path.write_text(json.dumps(request), encoding="utf-8")
    attempts = len(RETRY_DELAYS) + 1
    code, envelope, failure_cause = 1, None, ""
    for attempt in range(attempts):
        runtime["units"] = [unit] + units
        code, envelope, failure_cause = run_spawn(
            [SYSTEMCTL_BIN, "start", unit],
            branch,
            stdout_file=f"{runtime['base']}/spawn.out",
            stderr_file=f"{runtime['base']}/spawn.err",
        )
        if code not in RETRY_CODES:
            break
        if attempt + 1 < attempts:
            delay = RETRY_DELAYS[attempt]
            log.warning(
                "spawn of %s answered %s (%s), retry in %ss",
                branch,
                code,
                ((envelope or {}).get("error") or {}).get("code"),
                delay,
            )
            time.sleep(delay)
            stop_retry_unit(unit, branch)
            clear_spawn_envelopes(runtime, branch)
    if code != 0:
        # a spawn that never answered leaves no session: end the agent unit
        # and the supervisor before the failure comment, and keep the layer
        # of the branch (issue 883): the upper dir of the layer holds what
        # the unit wrote through the overlay view, the one record of a start
        # whose output reached no leg state file, and the next spawn of any
        # branch prunes it. The cause names the unit state and the layer
        # evidence beside the phase line, so the failure comment answers the
        # phase also when it sits before the envelope
        cause = failure_cause
        if envelope is None:
            state_line = unit_state_line(unit)
            if state_line:
                cause = f"{cause} {state_line}" if cause else state_line
        teardown_leg_runtime(runtime, branch, keep_layer=True)
        return code, envelope, None, f"{cause}{layer_evidence_note(branch)}".rstrip()
    return code, envelope, runtime, ""


def build_spawn_args(
    kind: str,
    branch: str,
    plan: str,
    prompt: str,
    windowed: bool,
    resume: str,
    selection: str,
) -> list[str]:
    """The argv of one spawn command. The serving trunk (issues #571, #637,
    640): the worker branch, the refinement branch, and the research branch
    start at the tip of the selected trunk of the leg, or at the default
    branch of a project that names no trunk, which rule 4 verified with its
    own fetch before this call. --verified-trunk asserts that verification,
    so the project tool runs no fetch of its own — the sandbox tier denies
    that fetch by design (issue #607), and the old unnamed spawn exited 12
    on every new branch. The flag records no projectBase, and a spawn that
    cannot name a trunk passes no base, so the spawn keeps its own guard. A
    nudge branch exists already, rule 6 prepares the reviewer branch, and
    the research-review branch of an issue exists through the research leg
    that ran on it, so none of the three names a base. On the worktree of an
    existing branch the tool applies no base, so the flag of a refinement
    branch is inert there.
    """
    spawn_args = [
        PROJECT_BIN,
        "spawn",
        PROJECT_DIR,
        branch,
        "--plan",
        plan,
        "--headless",
        "--permission-mode",
        WINDOWED_PERMISSION_MODE if windowed else PERMISSION_MODE,
    ]
    if kind in ("worker", "refinement", "research"):
        base = selection if selection else default_branch()
        if base:
            spawn_args += ["--verified-trunk", base]
    if resume:
        spawn_args += ["--resume", resume]
    spawn_args.append(prompt)
    return spawn_args


def spawn_leg(
    kind: str,
    entity: int,
    branch: str,
    issue,
    cause=None,
    windowed=False,
    trunks: list[str] | None = None,
) -> tuple[int, SpawnEnvelope | None, LegRuntime | None, str, str, int]:
    """Run project spawn --headless and parse the phase 3 envelope, and
    answer (code, envelope, runtime, failure_cause, plan, served). Exit
    codes 11 and 12 are retried with a delay. Every other failure goes
    back to the caller, which comments on the entity. The failure_cause is
    the empty string when an envelope answered — the envelope phases
    report their own error codes — and otherwise names the phase that
    failed and its error line, so the comment of a pre-envelope failure
    carries them (issue 621). The plan is the plan the spawn resolved: the
    caller records it on the session of the branch as the plan the session
    runs under, and no code compares it (issue 1042, landing 4). The
    served id is the highest comment id the prompt carried (issue 1042,
    landing 3): the payload max for a fresh brief, the last message of the
    wake slice for a resumed one, and 0 for a spawn that served no
    comment. The caller writes it as
    the cursor of the branch only when the spawn answered, so a failed
    spawn leaves the cursor and the next wake serves the same comments.
    The cause opens the prompt of a nudge leg: it says what started the
    leg. The payload fetch (issue #311) runs once here, before the retry
    loop, so every retry of one spawn speaks of the same read. The plan
    read (issue 996) runs beside it, and its failure cause answers before
    any spawn: a label that names no plan file, and a label state that
    holds two labels of the family, fail the event with code 1 and no
    envelope. A windowed event (issue #470) swaps the permission mode: the
    session waits at its prompts, and the owner answers them in the view
    window. The reviewer leg is never windowed, because it edits nothing.

    A worker, nudge, or refinement leg of a branch with a recorded session
    resumes it (issue #524): the prompt carries the sentences of a resumed
    leg, and the command carries --resume with the transcript UUID. A
    reviewer leg, a research leg, a research-review leg, and a windowed leg
    resume nothing — the reviewer and the adversarial review read
    independently, the research leg reads its issue fresh for the token cost
    that dedicated it (issue 631, stage 4), and a resumed session keeps its
    launch flags, so the
    waiting mode of a windowed launch may never reach a session that a plain
    leg started under dontAsk (machine decision 29 of the README). A record
    whose session started without the background isolation switch resumes
    nothing too: the switch rides the launch state that a resume keeps, and
    no carrier of a new spawn reaches it, so that leg starts fresh
    (issue 823, machine decision 29 of the README). A record whose plan
    differs from the plan of the new spawn resumes it as a copy (issue
    1042, landing 4). The spawn passes --resume with the recorded uuid
    and the new plan. The harness starts a copy that keeps the whole
    conversation under the new setting. The envelope of the copy records
    its own uuid on the branch, so the record names the id of the copy
    and its new plan. The copy loses the prompt cache, the cost of the
    carry.
    The refinement leg is never windowed (machine decision 34), and neither
    is a research leg nor its review, because a chained start names no
    permission mode. The research spawn
    names the verified trunk like a worker spawn, because the tool applies a
    base to a new branch alone.

    Under the sandbox tier (issue 607) the runtime names the per-leg state
    of the branch — the harness config directory, the agent socket, the
    template instances — and None answers a spawn of the code before the
    tier, so the caller records only what exists.
    """
    login_failure = agent_login_failure()
    if login_failure:
        return 1, None, None, login_failure, "", 0
    payload = entity_payload(kind, entity, issue)
    plan, plan_failure = spawn_plan(kind, payload)
    if plan_failure:
        return 1, None, None, plan_failure, "", 0
    resume = ""
    if kind in ("worker", "nudge", "refinement") and not windowed:
        resume = resume_uuid(branch)
    # the served id of the spawn (issue 1042, landing 3): a fresh brief
    # carries the whole thread of the payload, a resumed one carries the
    # wake slice alone, so the cursor of the branch records what the prompt
    # truly served
    served = payload.get("served") or 0
    if resume:
        served = max(
            (
                comment["id"]
                for comment in wake_comments(payload, branch_cursor(branch))
            ),
            default=0,
        )
    # the selection of the leg (issue 640): the prompts name it through
    # named_trunk, and the base flag below names it directly, because the
    # flag also carries the default branch of a project that names no
    # trunk
    selection = selected_trunk(branch, trunk_set() if trunks is None else trunks)
    prompt_trunk = named_trunk(selection)
    prompt = PROMPT_BUILDERS.get(kind, build_worker_prompt)(
        entity,
        branch,
        str(cause or ""),
        issue,
        payload,
        windowed,
        resume,
        prompt_trunk,
    )
    spawn_args = build_spawn_args(
        kind, branch, plan, prompt, windowed, resume, selection
    )
    # the trunk envrc of the project goes allowed before every spawn (issue
    # 898): the direnv wrap of the session loads the environment of the
    # project only when the allow chain of the project tool starts at an
    # allowed main, and the arming here is the one unattended step that
    # writes that state, host side, for the tier path and the plain path
    # alike
    allow_main_envrc()
    runtime = prepare_leg_runtime(branch)
    if runtime is None:
        code, envelope, _, failure_cause = spawn_plain_scope(spawn_args, branch)
        return code, envelope, None, failure_cause, plan, served
    code, envelope, runtime, failure_cause = spawn_tier_leg(spawn_args, runtime, branch)
    return code, envelope, runtime, failure_cause, plan, served


def clear_spawn_envelopes(runtime: LegRuntime, branch: str) -> None:
    """Empty the two envelope files of the leg state before a start of the
    leg unit (issues 652 and 653). The append directives of the template
    make the files carry the output of every start that ran, of this spawn
    and of the spawns of the branch before it, so a start that runs nothing
    would answer the envelope of an earlier run as the outcome of the
    spawn: the start of an active unit answers success without running
    ExecStart, and a stale success envelope would record its old session id
    with code 0. The empty write bounds one read to one start: a start that
    runs nothing leaves the files empty, the read names no code, and the
    spawn reports a plain failure.
    """
    for name in ("spawn.out", "spawn.err"):
        try:
            (Path(runtime["base"]) / name).write_text("", encoding="utf-8")
        except OSError as err:
            log.warning("clear of %s of %s failed: %s", name, branch, err)


def spawn_stderr_line(result, stderr_file: str) -> str:
    """The one stderr line of a spawn: the first 500 bytes of the stderr,
    folded to one line. The spawn prints every diagnostic of the leg start
    on stderr: the session id, and the cause when the view window did not
    open. The journal of the unit is the only place a person reads them,
    and the view-window cause is invisible today (issue #208). The output
    of claude itself rides the same stream.
    """
    stderr_text = result.stderr or ""
    if stderr_file:
        try:
            with open(stderr_file, encoding="utf-8", errors="replace") as handle:
                stderr_text = handle.read()
        except OSError:
            stderr_text = ""
        if not stderr_text and result.stderr:
            # the diagnostics of the start command itself (for example the
            # polkit denial of a spawn) never reach the stderr file of the
            # unit, so the own stderr of the command answers when the file
            # holds nothing
            stderr_text = result.stderr
    return " ".join(stderr_text.split())[:500]


def spawn_stdout_text(result, stdout_file: str) -> str:
    """The stdout of a spawn: the pipe of the plain scope, or the envelope
    file of the leg state that the unit wrote.
    """
    stdout_text = result.stdout or ""
    if stdout_file:
        try:
            with open(stdout_file, encoding="utf-8", errors="replace") as handle:
                stdout_text = handle.read()
        except OSError:
            stdout_text = ""
    return stdout_text


def parse_spawn_envelope(stdout_text: str) -> SpawnEnvelope | None:
    """The last JSON line of the spawn stdout: the envelope of the spawn."""
    envelope: SpawnEnvelope | None = None
    for line in reversed(stdout_text.splitlines()):
        try:
            envelope = json.loads(line)
            break
        except ValueError:
            continue
    return envelope


def run_spawn(
    command: list[str], branch: str, stdout_file: str = "", stderr_file: str = ""
) -> tuple[int, SpawnEnvelope | None, str]:
    """Run one spawn command and parse its envelope. The plain scope pipes
    the envelope and the exit code of the spawn back. The sandboxed unit of
    the tier (issue 607) writes both to files of the leg state, because the
    start job of a forking service returns when the initial process exits
    and the envelope carries the true exit code in meta.exit_code, exactly
    for consumers that lose the code to a wrapper (the response envelope
    schema, modules/programs/cli/project/internal/spec/fixtures/response-envelope.json).

    The third element is the cause of a failure before the envelope: the
    empty string when an envelope answered, because the envelope phases
    report their own error codes, and otherwise one sentence that names the
    phase that failed and its error line (issue 621). The phase of the
    plain scope is the spawn itself. The phase of the file mode is the leg
    unit start job when the start command itself failed, and the spawn
    itself when the start job succeeded and the unit answered no envelope.
    """
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=SPAWN_TIMEOUT
        )
    except subprocess.TimeoutExpired:
        log.error("spawn of %s timed out", branch)
        phase = "the leg unit start job" if stdout_file else "the spawn itself"
        return (
            1,
            None,
            (f"The {phase} failed: the command ran past the {SPAWN_TIMEOUT}s timeout"),
        )
    stderr_line = spawn_stderr_line(result, stderr_file)
    if stderr_line:
        log.info("spawn of %s stderr: %s", branch, stderr_line)
    stdout_text = spawn_stdout_text(result, stdout_file)
    envelope = parse_spawn_envelope(stdout_text)
    if stdout_file:
        # the exit code of the spawn lives in the envelope. A lost envelope
        # names no code, so the caller reads a plain failure
        meta: EnvelopeMeta = (envelope or {}).get("meta") or {}
        exit_code = meta.get("exit_code")
        if isinstance(exit_code, int):
            return int(exit_code), envelope, ""
        if result.returncode != 0:
            line = stderr_line or (
                f"the start job answered exit code {result.returncode} "
                "and no error line"
            )
            return 1, envelope, f"The leg unit start job failed: {line}"
        line = stderr_line or "the spawn answered no envelope and no error line"
        return 1, envelope, f"The spawn itself failed: {line}"
    if envelope is None:
        line = stderr_line or "the spawn answered no envelope and no error line"
        return result.returncode, None, f"The spawn itself failed: {line}"
    return result.returncode, envelope, ""


def report_failure(
    kind: str,
    entity: int,
    branch: str,
    code: int,
    envelope: SpawnEnvelope | None,
    cause: str = "",
) -> None:
    """One failure comment on the entity. The detail carries the error code
    of an envelope that answered. The cause carries the phase that failed
    and its error line when the spawn died before the envelope (issue 621).
    """
    detail = ""
    if isinstance(envelope, dict):
        error = envelope.get("error") or {}
        detail = f" The error code is {error.get('code', 'UNKNOWN')}: {error.get('message', '')}"
    if code == 7:
        body = (
            f"dispatcher: the {kind} leg on {branch} was refused with exit code 7 "
            f"(permission denied).{detail} jracon: this needs your decision."
        )
    elif code == 2:
        body = (
            f"dispatcher: the {kind} leg on {branch} reported exit code 2 (argument error).{detail} "
            "This points at a defect in the dispatcher. No retry happened."
        )
    else:
        body = f"dispatcher: the {kind} leg on {branch} failed with exit code {code} and stopped.{detail}"
    if cause:
        body += f" {cause}"
    log.error("leg failed: %s", body)
    post_comment(entity, body)


def exception_phase(exc: BaseException) -> str:
    """The dispatcher phase that raised: the deepest frame of the traceback
    that names a module of this program, so an exception inside
    prepare_leg_runtime names that function and not the library call inside
    it. The name rides the failure comment of the event (issue 621). The
    entry shell of the program names no phase: a test that stands in for a
    program function runs under it, and the walk must name the program
    function that called the stand-in.
    """
    phase = ""
    tb = exc.__traceback__
    while tb is not None:
        frame = tb.tb_frame
        of_this_program = (
            Path(frame.f_code.co_filename).parent == Path(__file__).parent
            and frame.f_globals.get("__name__") != "__main__"
        )
        if of_this_program:
            phase = frame.f_code.co_name
        tb = tb.tb_next
    return phase


def report_event_exception(event: EventRecord, exc: BaseException) -> None:
    """The failure report of an event that died by exception: the sweep
    moved the event to failed/ and logged the traceback in the journal, and
    the loop contract says a blocked leg reports its block on its entity,
    so the comment names the phase that raised and the error line beside
    the envelope error of the first instance (issue 621, the second). An
    event with no usable shape reports nothing.
    """
    if not isinstance(event, dict):
        return
    entity = as_int(event.get("entity")) or 0
    if not entity:
        return
    kind = str(event.get("kind") or "leg")
    branch = str(event.get("branch") or "")
    body = (
        f"dispatcher: the {kind} leg on {branch} failed with an exception in "
        f"{exception_phase(exc)}: {exc}. The event moved to failed/."
    )
    log.error("leg failed: %s", body)
    post_comment(entity, body)


# the borrows of the sibling modules, bound after every definition above:
# the routers of the loop call each other in cycles, so a borrow at the top
# of the module body would read a partially initialized sibling
from campaigns import (  # noqa: E402
    CAMPAIGN_VIEW,
    MUTATION_LIMIT,
    campaign_branch,
    campaign_nodes,
    campaign_room,
    campaign_store,
)
from events import (  # noqa: E402
    INPUT_LABEL,
    RESEARCH_BRANCH,
    REPORT_LABEL,
    REVIEWER_BRANCH,
    WORKER_BRANCH,
    linked_issue,
    post_comment,
)
from runtime import (  # noqa: E402
    PROJECT_UNIT_SEGMENT,
    SYSTEMCTL_BIN,
    leg_unit_environment,
    start_leg_agent,
)
