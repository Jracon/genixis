"""The sandbox tier of the legs (issue 607, section S of issue 393).

Each spawned leg runs inside an instance of the leg-unit template of the
tier, on the system manager, whose properties the tier module authored
(modules/services/sandbox-tier.nix). This module builds the per-leg state
that a sandboxed spawn needs: the harness config directory, the agent
socket, the ssh transport of the git push, the overlay layer and the
shared-tree reconcile of the overlay tier (issue 827), and the teardown
that ends the sandbox half of a leg after its session stopped.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from common import CLAUDE, GIT, PROJECT_DIR, REPO, log
from records import InflightEntry, LegRuntime

# the sandbox tier of issue 607 (section S of issue 393): each spawned leg
# runs inside an instance of the leg-unit template of the tier, on the
# system manager, whose properties the tier module authored
# (modules/services/sandbox-tier.nix). The tier knob is the environment of
# the receiver units (dispatcher.nix, DISPATCHER_TIER). Without it every
# spawn runs on the plain scope of the code before the tier, so the loop
# keeps working on a host without the tier, and the missing knob degrades
# to the unbounded state that the probe harness quotes. The unit properties
# never travel through a spawn call: a transient-unit spawn passes its
# properties beside the unit name in one authorized call, so a polkit
# delegation scoped to unit names could not stop a caller from smuggling
# any property, above all User=, into a leg-named unit. StartUnit carries
# no properties, so the dispatcher starts the root-authored template
# instance and passes only the per-spawn argv and env. They ride the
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
# the overlay layer tree of the overlay tier (issue 827): one copy-on-write
# layer directory per branch, in a root of its own beside the cache
# carve-out (issue 866). The ExecStartPre lines of the leg template mount
# the upper and work directories of the layer over the project root, and
# the binds of the template carry the layer directory of the unit's own
# leg alone (modules/services/sandbox-tier.nix, layerTreeOf), so a write
# of a leg through the view lands in the layer, the host discards the
# layer when the leg ends, and no leg reaches the layer of another leg.
# The tree sits outside the staged members of the backup set
# (docs/backups.md), which fits a layer that exists to be discarded
LAYER_ROOT = Path(
    os.environ.get(
        "DISPATCHER_LAYER_ROOT",
        str(Path.home() / ".leg-overlay" / PROJECT_DIR),
    )
)
# the hardcoded root of the harness daemon socket dirs (issue 633): the
# bundle of the harness joins this root, cc-daemon-<uid>, and the first
# eight hex chars of the sha256 of the config directory into one path, and
# it honors no variable for the root, so the socket placement of a leg meets
# the harness there. The env override serves the stub harness, which writes
# nothing outside its temporary directory
DAEMON_TMP_ROOT = Path(os.environ.get("DISPATCHER_DAEMON_TMP_ROOT", "/tmp"))
# the git transport of a leg inside the tier: no file of ~/.ssh is visible
# beside the known-hosts pin, so ssh takes its options from the command
# line, its key from an agent that the dispatcher starts with the push key
# alone, and its host pin from the deployed home copy of the committed
# known_hosts file. The transport connects by the name of the forge ssh
# host: the ssh port of the forge is the publish of its container, the
# publish DNATs every connect to the container address, and the allow list
# of a leg unit names that address, so the name route works inside the tier
# (issue 658, modules/services/sandbox-tier.nix)
PUSH_KEY = os.environ.get("DISPATCHER_PUSH_KEY", "")
FORGE_HOST = os.environ.get("DISPATCHER_FORGE_HOST", "forgejo.local.jracon.xyz")
FORGE_SSH_HOST = os.environ.get("DISPATCHER_FORGE_SSH_HOST", "services")
FORGE_SSH_PORT = os.environ.get("DISPATCHER_FORGE_SSH_PORT", "222")
# the known_hosts pin of the forge (issue 805): the home copy that ssh.nix
# deploys from the committed file (modules/programs/cli/forge-known-hosts),
# the same pin the ssh of the owner reads, so every host that the flake
# configures carries the file by build and no leg depends on the checkout
# of another project. The tier binds the file read-only into every leg
# unit, because ProtectHome=tmpfs hides it otherwise. The units name the
# same path through DISPATCHER_KNOWN_HOSTS (dispatcher.nix), so the
# generated config holds no value that the code could drift away from; the
# leg-units check of lib/checks.nix holds the two sides together
FORGE_KNOWN_HOSTS = Path(
    os.environ.get(
        "DISPATCHER_KNOWN_HOSTS",
        str(Path.home() / ".ssh" / "forge_known_hosts"),
    )
)
SSH_ADD_BIN = os.environ.get("DISPATCHER_SSH_ADD", "ssh-add")
SYSTEMCTL_BIN = os.environ.get("DISPATCHER_SYSTEMCTL", "systemctl")
# the direnv binary of the host side of a spawn: the arming of the trunk
# .envrc runs in the dispatcher unit, outside the sandbox, where the profile
# of dev carries direnv, so the plain name serves every host that installs
# the home of dev through this flake
DIRENV_BIN = os.environ.get("DISPATCHER_DIRENV", "direnv")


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
    the socket path builder, issue 633).
    """
    return hashlib.sha256(config_dir.encode("utf-8")).hexdigest()[:8]


