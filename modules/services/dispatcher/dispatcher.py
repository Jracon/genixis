#!/usr/bin/env python3
"""The dispatcher of the factory loop (issue #74, phase 4; issue #83).

One program, five entry points:

    dispatcher.py serve   the webhook receiver of the dev user on services
    dispatcher.py run     one pass over the event spool (spawn legs)
    dispatcher.py poll    the tea fallback: read gated issues, then run
    dispatcher.py prompt  print the brief of one leg, and start no leg
    dispatcher.py release free the in-flight entry of one branch at once

Vocabulary of the loop, one line per term. The reference beside this file
holds the full rule that each term serves:

    delivery        one webhook request of the forge, named by its id
    entity          one issue or pull request of the forge, by number
    event           one queued spawn order, one JSON file of events/
    leg             one agent session of the loop on one branch
    worker          the leg that works an issue and opens a pull request
    reviewer        the leg that reads a pull request and posts a verdict
    nudge           the leg that continues the open pull request of a branch
    refinement      the leg that works the brief of an issue, and writes no code
    research        the leg that records approaches of a brief, and writes no code
    research review the leg that attacks the approaches of a research record
    spawn           the start of one leg through project spawn --headless
    sweep           one pass of the run entry point over the event spool
    poll            the timed fallback that reads the forge with tea
    in-flight       the record that names the leg that holds a branch
    release         the act that frees the in-flight entries of an entity
    supersede       the recording of a delivery that a pending event displaced
    wake            the /wake first word of a final comment, with one target
    wake bound      the per-pair limit of agent wakes before a human act
    wake hold       the parked entry of a dead session, kept for its comment
    breed bound     the per-entity limit of agent-chained transitions
    red gate        a failed machine gate on the head of an open ai/ pull
    stall report    the comment that names a leg with no transcript write
    stop-fail       the comment that names a session that a stop could not end
    status labels   the status/ family: rough, ask, ready, report, verified
    ask status      the label that names a wait for a human answer
    needs-owner     the label that marks a thread that a person must act on
    readiness gate  the check of the six Readiness lines before a worker
    windowed        the leg kind whose prompts a person answers in the view
    serving trunk   the base branch of a leg, named by the clone config
    envelope        the JSON answer of a spawn, with its exit code
    self-trigger    the rule that a comment of the agent login starts no leg
    pace            the spacing floor of one spawn attempt per sweep pass
    state directory the home of every JSON record this program reads

A citation names where its fact lives: issue #N resolves on the issues of
the forge of this repository, and machine decision N resolves in the
numbered Machine decisions section of the README beside this file.

The receiver only verifies, filters, and enqueues an event file. The run
pass turns each event into one leg through the same CLI that the owner
could type: project spawn --headless. The phase 3 binary answers with one
JSON envelope and an exit code; this program parses both.

Security note: this file is part of the security spine of the repository
(standing principle 7 of issue #74). It runs as the dev user on services
and holds no secret except the path of the webhook token file. It writes
only inside its state directory and only through `project`, `git`, and
`tea comments add`.
"""

from __future__ import annotations

import fcntl
import hashlib
import hmac
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TypeVar

# the record types of the state directory sit beside this file, so the
# runtime import resolves through the script directory
from records import (
    BreedgateState,
    EnvelopeMeta,
    EventRecord,
    InflightEntry,
    InflightState,
    LabelRecord,
    LabelsState,
    LegRuntime,
    LinkState,
    PaceRecord,
    PollCursor,
    PollCiSeen,
    RedgateState,
    SessionsState,
    SpawnEnvelope,
    SpawnRequest,
    StopfailRecord,
    StopfailState,
    WakegateState,
    WakeholdRecord,
    WakeholdState,
)

log = logging.getLogger("dispatcher")

T = TypeVar("T")

# the receiver is threaded, so the state files of one process share this
# lock; sweeps of other processes share the file lock of SweepLock instead
state_lock = threading.Lock()

AGENT_LOGIN = os.environ.get("DISPATCHER_AGENT_LOGIN", "claude-bot")
REPO = os.environ.get("DISPATCHER_REPO", "jracon/genixis")
# the marker of the instance that serves this repository (issue 773): one
# instance serves one repository (machine decision 25), and this repository
# is the repository of the factory itself. The prompts of this instance
# alone name the machine gate commands of this repository. The prompts of
# every other instance name no gate command of genixis, because a produced
# project gates its legs with the commands of the project, which the
# factory skill rules and the AGENTS.md of the project names. The prompts
# read no gate command from the project, so a produced project that wants
# its gates named in the leg prompt has no route today (machine decision
# 41 of the README)
FACTORY_REPO = REPO == "jracon/genixis"
COMMAND_PREFIX = os.environ.get("DISPATCHER_COMMAND_PREFIX", "/loop")
# the command that starts a watched leg (issue #470, option C; the split
# into its own command is issue #525): the first word of the comment, the
# same grammar as the loop command. The word behind /loop that the windowed
# route of issue #470 reserved is gone: a command of the loop takes no word
# arguments, each variant is its own command
WATCH_COMMAND = os.environ.get("DISPATCHER_WATCH_COMMAND", "/watch")
# the word of the prompt entry point, which prints the brief of a watched
# leg for a hand spawner: the command word without its slash
WATCH_WORD = WATCH_COMMAND.lstrip("/")
AI_PREFIX = "ai/"
WORKER_BRANCH = "ai/issue-{n}"
REVIEWER_PREFIX = "ai/review-"
REVIEWER_BRANCH = REVIEWER_PREFIX + "{n}"
# the research branch of one issue (issue 631, stage 2): the research leg and
# its adversarial review work it beside the worker branch of the same issue,
# because the owner ruled no hard gate sits before the worker, so the record
# and the implementation run in parallel. The branch also isolates the
# release: a comment of the agent login frees the entries of the research
# branches of an entity only when it carries the research mark, so the record
# of the research never stops the worker mid-run
RESEARCH_PREFIX = "ai/research-"
RESEARCH_BRANCH = RESEARCH_PREFIX + "{n}"

PROJECT_DIR = os.environ.get("DISPATCHER_PROJECT", "genixis")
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
WORKER_PLAN = os.environ.get("DISPATCHER_WORKER_PLAN", "zai")
REVIEWER_PLAN = os.environ.get("DISPATCHER_REVIEWER_PLAN", "zai")
# dontAsk turns a command that no rule allows into a denial the leg sees, so
# it comments that it is blocked and stops. acceptEdits would hang the leg at
# a prompt no person answers. bypassPermissions follows only when the sandbox
# probes of phase 5 of issue 74 pass (see the machine decisions of the README).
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

TEA = os.environ.get("DISPATCHER_TEA", "tea")
PROJECT_BIN = os.environ.get("DISPATCHER_PROJECT_BIN", "project")
GIT = os.environ.get("DISPATCHER_GIT", "git")
CLAUDE = os.environ.get("DISPATCHER_CLAUDE", "claude")
# each spawn runs inside a transient scope of the user manager, so the
# background-session machinery that the spawn starts (the shared claude
# daemon and its bg-spare pool, issue #93) lands beside the receiver unit
# instead of inside its cgroup. --scope runs the command as a direct child
# that inherits this environment and whose exit code comes back (both per
# the systemd-run man page), --collect removes the scope when it ends,
# --quiet keeps the unit banner off stderr, and --expand-environment=no
# leaves the prompt bytes alone: with --scope, systemd-run itself expands
# ${VARIABLE} in the arguments, and a prompt must never depend on that
SYSTEMD_RUN = os.environ.get("DISPATCHER_SYSTEMD_RUN", "systemd-run")
SCOPE_PREFIX = [
    SYSTEMD_RUN,
    "--user",
    "--scope",
    "--collect",
    "--quiet",
    "--expand-environment=no",
]

# ---------------------------------------------------------- the sandbox tier

# the sandbox tier of issue 607 (section S of issue 393): each spawned leg
# runs inside an instance of the leg-unit template of the tier, on the
# system manager, whose properties the tier module authored
# (modules/services/sandbox-tier.nix). The tier knob is the environment of
# the receiver units (dispatcher.nix, DISPATCHER_TIER): without it every
# spawn runs on the plain scope of the code before the tier, so the loop
# keeps working on a host without the tier, and the missing knob degrades
# to the unbounded state that the probe harness quotes. The unit properties
# never travel through a spawn call: a transient-unit spawn passes its
# properties beside the unit name in one authorized call, so a polkit
# delegation scoped to unit names could not stop a caller from smuggling
# any property, above all User=, into a leg-named unit. StartUnit carries
# no properties, so the dispatcher starts the root-authored template
# instance and passes only the per-spawn argv and env, which ride the
# request file that the ExecStart of the template reads
# (modules/services/dispatcher/leg-run.py)
TIER = bool(os.environ.get("DISPATCHER_TIER"))
# the project segment of the leg template names: one template pair per
# dispatcher instance lives on the system manager, each pair bound to the
# project root of its instance (modules/services/sandbox-tier.nix, generated
# from lib/dispatcher-instances.nix), so the spawn names the template whose
# bounds carry this instance's project. The segment is the sanitized
# DISPATCHER_PROJECT: every character outside the polkit charset of the tier
# (letters, digits, underscore) is dropped, so the name stays inside the
# grant whatever the env carries
PROJECT_UNIT_SEGMENT = re.sub(r"[^A-Za-z0-9_]", "", PROJECT_DIR)
# the per-leg state under the project root: the config directory of the
# harness of the leg (CLAUDE_CONFIG_DIR), the socket of its agent, and the
# request file of the spawn. The checkout carve-out of the unit covers the
# whole project root, so no extra bound carries the directory
LEG_STATE_ROOT = Path(
    os.environ.get(
        "DISPATCHER_LEG_STATE",
        str(Path.home() / "projects" / PROJECT_DIR / ".claude-legs"),
    )
)
# the hardcoded root of the harness daemon socket dirs (issue 633): the
# bundle of the harness joins this root, cc-daemon-<uid>, and the first
# eight hex chars of the sha256 of the config directory into one path, and
# it honors no variable for the root, so the socket placement of a leg meets
# the harness there. The env override serves the stub harness, which writes
# nothing outside its temporary directory
DAEMON_TMP_ROOT = Path(os.environ.get("DISPATCHER_DAEMON_TMP_ROOT", "/tmp"))
# the git transport of a leg inside the tier: no file of ~/.ssh is visible,
# so ssh takes its options from the command line, its key from an agent that
# the dispatcher starts with the push key alone, and its host pin from the
# committed known_hosts file of the checkout. The transport connects by the
# name of the forge ssh host: the ssh port of the forge is the publish of
# its container, the publish DNATs every connect to the container address,
# and the allow list of a leg unit names that address, so the name route
# answers inside the tier (issue 658, modules/services/sandbox-tier.nix)
PUSH_KEY = os.environ.get("DISPATCHER_PUSH_KEY", "")
FORGE_HOST = os.environ.get("DISPATCHER_FORGE_HOST", "forgejo.local.jracon.xyz")
FORGE_SSH_HOST = os.environ.get("DISPATCHER_FORGE_SSH_HOST", "services")
FORGE_SSH_PORT = os.environ.get("DISPATCHER_FORGE_SSH_PORT", "222")
# the committed known_hosts file of the forge, as the checkout of this
# repository carries it (modules/programs/cli/forge-known-hosts). The path
# is computed from PROJECT_DIR, which is the project dir of one dispatcher
# instance (machine decision 25): the checkout of a produced project carries
# no such file, so DISPATCHER_KNOWN_HOSTS replaces the path when the unit
# sets it, and that instance reads the committed copy of this repository's
# checkout, because both repositories ride the same forge container and the
# same host key (lib/dispatcher-instances.nix)
FORGE_KNOWN_HOSTS = Path(
    os.environ.get(
        "DISPATCHER_KNOWN_HOSTS",
        str(
            Path.home()
            / "projects"
            / PROJECT_DIR
            / "main"
            / "modules"
            / "programs"
            / "cli"
            / "forge-known-hosts"
        ),
    )
)
SSH_ADD_BIN = os.environ.get("DISPATCHER_SSH_ADD", "ssh-add")
SYSTEMCTL_BIN = os.environ.get("DISPATCHER_SYSTEMCTL", "systemctl")


def leg_slug(branch: str) -> str:
    """The unit-safe form of a branch name: every character that a systemd
    unit name refuses becomes a hyphen.
    """
    return re.sub(r"[^A-Za-z0-9]", "-", branch).strip("-") or "leg"


def leg_state_dir(branch: str) -> Path:
    """The state directory of one branch, below the leg state root."""
    return LEG_STATE_ROOT / leg_slug(branch)


def daemon_socket_hash(config_dir: str) -> str:
    """The name of the socket directory of one config directory, as the
    harness derives it: the first eight hex chars of the sha256 of the
    directory string (the bundle of the harness, the hash function beside
    the socket path builder; issue 633).
    """
    return hashlib.sha256(config_dir.encode("utf-8")).hexdigest()[:8]


def daemon_socket_paths(config_dir: str) -> tuple[Path, Path]:
    """The two halves of the socket placement of one leg (issue 633). The
    socket directory of the leg state is the bind source that the leg-unit
    template instance on the system manager mounts over the hardcoded
    daemon root of the harness, and the link beside it is the path that
    the attach of the view window and every claude call of the dispatcher
    resolve on the host: both namespaces then resolve one socket path to
    one inode. The link carries the name that the harness itself derives,
    so it answers the path that the harness computes, and one config
    directory owns one link.
    """
    socket_dir = Path(config_dir).parent / "daemon-socket"
    link = DAEMON_TMP_ROOT / f"cc-daemon-{os.getuid()}" / daemon_socket_hash(config_dir)
    return socket_dir, link


def prepare_daemon_socket(config_dir: str) -> None:
    """Rebuild the socket directory of one leg and link it into the daemon
    root of the harness, before the unit starts (issue 633). The harness
    builds the control socket path of the per-config-directory supervisor
    from the uid alone, and honors no variable for the root, so PrivateTmp
    puts that path into the private tmp of the unit, where no attach
    reaches it, and the stall recovery of the attach then replaces the
    supervisor from the tmux pane and moves the session out of the cgroup
    of the unit. The rebuild answers the other half: a supervisor of a
    previous run that died without its own cleanup leaves its socket file
    behind, and a fresh supervisor could refuse to bind the path. The link
    may dangle until the supervisor binds: the spawn opens the view window
    only after the envelope, and the supervisor binds its socket before the
    envelope.
    """
    socket_dir, link = daemon_socket_paths(config_dir)
    target = socket_dir / daemon_socket_hash(config_dir)
    link.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    socket_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(mode=0o700)
    if link.is_symlink() or link.is_file():
        link.unlink()
    elif link.is_dir():
        shutil.rmtree(link)
    link.symlink_to(target)


def remove_daemon_socket_link(config_dir: str) -> None:
    """Remove the host-side link of one leg, after the supervisor it serves
    stopped (issue 633). The link is the only host-side artifact of the
    socket placement, and the removal reads the target before it unlinks,
    so a link that another leg owns stays untouched.
    """
    socket_dir, link = daemon_socket_paths(config_dir)
    target = socket_dir / daemon_socket_hash(config_dir)
    if link.is_symlink() and Path(os.readlink(link)) == target:
        link.unlink()


def remove_stale_agent_socket(agent_socket: str) -> None:
    """Remove a leftover socket file of the leg agent, before the spawn
    starts the agent unit (issue 678). ssh-agent unlinks its socket path at
    a clean exit, but an unclean stop of the leg or of the host leaves the
    file on disk, and ssh-agent refuses to bind a path that exists, so one
    stale file failed every later spawn of the branch. A live agent of a
    leftover keeps serving through its open socket, and the pre-spawn stop
    that follows the preparation ends it, so the unlink of the path costs
    it nothing.
    """
    Path(agent_socket).unlink(missing_ok=True)


def prepare_leg_runtime(branch: str) -> LegRuntime | None:
    """Build the per-leg state of one branch for a sandboxed spawn, or answer
    None when the tier is off. The config directory of the harness
    (CLAUDE_CONFIG_DIR) is the heart of the runtime: the supervisor of the
    background sessions runs one instance per config directory, so each leg
    gets its own supervisor inside its own unit, and the sessions of the leg
    land in the cgroup of that unit (the harness docs, Where state is
    stored). The dispatcher copies the live user layer into the directory
    before each spawn — the settings, the instructions, the onboarding state
    — because the config directory holds the whole harness state, and a
    fresh directory would start the session with no allow rules and no forge
    hook. The skills tree is a symlink, so one copy serves every leg. Each
    copy of the settings and the instructions lands writable, whatever mode
    its source holds: a mode-propagating copy of a store-backed source
    leaves a read-only file behind, and the next spawn of the branch cannot
    rewrite it. The trust of the worktree is seeded into the config state
    on every spawn, because a session of the tier answers no trust dialog
    and the harness refuses an untrusted working directory (see
    seed_workspace_trust).
    """
    if not TIER:
        return None
    base = leg_state_dir(branch)
    config = base / "config"
    config.mkdir(parents=True, exist_ok=True)
    live = Path.home() / ".claude"
    for name in ("settings.json", "CLAUDE.md"):
        source = live / name
        if source.is_file():
            destination = config / name
            # the live layer holds store-backed files without the
            # owner-write bit, and shutil.copy2 propagates the mode of
            # its source: the copy of the first spawn of a branch lands
            # read-only, and every later spawn of the branch dies on
            # PermissionError at this line (issue 607). Remove the
            # destination first, whatever mode it holds, and copy the
            # content alone, so the copy lands writable on every spawn.
            destination.unlink(missing_ok=True)
            shutil.copyfile(source, destination)
    onboarding = Path.home() / ".claude.json"
    if onboarding.is_file() and not (config / ".claude.json").exists():
        # the onboarding state of the user as the base of a fresh leg
        # config, copied once and kept after, so the state that the
        # harness writes itself survives the release. The file sits
        # beside the config directory of the user, not inside it: the
        # harness reads <config>/.claude.json under CLAUDE_CONFIG_DIR
        # and ~/.claude.json without it (issue 607, the record of
        # 2026-11-21 14:10: the copy read ~/.claude/.claude.json, a
        # path that never exists, so no leg config ever gained the
        # onboarding state of the user)
        shutil.copy2(onboarding, config / ".claude.json")
    seed_workspace_trust(config, leg_worktree(branch))
    skills = live / "skills"
    if skills.is_dir() and not (config / "skills").exists():
        (config / "skills").symlink_to(skills)
    prepare_daemon_socket(str(config))
    remove_stale_agent_socket(str(base / "agent.sock"))
    return {
        "base": str(base),
        "config_dir": str(config),
        "agent_socket": str(base / "agent.sock"),
    }


def leg_worktree(branch: str) -> str:
    """The working directory of the session of one branch, as the harness
    canonicalizes it. The claim of the project tool builds the worktree at
    the branch with every slash as a hyphen under the project root, the
    spawn runs the session there, and the trust gate of the harness reads
    the record of exactly that path, so the dispatcher derives it the same
    way. The harness resolves the directory through the real path before it
    reads the record; a worktree that the first spawn of a branch has not
    created yet resolves through its deepest existing ancestor, which the
    created worktree then matches, because no symlink sits under the
    project root.
    """
    worktree = Path.home() / "projects" / PROJECT_DIR / branch.replace("/", "-")
    return os.path.realpath(worktree)


def seed_workspace_trust(config: Path, worktree: str) -> None:
    """Seed the workspace trust of one worktree into the harness state of
    the leg config, before the spawn (issue 607, the records of 2026-11-21
    14:10 and 14:44). A session of the tier answers no trust dialog, and
    the harness refuses an untrusted working directory in that mode, so
    the dispatcher writes the record that an accepted dialog would write:
    projects[worktree].hasTrustDialogAccepted, merged into the state the
    config holds, the same merge the harness applies itself. The seed runs
    on every spawn, because the harness rewrites the file beside a leg and
    a rewrite that predates the trust of the worktree leaves it untrusted
    again. It also covers the backup directory: the harness names the
    newest backup of a lost config file as the restore source, so a
    restore must land on a state that already holds the trust. A backup
    that holds no JSON object keeps its bytes, because the config file
    beside it carries the seed. The socket directory of the supervisor is
    the last piece of the runtime: the prepare rebuilds it and links it
    into the daemon root of the harness, so the attach of the view window
    reaches the supervisor across the namespace of the unit (see
    prepare_daemon_socket).
    """
    paths = [config / ".claude.json"]
    paths += sorted((config / "backups").glob(".claude.json.backup.*"))
    for path in paths:
        state: dict = {}
        try:
            with open(path, encoding="utf-8") as handle:
                loaded = json.load(handle)
        except (OSError, ValueError):
            loaded = None
        if isinstance(loaded, dict):
            state = loaded
        elif path != paths[0]:
            continue
        projects = state.get("projects")
        if not isinstance(projects, dict):
            projects = {}
            state["projects"] = projects
        entry = projects.get(worktree)
        if not isinstance(entry, dict):
            entry = {}
            projects[worktree] = entry
        entry["hasTrustDialogAccepted"] = True
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(state, handle, indent=2)
            handle.write("\n")


