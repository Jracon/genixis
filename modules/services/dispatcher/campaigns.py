"""The campaign gate: the blocked check of the work graph before a worker
event is queued, and the merge edge that re-evaluates the dependents of a
merged pull request (issue 1006, stage 2).

This module fetches the campaign store from the project clone, walks the
blocker conditions of the three semantics of an edge, parks a blocked node
with one comment that names its blockers, records each merged pull request
that the loop observes, and re-evaluates the dependents of a merge. The
routers of the loop call each other in cycles, so the names this module
borrows from its siblings bind at the end of the module body, after every
definition, and every call resolves at call time.
"""

from __future__ import annotations

import json
import subprocess

from common import GIT, as_int, load_json, log, state_lock, state_path, store_json
from records import MergeRecord, MergeState

# the branch family of the store (docs/campaigns.md): one campaign is one
# branch, ai/campaign-<slug>, that holds campaign.json at its root. The gate
# reads the artifact from the fetched tip of origin, so a re-plan lands as a
# push and the artifact of a running campaign never goes stale
CAMPAIGN_PREFIX = "ai/campaign-"
CAMPAIGN_FILE = "campaign.json"
# the three semantics of an edge of the store (docs/campaigns.md, the schema
# of the project tool): after-finish means that the target runs after the
# issue of the source closes; after-merge means that the target runs after
# the pull request of the source merges; stacked-on means that the branch of
# the target stacks on the branch of the source. The gate reads an
# after-finish edge against the state of the source issue, and it reads the
# other two against the merge record of the source issue. The stacked-on edge
# carries the branch topology that the spawn of this loop serves no way,
# because issue 1006 rules the stack mechanics out of scope, so the gate
# holds the target until the merge of the source, the order that never
# violates the intent of the artifact, and the stack mechanics of a later
# ruling reopen it (machine decision 45 of the README)
AFTER_FINISH = "after-finish"
AFTER_MERGE = "after-merge"
STACKED_ON = "stacked-on"


def merges() -> MergeState:
    """The merged pull requests that the loop observed, one record per pull
    request, keyed by its number.
    """
    state: MergeState = load_json(state_path("merges.json"), {})
    return state


def record_merge(pr: int, issue: int, head: str) -> None:
    """Record one merged pull request (issue 1006, stage 2). The record is
    the closed condition of every after-merge edge and every stacked-on edge
    of the issue that the body of the pull request names: the listing of the
    forge carries no merged filter and no merged field (the read of the verb
    table of tea), so the observation of the loop is the one exact source of
    the merges that the loop saw. A merge that the loop never observed names
    no closed condition, the gate parks the dependent with the blocker named,
    and the re-plan of the campaign is the cure, because the observation of a
    past merge is state that no read of the forge reconstructs (machine
    decision 45 of the README).
    """
    with state_lock:
        state = merges()
        record: MergeRecord = {"head": head, "issue": issue}
        state[str(pr)] = record
        store_json(state_path("merges.json"), state)


def merged_issue(issue: int) -> bool:
    """True when the loop observed the merge of a pull request that names the issue."""
    return any(as_int(entry.get("issue")) == issue for entry in merges().values())


def issue_open(number: int, reads: dict) -> bool | None:
    """The open state of one issue, read with tea and cached in the reads map
    of one walk, or None when the read failed. The state field of the detail
    read answers open or closed, and a read that fails fails the walk open,
    the standing rule of every tea read of the receiver.
    """
    if number in reads:
        return reads[number]
    try:
        issue = tea_read("issues", str(number))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not read issue %s for the campaign gate: %s", number, err)
        reads[number] = None
        return None
    state = str((issue if isinstance(issue, dict) else {}).get("state") or "")
    reads[number] = state == "open"
    return reads[number]