def daemon_socket_paths(config_dir: str) -> tuple[Path, Path]:
    """The two halves of the socket placement of one leg (issue 633). The
    socket directory of the leg state is the bind source that the leg-unit
    template instance on the system manager mounts over the hardcoded
    daemon root of the harness. The link beside it is the path that the
    attach of the view window and every claude call of the dispatcher
    resolve on the host, so both namespaces resolve one socket path to
    one inode. The link carries the name that the harness itself derives,
    so it matches the path that the harness computes, and one config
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
    of the unit. The rebuild covers the other half: a supervisor of a
    previous run that died without its own cleanup leaves its socket file
    behind, and a fresh supervisor could refuse to bind the path. The link
    may dangle until the supervisor binds. The spawn opens the view window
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
    leftover keeps serving through its open socket. The pre-spawn stop
    that follows the preparation ends it, so removing the path costs
    it nothing.
    """
    Path(agent_socket).unlink(missing_ok=True)


def layer_dir(branch: str) -> Path:
    """The overlay layer directory of one branch, below the layer root."""
    return LAYER_ROOT / leg_slug(branch)


def leg_unit_active(slug: str) -> bool:
    """True when the leg unit of one layer directory is active. A read that
    fails answers active, because the prune that calls it removes the layer
    of the branch: a wrong inactive would delete the layer of a live leg,
    and a wrong active keeps a dead layer until the next spawn prunes it.
    """
    try:
        result = subprocess.run(
            [
                SYSTEMCTL_BIN,
                "is-active",
                "--quiet",
                f"leg-unit-{PROJECT_UNIT_SEGMENT}@{slug}",
            ],
            capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("is-active read of the layer of %s failed: %s", slug, err)
        return True
    return result.returncode == 0


def prepare_leg_layer(branch: str) -> None:
    """Rebuild the overlay layer of one branch and reconcile its shared
    tree, after the pre-spawn stop of the spawn emptied the units of the
    branch (issue 827). The reconcile first: the overlay of the template
    covers the project root, so every worktree and every branch ref that a
    leg writes lives in its layer alone, and the shared tree below the
    layer stops moving when the tier runs. Two leftovers of the tree then
    break the next spawn, so the reconcile clears both: a worktree of the
    branch that the tree still holds makes the worktree claim of the spawn
    fail on an existing path, and a local branch ref behind the origin ref
    of the branch makes the push of the leg answer non-fast-forward, so the
    origin ref wins wherever it holds the newer tip. The layer rebuild
    second: the fresh upper, work, and view directories start empty. A
    layer of a crashed leg that a teardown never removed goes before them.
    A non-empty upper would leak the writes of the dead leg into the view
    of the new one. The view directory is the source of the view bind of
    the leg template. The first control fork of the unit is the start
    sitter. Its namespace setup chases every bind source through the root
    that the manager still sees. A view source that no spawn prepared
    kills that fork with status 226/NAMESPACE before ExecStart. That
    failure class struck the host on 2026-12-11, and issue 975 records
    it. The mkdir line of the unit runs after the sitter, so this
    function builds the source and the mkdir line stays the guard.
    """
    reconcile_branch_tree(branch)
    layer = layer_dir(branch)
    shutil.rmtree(layer, ignore_errors=True)
    try:
        (layer / "upper").mkdir(parents=True, mode=0o700)
        (layer / "work").mkdir(mode=0o700)
        (layer / "view").mkdir(mode=0o700)
    except OSError as err:
        log.warning("layer of %s did not prepare: %s", branch, err)
    layers = sorted(LAYER_ROOT.glob("*")) if LAYER_ROOT.is_dir() else []
    for stale in layers:
        if stale.name != layer.name and not leg_unit_active(stale.name):
            log.info("prune the layer of the inactive leg %s", stale.name)
            shutil.rmtree(stale, ignore_errors=True)


def reconcile_branch_tree(branch: str) -> None:
    """Align the shared tree of one branch with the forge, before the spawn
    of the branch mounts its overlay (issue 827). The tree walks first: a
    worktree of the branch in the shared tree holds a claim that the
    in-unit spawn of the overlay tier cannot take, because the worktree
    claim runs `git worktree add` on a path that exists, so the remove runs
    whenever the path holds a worktree of the tree. The refs walk second:
    the origin ref of the branch is the tip that the reviewed pulls moved,
    and the local ref behind it must follow, or the worktree claim of the
    spawn checks out the stale tip and the push of the leg answers
    non-fast-forward. The local ref ahead of the origin ref stays: it holds
    commits that no push carried, and the spawn continues them, the
    behavior of the tree before the tier. Every step logs a warning instead
    of raising, because the unit of the tier fails closed on a tree that
    the reconcile left broken: the claim of the spawn names the existing
    path, and the layer mounts over a project root that still answers.
    """
    tree = Path(leg_worktree(branch))
    main = tree.parent / "main"

    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [GIT, *args], cwd=main, capture_output=True, text=True, timeout=120
        )

    if tree.is_dir():
        removed = git("worktree", "remove", "--force", str(tree))
        if removed.returncode != 0:
            log.warning(
                "worktree remove of %s failed (%s), so the tree path goes directly",
                tree,
                (removed.stderr or "").strip()[:200],
            )
            shutil.rmtree(tree, ignore_errors=True)
            pruned = git("worktree", "prune")
            if pruned.returncode != 0:
                log.warning(
                    "worktree prune of %s failed: %s",
                    main,
                    (pruned.stderr or "").strip()[:200],
                )
    origin_ref = f"refs/remotes/origin/{branch}"
    local_ref = f"refs/heads/{branch}"
    if git("rev-parse", "--verify", "--quiet", origin_ref).returncode != 0:
        return
    if git("rev-parse", "--verify", "--quiet", local_ref).returncode == 0:
        ahead = git("merge-base", "--is-ancestor", origin_ref, local_ref)
        if ahead.returncode == 0:
            # the local ref holds the origin tip or more: a push carries
            # the difference, so the spawn continues the local ref
            return
    aligned = git("branch", "-f", branch, f"origin/{branch}")
    if aligned.returncode != 0:
        log.warning(
            "branch %s did not align with its origin ref: %s",
            branch,
            (aligned.stderr or "").strip()[:200],
        )