def start_leg_agent(unit: str, runtime: LegRuntime) -> str:
    """Start the ssh agent of one leg and load the push key into it. The
    agent runs in its own leg-agent template instance on the system manager
    (modules/services/sandbox-tier.nix), so the release stops it with one
    systemctl call and no pid bookkeeping. The key load retries, because
    the unit start returns before the agent binds its socket. The answer is
    the empty string on success, and otherwise the cause of the failed
    phase: the phase name and the error line that the journal holds, so the
    spawn threads it into the failure comment of the leg (issue 621).
    """
    if not PUSH_KEY or not Path(PUSH_KEY).is_file():
        line = f"push key {PUSH_KEY} is missing, so a sandboxed leg cannot push"
        log.error("%s", line)
        return f"The agent unit start failed: {line}"
    try:
        result = subprocess.run(
            [SYSTEMCTL_BIN, "start", unit],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as err:
        line = f"agent unit of {unit} did not start: {err}"
        log.error("%s", line)
        return f"The agent unit start failed: {line}"
    if result.returncode != 0:
        line = (
            f"agent unit of {unit} failed to start: "
            f"{(result.stderr or '').strip()[:200]}"
        )
        log.error("%s", line)
        return f"The agent unit start failed: {line}"
    env = dict(os.environ)
    env["SSH_AUTH_SOCK"] = runtime["agent_socket"]
    for _ in range(20):
        try:
            result = subprocess.run(
                [SSH_ADD_BIN, PUSH_KEY],
                capture_output=True,
                text=True,
                timeout=10,
                env=env,
            )
        except (OSError, subprocess.SubprocessError) as err:
            line = f"ssh-add of the push key failed: {err}"
            log.error("%s", line)
            return f"The ssh-add handshake failed: {line}"
        if result.returncode == 0:
            return ""
        time.sleep(0.2)
    line = "ssh-add of the push key never answered: the agent did not come up"
    log.error("%s", line)
    return f"The ssh-add handshake failed: {line}"


def git_ssh_command() -> str:
    """The ssh command of a sandboxed leg: no config file (-F /dev/null, so
    nothing of ~/.ssh applies), the user and port of the forge, the host key
    pinned through a HostKeyAlias that names the bracketed host:port token
    of the committed line, because the alias replaces the lookup name alone
    and carries no port on its own (issue 644), and batch mode, so no
    prompt can hang a headless fetch. The connect target stays the name of
    the forge ssh host: the publish of the port DNATs every connect to the
    container address of the forge, the allow list of a leg unit names that
    address, so the name route answers inside the tier (issue 658).
    """
    return (
        f"ssh -F /dev/null -p {FORGE_SSH_PORT} -o User=git "
        f"-o 'HostKeyAlias=[{FORGE_HOST}]:{FORGE_SSH_PORT}' "
        f"-o StrictHostKeyChecking=yes "
        f"-o BatchMode=yes -o UserKnownHostsFile={FORGE_KNOWN_HOSTS}"
    )


def leg_unit_environment(runtime: LegRuntime) -> list[str]:
    """The env entries of the request file of a leg: the per-leg harness
    config directory, the agent socket with the ssh command and the remote
    rewrite that carry the git transport, and the PATH and TMUX_TMPDIR of
    the dispatcher, which a service unit does not inherit from its caller
    (systemd.exec(5), the environment of a service): without them the spawn
    finds neither its tools nor the tmux socket of the view window. The
    proxy variables and the toolchain homes of the tier ride the template
    instead (modules/services/sandbox-tier.nix, proxyEnvironment), because
    the tier owns them.
    """
    environment = [
        f"CLAUDE_CONFIG_DIR={runtime['config_dir']}",
        f"SSH_AUTH_SOCK={runtime['agent_socket']}",
        f"GIT_SSH_COMMAND={git_ssh_command()}",
        "GIT_CONFIG_COUNT=1",
        f"GIT_CONFIG_KEY_0=url.ssh://git@{FORGE_SSH_HOST}/{REPO}.git.insteadOf",
        f"GIT_CONFIG_VALUE_0=ssh://git@{FORGE_HOST}/{REPO}.git",
    ]
    for name in ("PATH", "TMUX_TMPDIR"):
        value = os.environ.get(name, "")
        if value:
            environment.append(f"{name}={value}")
    return environment


def teardown_leg_runtime(entry: InflightEntry | LegRuntime | None, branch: str) -> None:
    """End the sandbox half of one leg after its session stopped: the
    supervisor of the leg (one instance per config directory) stops, so the
    cgroup of the template instance empties and the manager collects the
    unit, and the agent unit stops with one systemctl call. The daemon stop
    speaks to the supervisor through the host-side link of the socket
    placement (issue 633), so the link goes after the stop, and the stop of
    the units follows the removal. The entry is the in-flight record of the
    leg or the runtime of a spawn that never answered, and both carry the
    config directory and the units; an entry of the code before the tier
    holds none of the keys, so each step is optional.
    """
    config_dir = str((entry or {}).get("config_dir") or "")
    if config_dir:
        env = dict(os.environ)
        env["CLAUDE_CONFIG_DIR"] = config_dir
        try:
            subprocess.run(
                [CLAUDE, "daemon", "stop"],
                capture_output=True,
                text=True,
                timeout=60,
                env=env,
            )
        except (OSError, subprocess.SubprocessError) as err:
            log.warning("daemon stop of branch %s failed: %s", branch, err)
        remove_daemon_socket_link(config_dir)
    for unit in (entry or {}).get("units") or []:
        try:
            subprocess.run(
                [SYSTEMCTL_BIN, "stop", unit],
                capture_output=True,
                text=True,
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError) as err:
            log.warning("unit stop of %s failed: %s", unit, err)


def claude_env(entry: InflightEntry | None) -> dict:
    """The environment that reaches the harness of one leg from outside its
    unit: every claude call of the dispatcher — the stop of a release, the
    liveness listing, the fallback session listing — must speak to the
    supervisor of that leg, and the config directory names it.
    """
    config_dir = str((entry or {}).get("config_dir") or "")
    env = dict(os.environ)
    if config_dir:
        env["CLAUDE_CONFIG_DIR"] = config_dir
    return env


BIND = os.environ.get("DISPATCHER_BIND", "10.88.0.1")
PORT = int(os.environ.get("DISPATCHER_PORT", "8741"))
SECRET_FILE = os.environ.get("DISPATCHER_WEBHOOK_SECRET_FILE", "")
# the socket timeout of one receiver connection. A real delivery sends its
# whole body at once and stays far below the default. A client that sends
# no data for this long loses its thread, so a stalled connection cannot
# pin the threads of the receiver.
READ_TIMEOUT = float(os.environ.get("DISPATCHER_READ_TIMEOUT", "10"))
# the total time one request may hold its thread, from the accepted
# connection to the written reply. The socket timeout above bounds each
# read alone: a client that sends one byte at a time keeps every read
# under it and still holds the thread (issue #97). This deadline cuts
# such a connection whatever its sending pattern. The work after the
# reply, the spawn and its retries, sits outside the deadline and inside
# the spawn timeout.
REQUEST_TIMEOUT = float(os.environ.get("DISPATCHER_REQUEST_TIMEOUT", "30"))
STATE_DIR = Path(
    os.environ.get(
        "DISPATCHER_STATE_DIR", os.path.expanduser("~/.local/state/dispatcher")
    )
)

# a leg that started longer ago than this is treated as crashed, so a new
# event may start a fresh leg on the same branch (recovery after a crash)
INFLIGHT_TTL = int(os.environ.get("DISPATCHER_INFLIGHT_TTL", str(2 * 3600)))
# the stall grace of a leg (issue #665): the time past which a plain session
# that the harness reports working and that wrote no progress releases its
# entry, with one comment on its entity. The transcript of the session is
# the progress signal, so a live leg on a long step keeps its budget, and
# the grace bounds the block of a hung call below the ttl. The knob is read
# at import time, like every knob of this module
STALL_GRACE = int(os.environ.get("DISPATCHER_STALL_GRACE", str(30 * 60)))
# the first words of the stall report (issue #665): the comment that the
# release of a stalled leg posts on its entity. The report rides the login
# of the agent, so the self-trigger rule must skip it: the report names the
# block of the predecessor, and the same pass spawns the replacement leg of
# the entity, whose entry a release would stop
STALL_MARK = "dispatcher: the leg session "
# the first words of a stop-failure report (issue #696): the comment that the
# release of a leg session posts on its entity when the stop of the session
# fails, and the comment that names the exception when a comment of the agent
# login releases in-flight entries of the same entity under such a record.
# Both ride the login of the agent, so the self-trigger rule must skip them:
# both name a session that the dispatcher released, and a release on either
# report would stop the successor leg of that session together with its
# session
STOPFAIL_MARK = "dispatcher: the stop of a leg session "
# a red gate starts a nudge leg with a bound (issue #110): at most this many
# red-gate nudge legs per pull request while the gate stays red. The next red
# gate after the bound comments on the pull request and names the owner, and
# no further leg starts on its own. The bound stops a loop of push and fail.
REDGATE_LIMIT = int(os.environ.get("DISPATCHER_REDGATE_LIMIT", "2"))
# the wake command of the loop (issue #525): the first word of the final
# comment of a leg, the comment that releases the in-flight entries of its
# entity. The command takes no arguments and names no target: the released
# entry carries the routing. A released reviewer branch wakes the worker
# nudge of the same pull request; a released worker or nudge branch wakes
# the issue that the Refs keyword of the branch's open pull request names.
# The self-trigger rule narrows to this word: every other agent comment
# still starts nothing
WAKE_COMMAND = os.environ.get("DISPATCHER_WAKE_COMMAND", "/wake")
# the bound of the wake, the red-gate rule as the template (issue #525): at
# most this many agent wakes per entity pair, waker entity to woken entity,
# until a human act resets. A wake past the bound comments on the entity
# that carried the command, names the owner, sets the needs-owner label,
# and starts no leg. A human comment on either entity of the pair, or the
# closure of its pull request, clears the pair and removes the label. The
# count records a queued wake, not a spawned one
WAKE_LIMIT = int(os.environ.get("DISPATCHER_WAKE_LIMIT", "2"))
# the wake hold (issue #612): the seconds that the dead-session release keeps
# a freed entry parked for the wake rule. The final comment of a leg and the
# end of its session are two events: the webhook of the forge delivers the
# comment seconds after the session ends, and the poll fallback reads it on
# its two-minute timer, so a sweep pass inside that window releases the entry
# before the comment lands. The parked entry answers the first comment of the
# agent login on the entity, and a record older than this window answers
# nothing, so a late stray comment wakes no leg. Ten minutes cover the
# delivery window and several passes of the slowest timer of the dispatcher
WAKE_HOLD = int(os.environ.get("DISPATCHER_WAKE_HOLD", str(10 * 60)))
# the stop-failure window (issue #696): the seconds that a released session
# whose stop failed stays on record. The session can finish its turn at the
# timeout of its hung call and post its final comment, and that comment
# releases the in-flight entries of its entity like every comment of the agent
# login, so each release of the entity inside the window posts one comment
# that names the exception. The window equals the in-flight TTL, the standing
# bound of the loop for a leg past its end. The knob is read at import time,
# like every knob of this module
STOPFAIL_HOLD = int(os.environ.get("DISPATCHER_STOPFAIL_HOLD", str(2 * 3600)))
# the label of a thread that the loop stopped and a person must act on
# (issue #525): the dispatcher sets it when a wake bound trips, and the
# human act that resets the bound removes it
NEEDS_OWNER_LABEL = os.environ.get("DISPATCHER_NEEDS_OWNER_LABEL", "needs-owner")
# the status family of the loop (issue 631): the rough status starts a
# refinement leg on any issue content, the ready status runs the readiness
# gate and the command-comment path, the ask status names a wait for a human
# answer, and the report label is the one that a leg writes for an open pull
# request. The five sit in the exclusive status scope of the forge, and the
# human-only names stay in forge.humanLabels, so a label change of the agent
# login can write no edge label; the ask status, the report label, and the
# confirmation label trigger nothing. The units set nothing: the code default
# is the deployment value
ROUGH_LABEL = os.environ.get("DISPATCHER_ROUGH_LABEL", "status/needs-spec")
READY_LABEL = os.environ.get("DISPATCHER_READY_LABEL", "status/agent-ready")
INPUT_LABEL = os.environ.get("DISPATCHER_INPUT_LABEL", "status/needs-input")
REPORT_LABEL = os.environ.get("DISPATCHER_REPORT_LABEL", "status/needs-review")
# the bound of the agent-chained starts (issue 631, stage 2), the wake bound
# as the template: at most this many fired transitions of the agent on one
# entity until a human act resets. The count records the fired transition,
# not the legs it queues, so one clean chain of an issue spends one count on
# the final refinement and one on the review of its research record, and the
# default of two admits exactly one chain per human act. A transition past
# the bound comments on the entity, names the owner, sets the needs-owner
# label, and starts no leg. A human comment on the entity, the closure of
# its pull request, and a person-set label edge reset the bound, the reset
# that a human comment carries. The units set nothing: the code default is
# the deployment value
BREED_LIMIT = int(os.environ.get("DISPATCHER_BREED_LIMIT", "2"))
# the research mark (issue 631, stage 2): the first word of the record
# comment of a research leg and of the verdict comment of its adversarial
# review, the grammar of the wake command. The marked comment of the agent
# login frees the research entries of its entity and nothing else, and a
# freed entry of the research kind starts one adversarial review inside the
# breed bound. The mark rides the login of the agent, so the sender check of
# the comment rule comes first and a person writing the word starts nothing
RESEARCH_MARK = os.environ.get("DISPATCHER_RESEARCH_MARK", "/research")
# the conclusion words of a gate delivery. A status delivery of the forge
# family (api.CommitStatusPayload: sha, state, context, repository, sender)
# carries them in state, with the words pending, success, error, failure. A
# workflow run delivery of this forge carries them in run.status, with the
# words blocked, cancelled, failure, running, skipped, success, waiting
RED_STATE = "failure"
GREEN_STATE = "success"
# the action word of the workflow run delivery of this forge: the run ended,
# so run.status holds the conclusion of the run
RUN_COMPLETED = "run_completed"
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
# one sweep pass starts at most one leg, and no pass starts a leg within this
# many seconds of the last start (issue #225): a burst of deliveries must not
# start a burst of legs. The sweep timer (one minute) drains queued events one
# leg per pass. The pace records an attempt, also one that fails at the fetch
# or the spawn, so the floor stays honest about how often the loop tried.
SPAWN_SPACING = float(os.environ.get("DISPATCHER_SPAWN_SPACING", "60"))
# the fetch of the clone before each spawn (issue #100) has its own limit:
# it runs before the spawn, so the two together must stay inside the
# patience of one sweep
FETCH_TIMEOUT = int(os.environ.get("DISPATCHER_FETCH_TIMEOUT", str(120)))
PROCESSED_RETENTION_DAYS = 14
BODY_LIMIT = 1 << 20

# the link keyword of the factory loop (issue #356, L7): a closing keyword
# names the issue that a pull request solves, and Refs names the issue of a
# composition flow, whose pull request must not close it (the merge policy of
# the factory skill). The link reader accepts both, because links.json and
# the entity payload resolve the linked issue either way
LINK_KEYWORD = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd]?)?|resolve[sd]?|refs?)\s+#(\d+)", re.IGNORECASE
)

# the Refs keyword alone (issue #525): the wake target of a released worker
# or nudge branch is the issue that a Refs keyword names, never the issue of
# a closing keyword. A closing keyword names the work of the same branch,
# while Refs names the next stage of a composition flow
REFS_KEYWORD = re.compile(r"\brefs?\s+#(\d+)", re.IGNORECASE)

# the readiness gate (issue #356, L2): a worker leg starts only on an issue
# whose brief answers each ambiguity class of the readiness protocol of the
# factory skill, or marks the class not applicable with its answerer named.
# The answers live in the body of the issue, one plain line per class:
#     Readiness A: <answer>
#     Readiness C: not applicable by <login>
# A not-applicable that names no answerer counts as unanswered, because the
# record must hold who dismissed the class (issue #356, L12)
# Every whitespace run of the pattern stops at the line end (issue #409), so
# a match never reaches into the line below: an empty Readiness line holds
# no match, and it counts as its own unanswered class
READINESS_LINE = re.compile(
    r"^[^\S\n]*readiness[^\S\n]+([a-f])[^\S\n]*:[^\S\n]*(\S.*?)[^\S\n]*$",
    re.IGNORECASE | re.MULTILINE,
)
# A whole answer of the word seeded counts as no answer (issue #566): the
# word names the seeded empty line of the protocol, so the gate reads the
# form of that one word and no other content of an answer
SEEDED_ANSWER = re.compile(r"^seeded$", re.IGNORECASE)
NOT_APPLICABLE = re.compile(r"^not[\s-]+applicable\b", re.IGNORECASE)
ANSWERER = re.compile(r"\bby\s+(\S+)", re.IGNORECASE)
READINESS_CLASSES = {
    "a": "reference and product",
    "b": "oracle",
    "c": "basis",
    "d": "materials",
    "e": "build rules",
    "f": "loop contract",
}


def state_path(*parts: str) -> Path:
    """The path of one file under the state directory."""
    return STATE_DIR.joinpath(*parts)


def init_state() -> None:
    """Create the three state directories of the loop."""
    for name in ("events", "processed", "failed"):
        state_path(name).mkdir(parents=True, exist_ok=True)