def fetch_store() -> bool:
    """One fetch of the project clone before a read of the store. The sweep
    fetches only when a spawn attempt runs, so the clone of an idle loop
    names a tip that no spawn verified for hours, and a re-plan that landed
    in that window would park or free a node on stale data. One attempt, no
    retries: a fetch that fails fails the store read open, the standing rule
    of every read of the receiver, and the next trigger reads again.
    """
    try:
        result = subprocess.run(
            [GIT, "fetch", "origin"],
            cwd=main_clone(),
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("fetch of the project clone for the campaign store: %s", err)
        return False
    if result.returncode != 0:
        log.warning(
            "fetch of the project clone answered %s, read no campaign store",
            result.returncode,
        )
        return False
    return True


def campaign_refs() -> list[str] | None:
    """The campaign branches of the fetched tip, as short refs, or None when
    the read failed. The pattern takes the campaign family alone, so the
    cost of the listing rides the count of the campaigns, not the count of
    the branches of the repository.
    """
    try:
        result = subprocess.run(
            [
                GIT,
                "for-each-ref",
                "--format=%(refname:short)",
                "refs/remotes/origin/" + CAMPAIGN_PREFIX + "*",
            ],
            cwd=main_clone(),
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("listing of the campaign branches failed: %s", err)
        return None
    if result.returncode != 0:
        log.warning("listing of the campaign branches answered %s", result.returncode)
        return None
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def campaign_artifact(ref: str):
    """The campaign.json of one campaign branch, or None when the read
    failed or the artifact holds no JSON. The flake check owns the schema of
    the store (lib/checks.nix), so the loop reads the artifact as data, and a
    broken branch blocks no start: it drops out with one warning line, and
    the park comment of a blocked node names the campaigns that parsed.
    """
    try:
        result = subprocess.run(
            [GIT, "show", ref + ":" + CAMPAIGN_FILE],
            cwd=main_clone(),
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("read of the campaign file of %s failed: %s", ref, err)
        return None
    if result.returncode != 0:
        return None
    try:
        file = json.loads(result.stdout)
    except ValueError:
        log.warning("the campaign file of %s holds no JSON, skip it", ref)
        return None
    return file if isinstance(file, dict) else None


def campaign_store():
    """The campaign artifacts of the fetched tip of origin, as (ref, file)
    pairs, or None when the fetch or the listing failed. An empty answer is
    a real answer: no campaign names the repository, so no node blocks a
    start, and the gate passes without a forge read.
    """
    if not fetch_store():
        return None
    refs = campaign_refs()
    if refs is None:
        return None
    store = []
    for ref in refs:
        artifact = campaign_artifact(ref)
        if artifact is not None:
            store.append((ref, artifact))
    return store


def campaign_nodes(store, number: int) -> list:
    """The nodes that name one issue, as (ref, campaign, node) triples. One
    campaign names an issue once, because the schema of the store refuses a
    repeated issue, and two campaigns may name it: the gate unions the
    blockers of each naming.
    """
    found = []
    for ref, campaign in store:
        for node in campaign.get("nodes") or []:
            if isinstance(node, dict) and as_int(node.get("issue")) == number:
                found.append((ref, campaign, node))
    return found


def node_of_id(campaign, node_id) -> dict | None:
    """The node of one campaign by its id, or None when the campaign names no
    such node. A dangling edge reaches no node, the finding that the flake
    check owns, so the walk reads no blocker of it.
    """
    for node in campaign.get("nodes") or []:
        if isinstance(node, dict) and str(node.get("id") or "") == str(node_id or ""):
            return node
    return None


def node_blockers(campaign, node, reads: dict) -> list | None:
    """The open blockers of one node, as (issue, semantics) pairs, or None
    when a read failed. An edge that names the node as its target names one
    blocker while its condition holds: an after-finish edge holds while the
    issue of its source is open, and an after-merge edge or a stacked-on
    edge holds while the loop observed no merge of a pull request of its
    source. The stacked-on edge carries the branch topology that the spawn
    of this loop serves no way, so the merge condition is its stand-in order
    (machine decision 45 of the README). A semantics word that the schema
    refuses blocks nothing here, and a dangling edge reads no source: the
    flake check owns both findings. A read of the forge that fails answers
    None, and the caller decides the failure direction.
    """
    blockers = []
    for edge in campaign.get("edges") or []:
        if not isinstance(edge, dict) or str(edge.get("to") or "") != str(
            node.get("id") or ""
        ):
            continue
        source = node_of_id(campaign, edge.get("from"))
        issue = as_int((source or {}).get("issue"))
        semantics = str(edge.get("semantics") or "")
        if source is None or issue is None:
            continue
        if semantics == AFTER_FINISH:
            state = issue_open(issue, reads)
            if state is None:
                return None
            if state:
                blockers.append((issue, semantics))
        elif semantics in (AFTER_MERGE, STACKED_ON):
            if not merged_issue(issue):
                blockers.append((issue, semantics))
    return blockers


def campaign_gate(number: int) -> bool:
    """True when no campaign of the store blocks the worker start of the
    issue (issue 1006, stage 2). The gate runs inside the queue path of a
    worker event, after the readiness gate, on the webhook path and the poll
    path alike, so a blocked node parks before any spawn. An issue that no
    campaign names passes, and a node whose blockers all closed passes. A
    node that holds open blockers parks with one comment that names them, and
    no event is queued. A read that fails fails open, the standing rule of
    every read of the receiver: the leg starts, and the next trigger runs
    the gate again. The gate holds watched starts too: a person watches the
    session of the leg, but the campaign holds reviewed intent, and the cure
    of a wrong order is the re-plan of the campaign, never a start that
    violates it.
    """
    store = campaign_store()
    if store is None:
        return True
    nodes = campaign_nodes(store, number)
    if not nodes:
        return True
    reads: dict[int, bool | None] = {}
    parked = []
    for ref, campaign, node in nodes:
        blockers = node_blockers(campaign, node, reads)
        if blockers is None:
            return True
        if blockers:
            parked.append((ref, blockers))
    if parked:
        park_blocked(number, parked)
        return False
    return True


def park_blocked(number: int, parked: list) -> None:
    """Park a blocked node with one comment that names its blockers (issue
    1006, stage 2), the feedback shape of a dispatcher comment that names a
    cause. No label write sits beside the comment: the ask status names a
    wait for a human answer, and no answer of a person closes a blocker,
    because the merge of the blocker closes it, so the board carries no wait
    that an answer could not end. The comment rides the login of the agent,
    so the self-trigger rule treats it as a release of the entity, never as
    a trigger, the same shape as the readiness park.
    """
    lines = []
    for ref, blockers in parked:
        for issue, semantics in blockers:
            if semantics == AFTER_FINISH:
                reason = f"the issue {issue} is open"
            else:
                reason = (
                    f"the merge of no pull request of the issue {issue} is on record"
                )
            lines.append(
                f"the campaign {ref} holds the edge {semantics} from the issue "
                f"{issue}, and {reason}"
            )
    body = (
        f"dispatcher: the worker leg on branch ai/issue-{number} did not start, "
        "because the campaign store blocks it: " + "; ".join(lines) + ". No leg "
        "started. The blocked step: the merge of the pull request of a blocker "
        "re-evaluates this issue and queues the worker leg when no other blocker "
        "holds, and a new /loop comment on this issue runs the check again. A "
        "re-plan of the campaign lands as a push on the campaign branch."
    )
    log.error("issue %s parked by the campaign gate: %s", number, body)
    post_comment(number, body)


def merged_pull(pr: int, head: str, pull) -> None:
    """Route one closed pull request delivery of an ai/ head (issue 1006,
    stage 2): a merged pull request is the completion edge of the campaign.
    The payload carries the merged flag of the forge family and the body
    that names the linked issue, so the record and the walk cost no tea call.
    A pull request that closed unmerged records nothing, because the work of
    the blocker did not land and a closed blocker keeps its dependents
    parked until a re-plan. A body that names no issue names no node of the
    store, so the walk ends.
    """
    if not isinstance(pull, dict) or not bool(pull.get("merged")):
        return
    issue = linked_issue(str(pull.get("body") or ""))
    if issue is None:
        return
    record_merge(pr, issue, head)
    merge_edge(f"merge-{pr}", issue, head)


def merge_edge(delivery: str, issue: int, head: str) -> None:
    """Re-evaluate the dependents of one merged pull request (issue 1006,
    stage 2) and queue each one that holds no other open blocker. The walk
    reads the store, takes the node that the linked issue of the merged pull
    request names, and walks each edge that leaves the node. A dependent
    whose issue is closed names finished work, and the loop starts no leg on
    a closed entity, so the walk skips it. A dependent whose branch holds an
    open pull request runs its work already, so the walk skips it too. A
    dependent that holds another open blocker stays parked and gets no
    comment, because no start asked for it and the next blocker close
    re-evaluates it. A dependent that holds no other open blocker queues
    through the gated path of a human comment, so the readiness gate and the
    campaign gate run again on its issue, the standing gates of the drain,
    and the spool, the pace floor, and the in-flight rules carry the spawn.
    The merge record of the caller is the closed condition that the gate
    reads back, so the walk of the queue path agrees with this walk. A read
    that fails skips its dependent: a start that the merge edge queues on its
    own fails closed, where a start that a person asked for fails open.
    """
    store = campaign_store()
    if store is None:
        return
    for ref, campaign, node in campaign_nodes(store, issue):
        reads: dict[int, bool | None] = {}
        for edge in campaign.get("edges") or []:
            if not isinstance(edge, dict) or str(edge.get("from") or "") != str(
                node.get("id") or ""
            ):
                continue
            target = node_of_id(campaign, edge.get("to"))
            number = as_int((target or {}).get("issue"))
            if target is None or number is None:
                continue
            if issue_open(number, reads) is not True:
                # a closed dependent, and a dependent whose read failed: the
                # walk starts no leg on either
                continue
            linked, _head = open_ai_pull_on_branch(WORKER_BRANCH.format(n=number))
            if linked is not None:
                continue
            blockers = node_blockers(campaign, target, reads)
            if blockers is None or blockers:
                continue

            def cause(target_number, linked_pull):
                return (
                    f"The merge of the pull request of the blocker {issue} freed "
                    f"the issue {target_number} in the campaign {ref}: the store "
                    "holds no other open blocker of its node, and the branch of "
                    f"the issue already holds pull request {linked_pull}."
                )

            queue_issue_leg(
                f"{delivery}-camp-{number}",
                number,
                "merge of the pull request of a blocker",
                cause,
            )


# the borrows of the sibling modules, bound after every definition above:
# the routers of the loop call each other in cycles, so a borrow at the top
# of the module body would read a partially initialized sibling
from events import (  # noqa: E402
    WORKER_BRANCH,
    linked_issue,
    open_ai_pull_on_branch,
    post_comment,
    queue_issue_leg,
)
from spawning import main_clone, tea_read  # noqa: E402