def remove_leg_layer(branch: str) -> None:
    """Remove the overlay layer of one branch, after its leg unit stopped
    (issue 827). The mount of the layer ends with the mount namespace of
    the unit, and the files of the layer stay behind in the layer tree, so
    the removal keeps the disk use of the layer tree bounded: the teardown
    of every ended leg drops its layer, and the next spawn prunes the
    layers of crashed legs.
    """
    shutil.rmtree(layer_dir(branch), ignore_errors=True)


def layer_evidence_note(branch: str) -> str:
    """The evidence sentence of the layer of a failed spawn (issue 883):
    the overlay upper dir holds whatever the unit wrote through the
    project-root view, so the spawn streams of a start whose output reached
    no file of the leg state sit there when the append directives of the
    template resolved through the overlay. The note quotes the first line
    of each stream that the layer holds and names the layer path, because
    the next spawn prunes the directory and the failure comment on the
    entity is the record that stays.
    """
    slug = leg_slug(branch)
    upper = layer_dir(branch) / "upper" / ".claude-legs" / slug
    quotes = []
    for name in ("spawn.out", "spawn.err"):
        path = upper / name
        try:
            if path.is_file():
                text = " ".join(
                    path.read_text(encoding="utf-8", errors="replace").split()
                )[:500]
                quotes.append(f"the {name} of the layer holds: {text or '(no bytes)'}")
        except OSError:
            continue
    note = (
        f" The layer of the failed spawn stays at {layer_dir(branch)} until "
        "the next spawn prunes it."
    )
    if quotes:
        note = f" {' and '.join(quotes)}.{note}"
    return note