def load_json(path: Path, default: T) -> T:
    """Read one JSON file, or the default when the file holds none or the read fails."""
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def store_json(path: Path, payload) -> None:
    """Write one JSON file through a temp file, so a reader sees the old state or the new one."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=1, sort_keys=True)
        handle.write("\n")
    os.replace(tmp, path)


def read_secret() -> bytes:
    """Read the shared secret of the webhook receiver."""
    with open(SECRET_FILE, encoding="utf-8") as handle:
        return handle.read().strip().encode()


def label_names(labels) -> list[str]:
    """Accept both label forms a payload can carry: a name, or an object."""
    names = []
    for label in labels or []:
        if isinstance(label, str):
            names.append(label)
        elif isinstance(label, dict) and "name" in label:
            names.append(label["name"])
    return names


def ref_name(ref) -> str:
    """Accept both ref forms a payload can carry: a name, or an object."""
    if isinstance(ref, str):
        return ref
    if isinstance(ref, dict):
        return ref.get("ref", "")
    return ""


def linked_issue(body: str):
    """Return the issue number that a link keyword names, or None. A link
    keyword is a closing keyword or the Refs keyword of a composition flow
    (issue #356, L7): the number feeds links.json and the entity payload
    either way, and the forge closes the issue only on a closing keyword.
    """
    if not body:
        return None
    match = LINK_KEYWORD.search(body)
    return int(match.group(1)) if match else None


def is_loop_command(body: str) -> bool:
    """True when the first word of the body is the loop command. The prose of
    the answer may sit on the same line, on later lines, or nowhere: every
    whitespace run separates words, so a newline after the command separates
    like a space (the silent delivery of issue #387). A word that only starts
    with the command, for example /loopnow, is no command.
    """
    words = body.split()
    return bool(words) and words[0].lower() == COMMAND_PREFIX.lower()


def is_watch_command(body: str) -> bool:
    """True when the first word of the body is the watch command (issue
    #470, option C; the split into its own command is issue #525): the
    comment starts one watched leg, and the ruling prose may sit on the same
    line or on later lines, the same grammar as the loop command. A word
    that only starts with it, for example /watching, is prose. The word
    window behind the loop command is prose since the split: /loop window
    starts a plain leg.
    """
    words = body.split()
    return bool(words) and words[0].lower() == WATCH_COMMAND.lower()


def is_wake_command(body: str) -> bool:
    """True when the first word of the body is the wake command (issue #525).
    The word rides the final comment of a leg, the comment that releases the
    in-flight entries of its entity, and the prose of the comment may sit on
    the same line or on later lines, the same grammar as the loop command.
    A word that only starts with it, for example /wakeup, is prose, and no
    wake fires.
    """
    words = body.split()
    return bool(words) and words[0].lower() == WAKE_COMMAND.lower()


def is_research_record(body: str) -> bool:
    """True when the first word of the body is the research mark (issue 631,
    stage 2). The research leg begins its record comment with the word, and
    the adversarial review begins its verdict the same way, so the marked
    comment names the class of the entry it frees: the research branches of
    the entity alone. The prose of the record may sit on the same line or on
    later lines, the same grammar as the commands. A word that only starts
    with it, for example /researching, is prose.
    """
    words = body.split()
    return bool(words) and words[0].lower() == RESEARCH_MARK.lower()


def is_stall_report(body: str) -> bool:
    """True when the body is the stall report of the dispatcher (issue
    #665), the comment that the release of a stalled leg posts on its
    entity. The report rides the login of the agent, so the self-trigger
    rule must skip it: the report names the block of the predecessor, and
    the same pass spawns the replacement leg of the entity, whose entry a
    release would stop together with its session.
    """
    return body.startswith(STALL_MARK)


def is_stopfail_report(body: str) -> bool:
    """True when the body is a stop-failure report of the dispatcher (issue
    #696): the mark that the release of a leg session posts on its entity
    when the stop of the session fails, or the exception that a comment of
    the agent login names when it releases in-flight entries of the same
    entity under such a record. Both name a session that the dispatcher
    released and could not stop, so the self-trigger rule must skip them: a
    release on either report would stop the successor leg of that session
    together with its session.
    """
    return body.startswith(STOPFAIL_MARK)


def is_dispatcher_note(body: str) -> bool:
    """True when the body is a report of the dispatcher itself, so no comment
    of the agent login declares the end of a leg on it: the stall report of
    issue #665 and the stop-failure report of issue #696.
    """
    return is_stall_report(body) or is_stopfail_report(body)


def refs_issue(body: str):
    """Return the issue number that a Refs keyword names, or None. The wake
    of a released worker or nudge branch reads the Refs keyword of the open
    pull request of its branch (issue #525), never a closing keyword.
    """
    if not body:
        return None
    match = REFS_KEYWORD.search(body)
    return int(match.group(1)) if match else None


def as_int(value):
    """Turn one value into an int, or None when it holds no number."""
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- events


def enqueue(
    delivery: str,
    kind: str,
    entity: int,
    branch: str,
    issue,
    reason: str,
    head: str = "",
    cause: str = "",
    windowed: bool = False,
) -> bool:
    """Write one event file, named after the delivery ID. The file is the
    delivery record: while it sits in events/, processed/, or failed/, the
    same delivery is skipped. A delivery for a branch that already has a
    pending event is recorded as superseded and spawns nothing: one pending
    event per branch is enough, because a leg reads its entity fresh. The
    record names the pending delivery in its superseded_by field, and the
    log names both deliveries (issue #665). The cause is the opening
    sentence of the prompt of a nudge leg: it says what started the leg.
    The windowed flag (issue #470) reaches the spawn: the leg waits at its
    permission prompts, and the owner answers them.
    """
    name = re.sub(r"[^A-Za-z0-9._-]", "_", delivery)
    state_path("events").mkdir(parents=True, exist_ok=True)
    for done in ("events", "processed", "failed"):
        if state_path(done, name + ".json").exists():
            log.info("delivery %s already known (%s), skip", delivery, done)
            return False
    event: EventRecord = {
        "branch": branch,
        "cause": cause,
        "delivery": delivery,
        "entity": entity,
        "head_branch": head,
        "issue": issue,
        "kind": kind,
        "reason": reason,
        "received": int(time.time()),
        "windowed": windowed,
    }
    with state_lock:
        for pending_path in state_path("events").glob("*.json"):
            pending: EventRecord = load_json(pending_path, {})
            if pending.get("branch") != branch:
                continue
            # the supersede trace (issue #665): the record names the pending
            # delivery that superseded it, and the log names both deliveries,
            # so the trace shows outside the state directory. When the branch
            # holds an in-flight entry, the delivery joins the list that the
            # entry carries, so the release of a stalled leg names the
            # deliveries that arrived while the block held
            event["superseded"] = True
            event["superseded_by"] = str(pending.get("delivery") or pending_path.stem)
            state = inflight()
            held = state.get(branch)
            if isinstance(held, dict):
                dropped = held.get("superseded_deliveries")
                held["superseded_deliveries"] = (
                    dropped if isinstance(dropped, list) else []
                ) + [delivery]
                state[branch] = held
                store_json(state_path("inflight.json"), state)
            store_json(state_path("processed", name + ".json"), event)
            log.info(
                "delivery %s for branch %s is superseded: the pending delivery %s keeps the spool",
                delivery,
                branch,
                event["superseded_by"],
            )
            return False
        store_json(state_path("events", name + ".json"), event)
    log.info("queued %s leg for entity %s branch %s (%s)", kind, entity, branch, reason)
    return True


def run_named_ref(run: dict):
    """The pull request number and the branch name that a workflow run
    delivery names in run.prettyref, as (number, branch). The field holds
    #<number> for a run of a pull request and the short branch name for a
    run of a branch (the PrettyRef rule of the forge family source; the
    recorded delivery of issue #228 shows the field of this forge). A
    payload that holds no field, or a malformed reference, names nothing,
    and its delivery falls back to the sha scan.
    """
    ref = str(run.get("prettyref") or "")
    if not ref.startswith("#"):
        return None, ref
    number = as_int(ref[1:])
    return (number, "") if number is not None else (None, "")


def handle_agent_comment(number, comment: str, delivery: str) -> None:
    """Route one comment of the agent login. The self-trigger rule narrows
    here (issue #525): every comment of the agent login still starts
    nothing, but the one comment that releases the in-flight entries of
    its entity is the final comment of a leg, and its first word may be
    the wake command. The stall report of a stalled leg rides the same
    login (issue #665): it names the block of the predecessor, and the
    same pass spawns the replacement leg of the entity, so the report
    releases nothing. A stop-failure report releases nothing for the same
    cause (issue #696): it names a session that a release could not stop,
    and the successor leg of that session may hold the slot when the
    delivery arrives.
    """
    if number is None or is_dispatcher_note(comment):
        return
    if is_research_record(comment):
        # the research mark (issue 631, stage 2): the comment is the record
        # of a research leg or the verdict of its adversarial review, and it
        # frees the research entries of the entity alone, so a parallel
        # worker leg of the same issue keeps its slot and its session
        research_record_comment(number, delivery)
        return
    freed = release_entity(number)
    if freed and is_wake_command(comment):
        wake_released(number, freed, delivery)


def handle_pull_comment(number: int, comment: str, issue: dict, delivery: str) -> None:
    """Route one comment of a person on a pull request: a command continues
    the work on the branch of that pull request, as a nudge leg. The watch
    command rules the watched variant of the start (issues #516 and #525).
    A plain comment is prose and starts nothing, unless the pull request
    holds the needs-owner label: the loop stopped that thread, and the
    prose of a person continues it (issue #525).
    """
    head = pr_head(number)
    if not head.startswith(AI_PREFIX):
        return
    if is_loop_command(comment) or is_watch_command(comment):
        enqueue(
            delivery,
            "nudge",
            number,
            head,
            None,
            "command comment on the pull request",
            head,
            windowed=is_watch_command(comment),
        )
        return
    if NEEDS_OWNER_LABEL in label_names(issue.get("labels")):
        cause = (
            f"A person answered on pull request {number}, which a bound of the "
            "loop had stopped. Address the cause that the bound comment named."
        )
        enqueue(
            delivery,
            "nudge",
            number,
            head,
            None,
            "plain comment on a needs-owner pull request",
            head,
            cause,
        )


def handle_issue_comment(number: int, comment: str, issue: dict, delivery: str) -> None:
    """Route one comment of a person on an issue: a command takes the gated
    path, and plain prose starts nothing unless a label names the thread
    that the prose continues.
    """
    if is_loop_command(comment) or is_watch_command(comment):
        queue_gated_issue(delivery, number, comment)
        return
    labels = label_names(issue.get("labels"))
    if NEEDS_OWNER_LABEL in labels:
        # a stopped thread resumes through its own rule, whose comment
        # resets the wake bound: an issue that holds both marks routes
        # through the stop, not through the ask
        queue_held_issue(delivery, number)
        return
    if INPUT_LABEL in labels:
        # the ask status names a wait for a human answer, and the prose of
        # a person is that answer (issue 631, machine decision 36)
        queue_answered_issue(delivery, number)


def handle_comment_delivery(payload: dict, sender: str, delivery: str) -> None:
    """Route one comment delivery by its author: the agent login releases,
    and a person continues the thread.
    """
    issue = payload.get("issue") or {}
    number = as_int(issue.get("number"))
    comment = (payload.get("comment") or {}).get("body") or ""
    if sender == AGENT_LOGIN:
        handle_agent_comment(number, comment, delivery)
        return
    if number is None or issue.get("state") != "open":
        return
    # a human comment on an entity is the human act that resets every
    # wake bound of a pair which names the entity (issue #525). The
    # delivery carries the label state of the entity, so the reset
    # writes no label removal when the entity holds none (issue #582)
    wake_reset(number, NEEDS_OWNER_LABEL in label_names(issue.get("labels")))
    if issue.get("pull_request") is not None:
        handle_pull_comment(number, comment, issue, delivery)
        return
    handle_issue_comment(number, comment, issue, delivery)


def handle_label_delivery(
    payload: dict, issue_payload: dict, sender: str, delivery: str
) -> None:
    """Route one label delivery of the forge family (issue 631):
    api.IssuePayload with the action words of the label changes, the issue
    object carrying the label state after the change, and the sender naming
    the author. The rule keys on the payload shape, not the event header,
    because no delivery of this forge was readable while the rule was
    written, the pattern of machine decision 17. The other actions of the
    issues event match no shape here and route nothing.
    """
    number = as_int(issue_payload.get("number"))
    if number is None or issue_payload.get("state") != "open":
        return
    labels_now = label_names(issue_payload.get("labels"))
    edges, ask_cleared = label_diff(number, labels_now, trusted=True)
    if sender == AGENT_LOGIN:
        # the self-trigger rule (issue 631): a label change of the agent
        # login starts no leg, because the human-only names of the key
        # deny the agent every edge label. The state record above covers
        # the diff of the poll path either way. One class of agent
        # authorship is ruled (stage 2): the cleared ask status, the
        # write of the refinement continuation whose report names the
        # brief final, starts the ruled chain inside the breed bound.
        # The edges stay inert also here, so the ready label that the
        # dispatcher itself writes as part of the chain routes nothing
        # when its own delivery arrives
        if ask_cleared and not edges:
            final_refinement(delivery, number)
        return
    route_label_edges(
        delivery,
        number,
        edges,
        NEEDS_OWNER_LABEL in labels_now,
    )


def handle_pull_delivery(payload: dict, sender: str, delivery: str) -> None:
    """Route one pull request delivery of an ai/ head: the closed action
    releases the legs of the pull request, and the opened and synchronized
    actions queue the reviewer. The sender names no rule here, and the
    uniform signature of the dispatch table carries it anyway.
    """
    number = as_int(payload.get("number"))
    pull = payload.get("pull_request") or {}
    head = ref_name(pull.get("head"))
    if number is None or not head.startswith(AI_PREFIX):
        return
    if payload.get("action") == "closed":
        release_inflight(head)
        release_inflight(REVIEWER_BRANCH.format(n=number))
        gate_green(number)
        # the closed pull request is the human act that ends the wake
        # bounds of every pair which names it (issue #525). The closure
        # reads the label state of the pull request, because this
        # receiver reads no label field of a pull_request delivery, and
        # the reset writes the removal only when it holds the label
        # (issue #582)
        wake_reset(number, NEEDS_OWNER_LABEL in pull_labels(number))
        return
    if payload.get("action") not in ("opened", "synchronized"):
        return
    link = linked_issue(pull.get("body") or "")
    record_link(number, link)
    enqueue(
        delivery,
        "reviewer",
        number,
        REVIEWER_BRANCH.format(n=number),
        link,
        "pull request " + str(payload.get("action")),
        head,
    )


def handle_status_delivery(payload: dict, sender: str, delivery: str) -> None:
    """Route one status delivery of the forge family: state and sha. The
    sender names no rule here, and the uniform signature of the dispatch
    table carries it anyway.
    """
    gate_delivery(
        str(payload.get("state") or "").lower(),
        str(payload.get("sha") or ""),
        delivery,
    )


def handle_run_delivery(payload: dict, run: dict, delivery: str) -> None:
    """Route one workflow run delivery of this forge, which offers no status
    event on its webhook page (Forgejo 17): run.status holds the conclusion
    and run.commit_sha holds the head commit. The rule keys on the payload
    shape, not on the event header, because the recorded delivery of issue
    #228 holds the body only. The run object also names its pull request or
    its branch, so the gate mapping resolves from the payload itself (issue
    #583).
    """
    number, branch = run_named_ref(run)
    gate_delivery(
        str(run.get("status") or "").lower(),
        str(run.get("commit_sha") or ""),
        delivery,
        number,
        branch,
    )


# the dispatch table of the receiver: one named handler per delivery kind
# that the event header names. The label rule and the workflow run rule
# key on the payload shape, so they sit beside the table in the router,
# not in it
DELIVERY_HANDLERS = {
    "issue_comment": handle_comment_delivery,
    "pull_request": handle_pull_delivery,
    "status": handle_status_delivery,
}


def handle_payload(event_type: str, payload: dict, delivery: str) -> None:
    """Turn one forge event into zero or one queued event. The three
    header-named kinds route through the dispatch table, and the two
    shape-keyed rules follow it. The self-trigger rule lives in the
    comment handlers: a comment of the agent login never spawns a leg,
    but it releases the in-flight entries of its entity, because the
    prompts make the final comment the declared end of a leg.
    """
    # the workflow run delivery carries its repository inside the run
    # object, and nothing at the top level besides the action word (the
    # recorded delivery of issue #228)
    payload_run = payload.get("run")
    run = payload_run if isinstance(payload_run, dict) else {}
    repository = payload.get("repository") or run.get("repository") or {}
    if repository.get("full_name") != REPO:
        log.info("event of repository %s, ignore", repository.get("full_name"))
        return
    sender = ((payload.get("sender") or {}).get("login") or "").lower()
    handler = DELIVERY_HANDLERS.get(event_type)
    if handler is not None:
        handler(payload, sender, delivery)
        return
    issue_payload = payload.get("issue")
    action = str(payload.get("action") or "")
    if action in ("label_updated", "label_cleared") and isinstance(issue_payload, dict):
        handle_label_delivery(payload, issue_payload, sender, delivery)
        return
    if payload.get("action") == RUN_COMPLETED and run:
        handle_run_delivery(payload, run, delivery)


def pr_head(number: int) -> str:
    """Read the head branch of a pull request with tea. Used only for a
    human comment on a pull request, where the payload carries no head.
    """
    try:
        out = subprocess.run(
            [TEA, "pulls", str(number), "--output", "json", "--repo", REPO],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        ).stdout
        return ref_name(json.loads(out).get("head"))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not read pull request %s: %s", number, err)
        return ""


def pull_head_sha(number: int) -> str:
    """Read the head commit of a pull request with tea. The list view of the
    pull requests carries no head sha, so this one read per pull request is
    the only way to map a commit status to its pull request.
    """
    try:
        out = subprocess.run(
            [TEA, "pulls", str(number), "--output", "json", "--repo", REPO],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        ).stdout
        return str(json.loads(out).get("headSha") or "")
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not read pull request %s: %s", number, err)
        return ""


def open_pulls() -> list:
    """The open pull requests of the repository, as (number, head) pairs."""
    try:
        out = subprocess.run(
            [
                TEA,
                "pulls",
                "list",
                "--state",
                "open",
                "--fields",
                "index,head",
                "--output",
                "json",
                "--repo",
                REPO,
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        ).stdout
        pairs = []
        for pull in json.loads(out):
            number = as_int(pull.get("index"))
            head = ref_name(pull.get("head"))
            if number is not None:
                pairs.append((number, head))
        return pairs
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not list the open pull requests: %s", err)
        return []


def open_ai_pull_by_sha(sha: str):
    """The open ai/ pull request whose head commit is sha, as (number, head),
    or (None, ""). Statuses of other branches, of main, and of an older
    commit of a branch match nothing here. This scan is the fallback of the
    gate mapping (issue #583): it pays one head-sha read per open ai/ pull
    request, because the list view of the pull requests carries no sha, so
    a delivery that names its pull request or its branch resolves through
    open_ai_pull_by_ref instead.
    """
    for number, head in open_pulls():
        if not head.startswith(AI_PREFIX):
            continue
        if pull_head_sha(number) == sha:
            return number, head
    return None, ""


def open_ai_pull_by_ref(number, branch: str):
    """The open ai/ pull request that a gate delivery names, as (number,
    head), or (None, ""). A workflow run delivery names its pull request or
    its branch (issue #583), so the mapping resolves through the listing of
    the open pull requests alone: one tea call, whatever the count of open
    ai/ pull requests is, and no per-pull head-sha read. A named pull
    request or branch that no open ai/ pull request holds matches nothing
    here, so the daily run of main concludes from the listing alone.
    """
    if number is None and not branch:
        return None, ""
    for found, head in open_pulls():
        if not head.startswith(AI_PREFIX):
            continue
        if (number is not None and found == number) or (branch and head == branch):
            return found, head
    return None, ""


def open_ai_pull_on_branch(branch: str):
    """The open pull request whose head branch is branch, as (number, head),
    or (None, "").
    """
    for number, head in open_pulls():
        if head == branch:
            return number, head
    return None, ""


def pull_labels(number: int) -> list:
    """The label names of a pull request, or the empty list. The needs-owner
    continuation of the poll path needs them (issue #525): the webhook
    payload carries the labels of the issue object, and the poll reads them
    from the pull request before the reset of the same comment removes the
    label.
    """
    try:
        pull = tea_read("pulls", str(number))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not read pull request %s for its labels: %s", number, err)
        return []
    return label_names(pull.get("labels") if isinstance(pull, dict) else None)


def issue_body(number: int):
    """The body of an issue, read with tea, or None when the read fails. The
    readiness gate needs the body before a worker leg starts. A failed read
    fails open, like every tea read of the receiver: the gate then runs on
    the next trigger, and a payload fetch that fails too sends the leg to
    read the issue itself.
    """
    try:
        issue = tea_read("issues", str(number))
        return str((issue if isinstance(issue, dict) else {}).get("body") or "")
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not read issue %s for the readiness gate: %s", number, err)
        return None


def readiness_report(body: str) -> tuple[list[str], list[str]]:
    """The unanswered classes of a brief, as (missing, anonymous). A class
    counts as answered when one line of the body names it with a non-empty
    answer. A whole answer of the word seeded counts as no answer, because
    the word names the seeded empty line of the protocol (issue #566). The
    first answered line of a class counts. An empty Readiness line holds no
    match, so it counts as its own unanswered class, and it captures no
    text of the line below it (issue #409). A not-applicable that names no
    answerer counts as anonymous, because the record must hold who
    dismissed the class (issue #356, L12).
    """
    answered = {}
    for letter, value in READINESS_LINE.findall(body or ""):
        if SEEDED_ANSWER.match(value):
            continue
        answered.setdefault(letter.lower(), value)
    missing = []
    anonymous = []
    for letter in sorted(READINESS_CLASSES):
        value = answered.get(letter)
        if value is None:
            missing.append(letter)
        elif NOT_APPLICABLE.match(value) and not ANSWERER.search(value):
            anonymous.append(letter)
    return missing, anonymous


def post_comment(entity: int, body: str) -> None:
    """One comment on an entity, through the only write path of the
    dispatcher that talks to a thread. A failure logs and returns: the loop
    keeps running, and the next event carries the state again.
    """
    log.info("comment on entity %s: %s", entity, body[:200])
    try:
        subprocess.run(
            [TEA, "comments", "add", str(entity), body, "--repo", REPO],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.error("could not comment on entity %s: %s", entity, err)


def label_write(entity: int, flag: str, label: str) -> bool:
    """One label change on an entity (issue #525), through tea issues edit.
    A pull request shares the index space of the issues, so the verb serves
    both shapes. A failure logs and answers False: the label is a visibility
    mark, the comment beside it is the record, so a failed write never
    blocks the loop. The answer of True names the write that landed, and
    the ready write of stage 2 records the label state only on it, so a
    failed write leaves the diff of the poll free to read the change the
    moment a later write carries it.
    """
    try:
        result = subprocess.run(
            [TEA, "issues", "edit", str(entity), flag, label, "--repo", REPO],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("label change on entity %s failed: %s", entity, err)
        return False
    if result.returncode != 0:
        log.warning(
            "label change on entity %s answered %s: %s",
            entity,
            result.returncode,
            (result.stderr or "").strip()[:200],
        )
        return False
    return True


def set_needs_owner(entity: int) -> None:
    """Write the needs-owner label, the park of a decision that only the owner takes."""
    label_write(entity, "--add-labels", NEEDS_OWNER_LABEL)


def clear_needs_owner(entity: int) -> None:
    """Remove the needs-owner label, the answer of the owner that unparks the entity."""
    label_write(entity, "--remove-labels", NEEDS_OWNER_LABEL)


def set_input_label(entity: int) -> None:
    """Set the ask status of a park (issue 631, machine decision 35): the
    board names the wait for a human answer while the ready status is gone.
    A failed write logs and returns: the park comment beside it is the
    record.
    """
    label_write(entity, "--add-labels", INPUT_LABEL)


def park_readiness(number: int, missing: list[str], anonymous: list[str]) -> None:
    """Park an issue whose brief is not ready (issue #356, L2, decision D10
    of issue #350): one comment on the issue names each unanswered class,
    asks one question, and names the blocked step. No leg starts. The park
    sets the ask status, so the board names the wait for a human answer
    while the ready status is gone; the comment is the answer of the loop,
    and the body of the issue stays the record of the answers: the gate
    writes no state of its own beyond that label, which records no answer
    (decision D13).
    """
    findings = [
        f"{letter.upper()} ({READINESS_CLASSES[letter]}): no Readiness answer in the body of this issue"
        for letter in missing
    ] + [
        f"{letter.upper()} ({READINESS_CLASSES[letter]}): the not-applicable names no answerer"
        for letter in anonymous
    ]
    body = (
        f"dispatcher: the worker leg on branch ai/issue-{number} did not start, because this issue is "
        f"parked: its brief is not ready. The readiness gate found these classes unanswered: "
        + "; ".join(findings)
        + ". Question: give each class named above one answer, or one not-applicable line that names "
        "who answered it. Write each answer as one line in the body of this issue: the word Readiness, "
        "the class letter, a colon, and the answer. The blocked step: the worker leg on this issue "
        "starts when every class A to F holds an answer or a named not-applicable. The park set the "
        f"ask status {INPUT_LABEL}: a plain answer of a person on this issue starts the refinement "
        "continuation, which folds the answers into the body of this issue. A re-set of "
        f"{READY_LABEL} or a new /loop comment on this issue requeues the leg through the gate."
    )
    log.error("issue %s parked, unanswered classes: %s", number, " ".join(findings))
    post_comment(number, body)
    set_input_label(number)


def readiness_gate(number: int) -> bool:
    """Verify the readiness of an issue before its worker event is queued
    (issue #356, L2, D10). True starts the leg. False parks the issue, and
    the caller queues no event. A read that fails fails open: the leg
    starts, and the gate runs again on the next trigger.
    """
    body = issue_body(number)
    if body is None:
        return True
    missing, anonymous = readiness_report(body)
    if not missing and not anonymous:
        return True
    park_readiness(number, missing, anonymous)
    return False


def queue_gated_issue(delivery: str, number: int, comment: str = "") -> None:
    """Queue the leg for one command comment on an issue, by the state of
    the branch (issue #110). The watch command rules the watched variant of
    the start (issues #470 and #525): the leg of this start waits at its
    permission prompts, whatever its kind.
    """
    windowed = is_watch_command(comment)

    def cause(issue_number: int, linked: int) -> str:
        return (
            f"A person asked for more work in a comment on issue {issue_number}, "
            f"and the branch of that issue already holds pull request {linked}."
        )

    queue_issue_leg(
        delivery,
        number,
        "gated issue comment",
        cause,
        windowed,
    )


def queue_held_issue(delivery: str, number: int) -> None:
    """Queue the leg for one plain human comment on an issue that holds the
    needs-owner label (issue #525). The loop stopped the thread, the label
    marks the stop, and the prose of a person continues it: the human
    surface stays a conversation where the loop waits for one. The wake
    reset of the same comment clears the bound and removes the label
    before this queue runs.
    """

    def cause(issue_number: int, linked: int) -> str:
        return (
            f"A person answered on issue {issue_number}, which a bound of the loop "
            f"had stopped, and the branch of that issue already holds pull request "
            f"{linked}."
        )

    queue_issue_leg(delivery, number, "plain comment on a needs-owner issue", cause)


def queue_issue_leg(
    delivery: str,
    number: int,
    reason: str,
    nudge_cause,
    windowed: bool = False,
) -> bool:
    """Queue the leg for one start on an issue, by the state of the branch
    (issue #110). The worker leg serves a branch that holds no open pull
    request: the worker prompt tells the leg to open one, and the readiness
    gate runs first, so an issue whose brief answers no class is parked and
    queues nothing. The nudge leg continues the open pull request of the
    branch, because the forge refuses a second pull request on one branch.
    nudge_cause builds the opening sentence of the nudge prompt from the
    issue number and the pull request number. Returns True when a leg was
    queued, and False when the start parked the issue or superseded.
    """
    branch = WORKER_BRANCH.format(n=number)
    linked, head = open_ai_pull_on_branch(branch)
    if linked is None:
        if not readiness_gate(number):
            return False
        return enqueue(
            delivery,
            "worker",
            number,
            branch,
            None,
            reason,
            windowed=windowed,
        )
    return enqueue(
        delivery,
        "nudge",
        linked,
        branch,
        None,
        reason,
        head,
        nudge_cause(number, linked),
        windowed,
    )


def label_diff(
    number: int, labels_now: list[str], trusted: bool = False
) -> tuple[list[str], bool]:
    """Derive the status edges and the ask clear of one label state against
    the state that labels.json records for the issue (issue 631), and record
    the new state. An edge is a status label that the state carries now and
    the recorded state did not: a removal starts nothing, so only the two
    edge labels can come back here. The ask clear is the second answer: the
    ask status sat in the recorded state and the new state holds it no more,
    the clear that the refinement continuation writes when its report names
    the brief final (stage 2). The webhook path calls with trusted=True for
    a first sighting, because the forge fired the delivery for a change; the
    poll path calls with trusted=False, so its first sighting of an issue
    records the baseline and queues nothing, the same rule as the comments.
    The two paths share one state, so a delivery and a poll cannot both
    spend one edge or one clear. A label change of the agent login is
    recorded but starts no leg: the webhook path filters the sender, and the
    poll path needs no filter for the edges, because the human-only names of
    forge.humanLabels deny the agent every edge label.
    """
    with state_lock:
        state: LabelsState = load_json(state_path("labels.json"), {})
        entry: LabelRecord | None = state.get(str(number))
        previous = (
            [str(name) for name in entry.get("labels") or []]
            if isinstance(entry, dict)
            else ([] if trusted else list(labels_now))
        )
        edges = [
            label
            for label in (ROUGH_LABEL, READY_LABEL)
            if label in labels_now and label not in previous
        ]
        ask_cleared = INPUT_LABEL in previous and INPUT_LABEL not in labels_now
        state[str(number)] = {"labels": list(labels_now)}
        store_json(state_path("labels.json"), state)
    return edges, ask_cleared


def route_label_edges(delivery: str, number: int, edges: list[str], held: bool) -> None:
    """Queue the leg that each new status edge of a person names (issue 631).
    The rough status starts the refinement leg on any issue content, and no
    readiness check runs for that spawn; the ready status takes the same
    path as a loop command, whose gate parks an issue whose brief answers no
    class. The report label and the human-only confirmation label trigger
    nothing, so they name no edge here. The person-set change is the human
    act that resets the bounds of the entity (stage 2, the design default
    that the owner let stand): the wake bounds and the breed bound of every
    pair that names the issue clear beside the routing, the same reset that
    a human comment carries, and held names whether the entity holds the
    needs-owner mark, so the reset removes no label that no entity holds
    (issue #582).
    """
    wake_reset(number, held)
    for label in edges:
        if label == ROUGH_LABEL:
            queue_refinement_issue(delivery, number)
        elif label == READY_LABEL:
            queue_gated_issue(delivery, number, "")


def queue_refinement_issue(delivery: str, number: int) -> None:
    """Queue the refinement leg for one rough-status edge of a person (issue
    631). The refinement leg works the brief of the issue on any content, so
    the readiness gate does not run for that spawn; the gate keeps its place
    before every worker start, whatever the label says. The spawn names the
    verified trunk like a worker spawn, and the tool applies a base to a new
    branch alone, so the state of the branch needs no read here.
    """
    enqueue(
        delivery,
        "refinement",
        number,
        WORKER_BRANCH.format(n=number),
        None,
        "rough status edge on the issue",
    )


def queue_answered_issue(delivery: str, number: int) -> None:
    """Queue the refinement continuation for one plain comment of a person on
    an issue that holds the ask status (issue 631, machine decision 36). The
    ask status names a wait for a human answer, and the prose of the person is
    that answer: the continuation folds it into the brief, then either asks
    the next question or reports the brief final and clears the ask status.
    The spawn takes the branch of the refinement leg whatever the branch
    holds, because the continuation writes no code and opens no pull request,
    the same rule as the rough edge (machine decision 5).
    """
    cause = (
        f"A person answered on issue {number}, which holds the ask status. "
        "Fold the answers of the thread into the brief of the issue, then ask "
        "the next question or report the brief final."
    )
    enqueue(
        delivery,
        "refinement",
        number,
        WORKER_BRANCH.format(n=number),
        None,
        "plain comment on an ask-status issue",
        cause=cause,
    )


def final_refinement(delivery: str, number: int) -> None:
    """The ruled agent transition of the cleared ask status (issue 631,
    stage 2). The refinement continuation cleared the ask status, and its
    report names the brief final: the human-approved action list rules what
    follows, all inside the breed bound. The dispatcher writes the ready
    status itself, the label write that the hook denies to every leg, so
    the board names the next stage with no human act; the research leg
    starts on the research branch of the issue, beside the worker branch;
    and the ready path runs, whose readiness gate parks an issue whose
    brief answers no class, whatever the continuation reported. The count
    records the fired transition once: one clean chain of an issue spends
    one count here and one on the review of its research record, so the
    default bound of two admits exactly one chain per human act.
    """
    if not breed_allowed(number):
        return
    advance_ready(number)
    queue_research_issue(delivery, number)
    queue_gated_issue(delivery, number, "")
    breed_count(number)


def advance_ready(number: int) -> None:
    """Write the ready status of a final refinement (issue 631, stage 2).
    The owner ruled the dispatcher writes the label itself, so the
    human-only name stays in forge.humanLabels and every leg keeps its
    denial. The write rides the tea login of the dispatcher, which no hook
    governs: the hook binds the sessions of agents, and the dispatcher is
    the loop service. The record of the label state follows the write that
    landed, so the diff of the poll path reads no new edge in it: the poll
    cannot see the author of a change, and without the record it would
    route the write of the dispatcher as the person-set ready edge. A
    failed write logs and skips the record: the transition still queues
    its legs, the board alone names no stage, and the next poll reads the
    state that the forge holds.
    """
    if not label_write(number, "--add-labels", READY_LABEL):
        return
    with state_lock:
        state: LabelsState = load_json(state_path("labels.json"), {})
        entry: LabelRecord | None = state.get(str(number))
        labels = (
            [str(name) for name in entry.get("labels") or []]
            if isinstance(entry, dict)
            else []
        )
        labels = [name for name in labels if name != INPUT_LABEL]
        if READY_LABEL not in labels:
            labels.append(READY_LABEL)
        state[str(number)] = {"labels": labels}
        store_json(state_path("labels.json"), state)


def queue_research_issue(delivery: str, number: int) -> None:
    """Queue the research leg of one final refinement (issue 631, stage 2).
    The leg works the research branch of the issue, beside the worker
    branch of the same transition: the research record and the
    implementation run in parallel, because the owner ruled no hard gate
    sits before the worker. The spawn starts the branch at the verified
    trunk like a worker spawn, resumes no session, and runs never windowed:
    a chained start names no permission mode. The name of the event carries
    the suffix of the research, so the second leg of one transition owns
    its own delivery record beside the gated worker event.
    """
    cause = (
        f"The refinement of issue {number} reported its brief final, and this "
        "research leg started from it inside the bound. Outline the "
        "implementation and its feasibility of the refined brief as one record "
        "on the issue."
    )
    enqueue(
        delivery + "-research",
        "research",
        number,
        RESEARCH_BRANCH.format(n=number),
        None,
        "cleared ask status of a final refinement",
        cause=cause,
    )


def breedgate() -> BreedgateState:
    """The fired agent-chained transitions of the breed bound, one count per entity."""
    state: BreedgateState = load_json(state_path("breedgate.json"), {})
    return state


def breed_allowed(entity: int) -> bool:
    """True when the entity holds an unspent chained start (issue 631, stage
    2), the wake bound as the template: at most BREED_LIMIT fired
    transitions of the agent on one entity until a human act resets. A
    transition past the bound escalates once, with one comment that names
    the owner and one needs-owner label, and every later transition of the
    entity stays quiet.
    """
    with state_lock:
        state = breedgate()
        entry = state.get(str(entity)) or {}
        if int(entry.get("starts") or 0) < BREED_LIMIT:
            return True
        if entry.get("escalated"):
            return False
        entry["escalated"] = True
        state[str(entity)] = entry
        store_json(state_path("breedgate.json"), state)
        escalate = True
    if escalate:
        report_breed_bound(entity)
    return False


def breed_count(entity: int) -> None:
    """Record one fired transition of the entity (issue 631, stage 2). The
    count records the fired transition, not the legs it queues and not the
    spawns it reaches: one transition queues the research leg and the
    worker leg together, and a queued event that fails at spawn still spent
    the transition, the same honesty as the wake count.
    """
    with state_lock:
        state = breedgate()
        entry = state.get(str(entity)) or {}
        entry["starts"] = int(entry.get("starts") or 0) + 1
        state[str(entity)] = entry
        store_json(state_path("breedgate.json"), state)


def report_breed_bound(entity: int) -> None:
    """Report that the agent-chained starts of an entity passed the breed bound, and park it."""
    body = (
        f"dispatcher: the agent-chained starts of entity {entity} passed their "
        f"bound of {BREED_LIMIT} transitions without a human act, so no further "
        "leg starts on its own. jracon: this needs your decision."
    )
    log.error("agent-chained starts past the bound: %s", body)
    post_comment(entity, body)
    set_needs_owner(entity)


# --------------------------------------------------------------- spool


class SweepLock:
    """One sweep at a time: the receiver, the timer, and the poller all
    share this lock. A second sweep exits at once, because the first one
    takes every event file with it.
    """

    def __init__(self) -> None:
        """Start with no handle, so the lock starts unlocked."""
        self.handle = None

    def __enter__(self):
        """Try to take the exclusive lock. Return True when this run holds it."""
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        self.handle = open(state_path("sweep.lock"), "w")
        try:
            fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.handle.close()
            self.handle = None
        return self.handle is not None

    def __exit__(self, *_exc) -> None:
        """Give the lock back and close its handle."""
        if self.handle is not None:
            fcntl.flock(self.handle, fcntl.LOCK_UN)
            self.handle.close()


def pace_ok() -> bool:
    """True when a leg may start now: no leg started inside the spacing. The
    events stay in events/, and the next pass of the sweep timer takes them,
    so a burst of deliveries starts its legs one pass at a time (issue #225).
    """
    pace: PaceRecord = load_json(state_path("pace.json"), {})
    last = float(pace.get("last") or 0)
    return time.time() - last >= SPAWN_SPACING


def pace_spawn() -> None:
    """Record the time of this spawn attempt, the clock of the spacing."""
    with state_lock:
        pace: PaceRecord = {"last": time.time()}
        store_json(state_path("pace.json"), pace)


def sweep() -> None:
    """Take the queued events under the sweep lock, one spawn attempt per pass."""
    init_state()
    with SweepLock() as locked:
        if not locked:
            log.info("another sweep runs, exit")
            return
        if not pace_ok():
            # the events stay queued: the sweep timer takes them when the
            # spacing passes, one leg per sweep (issue #225)
            log.info("a leg started inside the spacing, keep the events")
            return
        for path in sorted(state_path("events").glob("*.json")):
            attempted = False
            event: EventRecord = load_json(path, {})
            try:
                attempted = process_event(event, path)
            except Exception as exc:  # noqa: BLE001 - one bad event stops no other
                log.exception("event %s failed", path.name)
                move_event(path, "failed")
                report_event_exception(event, exc)
                attempted = True
            if attempted:
                # one spawn attempt per pass (issue #225): the next pass of
                # the sweep timer takes the next event, so the starts space out
                break
        prune_processed()


def move_event(path: Path, target: str) -> None:
    """Move one event file to a target directory of the state."""
    os.replace(path, state_path(target, path.name))


def prune_processed() -> None:
    """Remove the processed event files past their retention."""
    cutoff = time.time() - PROCESSED_RETENTION_DAYS * 86400
    for path in state_path("processed").glob("*.json"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            pass


def spawned_event_record(
    event: EventRecord,
    path: Path,
    envelope: SpawnEnvelope | None,
    runtime: LegRuntime | None,
) -> None:
    """Record the spawn that answered: the in-flight entry of the branch,
    the session record, and the move of the event to processed/. The
    session record of the branch (issue #524) survives the release of the
    in-flight entry, so it lands before the event leaves the spool.
    """
    data = (envelope or {}).get("data") or {}
    take_slot(
        str(event.get("branch") or ""),
        str(data.get("session") or ""),
        str(data.get("session_id") or ""),
        as_int(event.get("entity")) or 0,
        bool(event.get("windowed")),
        runtime,
        str(event.get("kind") or ""),
    )
    # the envelope of the latest spawn names the transcript UUID that a
    # later worker or nudge leg of the branch resumes, and the worktree its
    # transcript sits under. The config directory of the tier rides the
    # same record, so the resume of a branch finds the transcript in its
    # own harness instance
    record_session(
        str(event.get("branch") or ""),
        str(data.get("session_uuid") or ""),
        str(data.get("worktree") or ""),
        bool(event.get("windowed")),
        runtime,
    )
    move_event(path, "processed")


def process_event(event: EventRecord, path: Path) -> bool:
    """Turn one queued event into at most one spawn attempt. Return True when
    this pass spent its attempt on the event, also an attempt that failed, and
    False when the event stays queued for a later pass.
    """
    kind = event.get("kind")
    entity = as_int(event.get("entity")) or 0
    branch = str(event.get("branch") or "")
    if (
        kind
        not in (
            "worker",
            "nudge",
            "reviewer",
            "refinement",
            "research",
            "research-review",
        )
        or not branch
    ):
        log.warning("event %s has no usable shape, drop", path.name)
        move_event(path, "failed")
        return True
    if not claim_slot(branch):
        # the event stays in events/: the next sweep retries it, so a nudge
        # that arrives during a live leg runs when the leg ends, not never
        log.info("branch %s is in flight, keep the event for a later sweep", branch)
        return False
    # the pass commits to this event here: record the pace before the fetch
    # and the spawn, so a failure spends the floor like a start does
    pace_spawn()
    # the trunk set of the project rides the clone config (issue 640): the
    # pass reads it before the fetch, the fetch updates the remote refs,
    # and the pass verifies each named trunk against them after the fetch
    trunks = trunk_set()
    # no fetch, no spawn: a leg never starts on a base that the clone cannot
    # show current against the origin of the serving trunk (issue #100)
    if not refresh_clone():
        move_event(path, "failed")
        report_stale_base(kind, entity, branch, trunks)
        return True
    # a named trunk that no remote ref holds is a defect of the set, not an
    # outage: the sweep reports it and starts no leg on it (issue 640)
    missing = verify_trunks(trunks)
    if missing:
        move_event(path, "failed")
        report_missing_trunk(kind, entity, branch, missing)
        return True
    if kind == "reviewer":
        prepare_review_branch(branch, str(event.get("head_branch") or ""))
    code, envelope, runtime, failure_cause = spawn_leg(
        kind,
        entity,
        branch,
        event.get("issue"),
        event.get("cause"),
        bool(event.get("windowed")),
        trunks,
    )
    if code == 0:
        spawned_event_record(event, path, envelope, runtime)
        return True
    move_event(path, "failed")
    report_failure(kind, entity, branch, code, envelope, failure_cause)
    return True


# ------------------------------------------------------------ in-flight


def inflight() -> InflightState:
    """The in-flight entries of the loop, one record per running branch."""
    state: InflightState = load_json(state_path("inflight.json"), {})
    return state


def claim_slot(branch: str) -> bool:
    """True when a leg may start on the branch. An entry younger than the
    TTL blocks the spawn while its session lives: the sweep asks the harness
    for the state of the recorded session once, and a session that the
    harness reports ended releases its entry at once, before the TTL (issue
    #605), and a plain session that reports working with no progress past
    the stall grace releases its entry with one comment on its entity (issue
    #665). A listing that fails, names no state, or names no matching
    session changes nothing, so the TTL stays the backstop. An older entry
    is a crashed leg and is dropped.
    """
    with state_lock:
        entry = inflight().get(branch)
        if entry is None:
            return True
        expired = time.time() - float(entry.get("since", 0)) >= INFLIGHT_TTL
    if expired:
        log.info(
            "the entry of branch %s is older than the ttl, release it as a crashed leg",
            branch,
        )
        release_inflight(branch)
        return True
    session_id = str(entry.get("session_id") or "")
    state = session_state(session_id, entry) if session_id else ""
    if leg_is_dead(entry, state):
        log.info(
            "the session of branch %s ended with no comment, release it",
            branch,
        )
        entity = as_int(entry.get("entity"))
        if entity:
            hold_wake(entity, branch, entry)
        release_inflight(branch)
        return True
    if leg_is_stalled(entry, branch, state):
        report_stalled_leg(branch, entry)
        release_inflight(branch)
        return True
    return False


def leg_is_dead(entry: InflightEntry, state: str) -> bool:
    """True when the state word of the session of one in-flight entry names
    it ended (issue #605). The caller reads the state word once for the dead
    and the stall rules together, and passes the empty word for an entry
    with no session id. A plain leg ends with the turn, so `done`, `failed`,
    and `stopped` all name a leg that will post no comment. A windowed leg
    holds on `done`: its park question waits for the answer of the owner,
    and a session at that wait reads `done` (issue #505). An entry with no
    windowed mark predates the mark and names no kind, so `done` holds it
    too: a windowed leg of the code before the mark parks at a wait that
    reads `done`, and the first sweep of the new code must not release it.
    `failed` and `stopped` name a session that ended of either kind, so
    they release every entry. An empty word answers False: a read that
    fails, and a listing that names no state word keep the entry, and the
    TTL stays their backstop.
    """
    if not state:
        return False
    windowed = entry.get("windowed")
    if windowed is None or windowed:
        # a windowed leg, or an entry with no mark: done holds both, the
        # park wait of the first and the unknown kind of the second
        return state in ("failed", "stopped")
    return state in ("done", "failed", "stopped")


def leg_is_stalled(entry: InflightEntry, branch: str, state: str) -> bool:
    """True when the session of one plain in-flight entry reports working
    and wrote no progress past the stall grace (issue #665). The transcript
    of the session is the progress signal: the harness appends to it as the
    session works, so a state word of working beside a transcript that no
    write touched past the grace names a hung call, and the entry releases
    below the ttl instead of holding the branch to it. A windowed entry and
    an entry with no windowed mark release never on the stall: the wait at
    a permission prompt or at a park question shows no progress and is no
    hang, so the ttl stays their backstop, the same asymmetry as
    leg_is_dead. An entry that names no entity comments nothing, so it
    holds too. A transcript that the read cannot find answers no progress,
    so the grace judges nothing and the entry holds: a failed read must not
    release a live leg.
    """
    if state != "working":
        return False
    windowed = entry.get("windowed")
    if windowed is None or windowed:
        return False
    if as_int(entry.get("entity")) is None:
        return False
    wrote = session_progress(branch)
    if wrote <= 0:
        return False
    return time.time() - wrote >= STALL_GRACE


def report_stalled_leg(branch: str, entry: InflightEntry) -> None:
    """One comment on the entity of a stalled leg (issue #665): the release
    names the block, so a person reading the entity sees why no leg started.
    The comment names the session and the state word, the time past the
    last transcript write, the release and the stop, and the deliveries
    that arrived while the block held and were superseded. The comment
    rides the release, and the entry is off the map when it lands, so the
    self-trigger rule of an agent comment releases nothing: the comment
    starts no leg and wakes nothing.
    """
    entity = as_int(entry.get("entity"))
    if entity is None:
        return
    wrote = session_progress(branch)
    idle = max(int((time.time() - wrote) // 60), 0) if wrote > 0 else None
    stalled = (
        f"reports working but wrote no progress for {idle} minutes"
        if idle is not None
        else "reports working with no progress the read could find"
    )
    dropped = [str(one) for one in entry.get("superseded_deliveries") or [] if str(one)]
    body = (
        STALL_MARK
        + f"{entry.get('session_id')} of branch {branch} {stalled}, past the stall "
        f"grace of {STALL_GRACE // 60} minutes. The dispatcher released the "
        "in-flight entry and stopped the session, and the queued command runs on "
        "this pass of the sweep. The transcript of the session is the progress "
        "signal of the grace, so a live leg on a long step keeps its budget."
    )
    if dropped:
        body += (
            " The deliveries that arrived while the branch was blocked and were "
            "superseded: " + ", ".join(dropped) + "."
        )
    log.error("leg stalled: %s", body)
    post_comment(entity, body)


def take_slot(
    branch: str,
    session: str,
    session_id: str,
    entity: int,
    windowed: bool = False,
    runtime=None,
    kind: str = "",
) -> None:
    """Record the in-flight entry of one branch with its session and its runtime."""
    with state_lock:
        state = inflight()
        state[branch] = {
            "entity": entity,
            "kind": kind,
            "session": session,
            "session_id": session_id,
            "windowed": windowed,
            "since": int(time.time()),
        }
        if isinstance(runtime, dict):
            state[branch]["config_dir"] = runtime.get("config_dir") or ""
            state[branch]["units"] = runtime.get("units") or []
        store_json(state_path("inflight.json"), state)


def release_inflight(branch: str) -> None:
    """Remove the in-flight entry of one branch, and stop the session that it names."""
    with state_lock:
        state = inflight()
        entry = state.pop(branch, None)
        if entry is not None:
            store_json(state_path("inflight.json"), state)
    if entry is not None:
        stop_session(entry.get("session"), entry.get("session_id"), branch, entry)


def release_entity(entity: int) -> list[tuple[str, InflightEntry]]:
    """Free every in-flight entry whose entity matches, and return the freed
    entries as (branch, entry) pairs. A comment of the agent login on an
    entity is the declared end of its leg, so the entry no longer blocks the
    next event of that entity. The research branches are no part of this
    release (issue 631, stage 2): the research leg and the worker leg of one
    issue run in parallel on their own branches, and the marked comment
    alone frees a research entry, so the closing comment of the worker never
    stops the research mid-run. A research entry whose leg posts no marked
    comment frees through the dead-session release of the sweep. The TTL
    stays the backstop for a leg that crashed without a comment. The caller
    reads the freed entries for the wake rule (issue #525): only the comment
    that releases an entry is the final comment of a leg, so only that
    comment may wake the next leg. The dead-session release of a sweep can
    free the entry of a plain leg inside the delivery window of its final
    comment (issue #612): the release parks the entry in the wake hold, and
    this read answers the parked pairs when the map holds no live entry of
    the entity, so the wake of that comment still lands. The read consumes
    the parked records of the entity in every case, and it stops no session
    of a parked pair: the release that parked the entry stopped it already.
    The comment that frees a live entry may also come from a session that a
    release freed and could not stop (issue #696): the comment is the
    declared end of the successor legs of the entity as much as of the leg
    that wrote it, and no rule tells the two apart, so the release keeps its
    shape and the entity names the exception (name_stop_fail_release).
    """
    with state_lock:
        state = inflight()
        free = [
            (branch, entry)
            for branch, entry in state.items()
            if as_int(entry.get("entity")) == entity
            and not branch.startswith(RESEARCH_PREFIX)
        ]
        for branch, _ in free:
            state.pop(branch)
        if free:
            store_json(state_path("inflight.json"), state)
    held = take_wake_hold(entity)
    for branch, entry in free:
        log.info("agent comment on entity %s released branch %s", entity, branch)
        stop_session(entry.get("session"), entry.get("session_id"), branch, entry)
    if free:
        name_stop_fail_release(entity, free)
        return free
    return held


def release_research(entity: int) -> list[tuple[str, InflightEntry]]:
    """Free the in-flight entries of the research branches of one entity
    (issue 631, stage 2), and return the freed entries as (branch, entry)
    pairs. The research mark routes here: a comment of the agent login that
    begins with the mark is the record of a research leg or the verdict of
    its adversarial review, and it declares the end of that leg alone. The
    plain entries of the entity stay, so the worker leg of the same issue
    keeps its slot and its session whatever the research side posts. The
    wake hold answers nothing here: a parked pair of a dead research session
    belongs to the wake rule, and the mark starts no wake.
    """
    with state_lock:
        state = inflight()
        free = [
            (branch, entry)
            for branch, entry in state.items()
            if as_int(entry.get("entity")) == entity
            and branch.startswith(RESEARCH_PREFIX)
        ]
        for branch, _ in free:
            state.pop(branch)
        if free:
            store_json(state_path("inflight.json"), state)
    for branch, entry in free:
        log.info("marked comment on entity %s released branch %s", entity, branch)
        stop_session(entry.get("session"), entry.get("session_id"), branch, entry)
    return free


def research_record_comment(number: int, delivery: str) -> None:
    """Route the marked comment of the agent login on one entity (issue 631,
    stage 2): the research leg posted its record, or the adversarial review
    posted its verdict. The mark frees the research entries of the entity,
    and each freed entry of the research kind starts one adversarial review
    inside the breed bound; a freed entry of the review kind chains nothing,
    so the verdict ends its own thread and the person reads record and
    verdict as the last words. The eligibility rides the freed entry, the
    same rule as the wake: a marked comment that frees no research entry
    starts nothing, so a stray mark of a confused leg stays quiet.
    """
    for branch, entry in release_research(number):
        if str(entry.get("kind") or "") != "research":
            continue
        if not breed_allowed(number):
            return
        cause = (
            f"The research record of issue {number} started this adversarial "
            "review. Attack each approach of the record comment of this issue: "
            "name what breaks it, what it costs, and what it misses, and post "
            "one verdict comment that begins with the research mark."
        )
        if enqueue(
            delivery + "-review",
            "research-review",
            number,
            branch,
            None,
            "research record comment",
            cause=cause,
        ):
            breed_count(number)


def name_stop_fail_release(entity: int, freed: list) -> None:
    """One comment on the entity of a release that ran under a recorded stop
    failure (issue #696): a comment of the agent login released in-flight
    entries of the entity, and the comment may come from a released session
    whose stop failed, not from the legs that held the entries. The release
    stopped the session of each freed branch, so a leg can have lost its turn
    here, and the comment names that exception, so no successor stops
    silently. The comment starts with the mark of the failed stop, so the
    self-trigger rule of its own delivery releases nothing. The read skips a
    record whose session sits among the freed entries: the release that wrote
    that record freed the failed session itself, and the exception names a
    successor of it, not the failed session. A record past the window answers
    nothing, and the read prunes the expired records of every entity.
    """
    stopped = {str(entry.get("session_id") or "") for _, entry in freed}
    records = [
        record
        for record in stop_fail_records(entity)
        if str(record.get("session_id") or "") not in stopped
    ]
    if not records:
        return
    failed = "; ".join(
        f"{record.get('session_id')} of branch {record.get('branch')}"
        for record in records
    )
    branches = ", ".join(sorted(branch for branch, _ in freed))
    body = (
        STOPFAIL_MARK
        + f"{failed} failed earlier. A comment of the agent login on entity "
        f"{entity} released the in-flight entries of the branches {branches}, and "
        "the comment may come from that released session, not from the legs that "
        "held the entries. The release stopped the session of each freed branch, so "
        "a leg can have lost its turn here. Check the released session before you "
        "trust the work of the freed branches."
    )
    log.error("a release of entity %s ran under a failed stop: %s", entity, body)
    post_comment(entity, body)


def background_sessions(entry: InflightEntry | None = None) -> list[tuple[str, str]]:
    """The background sessions of the user, as (id, name) pairs, read with
    `claude agents --json`. The stop of a release names the recorded id of
    its session (issue #208), so this read serves only the fallback for an
    in-flight entry that predates the id: it bridges the session name that
    an old spawn envelope recorded and the stop call that ends the session
    (issue #144). An entry of the tier names the config directory of its
    leg, and the listing runs against that harness instance (claude_env).
    """
    try:
        result = subprocess.run(
            [CLAUDE, "agents", "--json"],
            capture_output=True,
            text=True,
            timeout=60,
            env=claude_env(entry),
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("could not list the background sessions: %s", err)
        return []
    if result.returncode != 0:
        log.info(
            "claude agents --json answered %s: %s",
            result.returncode,
            (result.stderr or "").strip()[:200],
        )
        return []
    try:
        listed = json.loads(result.stdout or "")
    except ValueError:
        log.warning("claude agents --json printed no json")
        return []
    if not isinstance(listed, list):
        log.warning("claude agents --json printed no list")
        return []
    pairs = []
    for entry in listed:
        if not isinstance(entry, dict) or entry.get("kind") != "background":
            continue
        session_id = str(entry.get("id") or "")
        name = str(entry.get("name") or "")
        if session_id and name:
            pairs.append((session_id, name))
    return pairs


def session_state(session_id: str, entry: InflightEntry | None = None) -> str:
    """The state word of one background session, read with
    `claude agents --json --all`. The listing of the harness names one state
    word per background session — `working`, `blocked`, `done`, `failed`, or
    `stopped` — and the harness docs name this listing the supported way to
    read the state of a session from a script (code.claude.com/docs, agent
    view, List sessions as JSON). The `--all` form keeps sessions whose task
    ended in the listing, so a dead leg stays readable. A call that fails,
    prints no JSON list, or names no matching entry answers "", and the
    caller treats "" as unknown: a failed read must not release a live leg.
    The entry names the config directory of its leg under the tier, and the
    listing runs against that harness instance (claude_env).
    """
    try:
        result = subprocess.run(
            [CLAUDE, "agents", "--json", "--all"],
            capture_output=True,
            text=True,
            timeout=60,
            env=claude_env(entry),
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("could not list the sessions for the liveness read: %s", err)
        return ""
    if result.returncode != 0:
        log.info(
            "claude agents --json --all answered %s: %s",
            result.returncode,
            (result.stderr or "").strip()[:200],
        )
        return ""
    try:
        listed = json.loads(result.stdout or "")
    except ValueError:
        log.warning("claude agents --json --all printed no json")
        return ""
    if not isinstance(listed, list):
        log.warning("claude agents --json --all printed no list")
        return ""
    for item in listed:
        if isinstance(item, dict) and str(item.get("id") or "") == session_id:
            return str(item.get("state") or "")
    return ""


def stop_session(
    session, session_id, branch: str, entry: InflightEntry | None = None
) -> None:
    """Stop the background session of a finished leg. The spawn envelope
    recorded the id that `claude --bg` printed, and `claude stop` takes that
    id, so the release stops that one session and no other: a stopped
    session stays listed under its name for about an hour (verified live,
    issue #93), so the name of a re-looped leg can name two sessions and a
    name lookup can stop the wrong one (issue #208). An entry without an id
    predates the envelope change, so its name is resolved through
    `claude agents --json` and every listed background session under it is
    stopped (issue #144): `claude stop` accepts no name, and a release that
    failed before that rule can have left a second session under the same
    name. `claude stop` keeps the conversation, so the owner can still
    resume it. A name that no listed session holds needs no stop: that
    session ended already. The entry of the tier names the harness instance
    of the leg, so both the stop and the fallback listing reach it, and the
    release ends the sandbox half of the leg after the session stopped
    (teardown_leg_runtime). A stop that fails leaves its session live, and
    the failed stop names itself on the entity of the leg (report_stop_fail,
    issue #696).
    """
    if session_id:
        ids = [str(session_id)]
    elif session:
        ids = [
            listed_id
            for listed_id, name in background_sessions(entry)
            if name == str(session)
        ]
        if not ids:
            log.info(
                "no background session named %s for branch %s, nothing to stop",
                session,
                branch,
            )
            teardown_leg_runtime(entry, branch)
            return
    else:
        teardown_leg_runtime(entry, branch)
        return
    for listed_id in ids:
        stop_by_id(listed_id, branch, entry)
    teardown_leg_runtime(entry, branch)


def report_stop_fail(
    session_id: str,
    branch: str,
    entry: InflightEntry | None = None,
    reason: str = "",
) -> None:
    """Name one released session whose stop failed (issue #696): the journal
    holds the failure, the entity of the leg holds the mark, and the state
    holds the record. The mark names the session, the branch, and the entity,
    so a person reading the entity sees the exposure before the session acts:
    the session can finish its turn at the timeout of its hung call and post
    its final comment, and that comment releases the in-flight entries of the
    entity like every comment of the agent login. The mark starts with
    STOPFAIL_MARK, so the self-trigger rule of its own delivery releases
    nothing. An entry that names no entity comments nothing and records
    nothing: the journal alone holds the failure, the same shape as the stall
    report.
    """
    entity = as_int((entry or {}).get("entity"))
    log.error(
        "the stop of session %s of branch %s failed, the session stays live: %s",
        session_id,
        branch,
        reason,
    )
    if entity is None:
        return
    record_stop_fail(entity, session_id, branch, reason)
    body = (
        STOPFAIL_MARK
        + f"{session_id} of branch {branch} failed: {reason}. The dispatcher "
        f"released the in-flight entry of entity {entity} and could not stop the "
        "session, so it can still finish its turn and comment here. Such a comment "
        "releases the in-flight entries of this entity like every comment of the "
        "agent login, and the dispatcher names each release here while the record "
        f"lives {STOPFAIL_HOLD // 60} minutes. Stop the session by hand with "
        f"claude stop {session_id}."
    )
    post_comment(entity, body)


def stop_by_id(
    session_id: str, branch: str, entry: InflightEntry | None = None
) -> None:
    """Stop one background session by its recorded id. A stop that fails
    leaves the session live, and the release that called the stop is done
    with the entry either way, so the failure names itself on the entity of
    the leg (report_stop_fail, issue #696): a session that stays live can
    still finish its turn and comment on its entity, and the entity names the
    release that such a comment causes.
    """
    try:
        result = subprocess.run(
            [CLAUDE, "stop", session_id],
            capture_output=True,
            text=True,
            timeout=60,
            env=claude_env(entry),
        )
    except (OSError, subprocess.SubprocessError) as err:
        report_stop_fail(session_id, branch, entry, f"claude stop did not run: {err}")
        return
    if result.returncode != 0:
        report_stop_fail(
            session_id,
            branch,
            entry,
            "claude stop answered "
            + str(result.returncode)
            + ": "
            + (result.stderr or "").strip()[:200],
        )


def record_link(pr: int, issue) -> None:
    """Record the issue number of one pull request in the link map of the loop."""
    with state_lock:
        links: LinkState = load_json(state_path("links.json"), {})
        links[str(pr)] = issue
        store_json(state_path("links.json"), links)


# -------------------------------------------------------- the session record


def branch_sessions() -> SessionsState:
    """The session records of the branches, one record per branch."""
    state: SessionsState = load_json(state_path("sessions.json"), {})
    return state


def record_session(
    branch: str, uuid: str, worktree: str, windowed: bool, runtime=None
) -> None:
    """Write the session record of one branch (issue #524): the latest
    transcript UUID of the branch, the worktree it runs in, and whether a
    windowed leg holds it. The record is loop mechanics state in the family
    of inflight.json and redgate.json, beside links.json, and it survives
    the release of the in-flight entry, so a later leg of the branch can
    resume the session. An envelope without a uuid answers no resume handle:
    the entry of the branch ends, because the record names the latest
    transcript alone and a stale entry would resume a session that a whole
    leg of work predates. The config directory of the tier rides the record,
    so a resume reads the transcript from the harness instance of the leg.
    """
    with state_lock:
        state = branch_sessions()
        if uuid:
            state[branch] = {
                "uuid": uuid,
                "windowed": windowed,
                "worktree": worktree,
            }
            if isinstance(runtime, dict) and runtime.get("config_dir"):
                state[branch]["config_dir"] = runtime["config_dir"]
            else:
                state[branch].pop("config_dir", None)
        else:
            state.pop(branch, None)
        store_json(state_path("sessions.json"), state)


def transcript_path(worktree: str, uuid: str, config_dir: str = ""):
    """The path of the transcript of one session, or None when no path can
    derive. The transcripts of a working directory sit at
    ~/.claude/projects/<name>/<session-id>.jsonl, where <name> is the path
    with every non-alphanumeric character as a hyphen (the harness docs,
    Where transcripts are stored; the same rule as TranscriptExists of the
    project tool). A leg of the tier holds its transcripts under the config
    directory of its branch, so that root replaces the home of the user. A
    name over 200 characters takes a truncated form with a hash suffix that
    this function does not derive: it answers None, and the caller treats
    the transcript as absent.
    """
    if not worktree or not uuid:
        return None
    name = re.sub(r"[^A-Za-z0-9]", "-", worktree)
    if not 0 < len(name) <= 200:
        return None
    root = Path(config_dir) if config_dir else Path.home() / ".claude"
    return root / "projects" / name / (uuid + ".jsonl")


def transcript_exists(worktree: str, uuid: str, config_dir: str = "") -> bool:
    """True when the harness holds the transcript of one session. A
    transcript that the 30-day cleanup removed answers False.
    """
    path = transcript_path(worktree, uuid, config_dir)
    if path is None:
        return False
    try:
        return path.is_file()
    except OSError:
        return False


def session_progress(branch: str) -> float:
    """The mtime of the transcript of the recorded session of one branch, or
    0.0 when no transcript answers (issue #665). The harness appends to the
    transcript as the session works, so the mtime is the last progress the
    harness wrote, and the stall grace of claim_slot reads it as the
    progress signal. The record of the branch (sessions.json, issue #524)
    names the transcript UUID, the worktree, and the config directory of
    the tier, so the read derives the same path the resume reads. An entry
    that predates the record, and a transcript that the 30-day cleanup
    removed, answer 0.0, and the caller treats that as no readable
    progress: the grace judges nothing, and the ttl stays the backstop.
    """
    record = branch_sessions().get(branch)
    if not isinstance(record, dict):
        return 0.0
    path = transcript_path(
        str(record.get("worktree") or ""),
        str(record.get("uuid") or ""),
        str(record.get("config_dir") or ""),
    )
    if path is None:
        return 0.0
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def resume_uuid(branch: str) -> str:
    """The UUID that a worker or nudge leg of this branch resumes, or "". A
    record exists only after a spawn of the branch answered its envelope
    (issue #524). A record of a windowed leg resumes nothing: a resumed
    session keeps its launch flags, so the waiting mode of a windowed launch
    would hang an unattended leg that the owner does not watch. A record
    whose transcript is gone resumes nothing, so the leg starts fresh with
    the full brief.
    """
    entry = branch_sessions().get(branch)
    if not isinstance(entry, dict):
        return ""
    uuid = str(entry.get("uuid") or "")
    if entry.get("windowed") or not transcript_exists(
        str(entry.get("worktree") or ""), uuid, str(entry.get("config_dir") or "")
    ):
        return ""
    return uuid


# ------------------------------------------------------------- red gate


def redgate() -> RedgateState:
    """The red-gate state, one bound counter per pull request."""
    state: RedgateState = load_json(state_path("redgate.json"), {})
    return state


def gate_delivery(
    state: str, sha: str, delivery: str, number=None, branch: str = ""
) -> None:
    """The shared rule of every gate delivery, today the status event and
    the workflow run event. A red gate on the head of an open ai/ pull
    request starts one nudge leg, with the bound of gate_red (issue #110).
    A green gate on the head ends the red episode. A conclusion of any
    other state, or a delivery that no open ai/ pull request answers, is
    ignored, so the daily run of main spawns nothing. The mapping first
    uses the fields of the delivery itself (issue #583): a delivery that
    names its pull request or its branch resolves through one listing of
    the open pull requests, and a delivery that names neither keeps the sha
    scan, which pays one head-sha read per open ai/ pull request. The
    named form trusts the name over the commit, so a stale conclusion of an
    older commit of the named pull request reaches gate_red, and its bound
    limits what it starts (machine decision 31 of the README).
    """
    if not sha or state not in (RED_STATE, GREEN_STATE):
        return
    if number is not None or branch:
        pull, head = open_ai_pull_by_ref(number, branch)
    else:
        pull, head = open_ai_pull_by_sha(sha)
    if pull is None:
        return
    if state == GREEN_STATE:
        gate_green(pull)
        return
    gate_red(pull, head, sha, delivery)


def gate_red(number: int, head: str, sha: str, delivery: str) -> None:
    """Queue one nudge leg for a red gate, with a bound (issue #110): at
    most REDGATE_LIMIT red-gate nudge legs per pull request while the gate
    stays red. The count keys on the head sha, so a second status of the
    same commit, for example of a second workflow, starts no second leg. A
    red gate that arrives after the bound comments on the pull request,
    names the owner, and starts no leg. A green gate or a closed pull
    request clears the entry, so the next red gate gets a fresh bound. The
    count records the queued leg, not the spawned one: an event that fails
    at spawn still spends one nudge, which keeps the bound honest about
    how often the loop tried.
    """
    with state_lock:
        state = redgate()
        entry = state.get(str(number)) or {}
        if entry.get("sha") == sha:
            return
        spent = int(entry.get("nudges") or 0)
        if spent >= REDGATE_LIMIT:
            if entry.get("escalated"):
                return
            entry["escalated"] = True
            state[str(number)] = entry
            store_json(state_path("redgate.json"), state)
            escalate = True
        else:
            escalate = False
    if escalate:
        report_redgate_bound(number)
        return
    cause = (
        f"The machine gate of the repository is red on the head of pull request {number}. "
        "The comments of the pull request quote the failing CI run."
    )
    if enqueue(
        delivery,
        "nudge",
        number,
        head,
        None,
        "red gate on the pull request head",
        head,
        cause,
    ):
        with state_lock:
            state = redgate()
            entry = state.get(str(number)) or {}
            entry["nudges"] = int(entry.get("nudges") or 0) + 1
            entry["sha"] = sha
            state[str(number)] = entry
            store_json(state_path("redgate.json"), state)


def gate_green(number: int) -> None:
    """End the red episode of a pull request: a later red gate starts a
    fresh bound.
    """
    with state_lock:
        state = redgate()
        if state.pop(str(number), None) is not None:
            store_json(state_path("redgate.json"), state)


def report_redgate_bound(number: int) -> None:
    """Report that the gate of a pull request stayed red past the nudge bound, and park it."""
    body = (
        f"dispatcher: the gate of pull request {number} stayed red after "
        f"{REDGATE_LIMIT} nudge legs, so no further leg starts on its own. "
        "jracon: this needs your decision."
    )
    log.error("red gate past the bound: %s", body)
    post_comment(number, body)
    # the same mark as a wake trip (issue #525): the thread waits for a
    # person, and the plain prose of that person continues it
    set_needs_owner(number)


# ------------------------------------------------------------------ wake


def wakegate() -> WakegateState:
    """The wake state, one spent count per entity pair."""
    state: WakegateState = load_json(state_path("wakegate.json"), {})
    return state


def wakehold() -> list:
    """The parked entries of the dead-session release (issue #612), one record
    per freed entry: the entity, the branch, the entry itself, and the time of
    the release.
    """
    held: WakeholdState = load_json(state_path("wakehold.json"), [])
    return held if isinstance(held, list) else []


def wake_hold_fresh(record: WakeholdRecord) -> bool:
    """True when one parked record sits inside the wake window (issue #612).
    A record older than the window answers no comment, so a late stray
    comment wakes no leg.
    """
    try:
        return time.time() - float(record.get("since") or 0) < WAKE_HOLD
    except (TypeError, ValueError):
        return False


def hold_wake(entity: int, branch: str, entry: InflightEntry) -> None:
    """Park one entry that the dead-session release freed (issue #612). The
    final comment of the parked leg can sit in the delivery window of the
    forge when the release runs, and a comment that frees no entry derives no
    wake target, so the release keeps the entry for the rule: the read of
    release_entity folds the parked pairs in when the in-flight map holds no
    live entry of the entity. The record answers the first comment of the
    agent login on the entity and lives no longer than the wake window, so
    the record of one release wakes no leg that a later comment names.
    """
    with state_lock:
        records = [record for record in wakehold() if wake_hold_fresh(record)]
        records.append(
            {
                "entity": entity,
                "branch": branch,
                "entry": entry,
                "since": int(time.time()),
            }
        )
        store_json(state_path("wakehold.json"), records)
    log.info(
        "the dead-session release of branch %s parked its entry for the wake "
        "of a final comment in delivery",
        branch,
    )


def take_wake_hold(entity: int) -> list[tuple[str, InflightEntry]]:
    """Consume the parked records of one entity (issue #612) and return their
    (branch, entry) pairs, only the records inside the wake window. The
    consumption runs on every read of the entity: a comment of the agent
    login that frees a live entry of the same entity spends the record too,
    because that comment matched a live leg and the parked entry names a leg
    that already ended. The read prunes the expired records of every entity,
    so the file holds only the open windows.
    """
    with state_lock:
        records = wakehold()
        fresh = [record for record in records if wake_hold_fresh(record)]
        mine = [
            record
            for record in fresh
            if as_int(record.get("entity")) == entity and record.get("branch")
        ]
        rest = [record for record in fresh if as_int(record.get("entity")) != entity]
        if len(fresh) != len(records) or mine:
            store_json(state_path("wakehold.json"), rest)
        return [
            (str(record.get("branch")), record.get("entry") or {}) for record in mine
        ]


def stopfail() -> StopfailState:
    """The released sessions whose stop failed (issue #696), one list of
    records per entity: the session id, the branch, the reason of the failed
    stop, and the time of it.
    """
    held: StopfailState = load_json(state_path("stopfail.json"), {})
    return held if isinstance(held, dict) else {}


def stop_fail_fresh(record: StopfailRecord) -> bool:
    """True when one stop-failure record sits inside the window (issue #696).
    A record older than the window answers nothing: a session that the
    harness ended long ago names no release of its entity.
    """
    try:
        return time.time() - float(record.get("since") or 0) < STOPFAIL_HOLD
    except (TypeError, ValueError):
        return False


def prune_stop_fail(records: StopfailState) -> StopfailState:
    """The stop-failure records with every expired record gone (issue #696):
    the read keeps only the open windows and drops every key that no record
    fills, the same prune as the wake hold.
    """
    fresh = {}
    for key, value in records.items():
        kept = (
            [record for record in value if stop_fail_fresh(record)]
            if isinstance(value, list)
            else []
        )
        if kept:
            fresh[key] = kept
    return fresh


def record_stop_fail(entity: int, session_id: str, branch: str, reason: str) -> None:
    """Record one released session whose stop failed (issue #696), one record
    per session id: a repeated failure of the same session replaces its
    record. The record names the session for the exception of a later
    release, and the window of the record bounds how long a comment of the
    session can change what the dispatcher says about a release of its
    entity.
    """
    with state_lock:
        records = prune_stop_fail(stopfail())
        mine = [
            record
            for record in records.get(str(entity), [])
            if str(record.get("session_id") or "") != session_id
        ]
        mine.append(
            {
                "branch": branch,
                "reason": reason,
                "session_id": session_id,
                "since": int(time.time()),
            }
        )
        records[str(entity)] = mine
        store_json(state_path("stopfail.json"), records)


def stop_fail_records(entity: int) -> list[StopfailRecord]:
    """The fresh stop-failure records of one entity (issue #696). The read
    prunes the expired records of every entity, and it consumes nothing: a
    released session can post more than one comment after its release, and
    every comment of the agent login on the entity that releases in-flight
    entries names the exception while the window holds.
    """
    with state_lock:
        records = stopfail()
        fresh = prune_stop_fail(records)
        if fresh != records:
            store_json(state_path("stopfail.json"), fresh)
        mine = fresh.get(str(entity), [])
        return mine if isinstance(mine, list) else []


def pull_body(number: int) -> str:
    """The body of a pull request, or the empty string when the read fails.
    The Refs reader of the wake needs it (issue #525). A failed read makes
    the wake find no target, and the no-target comment names the pull
    request, so the failure stays visible.
    """
    try:
        pull = tea_read("pulls", str(number))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not read pull request %s for the wake: %s", number, err)
        return ""
    return str(pull.get("body") or "") if isinstance(pull, dict) else ""


def wake_released(entity: int, freed: list, delivery: str) -> None:
    """Derive the wake target from the entries that the final comment
    released (issue #525). A released reviewer branch names the worker nudge
    of the same pull request: the verdict continuation. A released worker or
    nudge branch names the issue of the Refs keyword of the branch's open
    pull request: the composition handoff. A release that freed a reviewer
    entry beside a worker entry rules by the reviewer entry, because the
    worker entry of the same release is the debris of a crashed leg. One
    wake per comment: no path here queues a second event.
    """
    if any(branch.startswith(REVIEWER_PREFIX) for branch, _ in freed):
        wake_verdict(entity, delivery)
        return
    branches = [branch for branch, _ in freed if not branch.startswith(REVIEWER_PREFIX)]
    if branches:
        wake_handoff(entity, branches[0], delivery)


def wake_verdict(pr: int, delivery: str) -> None:
    """The verdict continuation (issue #525): wake the worker nudge of the
    pull request whose reviewer verdict released its branch. The pair of the
    bound is the pull request on both sides, so a verdict-and-fix cycle on
    one pull request spends one bound.
    """
    head = pr_head(pr)
    if not head.startswith(AI_PREFIX):
        report_no_wake(
            pr, f"the pull request names no head branch that starts with {AI_PREFIX}"
        )
        return
    if not wake_allowed(pr, pr):
        return
    cause = (
        f"The reviewer verdict on pull request {pr} holds blocking findings, and its "
        "final comment woke this leg. Address each blocking finding by name."
    )
    if enqueue(
        delivery,
        "nudge",
        pr,
        head,
        None,
        "wake of a reviewer verdict",
        head,
        cause,
    ):
        wake_count(pr, pr)


def wake_handoff(entity: int, branch: str, delivery: str) -> None:
    """The composition handoff (issue #525): wake the issue that the Refs
    keyword of the open pull request of the released branch names. A closing
    keyword names the work of the same branch, so it wakes nothing (issue
    #356, L7). The target queues through the branch-state rule of a human
    comment on an issue, readiness gate included.
    """
    linked, _head = open_ai_pull_on_branch(branch)
    if linked is None:
        report_no_wake(entity, f"branch {branch} holds no open pull request")
        return
    target = refs_issue(pull_body(linked))
    if target is None:
        report_no_wake(
            entity,
            f"the body of pull request {linked} names no issue with a Refs keyword",
        )
        return

    def cause(issue_number: int, pull: int) -> str:
        return (
            f"The final comment of the leg on entity {entity} woke this leg: "
            f"pull request {pull} names issue {issue_number} with a Refs keyword."
        )

    if not wake_allowed(entity, target):
        return
    if queue_issue_leg(delivery, target, "wake of a composition handoff", cause):
        wake_count(entity, target)


def wake_allowed(waker: int, target: int) -> bool:
    """True when the pair of waker and target holds an unspent wake
    (issue #525), the red-gate rule as the template: at most WAKE_LIMIT
    agent wakes per entity pair until a human act resets. A wake past the
    bound escalates once, with one comment that names the owner and one
    needs-owner label, and every later wake of the pair stays quiet.
    """
    key = f"{waker}-{target}"
    with state_lock:
        state = wakegate()
        entry = state.get(key) or {}
        if int(entry.get("wakes") or 0) < WAKE_LIMIT:
            return True
        if entry.get("escalated"):
            return False
        entry["escalated"] = True
        state[key] = entry
        store_json(state_path("wakegate.json"), state)
        escalate = True
    if escalate:
        report_wake_bound(waker, target)
    return False


def wake_count(waker: int, target: int) -> None:
    """Record one queued wake of the pair (issue #525). The count records
    the queue, not the spawn, so the bound stays honest about how often the
    loop tried, the same rule as the red gate.
    """
    with state_lock:
        state = wakegate()
        key = f"{waker}-{target}"
        entry = state.get(key) or {}
        entry["wakes"] = int(entry.get("wakes") or 0) + 1
        state[key] = entry
        store_json(state_path("wakegate.json"), state)


def wake_reset(entity: int, held: bool) -> None:
    """The human act that resets (issue #525): a human comment on an entity,
    or the closure of its pull request, clears the bound of every pair that
    names the entity and removes the needs-owner label of each waker, so the
    next wake of each cleared pair gets a fresh bound and no thread shows an
    open stop after the person acted. The same act clears the breed bound of
    the entity (issue 631, stage 2): the chained transitions count against
    the human acts of their entity, and a person-set label edge reaches this
    reset through the routing of its edge. The entity itself loses its label
    only when it holds one: the caller passes the label state from the
    delivery or the listing that carried the comment, so a human comment on
    an entity that never stopped writes no label change (issue #582). The
    removal of each waker stays unconditional, because the wakegate state
    cannot see a label that a red-gate trip set on a waker, and a pair names
    the entity only after a wake spent it.
    """
    with state_lock:
        state = wakegate()
        keys = [key for key in state if str(entity) in key.split("-")]
        wakers = [int(key.split("-")[0]) for key in keys]
        for key in keys:
            state.pop(key)
        if keys:
            store_json(state_path("wakegate.json"), state)
        breed = breedgate()
        if str(entity) in breed:
            breed.pop(str(entity))
            store_json(state_path("breedgate.json"), breed)
    for waker in wakers:
        clear_needs_owner(waker)
    if held:
        clear_needs_owner(entity)


def report_wake_bound(waker: int, target: int) -> None:
    """Report that the agent wakes of one pair passed the bound, and park the waker."""
    body = (
        f"dispatcher: the wake from entity {waker} to entity {target} passed its "
        f"bound of {WAKE_LIMIT} agent wakes without a human act, so no further leg "
        "starts on its own. jracon: this needs your decision."
    )
    log.error("wake past the bound: %s", body)
    post_comment(waker, body)
    set_needs_owner(waker)


def report_no_wake(entity: int, reason: str) -> None:
    """Report that the final comment of a leg named a wake that no rule derives."""
    body = (
        f"dispatcher: the final comment of the leg on entity {entity} began with "
        f"{WAKE_COMMAND}, but no wake target derives from it: {reason}. No leg woke. "
        f"The word {WAKE_COMMAND} belongs on the final comment of a leg whose "
        "continuation the loop can derive: a reviewer verdict on a pull request "
        "wakes its worker, and a final comment wakes the issue that the Refs keyword "
        "of the open pull request of its branch names."
    )
    log.error("wake without a target: %s", body)
    post_comment(entity, body)


# ------------------------------------------------------------- spawning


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
    follow the spawn schedule, so a short outage costs no leg; an outage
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


def default_branch() -> str:
    """The default branch that origin/HEAD names in the clone, or the empty
    string when the read answers nothing. The sweep fetched the clone
    before the spawns of its pass (rule 4, refresh_clone), so the ref the
    read resolves through is current.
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
        return ""
    if result.returncode != 0:
        return ""
    return result.stdout.strip().removeprefix("origin/")


def named_trunk(selection: str) -> str:
    """The selection of a leg as the prompts name it (issue 640): empty when
    the selection equals the default branch of the clone. A project can
    name its default branch beside other trunks, and a leg selected on it
    opens its pull request against the default branch and catches up
    against it, so its prompts keep the single-trunk shape, whatever the
    set names.
    """
    if not selection or selection == default_branch():
        return ""
    return selection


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


def entity_payload(kind: str, entity: int, issue) -> dict:
    """Fetch the entity of a leg at spawn time, after the fetch of the clone
    and before the spawn command (issue #311). A worker, refinement,
    research, or research-review leg reads its issue with its comments. A
    nudge or reviewer leg reads the
    pull request, its
    comments, its review comments, and the linked issue with its comments
    when the number resolves: the event carries it, or the closing keyword
    of the pull request body names it. The stamp precedes the first read, so
    the payload is never older than the named time. The answer carries the
    read time, the rendered reads, the linked issue, and the cut reason:
    an empty reason fits, "unavailable" names a failed fetch or an answer
    that holds no JSON, and "cap" names a payload past PAYLOAD_LIMIT. A cut
    answer carries no reads, and the prompt names the cut instead.
    """
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    reads = []
    linked = None
    try:
        if kind in ("worker", "refinement", "research", "research-review"):
            reads.append(
                (
                    f"tea issues {entity} --comments",
                    tea_read("issues", str(entity), "--comments"),
                )
            )
        else:
            pull = tea_read("pulls", str(entity))
            reads.append((f"tea pulls {entity}", pull))
            reads.append(
                (
                    f"tea comments list {entity}",
                    tea_read("comments", "list", str(entity)),
                )
            )
            reads.append(
                (
                    f"tea pulls review-comments {entity}",
                    tea_read("pulls", "review-comments", str(entity)),
                )
            )
            body = pull.get("body") if isinstance(pull, dict) else ""
            linked = as_int(issue) or linked_issue(str(body or ""))
            if linked:
                reads.append(
                    (
                        f"tea issues {linked} --comments",
                        tea_read("issues", str(linked), "--comments"),
                    )
                )
    except Exception as err:  # noqa: BLE001 - a payload problem cuts the payload, never the leg
        log.info("payload fetch of entity %s failed: %s", entity, err)
        return {"time": stamp, "reads": "", "issue": None, "cut": "unavailable"}
    rendered = "\n".join(
        name + "\n" + json.dumps(data, sort_keys=True, ensure_ascii=False)
        for name, data in reads
    )
    if len(rendered.encode("utf-8")) > PAYLOAD_LIMIT:
        log.info("payload of entity %s passes the cap, cut it", entity)
        return {"time": stamp, "reads": "", "issue": None, "cut": "cap"}
    return {"time": stamp, "reads": rendered, "issue": linked, "cut": ""}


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
            "The park comment holds the three parts of the park discipline. "
            "When the person ends the session with no answer, post the park comment "
            "on the " + entity_word + ", and stop."
        )
    return (
        "When a command stops at a permission prompt, comment on the "
        + entity_word
        + " that you are blocked, and stop."
    )


def resume_note(resume: str, changed: str) -> str:
    """The sentences of a resumed leg (issue #524). A resumed session keeps
    its context, so the leg needs no fresh read of what the prior leg
    already read, and it must know that its denial history came with it: a
    command that the prior leg saw denied may be allowed now, because the
    permission rules may have changed since it ran. changed names where the
    delta since the prior leg sits.
    """
    if not resume:
        return ""
    return (
        "This leg resumes the recorded session of the prior leg of this branch, so its context "
        "holds the entity, the tree, and the work as the prior leg left them. "
        + changed
        + " Re-read the entity only when you need a state newer than the payload time. "
        "The session keeps the denial history of the prior leg, and the permission rules may have "
        "changed since it ran: a command that it saw denied may be allowed now, so try such a "
        "command again before you report it as blocked. "
    )


def trunk_sentences(trunk: str) -> str:
    """The sentences that name the trunk of one leg when it differs from the
    default branch of the repository (issues #571 and 640). The catch-up
    merge of the worker role pulls the selected trunk, so the leg must know
    the name. A project that names no trunk, and a selection that equals
    the default branch of the clone, keep the single-trunk shape of the
    skill.
    """
    if not trunk:
        return ""
    return (
        f"The serving trunk of this leg is {trunk}, not the default branch "
        "of the repository. "
        f"The catch-up merge of step 4 of the worker role pulls origin/{trunk}. "
    )


def commit_sentences() -> str:
    """The commit rule sentence of the worker and the nudge prompt. The
    factory skill rules that nix fmt runs before each commit only when the
    project is a Nix flake (worker role, step 2), so the prompt carries the
    condition for every project (issue 773): a produced project that holds
    no flake runs no nix fmt, and this repository keeps the run, because it
    is a Nix flake.
    """
    return (
        "Make one topic per commit, run nix fmt before each commit when the "
        "project is a Nix flake, and follow Conventional Commits. "
    )


def reviewer_gate_sentences() -> str:
    """The machine gate sentences of the reviewer prompt (issue 773). The
    factory skill scopes its named gate commands to this repository
    (reviewer role, step 5), so the prompt of the instance that serves this
    repository names them, and the prompt of every other instance names no
    gate command of genixis: it points at the rule of the skill, and the
    leg gates itself with the commands of the project that it reviews. The
    forge hook test path applies to this repository alone, because no trunk
    of a produced project carries the file.
    """
    if FACTORY_REPO:
        return (
            "Run the machine gate in this worktree: nix fmt -- --ci, then "
            "nix flake check --impure. When the diff touches the forge hook, also run: "
            "python3 modules/programs/cli/claude/forge-hook-test.py. "
        )
    return (
        "Run the machine gate of this project in your worktree, with the "
        "commands of the project that the reviewer role of the factory skill names. "
    )


def issue_source(entity: int, payload: dict, resume: str) -> str:
    """The entity payload sentences of a leg that works an issue: the payload
    read, or the cut fallback, and the sentences of a resumed leg (issue
    #311, issue #524). The worker leg and the refinement leg share them.
    """
    if payload.get("cut"):
        source = (
            payload_cut_note(payload)
            + f"Read the issue and every comment first, with: tea issues {entity} --comments. "
        )
    else:
        source = (
            "The brief carries the entity payload at its end, read at "
            f"{payload['time']}: the issue {entity} with its comments, the output of "
            f"tea issues {entity} --comments. That payload is the first entity read of this leg. "
            "Re-read the entity with the same command when you need a state newer than that time. "
        )
    return source + resume_note(
        resume,
        "What changed since that leg ended sits in the payload: read the comments of the issue "
        "that the prior leg has not seen.",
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
    trunk: str = "",
) -> str:
    """The brief of a worker leg: the entity source, the worker role rules, and the payload tail."""
    source = issue_source(entity, payload, resume)
    pull_base = (
        f"Open the pull request against the serving trunk {trunk} with "
        f"tea pulls create --base {trunk}. "
        if trunk
        else "Open the pull request against the default branch with tea pulls create. "
    )
    return (
        f"You are a worker leg of the factory loop on branch {branch} of project {PROJECT_DIR}. "
        f"Work issue {entity} of this repository. "
        + source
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
    """
    source = issue_source(entity, payload, resume)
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
        "question per class that waits for the owner, the blocked step, and what you verified. "
        + prompt_stop(False, "issue")
        + payload_tail(payload)
    )


def research_prompt(entity: int, branch: str, payload: dict, cause: str = "") -> str:
    """The brief of a research leg (issue 631, stage 2). The cleared ask
    status of a final refinement started the leg inside the breed bound, and
    the leg writes no code: it outlines the implementation and its
    feasibility of the refined brief as one record comment on its issue.
    The record begins with the research mark, the word that tells the
    dispatcher that the record sits: the marked comment frees the research
    entry of the branch and starts one adversarial review of the approaches,
    inside the same bound. The leg resumes no session, so a repeated
    research run reads the issue fresh, and it runs never windowed, because
    a chained start names no permission mode.
    """
    source = issue_source(entity, payload, "")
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
        "Post one record comment on the issue that holds your approaches. Begin the comment "
        f"with the research mark {RESEARCH_MARK} as its first word, so the dispatcher starts "
        "the adversarial review of your approaches and a person reads record and verdict. "
        "Run one plain command in each shell call: no pipe, no chain, no loop, no command "
        "substitution, no shell variable. "
        "Stop after the record comment. "
        + prompt_stop(False, "issue")
        + payload_tail(payload)
    )


def research_review_prompt(
    entity: int, branch: str, payload: dict, cause: str = ""
) -> str:
    """The brief of the adversarial review of a research record (issue 631,
    stage 2). The marked record comment of the research leg started this
    leg inside the breed bound. The review attacks each approach of the
    record and posts one verdict comment that begins with the same mark: a
    marked verdict frees the review entry of the branch and chains nothing,
    so the person reads record and verdict as the last words of the thread.
    The review writes no code and fixes nothing: it names what breaks each
    approach, what it costs, and what it misses. The leg resumes no session,
    because an adversarial review reads independently of the author it
    attacks.
    """
    source = issue_source(entity, payload, "")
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
        "Read the research record comment of the issue, the comment that begins with the "
        f"research mark {RESEARCH_MARK}, then attack each approach it outlines: name what "
        "breaks it, what it costs, and what it misses. Weigh the approaches against each "
        "other, and name the one you would implement and why. "
        + source
        + "Follow the factory skill, role worker, with the deltas of the review of research: "
        "no code, one verdict. "
        "Post one verdict comment on the issue that holds your findings. Begin the comment "
        f"with the research mark {RESEARCH_MARK} as its first word, so the dispatcher reads "
        "the end of this review thread and chains nothing. "
        "Run one plain command in each shell call: no pipe, no chain, no loop, no command "
        "substitution, no shell variable. "
        "Stop after the verdict comment. "
        + prompt_stop(False, "issue")
        + payload_tail(payload)
    )


def nudge_prompt(
    entity: int,
    branch: str,
    cause: str,
    payload: dict,
    windowed: bool = False,
    resume: str = "",
    trunk: str = "",
) -> str:
    """The brief of a nudge leg: the cause, the entity source of the pull request, and the nudge rules."""
    cause = cause or f"A person asked for more work on pull request {entity}. "
    if payload.get("cut"):
        source = (
            payload_cut_note(payload)
            + f"Read the pull request with: tea pulls {entity}. "
            f"Read its comments with: tea comments list {entity}. "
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
    resumed = resume_note(
        resume,
        "What changed since that leg ended names the cause above and the comments of the "
        "pull request in the payload.",
    )
    return (
        f"You are a worker leg of the factory loop on branch {branch} of project {PROJECT_DIR}. "
        f"{cause}"
        + source
        + resumed
        + "Follow the factory skill, role worker. Address the blocking findings by name. "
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
            + f"Read the pull request with: tea pulls {entity}. "
            f"Read its comments with: tea comments list {entity}. Read {issue_part}. "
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
        + "Score the five risk signals of the skill. "
        "Read the pull request, its comments, and its issue again immediately before the verdict "
        "comment: the worker leg can write its closing comment after your first read, so name no "
        "comment as missing that the entity holds at that moment. "
        "Comment your verdict on the pull request. "
        "Stop after the verdict comment. When a command stops at a permission prompt, comment on "
        "the pull request that you are blocked, and stop." + payload_tail(payload)
    )


def print_prompt(kind: str, entity: int, windowed: bool = False) -> int:
    """Print the prompt of one role for one entity, with the entity payload
    rendered and its read time named, and start no leg (issue #388). A hand
    spawner passes the printed text to project spawn, so a hand-spawned leg
    and a looped leg receive the same brief shape. The worker role takes an
    issue number, and its payload fetch owns the cut fallback of the looped
    path. The windowed variant of the worker role prints the brief of a
    watched leg (issue #470): the hand spawner then passes a permission mode
    that waits, and answers the prompts of the session. The nudge and
    reviewer roles take a pull request number. One pull read resolves the
    linked issue of both and the nudge branch, the same fields the event
    path records at enqueue time. A pull read that fails fails the command,
    because the nudge prompt would name no branch. The hand spawner must see
    the failure, not paste a broken brief.
    """
    if kind == "worker":
        payload = entity_payload(kind, entity, None)
        branch = WORKER_BRANCH.format(n=entity)
        sys.stdout.write(
            worker_prompt(
                entity,
                branch,
                payload,
                windowed,
                trunk=named_trunk(selected_trunk(branch)),
            )
        )
        return 0
    if kind == "refinement":
        payload = entity_payload(kind, entity, None)
        sys.stdout.write(
            refinement_prompt(entity, WORKER_BRANCH.format(n=entity), payload)
        )
        return 0
    if kind == "research":
        payload = entity_payload(kind, entity, None)
        sys.stdout.write(
            research_prompt(entity, RESEARCH_BRANCH.format(n=entity), payload)
        )
        return 0
    if kind == "research-review":
        payload = entity_payload(kind, entity, None)
        sys.stdout.write(
            research_review_prompt(entity, RESEARCH_BRANCH.format(n=entity), payload)
        )
        return 0
    try:
        pull = tea_read("pulls", str(entity))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.error("could not read pull request %s for the prompt: %s", entity, err)
        return 1
    body = str(pull.get("body") or "") if isinstance(pull, dict) else ""
    issue = linked_issue(body)
    payload = entity_payload(kind, entity, issue)
    if kind == "nudge":
        branch = ref_name(pull.get("head")) if isinstance(pull, dict) else ""
        if not branch:
            log.error("pull request %s names no head branch", entity)
            return 1
        sys.stdout.write(
            nudge_prompt(
                entity, branch, "", payload, trunk=named_trunk(selected_trunk(branch))
            )
        )
        return 0
    sys.stdout.write(
        reviewer_prompt(entity, REVIEWER_BRANCH.format(n=entity), issue, payload)
    )
    return 0


def build_worker_prompt(
    entity: int,
    branch: str,
    cause: str,
    issue,
    payload: dict,
    windowed: bool,
    resume: str,
    trunk: str,
) -> tuple[str, str]:
    """The worker row of the prompt table: the worker brief and the worker plan."""
    return (
        worker_prompt(entity, branch, payload, windowed, resume, trunk),
        WORKER_PLAN,
    )


def build_nudge_prompt(
    entity: int,
    branch: str,
    cause: str,
    issue,
    payload: dict,
    windowed: bool,
    resume: str,
    trunk: str,
) -> tuple[str, str]:
    """The nudge row of the prompt table: the nudge brief and the worker plan."""
    return (
        nudge_prompt(entity, branch, cause, payload, windowed, resume, trunk),
        WORKER_PLAN,
    )


def build_refinement_prompt(
    entity: int,
    branch: str,
    cause: str,
    issue,
    payload: dict,
    windowed: bool,
    resume: str,
    trunk: str,
) -> tuple[str, str]:
    """The refinement row of the prompt table: the refinement brief and the
    worker plan.
    """
    return refinement_prompt(entity, branch, payload, resume, cause), WORKER_PLAN


def build_research_prompt(
    entity: int,
    branch: str,
    cause: str,
    issue,
    payload: dict,
    windowed: bool,
    resume: str,
    trunk: str,
) -> tuple[str, str]:
    """The research row of the prompt table: the research brief and the worker plan."""
    return research_prompt(entity, branch, payload, cause), WORKER_PLAN


def build_research_review_prompt(
    entity: int,
    branch: str,
    cause: str,
    issue,
    payload: dict,
    windowed: bool,
    resume: str,
    trunk: str,
) -> tuple[str, str]:
    """The research-review row of the prompt table: the review brief and the
    worker plan.
    """
    return research_review_prompt(entity, branch, payload, cause), WORKER_PLAN


def build_reviewer_prompt(
    entity: int,
    branch: str,
    cause: str,
    issue,
    payload: dict,
    windowed: bool,
    resume: str,
    trunk: str,
) -> tuple[str, str]:
    """The reviewer row of the prompt table: the review brief and the
    reviewer plan.
    """
    return reviewer_prompt(entity, branch, issue, payload), REVIEWER_PLAN


# the dispatch table of the spawn: one prompt builder per leg kind, and
# each builder answers the prompt and its plan. The worker row serves a
# kind the table names not, the shape of the condition chain it replaces
PROMPT_BUILDERS = {
    "worker": build_worker_prompt,
    "nudge": build_nudge_prompt,
    "refinement": build_refinement_prompt,
    "research": build_research_prompt,
    "research-review": build_research_review_prompt,
    "reviewer": build_reviewer_prompt,
}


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


def stop_leg_units(unit: str, agent_unit: str, branch: str) -> None:
    """Stop the two instances of one branch before the spawn starts them.
    The stop answer reaches the log, because the stop is the only guard
    before the first start: a denial leaves a leftover instance active,
    and the warning names the cause that the plain failure of the spawn
    then carries (the empty envelope files name no code). The stop clears
    a leftover of a crashed leg, because the start of an active unit
    would run nothing and the envelope read would answer the old spawn;
    the stop of an already dead instance answers success or a logged
    warning.
    """
    try:
        result = subprocess.run(
            [SYSTEMCTL_BIN, "stop", unit, agent_unit],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("pre-spawn stop of the instances of %s failed: %s", branch, err)
    else:
        if result.returncode != 0:
            log.warning(
                "pre-spawn stop of the instances of %s answered %s, so the "
                "first start of the spawn can run nothing",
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
    supervisor of the leg and its sessions stay in the cgroup; the unit
    ends when the last process leaves (systemd.service(5), ExitType=).
    The stdout and stderr of the unit land in files of the leg state,
    because the envelope carries the exit code in meta, so the file
    replaces the pipe for both.
    """
    slug = leg_slug(branch)
    agent_unit = f"leg-agent-{PROJECT_UNIT_SEGMENT}@{slug}"
    unit = f"leg-unit-{PROJECT_UNIT_SEGMENT}@{slug}"
    stop_leg_units(unit, agent_unit, branch)
    # the clear before the first start (issue 653) gives the first start the
    # clear that each retry start holds, because the pre-spawn stop reads no
    # second chance: the docstring of the clear names the stale-envelope
    # hazard it answers
    clear_spawn_envelopes(runtime, branch)
    agent_cause = start_leg_agent(agent_unit, runtime)
    if agent_cause:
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
        # and the supervisor before the failure comment
        teardown_leg_runtime(runtime, branch)
        return code, envelope, None, failure_cause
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
    that ran on it, so none of the three names a base; on the worktree of an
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
) -> tuple[int, SpawnEnvelope | None, LegRuntime | None, str]:
    """Run project spawn --headless and parse the phase 3 envelope, and
    answer (code, envelope, runtime, failure_cause). Exit codes 11 and 12
    are retried with a delay; every other failure goes back to the caller,
    which comments on the entity. The failure_cause is the empty string
    when an envelope answered — the envelope phases report their own error
    codes — and otherwise names the phase that failed and its error line,
    so the comment of a pre-envelope failure carries them (issue 621). The
    cause opens the prompt of a nudge leg: it says what
    started the leg. The payload fetch (issue #311) runs once here, before
    the retry loop, so every retry of one spawn speaks of the same read. A
    windowed event (issue #470) swaps the permission mode: the session
    waits at its prompts, and the owner answers them in the view window.
    The reviewer leg is never windowed, because it edits nothing.

    A worker, nudge, or refinement leg of a branch with a recorded session
    resumes it (issue #524): the prompt carries the sentences of a resumed
    leg, and the command carries --resume with the transcript UUID. A
    reviewer leg, a research leg, a research-review leg, and a windowed leg
    resume nothing — the reviewer and the adversarial review read
    independently, the research leg reads its issue fresh for the token cost
    that dedicated it (issue 631, stage 4), and a resumed session keeps its
    launch flags, so the
    waiting mode of a windowed launch may never reach a session that a plain
    leg started under dontAsk (machine decision 29 of the README). The
    refinement leg is never windowed (machine decision 34), and neither is a
    research leg nor its review, because a chained start names no permission
    mode. The research spawn
    names the verified trunk like a worker spawn, because the tool applies a
    base to a new branch alone.

    Under the sandbox tier (issue 607) the runtime names the per-leg state
    of the branch — the harness config directory, the agent socket, the
    template instances — and None answers a spawn of the code before the
    tier, so the caller records only what exists.
    """
    payload = entity_payload(kind, entity, issue)
    resume = ""
    if kind in ("worker", "nudge", "refinement") and not windowed:
        resume = resume_uuid(branch)
    # the selection of the leg (issue 640): the prompts name it through
    # named_trunk, and the base flag below names it directly, because the
    # flag also carries the default branch of a project that names no
    # trunk
    selection = selected_trunk(branch, trunk_set() if trunks is None else trunks)
    prompt_trunk = named_trunk(selection)
    prompt, plan = PROMPT_BUILDERS.get(kind, build_worker_prompt)(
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
    runtime = prepare_leg_runtime(branch)
    if runtime is None:
        return spawn_plain_scope(spawn_args, branch)
    return spawn_tier_leg(spawn_args, runtime, branch)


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
    the envelope and the exit code of the spawn back; the sandboxed unit of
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
        # the exit code of the spawn lives in the envelope; a lost envelope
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
    of an envelope that answered; the cause carries the phase that failed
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
    that names this file, so an exception inside prepare_leg_runtime names
    that function and not the library call inside it. The name rides the
    failure comment of the event (issue 621).
    """
    phase = ""
    tb = exc.__traceback__
    while tb is not None:
        if tb.tb_frame.f_code.co_filename == __file__:
            phase = tb.tb_frame.f_code.co_name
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


# --------------------------------------------------------------- receiver


class Receiver(BaseHTTPRequestHandler):
    """The webhook receiver: one thread per delivery, with a request deadline
    and a signature check before any payload work.
    """

    server_version = "genixis-dispatcher/1"
    # StreamRequestHandler.setup() applies this to the socket. A read that
    # exceeds it raises socket.timeout, and handle_one_request() answers by
    # closing the connection, so no thread waits for a silent client.
    timeout = READ_TIMEOUT

    def handle(self) -> None:
        """Run one connection under the request deadline, and end quietly on a dead connection."""
        # one deadline for the whole request, whatever the sending pattern.
        # Every socket timeout bounds a single operation, so a client that
        # dribbles one byte at a time stays under all of them. The timer
        # closes the socket at the deadline, so a blocked read ends at once
        # and a dribbling read ends on its next byte, and the thread
        # returns. _reply() cancels the timer, so the deadline bounds the
        # request, not the work that follows the reply.
        self.request_timer = threading.Timer(REQUEST_TIMEOUT, self._expire)
        self.request_timer.daemon = True
        self.request_timer.start()
        try:
            super().handle()
        except ConnectionError as err:
            # a cut connection, or a client that hangs up mid-request, ends a
            # read or a write on a dead socket, and the stdlib answers a
            # failed parse with an error reply on it. The thread ends the
            # request quietly here, or the error handler of the server
            # prints the traceback on stderr (issue #280).
            log.info(
                "request from %s ended on a dead connection: %s",
                self.address_string(),
                err,
            )
        finally:
            self.request_timer.cancel()

    def _expire(self) -> None:
        # shutdown() wakes the blocked read of the handler thread; close()
        # alone does not
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _reply(self, status: int, text: str) -> None:
        raw = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)
        self.wfile.flush()
        # the reply is written, so the request is complete: stop the timer
        self.request_timer.cancel()

    def do_GET(self) -> None:
        """Answer the health check."""
        if self.path == "/healthz":
            self._reply(200, "ok\n")
        else:
            self._reply(404, "not found\n")

    def do_POST(self) -> None:
        """Check one delivery, queue its payload, and sweep the spool."""
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > BODY_LIMIT:
            self._reply(400, "bad length\n")
            return
        body = self.rfile.read(length)
        try:
            secret = read_secret()
        except OSError:
            log.error("cannot read the webhook secret file")
            self._reply(500, "no secret\n")
            return
        if not hmac.compare_digest(signature(self.headers, body, secret), "ok"):
            self._reply(403, "bad signature\n")
            return
        try:
            payload = json.loads(body)
        except ValueError:
            self._reply(400, "bad json\n")
            return
        event_type = (
            self.headers.get("X-Forgejo-Event")
            or self.headers.get("X-Gitea-Event")
            or self.headers.get("X-GitHub-Event")
            or ""
        )
        delivery = (
            self.headers.get("X-Forgejo-Delivery")
            or self.headers.get("X-Gitea-Delivery")
            or self.headers.get("X-GitHub-Delivery")
            or ""
        )
        delivery = delivery or hashlib.sha256(body).hexdigest()[:16]
        # answer first, then work: forgejo records the delivery as soon as
        # it has the response, and a duplicate delivery is skipped by name
        self._reply(200, "accepted\n")
        try:
            if event_type == "ping":
                log.info("ping delivery, ignore")
            else:
                handle_payload(event_type, payload, delivery)
        except Exception:  # noqa: BLE001 - the receiver must stay up
            log.exception("payload handling failed")
        sweep()

    def log_message(self, fmt: str, *args) -> None:  # journal, not stderr noise
        """Route the access log of the stdlib server to the journal."""
        log.info("%s - %s", self.address_string(), fmt % args)


def signature(headers, body: bytes, secret: bytes) -> str:
    """Compare the HMAC-SHA256 of the raw body with the header, in
    constant time. Returns "ok" or a different string, never the digest.
    """
    expected = hmac.new(secret, body, hashlib.sha256).hexdigest()
    for header in ("X-Forgejo-Signature", "X-Gitea-Signature", "X-Hub-Signature-256"):
        given = headers.get(header)
        if given is None:
            continue
        if given.startswith("sha256="):
            given = given[len("sha256=") :]
        if hmac.compare_digest(given.strip().lower(), expected):
            return "ok"
    return "mismatch"


def serve() -> None:
    """Run the webhook receiver until the process ends."""
    if not SECRET_FILE:
        log.error("DISPATCHER_WEBHOOK_SECRET_FILE is not set")
        sys.exit(2)
    init_state()
    server = ThreadingHTTPServer((BIND, PORT), Receiver)
    log.info(
        "receiver on %s:%s, project %s, repository %s", BIND, PORT, PROJECT_DIR, REPO
    )
    server.serve_forever()


# ------------------------------------------------------------- fallback


def poll_issue_detail(number: int) -> dict:
    """The detail read of one issue, with its comments and its labels."""
    detail = subprocess.run(
        [
            TEA,
            "issues",
            str(number),
            "--comments",
            "--output",
            "json",
            "--repo",
            REPO,
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    ).stdout
    return json.loads(detail)


def poll_issue_labels(number: int, detail_data: dict, baseline: bool) -> bool:
    """Route the status edges of one open issue from the label state of its
    detail read (issue 631), and answer whether the issue holds the ask
    status. The diff against the state that labels.json records reaches the
    same edges as the webhook path. The first sighting of an issue records
    its baseline, the same rule as the comments, and the only edge labels
    are human-only in forge.humanLabels, so the diff needs no filter on the
    author of the change: the ready label that the dispatcher itself writes
    records its state with the write, so this diff never sees it. The ask
    clear routes as the ruled transition of stage 2 when no edge came with
    it: a re-set that adds a status routes its edge alone, and a person that
    clears the ask status by hand fires the chain on this path alone, the
    deviation that the record names, because the poll reads no author. The
    event name of a pass carries the time of it, so a second edge of the
    same issue inside the prune window of the processed records still
    queues its leg.
    """
    poll_labels = label_names(detail_data.get("labels"))
    poll_name = f"poll-label-{number}-{int(time.time())}"
    edges, ask_cleared = label_diff(number, poll_labels)
    if not baseline and edges:
        route_label_edges(
            poll_name,
            number,
            edges,
            NEEDS_OWNER_LABEL in poll_labels,
        )
    elif not baseline and ask_cleared:
        final_refinement(poll_name, number)
    return INPUT_LABEL in poll_labels


def poll_issue_comments(
    number: int,
    issue: dict,
    comments: list,
    asks: bool,
    baseline: bool,
    seen: int,
) -> None:
    """Route each new comment of one open issue: the agent comments release,
    and the comments of a person take the same human surface as the webhook
    path (issue #525): the comment resets the wake bounds, a command queues
    the leg, and plain prose continues a thread that the loop stopped under
    the needs-owner label. The listing entry carries the label state, so the
    reset writes no label removal when the issue holds none (issue #582).
    """
    for comment in comments:
        comment_id = as_int(comment.get("id")) or 0
        if comment_id <= seen:
            continue
        body = str(comment.get("body") or "")
        if str(comment.get("author", "")).lower() == AGENT_LOGIN:
            # the stall report of a stalled leg releases nothing
            # (issue #665): it names the block of the predecessor,
            # and the replacement leg of the same entity may already
            # hold the slot when the poll reads the report. A
            # stop-failure report releases nothing for the same cause
            # (issue #696). The research mark (issue 631, stage 2)
            # frees the research entries of the entity alone and
            # starts the adversarial review, the same surface as the
            # webhook path
            if is_dispatcher_note(body):
                continue
            if is_research_record(body):
                research_record_comment(number, f"poll-{comment_id}")
                continue
            freed = release_entity(number)
            if freed and is_wake_command(body):
                wake_released(number, freed, f"poll-{comment_id}")
            continue
        held = NEEDS_OWNER_LABEL in label_names(issue.get("labels"))
        wake_reset(number, held)
        if not baseline:
            if is_loop_command(body) or is_watch_command(body):
                queue_gated_issue(f"poll-{comment_id}", number, body)
            elif held:
                queue_held_issue(f"poll-{comment_id}", number)
            elif asks:
                queue_answered_issue(f"poll-{comment_id}", number)


def poll_issues(
    cursor: PollCursor,
    ci: dict[str, PollCiSeen],
    prc: dict[str, int],
    baseline: bool,
) -> None:
    """The issue pass of the poll fallback: read the open issues, route the
    label edges and the new comments of each, and prune the label state of
    the issues that left the open listing, so a re-opened issue takes the
    baseline of the poll again (issue 631, machine decision 34). The ci and
    prc maps serve the pull request pass alone, and the uniform signature
    of the dispatch table carries them anyway.
    """
    listing = subprocess.run(
        [
            TEA,
            "issues",
            "list",
            "--state",
            "open",
            "--output",
            "json",
            "--repo",
            REPO,
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    ).stdout
    open_issues = []
    for issue in json.loads(listing):
        number = as_int(issue.get("index"))
        if number is None:
            continue
        open_issues.append(number)
        detail_data = poll_issue_detail(number)
        comments = detail_data.get("comments") or []
        asks = poll_issue_labels(number, detail_data, baseline)
        seen = as_int(cursor["issues"].get(str(number))) or 0
        poll_issue_comments(number, issue, comments, asks, baseline, seen)
        if comments:
            cursor["issues"][str(number)] = max(
                seen, max(as_int(c.get("id")) or 0 for c in comments)
            )
    with state_lock:
        label_state: LabelsState = load_json(state_path("labels.json"), {})
        for key in [key for key in label_state if as_int(key) not in open_issues]:
            label_state.pop(key, None)
        store_json(state_path("labels.json"), label_state)


def poll_new_pull(
    cursor: PollCursor, number: int, head: str, pull: dict, baseline: bool
) -> None:
    """Queue the reviewer leg of one pull request the cursor has not seen,
    and record it as queued.
    """
    if str(number) not in cursor["prs"]:
        if not baseline:
            enqueue(
                f"poll-pr-{number}",
                "reviewer",
                number,
                REVIEWER_BRANCH.format(n=number),
                linked_issue(pull.get("body") or ""),
                "poll: new pull request",
                head,
            )
        cursor["prs"].append(str(number))


def poll_pull_comments(
    number: int, head: str, baseline: bool, prc: dict[str, int]
) -> None:
    """Route each new comment of one open pull request (issue #525): the
    poll reads them for the same surface as the webhook. The final comment
    of a released leg wakes through the same rule, a command comment of a
    person continues the work, and plain prose continues a thread that the
    loop stopped under the needs-owner label. The prc map is the comment
    cursor of the pull requests, filled by the caller before the pass.
    """
    try:
        listed = tea_read("comments", "list", str(number))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not read the comments of pull request %s: %s", number, err)
        listed = []
    comments = listed if isinstance(listed, list) else []
    seen_prc = as_int(prc.get(str(number))) or 0
    for comment in comments:
        comment_id = as_int(comment.get("id")) or 0
        if comment_id <= seen_prc:
            continue
        body = str(comment.get("body") or "")
        if str(comment.get("author", "")).lower() == AGENT_LOGIN:
            # the stall report of a stalled leg releases nothing
            # (issue #665): it names the block of the predecessor,
            # and the replacement nudge leg of the same pull request
            # may already hold the slot when the poll reads the
            # report. A stop-failure report releases nothing for the
            # same cause (issue #696)
            freed = None if is_dispatcher_note(body) else release_entity(number)
            if freed and is_wake_command(body):
                wake_released(number, freed, f"poll-prc-{comment_id}")
            continue
        # the continuation decides on the label state before the
        # reset (issue #525), the state that the payload of a webhook
        # delivery carries: the reset below removes the label of this
        # entity when it holds one, so a read after it finds no
        # label, and no plain comment would ever continue a stopped
        # thread. The same state rules the label write of the reset
        # (issue #582)
        held = NEEDS_OWNER_LABEL in pull_labels(number)
        wake_reset(number, held)
        if baseline:
            continue
        if is_loop_command(body) or is_watch_command(body):
            enqueue(
                f"poll-prc-{comment_id}",
                "nudge",
                number,
                head,
                None,
                "poll: command comment on the pull request",
                head,
                windowed=is_watch_command(body),
            )
        elif held:
            cause = (
                f"A person answered on pull request {number}, which a bound of "
                "the loop had stopped. Address the cause that the bound comment "
                "named."
            )
            enqueue(
                f"poll-prc-{comment_id}",
                "nudge",
                number,
                head,
                None,
                "poll: plain comment on a needs-owner pull request",
                head,
                cause,
            )
    if comments:
        prc[str(number)] = max(
            seen_prc, max(as_int(c.get("id")) or 0 for c in comments)
        )


def poll_pull_ci(
    pull: dict, number: int, head: str, baseline: bool, ci: dict[str, PollCiSeen]
) -> None:
    """Read the newest CI status of one open pull request, the same red gate
    the status delivery tells the receiver: a failure on a head that the
    cursor has not seen red starts one nudge leg, with the bound of
    gate_red. A pending or unreadable status changes nothing, because the
    webhook owns the transitions. The ci map is the CI cursor, filled by
    the caller before the pass.
    """
    status = str(pull.get("ci") or "").lower()
    seen = ci.get(str(number)) or {}
    sha = str(seen.get("sha") or "")
    if status == RED_STATE:
        fresh = pull_head_sha(number)
        if fresh and (baseline or sha != fresh):
            if not baseline:
                gate_red(number, head, fresh, f"poll-red-{number}-{fresh[:12]}")
        if fresh:
            ci[str(number)] = {"sha": fresh}
    elif status == GREEN_STATE:
        if not baseline:
            gate_green(number)
        ci[str(number)] = {"sha": sha} if sha else {}
    else:
        ci[str(number)] = {"sha": sha} if sha else {}


def poll_pulls(
    cursor: PollCursor,
    ci: dict[str, PollCiSeen],
    prc: dict[str, int],
    baseline: bool,
) -> None:
    """The pull request pass of the poll fallback: read the open ai/ pull
    requests, queue the reviewer of each new one, route the new comments and
    the newest CI status of each, and prune the ci entries of the pull
    requests that left the open listing.
    """
    pulls = subprocess.run(
        [
            TEA,
            "pulls",
            "list",
            "--state",
            "open",
            "--output",
            "json",
            "--fields",
            "ci,index,head,body",
            "--repo",
            REPO,
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    ).stdout
    open_numbers = []
    for pull in json.loads(pulls):
        number = as_int(pull.get("index"))
        head = ref_name(pull.get("head"))
        if number is None or not head.startswith(AI_PREFIX):
            continue
        open_numbers.append(str(number))
        poll_new_pull(cursor, number, head, pull, baseline)
        poll_pull_comments(number, head, baseline, prc)
        poll_pull_ci(pull, number, head, baseline, ci)
    for gone in [key for key in ci if key not in open_numbers]:
        ci.pop(gone)


# the dispatch table of the poll fallback: one named handler per forge
# surface, with the label its failure log names. A failure of one pass
# costs the other pass nothing, the same shape the two try blocks held.
# Both rows carry the cursor and its two filled maps, so one signature
# serves every row
POLL_PASSES = (
    ("poll of the issues", poll_issues),
    ("poll of the pull requests", poll_pulls),
)


def poll() -> None:
    """The fallback of the bridge receiver: read the open issues with tea,
    queue a worker event for each new command comment, route the status
    edges of each open issue from the label state of its detail read (issue
    631), read the newest CI status of each open ai/ pull request, then
    sweep. The cursor file holds
    the newest comment id of each issue and of each open ai/ pull request,
    the pull requests it already queued for review, and the last CI status
    with its head sha that it saw on each of them. A first poll without a
    usable cursor records the baseline and queues nothing, so the fallback
    never replays the whole comment or CI history of the repository. A
    cursor without the prc map is no usable baseline (issue #525): it
    predates the pull request comments, and its issue entries cover the
    gated issues of the old listing only, so the widened surface would read
    the whole history as new once.
    """
    init_state()
    cursor_path = state_path("poll-cursor.json")
    cursor: PollCursor = load_json(cursor_path, {"issues": {}, "prs": [], "ci": {}})
    # a cursor without the prc map is pre-upgrade, and the default of
    # load_json answers a missing or unreadable cursor file the same way:
    # both record the baseline, or the first poll after the upgrade would
    # replay every comment that the widened surface newly reads
    baseline = "prc" not in cursor
    ci: dict[str, PollCiSeen] = cursor.setdefault("ci", {})
    prc: dict[str, int] = cursor.setdefault("prc", {})
    if baseline:
        log.info("no usable poll cursor: record the baseline, queue nothing")
    for fail_label, run_pass in POLL_PASSES:
        try:
            run_pass(cursor, ci, prc, baseline)
        except (OSError, ValueError, subprocess.SubprocessError) as err:
            log.warning("%s failed: %s", fail_label, err)
    store_json(cursor_path, cursor)
    sweep()


def release_branch(branch: str) -> int:
    """Free the in-flight entry of one branch at once (issue #605): the
    owner step for an entry that a crashed or a misbehaving leg holds. The
    release drops the entry and stops the session of the leg, the same
    machinery as every other release, and it wakes nothing: the wake rule
    reads only the comment of the agent login. A queued event of the branch
    runs on the next sweep pass. The command starts no leg and reads no
    forge entity, so it works whatever the harness and the forge answer.
    """
    entry = inflight().get(branch)
    if not isinstance(entry, dict):
        print(f"no in-flight entry holds the branch {branch}")
        return 1
    release_inflight(branch)
    print(
        f"released the entry of {branch}: the session "
        f"{entry.get('session_id') or entry.get('session')} stopped, and a "
        "queued event of the branch runs on the next sweep pass"
    )
    return 0


def main(argv: list[str]) -> int:
    """Route one command line to serve, sweep, poll, release, or the prompt printer."""
    logging.basicConfig(
        level=os.environ.get("DISPATCHER_LOG", "INFO"),
        format="%(levelname)s %(name)s %(message)s",
    )
    if len(argv) == 2 and argv[1] in ("serve", "run", "poll"):
        {"serve": serve, "run": sweep, "poll": poll}[argv[1]]()
        return 0
    if len(argv) == 3 and argv[1] == "release" and argv[2]:
        return release_branch(argv[2])
    if (
        len(argv) in (4, 5)
        and argv[1] == "prompt"
        and argv[2]
        in (
            "worker",
            "nudge",
            "reviewer",
            "refinement",
        )
        and (len(argv) == 4 or (argv[2] == "worker" and argv[4] == WATCH_WORD))
    ):
        entity = as_int(argv[3])
        if entity is not None and entity > 0:
            return print_prompt(argv[2], entity, len(argv) == 5)
    print(
        "usage: dispatcher.py serve|run|poll\n"
        "       dispatcher.py release <branch>\n"
        f"       dispatcher.py prompt worker <issue> [{WATCH_WORD}]\n"
        "       dispatcher.py prompt refinement <issue>\n"
        "       dispatcher.py prompt nudge|reviewer <pull request>",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
