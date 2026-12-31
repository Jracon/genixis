"""The layer that every module of the dispatcher shares.

The state directory and the JSON helpers that read and write it live here.
So do the lock that guards the state files of one process and the knobs
that name the forge, the project, and the tools. No section of the loop
owns these alone, so they sit beside the record types (records.py) and
every module imports what it needs.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import TypeVar

log = logging.getLogger("dispatcher")

T = TypeVar("T")

# the receiver is threaded, so the state files of one process share this
# lock. Sweeps of other processes share the file lock of SweepLock instead
state_lock = threading.Lock()

AGENT_LOGIN = os.environ.get("DISPATCHER_AGENT_LOGIN", "claude-bot")
# the forge login of the dispatcher itself (issue 1051): the login under which
# its comment and label writes land, so the author of a write tells a service
# write from a leg write. A delivery whose author is this login starts nothing
DISPATCHER_LOGIN = os.environ.get("DISPATCHER_LOGIN", "dispatcher-bot")
# the logins whose comments are the record voice of the loop: no message
# reaches a leg from them, and no start rides them
SERVICE_LOGINS = frozenset({AGENT_LOGIN, DISPATCHER_LOGIN})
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
PROJECT_DIR = os.environ.get("DISPATCHER_PROJECT", "genixis")

TEA = os.environ.get("DISPATCHER_TEA", "tea")
# the tea login that carries the dispatcher writes (issue 1051): the name of a
# tea login whose token belongs to DISPATCHER_LOGIN. The empty word keeps the
# default login of tea, which the stub harness of the tests relies on
TEA_WRITE_LOGIN = os.environ.get("DISPATCHER_TEA_LOGIN", "")


def write_login_args() -> list[str]:
    """The tea flags that select the dispatcher login for one write."""
    return ["--login", TEA_WRITE_LOGIN] if TEA_WRITE_LOGIN else []


PROJECT_BIN = os.environ.get("DISPATCHER_PROJECT_BIN", "project")
GIT = os.environ.get("DISPATCHER_GIT", "git")
CLAUDE = os.environ.get("DISPATCHER_CLAUDE", "claude")
# each spawn runs inside a transient scope of the user manager, so the
# machinery that the spawn starts (the shared claude daemon and its
# bg-spare pool, issue #93) lands beside the receiver unit instead of
# inside its cgroup. --scope runs the command as a direct child that
# inherits this environment, and its exit code comes back (both per the
# systemd-run man page). --collect removes the scope when it ends.
# --quiet keeps the unit banner off stderr. --expand-environment=no leaves
# the prompt bytes alone: with --scope, systemd-run itself expands
# ${VARIABLE} in the arguments, and a prompt must never depend on that
SYSTEMD_RUN = os.environ.get("DISPATCHER_SYSTEMD_RUN", "systemd-run")

STATE_DIR = Path(
    os.environ.get(
        "DISPATCHER_STATE_DIR", os.path.expanduser("~/.local/state/dispatcher")
    )
)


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


def as_int(value):
    """Turn one value into an int, or None when it holds no number."""
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None