def allow_main_envrc() -> None:
    """Allow the .envrc of the main clone of the project on this host, before
    each spawn (issue 898). The session of a leg loads the environment of the
    project through the direnv wrap of the spawn: the project tool wraps the
    session in direnv exec when direnv holds the .envrc of the worktree
    allowed, and the claim of the worktree allows an .envrc that matches the
    .envrc of main when main itself holds the allowed state
    (session_spawn.go and worktree_setup.go of the project tool). That chain
    starts at the allow state of main, and no unattended step on a host ever
    wrote it: a person allows one .envrc per host by hand, a host that no
    person opened holds none allowed, and every leg of the project started
    with no environment, so the gate commands of the produced project
    answered command not found. The allow here writes the record of the
    shared direnv state of the home, which the tier binds into every leg
    unit, so the in-unit chain of the claim finds main allowed and allows
    the worktree of the leg. The trunk content is the reviewed side of a
    project, the trust the claim chain of the tool already builds on, and a
    worktree .envrc that differs from the one of main keeps its blocked
    state, because the claim compares the two files before it allows. The
    toolchain of the gates stays the pinned series of the project shell,
    with no second series from the lock of this repository. A project that
    carries no .envrc arms nothing, and a failure logs one warning instead
    of stopping the spawn: the session then prints its own diagnostic of the
    environment that did not load, and the leg reports the gap.
    """
    main = Path.home() / "projects" / PROJECT_DIR / "main"
    if not (main / ".envrc").is_file():
        return
    try:
        result = subprocess.run(
            [DIRENV_BIN, "allow", str(main)],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("direnv allow of %s failed: %s", main, err)
        return
    if result.returncode != 0:
        log.warning(
            "direnv allow of %s answered %s: %s",
            main,
            result.returncode,
            (result.stderr or "").strip()[:200],
        )


def prepare_leg_runtime(branch: str) -> LegRuntime | None:
    """Build the per-leg state of one branch for a sandboxed spawn, or return
    None when the tier is off. The config directory of the harness
    (CLAUDE_CONFIG_DIR) is the heart of the runtime: the supervisor of the
    background sessions runs one instance per config directory, so each leg
    gets its own supervisor inside its own unit, and the sessions of the leg
    land in the cgroup of that unit (the harness docs, Where state is
    stored). The dispatcher copies the live user layer into the directory
    before each spawn — the settings, the instructions, the onboarding state
    — because the config directory holds the whole harness state. A fresh
    directory would start the session with no allow rules and no forge
    hook. The skills tree is a symlink, so one copy serves every leg. Each
    copy of the settings and the instructions lands writable, whatever mode
    its source holds: a mode-propagating copy of a store-backed source
    leaves a read-only file behind, and the next spawn of the branch cannot
    rewrite it. The trust of the worktree is seeded into the config state
    on every spawn, because a session of the tier sees no trust dialog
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
    reads the record. A worktree that the first spawn of a branch has not
    created yet resolves through its deepest existing ancestor, which the
    created worktree then matches, because no symlink sits under the
    project root.
    """
    worktree = Path.home() / "projects" / PROJECT_DIR / branch.replace("/", "-")
    return os.path.realpath(worktree)


def seed_workspace_trust(config: Path, worktree: str) -> None:
    """Seed the workspace trust of one worktree into the harness state of
    the leg config, before the spawn (issue 607, the records of 2026-11-21
    14:10 and 14:44). A session of the tier sees no trust dialog, and
    the harness refuses an untrusted working directory in that mode, so the
    dispatcher writes the record that an accepted dialog would write:
    projects[worktree].hasTrustDialogAccepted, merged into the state the
    config holds, the same merge the harness applies itself. The seed runs
    on every spawn, because the harness rewrites the file beside a leg and
    a rewrite that predates the trust of the worktree leaves it untrusted
    again. It also covers the backup directory: the harness picks the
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
    the unit start returns before the agent binds its socket. The return
    value is the empty string on success, and otherwise the cause of the
    failed phase: the phase name and the error line that the journal holds,
    so the spawn threads it into the failure comment of the leg
    (issue 621).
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
    container address of the forge, and the allow list of a leg unit names
    that address, so the name route works inside the tier (issue 658).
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


def teardown_leg_runtime(
    entry: InflightEntry | LegRuntime | None, branch: str, keep_layer: bool = False
) -> None:
    """End the sandbox half of one leg after its session stopped: the
    supervisor of the leg (one instance per config directory) stops, so the
    cgroup of the template instance empties and the manager collects the
    unit, and the agent unit stops with one systemctl call. The daemon stop
    speaks to the supervisor through the host-side link of the socket
    placement (issue 633), so the link goes after the stop, and the stop of
    the units follows the removal. The overlay layer of the branch goes
    last, after the units: the mount ends with the namespace of the unit,
    and the removal of the files keeps the disk use of the layer tree
    bounded (issue 827, see remove_leg_layer). A failed spawn keeps its
    layer (issue 883): the upper dir holds what the unit wrote through the
    overlay view, the record that a start with no envelope leaves nowhere
    else, and the next spawn of any branch prunes it. The entry is the
    in-flight record of the leg or the runtime of a spawn that never
    answered, and both carry the config directory and the units. An entry
    of the code before the tier holds none of the keys, so each step is
    optional.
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
    if keep_layer:
        log.info(
            "the layer of %s stays after the failed spawn, until the next "
            "spawn prunes it",
            branch,
        )
        return
    remove_leg_layer(branch)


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
