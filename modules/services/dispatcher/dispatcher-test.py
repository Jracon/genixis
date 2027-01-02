#!/usr/bin/env python3
"""The stub harness of the dispatcher (issue #74, phase 4).

Runs dispatcher.py against stub project, tea, git, systemd-run, and claude
binaries and a temporary state directory, then drives the filter rules, the
spool, the in-flight map, the poll fallback, and the receiver over HTTP. It
also reads the source of dispatcher.nix, to check the gate environment that
the units give a spawned leg. Every check prints one line. The exit status
is 0 when every check passes.

The stubs stand in a temporary directory and read their behavior from
environment variables, so this harness writes nothing outside its
temporary directory and talks to no network address except loopback.

Every section of rows rides one subroutine of its own, the shape that the
reduction of issue 829 gave the whole file: the type gate of the repository
bounds the codeflow complexity of one execution scope, the module body
passed the bound with the rows at the top level, and a function holds its
own bound (issue 706). The module body keeps the order of the sections: it
calls each subroutine in the order of the rows, and the shared state of
the sections rides the module globals that the subroutines name.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import importlib.util
import io
import json
import logging
import re
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

REPO = "jracon/genixis"
AGENT = "claude-bot"
DISPATCHER = "dispatcher-bot"

root = Path(tempfile.mkdtemp(prefix="dispatcher-test-"))
state = root / "state"
home = root / "home"
stubs = root / "bin"
for directory in (state, home / "projects" / "genixis-test" / "main", stubs):
    directory.mkdir(parents=True)

# the stub clone of the harness holds a flake.nix (issue 900): the commit
# sentences of the prompts key the nix fmt run on this marker file of the
# main clone of the instance
(home / "projects" / "genixis-test" / "main" / "flake.nix").write_text(
    "# the flake marker of the stub clone\n", encoding="utf-8"
)

secret_file = root / "webhook-secret"
secret_file.write_text("test-secret\n", encoding="utf-8")

scenario_file = root / "tea-scenario.json"
git_config_file = root / "git-config.json"
spawn_log = root / "project-log.jsonl"
tea_log = root / "tea-log.jsonl"
git_log = root / "git-log.jsonl"
scope_log = root / "systemd-run-log.jsonl"
claude_log = root / "claude-log.jsonl"
codes_file = root / "project-codes.txt"

# the session listing that the claude stub answers `agents --json` with:
# one background entry for each session name that a name-fallback release in
# this harness stops (an in-flight entry that predates the session id,
# issue #208), and one interactive entry, so the kind filter of the
# dispatcher has an entry to refuse
default_claude_sessions = json.dumps(
    [
        {"id": "bg-35", "kind": "background", "name": "genixis-test: ai/issue-35"},
        {"id": "bg-77", "kind": "background", "name": "genixis-test: ai/issue-77"},
        {"id": "bg-100r", "kind": "background", "name": "genixis-test: ai/review-100"},
        {"id": "bg-live", "kind": "background", "name": "live-session"},
        {"id": "bg-stale", "kind": "background", "name": "stale-session"},
        {"id": "fg-main", "kind": "interactive", "name": "genixis: main"},
    ]
)

TEA_STUB = r"""#!/usr/bin/env python3
import json, os, sys
argv = sys.argv[1:]
with open(os.environ["DISPATCHER_TEST_TEA_LOG"], "a") as handle:
    handle.write(json.dumps(argv) + "\n")
scenario = json.load(open(os.environ["DISPATCHER_TEST_TEA"]))
dead = scenario.get("dead_login")
if dead and "--login" in argv and argv[argv.index("--login") + 1] == dead:
    # a write login whose token the forge rejects (issue 1087)
    sys.stderr.write("Error: access token does not exist\n")
    sys.exit(1)
if argv[:2] == ["labels", "list"]:
    print("[]")
    sys.exit(0)
if argv[:2] == ["comments", "add"]:
    # the fail knob holds the stderr of a refused comment (issue 1087)
    if scenario.get("comments_add_fail"):
        sys.stderr.write(scenario["comments_add_fail"])
        sys.exit(1)
    sys.exit(0)
if argv == ["whoami"]:
    # the shape of tea 0.16.0: a blank line, then the padded login line. A
    # scenario with an empty login models a read that fails
    login = scenario.get("whoami", "claude-bot")
    if not login:
        sys.exit(1)
    print("\n  # " + login + "      \n")
elif argv[0] == "pulls" and argv[1] == "list":
    print(json.dumps(scenario["pulls_list"]))
elif argv[0] == "pulls" and argv[1] == "review-comments":
    print(json.dumps(scenario.get("review_comments", {}).get(argv[2], [])))
elif argv[0] == "comments" and argv[1] == "list":
    # the real tea answers a comments read of an empty set with the human
    # sentence and exit 0, never with JSON (issue #421), so the stub answers
    # the same shape
    listed = scenario.get("comments", {}).get(argv[2], [])
    if listed:
        print(json.dumps(listed))
    else:
        print("No comments found")
elif argv[0] == "pulls":
    print(json.dumps(scenario["pulls"][argv[1]]))
elif argv[0] == "issues" and argv[1] == "list":
    print(json.dumps(scenario["issues_list"]))
elif argv[0] == "labels" and argv[1] == "create":
    # the label set of the forge (issue #977): a scenario that seeds the set
    # models the forge, a create adds its label to the set and keeps the
    # file, and the fail knob models a forge that refuses the create
    if scenario.get("labels_create_fail"):
        sys.exit(1)
    name = argv[argv.index("--name") + 1] if "--name" in argv else ""
    known = scenario.setdefault("label_set", [])
    if name and name not in known:
        known.append(name)
        with open(os.environ["DISPATCHER_TEST_TEA"], "w") as handle:
            json.dump(scenario, handle)
    sys.exit(0)
elif argv[:2] == ["issues", "edit"]:
    # the one label write of the loop (issue #525): apply it to every
    # scenario entry that names the entity, then keep the file, so a later
    # read of the same entity sees the changed labels and a check catches a
    # write that runs before a read that must precede it. An edit of an
    # entity that no entry names changes nothing, the answer of the forge
    # for a label that no entity holds
    # the seeded set rules the add (issue #977): an add of a label outside
    # the set fails, the answer of the real tea for a label that no
    # hand-run setup created, and the fail knob holds a write that fails
    # with the label present, so a row proves that the retry, not the
    # create, closes the write. A scenario with no set keeps the permissive
    # answer of the rows that predate the model
    added = [argv[i + 1] for i in range(len(argv) - 1) if argv[i] == "--add-labels"]
    if any(name in scenario.get("labels_edit_fail", []) for name in added):
        sys.exit(1)
    # the removal fail knob (issue 1082): the 403 of a removal
    if "--remove-labels" in argv and scenario.get("labels_remove_fail"):
        sys.exit(1)
    known = scenario.get("label_set")
    if isinstance(known, list) and any(name not in known for name in added):
        sys.exit(1)
    entity = argv[2] if len(argv) > 2 else ""
    entries = []
    for group in ("pulls", "issues"):
        entry = scenario.get(group, {}).get(entity)
        if isinstance(entry, dict):
            entries.append(entry)
    for group in ("pulls_list", "issues_list"):
        for entry in scenario.get(group, []):
            if isinstance(entry, dict) and str(entry.get("index")) == entity:
                entries.append(entry)
    for entry in entries:
        if "labels" not in entry:
            # a removal on an entity that holds no label list changes
            # nothing and leaves the entry untouched, the answer of the
            # forge: the shape of an entity must not drift through a no-op
            # edit, or two payload reads around one drift apart
            if not any(flag == "--add-labels" for flag in argv):
                continue
            entry["labels"] = []
        labels = entry["labels"] if isinstance(entry["labels"], list) else []
        for i in range(len(argv) - 1):
            name = argv[i + 1]
            if argv[i] == "--add-labels":
                known = [l.get("name") if isinstance(l, dict) else l for l in labels]
                if name not in known:
                    labels.append({"name": name})
            elif argv[i] == "--remove-labels":
                labels = [
                    l
                    for l in labels
                    if (l.get("name") if isinstance(l, dict) else l) != name
                ]
        entry["labels"] = labels
    if entries:
        with open(os.environ["DISPATCHER_TEST_TEA"], "w") as handle:
            json.dump(scenario, handle)
    sys.exit(0)
elif argv[0] == "issues":
    print(json.dumps(scenario["issues"][argv[1]]))
else:
    sys.exit(2)
"""

# the project stub answers as the phase 3 binary: the envelope carries the
# session name, the session id that `claude --bg` printed (issue #208), the
# full session uuid of the session listing (issue #524), and the worktree,
# and its stderr carries one diagnostic line, so the harness can check that
# the stderr of a spawn reaches the log of the dispatcher. A failure prints
# its envelope too, with the error payload and the true exit code in meta:
# the tier path reads the code of a spawn from the envelope alone, so a
# stubbed retryable failure must reach it that way (issue 652)
PROJECT_STUB = r"""#!/usr/bin/env python3
import json, os, sys
argv = sys.argv[1:]
codes = []
if os.path.exists(os.environ["DISPATCHER_TEST_PROJECT_CODES"]):
    with open(os.environ["DISPATCHER_TEST_PROJECT_CODES"]) as handle:
        codes = [line.strip() for line in handle if line.strip()]
code = int(codes.pop(0)) if codes else 0
with open(os.environ["DISPATCHER_TEST_PROJECT_CODES"], "w") as handle:
    handle.write("\n".join(codes) + ("\n" if codes else ""))
with open(os.environ["DISPATCHER_TEST_PROJECT_LOG"], "a") as handle:
    handle.write(json.dumps({"argv": argv, "code": code}) + "\n")
branch = argv[2] if len(argv) > 2 else ""
envelope = {"meta": {"exit_code": code, "duration_ms": 1}}
if code == 0:
    envelope["data"] = {
        "session": "genixis-test: " + branch,
        "session_id": "sid-" + branch,
        "session_uuid": "uuid-" + branch.replace("/", "-"),
        "worktree": "/nowhere",
    }
else:
    envelope["error"] = {"code": code, "message": "stub failure " + str(code)}
print(json.dumps(envelope))
print("stub: view window opened", file=sys.stderr)
sys.exit(code)
"""

GIT_STUB = r"""#!/usr/bin/env python3
import json, os, shutil, sys
argv = sys.argv[1:]
with open(os.environ["DISPATCHER_TEST_GIT_LOG"], "a") as handle:
    handle.write(json.dumps(argv) + "\n")
if argv[:1] == ["symbolic-ref"]:
    # origin/HEAD names the default branch of the clone; the environment
    # of a row can empty the answer, so a clone with no origin/HEAD names
    # no default branch
    print(os.environ.get("DISPATCHER_TEST_GIT_ORIGIN_HEAD", "origin/main"))
fail = os.environ.get("DISPATCHER_TEST_GIT_FAIL", "")
if fail and fail in " ".join(argv):
    sys.exit(1)
if argv[:2] == ["config", "--get-all"] and len(argv) > 2:
    # the config of the clone answers from the scenario the harness names
    # (issue 640): the trunk set of the project rides the multi-valued
    # project.trunks key and the selection record of a branch rides
    # branch.NAME.projectBase, so a multi-value read prints one line per
    # value of the scenario, and a key the scenario holds not answers
    # nothing, the answer of git for a key with no value
    path = os.environ.get("DISPATCHER_TEST_GIT_CONFIG", "")
    values = {}
    if path and os.path.exists(path):
        values = json.load(open(path))
    for value in values.get(argv[2], []):
        print(value)
    sys.exit(0)

# the campaign store reads of the gate (issue 1006, stage 2): the scenario
# file names the campaign branches of the clone and the campaign.json of
# each, so a row seeds the store of the fetched tip. With no seeded file,
# and for a repository that holds no campaign, the listing answers no
# branch and every campaign file read answers nothing. The history reads of
# the mutation gate (issue 1006, stage 3) ride the history map: each
# campaign branch holds its commits newest first, with the author email,
# the message, the changed files, and the campaign.json of the base commit
campaign_path = os.environ.get("DISPATCHER_TEST_GIT_CAMPAIGN", "")
campaign = {}
if campaign_path and os.path.exists(campaign_path):
    with open(campaign_path) as handle:
        campaign = json.load(handle)


def seeded_commit(sha):
    for commits in campaign.get("history", {}).values():
        for commit in commits:
            if commit.get("sha") == sha:
                return commit
    return None


if argv[:1] == ["for-each-ref"]:
    for name in campaign.get("branches", []):
        print(name)
    sys.exit(0)
if argv[:1] == ["log"] and len(argv) > 1 and argv[1] == "-1":
    commit = seeded_commit(argv[-1])
    if commit is None:
        sys.exit(1)
    print(commit.get("message", ""))
    sys.exit(0)
if argv[:1] == ["log"]:
    for commit in campaign.get("history", {}).get(argv[-1], []):
        print(commit.get("sha", "") + "\x1f" + commit.get("author", ""))
    sys.exit(0)
if argv[:1] == ["diff-tree"]:
    commit = seeded_commit(argv[-1])
    if commit is None:
        sys.exit(1)
    for name in commit.get("files", []):
        print(name)
    sys.exit(0)
if (
    argv[:1] == ["show"]
    and len(argv) > 1
    and argv[1].endswith(":campaign.json")
):
    ref = argv[1][: -len(":campaign.json")]
    commit = seeded_commit(ref)
    if commit is not None:
        print(commit.get("campaign", ""), end="")
        sys.exit(0)
    print(campaign.get("files", {}).get(ref, ""), end="")
    sys.exit(0 if ref in campaign.get("files", {}) else 1)

# the shared tree model of the overlay tier (issue 827): the reconcile of
# the dispatcher reads and moves the refs of the clone and removes the
# worktree of a branch, so a row seeds refs and one linear history into
# DISPATCHER_TEST_GIT_TREE and proves the calls the reconcile makes. With
# no seeded file the stub stays permissive, the shape of every row that
# predates the overlay tier
tree_path = os.environ.get("DISPATCHER_TEST_GIT_TREE", "")
tree = {}
if tree_path and os.path.exists(tree_path):
    with open(tree_path) as handle:
        tree = json.load(handle)

def resolve(name):
    for ref in (name, "refs/" + name, "refs/remotes/" + name, "refs/heads/" + name):
        if ref in tree.get("refs", {}):
            return tree["refs"][ref]
    return name

if argv[:2] == ["worktree", "remove"] and len(argv) > 2:
    path = argv[-1]
    if os.path.isdir(path):
        shutil.rmtree(path)
        sys.exit(0)
    sys.exit(1)
if argv[:2] == ["worktree", "prune"]:
    sys.exit(0)
if tree:
    order = tree.get("order", [])
    if argv[:2] == ["rev-parse", "--verify"]:
        sha = resolve(argv[-1]) if len(argv) > 2 else ""
        if sha in order:
            print(sha)
        else:
            sys.exit(1)
    elif argv[:2] == ["merge-base", "--is-ancestor"] and len(argv) == 4:
        older, newer = resolve(argv[2]), resolve(argv[3])
        known = older in order and newer in order
        sys.exit(0 if known and order.index(older) <= order.index(newer) else 1)
    elif argv[:2] == ["branch", "-f"] and len(argv) == 4:
        tree.setdefault("refs", {})["refs/heads/" + argv[2]] = resolve(argv[3])
        with open(tree_path, "w") as handle:
            json.dump(tree, handle)
sys.exit(0)
"""

# stands in for systemd-run: it logs its own arguments, then replaces
# itself with the command after the options, so the exit code and the
# stdout of the wrapped spawn flow back to the dispatcher unchanged. The
# options of the sandbox tier ride along: --unit=, --service-type=, -p, and
# -E carry their own values, a -p StandardOutput=append:<path> or
# StandardError=append:<path> moves the stream of the wrapped command into
# that file the way the real unit file directive does, and each -E entry
# enters the environment of the wrapped command, so the stub answers the
# same shape for the scope of the code before the tier and the forking
# service of the tier
SYSTEMD_RUN_STUB = r"""#!/usr/bin/env python3
import json, os, sys
argv = sys.argv[1:]
with open(os.environ["DISPATCHER_TEST_SYSTEMD_RUN_LOG"], "a") as handle:
    handle.write(json.dumps(argv) + "\n")
value_options = {"-p", "-E"}
skip_values = {"--unit", "--service-type"}
command = []
index = 0
stdout_path = ""
stderr_path = ""
while index < len(argv):
    arg = argv[index]
    index += 1
    if not arg.startswith("-"):
        command = argv[index - 1:]
        break
    if "=" in arg and arg.startswith("--"):
        continue
    if arg in skip_values:
        index += 1
        continue
    if arg in value_options:
        value = argv[index]
        index += 1
        if arg == "-E" and "=" in value:
            name, _, env_value = value.partition("=")
            os.environ[name] = env_value
        if arg == "-p":
            if value.startswith("StandardOutput=append:"):
                stdout_path = value[len("StandardOutput=append:"):]
            if value.startswith("StandardError=append:"):
                stderr_path = value[len("StandardError=append:"):]
        continue
if stdout_path:
    handle = open(stdout_path, "a")
    os.dup2(handle.fileno(), 1)
if stderr_path:
    handle = open(stderr_path, "a")
    os.dup2(handle.fileno(), 2)
os.execvp(command[0], command)
"""

# stands in for claude: `agents --json` answers with the session listing
# that the environment names, so a release of an entry without a recorded
# id resolves the session name of its leg to the id that the stop call must
# use (issue #144); every other call only logs and succeeds, except a stop
# of a session that DISPATCHER_TEST_CLAUDE_STOP_FAIL names, which answers
# nonzero, the shape of a release that leaves its session live (issue #696).
# The log names
# the config directory of the harness instance that the call reached, so a
# check of the tier proves that the stop and the listing of a leg speak to
# the instance of that leg
CLAUDE_STUB = r"""#!/usr/bin/env python3
import json, os, sys
argv = sys.argv[1:]
with open(os.environ["DISPATCHER_TEST_CLAUDE_LOG"], "a") as handle:
    handle.write(json.dumps({"argv": argv, "config_dir": os.environ.get("CLAUDE_CONFIG_DIR", "")}) + "\n")
if argv[:1] == ["agents"]:
    print(os.environ.get("DISPATCHER_TEST_CLAUDE_SESSIONS", "[]"))
if argv[:1] == ["stop"]:
    fail = os.environ.get("DISPATCHER_TEST_CLAUDE_STOP_FAIL", "")
    if fail and argv[1:2] and argv[1] in fail.split(","):
        print("stub: the stop was denied", file=sys.stderr)
        sys.exit(1)
sys.exit(0)
"""

# the agent stubs of the tier: ssh-agent logs, answers like the real agent
# on the bind, and stays short-lived, and ssh-add logs the key it loaded and
# answers success, so the harness checks the agent start and the key load
# without a real agent
SSH_AGENT_STUB = r"""#!/usr/bin/env python3
import json, os, sys
argv = sys.argv[1:]
with open(os.environ["DISPATCHER_TEST_SSH_AGENT_LOG"], "a") as handle:
    handle.write(json.dumps(argv) + "\n")
# the bind of the real agent (issue 678): ssh-agent refuses a socket path
# that exists, so a stale file of an uncleanly stopped leg fails the unit
# start, and it binds a free path. The stub models both answers: it exits 1
# on an existing path and creates the file on a free one, so a spawn over a
# stale socket fails unless the dispatcher removes the file first
path = ""
for i in range(len(argv) - 1):
    if argv[i] == "-a":
        path = argv[i + 1]
if path and os.path.exists(path):
    sys.exit(1)
if path:
    open(path, "w").close()
sys.exit(0)
"""

SSH_ADD_STUB = r"""#!/usr/bin/env python3
import json, os, sys
with open(os.environ["DISPATCHER_TEST_SSH_ADD_LOG"], "a") as handle:
    handle.write(json.dumps({"argv": sys.argv[1:], "sock": os.environ.get("SSH_AUTH_SOCK", "")}) + "\n")
sys.exit(0)
"""

# stands in for direnv: the arming of the trunk envrc runs host side before
# each spawn (issue 898, runtime.py, allow_main_envrc), so the log proves
# which directory the dispatcher allowed. The deny knob names one run whose
# allow answers failure, the shape of a direnv that a broken home state
# refuses, so a row holds an arming that fails and the spawn that continues
DIRENV_STUB = r"""#!/usr/bin/env python3
import json, os, sys
argv = sys.argv[1:]
with open(os.environ["DISPATCHER_TEST_DIRENV_LOG"], "a") as handle:
    handle.write(json.dumps(argv) + "\n")
if os.environ.get("DISPATCHER_TEST_DIRENV_FAIL") in argv:
    print("direnv: error", file=sys.stderr)
    sys.exit(1)
sys.exit(0)
"""

# stands in for systemctl: the tier starts the template instances of the
# legs and stops them through it, so the log proves which units the
# dispatcher started and stopped. A start of a leg-agent instance runs the
# ssh-agent stub the way the ExecStart of the agent template does, and a
# start of a leg-unit instance reads the request file of the leg state and
# execs the argv with the env the way the request executor of the template
# does (modules/services/dispatcher/leg-run.py), with the stdout and stderr
# of the unit redirected to the spawn files the way the append directives
# of the template do. The stub also models the activation that the cgroup
# exit type of the leg template produces (issue 652): a start of a leg-unit
# instance marks it active before it execs, a start of an active instance
# answers success and runs nothing, the answer of systemd to a start job
# of an active unit, and a stop clears the mark. The deny lists name
# instances whose stops or starts answer failure and change nothing, the
# shape of a polkit denial for a stop and of a failed unit for a start, so
# a row can hold a clear that fails or a start job that fails. The
# activation reads of the layer prune (issue 827, is-active) and the state
# reads of a failed start (issues 883 and 886, show) ride their own log and
# answer from the activation mark, the shape of a read-only unit state of
# the system manager, so the rows count the stop and start sequence of the
# main log alone. The is-active read prints the state word the real
# manager prints, and the show read answers the seeded values of one unit
# or derives them from the activation mark. Each answer holds one keyed
# line per property, and the derived answer names the properties in an
# order that differs from the order of the request, because the real
# manager answers in its own order (the read of 2026-12-12 on services,
# issue 886), so a parse that joins the answers by position names the
# value of one property with the name of another
SYSTEMCTL_STUB = r"""#!/usr/bin/env python3
import json, os, sys
argv = sys.argv[1:]
if argv[:1] in (["is-active"], ["show"]):
    with open(os.environ["DISPATCHER_TEST_SYSTEMCTL_ACTIVE_LOG"], "a") as handle:
        handle.write(json.dumps(argv) + "\n")
else:
    with open(os.environ["DISPATCHER_TEST_SYSTEMCTL_LOG"], "a") as handle:
        handle.write(json.dumps(argv) + "\n")
state_path = os.environ["DISPATCHER_TEST_SYSTEMCTL_STATE"]
try:
    with open(state_path, encoding="utf-8") as handle:
        active = json.load(handle)
    if not isinstance(active, dict):
        active = {}
except (OSError, ValueError):
    active = {}
if argv[:1] == ["is-active"]:
    print("active" if argv[-1] in active else "inactive")
    sys.exit(0 if argv[-1] in active else 3)
if argv[:1] == ["show"]:
    try:
        with open(os.environ["DISPATCHER_TEST_SYSTEMCTL_SHOW"], encoding="utf-8") as handle:
            seeded = json.load(handle)
        if not isinstance(seeded, dict):
            seeded = {}
    except (OSError, ValueError):
        seeded = {}
    name = argv[1] if len(argv) > 1 else ""
    if name in seeded:
        print(seeded[name])
        sys.exit(0)
    # the real manager answers the properties of one show call in its own
    # order and not in the order of the request (the read of 2026-12-12 on
    # services, issue 886), so the stub answers keyed lines in an order that
    # differs from the order of the request, and a parse that joins by
    # position fails the rows below
    if name in active:
        print(
            "SubState=running\nResult=success\nExecMainStatus=0"
            "\nLoadState=loaded\nInvocationID=stub-invocation"
        )
    else:
        print(
            "SubState=dead\nResult=success\nExecMainStatus=0"
            "\nLoadState=loaded\nInvocationID="
        )
    sys.exit(0)
units = [name for name in argv[1:] if name.startswith("leg-unit-")]
if argv[:1] == ["stop"]:
    try:
        with open(
            os.environ["DISPATCHER_TEST_SYSTEMCTL_STOP_DENY"], encoding="utf-8"
        ) as handle:
            denied = [line.strip() for line in handle if line.strip()]
    except OSError:
        denied = []
    for name in units:
        if name not in denied:
            active.pop(name, None)
    with open(state_path, "w", encoding="utf-8") as handle:
        json.dump(active, handle)
    sys.exit(1 if any(name in denied for name in units) else 0)
if argv[:1] != ["start"] or len(argv) != 2:
    sys.exit(0)
name = argv[1]
try:
    with open(
        os.environ["DISPATCHER_TEST_SYSTEMCTL_START_DENY"], encoding="utf-8"
    ) as handle:
        denied_starts = [line.strip() for line in handle if line.strip()]
except OSError:
    denied_starts = []
if name in denied_starts:
    # the start job fails before the unit runs anything: the shape of a
    # failed unit, whose diagnostics reach the stderr of the start command
    print("Job for %s failed" % name, file=sys.stderr)
    sys.exit(1)
if name.startswith("leg-agent-"):
    kind = "leg-agent"
elif name.startswith("leg-unit-"):
    kind = "leg-unit"
else:
    sys.exit(0)
instance = name.split("@", 1)[1]
base = os.path.join(
    os.environ["HOME"], "projects", "genixis-test", ".claude-legs", instance
)
if not os.path.isdir(base):
    sys.exit(1)
if kind == "leg-agent":
    agent = os.environ["DISPATCHER_SSH_AGENT"]
    os.execvp(agent, [agent, "-D", "-a", os.path.join(base, "agent.sock")])
if name in active:
    # the start job of an active unit runs nothing and answers success,
    # so no request runs and no line reaches the spawn files
    sys.exit(0)
active[name] = True
with open(state_path, "w", encoding="utf-8") as handle:
    json.dump(active, handle)
with open(os.path.join(base, "request.json"), encoding="utf-8") as handle:
    request = json.load(handle)
os.environ.update(request.get("env", {}))
with open(os.path.join(base, "spawn.out"), "a") as handle:
    os.dup2(handle.fileno(), 1)
with open(os.path.join(base, "spawn.err"), "a") as handle:
    os.dup2(handle.fileno(), 2)
os.execvp(request["argv"][0], request["argv"])
"""

push_key_file = root / "push-key"
push_key_file.write_text("test-push-key\n", encoding="utf-8")

for name, text in (
    ("tea-stub", TEA_STUB),
    ("project-stub", PROJECT_STUB),
    ("git-stub", GIT_STUB),
    ("systemd-run-stub", SYSTEMD_RUN_STUB),
    ("claude-stub", CLAUDE_STUB),
    ("ssh-agent-stub", SSH_AGENT_STUB),
    ("ssh-add-stub", SSH_ADD_STUB),
    ("direnv-stub", DIRENV_STUB),
    ("systemctl-stub", SYSTEMCTL_STUB),
):
    path = stubs / name
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)

os.environ.update(
    {
        "HOME": str(home),
        # the plan directory of the stub home answers the plan file check of
        # the spawn (issue 996): the check resolves the xdg config home the
        # way the loader of the project tool does, so the pin keeps a runner
        # that exports the variable outside the harness from sending the
        # check at a plan tree the harness holds no file of
        "XDG_CONFIG_HOME": str(home / ".config"),
        "DISPATCHER_STATE_DIR": str(state),
        "DISPATCHER_PROJECT": "genixis-test",
        "DISPATCHER_TEA": str(stubs / "tea-stub"),
        "DISPATCHER_PROJECT_BIN": str(stubs / "project-stub"),
        "DISPATCHER_GIT": str(stubs / "git-stub"),
        "DISPATCHER_CLAUDE": str(stubs / "claude-stub"),
        "DISPATCHER_SYSTEMD_RUN": str(stubs / "systemd-run-stub"),
        "DISPATCHER_SSH_AGENT": str(stubs / "ssh-agent-stub"),
        "DISPATCHER_SSH_ADD": str(stubs / "ssh-add-stub"),
        "DISPATCHER_DIRENV": str(stubs / "direnv-stub"),
        "DISPATCHER_SYSTEMCTL": str(stubs / "systemctl-stub"),
        "DISPATCHER_PUSH_KEY": str(push_key_file),
        "DISPATCHER_WEBHOOK_SECRET_FILE": str(secret_file),
        # the daemon root of the harness (issue 633): the real root is /tmp,
        # and the harness of this test writes nothing outside its temporary
        # directory, so the socket links of the tier rows land under root
        "DISPATCHER_DAEMON_TMP_ROOT": str(root / "tmp-root"),
        "DISPATCHER_READ_TIMEOUT": "0.5",
        "DISPATCHER_REQUEST_TIMEOUT": "1",
        "DISPATCHER_RETRY_DELAYS": "0,0",
        # the floor of the spawn pace is 0 for the whole run, so each sweep
        # measures the one-attempt rule alone; the dedicated pace section below
        # turns the floor on through the module global, because the knob is
        # read at import time
        "DISPATCHER_SPAWN_SPACING": "0",
        "DISPATCHER_TEST_TEA": str(scenario_file),
        "DISPATCHER_TEST_GIT_CONFIG": str(git_config_file),
        "DISPATCHER_TEST_GIT_CAMPAIGN": str(root / "git-campaign.json"),
        "DISPATCHER_TEST_TEA_LOG": str(tea_log),
        "DISPATCHER_TEST_PROJECT_LOG": str(spawn_log),
        "DISPATCHER_TEST_PROJECT_CODES": str(codes_file),
        "DISPATCHER_TEST_GIT_LOG": str(git_log),
        "DISPATCHER_TEST_SYSTEMD_RUN_LOG": str(scope_log),
        "DISPATCHER_TEST_CLAUDE_LOG": str(claude_log),
        "DISPATCHER_TEST_CLAUDE_SESSIONS": default_claude_sessions,
        "DISPATCHER_TEST_CLAUDE_STOP_FAIL": "",
        "DISPATCHER_TEST_SSH_AGENT_LOG": str(root / "ssh-agent-log.jsonl"),
        "DISPATCHER_TEST_SSH_ADD_LOG": str(root / "ssh-add-log.jsonl"),
        "DISPATCHER_TEST_DIRENV_LOG": str(root / "direnv-log.jsonl"),
        "DISPATCHER_TEST_DIRENV_FAIL": "",
        "DISPATCHER_TEST_SYSTEMCTL_LOG": str(root / "systemctl-log.jsonl"),
        "DISPATCHER_TEST_SYSTEMCTL_ACTIVE_LOG": str(
            root / "systemctl-active-log.jsonl"
        ),
        "DISPATCHER_TEST_SYSTEMCTL_STATE": str(root / "systemctl-state.json"),
        "DISPATCHER_TEST_SYSTEMCTL_SHOW": str(root / "systemctl-show.json"),
        "DISPATCHER_TEST_SYSTEMCTL_STOP_DENY": str(root / "systemctl-stop-deny.txt"),
        "DISPATCHER_TEST_SYSTEMCTL_START_DENY": str(root / "systemctl-start-deny.txt"),
        "DISPATCHER_LOG": "ERROR",
    }
)

spec = importlib.util.spec_from_file_location(
    "dispatcher_under_test", Path(__file__).with_name("dispatcher.py")
)
assert spec is not None and spec.loader is not None
dispatcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dispatcher)

# the section modules of the program, bound as the loaded dispatcher bound
# them: the split of issue 801 gives each knob and helper one owning
# module, and the rows below read and patch each name on that module
common = sys.modules["common"]
sessions = sys.modules["sessions"]
runtime = sys.modules["runtime"]
event_rules = sys.modules["events"]
campaigns_mod = sys.modules["campaigns"]
gates = sys.modules["gates"]
inflight_mod = sys.modules["inflight"]
wake_mod = sys.modules["wake"]
spawning = sys.modules["spawning"]
spool_mod = sys.modules["spool"]
receiver = sys.modules["receiver"]
fallback = sys.modules["fallback"]


# ---------------------------------------------------------------- helpers


results: list[tuple[str, bool]] = []


# the log of the dispatcher under test, caught in memory: the harness checks
# that the stderr of a spawn reaches it (issue #208), because the journal of
# the unit is where a person reads why a view window did not open
log_messages: list[str] = []


class LogCatcher(logging.Handler):
    """Collect the log records of the dispatcher under test, so a check reads them."""

    def emit(self, record: logging.LogRecord) -> None:
        """Append one formatted log record to the collected messages."""
        log_messages.append(record.getMessage())


common.log.addHandler(LogCatcher())
common.log.setLevel(logging.INFO)


def check(name: str, condition: bool) -> None:
    """Record one named outcome of the harness, and print its line."""
    results.append((name, condition))
    print(("ok   " if condition else "FAIL ") + name)


def write_scenario(scenario: dict) -> None:
    """Write the scenario map that the stub tea and git of the harness read."""
    scenario_file.write_text(json.dumps(scenario), encoding="utf-8")


def write_git_config(mapping: dict) -> None:
    """Set the clone-config scenario of the git stub: each key maps to its
    list of values, the shape of the multi-valued project.trunks key and of
    the single projectBase record of a branch (issue 640).
    """
    git_config_file.write_text(json.dumps(mapping), encoding="utf-8")


def write_campaign_store(mapping: dict) -> None:
    """Set the campaign scenario of the git stub: the branches list names
    the campaign branches of the fetched tip, and the files map holds the
    campaign.json of each (issue 1006, stage 2).
    """
    (root / "git-campaign.json").write_text(json.dumps(mapping), encoding="utf-8")


def read_log(path: Path) -> list:
    """Read one JSON-lines log of the stubs, or the empty list when it holds none."""
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def spawns() -> list:
    """The spawn records that the stub project tool logged."""
    return read_log(spawn_log)


def git_calls() -> list:
    """The git commands that the stub git logged."""
    return read_log(git_log)


def tea_calls() -> list:
    """The tea commands that the stub tea logged."""
    return read_log(tea_log)


def delivery_calls(feed):
    """The tea calls that one delivery pass appends to the log (issue #583):
    the slice of the call log between two reads, so a check counts the tea
    calls of one delivery alone.
    """
    before = len(tea_calls())
    feed()
    return tea_calls()[before:]


def listing_calls(calls):
    """The calls of a pass that list the open pull requests."""
    return [call for call in calls if call[:2] == ["pulls", "list"]]


def pull_reads(calls):
    """The calls of a pass that read one pull request: the per-pull
    head-sha reads of the sha scan of the gate mapping.
    """
    return [call for call in calls if call[:1] == ["pulls"] and call[1].isdigit()]


def scope_calls() -> list:
    """The scope records that the stub project tool logged."""
    return read_log(scope_log)


def claude_calls() -> list:
    """The argv lists of the claude calls that the stub logged."""
    # the claude stub logs one object per call, with the argv and the config
    # directory of the harness instance it reached; the argv list of every
    # call keeps the old comparisons working
    return [entry["argv"] for entry in read_log(claude_log) if isinstance(entry, dict)]


def claude_config_dirs() -> list:
    """The config directories that the claude calls of the stub reached."""
    return [
        entry.get("config_dir", "")
        for entry in read_log(claude_log)
        if isinstance(entry, dict)
    ]


def park_comments():
    """The comment bodies that the dispatcher posted, in order."""
    return [
        " ".join(call[3:]) for call in tea_calls() if call[:2] == ["comments", "add"]
    ]


def events() -> dict:
    """The queued event files of the spool, keyed by file name."""
    return {
        path.name: json.loads(path.read_text(encoding="utf-8"))
        for path in (state / "events").glob("*.json")
    }


def processed(name: str):
    """Read one processed event record, or None when the processed directory holds none."""
    path = state / "processed" / (name + ".json")
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def queued_event(name: str) -> dict:
    """The event of name from the spool or from the processed records, as one
    dict: the empty dict when neither holds it, so a check reads one shape
    whether the sweep already took the event.
    """
    entry = events().get(name + ".json") or processed(name) or {}
    return entry if isinstance(entry, dict) else {}


def clear_spool() -> None:
    """Remove every queued event file, so a row starts from an empty spool."""
    for path in (state / "events").glob("*.json"):
        path.unlink()


def comment_event(
    number, body, sender="jracon", state_name="open", labels=None, is_pr=False
):
    """Build one comment delivery payload of the shape that the forge sends."""
    issue = {"number": number, "state": state_name, "labels": labels or []}
    if is_pr:
        issue["pull_request"] = {"url": "x"}
    return {
        "action": "created",
        "issue": issue,
        "comment": {"body": body},
        "repository": {"full_name": REPO},
        "sender": {"login": sender},
    }


def pr_event(action, number, head, body="", merged=False):
    """Build one pull request delivery payload of the shape that the forge sends.

    The merged flag rides the pull request object, the field of the forge
    family (the read of the live schema, swagger.v1.json, PullRequest.merged),
    and the rows of the campaign feed it on the closed action.
    """
    return {
        "action": action,
        "number": number,
        "pull_request": {"head": {"ref": head}, "body": body, "merged": merged},
        "repository": {"full_name": REPO},
        "sender": {"login": "jracon"},
    }


def label_event(
    number, names, sender="jracon", action="label_updated", state_name="open"
):
    """Build one label change delivery payload of the shape that the forge sends."""
    return {
        "action": action,
        "issue": {
            "number": number,
            "state": state_name,
            "labels": [{"name": name} for name in names],
        },
        "repository": {"full_name": REPO},
        "sender": {"login": sender},
    }


def pull_label_event(
    number, names, sender="jracon", action="label_updated", state_name="open"
):
    """Build one label change delivery payload of a pull request: the forge
    names it pull_request, and it carries no issue object (issue 1068).
    """
    return {
        "action": action,
        "number": number,
        "pull_request": {
            "state": state_name,
            "labels": [{"name": name} for name in names],
            "head": {"ref": "ai/issue-96"},
        },
        "repository": {"full_name": REPO},
        "sender": {"login": sender},
    }


def label_state(number):
    """The recorded label state of one issue, or None when the state file holds none."""
    entry = common.load_json(state / "labels.json", {}).get(str(number))
    return entry.get("labels") if isinstance(entry, dict) else None


def poll_label_event(number, suffix=""):
    """The newest label event of one issue of the poll passes, from the
    spool and the processed records alike: the event name of a poll label
    edge carries the time of its pass, so a check reads the event by the
    prefix of its name and never by one stamp. The suffix picks the leg of
    one transition of stage 2: the empty suffix reads the gated worker
    event, whose name ends at the time stamp, and -research reads the
    research event that rides the same pass.
    """
    prefix = f"poll-label-{number}-"

    def wanted(file_name: str) -> bool:
        stem = file_name[: -len(".json")]
        if not stem.startswith(prefix):
            return False
        rest = stem[len(prefix) :]
        return rest.endswith(suffix) if suffix else "-" not in rest

    found = [event for name, event in events().items() if wanted(name)]
    for path in (state / "processed").iterdir():
        if path.suffix == ".json" and wanted(path.name):
            found.append(json.loads(path.read_text(encoding="utf-8")))
    return found[-1] if found else {}


def loop_comment(number, body, sender="jracon", delivery="d", watched=False):
    """Feed one start of a person or one comment of the agent to the
    receiver (issue 1042, landing 2). A person starts through the label
    path: the re-set protocol of the ready status, one removal delivery and
    one edge delivery, with the watched mode beside them when watched names
    True. The body rides no delivery of the start, because the words of a
    comment name no command: the rows that need prose on the thread post it
    with comment_event. The agent login comments through the comment path,
    and the body is the record voice of the thread: a comment of the agent
    login frees nothing.
    """
    if sender == AGENT:
        event_rules.handle_payload(
            "issue_comment", comment_event(number, body, sender=sender), delivery
        )
        return
    mode = [event_rules.WATCHED_LABEL] if watched else []
    event_rules.handle_payload("issues", label_event(number, mode), delivery + "-r")
    event_rules.handle_payload(
        "issues", label_event(number, mode + [event_rules.READY_LABEL]), delivery
    )


def wake_end(number, delivery="d"):
    """Feed the wake label of the agent login on one entity: the end act of
    a leg (issue 1042, landing 2). The consume frees the entries of the
    class that the label names, routes the wake that the entries rule, and
    removes the label.
    """
    event_rules.handle_payload(
        "issues", label_event(number, [wake_mod.WAKE_LABEL], sender=AGENT), delivery
    )


# the readiness body of a ready issue: one plain line per class, the shape
# that the gate of the dispatcher parses (issue #356, L2). Every issue that a
# check of this harness sends through a worker path carries either this body
# or no scenario entry at all, which makes the tea read fail and the gate
# fail open (the same rule the receiver applies to every tea read)
def ready_body(extra=""):
    """The readiness body of a ready issue, one plain line per class, with extra lines."""
    lines = [
        "Readiness A: the reference is main.",
        "Readiness B: the gate of the repository is the oracle.",
        "Readiness C: not applicable by jracon",
        "Readiness D: no materials, decided by jracon",
        "Readiness E: the build rules of the repository hold.",
        "Readiness F: the factory skill holds the loop contract.",
    ]
    return "\n".join(lines) + extra


write_scenario(
    {
        "issues_list": [],
        "issues": {"35": {"index": 35, "body": ready_body()}},
        "pulls_list": [],
        "pulls": {},
    }
)


# ------------------------------------------------------- filter and spool


def filter_and_spool_rows() -> None:
    """The rows of the comment filter and the event spool."""
    loop_comment(35, "please work", delivery="d1")
    spool = events()
    check(
        "a /loop comment queues a worker leg",
        len(spool) == 1
        and spool["d1.json"]["kind"] == "worker"
        and spool["d1.json"]["branch"] == "ai/issue-35",
    )

    loop_comment(35, "please work again", delivery="d1")
    check("the same delivery id is skipped", len(events()) == 1)

    spool_mod.sweep()
    entry = inflight_mod.inflight().get("ai/issue-35")
    spawn_argv = spawns()[0]["argv"]
    check(
        "a sweep spawns the leg and takes the in-flight slot",
        len(spawns()) == 1
        and spawn_argv[:3] == ["spawn", "genixis-test", "ai/issue-35"]
        and spawn_argv[spawn_argv.index("--permission-mode") + 1] == "dontAsk"
        and "Work issue 35" in spawns()[0]["argv"][-1]
        and "one plain command" in spawns()[0]["argv"][-1]
        and processed("d1") is not None
        and entry is not None
        and entry["session"] == "genixis-test: ai/issue-35"
        and entry["session_id"] == "sid-ai/issue-35",
    )
    check(
        "the stderr of a spawn reaches the log of the dispatcher",
        any(
            "spawn of ai/issue-35 stderr" in message
            and "stub: view window opened" in message
            for message in log_messages
        ),
    )
    scope = scope_calls()
    check(
        "each spawn runs inside a transient user scope",
        len(scope) == 1
        and scope[0][:5]
        == [
            "--user",
            "--scope",
            "--collect",
            "--quiet",
            "--expand-environment=no",
        ]
        and scope[0][6:9] == ["spawn", "genixis-test", "ai/issue-35"],
    )

    # the record voice of the agent (issue 1042, landing 2): a comment of
    # the agent login frees nothing and stops no session, and the wake label
    # of the leg ends it
    loop_comment(35, "done, pull request 100 is open", sender=AGENT, delivery="d2")
    check(
        "an agent comment spawns nothing and frees no slot",
        len(events()) == 0 and "ai/issue-35" in inflight_mod.inflight(),
    )
    event_rules.handle_payload(
        "issues", label_event(35, [wake_mod.WAKE_LABEL], sender=AGENT), "d2l"
    )
    check(
        "the wake label of a plain worker frees its entry, reports the wake "
        "with no target, and consumes the label",
        "ai/issue-35" not in inflight_mod.inflight()
        and ["stop", "sid-ai/issue-35"] in claude_calls()
        and any("woke nothing" in body for body in park_comments())
        and any(
            call[:5] == ["issues", "edit", "35", "--remove-labels", wake_mod.WAKE_LABEL]
            for call in tea_calls()
        ),
    )

    # an entry that predates the session id (issue #208): the release falls back
    # to the name lookup of issue #144, because `claude stop` accepts no name
    inflight_mod.take_slot("ai/issue-35", "live-session", "", 35)
    loop_comment(35, "and one more thing", delivery="d3")
    spool_mod.sweep()
    check(
        "an event for an in-flight branch waits in the spool",
        "d3.json" in events() and len(spawns()) == 1,
    )

    loop_comment(35, "another nudge", delivery="d4")
    check(
        "a delivery for a branch with a pending event is superseded",
        len([e for e in events().values() if e["branch"] == "ai/issue-35"]) == 1
        and (processed("d4") or {}).get("superseded") is True,
    )

    loop_comment(35, "done for real", sender=AGENT, delivery="d5")
    spool_mod.sweep()
    check(
        "a closing comment of the agent frees no entry of a busy branch",
        "d3.json" in events() and len(spawns()) == 1,
    )
    event_rules.handle_payload(
        "issues", label_event(35, [wake_mod.WAKE_LABEL], sender=AGENT), "d5l"
    )
    spool_mod.sweep()
    check(
        "the waiting event runs after the release of the wake label",
        len(events()) == 0 and len(spawns()) == 2 and processed("d3") is not None,
    )

    # the retired command words (issue 1042, landing 2, acceptance criterion
    # 1): a comment whose first word is a command of the old loop is prose,
    # and no leg starts and no leg is aimed by it. The three shapes of the
    # old grammar (issue #387) ride the same rule: prose on the same line,
    # the word alone, and prose on later lines
    event_rules.handle_payload(
        "issue_comment", comment_event(36, "/loop go", labels=[]), "d6"
    )
    spool = events()
    check(
        "a comment whose first word is /loop starts nothing",
        spool.get("d6.json") is None and processed("d6") is None,
    )

    event_rules.handle_payload(
        "issue_comment", comment_event(53, "/loop", labels=[]), "d6b"
    )
    check(
        "a comment of the bare word /loop starts nothing",
        events().get("d6b.json") is None and processed("d6b") is None,
    )

    event_rules.handle_payload(
        "issue_comment",
        comment_event(
            54, "/loop\n\nthe branch protection of main is the block", labels=[]
        ),
        "d6c",
    )
    check(
        "a comment whose /loop word sits above later prose starts nothing",
        events().get("d6c.json") is None and processed("d6c") is None,
    )

    event_rules.handle_payload(
        "issue_comment", comment_event(55, "/watch", labels=[]), "d6d"
    )
    check(
        "a comment whose first word is /watch starts nothing",
        events().get("d6d.json") is None and processed("d6d") is None,
    )
    clear_spool()

    event_rules.handle_payload(
        "issue_comment", comment_event(37, "hello", labels=[]), "d7"
    )
    check("a plain comment on an issue starts nothing", len(events()) == 0)

    # the retired gate label: the label triggered a leg for every comment while
    # it stood; it triggers nothing now, and a comment that carries it is prose
    # (issue #525, the label decision of the owner)
    event_rules.handle_payload(
        "issue_comment", comment_event(37, "please work", labels=["gate"]), "d7b"
    )
    check(
        "a plain comment on an issue with the retired gate label starts nothing",
        len(events()) == 0,
    )

    event_rules.handle_payload(
        "issue_comment",
        comment_event(35, "too late", state_name="closed", labels=["gate"]),
        "d8",
    )
    check("a comment on a closed issue is ignored", len(events()) == 0)

    closed_repo = comment_event(35, "hi", labels=["gate"])
    closed_repo["repository"]["full_name"] = "other/repo"
    event_rules.handle_payload("issue_comment", closed_repo, "d9")
    check("an event of another repository is ignored", len(events()) == 0)

    write_scenario(
        {
            "issues_list": [],
            "issues": {},
            "pulls_list": [{"index": 100, "head": {"ref": "ai/issue-35"}}],
            "pulls": {"100": {"head": {"ref": "ai/issue-35"}}},
        }
    )
    event_rules.handle_payload(
        "issue_comment", comment_event(100, "fix the findings", is_pr=True), "d10"
    )
    check(
        "a plain comment on a pull request starts nothing",
        len(events()) == 0,
    )
    event_rules.handle_payload(
        "issue_comment", comment_event(100, "/loop fix the findings", is_pr=True), "d10"
    )
    check(
        "a comment whose first word is /loop aims no leg of a pull request",
        events().get("d10.json") is None and processed("d10") is None,
    )
    # the person start on the work of an open pull request (issue 1042,
    # landing 2): the ready status of the issue of the branch queues the
    # nudge, the same edge that starts a worker on a free branch
    loop_comment(35, "fix the findings", delivery="d10b")
    spool = events()
    check(
        "a ready status edge on the issue of an open pull request queues a nudge leg",
        spool.get("d10b.json", {}).get("kind") == "nudge"
        and spool["d10b.json"]["branch"] == "ai/issue-35"
        and spool["d10b.json"]["entity"] == 100,
    )
    loop_comment(35, "the worker finished", sender=AGENT, delivery="d10r")
    # the busy branch frees through the wake label of its worker, the end
    # act that the closing comment cannot serve any more
    event_rules.handle_payload(
        "issues", label_event(35, [wake_mod.WAKE_LABEL], sender=AGENT), "d10l"
    )
    spool_mod.sweep()
    check(
        "the nudge prompt names the pull request and forbids a second one",
        len(spawns()) == 3
        and "pull request 100" in spawns()[2]["argv"][-1]
        and "do not open a second one" in spawns()[2]["argv"][-1]
        and "one plain command" in spawns()[2]["argv"][-1]
        and "Work issue" not in spawns()[2]["argv"][-1],
    )

    event_rules.handle_payload(
        "pull_request", pr_event("opened", 100, "ai/issue-35", "Closes #35"), "d11"
    )
    spool = events()
    check(
        "an opened ai/ pull request queues a reviewer leg and records the link",
        spool.get("d11.json", {}).get("kind") == "reviewer"
        and spool["d11.json"]["branch"] == "ai/review-100"
        and spool["d11.json"]["issue"] == 35
        and common.load_json(state / "links.json", {}).get("100") == 35,
    )
    spool_mod.sweep()
    git_args = git_calls()
    check(
        "the reviewer branch is pointed at the worker tip with plain git",
        ["branch", "-f", "ai/review-100", "refs/remotes/origin/ai/issue-35"] in git_args
        and ["branch", "--set-upstream-to=origin/ai/issue-35", "ai/review-100"]
        in git_args
        and "Review pull request 100" in spawns()[3]["argv"][-1]
        and "one plain command" in spawns()[3]["argv"][-1],
    )

    event_rules.handle_payload(
        "pull_request", pr_event("synchronized", 100, "ai/issue-35"), "d12"
    )
    spool_mod.sweep()
    check(
        "a push while the review is in flight waits in the spool",
        "d12.json" in events() and len(spawns()) == 4,
    )

    event_rules.handle_payload(
        "pull_request", pr_event("closed", 100, "ai/issue-35"), "d13"
    )
    inflight = inflight_mod.inflight()
    check(
        "a closed pull request releases both in-flight entries",
        "ai/issue-35" not in inflight and "ai/review-100" not in inflight,
    )
    check(
        "a closed pull request stops the sessions of both legs by their ids",
        claude_calls()[-2:]
        == [
            ["stop", "sid-ai/issue-35"],
            ["stop", "sid-ai/review-100"],
        ],
    )
    clear_spool()

    event_rules.handle_payload(
        "pull_request", pr_event("opened", 101, "feature/x"), "d14"
    )
    check("a pull request without an ai/ head is ignored", len(events()) == 0)

    # a crashed leg: the two-hour ttl drops its entry, and the drop also stops
    # its session, so nothing of the leg keeps running on the host; the entry
    # has no id, so the stop goes through the name fallback
    inflight_mod.take_slot("ai/issue-45", "stale-session", "", 45)
    inflight = inflight_mod.inflight()
    inflight["ai/issue-45"]["since"] = int(time.time()) - 3 * 3600
    common.store_json(state / "inflight.json", inflight)
    check(
        "the ttl drop of a crashed leg stops its session",
        inflight_mod.claim_slot("ai/issue-45")
        and ["stop", "bg-stale"] in claude_calls(),
    )

    # the stop call of a release names the id of the session, never its name.
    # An entry with a recorded id (issue #208) stops by it with no listing read;
    # an entry without one falls back to the name lookup of issue #144, and only
    # a background entry counts: the listing here holds one background and one
    # interactive entry under the name of the leg, and a name that no background
    # entry holds stops nothing
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = json.dumps(
        [
            {"id": "bg-dup", "kind": "background", "name": "dup-session"},
            {"id": "fg-dup", "kind": "interactive", "name": "dup-session"},
            {"id": "fg-quiet", "kind": "interactive", "name": "quiet-session"},
        ]
    )
    stops_before = [call for call in claude_calls() if call[:1] == ["stop"]]
    calls_before = len(claude_calls())
    inflight_mod.take_slot("ai/issue-50", "dup-session", "bg-50-recorded", 50)
    inflight_mod.release_entity(50)
    check(
        "a release of an entry with a recorded id stops by it and reads no listing",
        claude_calls()[calls_before:] == [["stop", "bg-50-recorded"]],
    )
    inflight_mod.take_slot("ai/issue-52", "dup-session", "", 52)
    inflight_mod.release_entity(52)
    check(
        "a release of an entry without an id stops only the background id under the name",
        [call for call in claude_calls() if call[:1] == ["stop"]]
        == stops_before + [["stop", "bg-50-recorded"], ["stop", "bg-dup"]],
    )
    inflight_mod.take_slot("ai/issue-51", "quiet-session", "", 51)
    inflight_mod.release_entity(51)
    check(
        "a session name that no background entry holds stops nothing",
        [call for call in claude_calls() if call[:1] == ["stop"]]
        == stops_before + [["stop", "bg-50-recorded"], ["stop", "bg-dup"]],
    )
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = default_claude_sessions

    codes_file.write_text("11\n0\n", encoding="utf-8")
    loop_comment(38, "work this too", delivery="d15")
    spool_mod.sweep()
    check(
        "a rate-limited spawn is retried and then succeeds",
        len(spawns()) == 6
        and [s["code"] for s in spawns()[4:]] == [11, 0]
        and processed("d15") is not None,
    )

    codes_file.write_text("7\n", encoding="utf-8")
    loop_comment(39, "and this", delivery="d16")
    spool_mod.sweep()
    comment_bodies = [
        " ".join(call[3:])
        for call in tea_calls()
        if call[:2] == ["comments", "add"] and "39" in " ".join(call[3:])
    ]
    check(
        "a refused spawn escalates to the owner on the entity",
        (state / "failed" / "d16.json").exists()
        and len(comment_bodies) == 1
        and "jracon" in comment_bodies[0],
    )


filter_and_spool_rows()


# --------------------------------------------------- the stale-base guard


def stale_base_rows() -> None:
    """The rows of the stale-base guard of the sweep."""
    # a clone that cannot reach origin must spawn nothing: a leg on a base that
    # cannot be verified against origin main works on problems that main already
    # solved (issue #100), so the sweep says so on the entity instead
    os.environ["DISPATCHER_TEST_GIT_FAIL"] = "fetch"
    loop_comment(46, "work while offline", delivery="d17")
    spool_mod.sweep()
    comment_bodies = [
        " ".join(call[3:])
        for call in tea_calls()
        if call[:2] == ["comments", "add"] and "46" in " ".join(call[3:])
    ]
    check(
        "a failed fetch of the clone spawns nothing and reports on the entity",
        (state / "failed" / "d17.json").exists()
        and len(spawns()) == 7
        and len(comment_bodies) == 1
        and "did not start" in comment_bodies[0]
        and "origin of the serving trunk" in comment_bodies[0],
    )
    os.environ.pop("DISPATCHER_TEST_GIT_FAIL")

    # with origin back, the sweep fetches the clone and the leg runs: the fetch
    # and the trunk read it feeds are the last git calls of that pass, and the
    # spawn they verified is the one after the guard
    loop_comment(47, "work again", delivery="d18")
    spool_mod.sweep()
    check(
        "a healthy fetch lets the spawn run",
        processed("d18") is not None
        and len(spawns()) == 8
        and git_calls()[-2] == ["fetch", "origin"]
        and git_calls()[-1]
        == ["symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"]
        and spawns()[7]["argv"][2] == "ai/issue-47",
    )


stale_base_rows()


# --------------------------------------------------------- spawn pace


def spawn_pace_rows() -> None:
    """The rows of the spawn pace of the sweep passes."""
    # one spawn attempt per sweep pass, and a floor between the passes (issue
    # #225): a burst of deliveries must not start a burst of legs. The floor of
    # this harness is 0, so each pass above measures the one-attempt rule alone.
    # The two checks below hold the rule, then the floor follows through the
    # module global, because the knob is read at import time
    loop_comment(60, "burst one", delivery="dp-1")
    loop_comment(61, "burst two", delivery="dp-2")
    burst_before = len(spawns())
    spool_mod.sweep()
    check(
        "one sweep pass starts one leg of a burst",
        len(spawns()) == burst_before + 1 and len(events()) == 1,
    )
    spool_mod.sweep()
    check(
        "the next pass starts the second leg of the burst",
        len(spawns()) == burst_before + 2 and len(events()) == 0,
    )

    loop_comment(62, "too soon", delivery="dp-3")
    setattr(spool_mod, "SPAWN_SPACING", 60.0)
    paced_before = len(spawns())
    spool_mod.sweep()
    check(
        "a pass inside the spacing of the last start defers the event",
        len(spawns()) == paced_before and len(events()) == 1,
    )
    pace = common.load_json(state / "pace.json", {})
    pace["last"] = time.time() - 61
    common.store_json(state / "pace.json", pace)
    spool_mod.sweep()
    check(
        "a pass after the spacing starts the deferred leg",
        len(spawns()) == paced_before + 1 and len(events()) == 0,
    )
    setattr(spool_mod, "SPAWN_SPACING", 0.0)


spawn_pace_rows()


# --------------------------------------------------------- poll fallback


def poll_fallback_rows() -> None:
    """The rows of the poll fallback."""
    global scenario

    clear_spool()
    (state / "poll-cursor.json").unlink(missing_ok=True)
    write_scenario(
        {
            "issues_list": [{"index": 35}],
            "issues": {
                "35": {
                    "index": 35,
                    "comments": [
                        {"id": 1, "author": "jracon", "body": "old work"},
                        {"id": 2, "author": AGENT, "body": "done"},
                    ],
                }
            },
            "pulls_list": [
                {"index": 100, "head": {"ref": "ai/issue-35"}, "body": "Closes #35"}
            ],
            "pulls": {"100": {"head": {"ref": "ai/issue-35"}}},
        }
    )
    inflight_mod.take_slot("ai/issue-35", "live-session", "", 35)
    fallback.poll()
    cursor = common.load_json(state / "poll-cursor.json", {})
    check(
        "the first poll records the baseline and queues nothing",
        len(events()) == 0
        and cursor.get("issues", {}).get("35") == 2
        and cursor.get("prs") == ["100"],
    )
    check(
        "an agent comment that the poll reads frees nothing",
        "ai/issue-35" in inflight_mod.inflight(),
    )

    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["35"]["comments"].append(
        {"id": 3, "author": "jracon", "body": "more work, please"}
    )
    # the start of the person rides the label state (issue 1042, landing 2):
    # the ready status of the issue fires the edge of the poll, the
    # branch-state rule turns it into the nudge of the open pull request,
    # and the wake label beside it ends the leg that holds the branch
    scenario["issues"]["35"]["labels"] = [
        {"name": wake_mod.WAKE_LABEL},
        {"name": event_rules.READY_LABEL},
    ]
    write_scenario(scenario)
    fallback.poll()
    check(
        "the second poll queues and sweeps a nudge leg for a ready edge whose branch holds a pull request",
        poll_label_event(35).get("kind") == "nudge"
        and len(spawns()) == 12
        and spawns()[11]["argv"][2] == "ai/issue-35"
        and "pull request 100" in spawns()[11]["argv"][-1]
        and "do not open a second one" in spawns()[11]["argv"][-1],
    )

    scenario["pulls_list"].append(
        {"index": 102, "head": {"ref": "ai/issue-41"}, "body": "Closes #41"}
    )
    write_scenario(scenario)
    fallback.poll()
    check(
        "the poll queues and sweeps a reviewer leg for a new ai/ pull request",
        processed("poll-pr-102") is not None
        and len(spawns()) == 13
        and spawns()[12]["argv"][2] == "ai/review-102"
        and "Review pull request 102" in spawns()[12]["argv"][-1],
    )
    # tea whoami takes no repository flag: the login read runs in the clone
    check(
        "every tea call names the repository",
        bool(tea_calls())
        and all(
            "--repo" in call and "jracon/genixis" in call
            for call in tea_calls()
            if call != ["whoami"]
        ),
    )
    clear_spool()

    # a kept cursor file that predates the pull request comments holds no prc
    # map (the second blocking finding of the review of pull request 553): the
    # old poll listed the gated issues only, so the widened listing and the new
    # comment read would replay the whole comment history once after the
    # upgrade. The first poll over such a cursor records a fresh baseline, the
    # same rule as a missing cursor file
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues_list"] = [{"index": 35}, {"index": 99}]
    scenario["issues"]["99"] = {
        "index": 99,
        "body": ready_body(),
        "comments": [{"id": 9, "author": "jracon", "body": "/loop replay attempt"}],
    }
    scenario["comments"] = {
        "100": [{"id": 40, "author": "jracon", "body": "/loop old"}]
    }
    write_scenario(scenario)
    common.store_json(
        state / "poll-cursor.json",
        {"issues": {"35": 1}, "prs": ["100"], "ci": {}},
    )
    spawns_before = len(spawns())
    fallback.poll()
    cursor = common.load_json(state / "poll-cursor.json", {})
    check(
        "a pre-upgrade cursor records a fresh baseline and queues nothing",
        len(events()) == 0
        and len(spawns()) == spawns_before
        and cursor.get("issues", {}).get("35") == 3
        and cursor.get("issues", {}).get("99") == 9
        and cursor.get("prc", {}).get("100") == 40,
    )
    fallback.poll()
    check(
        "the second poll after the upgrade baseline stays quiet",
        len(events()) == 0 and len(spawns()) == spawns_before,
    )
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["comments"]["100"].append(
        {"id": 41, "author": "jracon", "body": "the answer of the person"}
    )
    # the words of the comment name no command (issue 1042, landing 2): the
    # continuation of the poll rides the needs-owner mark of the pull request,
    # the prose route of a stopped thread
    scenario["pulls"]["100"]["labels"] = [{"name": "needs-owner"}]
    write_scenario(scenario)
    fallback.poll()
    check(
        "a new plain comment after the upgrade baseline continues the stopped thread",
        queued_event("poll-prc-41").get("kind") == "nudge"
        and queued_event("poll-prc-41").get("reason")
        == "poll: plain comment on a needs-owner pull request",
    )
    clear_spool()


poll_fallback_rows()


# --------------------------------------------------- leg gate environment


def leg_gate_environment_rows() -> None:
    """The rows of the gate environment of the leg units."""
    # a spawned leg inherits the environment of the dispatcher unit, so the unit
    # source decides whether the leg can run the machine gate itself (issue #96):
    # the unit PATH must carry python3, or the two allowlisted harness commands
    # exit 127. No unit may carry a sandbox option: every sandbox option in a
    # user unit implies PrivateUsers, the namespace makes root-owned files read
    # as nobody, and ssh then refuses the store symlink ~/.ssh/config, so every
    # fetch and push of a leg fails (the run of issue 93 proved it)
    unit_source = (Path(__file__).with_name("dispatcher.nix")).read_text(
        encoding="utf-8"
    )
    check(
        "the unit PATH carries python3 for the harness commands",
        "PATH=${unitPath}" in unit_source and "${pkgs.python3}/bin" in unit_source,
    )
    check(
        "the unit PATH carries go for the Go gate of a leg",
        "${pkgs.go}/bin" in unit_source,
    )
    check(
        "no dispatcher unit sets a sandbox option",
        "TemporaryFileSystem" not in unit_source and "PrivateUsers" not in unit_source,
    )
    check(
        "the units set TMUX_TMPDIR to the runtime directory of the user",
        # a login shell of dev exports TMUX_TMPDIR, but a user unit sources no
        # profile: without this setting every leg opens its view window on the
        # /tmp tmux server, in a second session that no attach of the owner
        # shows (issue #143)
        "TMUX_TMPDIR=%t" in unit_source,
    )
    # the code default of spawning.py stays dontAsk, so the spawn checks of
    # this harness keep their dontAsk answers, and only the units deploy the
    # interim through the env override (issue 826)
    check(
        "the units set the plain-leg mode to the auto interim of issue 826",
        "DISPATCHER_PERMISSION_MODE=auto" in unit_source,
    )


leg_gate_environment_rows()


# ------------------------------------------------------------- receiver


def receiver_rows() -> None:
    """The rows of the webhook receiver over HTTP."""
    global server

    server = ThreadingHTTPServer(("127.0.0.1", 0), receiver.Receiver)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % server.server_address[1]

    # no receiver thread of this run may end in the error handler: record
    # what the error handler of the server sees, instead of letting it print
    # each traceback. The recorder sits before the first request, so the
    # check after the dribble case covers every receiver request of the run,
    # not only the cut one (issue #280)
    receiver_errors: list = []

    def record_receiver_error(request, client_address) -> None:
        """Record one error of the receiver thread, instead of the traceback of the server."""
        receiver_errors.append((request, client_address))

    server.handle_error = record_receiver_error

    def post(headers: dict, raw: bytes) -> int:
        """Send one request to the live receiver, and return the status code that it answered."""
        request = urllib.request.Request(base, data=raw, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code

    def wait_for(condition, timeout=10.0) -> bool:
        """Poll one condition until it holds or the timeout passes."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if condition():
                return True
            time.sleep(0.05)
        return False

    def signed_headers(event: str, delivery: str, raw: bytes) -> dict:
        """The delivery headers with a valid signature of the raw body."""
        digest = hmac.new(b"test-secret", raw, hashlib.sha256).hexdigest()
        return {
            "Content-Type": "application/json",
            "X-Forgejo-Event": event,
            "X-Forgejo-Delivery": delivery,
            "X-Forgejo-Signature": digest,
        }

    raw = json.dumps(comment_event(44, "/loop fresh work", labels=[])).encode()
    status = post(
        signed_headers("issue_comment", "recv-1", raw)
        | {"X-Forgejo-Signature": "0" * 64},
        raw,
    )
    check(
        "a delivery with a wrong signature gets 403",
        status == 403 and len(events()) == 0,
    )

    # the start of a person rides the label delivery (issue 1042, landing
    # 2): a signed comment delivery of a command word routes nothing, and
    # the same start as a label delivery spawns the worker
    status = post(signed_headers("issue_comment", "recv-2", raw), raw)
    check(
        "a signed comment delivery of a command word is accepted and starts nothing",
        status == 200
        and wait_for(lambda: any("recv-2" in message for message in log_messages))
        and all(event.get("branch") != "ai/issue-44" for event in events().values()),
    )
    label_raw = json.dumps(label_event(44, [event_rules.READY_LABEL])).encode()
    spawns_before = len(spawns())
    status = post(signed_headers("issues", "recv-2b", label_raw), label_raw)
    swept = wait_for(lambda: processed("recv-2b") is not None)
    check(
        "a signed label delivery is accepted and swept",
        status == 200 and swept and len(spawns()) == spawns_before + 1,
    )

    status = post(signed_headers("ping", "recv-3", b"{}"), b"{}")
    check(
        "a ping delivery is accepted and ignored", status == 200 and len(events()) == 0
    )

    # the journal line of each delivery (issue 1042, landing 1): the
    # receiver writes one line per accepted delivery, with the event type
    # and the delivery id. The order of the deliveries can be read from
    # the journal. The line lands after the reply, so the check waits for
    # the line of the last request. A delivery with a wrong signature
    # writes no line: the headers of a rejected request are unverified
    # data, so they reach no journal record
    check(
        "each accepted delivery logs one line with event type and id",
        any(
            "recv-2" in message and "issue_comment" in message
            for message in log_messages
        )
        and wait_for(
            lambda: any(
                "recv-3" in message and "ping" in message for message in log_messages
            )
        ),
    )
    check(
        "a rejected delivery logs no line with its delivery id",
        not any("recv-1" in message for message in log_messages),
    )

    # every spawn attempt, retried or failed, went through the scope wrapper:
    # the machinery of no leg can land in the cgroup of the receiver unit
    check(
        "every spawn attempt went through the scope wrapper",
        len(scope_calls()) == len(spawns()),
    )

    # a client that opens a connection and sends no data: the read timeout
    # (0.5s in this harness) must close it, so no thread of the receiver waits
    stalled = socket.create_connection(("127.0.0.1", server.server_address[1]))
    stalled.settimeout(5)
    started = time.monotonic()
    try:
        quiet = stalled.recv(1) == b""
    except OSError:
        quiet = False
    elapsed = time.monotonic() - started
    stalled.close()
    check(
        "a connection that sends nothing is closed after the read timeout",
        quiet and 0.4 <= elapsed < 5,
    )

    # a client that dribbles one byte every 0.15 seconds: every single read
    # stays under the socket timeout (0.5s here), so only the request
    # deadline (1s here) can end the connection and free the thread
    dribble = socket.create_connection(("127.0.0.1", server.server_address[1]))
    dribble.settimeout(5)
    started = time.monotonic()
    cut = False
    try:
        for _ in range(60):
            dribble.sendall(b"x")
            time.sleep(0.15)
    except OSError:
        cut = True
    elapsed = time.monotonic() - started
    dribble.close()
    check(
        "a connection that sends one byte at a time is cut at the request deadline",
        cut and 0.8 <= elapsed < 5,
    )
    check(
        "no receiver thread of this run ends in the error handler",
        not receiver_errors,
    )


receiver_rows()


# ------------------------------------------------------------ red gate


def red_gate_rows() -> None:
    """The rows of the red machine gate."""
    # a red gate starts one nudge leg on the open ai/ pull request whose head
    # commit carries it, and only while the gate stays red: the second and the
    # third red gate show the bound (issue #110). The status payload is the
    # shape of the forge family: sha, state, context, repository, sender.

    def status_event(state, sha):
        """Build one commit status delivery payload of the shape that the forge sends."""
        return {
            "sha": sha,
            "state": state,
            "context": "Check CI / gate (pull_request)",
            "repository": {"full_name": REPO},
            "sender": {"login": "jracon"},
        }

    def head_scenario(pr, head, sha, ci=None):
        """Write the scenario of one open ai/ pull request with its head sha, and its ci state."""
        listing = {"index": pr, "head": {"ref": head}}
        if ci is not None:
            listing["ci"] = ci
        write_scenario(
            {
                "issues_list": [],
                "issues": {},
                "pulls_list": [listing],
                "pulls": {str(pr): {"head": {"ref": head}, "headSha": sha}},
            }
        )

    head_scenario(200, "ai/issue-77", "deadbee")
    event_rules.handle_payload("status", status_event("failure", "deadbee"), "st-1")
    spool = events()
    check(
        "a red gate on the head of an open ai/ pull request queues a nudge leg",
        spool.get("st-1.json", {}).get("kind") == "nudge"
        and spool["st-1.json"]["branch"] == "ai/issue-77"
        and spool["st-1.json"]["entity"] == 200
        and "machine gate of the repository is red" in spool["st-1.json"]["cause"],
    )

    event_rules.handle_payload("status", status_event("failure", "deadbee"), "st-2")
    check(
        "a second failure status of the same commit starts no second leg",
        len([e for e in events().values() if e["branch"] == "ai/issue-77"]) == 1,
    )

    event_rules.handle_payload("status", status_event("failure", "cafebabe"), "st-3")
    event_rules.handle_payload("status", status_event("pending", "deadbee"), "st-4")
    check(
        "a status without a matching open head, and a pending status, queue nothing",
        len([e for e in events().values() if e["branch"] == "ai/issue-77"]) == 1,
    )

    spool_mod.sweep()
    spawned = spawns()
    check(
        "the red-gate nudge leg spawns with the red-gate prompt",
        spawned[-1]["argv"][2] == "ai/issue-77"
        and "machine gate of the repository is red" in spawned[-1]["argv"][-1]
        and "do not open a second one" in spawned[-1]["argv"][-1],
    )

    # the bound: two red-gate nudge legs per pull request while the gate stays
    # red, then one comment that names jracon, and no further leg on its own
    inflight_mod.release_entity(200)  # the closing comment of the first nudge leg
    head_scenario(200, "ai/issue-77", "feedface")
    event_rules.handle_payload("status", status_event("failure", "feedface"), "st-5")
    check(
        "the second red gate queues the second nudge leg",
        (events().get("st-5.json") or {}).get("kind") == "nudge",
    )
    spool_mod.sweep()
    head_scenario(200, "ai/issue-77", "badf00d")
    event_rules.handle_payload("status", status_event("failure", "badf00d"), "st-6")
    redgate_bodies = [
        " ".join(call[3:])
        for call in tea_calls()
        if call[:2] == ["comments", "add"] and "stayed red" in " ".join(call[3:])
    ]
    check(
        "the third red gate comments on the pull request, names jracon, sets needs-owner, and starts no leg",
        len(redgate_bodies) == 1
        and "200" in redgate_bodies[0]
        and "jracon" in redgate_bodies[0]
        and "st-6.json" not in events()
        and processed("st-6") is None
        and [
            "issues",
            "edit",
            "200",
            "--add-labels",
            "needs-owner",
            "--repo",
            REPO,
        ]
        in tea_calls(),
    )
    check(
        "the red gate escalation names the plain comment of a stopped thread",
        len(redgate_bodies) == 1
        and "plain comment" in redgate_bodies[0]
        and "needs-owner" in redgate_bodies[0],
    )

    head_scenario(200, "ai/issue-77", "badcafe")
    event_rules.handle_payload("status", status_event("failure", "badcafe"), "st-7")
    redgate_bodies = [
        " ".join(call[3:])
        for call in tea_calls()
        if call[:2] == ["comments", "add"] and "stayed red" in " ".join(call[3:])
    ]
    check(
        "a red gate after the escalation stays quiet",
        len(redgate_bodies) == 1 and "st-7.json" not in events(),
    )

    event_rules.handle_payload("status", status_event("success", "badcafe"), "st-8")
    check(
        "a green gate clears the red episode of the pull request",
        gates.redgate().get("200") is None,
    )

    # the workflow run delivery: this forge offers no status event on its
    # webhook page, so the owner ticks Failure and Success under the workflow
    # run events instead (issue #228). The recorded delivery holds the action
    # word run_completed and a run object with status and commit_sha, with the
    # repository inside the run object and nothing at the top level besides the
    # action word. The rule keys on that shape, not on the event header, so it
    # fires whatever name the forge gives the event. The run object also names
    # the pull request or the branch in prettyref, and the gate mapping
    # resolves a delivery that names one from that field (issue #583).

    def workflow_run_event(status, sha, repo=REPO, prettyref="#203"):
        """Build one workflow run delivery payload of the shape that the forge sends."""
        return {
            "action": "run_completed",
            "run": {
                "id": 499,
                "workflow_id": "check-commit-subjects.yaml",
                "prettyref": prettyref,
                "commit_sha": sha,
                "event": "pull_request",
                "trigger_event": "pull_request",
                "status": status,
                "repository": {"full_name": repo},
            },
        }

    head_scenario(203, "ai/issue-79", "c0ffee")
    event_rules.handle_payload(
        "workflow_run", workflow_run_event("failure", "c0ffee"), "wf-1"
    )
    spool = events()
    check(
        "a failed workflow run on the head of an open ai/ pull request queues a nudge leg",
        spool.get("wf-1.json", {}).get("kind") == "nudge"
        and spool["wf-1.json"]["branch"] == "ai/issue-79"
        and spool["wf-1.json"]["entity"] == 203
        and "machine gate of the repository is red" in spool["wf-1.json"]["cause"],
    )

    # a second workflow of the same commit fails too: one leg per head commit,
    # the sha bound of gate_red
    second = workflow_run_event("failure", "c0ffee")
    second["run"]["workflow_id"] = "pull-request.yaml"
    event_rules.handle_payload("workflow_run", second, "wf-2")
    check(
        "a second failed workflow run of the same commit starts no second leg",
        len([e for e in events().values() if e["branch"] == "ai/issue-79"]) == 1,
    )

    spool_mod.sweep()
    spawned = spawns()
    check(
        "the workflow-run nudge leg spawns with the red-gate prompt",
        spawned[-1]["argv"][2] == "ai/issue-79"
        and "machine gate of the repository is red" in spawned[-1]["argv"][-1]
        and "do not open a second one" in spawned[-1]["argv"][-1],
    )

    inflight_mod.release_entity(203)  # the closing comment of the nudge leg
    event_rules.handle_payload("status", status_event("failure", "c0ffee"), "wf-st")
    check(
        "a failure status of the commit that the workflow run already reported starts no leg",
        len([e for e in events().values() if e["branch"] == "ai/issue-79"]) == 0,
    )

    # the rule fires on the payload shape alone: the record of the delivery
    # holds the body, not the header name of the event
    event_rules.handle_payload("", workflow_run_event("success", "c0ffee"), "wf-3")
    check(
        "a successful workflow run clears the red episode, whatever the event header",
        gates.redgate().get("203") is None and "wf-3.json" not in events(),
    )

    event_rules.handle_payload(
        "workflow_run", workflow_run_event("cancelled", "c0ffee"), "wf-4"
    )
    other_repo = workflow_run_event("failure", "c0ffee", repo="other/repo")
    event_rules.handle_payload("workflow_run", other_repo, "wf-5")
    check(
        "a workflow run of a status other than failure and success, and of another repository, queue nothing",
        "wf-4.json" not in events() and "wf-5.json" not in events(),
    )

    # the recorded delivery itself (issue #228, comment 3997): the body as the
    # forge sent it for run 499 of check-commit-subjects.yaml on the head of
    # pull request 227, with the identity objects of the record cut to the
    # field that the rule reads: the repository object keeps full_name, and the
    # trigger_user object and the event_payload string are gone. No other
    # field of the record is cut. The registration of the event set is issue
    # #236, comment 4240. The case pins the shape of the record against the
    # rule, so a delivery that the forge reshaped fails here before it fails
    # a leg. The check counts the tea calls of the pass, so the named mapping
    # of issue #583 stays pinned to the real shape too: a delivery of a forge
    # that dropped prettyref falls back to the sha scan, and its per-pull read
    # fails the count.

    recorded_delivery = {
        "action": "run_completed",
        "run": {
            "id": 499,
            "title": "feat(project): register the ide follow hook in the session settings",
            "repository": {"full_name": REPO},
            "workflow_id": "check-commit-subjects.yaml",
            "index_in_repo": 496,
            "ScheduleID": 0,
            "prettyref": "#227",
            "is_ref_deleted": False,
            "commit_sha": "c36619637be06b1acf8e69c546d21472dd0f183b",
            "is_fork_pull_request": False,
            "need_approval": False,
            "approved_by": 0,
            "event": "pull_request",
            "trigger_event": "pull_request",
            "status": "failure",
            "started": "2026-11-09T12:13:43-07:00",
            "stopped": "2026-11-09T12:13:45-07:00",
            "created": "2026-11-09T00:59:24-07:00",
            "updated": "2026-11-09T12:13:43-07:00",
            "duration": 4000000000,
            "html_url": "https://forgejo.local.jracon.xyz/jracon/genixis/actions/runs/496",
        },
    }

    head_scenario(227, "ai/issue-190", "c36619637be06b1acf8e69c546d21472dd0f183b")
    recorded_calls = delivery_calls(
        lambda: event_rules.handle_payload(
            "workflow_run", recorded_delivery, "wf-recorded"
        )
    )
    spool = events()
    check(
        "the recorded delivery of issue 228 queues a nudge leg through its named pull request, with no per-pull sha read",
        spool.get("wf-recorded.json", {}).get("kind") == "nudge"
        and spool["wf-recorded.json"]["branch"] == "ai/issue-190"
        and spool["wf-recorded.json"]["entity"] == 227
        and "machine gate of the repository is red"
        in spool["wf-recorded.json"]["cause"]
        and gates.redgate().get("227", {}).get("sha")
        == "c36619637be06b1acf8e69c546d21472dd0f183b"
        and len(listing_calls(recorded_calls)) == 1
        and not pull_reads(recorded_calls),
    )

    # the tea call count of the gate mapping (issue #583): a workflow run
    # delivery that names its pull request or its branch resolves through one
    # listing of the open pull requests, so one conclusion costs one listing
    # call and no per-pull head-sha read, whatever the count of open ai/ pull
    # requests is. Before the change, the same delivery paid one head-sha read
    # per open ai/ pull request, so the cost of each conclusion grew with the
    # activity of the loop itself. The status delivery, whose payload names no
    # branch and no pull request, keeps the sha scan.

    write_scenario(
        {
            "issues_list": [],
            "issues": {},
            "pulls_list": [
                {"index": 210, "head": {"ref": "ai/issue-210"}},
                {"index": 211, "head": {"ref": "ai/issue-211"}},
                {"index": 212, "head": {"ref": "ai/issue-212"}},
            ],
            "pulls": {
                "210": {"head": {"ref": "ai/issue-210"}, "headSha": "count210"},
                "211": {"head": {"ref": "ai/issue-211"}, "headSha": "count211"},
                "212": {"head": {"ref": "ai/issue-212"}, "headSha": "count212"},
            },
        }
    )

    red_named = delivery_calls(
        lambda: event_rules.handle_payload(
            "workflow_run",
            workflow_run_event("failure", "count212", prettyref="#212"),
            "count-red",
        )
    )
    check(
        "a red delivery that names its pull request costs one listing call and no per-pull read",
        len(listing_calls(red_named)) == 1
        and not pull_reads(red_named)
        and queued_event("count-red").get("entity") == 212,
    )

    green_named = delivery_calls(
        lambda: event_rules.handle_payload(
            "workflow_run",
            workflow_run_event("success", "count212", prettyref="#212"),
            "count-green",
        )
    )
    check(
        "a green delivery that names its pull request costs one listing call and no per-pull read",
        len(listing_calls(green_named)) == 1
        and not pull_reads(green_named)
        and queued_event("count-green") == {},
    )

    # a run of a branch, not of a pull request: a scheduled run of main names
    # its branch, and a push to an ai/ branch names the branch too
    branch_run = workflow_run_event("failure", "count211", prettyref="ai/issue-211")
    branch_run["run"]["event"] = "push"
    branch_run["run"]["trigger_event"] = "push"
    branch_named = delivery_calls(
        lambda: event_rules.handle_payload("workflow_run", branch_run, "count-branch")
    )
    check(
        "a red delivery that names its branch costs one listing call and no per-pull read",
        len(listing_calls(branch_named)) == 1
        and not pull_reads(branch_named)
        and queued_event("count-branch").get("branch") == "ai/issue-211",
    )

    trunk_run = workflow_run_event("success", "dead000", prettyref="main")
    trunk_run["run"]["event"] = "schedule"
    trunk_run["run"]["trigger_event"] = "schedule"
    trunk_named = delivery_calls(
        lambda: event_rules.handle_payload("workflow_run", trunk_run, "count-main")
    )
    check(
        "a delivery of the default branch concludes from the listing alone and queues nothing",
        len(listing_calls(trunk_named)) == 1
        and not pull_reads(trunk_named)
        and queued_event("count-main") == {},
    )

    status_scan = delivery_calls(
        lambda: event_rules.handle_payload(
            "status", status_event("failure", "nosuch0"), "count-status"
        )
    )
    check(
        "a status delivery that names no branch keeps the sha scan of the mapping",
        len(listing_calls(status_scan)) == 1
        and len(pull_reads(status_scan)) == 3
        and queued_event("count-status") == {},
    )

    # the poll fallback reads the newest CI status of each open ai/ pull request
    # and queues the same nudge leg
    head_scenario(201, "ai/issue-78", "aaa111", ci="success")
    fallback.poll()
    cursor = common.load_json(state / "poll-cursor.json", {})
    check(
        "the poll registers a new pull request without a red-gate leg",
        "201" in cursor.get("prs", []) and gates.redgate().get("201") is None,
    )

    head_scenario(201, "ai/issue-78", "bbb222", ci="failure")
    fallback.poll()
    check(
        "the poll queues one red-gate nudge leg for a new red head",
        processed("poll-red-201-bbb222") is not None
        or events().get("poll-red-201-bbb222.json") is not None,
    )


red_gate_rows()


# ---------------------------------------------- prompt by branch state


def branch_state_rows() -> None:
    """The rows of the prompt of a branch with an open pull request."""
    # a comment on a gated issue whose branch holds an open pull request starts
    # a leg that works on that pull request: the worker prompt would tell the
    # leg to open a second pull request, and the forge refuses that (issue #110)

    def branch_pr_scenario(pr, head):
        """Write the scenario of one open pull request whose head sha the listing names."""
        write_scenario(
            {
                "issues_list": [],
                "issues": {},
                "pulls_list": [{"index": pr, "head": {"ref": head}}],
                "pulls": {str(pr): {"head": {"ref": head}, "headSha": "ddd444"}},
            }
        )

    branch_pr_scenario(300, "ai/issue-90")
    loop_comment(90, "please continue", delivery="dg-1")
    spool = events()
    check(
        "a gated comment on a branch with an open pull request queues a nudge leg",
        spool.get("dg-1.json", {}).get("kind") == "nudge"
        and spool["dg-1.json"]["branch"] == "ai/issue-90"
        and spool["dg-1.json"]["entity"] == 300,
    )
    spool_mod.sweep()
    spawned = spawns()
    check(
        "the nudge leg of a gated comment opens no second pull request",
        spawned[-1]["argv"][2] == "ai/issue-90"
        and "pull request 300" in spawned[-1]["argv"][-1]
        and "do not open a second one" in spawned[-1]["argv"][-1]
        and "Open the pull request" not in spawned[-1]["argv"][-1],
    )

    loop_comment(91, "fresh work", delivery="dg-3")
    spool = events()
    check(
        "a gated comment on a branch with no pull request still queues a worker leg",
        spool.get("dg-3.json", {}).get("kind") == "worker"
        and spool["dg-3.json"]["branch"] == "ai/issue-91",
    )


branch_state_rows()


# ------------------------------------------------------- entity payload


def entity_payload_rows() -> None:
    """The rows of the entity payload of a prompt."""
    global scenario

    # the sweep fetches the entity of a leg at spawn time and renders it into the
    # prompt (issue #311): a worker leg carries its issue with its comments; a
    # nudge or reviewer leg carries the pull request, its comments, its review
    # comments, and the linked issue with its comments. The prompt names the
    # payload, what it holds, and the time of the read. A fetch that fails, or a
    # payload past the cap, cuts the payload whole and falls back to the prompt
    # form that sends the leg to its own read. One sweep pass starts one leg, so
    # the section starts from an empty spool and each check queues one event.
    # The scenario keeps pulls_list empty, so a gated comment on an issue always
    # queues a worker leg here
    clear_spool()
    write_scenario(
        {
            "issues_list": [],
            "issues": {
                "82": {
                    "index": 82,
                    "title": "Fix the frobnicator",
                    "body": "The frobnicator is broken.\n" + ready_body(),
                    "comments": [
                        {"id": 1, "author": "jracon", "body": "please fix it"},
                        {
                            "id": 2,
                            "author": AGENT,
                            "body": "an old comment of the agent",
                        },
                    ],
                }
            },
            "pulls_list": [],
            "pulls": {
                "400": {
                    "index": 400,
                    "head": {"ref": "ai/issue-82"},
                    "body": "Closes #82",
                    "title": "fix(frobnicator): the repair",
                    "comments": [
                        {
                            "id": 11,
                            "author": "jracon",
                            "body": "a comment on the pull request",
                        }
                    ],
                }
            },
            "review_comments": {
                "400": [{"id": 12, "author": "jracon", "body": "a review comment"}]
            },
        }
    )

    loop_comment(82, "work with the payload", delivery="pay-1")
    spool_mod.sweep()
    prompt = spawns()[-1]["argv"][-1]
    check(
        "the worker prompt carries the issue payload and the time of the read",
        spawns()[-1]["argv"][2] == "ai/issue-82"
        and "Entity payload, read at 2" in prompt
        and "Fix the frobnicator" in prompt
        and "please fix it" in prompt
        and "an old comment of the agent" in prompt
        and "first entity read of this leg" in prompt
        and "Read the issue and every comment first" not in prompt,
    )

    event_rules.handle_payload(
        "pull_request", pr_event("opened", 400, "ai/issue-82", "Closes #82"), "pay-2"
    )
    spool_mod.sweep()
    prompt = spawns()[-1]["argv"][-1]
    check(
        "the reviewer prompt carries the pull request payload with the linked issue",
        spawns()[-1]["argv"][2] == "ai/review-400"
        and "Entity payload, read at 2" in prompt
        and "fix(frobnicator): the repair" in prompt
        and "a comment on the pull request" in prompt
        and "a review comment" in prompt
        and "The frobnicator is broken." in prompt
        and "again immediately before the verdict" in prompt,
    )

    # the worker of pay-1 ends with its closing comment: the release frees the
    # branch for the nudge leg of pay-3. The start of the person sits on the
    # ready status of the issue of the branch (issue 1042, landing 2)
    inflight_mod.release_entity(82)
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["pulls_list"] = [{"index": 400, "head": {"ref": "ai/issue-82"}}]
    write_scenario(scenario)
    loop_comment(82, "continue here", delivery="pay-3")
    spool_mod.sweep()
    prompt = spawns()[-1]["argv"][-1]
    check(
        "the nudge prompt resolves the linked issue from the pull request body",
        spawns()[-1]["argv"][2] == "ai/issue-82"
        and "Entity payload, read at 2" in prompt
        and "The frobnicator is broken." in prompt
        and "do not open a second one" in prompt,
    )

    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["pulls_list"] = [{"index": 401, "head": {"ref": "ai/issue-83"}}]
    scenario["pulls"]["401"] = {
        "index": 401,
        "head": {"ref": "ai/issue-83"},
        "body": "",
    }
    scenario["issues"]["83"] = {"index": 83, "body": ready_body(), "comments": []}
    write_scenario(scenario)
    loop_comment(83, "no link here", delivery="pay-4")
    spool_mod.sweep()
    prompt = spawns()[-1]["argv"][-1]
    check(
        "a payload without the linked issue keeps that read with the leg",
        spawns()[-1]["argv"][2] == "ai/issue-83"
        and "Entity payload, read at 2" in prompt
        and "The frobnicator is broken." not in prompt
        and "read the issue that the body of the pull request names" in prompt,
    )

    # the sentence of the empty set (issue #421): the real tea answers a
    # comments read of an entity that holds no comment with the human sentence
    # and exit 0, not JSON, so the stub answers that shape too. The read treats
    # the sentence as the empty list, so the payload stays a payload. The first
    # reviewer leg of every factory pull request meets the empty set, because
    # the first comment of such a pull request is the verdict of its reviewer
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["pulls"]["402"] = {
        "index": 402,
        "head": {"ref": "ai/issue-82"},
        "body": "Closes #82",
        "title": "fix(frobnicator): the comment-free repair",
    }
    write_scenario(scenario)
    sentence = subprocess.run(
        [
            str(stubs / "tea-stub"),
            "comments",
            "list",
            "402",
            "--output",
            "json",
            "--repo",
            REPO,
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    check(
        "the stub feeds the sentence of the empty set and the read answers the empty list",
        sentence.strip() == "No comments found"
        and spawning.tea_read("comments", "list", "402") == [],
    )
    event_rules.handle_payload(
        "pull_request", pr_event("opened", 402, "ai/issue-82", "Closes #82"), "pay-4b"
    )
    spool_mod.sweep()
    prompt = spawns()[-1]["argv"][-1]
    check(
        "the reviewer prompt of a pull request without a comment carries the payload",
        spawns()[-1]["argv"][2] == "ai/review-402"
        and "Entity payload, read at 2" in prompt
        and "the comment-free repair" in prompt
        and "tea pulls 402 --comments" in prompt
        and "carries no entity payload" not in prompt,
    )

    # issue 84 sits in no scenario, so the payload fetch fails: the prompt falls
    # back to the read commands, with one sentence that names the cut, and the
    # leg runs
    loop_comment(84, "the fetch will fail", delivery="pay-5")
    spool_mod.sweep()
    prompt = spawns()[-1]["argv"][-1]
    check(
        "a failed payload fetch falls back to the read prompt",
        spawns()[-1]["argv"][2] == "ai/issue-84"
        and "Entity payload, read at" not in prompt
        and "carries no entity payload" in prompt
        and "the fetch at spawn time failed or its answer held no JSON" in prompt
        and "Read the issue and every comment first, with: tea issues 84 --comments"
        in prompt
        and "Work issue 84" in prompt,
    )

    # the body of issue 85 renders past the cap of 96 KiB, far below the kernel
    # cap of 128 KiB on one argument: the payload is cut whole, the note names
    # the cap, and the leg runs. The readiness lines sit in front of the filler,
    # so the gate passes and the cap cuts the payload alone
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["85"] = {
        "index": 85,
        "title": "A long thread",
        "body": ready_body() + "\n" + "x" * 100000,
        "comments": [],
    }
    write_scenario(scenario)
    loop_comment(85, "too long", delivery="pay-6")
    spool_mod.sweep()
    prompt = spawns()[-1]["argv"][-1]
    check(
        "a payload past the cap falls back to the read prompt and names the cut",
        spawns()[-1]["argv"][2] == "ai/issue-85"
        and "Entity payload, read at" not in prompt
        and "carries no entity payload" in prompt
        and "size cap of 98304 bytes" in prompt
        and "Read the issue and every comment first, with: tea issues 85 --comments"
        in prompt,
    )


entity_payload_rows()

# ------------------------------------------------- the prompt command


def run_prompt(*args: str):
    """Run one prompt command of the dispatcher, and return its code, stdout, and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = dispatcher.main(["dispatcher.py", "prompt", *args])
    return code, out.getvalue(), err.getvalue()


def prompt_naming_line() -> str:
    """The stderr line that names the targets of one prompt command (issue 767):
    the repository of the entity reads and the clone of the trunk selection.
    """
    return (
        f"the reads of this prompt targeted the repository {common.REPO} "
        f"and the clone at {spawning.main_clone()}\n"
    )


def no_stamp(text: str) -> str:
    """Replace every time stamp of a text with one placeholder, so a row compares stable output."""
    return re.sub(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", "<time>", text)


def prompt_command_rows() -> None:
    """The rows of the prompt command of a hand spawn."""
    # the prompt of a hand-spawned leg (issue #388): one command prints the brief
    # of one role for one entity, with the payload rendered and the read time
    # named, and starts no leg. A hand spawner passes the printed text to project
    # spawn, so a hand-spawned leg receives the same brief shape as a looped leg.
    # The checks hold the counts of the spawn log, the scope log, and the tea
    # comment log against the state before the command, and one spawn at the end
    # of the section proves the parity with the looped prompt of the same issue
    clear_spool()
    write_scenario(
        {
            "issues_list": [],
            "issues": {
                "86": {
                    "index": 86,
                    "title": "Print the prompt",
                    "body": ready_body(),
                    "comments": [
                        {"id": 21, "author": "jracon", "body": "hand spawn this"}
                    ],
                }
            },
            "pulls_list": [],
            "pulls": {
                "410": {
                    "index": 410,
                    "head": {"ref": "ai/issue-86"},
                    "body": "Closes #86",
                    "comments": [
                        {"id": 22, "author": "jracon", "body": "a pull request comment"}
                    ],
                },
            },
            "review_comments": {
                "410": [{"id": 23, "author": "jracon", "body": "a review comment"}]
            },
        }
    )
    spawns_before = len(spawns())
    scopes_before = len(scope_calls())
    comments_before = len(
        [call for call in tea_calls() if call[:2] == ["comments", "add"]]
    )

    code, printed, err = run_prompt("worker", "86")
    check(
        "the prompt command prints the worker prompt with the payload at its end",
        code == 0
        and "Work issue 86" in printed
        and "branch ai/issue-86" in printed
        and "Entity payload, read at 2" in printed
        and "Print the prompt" in printed
        and "hand spawn this" in printed
        and "first entity read of this leg" in printed
        and printed.endswith("End of the entity payload.\n"),
    )

    # issue 767: the prompt names the repository and the clone that its reads
    # targeted, so a hand run that names no instance stays visible. The name
    # goes to stderr alone, so stdout keeps the brief, and the parity of the
    # hand brief and the looped brief holds
    check(
        "the prompt command names the repository and the clone that it read",
        err == prompt_naming_line(),
    )

    code, prompt, _ = run_prompt("nudge", "410")
    check(
        "the prompt command prints the nudge prompt of the head branch",
        code == 0
        and "branch ai/issue-86" in prompt
        and "pull request 410" in prompt
        and "do not open a second one" in prompt
        and "a pull request comment" in prompt
        and "Print the prompt" in prompt,
    )

    code, prompt, _ = run_prompt("reviewer", "410")
    check(
        "the prompt command prints the reviewer prompt on the review branch",
        code == 0
        and "branch ai/review-410" in prompt
        and "Review pull request 410" in prompt
        and "a review comment" in prompt
        and "a pull request comment" in prompt
        and "Print the prompt" in prompt,
    )
    check(
        "the reviewer prompt pulls only when the worktree is behind",
        "git pull --ff-only only when" in prompt,
    )

    code, prompt, _ = run_prompt("research", "86")
    check(
        "the prompt command prints the research prompt on the research branch",
        code == 0
        and "research leg of the factory loop on branch ai/research-86" in prompt
        and "Work issue 86" in prompt
        and "Post one record comment on the issue" in prompt
        and "Entity payload, read at 2" in prompt
        and "hand spawn this" in prompt
        and "first entity read of this leg" in prompt,
    )

    code, prompt, _ = run_prompt("research-review", "86")
    check(
        "the prompt command prints the adversarial review prompt on the research branch",
        code == 0
        and "adversarial review leg of the factory loop on branch ai/research-86"
        in prompt
        and "Work issue 86" in prompt
        and "Post one verdict comment on the issue" in prompt
        and "Entity payload, read at 2" in prompt
        and "hand spawn this" in prompt
        and "first entity read of this leg" in prompt,
    )

    check(
        "the prompt command starts no leg and comments on nothing",
        len(spawns()) == spawns_before
        and len(scope_calls()) == scopes_before
        and len([call for call in tea_calls() if call[:2] == ["comments", "add"]])
        == comments_before
        and len(events()) == 0,
    )

    code, prompt, err = run_prompt("chef", "86")
    check(
        "a role the program does not know prints the usage and exits 2",
        code == 2
        and prompt == ""
        and "serve|run|poll" in err
        and "prompt worker <issue>" in err
        and "research|research-review <issue>" in err,
    )
    code, prompt, err = run_prompt("worker", "abc")
    check(
        "an entity that is no number prints the usage and exits 2",
        code == 2 and prompt == "" and "nudge|reviewer" in err,
    )

    code, prompt, _ = run_prompt("nudge", "499")
    check(
        "a pull request read that fails fails the prompt command",
        code == 1 and prompt == "",
    )

    code, prompt, _ = run_prompt("worker", "499")
    check(
        "a failed payload fetch prints the cut prompt, the fallback of the looped path",
        code == 0
        and "carries no entity payload" in prompt
        and "the fetch at spawn time failed or its answer held no JSON" in prompt
        and "tea issues 499 --comments" in prompt,
    )

    # the parity claim of the issue: the printed prompt of a worker leg equals the
    # prompt of a looped leg on the same issue, beside the read time of the
    # payload, which the two reads stamp on their own
    loop_comment(86, "spawn the same brief", delivery="prnt-1")
    spool_mod.sweep()
    check(
        "the printed worker prompt equals the spawned prompt beside the read time",
        spawns()[-1]["argv"][2] == "ai/issue-86"
        and no_stamp(spawns()[-1]["argv"][-1]) == no_stamp(printed),
    )


prompt_command_rows()

# issue #764: a brief that holds a backtick cannot ride the command line of
# the spawning shell, so the prompt command writes the same brief to a file
# and names the spawn flag that takes the file


def prompt_file_rows() -> None:
    """The rows of the file delivery of the hand brief, one subroutine of the
    flat harness: these rows pushed the module-level codeflow graph of this
    file past the complexity budget of basedpyright, and a function holds its
    own budget, the shape of chained_starts_rows.
    """
    code, plain, _ = run_prompt("worker", "86")
    brief_file = str(root / "hand" / ".scratch" / "brief-86.md")
    code, printed, err = run_prompt("worker", "86", "--file", brief_file)
    written = Path(brief_file).read_text(encoding="utf-8") if code == 0 else ""
    check(
        "the prompt command writes the brief to the named file and names the spawn flag",
        code == 0
        and err == prompt_naming_line()
        and printed
        == f"wrote the brief to {brief_file}\npass --prompt-file {brief_file} to project spawn\n"
        and no_stamp(written) == no_stamp(plain)
        and written.endswith("End of the entity payload.\n"),
    )
    code, windowed_text, _ = run_prompt("worker", "86", "watch")
    code, printed, err = run_prompt("worker", "86", "watch", "--file", brief_file)
    check(
        "the watch word and a file write the windowed brief into the file",
        code == 0
        and err == prompt_naming_line()
        and no_stamp(Path(brief_file).read_text(encoding="utf-8"))
        == no_stamp(windowed_text),
    )
    code, prompt, err = run_prompt("worker", "86", "--file")
    check(
        "a --file without a value prints the usage and exits 2",
        code == 2 and prompt == "" and "[--file <path>]" in err,
    )
    code, prompt, err = run_prompt("worker", "86", "--file", brief_file, "watch")
    check(
        "the file pair before the watch word prints the usage and exits 2",
        code == 2 and prompt == "" and "[--file <path>]" in err,
    )
    code, prompt, err = run_prompt("reviewer", "410", "watch", "--file", brief_file)
    check(
        "the watch word of a non-worker role prints the usage and exits 2",
        code == 2 and prompt == "" and "prompt worker <issue>" in err,
    )


prompt_file_rows()


# ------------------------------------------------- the gates of the prompt


def prompt_gate_rows() -> None:
    """The rows of the gate sentences of the prompts."""
    # the gate sentences of the prompts follow the served repository (issue
    # 773): the prompts of the instance that serves this repository name the
    # gate commands of genixis, and the prompts of every other instance name
    # no gate command of genixis. The nix fmt run of the commit sentence
    # follows the clone of the instance (issue 900): the stub clone of the
    # harness holds a flake.nix, and the clone of the produced project holds
    # none, so the produced prompts carry no nix fmt words at all. The
    # constants of the module are read at import time,
    # so the harness loads the program a second time under the repository of a
    # produced project, with the same stubs and the same state directory: the
    # prompt entry point keeps the brief on stdout alone, and its stderr names
    # the repository and the clone that it read (issue 767)
    saved_repo = os.environ.get("DISPATCHER_REPO")
    saved_project = os.environ["DISPATCHER_PROJECT"]
    os.environ["DISPATCHER_REPO"] = "jracon/Minecraft_Recomposed"
    os.environ["DISPATCHER_PROJECT"] = "minecraft_recomposed"
    # the modules of the program sit in sys.modules after the first load, and
    # each reads its environment at import time, so the produced load drops
    # every module of this directory first and imports fresh copies under the
    # environment above. The loaded objects of the first pass keep their own
    # bindings, and this harness module itself stays in the map
    for module_name, module in list(sys.modules.items()):
        module_file = getattr(module, "__file__", None)
        if (
            module_file
            and Path(module_file).parent == Path(__file__).parent
            and module_name != __name__
        ):
            del sys.modules[module_name]
    produced_spec = importlib.util.spec_from_file_location(
        "dispatcher_produced_instance", Path(__file__).with_name("dispatcher.py")
    )
    assert produced_spec is not None and produced_spec.loader is not None
    produced = importlib.util.module_from_spec(produced_spec)
    produced_spec.loader.exec_module(produced)
    os.environ["DISPATCHER_PROJECT"] = saved_project
    if saved_repo is None:
        os.environ.pop("DISPATCHER_REPO", None)
    else:
        os.environ["DISPATCHER_REPO"] = saved_repo

    def run_produced_prompt(*args: str):
        """Run one prompt command of the produced-instance module, and return its code, stdout, and stderr."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = produced.main(["dispatcher.py", "prompt", *args])
        return code, out.getvalue(), err.getvalue()

    # the run clause of the commit sentence (issue 900), which rides only the
    # prompts of an instance whose clone holds a flake.nix
    fmt_clause = "run nix fmt before each commit"

    # the naming line of the produced instance names its own repository and
    # its own clone (issue 767), the values of the env pair above
    produced_naming = (
        "the reads of this prompt targeted the repository "
        "jracon/Minecraft_Recomposed "
        f"and the clone at {Path.home()}/projects/minecraft_recomposed/main\n"
    )
    code, produced_worker, err = run_produced_prompt("worker", "86")
    check(
        "the worker prompt of a produced project names no gate command of genixis",
        code == 0
        and err == produced_naming
        and "branch ai/issue-86" in produced_worker
        and "nix fmt -- --ci" not in produced_worker
        and "nix flake check" not in produced_worker
        and "forge-hook-test.py" not in produced_worker,
    )
    check(
        "the worker prompt of a flakeless produced project carries no nix fmt words",
        "nix fmt" not in produced_worker,
    )
    code, produced_nudge, _ = run_produced_prompt("nudge", "410")
    check(
        "the nudge prompt of a flakeless produced project carries no nix fmt words too",
        code == 0
        and "nix fmt" not in produced_nudge
        and "nix fmt -- --ci" not in produced_nudge,
    )
    # the produced clone gains the flake marker (issue 900): the same produced
    # module then carries the run clause, because the probe reads the clone at
    # every prompt build
    produced_clone = home / "projects" / "minecraft_recomposed" / "main"
    produced_clone.mkdir(parents=True)
    (produced_clone / "flake.nix").write_text(
        "# the flake marker of the produced clone\n", encoding="utf-8"
    )
    code, produced_flake_worker, _ = run_produced_prompt("worker", "86")
    check(
        "the worker prompt of a produced flake project carries the nix fmt run",
        code == 0
        and fmt_clause in produced_flake_worker
        and "when the project is a Nix flake" not in produced_flake_worker,
    )
    code, produced_flake_nudge, _ = run_produced_prompt("nudge", "410")
    check(
        "the nudge prompt of a produced flake project carries the nix fmt run too",
        code == 0 and fmt_clause in produced_flake_nudge,
    )
    code, produced_reviewer, _ = run_produced_prompt("reviewer", "410")
    check(
        "the reviewer prompt of a produced project names no gate command of genixis",
        code == 0
        and "branch ai/review-410" in produced_reviewer
        and "nix fmt -- --ci" not in produced_reviewer
        and "nix flake check" not in produced_reviewer
        and "forge-hook-test.py" not in produced_reviewer,
    )
    check(
        "the reviewer prompt of a produced project points at the AGENTS.md of the project",
        "machine gate of this project" in produced_reviewer
        and "commands that the AGENTS.md of the project names" in produced_reviewer,
    )
    code, factory_worker, _ = run_prompt("worker", "86")
    check(
        "the worker prompt of this repository carries the nix fmt run with no condition",
        code == 0
        and fmt_clause in factory_worker
        and "Nix flake" not in factory_worker
        and "Conventional Commits" in factory_worker,
    )
    code, factory_reviewer, _ = run_prompt("reviewer", "410")
    check(
        "the reviewer prompt of this repository keeps the gate commands of this repository",
        code == 0
        and "nix fmt -- --ci" in factory_reviewer
        and "nix flake check --impure" in factory_reviewer
        and "python3 modules/programs/cli/claude/forge-hook-test.py"
        in factory_reviewer,
    )


prompt_gate_rows()


# ------------------------------------------------------ readiness gate


# the gate of the worker path (issue #356, L2): an issue whose brief answers
# no class, seeds a line with an empty answer, or holds a not-applicable
# without its answerer, is parked with one comment that names the classes and
# the blocked step, and no event is queued. A ready body queues the worker
# leg through the same path
def readiness_gate_rows() -> None:
    """The rows of the readiness gate of the worker path."""
    global scenario

    clear_spool()
    parks = len(park_comments())
    write_scenario(
        {
            "issues_list": [],
            "issues": {
                "110": {
                    "index": 110,
                    "body": "## Problem\nThe frobnicator is broken.\n",
                },
                "111": {
                    "index": 111,
                    "body": (
                        "Readiness A: the reference is main.\n"
                        "Readiness B: the gate of the repository is the oracle.\n"
                        "Readiness C: not applicable\n"
                        "Readiness D: no materials, decided by jracon\n"
                        "Readiness E: the build rules of the repository hold.\n"
                        "Readiness F: the factory skill holds the loop contract.\n"
                    ),
                },
                "112": {"index": 112, "body": ready_body()},
                # the body of issue 406 (issue #409): the empty C line sits in
                # front of the filled D line, and the seeded section of issue 114
                # holds six empty lines, the shape that the issue template seeds
                # and that the filing rule of the factory skill no longer writes
                # (issue 1016)
                "113": {
                    "index": 113,
                    "body": (
                        "Readiness A: the reference is main.\n"
                        "Readiness B: the gate of the repository is the oracle.\n"
                        "Readiness C:\n"
                        "Readiness D: no materials, decided by jracon\n"
                        "Readiness E: the build rules of the repository hold.\n"
                        "Readiness F: the factory skill holds the loop contract.\n"
                    ),
                },
                "114": {
                    "index": 114,
                    "body": (
                        "## Readiness\n"
                        "\n"
                        "Readiness A:\n"
                        "Readiness B:\n"
                        "Readiness C:\n"
                        "Readiness D:\n"
                        "Readiness E:\n"
                        "Readiness F:\n"
                    ),
                },
                # the C and F lines of the body of issue 563 (issue #566) hold
                # the word seeded as their whole answer: the second reading of
                # the filing rule, which the gate now reads as no answer
                "115": {
                    "index": 115,
                    "body": (
                        "Readiness A: the reference is main.\n"
                        "Readiness B: the gate of the repository is the oracle.\n"
                        "Readiness C: seeded\n"
                        "Readiness D: no materials, decided by jracon\n"
                        "Readiness E: the build rules of the repository hold.\n"
                        "Readiness F: seeded\n"
                    ),
                },
                # the C line of the body of issue 883 (issue #884): the answer
                # prose states its own lack, the gate counted it as an answer,
                # and a worker leg started on an issue whose brief held an
                # open class. The D line holds the not-applicable form with
                # its answerer, which keeps its answered state beside the new
                # rule
                "116": {
                    "index": 116,
                    "body": (
                        "Readiness A: the reference is main.\n"
                        "Readiness B: the gate of the repository is the oracle.\n"
                        "Readiness C: no answer yet: the owner has not ruled on the accepted switch behavior for a running leg\n"
                        "Readiness D: not applicable by jracon\n"
                        "Readiness E: the build rules of the repository hold.\n"
                        "Readiness F: the factory skill holds the loop contract.\n"
                    ),
                },
            },
            "pulls_list": [],
            "pulls": {},
        }
    )

    loop_comment(110, "work it", delivery="rdy-1")
    check(
        "an issue without readiness lines is parked and queues no leg",
        len(events()) == 0 and len(park_comments()) == parks + 1,
    )
    check(
        "the park comment names the missing classes, the blocked step, and the plain words",
        "110" in park_comments()[-1]
        and "A (reference and product)" in park_comments()[-1]
        and "F (loop contract)" in park_comments()[-1]
        and "Question" in park_comments()[-1]
        and "blocked step" in park_comments()[-1]
        and "The situation in plain words" in park_comments()[-1]
        and "One Readiness answer is one line" in park_comments()[-1]
        and "A not-applicable line is a Readiness answer" in park_comments()[-1],
    )

    loop_comment(111, "work it", delivery="rdy-2")
    check(
        "a not-applicable without an answerer parks the issue with the reason",
        len(events()) == 0
        and len(park_comments()) == parks + 2
        and "C (basis)" in park_comments()[-1]
        and "names no answerer" in park_comments()[-1],
    )

    loop_comment(112, "work it", delivery="rdy-3")
    spool = events()
    check(
        "a ready issue queues the worker leg",
        spool.get("rdy-3.json", {}).get("kind") == "worker"
        and spool["rdy-3.json"]["branch"] == "ai/issue-112",
    )

    # the line-stop rule of the pattern (issue #409): a match never reaches into
    # the line below, so an empty Readiness line counts as its own unanswered
    # class. The direct bodies repeat the scenario entries of issues 113 to 115,
    # so the checks bind to the pattern and the report also when the scenario
    # entry changes
    empty_line_body = (
        "Readiness A: the reference is main.\n"
        "Readiness B: the gate of the repository is the oracle.\n"
        "Readiness C:\n"
        "Readiness D: no materials, decided by jracon\n"
        "Readiness E: the build rules of the repository hold.\n"
        "Readiness F: the factory skill holds the loop contract.\n"
    )
    missing, anonymous = event_rules.readiness_report(empty_line_body)
    check(
        "an empty readiness line counts as its own unanswered class",
        missing == ["c"] and anonymous == [],
    )
    captured = {
        letter.lower(): value
        for letter, value in event_rules.READINESS_LINE.findall(empty_line_body)
    }
    check(
        "a filled readiness line captures no text of the line below",
        captured
        == {
            "a": "the reference is main.",
            "b": "the gate of the repository is the oracle.",
            "d": "no materials, decided by jracon",
            "e": "the build rules of the repository hold.",
            "f": "the factory skill holds the loop contract.",
        },
    )
    seeded_body = (
        "## Readiness\n"
        "\n"
        "Readiness A:\n"
        "Readiness B:\n"
        "Readiness C:\n"
        "Readiness D:\n"
        "Readiness E:\n"
        "Readiness F:\n"
    )
    missing, anonymous = event_rules.readiness_report(seeded_body)
    check(
        "a seeded section of six empty lines reports all six classes missing",
        missing == ["a", "b", "c", "d", "e", "f"] and anonymous == [],
    )
    check(
        "no class of a seeded section holds a value",
        event_rules.READINESS_LINE.findall(seeded_body) == [],
    )

    # the seeded word as the whole answer (issue #566): the body of issue 563
    # held two lines with the word alone, and the gate counted both classes as
    # answered. The word names the seeded empty line of the protocol, so its
    # line reads as no answer, beside the empty-line rule of issue #409, and
    # the gate still reads no other content of an answer
    seeded_word_body = (
        "Readiness A: the reference is main.\n"
        "Readiness B: the gate of the repository is the oracle.\n"
        "Readiness C: seeded\n"
        "Readiness D: no materials, decided by jracon\n"
        "Readiness E: the build rules of the repository hold.\n"
        "Readiness F: seeded\n"
    )
    missing, anonymous = event_rules.readiness_report(seeded_word_body)
    check(
        "a whole answer of the word seeded counts as its own unanswered class",
        missing == ["c", "f"] and anonymous == [],
    )
    missing, anonymous = event_rules.readiness_report(
        "Readiness C: seeded, the owner fills this class later\n"
    )
    check(
        "the word seeded inside a longer answer keeps the class answered",
        missing == ["a", "b", "d", "e", "f"] and anonymous == [],
    )

    # an answer that states its own lack (issue #884): the Readiness C line
    # of issue 883 held prose that starts with the words no answer, the gate
    # counted it as an answer, and a worker leg started on an open class.
    # The words at the start of the answer read as no answer, like the
    # seeded word of issue #566, and the words inside a longer answer keep
    # the class answered. The D line proves that the not-applicable form
    # with its answerer keeps its answered state beside the new rule
    no_answer_body = (
        "Readiness A: the reference is main.\n"
        "Readiness B: the gate of the repository is the oracle.\n"
        "Readiness C: no answer yet: the owner has not ruled\n"
        "Readiness D: not applicable by jracon\n"
        "Readiness E: the build rules of the repository hold.\n"
        "Readiness F: the factory skill holds the loop contract.\n"
    )
    missing, anonymous = event_rules.readiness_report(no_answer_body)
    check(
        "an answer that starts with the words no answer counts as its own unanswered class",
        missing == ["c"] and anonymous == [],
    )
    missing, anonymous = event_rules.readiness_report(
        "Readiness B: the oracle is the test file, which needs no answer key\n"
    )
    check(
        "the words no answer inside a longer answer keep the class answered",
        missing == ["a", "c", "d", "e", "f"] and anonymous == [],
    )

    parks = len(park_comments())
    loop_comment(113, "work it", delivery="rdy-5")
    check(
        "a park on an empty line names the empty class, not the line below",
        events().get("rdy-5.json") is None
        and len(park_comments()) == parks + 1
        and "113" in park_comments()[-1]
        and "C (basis)" in park_comments()[-1]
        and "D (materials)" not in park_comments()[-1],
    )

    # the wording of the finding of a missing class (issue #404): the seeded
    # empty line sits in the body, so the finding names the absent answer and
    # makes no claim of a missing Readiness line
    check(
        "the park comment of an empty seeded line asks for the answer, not the line",
        "no Readiness answer in the body of this issue" in park_comments()[-1]
        and "no Readiness line" not in park_comments()[-1],
    )

    loop_comment(114, "work it", delivery="rdy-6")
    check(
        "a park on a seeded section names all six classes",
        events().get("rdy-6.json") is None
        and len(park_comments()) == parks + 2
        and "114" in park_comments()[-1]
        and all(f"{letter.upper()} (" in park_comments()[-1] for letter in "abcdef"),
    )

    loop_comment(115, "work it", delivery="rdy-7")
    check(
        "a park on a seeded word names the class, like a park on an empty line",
        events().get("rdy-7.json") is None
        and len(park_comments()) == parks + 3
        and "115" in park_comments()[-1]
        and "C (basis)" in park_comments()[-1]
        and "F (loop contract)" in park_comments()[-1],
    )

    # the answer that states its own lack (issue #884) on the gate path: the
    # leg does not start, the park names the class that holds the prose, and
    # the not-applicable class with its answerer stays answered
    loop_comment(116, "work it", delivery="rdy-8")
    check(
        "a park on an answer that states its own lack names the class",
        events().get("rdy-8.json") is None
        and len(park_comments()) == parks + 4
        and "116" in park_comments()[-1]
        and "C (basis)" in park_comments()[-1]
        and "D (materials)" not in park_comments()[-1],
    )

    # the Refs keyword of a composition flow records the link the same way as a
    # closing keyword (issue #356, L7): the forge closes the issue only on a
    # closing keyword, but links.json and the payload of the reviewer leg resolve
    # the number either way
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["pulls_list"] = [{"index": 120, "head": {"ref": "ai/issue-112"}}]
    scenario["pulls"]["120"] = {"head": {"ref": "ai/issue-112"}, "headSha": "eee555"}
    write_scenario(scenario)
    event_rules.handle_payload(
        "pull_request", pr_event("opened", 120, "ai/issue-112", "Refs #112"), "rdy-4"
    )
    spool = events()
    check(
        "a Refs keyword records the link for the payload of the reviewer leg",
        spool.get("rdy-4.json", {}).get("kind") == "reviewer"
        and spool["rdy-4.json"]["issue"] == 112
        and common.load_json(state / "links.json", {}).get("120") == 112,
    )


readiness_gate_rows()


# ----------------------------------- the status labels and the refinement leg


# The status family of issue 631 is the second human surface of the loop: a
# person sets a status label, the change is an edge, and the edge starts the
# leg that the status names. The rough status starts the refinement leg on
# any issue content, with no readiness check for that spawn; the ready status
# takes the command-comment path, whose gate parks an unready brief. A label
# change of the agent login starts no leg, and the report label and the
# human-only confirmation label trigger nothing. The webhook path derives the
# edges from the label state of the payload against labels.json, the poll
# path from the label state of its detail read, and both share one state, so
# they start the same legs from the same edges.
def gate_read(number):
    """The bare issues read that the readiness gate makes, distinct from the
    payload read that carries --comments.
    """
    return [
        call
        for call in tea_calls()
        if call[:2] == ["issues", str(number)] and "--comments" not in call
    ]


def status_label_rows() -> None:
    """The rows of the status labels and the refinement leg."""
    global scenario

    clear_spool()
    (state / "labels.json").unlink(missing_ok=True)
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["140"] = {"index": 140, "body": ready_body(), "comments": []}
    scenario["issues"]["141"] = {"index": 141, "body": "seeded brief", "comments": []}
    scenario["pulls_list"] = []
    scenario["pulls"] = {}
    write_scenario(scenario)
    spawns_before = len(spawns())

    event_rules.handle_payload(
        "issues", label_event(141, ["status/needs-spec"]), "lbl-1"
    )
    check(
        "a rough status edge of a person queues a refinement leg",
        queued_event("lbl-1").get("kind") == "refinement"
        and queued_event("lbl-1").get("branch") == "ai/issue-141"
        and queued_event("lbl-1").get("entity") == 141,
    )

    spool_mod.sweep()
    spawn_prompt = spawns()[-1]["argv"][-1]
    check(
        "the refinement leg spawns on any issue content with no readiness check",
        len(spawns()) == spawns_before + 1
        and spawns()[-1]["argv"][2] == "ai/issue-141"
        and "refine the brief" in spawn_prompt
        and "do not open a pull request" in spawn_prompt
        and gate_read(141) == [],
    )
    spawns_before = len(spawns())
    check(
        "the webhook records the label state of the delivered issue",
        label_state(141) == ["status/needs-spec"],
    )

    event_rules.handle_payload(
        "issues", label_event(141, ["status/needs-spec"], sender=AGENT), "lbl-2"
    )
    check(
        "a label change of the agent login starts no leg",
        events().get("lbl-2.json") is None and len(spawns()) == spawns_before,
    )

    event_rules.handle_payload(
        "issues", label_event(140, ["status/needs-review"]), "lbl-3"
    )
    event_rules.handle_payload("issues", label_event(140, ["status/verified"]), "lbl-4")
    check(
        "the report label and the confirmation label trigger nothing",
        events().get("lbl-3.json") is None
        and events().get("lbl-4.json") is None
        and len(spawns()) == spawns_before,
    )

    # the closed-entity feedback needs a fresh edge, so the person clears the
    # rough status first: the removal delivery of the closed entity records
    # the state and posts nothing
    event_rules.handle_payload(
        "issues",
        label_event(
            141, [], sender="jracon", action="label_cleared", state_name="closed"
        ),
        "lbl-5a",
    )
    event_rules.handle_payload(
        "issues", label_event(141, ["status/needs-spec"], state_name="closed"), "lbl-5"
    )
    closed_bodies = [
        body for body in park_comments() if "is closed" in body and "141" in body
    ]
    check(
        "a start status set on a closed issue records its state, posts one cause "
        "comment, and starts nothing",
        events().get("lbl-5.json") is None
        and len(spawns()) == spawns_before
        and label_state(141) == ["status/needs-spec"]
        and len(closed_bodies) == 1
        and event_rules.ROUGH_LABEL in closed_bodies[0],
    )

    event_rules.handle_payload(
        "issues", label_event(141, ["status/needs-spec", "kind/bug"]), "lbl-6"
    )
    check(
        "a label change that adds no new status edge starts nothing",
        events().get("lbl-6.json") is None and len(spawns()) == spawns_before,
    )

    parks = len(park_comments())
    event_rules.handle_payload(
        "issues", label_event(140, ["status/agent-ready"]), "lbl-7"
    )
    spool = events()
    check(
        "a ready status edge of a person queues the worker leg of a ready brief",
        spool.get("lbl-7.json", {}).get("kind") == "worker"
        and spool["lbl-7.json"]["branch"] == "ai/issue-140",
    )
    spool_mod.sweep()
    worker_prompt_text = spawns()[-1]["argv"][-1]
    check(
        "the worker prompt names the report label write of the status family",
        len(spawns()) == spawns_before + 1
        and spawns()[-1]["argv"][2] == "ai/issue-140"
        and "status/needs-review" in worker_prompt_text
        and "--add-labels status/needs-review" in worker_prompt_text
        and gate_read(140) != [],
    )
    spawns_before = len(spawns())

    event_rules.handle_payload(
        "issues", label_event(141, ["status/agent-ready"]), "lbl-8"
    )
    check(
        "a ready status edge on an unready brief parks the issue and queues no leg",
        events().get("lbl-8.json") is None
        and len(park_comments()) == parks + 1
        and "141" in park_comments()[-1],
    )
    check(
        "the park sets the ask status and names the ready re-set in its comment",
        any(
            call[:5]
            == ["issues", "edit", "141", "--add-labels", event_rules.INPUT_LABEL]
            for call in tea_calls()
        )
        and event_rules.INPUT_LABEL in park_comments()[-1]
        and event_rules.READY_LABEL in park_comments()[-1],
    )

    code, printed, err = run_prompt("refinement", "141")
    check(
        "the prompt command prints the refinement brief with the payload at its end",
        code == 0
        and err == prompt_naming_line()
        and "Work issue 141" in printed
        and "branch ai/issue-141" in printed
        and "refine the brief" in printed
        and "do not open a pull request" in printed
        and "When the report asks at least one question" in printed
        and "add-labels status/needs-input" in printed
        and "Entity payload, read at 2" in printed
        and printed.endswith("End of the entity payload.\n"),
    )

    # the same edges from the poll fallback, over the label state of the detail
    # read that the poll already makes. The webhook state of issue 141 stays
    # recorded, so the poll diff spends no second edge for it. The legs of the
    # webhook rows hold the slots of their branches, and the agent comment is the
    # release, so both edges of the poll can spawn
    inflight_mod.release_entity(140)
    inflight_mod.release_entity(141)
    clear_spool()
    (state / "poll-cursor.json").unlink(missing_ok=True)
    scenario["issues_list"] = [{"index": 140}, {"index": 141}, {"index": 144}]
    scenario["issues"]["140"]["labels"] = [{"name": "kind/bug"}]
    scenario["issues"]["141"]["labels"] = [{"name": "status/needs-spec"}]
    scenario["issues"]["144"] = {"index": 144, "body": "seeded brief", "comments": []}
    write_scenario(scenario)
    spawns_before = len(spawns())
    fallback.poll()
    check(
        "the first poll records the label baseline of each issue and queues nothing",
        poll_label_event(140) == {}
        and poll_label_event(141) == {}
        and label_state(140) == ["kind/bug"]
        and label_state(141) == ["status/needs-spec"]
        and label_state(144) == []
        and len(spawns()) == spawns_before,
    )

    scenario["issues"]["140"]["labels"] = [
        {"name": "kind/bug"},
        {"name": "status/agent-ready"},
    ]
    scenario["issues"]["144"]["labels"] = [{"name": "status/needs-spec"}]
    write_scenario(scenario)
    # the poll sweeps at its end, so one edge of this pass may already have
    # spawned when the check reads the spool: the event record of a queued leg
    # sits in events/ or in processed/ alike
    fallback.poll()
    check(
        "the poll reaches the same edges as the webhook path",
        poll_label_event(140).get("kind") == "worker"
        and poll_label_event(144).get("kind") == "refinement"
        and poll_label_event(141) == {},
    )
    spool_mod.sweep()
    spool_mod.sweep()
    check(
        "the poll sweeps the legs of both edges",
        len(spawns()) == spawns_before + 2
        and {spawns()[-2]["argv"][2], spawns()[-1]["argv"][2]}
        == {"ai/issue-140", "ai/issue-144"},
    )
    spawns_before = len(spawns())

    # the label state of the issues that left the open listing prunes, so a
    # re-opened issue takes the baseline of the poll again
    scenario["issues_list"] = [{"index": 140}]
    write_scenario(scenario)
    fallback.poll()
    check(
        "the poll prunes the label state of the issues that left the listing",
        common.load_json(state / "labels.json", {}).keys() == {"140"}
        and len(spawns()) == spawns_before,
    )

    # the webhook rule keys on the payload shape, not the event header, the
    # pattern of machine decision 17: no delivery of this forge was readable
    # while the rule was written
    event_rules.handle_payload(
        "issue_label", label_event(145, ["status/needs-spec"]), "lbl-9"
    )
    check(
        "a label delivery keys on the payload shape, not the event header",
        queued_event("lbl-9").get("kind") == "refinement",
    )

    # the ask status of the family (machine decision 35): the fifth member names
    # the wait for a human answer, the refinement leg and the park write it, a
    # person sets it by hand, and it starts nothing on both paths. The prune
    # poll above emptied the label state of issue 141, so the first delivery
    # here takes the trusted path of the webhook
    event_rules.handle_payload(
        "issues", label_event(141, ["status/needs-input"]), "lbl-10"
    )
    check(
        "the ask status of a person starts no leg and records its state",
        events().get("lbl-10.json") is None
        and len(spawns()) == spawns_before
        and label_state(141) == ["status/needs-input"],
    )

    # the re-set protocol: the ask status replaced the rough status through the
    # exclusivity of the scope, so the re-set of the rough status is one add,
    # and the diff against the recorded state fires the refinement continuation
    event_rules.handle_payload(
        "issues", label_event(141, ["status/needs-spec"]), "lbl-11"
    )
    check(
        "the re-set of the rough status after an ask fires the refinement continuation",
        queued_event("lbl-11").get("kind") == "refinement",
    )

    # the answer edge of the ask status (machine decision 36): the prose of a
    # person on an issue that holds the ask status is the answer that the status
    # names, and it starts the refinement continuation with no command and no
    # re-set. The re-set row above left its event in the spool, so one sweep
    # consumes it, and the cleanup release frees the slot of its branch
    spool_mod.sweep()
    inflight_mod.release_entity(141)
    spawns_before = len(spawns())
    event_rules.handle_payload(
        "issue_comment",
        comment_event(
            141,
            "the oracle is the harness of the dispatcher",
            labels=[{"name": event_rules.INPUT_LABEL}],
        ),
        "lbl-12",
    )
    answer12 = queued_event("lbl-12")
    check(
        "a plain answer on an ask-status issue queues the refinement continuation",
        answer12.get("kind") == "refinement"
        and answer12.get("branch") == "ai/issue-141"
        and answer12.get("cause", "").startswith("A person answered on issue 141"),
    )
    spool_mod.sweep()
    continuation_prompt = spawns()[-1]["argv"][-1]
    check(
        "the continuation prompt names the fold of the answers and the clear of the ask status",
        len(spawns()) == spawns_before + 1
        and spawns()[-1]["argv"][2] == "ai/issue-141"
        and "apply the answers of the thread" in continuation_prompt
        and "--remove-labels status/needs-input" in continuation_prompt
        and "writes the ready status itself" in continuation_prompt
        and "starts one research leg on this issue" in continuation_prompt,
    )

    # the same edge from the poll fallback: the detail read carries the ask
    # status, and a new plain comment of a person queues the continuation. The
    # sweep inside the poll may spawn an older event first, so the check reads
    # the event record of the spool and of the processed records alike
    inflight_mod.release_entity(141)
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues_list"] = [{"index": 141}]
    scenario["issues"]["141"]["labels"] = [{"name": event_rules.INPUT_LABEL}]
    scenario["issues"]["141"]["comments"] = [
        {"id": 21, "author": "jracon", "body": "the answer of the person"}
    ]
    scenario["pulls_list"] = []
    scenario["pulls"] = {}
    write_scenario(scenario)
    fallback.poll()
    poll21 = queued_event("poll-21")
    check(
        "the poll reaches the answer edge of the ask status",
        poll21.get("kind") == "refinement"
        and poll21.get("branch") == "ai/issue-141"
        and poll21.get("cause", "").startswith("A person answered on issue 141"),
    )

    # the sweep inside the poll took the older event of the spool, so one more
    # sweep consumes the continuation of the poll row, and the cleanup release
    # frees the branch for the rows below
    spool_mod.sweep()
    inflight_mod.release_entity(141)

    # a plain comment on an issue that holds no ask status starts nothing, and
    # an issue that holds the needs-owner mark beside the ask status routes
    # through the stop, because a stopped thread resumes through the bound reset
    # of that rule. The body of 141 turns ready, so the held path queues its
    # worker leg
    scenario["issues"]["141"]["body"] = ready_body()
    scenario["issues"]["141"]["labels"] = []
    scenario["issues"]["141"]["comments"] = []
    write_scenario(scenario)
    event_rules.handle_payload(
        "issue_comment", comment_event(141, "plain prose with no ask status"), "lbl-13"
    )
    check(
        "a plain comment on an issue that holds no ask status starts nothing",
        events().get("lbl-13.json") is None and processed("lbl-13") is None,
    )
    event_rules.handle_payload(
        "issue_comment",
        comment_event(
            141,
            "the answer, and the loop had stopped this thread",
            labels=[{"name": event_rules.INPUT_LABEL}, {"name": "needs-owner"}],
        ),
        "lbl-14",
    )
    check(
        "an issue that holds the needs-owner mark beside the ask status routes through the stop",
        queued_event("lbl-14").get("kind") == "worker"
        and queued_event("lbl-14").get("branch") == "ai/issue-141"
        and queued_event("lbl-14").get("reason")
        == "plain comment on a needs-owner issue",
    )


status_label_rows()


# --------------------------------------------- the chained starts of stage 2
# (issue 631): the human-approved action list of the owner rules the
# agent-authored transitions that start legs inside the breed bound. The
# cleared ask status of the refinement continuation is the edge of the final
# brief: the dispatcher writes the ready status itself, starts the research
# leg beside the gated worker leg, and counts the fired transition once. The
# research record comment carries the research mark, frees the research
# entries of its entity alone, and starts one adversarial review; the marked
# verdict of the review frees its own entry and chains nothing


def chained_starts_rows() -> None:
    """The rows of the ruled agent transitions, one subroutine of the flat
    harness: the module-level codeflow graph of this file passed the
    complexity budget of basedpyright with these rows at the top level, and
    a function holds its own budget, so the file keeps its flat style and
    the rows keep their order. A later section that grows the file past the
    budget takes the same shape.
    """
    global scenario, spawns_before

    scenario["issues"]["146"] = {"index": 146, "body": ready_body(), "comments": []}
    write_scenario(scenario)
    clear_spool()
    spawns_before = len(spawns())
    event_rules.handle_payload(
        "issues", label_event(146, ["status/needs-input"]), "brd-1"
    )
    check(
        "the ask status of the recorded state arms the clear of stage 2",
        label_state(146) == ["status/needs-input"] and len(events()) == 0,
    )

    event_rules.handle_payload(
        "issues", label_event(146, [], sender=AGENT, action="label_cleared"), "brd-2"
    )
    check(
        "the cleared ask status of the agent starts the ruled chain inside the bound",
        (
            queued_event("brd-2").get("kind"),
            queued_event("brd-2").get("branch"),
            queued_event("brd-2-research").get("kind"),
            queued_event("brd-2-research").get("branch"),
            queued_event("brd-2-research")
            .get("cause", "")
            .startswith("The refinement of issue 146 reported its brief final"),
            event_rules.breedgate().get("146", {}).get("starts"),
        )
        == ("worker", "ai/issue-146", "research", "ai/research-146", True, 1),
    )
    check(
        "the dispatcher writes the ready status and records it for the poll diff",
        [
            call
            for call in tea_calls()
            if call[:4] == ["issues", "edit", "146", "--add-labels"]
            and event_rules.READY_LABEL in call
        ]
        != []
        and label_state(146) == [event_rules.READY_LABEL],
    )

    event_rules.handle_payload(
        "issues", label_event(146, [event_rules.READY_LABEL], sender=AGENT), "brd-3"
    )
    check(
        "the ready label that the dispatcher wrote starts nothing when it arrives",
        events().get("brd-3.json") is None
        and processed("brd-3") is None
        and event_rules.breedgate().get("146", {}).get("starts") == 1,
    )

    spool_mod.sweep()
    research_spawn = spawns()[-1]
    research_prompt_text = research_spawn["argv"][-1]
    check(
        "the research leg spawns on the research branch with the record prompt",
        (
            research_spawn["argv"][2],
            "Outline the implementation and its feasibility" in research_prompt_text,
            "add-labels wake" in research_prompt_text,
            "adversarial review" in research_prompt_text,
            "--resume" in research_spawn["argv"],
            "--verified-trunk" in research_spawn["argv"],
            inflight_mod.inflight().get("ai/research-146", {}).get("kind"),
        )
        == (
            "ai/research-146",
            True,
            True,
            True,
            False,
            True,
            "research",
        ),
    )

    spool_mod.sweep()
    worker_prompt_text = spawns()[-1]["argv"][-1]
    check(
        "the worker leg of the chain spawns with the park write of the ask status",
        spawns()[-1]["argv"][2] == "ai/issue-146"
        and gate_read(146) != []
        and f"--add-labels {event_rules.INPUT_LABEL}" in worker_prompt_text
        and "park comment" in worker_prompt_text,
    )

    # the research wake label (issue 631, stage 2, the label shape of issue
    # 1042, landing 2): the record comment is a plain comment, and the wake
    # label on the issue frees the research entry alone and starts the
    # review inside the breed bound
    event_rules.handle_payload(
        "issues",
        label_event(146, [wake_mod.WAKE_LABEL], sender=AGENT),
        "brd-4",
    )
    check(
        "the research wake label frees the research entry alone and queues the review",
        (
            queued_event("brd-4-review").get("kind"),
            queued_event("brd-4-review").get("branch"),
            queued_event("brd-4-review")
            .get("cause", "")
            .startswith(
                "The research record of issue 146 started this adversarial review"
            ),
            "ai/research-146" in inflight_mod.inflight(),
            "ai/issue-146" in inflight_mod.inflight(),
            event_rules.breedgate().get("146", {}).get("starts"),
            [
                "issues",
                "edit",
                "146",
                "--remove-labels",
                wake_mod.WAKE_LABEL,
                "--repo",
                REPO,
            ]
            in tea_calls(),
        )
        == ("research-review", "ai/research-146", True, False, True, 2, True),
    )

    spool_mod.sweep()
    review_prompt_text = spawns()[-1]["argv"][-1]
    check(
        "the adversarial review spawns with the attack duty and no wake of its own",
        (
            spawns()[-1]["argv"][2],
            "Attack each approach" in review_prompt_text,
            "set no wake label" in review_prompt_text,
            "--resume" in spawns()[-1]["argv"],
            inflight_mod.inflight().get("ai/research-146", {}).get("kind"),
        )
        == ("ai/research-146", True, True, False, "research-review"),
    )

    # the verdict of the review is a plain comment: it frees no entry, and
    # the dead-session walk of the sweep frees the review entry when its
    # session ends
    event_rules.handle_payload(
        "issue_comment",
        comment_event(146, "the verdict of the review", sender=AGENT),
        "brd-5",
    )
    inflight_mod.release_entity(146, kinds=("research",))
    check(
        "the plain verdict of the review frees no entry and chains nothing",
        events().get("brd-5-review.json") is None
        and processed("brd-5-review") is None
        and "ai/research-146" not in inflight_mod.inflight()
        and event_rules.breedgate().get("146", {}).get("starts") == 2,
    )

    # the parallel legs of one entity: the closing comment of the worker is
    # a plain comment that frees nothing, and the wake label on an entity
    # that holds a live research entry is the research end (the ruling of
    # the windowed run): it frees the research entries alone and starts the
    # adversarial review, while the worker leg of the same issue keeps its
    # slot mid-run
    scenario["issues"]["147"] = {"index": 147, "body": ready_body(), "comments": []}
    scenario["issues"]["147"]["labels"] = [{"name": event_rules.INPUT_LABEL}]
    write_scenario(scenario)
    event_rules.handle_payload(
        "issues", label_event(147, ["status/needs-input"]), "brd-6"
    )
    event_rules.handle_payload(
        "issues", label_event(147, [], sender=AGENT, action="label_cleared"), "brd-7"
    )
    spool_mod.sweep()
    spool_mod.sweep()
    check(
        "the transition of a second issue runs research and worker in parallel",
        "ai/research-147" in inflight_mod.inflight()
        and "ai/issue-147" in inflight_mod.inflight(),
    )
    event_rules.handle_payload(
        "issue_comment",
        comment_event(147, "the closing comment of the worker leg", sender=AGENT),
        "brd-8",
    )
    check(
        "a plain closing comment of the worker frees no entry",
        "ai/issue-147" in inflight_mod.inflight()
        and "ai/research-147" in inflight_mod.inflight(),
    )
    wake_end(147, "brd-8l")
    check(
        "the wake label of an entity with a live research entry frees the research entries alone",
        "ai/issue-147" in inflight_mod.inflight()
        and "ai/research-147" not in inflight_mod.inflight()
        and queued_event("brd-8l-review").get("kind") == "research-review",
    )
    spool_mod.sweep()
    inflight_mod.release_entity(147)

    # the bound of the chained starts, the wake bound as the template: a
    # transition past the limit escalates once, names the owner, sets
    # needs-owner, and starts no leg. A human comment resets the bound, and
    # the next clear of the ask status fires its chain on the fresh count
    scenario["issues"]["148"] = {"index": 148, "body": ready_body(), "comments": []}
    write_scenario(scenario)
    event_rules.handle_payload(
        "issues", label_event(148, ["status/needs-input"]), "brd-9"
    )
    common.store_json(state / "breedgate.json", {"148": {"starts": 2}})
    comments_before = len(park_comments())
    event_rules.handle_payload(
        "issues", label_event(148, [], sender=AGENT, action="label_cleared"), "brd-10"
    )
    check(
        "a chained start past the bound comments, names the owner, sets needs-owner, and starts no leg",
        (
            events().get("brd-10.json"),
            events().get("brd-10-research.json"),
            len(park_comments()),
            "148" in park_comments()[-1],
            "bound" in park_comments()[-1],
            "jracon" in park_comments()[-1],
            [
                call
                for call in tea_calls()
                if call[:4] == ["issues", "edit", "148", "--add-labels"]
                and event_rules.NEEDS_OWNER_LABEL in call
            ]
            != [],
            label_state(148),
            event_rules.breedgate().get("148", {}).get("escalated"),
        )
        == (None, None, comments_before + 1, True, True, True, True, [], True),
    )
    check(
        "the breed bound escalation names the plain comment of a stopped thread",
        "plain comment" in park_comments()[-1] and "needs-owner" in park_comments()[-1],
    )
    event_rules.handle_payload(
        "issue_comment",
        comment_event(
            148,
            "the answer of the person",
            labels=[{"name": event_rules.NEEDS_OWNER_LABEL}],
        ),
        "brd-11",
    )
    check(
        "a human comment resets the breed bound and removes the label",
        event_rules.breedgate().get("148") is None
        and [
            call
            for call in tea_calls()
            if call[:4] == ["issues", "edit", "148", "--remove-labels"]
            and event_rules.NEEDS_OWNER_LABEL in call
        ]
        != [],
    )
    event_rules.handle_payload(
        "issues", label_event(148, ["status/needs-input"]), "brd-12"
    )
    event_rules.handle_payload(
        "issues", label_event(148, [], sender=AGENT, action="label_cleared"), "brd-13"
    )
    check(
        "the clear after the reset fires its chain on the fresh count",
        queued_event("brd-13").get("kind") == "worker"
        and queued_event("brd-13-research").get("kind") == "research"
        and event_rules.breedgate().get("148", {}).get("starts") == 1,
    )

    # a person-set edge resets the bounds of its entity (the design default
    # that the owner let stand) and a re-set that adds a status routes its
    # edge alone: the ask clear that rides the exclusivity of the re-set
    # fires no chain
    scenario["issues"]["149"] = {"index": 149, "body": ready_body(), "comments": []}
    write_scenario(scenario)
    event_rules.handle_payload(
        "issues", label_event(149, ["status/needs-input"]), "brd-14"
    )
    common.store_json(state / "breedgate.json", {"149": {"starts": 2}})
    common.store_json(
        state / "wakegate.json", {"149-149": {"wakes": 2, "escalated": True}}
    )
    event_rules.handle_payload(
        "issues", label_event(149, [event_rules.READY_LABEL]), "brd-15"
    )
    check(
        "a person-set edge resets the bounds of its entity and routes its edge alone",
        (
            queued_event("brd-15").get("kind"),
            events().get("brd-15-research.json"),
            processed("brd-15-research"),
            event_rules.breedgate().get("149"),
            wake_mod.wakegate().get("149-149"),
            label_state(149),
        )
        == ("worker", None, None, None, None, [event_rules.READY_LABEL]),
    )

    # the author rule of the dispatcher login (issue 1051): a delivery whose
    # author is the dispatcher login starts no leg, on the label path and on
    # the comment path, while the same delivery of a person starts one
    scenario["issues"]["151"] = {"index": 151, "body": ready_body(), "comments": []}
    scenario["issues"]["152"] = {"index": 152, "body": ready_body(), "comments": []}
    write_scenario(scenario)
    event_rules.handle_payload(
        "issues",
        label_event(151, [event_rules.READY_LABEL], sender=DISPATCHER),
        "dsp-1",
    )
    event_rules.handle_payload(
        "issues", label_event(152, [event_rules.READY_LABEL]), "dsp-2"
    )
    check(
        "a ready label whose author is the dispatcher login starts no leg",
        queued_event("dsp-1") == {} and queued_event("dsp-2").get("kind") == "worker",
    )
    asked = [{"name": event_rules.INPUT_LABEL}]
    event_rules.handle_payload(
        "issue_comment",
        comment_event(151, "a record", sender=DISPATCHER, labels=asked),
        "dsp-3",
    )
    event_rules.handle_payload(
        "issue_comment",
        comment_event(152, "an answer", labels=asked),
        "dsp-4",
    )
    check(
        "a comment whose author is the dispatcher login starts no leg",
        queued_event("dsp-3") == {} and queued_event("dsp-4") != {},
    )
    check(
        "the wake comment slice drops a comment of the dispatcher login",
        [
            comment["id"]
            for comment in spawning.wake_comments(
                {
                    "comments": [
                        {"id": 1, "author": DISPATCHER, "body": "the record"},
                        {"id": 2, "author": AGENT, "body": "the record"},
                        {"id": 3, "author": "jracon", "body": "the message"},
                    ]
                },
                0,
            )
        ]
        == [3],
    )
    setattr(common, "TEA_WRITE_LOGIN", DISPATCHER)
    try:
        write_calls = delivery_calls(
            lambda: (
                event_rules.post_comment(151, "a record"),
                event_rules.label_write(151, "--add-labels", "status/needs-review"),
            )
        )
    finally:
        setattr(common, "TEA_WRITE_LOGIN", "")
    check(
        "the comment and label writes of the dispatcher carry its tea login",
        len(write_calls) == 2
        and all(call[-2:] == ["--login", DISPATCHER] for call in write_calls),
    )

    # the same clear from the poll fallback: the detail read carries the
    # label state, the diff sees the ask status gone with no new edge, and
    # the transition fires with the same two events as the webhook path. The
    # tea write of the dispatcher applies to the scenario entry, and the
    # recorded state keeps the poll of the next pass from reading a ready
    # edge
    scenario["issues_list"] = [{"index": 150}]
    scenario["issues"]["150"] = {"index": 150, "body": ready_body(), "comments": []}
    scenario["issues"]["150"]["labels"] = [{"name": event_rules.INPUT_LABEL}]
    write_scenario(scenario)
    clear_spool()
    fallback.poll()
    check(
        "the first poll of an ask-status issue records its baseline",
        poll_label_event(150) == {} and poll_label_event(150, "-research") == {},
    )
    scenario["issues"]["150"]["labels"] = []
    write_scenario(scenario)
    fallback.poll()
    check(
        "the poll fires the ruled chain of the cleared ask status",
        (
            poll_label_event(150).get("kind"),
            poll_label_event(150).get("branch"),
            poll_label_event(150, "-research").get("kind"),
            poll_label_event(150, "-research").get("branch"),
            label_state(150),
            event_rules.breedgate().get("150", {}).get("starts"),
        )
        == (
            "worker",
            "ai/issue-150",
            "research",
            "ai/research-150",
            [event_rules.READY_LABEL],
            1,
        ),
    )
    scenario["issues"]["150"]["labels"] = [{"name": event_rules.READY_LABEL}]
    write_scenario(scenario)
    clear_spool()

    def poll_label_count(number):
        return len(
            [name for name in events() if name.startswith(f"poll-label-{number}-")]
        ) + len(
            [
                path.name
                for path in (state / "processed").iterdir()
                if path.name.startswith(f"poll-label-{number}-")
            ]
        )

    poll_events_before = poll_label_count(150)
    fallback.poll()
    check(
        "the poll reads no edge in the ready label that the dispatcher wrote",
        poll_label_count(150) == poll_events_before
        and event_rules.breedgate().get("150", {}).get("starts") == 1,
    )


chained_starts_rows()


# ---------------------------------------------------- the windowed route


def windowed_route_rows() -> None:
    """The rows of the windowed route of the watched mode label."""
    global scenario

    # the watched mode label of the start (issue #470, option C; the label
    # shape is issue 1042, landing 2): a person sets the mode beside the
    # ready status, and the start of the issue spawns a windowed leg. The
    # harness gates each edit of a settings file above the allow rules, and
    # a plain leg gets a denial for the edit, so the spawn of the start
    # waits at each prompt and the owner answers them in the view window.
    # The prompt of the start also rules the park (issue #505): the leg asks
    # its park question in the session, posts no park comment while it
    # waits, and falls back to the park comment when the session ends with
    # no answer. The spawn keeps every headless property: the envelope, the
    # session id, and the markers that keep the forge hook strict. A start
    # without the mode label stays a plain leg
    clear_spool()
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["130"] = {"index": 130, "body": ready_body(), "comments": []}
    scenario["issues"]["131"] = {"index": 131, "body": ready_body(), "comments": []}
    scenario["pulls_list"] = []
    scenario["pulls"] = {}
    write_scenario(scenario)

    loop_comment(130, "the allowlist entry of the gate", delivery="win-1", watched=True)
    spool = events()
    check(
        "a ready edge beside the watched mode queues a windowed worker leg",
        spool.get("win-1.json", {}).get("kind") == "worker"
        and spool["win-1.json"]["branch"] == "ai/issue-130"
        and spool["win-1.json"].get("windowed") is True,
    )
    spool_mod.sweep()
    spawned = spawns()[-1]
    check(
        "the windowed worker keeps the headless shape and waits at its prompts",
        spawned["argv"][2] == "ai/issue-130"
        and "--headless" in spawned["argv"]
        and spawned["argv"][spawned["argv"].index("--permission-mode") + 1] == "default"
        and "wait for the answer of the person" in spawned["argv"][-1]
        and "comment on the issue that you are blocked" in spawned["argv"][-1],
    )
    check(
        "the windowed worker asks its park question in the session",
        "ask your question in this session" in spawned["argv"][-1]
        and "Post no park comment on the issue while you wait" in spawned["argv"][-1]
        and "The typed answer continues this leg on the same branch"
        in spawned["argv"][-1]
        and "The park comment holds the four parts of the park discipline"
        in spawned["argv"][-1]
        and "post the park comment on the issue" in spawned["argv"][-1],
    )

    # the interim comments of a windowed leg (issue #897): the provenance
    # post of an owner answer and the readiness answers are comments of the
    # agent login, and a comment of the agent login frees nothing (issue
    # 1042, landing 2), so the leg keeps its entry while it waits and posts.
    # The wake label of the windowed leg is its declared end: the consume
    # frees the entry and stops its session, and the plain worker wake names
    # no target, so one comment reports the wake without a target
    claude_before = len(claude_calls())
    event_rules.handle_payload(
        "issue_comment",
        comment_event(
            130, "Owner words of the windowed run, provenance post", sender=AGENT
        ),
        "win-1i",
    )
    check(
        "an interim comment of a windowed leg frees no entry",
        "ai/issue-130" in inflight_mod.inflight()
        and not [
            call for call in claude_calls()[claude_before:] if call[:1] == ["stop"]
        ],
    )
    wake_end(130, "win-1l")
    check(
        "the wake label of a windowed worker frees its entry and stops its session",
        "ai/issue-130" not in inflight_mod.inflight()
        and any(call[:2] == ["stop", "sid-ai/issue-130"] for call in claude_calls())
        and any("woke nothing" in body and "130" in body for body in park_comments()),
    )
    clear_spool()

    loop_comment(131, "go", delivery="win-3")
    spool_mod.sweep()
    spawned = spawns()[-1]
    check(
        "a ready edge with no watched mode keeps the denying mode and the plain stop rule",
        spawned["argv"][2] == "ai/issue-131"
        and spawned["argv"][spawned["argv"].index("--permission-mode") + 1] == "dontAsk"
        and "wait for the answer of the person" not in spawned["argv"][-1]
        and "comment on the issue that you are blocked" in spawned["argv"][-1]
        and "ask your question in this session" not in spawned["argv"][-1]
        and "Post no park comment" not in spawned["argv"][-1]
        and "The readiness gate did not run for this start" not in spawned["argv"][-1],
    )

    # the variant follows the issue into the nudge path: the allowlist work can
    # continue on the branch of the pull request of the issue, watched
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["pulls_list"] = [{"index": 140, "head": {"ref": "ai/issue-130"}}]
    scenario["pulls"]["140"] = {
        "index": 140,
        "head": {"ref": "ai/issue-130"},
        "headSha": "fff000",
    }
    write_scenario(scenario)
    loop_comment(130, "continue the pull request", delivery="win-4", watched=True)
    spool = events()
    check(
        "a ready edge beside the watched mode on a branch with a pull request queues a windowed nudge",
        spool.get("win-4.json", {}).get("kind") == "nudge"
        and spool["win-4.json"]["branch"] == "ai/issue-130"
        and spool["win-4.json"].get("windowed") is True,
    )
    spool_mod.sweep()
    spawned = spawns()[-1]
    check(
        "the windowed nudge keeps the pull request rule and waits at its prompts",
        spawned["argv"][2] == "ai/issue-130"
        and spawned["argv"][spawned["argv"].index("--permission-mode") + 1] == "default"
        and "do not open a second one" in spawned["argv"][-1]
        and "comment on the pull request that you are blocked" in spawned["argv"][-1]
        and "Post no park comment on the pull request while you wait"
        in spawned["argv"][-1],
    )

    # the pull request holds no start surface of its own (issue #516, the
    # label shape of issue 1042, landing 2): the receiver of a pull request
    # comment read no word of the body before, and it reads no word now. A
    # comment of a command word on the pull request starts nothing, and the
    # watched continuation of the work rides the labels of the issue of the
    # branch, the win-4 rows above
    inflight_mod.release_entity(140)  # the closing comment of the win-4 windowed nudge
    event_rules.handle_payload(
        "issue_comment", comment_event(140, "/watch", is_pr=True), "win-5"
    )
    check(
        "a comment whose first word is /watch aims no leg of a pull request",
        events().get("win-5.json") is None and processed("win-5") is None,
    )
    clear_spool()

    # the poll fallback reads the variant from the label state of the detail
    # read, so the webhook path and the poll path queue the same watched leg:
    # the first pass records the baseline beside the watched mode, and the
    # re-set of the ready status fires the windowed edge of the second pass
    inflight_mod.release_entity(
        130
    )  # entity 130 holds no entry: its worker ended above
    inflight_mod.release_entity(131)  # the closing comment of the plain worker
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues_list"] = [{"index": 131}]
    scenario["pulls_list"] = []
    scenario["pulls"] = {}
    scenario["issues"]["131"]["comments"] = [
        {"id": 9, "author": "jracon", "body": "the words of the comment name no start"}
    ]
    scenario["issues"]["131"]["labels"] = [{"name": event_rules.WATCHED_LABEL}]
    write_scenario(scenario)
    fallback.poll()
    scenario["issues"]["131"]["labels"] = [
        {"name": event_rules.WATCHED_LABEL},
        {"name": event_rules.READY_LABEL},
    ]
    write_scenario(scenario)
    fallback.poll()
    spawned = spawns()[-1]
    check(
        "the poll queues the windowed leg from the watched mode of the label state",
        spawned["argv"][2] == "ai/issue-131"
        and spawned["argv"][spawned["argv"].index("--permission-mode") + 1] == "default"
        and poll_label_event(131).get("windowed") is True
        and processed("poll-9") is None,
    )

    # the hand spawner prints the same brief: the prompt command takes the
    # watch word, and only the worker role takes it
    code, printed, err = run_prompt("worker", "131", "watch")
    check(
        "the prompt command prints the windowed worker brief",
        code == 0
        and err == prompt_naming_line()
        and "wait for the answer of the person" in printed
        and "ask your question in this session" in printed
        and "Post no park comment on the issue while you wait" in printed,
    )
    check(
        "the printed windowed brief equals the spawned one beside the read time",
        no_stamp(printed) == no_stamp(spawned["argv"][-1]),
    )
    code, prompt, err = run_prompt("worker", "131", "watched")
    check(
        "a word the program does not know prints the usage and exits 2",
        code == 2 and prompt == "" and "[watch]" in err,
    )
    code, prompt, err = run_prompt("reviewer", "140", "watch")
    check(
        "the reviewer role takes no watched variant",
        code == 2 and prompt == "" and "[watch]" in err,
    )

    # the watched start runs no readiness gate (issue #851): the gate exists
    # because a plain leg runs unattended, and a watched leg is not
    # unattended. A ready edge beside the watched mode on an open issue whose
    # branch holds no open pull request starts the windowed worker whatever
    # the Readiness lines hold, and no park comment lands before the session.
    # The prompt of the leg names the unrun gate and asks each unanswered
    # class in the session. A ready edge with no watched mode on the same
    # brief keeps the gate and its park comment
    clear_spool()
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["132"] = {
        "index": 132,
        "body": "## Problem\nThe watcher answers no prompt.\nReadiness A:\n",
        "comments": [],
    }
    write_scenario(scenario)
    parks = len(park_comments())
    loop_comment(132, "watch this unready brief", delivery="win-7", watched=True)
    spool = events()
    check(
        "a ready edge beside the watched mode on an unready brief queues the "
        "windowed worker event and posts no park comment",
        spool.get("win-7.json", {}).get("kind") == "worker"
        and spool["win-7.json"]["branch"] == "ai/issue-132"
        and spool["win-7.json"].get("windowed") is True
        and len(park_comments()) == parks,
    )
    spool_mod.sweep()
    spawned = spawns()[-1]
    check(
        "the windowed worker of an unready brief names the unrun gate and asks "
        "the classes in the session",
        spawned["argv"][2] == "ai/issue-132"
        and spawned["argv"][spawned["argv"].index("--permission-mode") + 1] == "default"
        and "The readiness gate did not run for this start" in spawned["argv"][-1]
        and "Ask one question in this session for each class" in spawned["argv"][-1]
        and "tea issues edit 132 --description-file .scratch/brief.md"
        in spawned["argv"][-1]
        and "provenance mark" in spawned["argv"][-1],
    )
    inflight_mod.release_entity(132)  # the closing comment of the win-7 windowed worker
    loop_comment(132, "work it", delivery="win-8")
    check(
        "a /loop comment on the same unready brief still parks and queues no leg",
        len(events()) == 0
        and len(park_comments()) == parks + 1
        and "132" in park_comments()[-1]
        and "A (reference and product)" in park_comments()[-1],
    )


windowed_route_rows()


# ---------------------------------------------------- the session resume


# the continuation legs of a branch resume the recorded session of the
# branch (issue #524): the envelope of every spawn records the transcript
# uuid of its session in sessions.json, the record survives the release of
# the in-flight entry, and the next worker, nudge, or refinement spawn
# on the branch passes --resume with that uuid beside the resumed brief.
# A reviewer spawn, a windowed spawn, and a record without a live
# transcript resume nothing: that leg starts fresh with the full brief
def session_resume_rows() -> None:
    """The rows of the session resume of a branch."""
    global scenario

    clear_spool()
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["150"] = {"index": 150, "body": ready_body(), "comments": []}
    scenario["issues"]["151"] = {"index": 151, "body": ready_body(), "comments": []}
    scenario["pulls_list"] = []
    scenario["pulls"] = {}
    write_scenario(scenario)

    # the transcripts of the stub sessions: the stub worktree is /nowhere, so a
    # transcript sits under the munged name of that path in the home of the
    # harness, the same rule the dispatcher reads
    transcript_dir = home / ".claude" / "projects" / "-nowhere"
    transcript_dir.mkdir(parents=True, exist_ok=True)

    def write_transcript(uuid):
        """Write one transcript file of a session, the file that a resume reads."""
        (transcript_dir / (uuid + ".jsonl")).write_text("{}\n", encoding="utf-8")

    loop_comment(150, "the first leg", delivery="res-1")
    spool_mod.sweep()
    first = spawns()[-1]
    check(
        "a spawned worker records the transcript uuid of its branch",
        "--resume" not in first["argv"]
        and sessions.branch_sessions().get("ai/issue-150")
        == {
            "uuid": "uuid-ai-issue-150",
            "windowed": False,
            "worktree": "/nowhere",
            "isolation_switch": True,
            "plan": "zai",
        },
    )

    # the final comment of the leg releases the in-flight entry, and the record
    # survives the release: a later leg of the branch still finds the session
    inflight_mod.release_entity(150)
    check(
        "the session record survives the release of the in-flight entry",
        "ai/issue-150" not in inflight_mod.inflight()
        and sessions.branch_sessions().get("ai/issue-150", {}).get("uuid")
        == "uuid-ai-issue-150",
    )

    # a transcript the cleanup removed answers no resume: the next worker leg
    # starts fresh, with the full brief and no sentence of a resumed leg
    loop_comment(150, "the transcript is gone", delivery="res-2")
    spool_mod.sweep()
    fresh = spawns()[-1]
    check(
        "a resume on a missing transcript starts a fresh leg with the full brief",
        fresh["argv"][2] == "ai/issue-150"
        and "--resume" not in fresh["argv"]
        and "resumes the recorded session" not in fresh["argv"][-1]
        and "first entity read of this leg" in fresh["argv"][-1],
    )
    inflight_mod.release_entity(150)

    # with the transcript on disk, the next worker leg of the branch resumes
    # (issue 1042, landing 3): the resumed prompt takes the wake shape, the
    # comments that arrived after the last spawn reach it as messages, and
    # no second copy of the brief rides the prompt
    write_transcript("uuid-ai-issue-150")
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["150"]["comments"] = [
        {
            "id": 9001,
            "author": "jracon",
            "created": "2026-12-30T10:00:00-07:00",
            "body": "the owner answer of the thread",
        },
        {
            "id": 9002,
            "author": "claude-bot",
            "created": "2026-12-30T10:01:00-07:00",
            "body": "the record voice of the loop",
        },
    ]
    write_scenario(scenario)
    loop_comment(150, "the second leg", delivery="res-3")
    spool_mod.sweep()
    resumed = spawns()[-1]
    check(
        "a resumed worker leg serves the person comments above the cursor and no brief",
        resumed["argv"][2] == "ai/issue-150"
        and resumed["argv"][resumed["argv"].index("--resume") + 1]
        == "uuid-ai-issue-150"
        and "continues the recorded session" in resumed["argv"][-1]
        and "comment 9001 on entity 150, jracon" in resumed["argv"][-1]
        and "the owner answer of the thread" in resumed["argv"][-1]
        and "the record voice of the loop" not in resumed["argv"][-1]
        and "Follow the factory skill" not in resumed["argv"][-1]
        and "Entity payload" not in resumed["argv"][-1]
        and sessions.branch_cursor("ai/issue-150") == 9001,
    )
    stops_before = [call for call in claude_calls() if call[:1] == ["stop"]]
    inflight_mod.release_entity(150)
    check(
        "the release of a resumed leg stops the session of the latest envelope",
        [call for call in claude_calls() if call[:1] == ["stop"]]
        == stops_before + [["stop", "sid-ai/issue-150"]],
    )

    # a record whose session started without the isolation switch resumes
    # nothing (issue 823): a resumed session keeps the launch state of its
    # recording, the switch included, so the leg starts fresh with the full
    # brief, and the record of the fresh spawn marks the switch for the legs
    # that follow

    def isolation_switch_rows() -> None:
        """The rows of the switch mark, one subroutine of the flat harness:
        these rows pushed the module-level codeflow graph of this file past
        the complexity budget of basedpyright, and a function holds its own
        budget, the shape of chained_starts_rows (issue 706).
        """
        sessions_state = json.loads(
            (state / "sessions.json").read_text(encoding="utf-8")
        )
        del sessions_state["ai/issue-150"]["isolation_switch"]
        (state / "sessions.json").write_text(
            json.dumps(sessions_state), encoding="utf-8"
        )
        loop_comment(150, "the recording predates the switch", delivery="res-2b")
        spool_mod.sweep()
        unmarked = spawns()[-1]
        check(
            "a record whose session predates the isolation switch starts a fresh leg",
            unmarked["argv"][2] == "ai/issue-150"
            and "--resume" not in unmarked["argv"]
            and "resumes the recorded session" not in unmarked["argv"][-1]
            and "first entity read of this leg" in unmarked["argv"][-1],
        )
        inflight_mod.release_entity(150)
        check(
            "the fresh leg records its session with the switch mark",
            sessions.branch_sessions().get("ai/issue-150", {}).get("isolation_switch")
            is True,
        )
        loop_comment(150, "the next leg of the marked session", delivery="res-2c")
        spool_mod.sweep()
        marked = spawns()[-1]
        check(
            "a recorded session with the switch mark resumes again",
            marked["argv"][2] == "ai/issue-150"
            and marked["argv"][marked["argv"].index("--resume") + 1]
            == "uuid-ai-issue-150"
            and "continues the recorded session" in marked["argv"][-1]
            and "served no message" in marked["argv"][-1],
        )
        inflight_mod.release_entity(150)

    isolation_switch_rows()

    # the nudge leg of the branch resumes with it and names the cause as the
    # delta since the prior leg
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["pulls_list"] = [{"index": 160, "head": {"ref": "ai/issue-150"}}]
    scenario["pulls"]["160"] = {
        "index": 160,
        "head": {"ref": "ai/issue-150"},
        "headSha": "abc123",
        "body": "Closes #150",
    }
    write_scenario(scenario)
    loop_comment(150, "more work through the pull request", delivery="res-4")
    spool_mod.sweep()
    nudge = spawns()[-1]
    check(
        "a nudge leg of the branch resumes the session and names the cause",
        nudge["argv"][2] == "ai/issue-150"
        and nudge["argv"][nudge["argv"].index("--resume") + 1] == "uuid-ai-issue-150"
        and "Address each blocking finding" in nudge["argv"][-1]
        and "served no message" in nudge["argv"][-1]
        and "do not open a second one" in nudge["argv"][-1],
    )
    inflight_mod.release_entity(160)

    # the refinement leg of the branch resumes the recorded session too
    # (issue 841): the rough status edge starts the refinement on the branch
    # of the issue, and the resume rule of the spawn path covers the
    # refinement kind beside the worker and the nudge kinds
    event_rules.handle_payload(
        "issues", label_event(150, [event_rules.ROUGH_LABEL]), "res-4b"
    )
    spool_mod.sweep()
    refinement = spawns()[-1]
    check(
        "a refinement leg of a branch with a live transcript resumes the session",
        refinement["argv"][2] == "ai/issue-150"
        and refinement["argv"][refinement["argv"].index("--resume") + 1]
        == "uuid-ai-issue-150"
        and "refinement leg of the factory loop" in refinement["argv"][-1]
        and "continues the recorded session" in refinement["argv"][-1]
        and "apply the answers of the thread" in refinement["argv"][-1],
    )
    inflight_mod.release_entity(150)

    # a reviewer leg never resumes, and the record of its own branch changes
    # nothing: the reviewer reads independently
    event_rules.handle_payload(
        "pull_request", pr_event("synchronized", 160, "ai/issue-150"), "res-5"
    )
    spool_mod.sweep()
    check(
        "a reviewer spawn takes no resume flag",
        spawns()[-1]["argv"][2] == "ai/review-160"
        and "--resume" not in spawns()[-1]["argv"],
    )
    inflight_mod.release_entity(160)  # the verdict comment
    write_transcript("uuid-ai-review-160")  # the record of the review branch is live
    event_rules.handle_payload(
        "pull_request", pr_event("synchronized", 160, "ai/issue-150"), "res-6"
    )
    spool_mod.sweep()
    check(
        "a second reviewer spawn resumes nothing, live record or not",
        spawns()[-1]["argv"][2] == "ai/review-160"
        and "--resume" not in spawns()[-1]["argv"],
    )
    inflight_mod.release_entity(160)

    # a windowed leg never resumes, whatever the record holds, and its own
    # record keeps the next plain leg fresh: a resumed session keeps its launch
    # flags, so the waiting mode of a windowed leg may hang a plain leg that
    # nobody watches
    loop_comment(151, "a plain first leg", delivery="res-7")
    spool_mod.sweep()
    check(
        "the plain leg of issue 151 records its session",
        sessions.branch_sessions().get("ai/issue-151", {}).get("uuid")
        == "uuid-ai-issue-151",
    )
    inflight_mod.release_entity(151)
    write_transcript("uuid-ai-issue-151")
    loop_comment(
        151, "a windowed leg after a plain one", delivery="res-8", watched=True
    )
    spool_mod.sweep()
    check(
        "a windowed leg takes no resume flag",
        spawns()[-1]["argv"][2] == "ai/issue-151"
        and "--resume" not in spawns()[-1]["argv"],
    )
    inflight_mod.release_entity(151)
    loop_comment(151, "a plain leg after a windowed one", delivery="res-9")
    spool_mod.sweep()
    plain = spawns()[-1]
    check(
        "the record of a windowed leg keeps the next plain leg fresh",
        plain["argv"][2] == "ai/issue-151"
        and "--resume" not in plain["argv"]
        and "resumes the recorded session" not in plain["argv"][-1],
    )
    inflight_mod.release_entity(151)


session_resume_rows()


# ------------------------------------- the wake prompt and its cursor


# the wake prompt of a resumed leg (issue 1042, landing 3): the prompt is
# the comments above the cursor of the branch, from every author other
# than the agent login, in id order, with author, time, and entity, and it
# holds no other text of the brief. The cursor of the branch is the
# highest comment id that a spawn of the branch served: a fresh spawn
# serves the whole thread of the payload, a resumed one serves its
# messages, and a spawn that fails writes no cursor, so the next wake
# serves the same comments again
def wake_prompt_rows() -> None:
    """The rows of the wake prompt and of the cursor of a branch."""
    global scenario

    clear_spool()
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["192"] = {"index": 192, "body": ready_body(), "comments": []}
    scenario["issues"]["193"] = {
        "index": 193,
        "body": ready_body(),
        "comments": [
            {
                "id": 9201,
                "author": "jracon",
                "created": "2026-12-30T11:00:00-07:00",
                "body": "the first person message of 193",
            },
            {
                "id": 9202,
                "author": "claude-bot",
                "created": "2026-12-30T11:01:00-07:00",
                "body": "the record of a leg of 193",
            },
        ],
    }
    scenario["issues_list"] = []
    scenario["pulls_list"] = []
    scenario["pulls"] = {}
    write_scenario(scenario)
    # the session record of branch ai/issue-192 with a live transcript, the
    # shape the envelope of a spawn writes, so the rows below resume; the
    # stub envelope re-records the same uuid after each successful spawn,
    # so the transcript stays live for every row of the section
    transcript_dir = home / ".claude" / "projects" / "-nowhere"
    transcript_dir.mkdir(parents=True, exist_ok=True)
    (transcript_dir / "uuid-ai-issue-192.jsonl").write_text("{}\n", encoding="utf-8")
    sessions_state = json.loads((state / "sessions.json").read_text(encoding="utf-8"))
    sessions_state["ai/issue-192"] = {
        "uuid": "uuid-ai-issue-192",
        "windowed": False,
        "worktree": "/nowhere",
        "isolation_switch": True,
        "plan": "zai",
    }
    (state / "sessions.json").write_text(json.dumps(sessions_state), encoding="utf-8")

    def add_comments(number, entries):
        """Append comments to one scenario issue."""
        current = json.loads(scenario_file.read_text(encoding="utf-8"))
        current["issues"][str(number)]["comments"] = (
            current["issues"][str(number)].get("comments", []) + entries
        )
        write_scenario(current)

    def person(cid, body):
        """One person comment of the thread."""
        return {
            "id": cid,
            "author": "jracon",
            "created": "2026-12-30T12:00:00-07:00",
            "body": body,
        }

    # two comments arrive before the spawn: the wake prompt holds both, in
    # id order, and the record voice of the agent login stays out
    add_comments(
        192,
        [
            person(9101, "the first unseen message"),
            {
                "id": 9102,
                "author": "claude-bot",
                "created": "2026-12-30T12:01:00-07:00",
                "body": "the verdict of a reviewer leg",
            },
            person(9103, "the second unseen message"),
        ],
    )
    loop_comment(192, "the wake of two comments", delivery="wp-1")
    spool_mod.sweep()
    wake = spawns()[-1]
    wake_text = wake["argv"][-1]
    check(
        "the wake prompt holds the person comments above the cursor in id order",
        wake["argv"][2] == "ai/issue-192"
        and "--resume" in wake["argv"]
        and "Work issue 192 of this repository" in wake_text
        and "comment 9101 on entity 192, jracon" in wake_text
        and "comment 9103 on entity 192, jracon" in wake_text
        and wake_text.index("the first unseen message")
        < wake_text.index("the second unseen message")
        and "the verdict of a reviewer leg" not in wake_text
        and "read the entity with the tea commands" in wake_text,
    )
    check(
        "the wake prompt holds no other text of the brief",
        "Follow the factory skill" not in wake_text
        and "Make one topic per commit" not in wake_text
        and "Entity payload" not in wake_text
        and "resumes the recorded session" not in wake_text,
    )
    check(
        "the wake prompt carries the denial-history rule of the resumed session",
        "denial history" in wake_text
        and "permission rules may have changed" in wake_text
        and "try such a command again before you report it as blocked" in wake_text,
    )
    check(
        "the cursor of the branch records the last served message",
        sessions.branch_cursor("ai/issue-192") == 9103,
    )
    inflight_mod.release_entity(192)

    # a comment above the cursor reaches the next wake alone
    add_comments(192, [person(9104, "the late message")])
    loop_comment(192, "the wake of one late comment", delivery="wp-2")
    spool_mod.sweep()
    late = spawns()[-1]
    check(
        "the next wake serves the comments above the cursor alone",
        late["argv"][2] == "ai/issue-192"
        and "the late message" in late["argv"][-1]
        and "the first unseen message" not in late["argv"][-1]
        and "the second unseen message" not in late["argv"][-1]
        and sessions.branch_cursor("ai/issue-192") == 9104,
    )
    inflight_mod.release_entity(192)

    # a spawn that fails writes no cursor: the next wake serves the same
    # comments again
    add_comments(192, [person(9105, "the message of the failed spawn")])
    failed_before = len(spawns())
    codes_file.write_text("7\n", encoding="utf-8")
    loop_comment(192, "the wake of the failed spawn", delivery="wp-3")
    spool_mod.sweep()
    check(
        "a failed spawn writes no cursor",
        len(spawns()) == failed_before + 1
        and sessions.branch_cursor("ai/issue-192") == 9104,
    )
    inflight_mod.release_entity(192)
    codes_file.write_text("", encoding="utf-8")
    loop_comment(192, "the wake after the failure", delivery="wp-4")
    spool_mod.sweep()
    retry = spawns()[-1]
    check(
        "the next wake serves the same comments after a failed spawn",
        retry["argv"][2] == "ai/issue-192"
        and "the message of the failed spawn" in retry["argv"][-1]
        and sessions.branch_cursor("ai/issue-192") == 9105,
    )
    inflight_mod.release_entity(192)

    # a fresh spawn serves the whole thread of the payload: its cursor is
    # the newest comment the reads saw, the record voice included
    loop_comment(193, "the first leg of 193", delivery="wp-5")
    spool_mod.sweep()
    fresh = spawns()[-1]
    check(
        "a fresh spawn sets the cursor to the newest comment of the thread",
        fresh["argv"][2] == "ai/issue-193"
        and "--resume" not in fresh["argv"]
        and "first entity read of this leg" in fresh["argv"][-1]
        and "the record of a leg of 193" in fresh["argv"][-1]
        and sessions.branch_cursor("ai/issue-193") == 9202,
    )
    inflight_mod.release_entity(193)

    # the nudge wake of an open pull request slices the comments of the
    # pull request and of its issue together, in id order, each message
    # with its entity
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["pulls_list"] = [{"index": 196, "head": {"ref": "ai/issue-192"}}]
    scenario["pulls"]["196"] = {
        "index": 196,
        "head": {"ref": "ai/issue-192"},
        "headSha": "abc123",
        "body": "Closes #192",
        "comments": [
            {
                "id": 9302,
                "author": "jracon",
                "created": "2026-12-30T13:00:00-07:00",
                "body": "the pull request message",
            }
        ],
    }
    scenario["issues"]["192"]["comments"] = scenario["issues"]["192"].get(
        "comments", []
    ) + [person(9301, "the issue message of the nudge")]
    write_scenario(scenario)
    loop_comment(192, "the nudge wake", delivery="wp-6")
    spool_mod.sweep()
    nudge_wake = spawns()[-1]
    nudge_text = nudge_wake["argv"][-1]
    check(
        "the nudge wake slices the pull request and its issue together in id order",
        nudge_wake["argv"][2] == "ai/issue-192"
        and nudge_text.index("comment 9301 on entity 192")
        < nudge_text.index("comment 9302 on entity 196")
        and "the issue message of the nudge" in nudge_text
        and "the pull request message" in nudge_text
        and "Address each blocking finding" in nudge_text
        and sessions.branch_cursor("ai/issue-192") == 9302,
    )
    inflight_mod.release_entity(196)

    # a wake whose forge read failed names the failed read, because the
    # dispatcher knows no comment state in that case and the empty set
    # would claim one: the scenario holds no entry for the issue, so the
    # payload fetch fails and the wake block says so
    (transcript_dir / "uuid-ai-issue-194.jsonl").write_text("{}\n", encoding="utf-8")
    sessions_state = json.loads((state / "sessions.json").read_text(encoding="utf-8"))
    sessions_state["ai/issue-194"] = {
        "uuid": "uuid-ai-issue-194",
        "windowed": False,
        "worktree": "/nowhere",
        "isolation_switch": True,
        "plan": "zai",
    }
    (state / "sessions.json").write_text(json.dumps(sessions_state), encoding="utf-8")
    loop_comment(194, "the wake of the failed read", delivery="wp-7")
    spool_mod.sweep()
    failed_read = spawns()[-1]
    check(
        "a wake whose forge read failed names the failed read",
        failed_read["argv"][2] == "ai/issue-194"
        and "--resume" in failed_read["argv"]
        and "The forge read of this wake failed" in failed_read["argv"][-1]
        and "No comment of another author" not in failed_read["argv"][-1]
        and "denial history" in failed_read["argv"][-1]
        and sessions.branch_cursor("ai/issue-194") == 0,
    )
    inflight_mod.release_entity(194)


wake_prompt_rows()


# ------------------------------------------------------------- the wake


def wake_rows() -> None:
    """The rows of the wake label of the loop."""
    global scenario

    # the wake label of the loop (issue 1042, landing 2): the end act of a
    # leg, set on the entity of its own in-flight entry. A reviewer verdict
    # sets the plain name on its pull request and wakes the worker nudge of
    # the same pull request; a worker or nudge sets a name with the number of
    # the next issue of the flow. The consume routes the wake, records the
    # delivery, and removes the label, at most two wakes per entity pair
    # until a human act resets, and the trip sets the needs-owner label
    # beside the comment that names the owner
    clear_spool()
    write_scenario(
        {
            "issues_list": [],
            "issues": {
                "80": {"index": 80, "body": ready_body()},
                "95": {"index": 95, "body": ready_body()},
            },
            "pulls_list": [{"index": 210, "head": {"ref": "ai/issue-80"}}],
            "pulls": {
                "210": {"head": {"ref": "ai/issue-80"}, "body": "Closes #80"},
            },
        }
    )
    inflight_mod.take_slot("ai/review-210", "s-210", "sid-210", 210)
    event_rules.handle_payload(
        "issues",
        label_event(210, [wake_mod.WAKE_LABEL], sender=AGENT),
        "wk-1",
    )
    spool = events()
    check(
        "the wake label of a reviewer verdict queues the worker nudge of the pull request",
        spool.get("wk-1.json", {}).get("kind") == "nudge"
        and spool["wk-1.json"]["branch"] == "ai/issue-80"
        and spool["wk-1.json"]["entity"] == 210
        and "reviewer verdict on pull request 210" in spool["wk-1.json"]["cause"],
    )
    check(
        "the verdict wake frees the reviewer entry and spends one wake of the pair",
        "ai/review-210" not in inflight_mod.inflight()
        and ["stop", "sid-210"] in claude_calls()
        and wake_mod.wakegate().get("210-210", {}).get("wakes") == 1
        and any(
            call[:5]
            == ["issues", "edit", "210", "--remove-labels", wake_mod.WAKE_LABEL]
            for call in tea_calls()
        )
        and wake_mod.consumed().get("210") is None,
    )
    spool_mod.sweep()
    check(
        "the woken nudge leg spawns with the verdict cause",
        spawns()[-1]["argv"][2] == "ai/issue-80"
        and "reviewer verdict on pull request 210" in spawns()[-1]["argv"][-1]
        and "do not open a second one" in spawns()[-1]["argv"][-1],
    )

    # a comment of the agent login is the record voice of the thread (issue
    # 1042, landing 2): whatever its first word is, it frees no entry and
    # wakes nothing, and a confused leg cannot summon work while it runs
    # (issue #525, acceptance criterion 2)
    tea_before = len(tea_calls())
    event_rules.handle_payload(
        "issue_comment",
        comment_event(88, "/wake the findings stand", sender=AGENT),
        "wk-2",
    )
    check(
        "a comment of the agent login wakes nothing, whatever its first word",
        "wk-2.json" not in events()
        and not any(
            call[:2] == ["comments", "add"] for call in tea_calls()[tea_before:]
        ),
    )

    # a wake label on an entity that holds no in-flight entry stays quiet
    # and consumes alone: the eligibility rides a freed entry, the standing
    # rule of the wake since issue #525
    tea_before = len(tea_calls())
    event_rules.handle_payload(
        "issues",
        label_event(89, [wake_mod.WAKE_LABEL], sender=AGENT),
        "wk-2b",
    )
    check(
        "a wake label on an entity with no in-flight entry wakes nothing in silence",
        "wk-2b.json" not in events()
        and not any(
            call[:2] == ["comments", "add"] for call in tea_calls()[tea_before:]
        )
        and any(
            call[:5] == ["issues", "edit", "89", "--remove-labels", wake_mod.WAKE_LABEL]
            for call in tea_calls()
        ),
    )

    # the bound: the second wake label of the pair queues the second nudge,
    # the third comments on the pull request, names jracon, sets
    # needs-owner, and starts no leg, and the fourth stays quiet
    inflight_mod.take_slot("ai/review-210", "s-210b", "sid-210b", 210)
    event_rules.handle_payload(
        "issues",
        label_event(210, [wake_mod.WAKE_LABEL], sender=AGENT),
        "wk-4",
    )
    check(
        "the second wake label of the pair queues the second nudge",
        (events().get("wk-4.json") or {}).get("kind") == "nudge"
        and wake_mod.wakegate().get("210-210", {}).get("wakes") == 2,
    )
    inflight_mod.release_entity(210)
    spool_mod.sweep()
    inflight_mod.take_slot("ai/review-210", "s-210c", "sid-210c", 210)
    event_rules.handle_payload(
        "issues",
        label_event(210, [wake_mod.WAKE_LABEL], sender=AGENT),
        "wk-6",
    )
    wake_bound_bodies = [
        " ".join(call[3:])
        for call in tea_calls()
        if call[:2] == ["comments", "add"] and "passed its bound" in " ".join(call[3:])
    ]
    check(
        "the third wake past the bound comments, names jracon, sets needs-owner, and starts no leg",
        "wk-6.json" not in events()
        and len(wake_bound_bodies) == 1
        and "210" in wake_bound_bodies[0]
        and "jracon" in wake_bound_bodies[0]
        and [
            "issues",
            "edit",
            "210",
            "--add-labels",
            "needs-owner",
            "--repo",
            REPO,
        ]
        in tea_calls(),
    )
    check(
        "the wake bound escalation names the plain comment of a stopped thread",
        len(wake_bound_bodies) == 1
        and "plain comment" in wake_bound_bodies[0]
        and "needs-owner" in wake_bound_bodies[0],
    )
    inflight_mod.take_slot("ai/review-210", "s-210d", "sid-210d", 210)
    event_rules.handle_payload(
        "issues",
        label_event(210, [wake_mod.WAKE_LABEL], sender=AGENT),
        "wk-6c",
    )
    check(
        "a wake after the escalation stays quiet",
        "wk-6c.json" not in events()
        and len(
            [
                call
                for call in tea_calls()
                if call[:2] == ["comments", "add"]
                and "passed its bound" in " ".join(call[3:])
            ]
        )
        == 1,
    )

    # the reset: a human comment on either entity of the pair clears the bound
    # and removes the label, so the next wake gets a fresh bound
    event_rules.handle_payload(
        "issue_comment", comment_event(210, "I looked at it, go on", is_pr=True), "wk-7"
    )
    check(
        "a human comment on the entity clears the wake bound and removes the label",
        wake_mod.wakegate().get("210-210") is None
        and [
            "issues",
            "edit",
            "210",
            "--remove-labels",
            "needs-owner",
            "--repo",
            REPO,
        ]
        in tea_calls(),
    )
    # the human comment queued a nudge leg of its own: drain it before the next
    # wake, so the pending event supersede rule keeps out of this check
    spool_mod.sweep()
    inflight_mod.release_entity(210)
    inflight_mod.take_slot("ai/review-210", "s-210e", "sid-210e", 210)
    event_rules.handle_payload(
        "issues",
        label_event(210, [wake_mod.WAKE_LABEL], sender=AGENT),
        "wk-8",
    )
    check(
        "the wake after the reset queues the nudge",
        (events().get("wk-8.json") or {}).get("kind") == "nudge"
        and events()["wk-8.json"]["branch"] == "ai/issue-80",
    )
    check(
        "the wake after the reset spends a fresh bound",
        wake_mod.wakegate().get("210-210", {}).get("wakes") == 1,
    )
    spool_mod.sweep()
    inflight_mod.release_entity(210)

    # the composition handoff (issue 1042, landing 2): the number of the
    # wake label names the next issue of the flow, no body text of any pull
    # request feeds the routing, and the target queues through the
    # branch-state rule of a start on an issue, so the readiness gate runs
    # for the woken worker
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["91"] = {
        "index": 91,
        "body": "## Problem\nNo readiness lines.\n",
    }
    scenario["pulls_list"] = [
        {"index": 211, "head": {"ref": "ai/issue-81"}},
    ]
    scenario["pulls"]["211"] = {"head": {"ref": "ai/issue-81"}, "body": "Closes #81"}
    write_scenario(scenario)
    clear_spool()

    inflight_mod.take_slot("ai/issue-81", "s-81", "sid-81", 81)
    event_rules.handle_payload(
        "issues",
        label_event(81, [wake_mod.WAKE_LABEL + "/95"], sender=AGENT),
        "wk-9",
    )
    spool = events()
    check(
        "a worker wake label with the number of the next issue wakes that issue",
        spool.get("wk-9.json", {}).get("kind") == "worker"
        and spool["wk-9.json"]["branch"] == "ai/issue-95"
        and spool["wk-9.json"]["entity"] == 95
        and spool["wk-9.json"]["reason"] == "wake of a composition handoff"
        and wake_mod.wakegate().get("81-95", {}).get("wakes") == 1
        and "ai/issue-81" not in inflight_mod.inflight()
        and ["stop", "sid-81"] in claude_calls(),
    )
    spool_mod.sweep()
    check(
        "the woken worker leg spawns on the target issue",
        spawns()[-1]["argv"][2] == "ai/issue-95"
        and "Work issue 95" in spawns()[-1]["argv"][-1],
    )
    inflight_mod.release_entity(95)

    # a handoff number that names its own entity derives no target: the
    # label reads as the plain name, and a plain entry alone reports the
    # wake with no target
    inflight_mod.take_slot("ai/issue-84", "s-84", "sid-84", 84)
    event_rules.handle_payload(
        "issues",
        label_event(84, [wake_mod.WAKE_LABEL + "/84"], sender=AGENT),
        "wk-10",
    )
    check(
        "a handoff number that names its own entity reads as the plain wake",
        "wk-10.json" not in events()
        and any(
            "woke nothing" in " ".join(call[3:]) and "84" in " ".join(call[3:])
            for call in tea_calls()
            if call[:2] == ["comments", "add"]
        ),
    )

    # an unready target parks through the readiness gate and counts no wake
    inflight_mod.take_slot("ai/issue-85", "s-85", "sid-85", 85)
    event_rules.handle_payload(
        "issues",
        label_event(85, [wake_mod.WAKE_LABEL + "/91"], sender=AGENT),
        "wk-11",
    )
    check(
        "a wake on an unready issue parks it and counts no wake",
        events().get("wk-11.json") is None
        and any(
            "parked" in " ".join(call[3:])
            for call in tea_calls()
            if call[:2] == ["comments", "add"]
        )
        and wake_mod.wakegate().get("85-91") is None,
    )

    # a numbered wake label on an entity that holds no plain entry frees
    # nothing and reports the wake with no target
    inflight_mod.take_slot("ai/review-87", "s-87", "sid-87", 87)
    event_rules.handle_payload(
        "issues",
        label_event(87, [wake_mod.WAKE_LABEL + "/95"], sender=AGENT),
        "wk-12",
    )
    check(
        "a numbered wake label on an entity without a plain entry comments and wakes nothing",
        "wk-12.json" not in events()
        and "ai/review-87" in inflight_mod.inflight()
        and any(
            "woke nothing" in " ".join(call[3:]) and "87" in " ".join(call[3:])
            for call in tea_calls()
            if call[:2] == ["comments", "add"]
        ),
    )
    inflight_mod.release_entity(87)

    # a person-set wake label starts nothing: one comment names the removal
    tea_before = len(park_comments())
    event_rules.handle_payload(
        "issues",
        label_event(94, [wake_mod.WAKE_LABEL], sender="jracon"),
        "wk-13",
    )
    check(
        "a person-set wake label routes nothing and removes itself with one comment",
        "wk-13.json" not in events()
        and len(park_comments()) == tea_before + 1
        and "no start of a person rides it" in park_comments()[-1]
        and any(
            call[:5] == ["issues", "edit", "94", "--remove-labels", wake_mod.WAKE_LABEL]
            for call in tea_calls()
        ),
    )

    # a label change of a pull request arrives under the pull_request header
    # (issue 1068): the label rule runs on it
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["pulls"]["296"] = {"head": {"ref": "ai/issue-96"}}
    write_scenario(scenario)
    clear_spool()
    inflight_mod.take_slot("ai/review-296", "s-296", "sid-296", 296, kind="reviewer")
    event_rules.handle_payload(
        "pull_request",
        pull_label_event(296, [wake_mod.WAKE_LABEL], sender=AGENT),
        "wk-14",
    )
    check(
        "an agent wake label on a pull request delivery consumes and routes",
        events().get("wk-14.json", {}).get("kind") == "nudge"
        and events().get("wk-14.json", {}).get("branch") == "ai/issue-96"
        and "ai/review-296" not in inflight_mod.inflight()
        and any(
            call[:5]
            == ["issues", "edit", "296", "--remove-labels", wake_mod.WAKE_LABEL]
            for call in tea_calls()
        ),
    )
    clear_spool()

    tea_before = len(park_comments())
    event_rules.handle_payload(
        "pull_request",
        pull_label_event(297, [wake_mod.WAKE_LABEL], sender="jracon"),
        "wk-15",
    )
    check(
        "a person wake label on a pull request delivery comes off with one comment",
        events() == {}
        and len(park_comments()) == tea_before + 1
        and "no start of a person rides it" in park_comments()[-1]
        and any(
            call[:5]
            == ["issues", "edit", "297", "--remove-labels", wake_mod.WAKE_LABEL]
            for call in tea_calls()
        ),
    )

    # the composition handoff from a pull request delivery: the plain entry
    # of a nudge leg holds the pull request number
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["396"] = {"index": 396, "body": ready_body(), "comments": []}
    write_scenario(scenario)
    clear_spool()
    inflight_mod.take_slot("ai/issue-96", "s-299", "sid-299", 299)
    event_rules.handle_payload(
        "pull_request",
        pull_label_event(299, [wake_mod.WAKE_LABEL + "/396"], sender=AGENT),
        "wk-18",
    )
    check(
        "a numbered wake label on a pull request delivery wakes the target issue",
        events().get("wk-18.json", {}).get("branch") == "ai/issue-396"
        and "ai/issue-96" not in inflight_mod.inflight(),
    )
    clear_spool()

    # no start label and no label state rides a pull request delivery,
    # whatever the author
    for sender, name in (("jracon", "wk-16"), (common.DISPATCHER_LOGIN, "wk-17")):
        event_rules.handle_payload(
            "pull_request",
            pull_label_event(298, [event_rules.READY_LABEL], sender=sender),
            name,
        )
    check(
        "a start label on a pull request delivery starts nothing and records none",
        events() == {} and label_state(298) is None,
    )

    # the poll fallback reads the wake label from the label state of the
    # detail read, so the webhook path and the poll path wake the same legs
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues_list"] = [{"index": 92}]
    scenario["issues"]["92"] = {
        "index": 92,
        "body": ready_body(),
        "comments": [{"id": 5, "author": AGENT, "body": "the record comment"}],
        "labels": [{"name": wake_mod.WAKE_LABEL + "/93"}],
    }
    scenario["issues"]["93"] = {"index": 93, "body": ready_body()}
    write_scenario(scenario)
    clear_spool()
    inflight_mod.take_slot("ai/issue-92", "s-92", "sid-92", 92)
    fallback.poll()
    poll_wake_event = queued_event("poll-wake-92-wake_93")
    check(
        "the poll routes the wake label of the detail read under a stable name",
        poll_wake_event.get("kind") == "worker"
        and poll_wake_event.get("branch") == "ai/issue-93"
        and "ai/issue-92" not in inflight_mod.inflight(),
    )

    # the repair of the poll: a wake label beside a consume record of the
    # same name is a consume whose removal failed, so the poll repairs the
    # removal and routes nothing
    common.store_json(
        state / "wake-consumed.json",
        {"92": {"label": wake_mod.WAKE_LABEL + "/93", "since": int(time.time())}},
    )
    scenario["issues"]["92"]["labels"] = [{"name": wake_mod.WAKE_LABEL + "/93"}]
    inflight_mod.take_slot("ai/issue-92", "s-92r", "sid-92r", 92)
    write_scenario(scenario)
    clear_spool()
    fallback.poll()
    check(
        "the poll repairs the removal of a consumed wake label and routes nothing",
        events() == {}
        and "ai/issue-92" in inflight_mod.inflight()
        and wake_mod.consumed().get("92") is None
        and any(
            call[:5]
            == ["issues", "edit", "92", "--remove-labels", wake_mod.WAKE_LABEL + "/93"]
            for call in tea_calls()
        ),
    )
    inflight_mod.release_entity(92)

    # the handoff of a windowed leg (issues #897 and #903, the label shape):
    # the interim comments of the leg free nothing, and the wake label with
    # the number of the next issue frees the windowed entry, stops its
    # session, and wakes the target. No hold and no window serves the wake:
    # the label sits on the entity until the dispatcher consumes it
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["101"] = {"index": 101, "body": ready_body(), "comments": []}
    scenario["issues"]["102"] = {"index": 102, "body": ready_body(), "comments": []}
    scenario["pulls_list"] = [{"index": 217, "head": {"ref": "ai/issue-101"}}]
    scenario["pulls"]["217"] = {
        "head": {"ref": "ai/issue-101"},
        "body": "Closes #101",
    }
    write_scenario(scenario)
    clear_spool()
    inflight_mod.take_slot("ai/issue-101", "s-101", "sid-101", 101, True)
    claude_before = len(claude_calls())
    event_rules.handle_payload(
        "issue_comment",
        comment_event(101, "Owner words of the windowed run.", sender=AGENT),
        "whold-1",
    )
    event_rules.handle_payload(
        "issue_comment",
        comment_event(101, "the readiness answer of the owner", sender=AGENT),
        "whold-2",
    )
    check(
        "the interim comments of a windowed leg free no entry and stop no session",
        "ai/issue-101" in inflight_mod.inflight()
        and not [
            call for call in claude_calls()[claude_before:] if call[:1] == ["stop"]
        ],
    )
    event_rules.handle_payload(
        "issues",
        label_event(101, [wake_mod.WAKE_LABEL + "/102"], sender=AGENT),
        "whold-3",
    )
    whold3 = queued_event("whold-3")
    check(
        "the wake label of a windowed leg queues the target of the flow",
        whold3.get("kind") == "worker"
        and whold3.get("branch") == "ai/issue-102"
        and whold3.get("entity") == 102
        and whold3.get("reason") == "wake of a composition handoff"
        and wake_mod.wakegate().get("101-102", {}).get("wakes") == 1
        and "ai/issue-101" not in inflight_mod.inflight()
        and ["stop", "sid-101"] in claude_calls(),
    )
    spool_mod.sweep()
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = default_claude_sessions
    inflight_mod.release_entity(96)
    inflight_mod.release_entity(102)


wake_rows()


def person_wake_rows() -> None:
    """The rows of issue 1082: one answer per added wake label of a person."""
    wake = wake_mod.WAKE_LABEL

    def feed(number, names, delivery, sender="jracon"):
        event_rules.handle_payload(
            "issues", label_event(number, names, sender=sender), delivery
        )

    def comments_of(number):
        return [
            body
            for body in park_comments()
            if f"set the wake label {wake} on entity {number}." in body
        ]

    # the shape of #1080: the agent login set the label and it stayed
    clear_spool()
    feed(1182, [wake, "other"], "pw-1", sender=AGENT)
    feed(1182, [wake], "pw-2")
    check(
        "a person delivery that adds no wake label posts no person-set comment",
        comments_of(1182) == [],
    )

    feed(1183, [wake], "pw-3")
    check(
        "a person delivery that adds a wake label posts one comment with the removal",
        len(comments_of(1183)) == 1
        and "The label was removed." in comments_of(1183)[0],
    )
    feed(1183, [], "pw-4", sender=common.DISPATCHER_LOGIN)
    feed(1183, [wake], "pw-5")
    check(
        "a wake label that left the entity and came back gets a new comment",
        len(comments_of(1183)) == 2,
    )

    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["labels_remove_fail"] = True
    write_scenario(scenario)
    feed(1184, [wake], "pw-6")
    check(
        "a failed removal posts a comment that names the failure and claims no removal",
        len(comments_of(1184)) == 1
        and "The removal of the label failed" in comments_of(1184)[0]
        and "was removed" not in comments_of(1184)[0],
    )
    feed(1184, [wake, "other"], "pw-7")
    feed(1184, [wake], "pw-8")
    check(
        "a second delivery while the same wake label stays posts no second comment",
        len(comments_of(1184)) == 1,
    )
    del scenario["labels_remove_fail"]
    write_scenario(scenario)
    wake_mod.poll_wake(1184, [wake])
    check(
        "the poll repairs a failed person-set removal and routes nothing",
        events() == {}
        and len(comments_of(1184)) == 1
        and wake_mod.consumed().get("1184") is None,
    )

    # the removal delivery never arrived: the poll drops the recorded name
    wake_mod.poll_wake(1184, [])
    feed(1184, [wake], "pw-9")
    check(
        "the poll frees the name of a removed label for its next add",
        len(comments_of(1184)) == 2,
    )

    # a failed pull request read names no label state: the record stays
    scenario["labels_remove_fail"] = True
    scenario["issues_list"] = []
    scenario["pulls_list"] = [{"index": 1185, "head": {"ref": "ai/issue-1185"}}]
    write_scenario(scenario)
    event_rules.handle_payload("pull_request", pull_label_event(1185, [wake]), "pw-10")
    fallback.poll()
    event_rules.handle_payload(
        "pull_request", pull_label_event(1185, [wake, "other"]), "pw-11"
    )
    check(
        "a failed pull request read in the poll keeps the recorded wake label",
        len(comments_of(1185)) == 1,
    )
    del scenario["labels_remove_fail"]
    write_scenario(scenario)
    clear_spool()

    event_rules.handle_payload(
        "issues", label_event(1186, [wake], state_name="closed"), "pw-12"
    )
    feed(1186, [wake, "other"], "pw-13")
    check(
        "a wake label of a closed entity gets its answer after the reopen",
        len(comments_of(1186)) == 1,
    )

    feed(1188, [wake], "pw-16", sender=common.DISPATCHER_LOGIN)
    feed(1188, [wake, "other"], "pw-17")
    check(
        "a wake label first seen by a dispatcher delivery still gets its answer",
        len(comments_of(1188)) == 1,
    )

    # the hand removal that the failure comment asks for: the consume record
    # leaves with the label, so a later wake of the name is no repair
    scenario["labels_remove_fail"] = True
    write_scenario(scenario)
    feed(1187, [wake], "pw-14")
    feed(1187, [], "pw-15")
    check(
        "a hand removal of a wake label drops its consume record",
        wake_mod.consumed().get("1187") is None,
    )
    del scenario["labels_remove_fail"]
    write_scenario(scenario)


person_wake_rows()

# ------------------------------------- the requeue of a stopped reviewer


def reviewer_requeue_rows() -> None:
    """The rows of the legs that share one entity: no comment of the loop
    stops a leg of another branch (issue 1042, landing 2), so the reviewer
    of a pull request keeps its turn beside the nudge of the head branch,
    and the gap of issue 662 cannot reopen. The verdict word and the requeue
    grammar left the loop with the comment-keyed release.
    """
    clear_spool()
    write_scenario(
        {
            "issues_list": [],
            "issues": {"655": {"index": 655, "body": ready_body()}},
            "pulls_list": [{"index": 656, "head": {"ref": "ai/issue-655"}}],
            "pulls": {
                "656": {
                    "head": {"ref": "ai/issue-655"},
                    "headSha": "strand656",
                    "body": "Closes #655",
                },
            },
        }
    )

    # the strand of pull request 656: the pull request opens and queues the
    # reviewer, a failing job of the head queues the red-gate nudge, and the
    # sweep starts one leg per pass, so both run at the same time on two
    # branches of one entity. The in-flight map blocks a second leg per
    # branch alone, so it blocks neither
    event_rules.handle_payload(
        "pull_request", pr_event("opened", 656, "ai/issue-655", "Closes #655"), "rq-pr"
    )
    event_rules.handle_payload(
        "status",
        {
            "sha": "strand656",
            "state": "failure",
            "context": "Check CI / gate (pull_request)",
            "repository": {"full_name": REPO},
            "sender": {"login": "jracon"},
        },
        "rq-red",
    )
    check(
        "the strand queues the reviewer and the red-gate nudge on two branches of one entity",
        (events().get("rq-pr.json") or {}).get("kind") == "reviewer"
        and events()["rq-pr.json"]["branch"] == "ai/review-656"
        and (events().get("rq-red.json") or {}).get("kind") == "nudge"
        and events()["rq-red.json"]["branch"] == "ai/issue-655",
    )
    spool_mod.sweep()
    spool_mod.sweep()
    stops_before = [call for call in claude_calls() if call[:1] == ["stop"]]
    check(
        "the sweep starts both legs, one per pass, and the map blocks neither",
        spawns()[-2]["argv"][2] == "ai/review-656"
        and spawns()[-1]["argv"][2] == "ai/issue-655"
        and inflight_mod.inflight().get("ai/review-656", {}).get("entity") == 656
        and inflight_mod.inflight().get("ai/issue-655", {}).get("entity") == 656,
    )

    # the closing comment of the nudge is a plain comment of the agent login:
    # it frees no entry and stops no session, so the reviewer beside it keeps
    # its turn, posts its verdict, and the gap of issue 662 cannot reopen
    event_rules.handle_payload(
        "issue_comment",
        comment_event(
            656,
            "the commit subjects pass now, the gate runs green on the new head",
            sender=AGENT,
            is_pr=True,
        ),
        "rq-close",
    )
    check(
        "the closing comment of the nudge stops no reviewer",
        "ai/review-656" in inflight_mod.inflight()
        and "ai/issue-655" in inflight_mod.inflight()
        and [call for call in claude_calls() if call[:1] == ["stop"]] == stops_before,
    )

    # the verdict of the reviewer rides the wake label: the consume frees the
    # reviewer entry alone, stops its session, and queues the nudge
    # continuation, while the live nudge keeps its turn and the woken event
    # waits behind it
    event_rules.handle_payload(
        "issues",
        label_event(656, [wake_mod.WAKE_LABEL], sender=AGENT),
        "rq-verdict",
    )
    check(
        "the verdict wake label frees the reviewer entry alone and keeps the nudge running",
        "ai/review-656" not in inflight_mod.inflight()
        and "ai/issue-655" in inflight_mod.inflight()
        and ["stop", "sid-ai/review-656"] in claude_calls()
        and ["stop", "sid-ai/issue-655"] not in claude_calls()
        and (events().get("rq-verdict.json") or {}).get("kind") == "nudge"
        and events()["rq-verdict.json"]["branch"] == "ai/issue-655"
        and wake_mod.wakegate().get("656-656", {}).get("wakes") == 1,
    )

    # the woken event waits behind the live nudge, and the dead-session walk
    # frees the nudge when its session ends, so the continuation runs with no
    # stop of the nudge and no person act
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = json.dumps(
        [{"id": "sid-ai/issue-655", "kind": "background", "state": "done"}]
    )
    aged = inflight_mod.inflight()
    aged["ai/issue-655"]["since"] = int(time.time()) - 2 * 60 * 60
    common.store_json(state / "inflight.json", aged)
    spool_mod.sweep()
    check(
        "the waiting continuation runs after the dead-session walk frees the nudge",
        queued_event("rq-verdict").get("kind") == "nudge"
        and spawns()[-1]["argv"][2] == "ai/issue-655"
        and "reviewer verdict on pull request 656" in spawns()[-1]["argv"][-1],
    )
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = default_claude_sessions

    # the poll path frees nothing on the comments of the agent login: the
    # comment of the nudge that the poll reads stops no reviewer (issue 662)
    write_scenario(
        {
            "issues_list": [],
            "issues": {"661": {"index": 661, "body": ready_body()}},
            "pulls_list": [{"index": 660, "head": {"ref": "ai/issue-661"}}],
            "pulls": {
                "660": {
                    "head": {"ref": "ai/issue-661"},
                    "headSha": "poll660",
                    "body": "Closes #661",
                },
            },
            "comments": {
                "660": [
                    {
                        "id": 9001,
                        "author": AGENT,
                        "body": "the nudge closed its work on the pull request",
                    }
                ]
            },
        }
    )
    inflight_mod.take_slot("ai/issue-661", "s-661", "sid-661", 660)
    inflight_mod.take_slot("ai/review-660", "s-660", "sid-660", 660)
    fallback.poll_pull_comments(660, "ai/issue-661", False, {})
    check(
        "the poll path stops no reviewer on a comment of the agent login",
        "ai/review-660" in inflight_mod.inflight()
        and "ai/issue-661" in inflight_mod.inflight()
        and not [
            call for call in claude_calls() if call[:2] == ["stop", "sid-ai/review-660"]
        ],
    )


reviewer_requeue_rows()

# ------------------------------------------- commands and the held threads


def held_thread_rows() -> None:
    """The rows of the commands and the held threads."""
    global scenario

    # the human surface of the loop after issue #525: commands only. A plain
    # comment starts nothing, on an issue and on a pull request, with one
    # exception: the needs-owner label marks a thread that the loop stopped, and
    # the plain prose of a person continues it. The same comment resets the
    # wake bound and removes the label, and the label write of the reset runs
    # only when the entity holds the label (issue #582): the delivery and the
    # poll listing carry the state, so a comment on an entity that never
    # stopped costs no label write
    clear_spool()
    write_scenario(
        {
            "issues_list": [],
            "issues": {
                "96": {"index": 96, "body": ready_body()},
                "97": {"index": 97, "body": ready_body()},
            },
            "pulls_list": [],
            "pulls": {},
        }
    )
    write_calls = delivery_calls(
        lambda: event_rules.handle_payload(
            "issue_comment", comment_event(97, "a plain comment of a person"), "write-1"
        )
    )
    check(
        "a plain comment on an issue without the label writes no label removal",
        [call for call in write_calls if call[:2] == ["issues", "edit"]] == [],
    )
    event_rules.handle_payload(
        "issue_comment",
        comment_event(96, "I resolved the cause, go on", labels=["needs-owner"]),
        "held-1",
    )
    spool = events()
    check(
        "a plain comment on a needs-owner issue queues the leg and removes the label",
        spool.get("held-1.json", {}).get("kind") == "worker"
        and spool["held-1.json"]["branch"] == "ai/issue-96"
        and [
            "issues",
            "edit",
            "96",
            "--remove-labels",
            "needs-owner",
            "--repo",
            REPO,
        ]
        in tea_calls(),
    )
    clear_spool()

    # the plain continuation of a stopped thread keeps the gate (issue #851):
    # the needs-owner path is a plain start, so an unready brief parks it and
    # queues no leg, the same rule as the plain /loop comment
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["98"] = {
        "index": 98,
        "body": "## Problem\nNo readiness lines.\n",
    }
    write_scenario(scenario)
    parks = len(park_comments())
    event_rules.handle_payload(
        "issue_comment",
        comment_event(98, "the cause is resolved, go on", labels=["needs-owner"]),
        "held-3",
    )
    check(
        "a plain comment on a needs-owner issue with an unready brief parks it",
        len(events()) == 0 and len(park_comments()) == parks + 1,
    )
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["pulls_list"] = [{"index": 215, "head": {"ref": "ai/issue-96"}}]
    scenario["pulls"]["215"] = {"head": {"ref": "ai/issue-96"}, "body": "Closes #96"}
    write_scenario(scenario)
    event_rules.handle_payload(
        "issue_comment",
        comment_event(
            215, "the runner is fixed, continue", is_pr=True, labels=["needs-owner"]
        ),
        "held-2",
    )
    spool = events()
    check(
        "a plain comment on a needs-owner pull request queues the nudge",
        spool.get("held-2.json", {}).get("kind") == "nudge"
        and spool["held-2.json"]["branch"] == "ai/issue-96"
        and spool["held-2.json"]["entity"] == 215
        and "a bound of the loop had stopped" in spool["held-2.json"]["cause"],
    )
    check(
        "a plain comment on a needs-owner pull request removes the label",
        [
            "issues",
            "edit",
            "215",
            "--remove-labels",
            "needs-owner",
            "--repo",
            REPO,
        ]
        in tea_calls(),
    )
    write_calls = delivery_calls(
        lambda: event_rules.handle_payload(
            "issue_comment",
            comment_event(215, "another plain comment, the label is gone", is_pr=True),
            "write-2",
        )
    )
    check(
        "a plain comment on a pull request without the label writes no label removal",
        [call for call in write_calls if call[:2] == ["issues", "edit"]] == [],
    )

    # the poll fallback reads all open issues and parses the same human surface
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues_list"] = [
        {"index": 96, "labels": [{"name": "needs-owner"}]},
        {"index": 97, "labels": []},
    ]
    scenario["issues"]["96"]["comments"] = [
        {"id": 6, "author": "jracon", "body": "the answer of the person"}
    ]
    scenario["issues"]["97"]["comments"] = [
        {"id": 7, "author": "jracon", "body": "plain prose without a command"}
    ]
    scenario["pulls_list"] = []
    scenario["pulls"] = {}
    write_scenario(scenario)
    clear_spool()
    issue_calls = delivery_calls(fallback.poll)
    poll6 = queued_event("poll-6")
    check(
        "the poll continues a needs-owner issue from a plain comment",
        poll6.get("kind") == "worker" and poll6.get("branch") == "ai/issue-96",
    )
    check(
        "the poll removes the label of the needs-owner issue it continues",
        [
            "issues",
            "edit",
            "96",
            "--remove-labels",
            "needs-owner",
            "--repo",
            REPO,
        ]
        in issue_calls,
    )
    check(
        "the poll queues nothing for a plain comment on an issue without the label",
        events().get("poll-7.json") is None and processed("poll-7") is None,
    )
    check(
        "the poll writes no label removal for the comment without the label",
        not any(call[:3] == ["issues", "edit", "97"] for call in issue_calls),
    )

    # the bound reset keeps its shape (issue #582, acceptance criterion 3): the
    # comment clears the pair and removes the label of the waker, while the
    # label state of the entity gates the entity write alone
    wake_mod.wake_count(97, 96)
    write_calls = delivery_calls(
        lambda: event_rules.handle_payload(
            "issue_comment",
            comment_event(96, "a plain comment on a paired entity"),
            "write-3",
        )
    )
    check(
        "a comment on a paired entity without the label clears the pair and removes the waker label alone",
        wake_mod.wakegate().get("97-96") is None
        and [
            "issues",
            "edit",
            "97",
            "--remove-labels",
            "needs-owner",
            "--repo",
            REPO,
        ]
        in write_calls
        and not any(call[:3] == ["issues", "edit", "96"] for call in write_calls),
    )

    # the poll fallback reads the wake label of each open ai/ pull request
    # from the label state of its detail read (issue 1042, landing 2): the
    # forge may deliver no label change of a pull request in the issue shape
    # that the webhook reads, so the poll carries the wake of a verdict on
    # this path alone. The comment of the agent login frees nothing
    clear_spool()
    write_scenario(
        {
            "issues_list": [],
            "issues": {"98": {"index": 98, "body": ready_body()}},
            "pulls_list": [{"index": 216, "head": {"ref": "ai/issue-98"}}],
            "pulls": {
                "216": {
                    "head": {"ref": "ai/issue-98"},
                    "body": "Closes #98",
                    "labels": [{"name": wake_mod.WAKE_LABEL}],
                }
            },
            "comments": {"216": [{"id": 31, "author": AGENT, "body": "the verdict"}]},
        }
    )
    inflight_mod.take_slot("ai/review-216", "s-216", "sid-216", 216)
    fallback.poll()
    prc = queued_event("poll-wake-216-wake")
    check(
        "the poll wakes the worker of a reviewer verdict from the wake label of the pull request",
        prc.get("kind") == "nudge"
        and prc.get("branch") == "ai/issue-98"
        and prc.get("entity") == 216
        and prc.get("reason") == "wake of a reviewer verdict"
        and "reviewer verdict on pull request 216" in (prc.get("cause") or ""),
    )
    check(
        "the poll wake consume frees the reviewer slot and stops its session",
        ["stop", "sid-216"] in claude_calls(),
    )
    spool_mod.sweep()
    spool_mod.sweep()
    event_rules.handle_payload(
        "issue_comment", comment_event(216, "done", sender=AGENT, is_pr=True), "prc-r"
    )
    clear_spool()

    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["comments"]["216"].append(
        {"id": 32, "author": "jracon", "body": "/loop address the new finding"}
    )
    write_scenario(scenario)
    fallback.poll()
    check(
        "the poll starts no nudge for a command comment on the pull request",
        queued_event("poll-prc-32") == {},
    )
    clear_spool()

    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    # the label sits on the forge with no wake pair behind it, the shape that a
    # red-gate bound trip leaves (issue #582, acceptance criterion 2): the
    # removal below proves that the label state alone drives the write
    scenario["pulls"]["216"]["labels"] = [{"name": "needs-owner"}]
    scenario["comments"]["216"].append(
        {"id": 33, "author": "jracon", "body": "the runner is fixed, continue"}
    )
    write_scenario(scenario)
    prc_calls = delivery_calls(fallback.poll)
    prc = queued_event("poll-prc-33")
    check(
        "the poll continues a needs-owner pull request from a plain comment",
        prc.get("kind") == "nudge"
        and prc.get("branch") == "ai/issue-98"
        and "a bound of the loop had stopped" in (prc.get("cause") or ""),
    )
    check(
        "the poll removes the label of the needs-owner pull request it continues",
        [
            "issues",
            "edit",
            "216",
            "--remove-labels",
            "needs-owner",
            "--repo",
            REPO,
        ]
        in prc_calls,
    )
    # the tea stub applies the label write to the scenario, so the check above
    # holds only when the label read runs before the reset removes the label
    # (the first blocking finding of the review of pull request 553): a read
    # after the reset finds no label and queues nothing. The emptied label list
    # proves that the removal landed, and the queued nudge proves that the
    # decision read the state before the removal
    scenario_after = json.loads(scenario_file.read_text(encoding="utf-8"))
    check(
        "the label read of the continuation precedes the reset that removes the label",
        scenario_after["pulls"]["216"].get("labels") == []
        and prc.get("kind") == "nudge",
    )
    scenario = scenario_after
    scenario["comments"]["216"].append(
        {"id": 34, "author": "jracon", "body": "one more prose comment"}
    )
    write_scenario(scenario)
    plain_calls = delivery_calls(fallback.poll)
    check(
        "a second plain comment after the continuation starts nothing and writes no label removal",
        queued_event("poll-prc-34") == {}
        and not any(call[:3] == ["issues", "edit", "216"] for call in plain_calls),
    )


held_thread_rows()

# ------------------------------------------------------- the serving trunk


# a project names its trunks in the git config of its clone (issue 640, the
# owner ruling on the surface): the multi-valued key project.trunks, the
# first value the primary. Minecraft_Recomposed holds
# 1.0.0/jarmod/trunk as the default branch and 1.0.0/native/trunk beside
# it, so it names both. The projectBase record of a branch selects another
# member of the set for the legs of that branch, and the sweep verifies
# each named trunk after the fetch. A project that names no trunk keeps
# the single-trunk shape of a repository whose default branch is its
# trunk. The git stub answers the config reads from the scenario file, so
# this section writes the set and the records through write_git_config.
# The rows sit inside one function, because the type checker of the gate
# bounds the code paths of the module body, and the wake rows before them
# took the same shape for the same bound
def trunk_rows() -> None:
    """The rows of the per-project trunk set: one trunk, no trunk, several
    trunks, the record selection, and the guards of the sweep.
    """
    clear_spool()
    write_scenario(
        {
            "issues_list": [],
            "issues": {
                "170": {"index": 170, "body": ready_body()},
                "171": {"index": 171, "body": ready_body()},
                "172": {"index": 172, "body": ready_body()},
                "173": {"index": 173, "body": ready_body()},
                "174": {"index": 174, "body": ready_body()},
                "175": {"index": 175, "body": ready_body()},
                "176": {"index": 176, "body": ready_body()},
                "177": {"index": 177, "body": ready_body()},
            },
            "pulls_list": [],
            "pulls": {},
        }
    )

    # a project with one trunk, the migration shape of an instance that served
    # one non-default trunk through the retired knob
    write_git_config({"project.trunks": ["1.0.0/native/trunk"]})
    loop_comment(170, "serve the native trunk", delivery="trunk-1")
    spool_mod.sweep()
    worker = spawns()[-1]
    worker_text = worker["argv"][-1]
    check(
        "a worker spawn of a named trunk starts the branch at the trunk",
        worker["argv"][2] == "ai/issue-170"
        and worker["argv"][worker["argv"].index("--verified-trunk") + 1]
        == "1.0.0/native/trunk"
        and "--from" not in worker["argv"],
    )
    check(
        "the worker prompt of a named trunk reads the trunk at every point",
        "The serving trunk of this leg is 1.0.0/native/trunk" in worker_text
        and "origin/1.0.0/native/trunk" in worker_text
        and "tea pulls create --base 1.0.0/native/trunk" in worker_text
        and "against the default branch" not in worker_text,
    )
    check(
        "the sweep verified the named trunk against the fetched clone",
        any(
            call[:4]
            == [
                "rev-parse",
                "--verify",
                "--quiet",
                "refs/remotes/origin/1.0.0/native/trunk",
            ]
            for call in git_calls()
        ),
    )

    inflight_mod.release_entity(170)
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["pulls_list"] = [{"index": 230, "head": {"ref": "ai/issue-170"}}]
    scenario["pulls"]["230"] = {"head": {"ref": "ai/issue-170"}, "body": "Closes #170"}
    write_scenario(scenario)
    loop_comment(170, "go on with the trunk", delivery="trunk-2")
    spool_mod.sweep()
    nudge = spawns()[-1]
    check(
        "the nudge prompt of a named trunk names the trunk for the catch-up merge",
        nudge["argv"][2] == "ai/issue-170"
        and "origin/1.0.0/native/trunk" in nudge["argv"][-1]
        and "--from" not in nudge["argv"]
        and "--base" not in nudge["argv"][-1],
    )
    inflight_mod.release_entity(230)

    code, printed, err = run_prompt("worker", "171")
    check(
        "the prompt command prints the trunk sentences of a hand spawn",
        code == 0
        and err == prompt_naming_line()
        and "serving trunk of this leg is 1.0.0/native/trunk" in printed
        and "tea pulls create --base 1.0.0/native/trunk" in printed,
    )

    # the stale-base guard under a named set: the report names the origin side
    # of every named trunk, the bases the fetch was to verify
    write_git_config({"project.trunks": ["1.0.0/native/trunk", "1.0.0/jarmod/trunk"]})
    os.environ["DISPATCHER_TEST_GIT_FAIL"] = "fetch"
    loop_comment(172, "work while offline", delivery="trunk-3")
    spool_mod.sweep()
    comment_bodies = [
        " ".join(call[3:]) for call in tea_calls() if call[:2] == ["comments", "add"]
    ]
    check(
        "the stale-base report under a named set names the named trunks",
        (state / "failed" / "trunk-3.json").exists()
        and "172" in comment_bodies[-1]
        and "the origin of the named trunks (1.0.0/native/trunk, 1.0.0/jarmod/trunk)"
        in comment_bodies[-1]
        and "origin main" not in comment_bodies[-1],
    )
    os.environ.pop("DISPATCHER_TEST_GIT_FAIL")

    # a project that names no trunk keeps the single-trunk shape, and the
    # ruled route of issue #637 holds: the worker spawn names the default
    # branch that origin/HEAD holds in the clone as a base that rule 4
    # verified, so the project tool runs no fetch of its own inside the
    # sandbox tier
    write_git_config({})
    loop_comment(171, "and now the default trunk", delivery="trunk-4")
    spool_mod.sweep()
    plain = spawns()[-1]
    check(
        "a project with no named trunk passes the default branch as the verified trunk",
        plain["argv"][2] == "ai/issue-171"
        and plain["argv"][plain["argv"].index("--verified-trunk") + 1] == "main"
        and "--from" not in plain["argv"]
        and "against the default branch with tea pulls create" in plain["argv"][-1]
        and "serving trunk" not in plain["argv"][-1],
    )
    inflight_mod.release_entity(171)

    # a project with several trunks, the shape of Minecraft_Recomposed: the
    # primary trunk serves a leg that names no other, the projectBase record
    # of a branch names the selection, and a record outside the set is a base
    # of another kind and selects nothing
    write_git_config({"project.trunks": ["1.0.0/native/trunk", "1.0.0/jarmod/trunk"]})
    loop_comment(173, "a fresh branch of the project", delivery="trunk-5")
    spool_mod.sweep()
    primary = spawns()[-1]
    check(
        "an unnamed selection takes the primary trunk",
        primary["argv"][2] == "ai/issue-173"
        and primary["argv"][primary["argv"].index("--verified-trunk") + 1]
        == "1.0.0/native/trunk",
    )
    inflight_mod.release_entity(173)

    write_git_config(
        {
            "project.trunks": ["1.0.0/native/trunk", "1.0.0/jarmod/trunk"],
            "branch.ai/issue-174.projectBase": ["1.0.0/jarmod/trunk"],
        }
    )
    loop_comment(174, "work on the jarmod surface", delivery="trunk-7")
    spool_mod.sweep()
    named = spawns()[-1]
    check(
        "a branch record names the selection of a fresh worker leg",
        named["argv"][2] == "ai/issue-174"
        and named["argv"][named["argv"].index("--verified-trunk") + 1]
        == "1.0.0/jarmod/trunk"
        and "tea pulls create --base 1.0.0/jarmod/trunk" in named["argv"][-1]
        and "origin/1.0.0/jarmod/trunk" in named["argv"][-1]
        and "1.0.0/native/trunk" not in named["argv"][-1],
    )
    inflight_mod.release_entity(174)

    # the record keeps selecting for the continuation legs of the branch: the
    # nudge leg of a branch whose record names the jarmod trunk catches up
    # against jarmod, whatever the primary trunk is
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["pulls_list"] = [
        {"index": 230, "head": {"ref": "ai/issue-170"}},
        {"index": 231, "head": {"ref": "ai/issue-174"}},
    ]
    scenario["pulls"]["231"] = {"head": {"ref": "ai/issue-174"}, "body": "Closes #174"}
    write_scenario(scenario)
    event_rules.handle_payload(
        "issue_comment",
        comment_event(231, "/loop continue on the jarmod surface", is_pr=True),
        "trunk-6",
    )
    spool_mod.sweep()
    recorded = spawns()[-1]
    check(
        "the nudge leg of a recorded branch catches up against the selected trunk",
        recorded["argv"][2] == "ai/issue-174"
        and "origin/1.0.0/jarmod/trunk" in recorded["argv"][-1]
        and "1.0.0/native/trunk" not in recorded["argv"][-1]
        and "--from" not in recorded["argv"],
    )
    inflight_mod.release_entity(231)
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["pulls_list"] = [{"index": 230, "head": {"ref": "ai/issue-170"}}]
    write_scenario(scenario)

    write_git_config(
        {
            "project.trunks": ["1.0.0/native/trunk", "1.0.0/jarmod/trunk"],
            "branch.ai/issue-175.projectBase": ["1.0.0/jarmod/area/ui"],
        }
    )
    loop_comment(175, "a branch of another kind", delivery="trunk-8")
    spool_mod.sweep()
    outside = spawns()[-1]
    check(
        "a projectBase outside the set selects nothing",
        outside["argv"][2] == "ai/issue-175"
        and outside["argv"][outside["argv"].index("--verified-trunk") + 1]
        == "1.0.0/native/trunk",
    )
    inflight_mod.release_entity(175)

    # a named trunk that no remote ref holds is a defect of the set: the event
    # fails loudly, the comment names the trunk and the config key, and no
    # spawn happens
    os.environ["DISPATCHER_TEST_GIT_FAIL"] = "rev-parse"
    loop_comment(176, "work on a set with a ghost", delivery="trunk-9")
    spawns_before = len(spawns())
    spool_mod.sweep()
    comment_bodies = [
        " ".join(call[3:]) for call in tea_calls() if call[:2] == ["comments", "add"]
    ]
    check(
        "a named trunk with no remote ref fails the event and names the trunk",
        (state / "failed" / "trunk-9.json").exists()
        and len(spawns()) == spawns_before
        and "176" in comment_bodies[-1]
        and "1.0.0/native/trunk" in comment_bodies[-1]
        and "project.trunks" in comment_bodies[-1]
        and "jracon" in comment_bodies[-1],
    )
    os.environ.pop("DISPATCHER_TEST_GIT_FAIL")
    write_git_config({})

    # a clone whose origin/HEAD answers nothing names no trunk: the spawn then
    # passes no base, and the project tool keeps its own stale-base guard
    os.environ["DISPATCHER_TEST_GIT_ORIGIN_HEAD"] = ""
    loop_comment(172, "no origin head", delivery="trunk-10")
    spool_mod.sweep()
    bare = spawns()[-1]
    check(
        "a clone with no origin/HEAD names no verified trunk",
        bare["argv"][2] == "ai/issue-172"
        and "--verified-trunk" not in bare["argv"]
        and "--from" not in bare["argv"],
    )
    os.environ.pop("DISPATCHER_TEST_GIT_ORIGIN_HEAD")
    inflight_mod.release_entity(172)

    # a named trunk set on a clone whose origin/HEAD answers nothing (issue
    # 792): the selection can be the default branch of the repository, the
    # Minecraft_Recomposed shape of machine decision 30, so the trunk
    # sentences name the failed read and claim no difference that the clone
    # did not prove. Every action of the prompt keeps naming the trunk: the
    # spawn base, the pull request base, and the catch-up target
    write_git_config(
        {
            "project.trunks": ["1.0.0/native/trunk", "1.0.0/jarmod/trunk"],
            "branch.ai/issue-177.projectBase": ["1.0.0/jarmod/trunk"],
        }
    )
    os.environ["DISPATCHER_TEST_GIT_ORIGIN_HEAD"] = ""
    loop_comment(177, "work with no origin head", delivery="trunk-11")
    spool_mod.sweep()
    unread = spawns()[-1]
    unread_text = unread["argv"][-1]
    check(
        "a named trunk set on a clone with no origin/HEAD names the failed read, not a false difference",
        unread["argv"][2] == "ai/issue-177"
        and "The serving trunk of this leg is 1.0.0/jarmod/trunk" in unread_text
        and "origin/1.0.0/jarmod/trunk" in unread_text
        and "tea pulls create --base 1.0.0/jarmod/trunk" in unread_text
        and "answered nothing" in unread_text
        and "not the default branch" not in unread_text
        and unread["argv"][unread["argv"].index("--verified-trunk") + 1]
        == "1.0.0/jarmod/trunk",
    )
    os.environ.pop("DISPATCHER_TEST_GIT_ORIGIN_HEAD")
    inflight_mod.release_entity(177)
    write_git_config({})


trunk_rows()


# ------------------------------------------- the release of a crashed leg


def crash_release_rows() -> None:
    """The rows of the release of a crashed leg."""
    global scenario

    # a crashed leg releases its entry before the ttl (issue #605): the sweep
    # reads the state of the recorded session from `claude agents --json --all`,
    # and a session that the harness reports ended frees the branch at once, so
    # a leg that dies with no comment holds the commands of its entity for one
    # sweep pass, not two hours. The stub listing carries one state word per
    # session, the shape that the harness documents for every background entry
    clear_spool()
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["65"] = {"index": 65, "body": ready_body(), "comments": []}
    scenario["issues"]["66"] = {"index": 66, "body": ready_body(), "comments": []}
    scenario["pulls_list"] = []
    scenario["pulls"] = {}
    write_scenario(scenario)

    # the entry records the kind of its leg, so the liveness read of a later
    # sweep knows the park wait of a windowed leg (issue #505)
    loop_comment(66, "a windowed crash row", delivery="crash-w", watched=True)
    spool_mod.sweep()
    check(
        "the in-flight entry of a windowed spawn carries the windowed mark",
        spawns()[-1]["argv"][2] == "ai/issue-66"
        and inflight_mod.inflight().get("ai/issue-66", {}).get("windowed") is True,
    )
    inflight_mod.release_entity(66)

    loop_comment(65, "the first leg", delivery="crash-1")
    spool_mod.sweep()
    entry = inflight_mod.inflight().get("ai/issue-65")
    check(
        "the in-flight entry of a plain spawn carries no windowed mark",
        entry is not None
        and entry.get("session_id") == "sid-ai/issue-65"
        and entry.get("windowed") is False,
    )

    # the session of the entry works: a later command of a person queues and
    # waits in the spool, the incident shape of issue #605
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = json.dumps(
        [
            {
                "id": "sid-ai/issue-65",
                "kind": "background",
                "name": "genixis-test: ai/issue-65",
                "state": "working",
            }
        ]
    )
    spawns_before = len(spawns())
    loop_comment(65, "go on after the crash", delivery="crash-2")
    spool_mod.sweep()
    check(
        "a queued command waits while the session of the entry works",
        "crash-2.json" in events() and len(spawns()) == spawns_before,
    )

    # the session ends with no comment: the next sweep releases the entry and
    # runs the queued command, inside the ttl and with one liveness read
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = json.dumps(
        [
            {
                "id": "sid-ai/issue-65",
                "kind": "background",
                "name": "genixis-test: ai/issue-65",
                "state": "stopped",
            }
        ]
    )
    claude_before = len(claude_calls())
    inflight = inflight_mod.inflight()
    inflight["ai/issue-65"]["since"] = int(time.time()) - 300
    common.store_json(state / "inflight.json", inflight)
    spool_mod.sweep()
    check(
        "a session that ended with no comment frees the branch inside the ttl",
        len(spawns()) == spawns_before + 1
        and processed("crash-2") is not None
        and "ai/issue-65" in inflight_mod.inflight()
        and ["agents", "--json", "--all"] in claude_calls()[claude_before:]
        and ["stop", "sid-ai/issue-65"] in claude_calls()[claude_before:],
    )
    inflight_mod.release_entity(65)

    # the state words rule the release: a plain leg ends with the turn, so done
    # also releases it; a windowed leg holds on done, because its park question
    # waits for the answer of the owner. A read that answers no state word, and
    # an entry that no listing or no id names, hold the entry, so the ttl stays
    # the backstop of the liveness rule

    def holds_entry(listing, windowed=False, session_id="sid-62", unmarked=False):
        """claim_slot of one fresh entry whose session the stub listing names:
        True when the entry holds, so the sweep must wait for the leg. An
        unmarked entry carries no windowed key, the shape that the code before
        issue #605 wrote, so its kind is unknown.
        """
        inflight_mod.take_slot("ai/issue-62", "s-62", session_id, 62, windowed)
        if unmarked:
            inflight = inflight_mod.inflight()
            inflight["ai/issue-62"].pop("windowed")
            common.store_json(state / "inflight.json", inflight)
        os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = listing
        return not inflight_mod.claim_slot("ai/issue-62")

    check(
        "a plain entry holds while its session works or waits on a person",
        holds_entry(
            json.dumps([{"id": "sid-62", "kind": "background", "state": "working"}])
        )
        and holds_entry(
            json.dumps([{"id": "sid-62", "kind": "background", "state": "blocked"}])
        ),
    )
    check(
        "a plain entry releases on done, failed, and stopped",
        not holds_entry(
            json.dumps([{"id": "sid-62", "kind": "background", "state": "done"}])
        )
        and not holds_entry(
            json.dumps([{"id": "sid-62", "kind": "background", "state": "failed"}])
        )
        and not holds_entry(
            json.dumps([{"id": "sid-62", "kind": "background", "state": "stopped"}])
        ),
    )
    check(
        "a windowed entry holds on done, the park wait of its leg",
        holds_entry(
            json.dumps([{"id": "sid-62", "kind": "background", "state": "done"}]),
            windowed=True,
        ),
    )
    check(
        "a windowed entry releases on failed and stopped",
        not holds_entry(
            json.dumps([{"id": "sid-62", "kind": "background", "state": "failed"}]),
            windowed=True,
        )
        and not holds_entry(
            json.dumps([{"id": "sid-62", "kind": "background", "state": "stopped"}]),
            windowed=True,
        ),
    )
    check(
        "a listing without a state word holds the entry",
        holds_entry(json.dumps([{"id": "sid-62", "kind": "background"}])),
    )
    check(
        "a listing that names no matching session holds the entry",
        holds_entry(
            json.dumps([{"id": "other", "kind": "background", "state": "done"}])
        ),
    )
    check(
        "a listing that answers no json holds the entry",
        holds_entry(""),
    )
    check(
        "an entry with no session id holds, whatever the listing says",
        holds_entry(
            json.dumps([{"id": "s-62", "kind": "background", "state": "done"}]),
            session_id="",
        ),
    )
    check(
        "an entry with no windowed mark holds on done, the shape before the mark",
        holds_entry(
            json.dumps([{"id": "sid-62", "kind": "background", "state": "done"}]),
            unmarked=True,
        ),
    )
    check(
        "an entry with no windowed mark releases on failed and stopped",
        not holds_entry(
            json.dumps([{"id": "sid-62", "kind": "background", "state": "failed"}]),
            unmarked=True,
        )
        and not holds_entry(
            json.dumps([{"id": "sid-62", "kind": "background", "state": "stopped"}]),
            unmarked=True,
        ),
    )
    inflight_mod.release_inflight("ai/issue-62")

    # the owner release step (issue #605): one command frees a held entry at
    # once, whatever its session does, stops the session of the leg, and starts
    # no leg and no comment, so it wakes nothing
    spawns_before = len(spawns())
    comments_before = len(
        [call for call in tea_calls() if call[:2] == ["comments", "add"]]
    )
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = json.dumps(
        [{"id": "sid-63", "kind": "background", "state": "working"}]
    )
    inflight_mod.take_slot("ai/issue-63", "s-63", "sid-63", 63)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = dispatcher.main(["dispatcher.py", "release", "ai/issue-63"])
    check(
        "the release command frees a held entry at once and stops its session",
        code == 0
        and "ai/issue-63" not in inflight_mod.inflight()
        and ["stop", "sid-63"] in claude_calls()
        and "released the entry of ai/issue-63" in out.getvalue()
        and len(spawns()) == spawns_before
        and len([call for call in tea_calls() if call[:2] == ["comments", "add"]])
        == comments_before,
    )
    # issue 767: both answers of the release command name the state directory
    # that it read, so a hand run that names no instance stays visible. The
    # harness state directory stands for the directory of a second instance,
    # because the command reads it through DISPATCHER_STATE_DIR alone
    check(
        "the release answer of a freed entry names the state directory it read",
        f"in the state directory {state}" in out.getvalue(),
    )
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = dispatcher.main(["dispatcher.py", "release", "ai/issue-64"])
    check(
        "the release command of a free branch answers 1 and changes nothing",
        code == 1
        and "no in-flight entry" in out.getvalue()
        and len(spawns()) == spawns_before,
    )
    check(
        "the release answer of a free branch names the state directory it read",
        f"in the state directory {state}" in out.getvalue(),
    )
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = default_claude_sessions


crash_release_rows()

# ------------------------------------------------------- the stall release
# (issue #665): a plain session that the harness reports working with no
# transcript write past the stall grace releases its entry with one comment
# on its entity, below the ttl, and the queued command runs on the same
# pass. The transcript of the session is the progress signal, so a live leg
# on a long step keeps its budget, and the rows below hold every shape that
# the grace cannot judge: a fresh transcript, no transcript, no record, a
# session that waits on a person, a windowed entry, an entry with no mark,
# and an entry with no entity


def posted_comments() -> list:
    """The bodies of the comments that the dispatcher posted, in order."""
    return [
        call[3]
        for call in tea_calls()
        if call[:2] == ["comments", "add"] and len(call) > 3
    ]


# --------------------------------------------------------- the plan labels


def plan_label_rows() -> None:
    """The rows of the plan label family (issue 996)."""
    global scenario

    clear_spool()
    # the plan tree of the stub home: the file check of the spawn resolves
    # the directory the loader of the project tool reads, so one plan file
    # models a deployed plan, and a label that names no file of the tree
    # models a label set with no plan behind it
    plan_dir = home / ".config" / "project" / "plans"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / "claude.json").write_text("{}\n", encoding="utf-8")
    (plan_dir / "zai.json").write_text("{}\n", encoding="utf-8")

    scenario = {
        "issues_list": [{"index": 170}, {"index": 171}],
        "issues": {
            "170": {
                "index": 170,
                "body": ready_body(),
                "labels": [{"name": "plan/claude"}],
                "comments": [],
            },
            "171": {"index": 171, "body": ready_body(), "comments": []},
        },
        "pulls_list": [],
        "pulls": {},
    }
    write_scenario(scenario)

    # the labeled issue spawns its worker under the named plan, and the
    # session record of the branch names the plan
    loop_comment(170, "the labeled run", delivery="pl-1")
    spool_mod.sweep()
    labeled = spawns()[-1]
    check(
        "a worker leg of an issue that holds a plan label spawns under the named plan",
        labeled["argv"][2] == "ai/issue-170"
        and labeled["argv"][labeled["argv"].index("--plan") + 1] == "claude"
        and sessions.branch_sessions().get("ai/issue-170", {}).get("plan") == "claude",
    )
    inflight_mod.release_entity(170)

    # an entity without a label of the family runs under the plan knob of
    # the role: the patch proves the spawn reads the knob, not the code
    # default alone
    setattr(spawning, "WORKER_PLAN", "stub-worker")
    loop_comment(171, "the unlabeled run", delivery="pl-2")
    spool_mod.sweep()
    unlabeled = spawns()[-1]
    check(
        "a worker leg of an issue with no plan label spawns under the plan knob",
        unlabeled["argv"][2] == "ai/issue-171"
        and unlabeled["argv"][unlabeled["argv"].index("--plan") + 1] == "stub-worker"
        and sessions.branch_sessions().get("ai/issue-171", {}).get("plan")
        == "stub-worker",
    )
    inflight_mod.release_entity(171)
    setattr(spawning, "WORKER_PLAN", "zai")

    # the copy resume of a changed plan (issue 1042, landing 4): a record
    # that names another plan resumes anyway, the spawn passes the recorded
    # uuid with the plan of the label, and the envelope of the copy records
    # its own uuid, so the record of the branch names the id of the copy
    # and its new plan
    transcript_dir = home / ".claude" / "projects" / "-nowhere"
    transcript_dir.mkdir(parents=True, exist_ok=True)
    (transcript_dir / "uuid-old-session.jsonl").write_text("{}\n", encoding="utf-8")
    (transcript_dir / "uuid-ai-issue-170.jsonl").write_text("{}\n", encoding="utf-8")
    sessions.record_session(
        "ai/issue-170", "uuid-old-session", "/nowhere", False, plan="zai"
    )
    loop_comment(170, "the plan switched under the label", delivery="pl-3")
    spool_mod.sweep()
    switched = spawns()[-1]
    check(
        "a leg whose recorded session ran under another plan resumes it as a copy",
        switched["argv"][2] == "ai/issue-170"
        and switched["argv"][switched["argv"].index("--plan") + 1] == "claude"
        and switched["argv"][switched["argv"].index("--resume") + 1]
        == "uuid-old-session"
        and "continues the recorded session" in switched["argv"][-1]
        and "first entity read of this leg" not in switched["argv"][-1]
        and sessions.branch_sessions().get("ai/issue-170", {}).get("uuid")
        == "uuid-ai-issue-170"
        and sessions.branch_sessions().get("ai/issue-170", {}).get("plan") == "claude",
    )
    inflight_mod.release_entity(170)

    # a record of the same plan resumes: the record of the fresh spawn
    # named its plan, so the next leg of the same plan continues the session
    loop_comment(170, "the same plan again", delivery="pl-3b")
    spool_mod.sweep()
    resumed = spawns()[-1]
    check(
        "a leg whose recorded session ran under the same plan resumes it",
        resumed["argv"][resumed["argv"].index("--resume") + 1] == "uuid-ai-issue-170",
    )
    inflight_mod.release_entity(170)

    # the reviewer leg reads the label of its pull request, and the nudge
    # leg of the same pull request keeps the plan of its issue: the pull
    # holds plan/zai and the issue holds plan/claude, so each leg of the
    # pair proves its own ruling entity
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["pulls_list"] = [
        {"index": 180, "head": {"ref": "ai/issue-170"}, "body": "Closes #170"}
    ]
    scenario["pulls"]["180"] = {
        "index": 180,
        "head": {"ref": "ai/issue-170"},
        "headSha": "abc123",
        "body": "Closes #170",
        "labels": [{"name": "plan/zai"}],
    }
    write_scenario(scenario)
    event_rules.handle_payload(
        "pull_request",
        pr_event("synchronized", 180, "ai/issue-170", "Closes #170"),
        "pl-4",
    )
    spool_mod.sweep()
    reviewer = spawns()[-1]
    check(
        "a reviewer leg of a pull request that holds a plan label runs under it",
        reviewer["argv"][2] == "ai/review-180"
        and reviewer["argv"][reviewer["argv"].index("--plan") + 1] == "zai",
    )
    inflight_mod.release_entity(180)
    loop_comment(170, "more work through the pull request", delivery="pl-5")
    spool_mod.sweep()
    nudge = spawns()[-1]
    check(
        "a nudge leg of a labeled pull request keeps the plan of its issue",
        nudge["argv"][2] == "ai/issue-170"
        and nudge["argv"][nudge["argv"].index("--plan") + 1] == "claude",
    )
    inflight_mod.release_entity(180)

    # a label that names no plan file fails the event: the standing failure
    # comment of a failed spawn carries the cause, and no spawn happened
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["pulls_list"] = []
    scenario["pulls"] = {}
    scenario["issues"]["171"]["labels"] = [{"name": "plan/nosuch"}]
    write_scenario(scenario)
    spawns_before = len(spawns())
    comments_before = len(posted_comments())
    loop_comment(171, "the label names no plan", delivery="pl-6")
    spool_mod.sweep()
    failure_body = posted_comments()[-1]
    check(
        "a label that names no plan file fails the event with the failure comment",
        len(spawns()) == spawns_before
        and len(posted_comments()) == comments_before + 1
        and (state / "failed" / "pl-6.json").exists()
        and failure_body.startswith("dispatcher: the worker leg on ai/issue-171 failed")
        and "plan/nosuch" in failure_body
        and "names no plan file" in failure_body,
    )

    # a leg writes under the tea login that the host answers, so a login other
    # than the agent login refuses the spawn and names it (issue 1085). A read
    # that fails refuses too
    for delivery, login, named in (
        ("pl-6a", "dispatcher-bot", "answers the login dispatcher-bot"),
        ("pl-6b", "", "answers no login"),
    ):
        scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
        scenario["issues"]["171"]["labels"] = []
        scenario["whoami"] = login
        write_scenario(scenario)
        spawns_before = len(spawns())
        loop_comment(171, "the host login is wrong", delivery=delivery)
        spool_mod.sweep()
        failure_body = posted_comments()[-1]
        check(
            f"a spawn under a host login that {named} is refused",
            len(spawns()) == spawns_before
            and (state / "failed" / f"{delivery}.json").exists()
            and named in failure_body
            and "a leg writes under claude-bot alone" in failure_body,
        )
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    del scenario["whoami"]
    write_scenario(scenario)

    # the plan label starts nothing on the webhook path: a set and a clear
    # of a family label yield no status edge, and the label state is
    # recorded for the diff either way
    event_rules.handle_payload("issues", label_event(171, ["plan/claude"]), "pl-7a")
    event_rules.handle_payload(
        "issues",
        label_event(171, [], sender="jracon", action="label_cleared"),
        "pl-7b",
    )
    check(
        "a plan label change starts no leg on the webhook path",
        "pl-7a.json" not in events()
        and "pl-7b.json" not in events()
        and label_state(171) == [],
    )

    # the plan label starts nothing on the poll path: the diff of the label
    # state reads no edge in a family label, whatever sets or clears it, and
    # the start of a person beside the plan label spawns under the named plan
    clear_spool()
    (state / "poll-cursor.json").unlink(missing_ok=True)
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues_list"] = [{"index": 171}, {"index": 172}]
    scenario["issues"]["171"]["labels"] = [{"name": "plan/claude"}]
    scenario["issues"]["172"] = {
        "index": 172,
        "body": ready_body(),
        "labels": [{"name": "plan/claude"}],
        "comments": [],
    }
    write_scenario(scenario)
    fallback.poll()
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["171"]["labels"] = []
    scenario["issues"]["172"]["comments"].append(
        {"id": 55, "author": "jracon", "body": "the words of the comment name no start"}
    )
    scenario["issues"]["172"]["labels"] = [
        {"name": "plan/claude"},
        {"name": event_rules.READY_LABEL},
    ]
    write_scenario(scenario)
    spawns_before = len(spawns())
    fallback.poll()
    polled = spawns()[-1]
    check(
        "a plan label change starts no leg on the poll path, and a start on a labeled issue spawns under the named plan",
        len(spawns()) == spawns_before + 1
        and len(events()) == 0
        and label_state(171) == []
        and polled["argv"][2] == "ai/issue-172"
        and polled["argv"][polled["argv"].index("--plan") + 1] == "claude",
    )
    inflight_mod.release_entity(172)
    clear_spool()


plan_label_rows()


def stall_release_rows() -> None:
    """The rows of the stall release."""
    global scenario

    def stall_transcript(number: int, age: float) -> Path:
        """The transcript of the recorded session of branch ai/issue-<number>,
        written with its mtime age seconds in the past, the way the harness
        appends to a transcript as the session works. The path comes back, so a
        row can re-age the file or remove it.
        """
        path = (
            home / ".claude" / "projects" / "-nowhere" / f"uuid-ai-issue-{number}.jsonl"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[]\n", encoding="utf-8")
        past = time.time() - age
        os.utime(path, (past, past))
        return path

    def stall_setup(number: int, windowed=False, entity=None) -> Path:
        """One fresh entry of branch ai/issue-<number>, with the session record
        and the stale transcript of the session. The entry is fresh, so a
        release past the grace reads the transcript and not the start time. The
        entity rides the argument, so every row names its entity and the row
        that pins the entity-less shape passes None.
        """
        branch = f"ai/issue-{number}"
        inflight_mod.take_slot(branch, f"s-{number}", f"sid-{number}", entity, windowed)
        sessions.record_session(
            branch, f"uuid-ai-issue-{number}", "/nowhere", False, plan="zai"
        )
        return stall_transcript(number, 2000)

    def holds_stall(number: int, listing: str) -> bool:
        """claim_slot of the entry that stall_setup took: True when the entry
        holds, so the grace judged no stall.
        """
        os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = listing
        return not inflight_mod.claim_slot(f"ai/issue-{number}")

    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["71"] = {"index": 71, "body": ready_body()}
    write_scenario(scenario)
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = json.dumps(
        [{"id": "sid-71", "kind": "background", "state": "working"}]
    )
    inflight_mod.take_slot("ai/issue-71", "s-71", "sid-71", 71)
    loop_comment(71, "the first command", delivery="stall-1")
    loop_comment(71, "the second command", delivery="stall-2")
    stall_two = processed("stall-2") or {}
    joined_log = " ".join(log_messages)
    check(
        "a superseded delivery names the pending delivery that kept the spool",
        all(
            [
                stall_two.get("superseded") is True,
                stall_two.get("superseded_by") == "stall-1",
                inflight_mod.inflight()["ai/issue-71"].get("superseded_deliveries")
                == ["stall-2"],
                "delivery stall-2 for branch ai/issue-71 is superseded: the pending "
                "delivery stall-1" in joined_log,
            ]
        ),
    )

    sessions.record_session(
        "ai/issue-71", "uuid-ai-issue-71", "/nowhere", False, plan="zai"
    )
    stall_transcript(71, 2000)
    spawns_before = len(spawns())
    comments_before = len(posted_comments())
    claude_before = len(claude_calls())
    spool_mod.sweep()
    stall_body = posted_comments()[-1]
    check(
        "a stalled plain session releases with one block comment and runs the queued command",
        all(
            [
                len(spawns()) == spawns_before + 1,
                processed("stall-1") is not None,
                inflight_mod.inflight()["ai/issue-71"].get("session_id")
                == "sid-ai/issue-71",
                ["stop", "sid-71"] in claude_calls()[claude_before:],
                len(posted_comments()) == comments_before + 1,
                stall_body.startswith("The leg session "),
                "sid-71" in stall_body,
                "stall grace" in stall_body,
                "stall-2" in stall_body,
            ]
        ),
    )

    # the stall report rides the login of the dispatcher: the self-trigger
    # rule of both paths must skip it, because the replacement leg of the
    # entity holds the slot after the same pass, and a release would stop its
    # session
    inflight_mod.take_slot("ai/issue-71", "s-71", "sid-71", 71)
    claude_before = len(claude_calls())
    event_rules.handle_payload(
        "issue_comment", comment_event(71, stall_body, sender=AGENT), "stall-3"
    )
    check(
        "a stall report that the receiver reads releases nothing and stops no session",
        all(
            [
                "ai/issue-71" in inflight_mod.inflight(),
                ["stop", "sid-71"] not in claude_calls()[claude_before:],
            ]
        ),
    )
    inflight_mod.release_entity(71)

    clear_spool()
    (state / "poll-cursor.json").unlink(missing_ok=True)
    write_scenario(
        {
            "issues_list": [{"index": 71}],
            "issues": {
                "71": {
                    "index": 71,
                    "comments": [{"id": 21, "author": AGENT, "body": stall_body}],
                }
            },
            "pulls_list": [],
            "pulls": {},
        }
    )
    inflight_mod.take_slot("ai/issue-71", "s-71", "sid-71", 71)
    claude_before = len(claude_calls())
    fallback.poll()
    check(
        "a stall report that the poll reads releases nothing and stops no session",
        all(
            [
                "ai/issue-71" in inflight_mod.inflight(),
                ["stop", "sid-71"] not in claude_calls()[claude_before:],
            ]
        ),
    )
    inflight_mod.release_entity(71)
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = default_claude_sessions

    stall_setup(72, entity=72)
    stall_transcript(72, 60)
    check(
        "a plain entry whose transcript is fresh holds, the long step of a live leg",
        holds_stall(
            72,
            json.dumps([{"id": "sid-72", "kind": "background", "state": "working"}]),
        ),
    )
    inflight_mod.release_inflight("ai/issue-72")

    inflight_mod.take_slot("ai/issue-73", "s-73", "sid-73", 73)
    sessions.record_session(
        "ai/issue-73", "uuid-ai-issue-73", "/nowhere", False, plan="zai"
    )
    check(
        "a plain entry whose transcript the read cannot find holds",
        holds_stall(
            73,
            json.dumps([{"id": "sid-73", "kind": "background", "state": "working"}]),
        ),
    )
    inflight_mod.release_inflight("ai/issue-73")

    inflight_mod.take_slot("ai/issue-74", "s-74", "sid-74", 74)
    check(
        "a plain entry whose branch holds no session record holds",
        holds_stall(
            74,
            json.dumps([{"id": "sid-74", "kind": "background", "state": "working"}]),
        ),
    )
    inflight_mod.release_inflight("ai/issue-74")

    stall_setup(75, entity=75)
    check(
        "a plain entry whose session waits on a person holds, whatever the transcript says",
        holds_stall(
            75,
            json.dumps([{"id": "sid-75", "kind": "background", "state": "blocked"}]),
        ),
    )
    inflight_mod.release_inflight("ai/issue-75")

    stall_setup(76, windowed=True, entity=76)
    check(
        "a windowed entry holds on a stale transcript, the wait at its prompts",
        holds_stall(
            76,
            json.dumps([{"id": "sid-76", "kind": "background", "state": "working"}]),
        ),
    )
    inflight_mod.release_inflight("ai/issue-76")

    stall_setup(77, entity=77)
    inflight = inflight_mod.inflight()
    inflight["ai/issue-77"].pop("windowed")
    common.store_json(state / "inflight.json", inflight)
    check(
        "an entry with no windowed mark holds on a stale transcript, the shape before the mark",
        holds_stall(
            77,
            json.dumps([{"id": "sid-77", "kind": "background", "state": "working"}]),
        ),
    )
    inflight_mod.release_inflight("ai/issue-77")

    stall_setup(78, entity=None)
    check(
        "an entry that names no entity holds on a stale transcript",
        holds_stall(
            78,
            json.dumps([{"id": "sid-78", "kind": "background", "state": "working"}]),
        ),
    )
    inflight_mod.release_inflight("ai/issue-78")
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = default_claude_sessions


stall_release_rows()

# ------------------------------------------------------ the ended-turn release
# (issue 1075): a plain session that ended its turn stays in the listing with
# the state working and the status idle. Its entry releases once the spawn and
# the last transcript write lie past the settle bound. A running call reads
# busy and keeps the stall grace, and a windowed entry holds


def ended_turn_rows() -> None:
    """The rows of the release of a leg that ended its turn."""
    global scenario

    clear_spool()
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["81"] = {"index": 81, "body": ready_body(), "comments": []}
    write_scenario(scenario)

    def listing(number: int, status: str, word: str = "working") -> None:
        os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = json.dumps(
            [
                {
                    "id": f"sid-{number}",
                    "kind": "background",
                    "state": word,
                    "status": status,
                }
            ]
        )

    def seed(number: int, age: float, quiet: float, windowed=False) -> str:
        """One entry of branch ai/issue-<number>: spawned age seconds ago, with
        a transcript that the last write left quiet seconds ago.
        """
        branch = f"ai/issue-{number}"
        inflight_mod.take_slot(branch, f"s-{number}", f"sid-{number}", number, windowed)
        inflight = inflight_mod.inflight()
        inflight[branch]["since"] = int(time.time() - age)
        common.store_json(state / "inflight.json", inflight)
        sessions.record_session(
            branch, f"uuid-ai-issue-{number}", "/nowhere", False, plan="zai"
        )
        path = (
            home / ".claude" / "projects" / "-nowhere" / f"uuid-ai-issue-{number}.jsonl"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[]\n", encoding="utf-8")
        past = time.time() - quiet
        os.utime(path, (past, past))
        return branch

    # criteria one and two: the queued command starts on the pass that releases
    seed(81, 120, 60)
    listing(81, "idle")
    loop_comment(81, "the next command", delivery="turn-1")
    spawns_before = len(spawns())
    comments_before = len(posted_comments())
    claude_before = len(claude_calls())
    spool_mod.sweep()
    check(
        "an ended turn releases the entry and starts the queued command on the same pass",
        all(
            [
                len(spawns()) == spawns_before + 1,
                processed("turn-1") is not None,
                ["stop", "sid-81"] in claude_calls()[claude_before:],
                len(posted_comments()) == comments_before,
            ]
        ),
    )
    inflight_mod.release_entity(81)
    clear_spool()

    def walk_holds(number: int, age=120, quiet=60, windowed=False) -> bool:
        """One sweep with no queued event: True when the entry holds."""
        branch = seed(number, age, quiet, windowed)
        spool_mod.sweep()
        held = branch in inflight_mod.inflight()
        inflight_mod.release_inflight(branch)
        return held

    listing(82, "idle")
    check(
        "the walk frees an ended turn inside the quiet bound of the dead session",
        not walk_holds(82),
    )
    listing(83, "idle", "blocked")
    check("an ended turn that reads blocked frees too", not walk_holds(83))
    listing(84, "idle")
    check(
        "an ended turn holds while its transcript is inside the settle bound",
        walk_holds(84, quiet=5),
    )
    listing(85, "idle")
    check(
        "an ended turn holds while its spawn is inside the settle bound",
        walk_holds(85, age=5),
    )

    # criterion three: a hung call lists busy, holds below the stall grace,
    # and releases past it
    listing(86, "busy")
    check(
        "a hung call holds its plain entry inside the stall grace",
        walk_holds(86, age=4000, quiet=inflight_mod.STALL_GRACE - 60),
    )
    seed(87, 4000, inflight_mod.STALL_GRACE + 60)
    listing(87, "busy")
    check(
        "a hung call releases its plain entry past the stall grace",
        inflight_mod.claim_slot("ai/issue-87"),
    )

    # criterion four: a windowed leg with no progress keeps its entry
    listing(88, "idle")
    check(
        "a windowed entry holds on an idle session that writes no progress",
        walk_holds(88, age=4000, quiet=4000, windowed=True),
    )
    seed(88, 4000, 4000, windowed=True)
    check(
        "a queued command waits on a windowed entry whose session is idle",
        not inflight_mod.claim_slot("ai/issue-88"),
    )
    inflight_mod.release_inflight("ai/issue-88")

    # the two holds of an idle plain session that the grace cannot judge
    branch = seed(89, 4000, 4000)
    inflight = inflight_mod.inflight()
    inflight[branch].pop("windowed")
    common.store_json(state / "inflight.json", inflight)
    listing(89, "idle")
    check(
        "an entry with no windowed mark holds on an idle session",
        not inflight_mod.claim_slot(branch),
    )
    inflight_mod.release_inflight(branch)
    branch = seed(90, 4000, 4000)
    (home / ".claude" / "projects" / "-nowhere" / "uuid-ai-issue-90.jsonl").unlink()
    listing(90, "idle")
    check(
        "a plain entry with no readable transcript holds on an idle session",
        not inflight_mod.claim_slot(branch),
    )
    inflight_mod.release_inflight(branch)
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = default_claude_sessions


ended_turn_rows()

# ------------------------------- the dead-session walk of the windowed legs
# (issue 831): a windowed entry or a parked windowed record past the quiet
# bound whose session ended leaves the state with one dead report on its
# entity, so a held windowed entry whose session is gone holds no branch and
# no board wait, and a windowed leg that dies mid-continuation leaves its
# signal. The walk holds an entry on done, the park wait of issue #505, on a
# listing that fails, and on a fresh entry inside the quiet bound, the same
# holds as the claim-time read


def dead_windowed_rows() -> None:
    """The rows of the dead-session walk of the windowed entries and holds."""
    global scenario

    clear_spool()
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["97"] = {"index": 97, "body": ready_body(), "comments": []}
    scenario["issues"]["99"] = {"index": 99, "body": ready_body(), "comments": []}
    write_scenario(scenario)

    # face two of the issue: the held entry. The queued command of a person
    # waits in the spool while the entry holds the branch, the listing names
    # no session of the entry, and the walk of the next sweep frees the entry
    # with the dead report, stops no session, parks the entry for a final
    # comment in delivery, and lets the queued command run on the same pass
    inflight_mod.take_slot("ai/issue-97", "s-97", "sid-97", 97, True)
    inflight = inflight_mod.inflight()
    inflight["ai/issue-97"]["since"] = int(time.time()) - 4000
    common.store_json(state / "inflight.json", inflight)
    loop_comment(97, "continue the thread", delivery="dead-1")
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = json.dumps(
        [{"id": "other", "kind": "background", "state": "working"}]
    )
    spawns_before = len(spawns())
    comments_before = len(posted_comments())
    claude_before = len(claude_calls())
    spool_mod.sweep()
    dead_body = (
        posted_comments()[-1] if len(posted_comments()) > comments_before else ""
    )
    successor = inflight_mod.inflight().get("ai/issue-97") or {}
    check(
        "a held windowed entry whose listing names no session frees with the dead report",
        all(
            [
                successor.get("windowed") is False,
                successor.get("session_id") == "sid-ai/issue-97",
                len(spawns()) == spawns_before + 1,
                processed("dead-1") is not None,
                len(posted_comments()) == comments_before + 1,
                dead_body.startswith("The windowed leg session "),
                "sid-97" in dead_body,
                "ai/issue-97" in dead_body,
                "no state word" in dead_body,
                not [
                    call
                    for call in claude_calls()[claude_before:]
                    if call[:1] == ["stop"]
                ],
            ]
        ),
    )
    inflight_mod.release_entity(97)

    # the holds of the walk: an entry on done, the park wait, on a listing
    # that fails, on a fresh entry inside the quiet bound, on a plain entry,
    # and on an entry with no mark. Each row seeds the entry, sets the
    # listing, runs one sweep, and reads the map
    def walk_holds(
        listing, windowed=True, session_id="sid-99", age=4000, unmarked=False
    ):
        """One sweep over a seeded entry of branch ai/issue-99: True when the
        entry holds after the pass. The age rides the argument, so one row
        seeds a fresh entry inside the quiet bound and the others seed aged
        ones. An unmarked entry carries no windowed key, the shape that the
        code before issue #605 wrote.
        """
        inflight_mod.take_slot("ai/issue-99", "s-99", session_id, 99, windowed)
        inflight = inflight_mod.inflight()
        inflight["ai/issue-99"]["since"] = int(time.time()) - age
        if unmarked:
            inflight["ai/issue-99"].pop("windowed")
        common.store_json(state / "inflight.json", inflight)
        os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = listing
        spool_mod.sweep()
        held = "ai/issue-99" in inflight_mod.inflight()
        inflight_mod.release_inflight("ai/issue-99")
        return held

    comments_before = len(posted_comments())
    check(
        "the walk holds a windowed entry on done, the park wait",
        walk_holds(
            json.dumps([{"id": "sid-99", "kind": "background", "state": "done"}])
        ),
    )
    check(
        "the walk holds a windowed entry on a listing that fails",
        walk_holds(""),
    )
    check(
        "the walk holds a fresh windowed entry inside the quiet bound",
        walk_holds(
            json.dumps([{"id": "other", "kind": "background", "state": "working"}]),
            age=60,
        ),
    )
    check(
        "the walk frees a plain entry whose listing names no session, in silence",
        not walk_holds(
            json.dumps([{"id": "other", "kind": "background", "state": "working"}]),
            windowed=False,
        ),
    )
    check(
        "the walk frees a plain entry whose session reports done, in silence",
        not walk_holds(
            json.dumps([{"id": "sid-99", "kind": "background", "state": "done"}]),
            windowed=False,
        ),
    )
    check(
        "the walk holds an unmarked entry whose listing names no session",
        walk_holds(
            json.dumps([{"id": "other", "kind": "background", "state": "working"}]),
            unmarked=True,
        ),
    )
    check(
        "no hold and no plain free of the walk posts a comment",
        len(posted_comments()) == comments_before,
    )

    # the leg end from session state (issue 1012, moved here by issue 1042,
    # landing 2): a plain leg that posts no wake label frees through the walk
    # in silence when its session names an end, the same release the
    # claim-time read applies, and no comment of the loop names the end
    record_body = "The windowed leg session sid-103 of branch ai/issue-103 ended."

    # the dead report rides the login of the dispatcher: this case feeds it
    # as a comment of the agent login, which frees nothing, so no skip rule
    # of its own serves the report
    inflight_mod.take_slot("ai/issue-104", "s-104", "sid-104", 104)
    claude_before = len(claude_calls())
    event_rules.handle_payload(
        "issue_comment", comment_event(104, record_body, sender=AGENT), "dead-2"
    )
    check(
        "a dead report that the receiver reads releases nothing and stops no session",
        all(
            [
                "ai/issue-104" in inflight_mod.inflight(),
                not [
                    call
                    for call in claude_calls()[claude_before:]
                    if call[:1] == ["stop"]
                ],
            ]
        ),
    )

    clear_spool()
    (state / "poll-cursor.json").unlink(missing_ok=True)
    write_scenario(
        {
            "issues_list": [{"index": 104}],
            "issues": {
                "104": {
                    "index": 104,
                    "comments": [{"id": 31, "author": AGENT, "body": record_body}],
                }
            },
            "pulls_list": [],
            "pulls": {},
        }
    )
    inflight_mod.take_slot("ai/issue-104", "s-104b", "sid-104b", 104)
    claude_before = len(claude_calls())
    fallback.poll()
    check(
        "a dead report that the poll reads releases nothing and stops no session",
        all(
            [
                "ai/issue-104" in inflight_mod.inflight(),
                not [
                    call
                    for call in claude_calls()[claude_before:]
                    if call[:1] == ["stop"]
                ],
            ]
        ),
    )
    inflight_mod.release_entity(104)

    # an entry that names no entity comments nothing: the journal alone holds
    # the death, the same shape as the stall report. The listing names the
    # session failed, so the row also proves the state word of an ended
    # session on the map surface
    inflight_mod.take_slot("ai/issue-105", "s-105", "sid-105", None, True)
    inflight = inflight_mod.inflight()
    inflight["ai/issue-105"]["since"] = int(time.time()) - 4000
    common.store_json(state / "inflight.json", inflight)
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = json.dumps(
        [{"id": "sid-105", "kind": "background", "state": "failed"}]
    )
    comments_before = len(posted_comments())
    spool_mod.sweep()
    check(
        "a windowed entry with no entity frees with no comment",
        "ai/issue-105" not in inflight_mod.inflight()
        and len(posted_comments()) == comments_before,
    )
    os.environ["DISPATCHER_TEST_CLAUDE_SESSIONS"] = default_claude_sessions


dead_windowed_rows()

# --------------------------- the failed stop of a released session (issue 696)


def stop_failure_rows() -> None:
    """The rows of the failed stop of a released session."""
    # a stop that answers nonzero leaves the released session live: the mark
    # names the session, the branch, and the entity on the owner surface, and the
    # record holds the session for the exception that a later release names
    os.environ["DISPATCHER_TEST_CLAUDE_STOP_FAIL"] = "sid-89"
    inflight_mod.take_slot("ai/issue-89", "s-89", "sid-89", 89)
    comments_before = len(posted_comments())
    claude_before = len(claude_calls())
    inflight_mod.release_entity(89)
    mark_body = posted_comments()[-1]
    check(
        "a stop that fails marks the entity with the session, the branch, and the entity",
        all(
            [
                "ai/issue-89" not in inflight_mod.inflight(),
                ["stop", "sid-89"] in claude_calls()[claude_before:],
                len(posted_comments()) == comments_before + 1,
                mark_body.startswith("The stop of the leg session "),
                "sid-89" in mark_body,
                "ai/issue-89" in mark_body,
                "entity 89" in mark_body,
                "Stop the session by hand" in mark_body,
            ]
        ),
    )

    # the successor leg of the entity holds the slot, and the late final comment
    # of the released session arrives: a comment of the agent login frees
    # nothing (issue 1042, landing 2), so the successor keeps its turn and no
    # exception names the release
    os.environ["DISPATCHER_TEST_CLAUDE_STOP_FAIL"] = ""
    inflight_mod.take_slot("ai/issue-89", "s-89b", "sid-89b", 89)
    comments_before = len(posted_comments())
    claude_before = len(claude_calls())
    event_rules.handle_payload(
        "issue_comment",
        comment_event(
            89, "the late final comment of the released session", sender=AGENT
        ),
        "stopfail-1",
    )
    check(
        "the late comment of a released session frees no successor",
        all(
            [
                "ai/issue-89" in inflight_mod.inflight(),
                ["stop", "sid-89b"] not in claude_calls()[claude_before:],
                len(posted_comments()) == comments_before,
            ]
        ),
    )

    # the report of the dispatcher rides its own login: this case feeds it as
    # a comment of the agent login, which frees nothing, so no skip rule of
    # its own serves it
    inflight_mod.take_slot("ai/issue-89", "s-89c", "sid-89c", 89)
    claude_before = len(claude_calls())
    event_rules.handle_payload(
        "issue_comment", comment_event(89, mark_body, sender=AGENT), "stopfail-2"
    )
    check(
        "a stop-failure report that the receiver reads releases nothing and stops no session",
        all(
            [
                "ai/issue-89" in inflight_mod.inflight(),
                ["stop", "sid-89c"] not in claude_calls()[claude_before:],
            ]
        ),
    )
    inflight_mod.release_entity(89)

    clear_spool()
    (state / "poll-cursor.json").unlink(missing_ok=True)
    write_scenario(
        {
            "issues_list": [{"index": 89}],
            "issues": {
                "89": {
                    "index": 89,
                    "comments": [{"id": 41, "author": AGENT, "body": mark_body}],
                }
            },
            "pulls_list": [],
            "pulls": {},
        }
    )
    inflight_mod.take_slot("ai/issue-89", "s-89d", "sid-89d", 89)
    claude_before = len(claude_calls())
    fallback.poll()
    check(
        "a stop-failure report that the poll reads releases nothing and stops no session",
        all(
            [
                "ai/issue-89" in inflight_mod.inflight(),
                ["stop", "sid-89d"] not in claude_calls()[claude_before:],
            ]
        ),
    )
    inflight_mod.release_entity(89)

    # an entry that names no entity comments nothing: the journal alone holds
    # the failure, the same shape as the stall report
    os.environ["DISPATCHER_TEST_CLAUDE_STOP_FAIL"] = "sid-94"
    inflight_mod.take_slot("ai/issue-94", "s-94", "sid-94", None)
    comments_before = len(posted_comments())
    claude_before = len(claude_calls())
    inflight_mod.release_inflight("ai/issue-94")
    joined_log = " ".join(log_messages)
    check(
        "a stop failure of an entry that names no entity stays in the journal alone",
        all(
            [
                "ai/issue-94" not in inflight_mod.inflight(),
                ["stop", "sid-94"] in claude_calls()[claude_before:],
                len(posted_comments()) == comments_before,
                "the stop of session sid-94 of branch ai/issue-94 failed" in joined_log,
            ]
        ),
    )
    os.environ["DISPATCHER_TEST_CLAUDE_STOP_FAIL"] = ""


stop_failure_rows()

# ------------------ the failed stop of a research release (issue 709)


def research_stop_failure_rows() -> None:
    """The rows of the failed stop of a research release."""
    # a stop that fails inside the class release of the wake consume leaves
    # the research session live: the mark names the session, the branch, and
    # the entity in the same pass
    os.environ["DISPATCHER_TEST_CLAUDE_STOP_FAIL"] = "sid-191"
    inflight_mod.take_slot("ai/research-191", "s-191", "sid-191", 191)
    comments_before = len(posted_comments())
    claude_before = len(claude_calls())
    inflight_mod.release_entity(191, kinds=("research",))
    mark_body = posted_comments()[-1]
    check(
        "a stop that fails inside the research release marks the entity in the same pass",
        all(
            [
                "ai/research-191" not in inflight_mod.inflight(),
                ["stop", "sid-191"] in claude_calls()[claude_before:],
                len(posted_comments()) == comments_before + 1,
                mark_body.startswith("The stop of the leg session "),
                "sid-191" in mark_body,
                "ai/research-191" in mark_body,
                "entity 191" in mark_body,
            ]
        ),
    )
    os.environ["DISPATCHER_TEST_CLAUDE_STOP_FAIL"] = ""


research_stop_failure_rows()

# ---------------------------------------------------------- the sandbox tier
# (issue 607): with the tier knob set, each spawn starts a leg-unit template
# instance on the system manager through systemctl, the state of the branch
# records the harness instance and the units of the leg, and the release
# ends the session, the supervisor, and the units through that instance. The
# knob is read at import time, so this section sets the module global, like
# the pace section above, and a fake live user layer under the test home
# proves the copy into the per-leg config directory. The unit properties and
# the proxy environment live in the templates of the tier module
# (modules/services/sandbox-tier.nix), and the leg-units check of
# lib/checks.nix guards their evaluated text, so these rows pin the
# dispatcher half of the contract: the knob, the request file that carries
# the spawn argv and the per-leg env, and the start and stop calls through
# systemctl


def sandbox_tier_rows() -> None:
    """The rows of the sandbox tier."""
    global scenario

    setattr(runtime, "TIER", True)

    live_claude = home / ".claude"
    live_claude.mkdir(parents=True, exist_ok=True)
    (live_claude / "settings.json").write_text(
        '{"permissions": {"allow": ["Bash(fd *)"]}}', encoding="utf-8"
    )
    (live_claude / "CLAUDE.md").write_text(
        "instructions of the machine\n", encoding="utf-8"
    )

    # the socket hash of the harness (issue 633): the bundle of the harness
    # derives the name of the socket directory of a config directory as the
    # first eight hex chars of the sha256 of the directory string. The pair
    # below is the recorded observation of the daemon.log of ai-review-632 on
    # services, so a drift of the derivation on either side fails this row
    # before a spawn links the wrong name
    check(
        "the socket hash of the harness derives from the sha256 of the config directory",
        runtime.daemon_socket_hash(
            "/home/dev/projects/genixis/.claude-legs/ai-review-632/config"
        )
        == "f82b52d0",
    )

    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["70"] = {"index": 70, "body": ready_body()}
    write_scenario(scenario)

    systemctl_log = root / "systemctl-log.jsonl"
    spawns_before = len(spawns())
    loop_comment(70, "the tier run", delivery="tier-1")
    spool_mod.sweep()
    tier_calls = read_log(systemctl_log)
    check(
        "a spawn under the tier clears its instances, then starts the agent and the unit through systemctl",
        len(tier_calls) == 4
        and tier_calls[0] == ["stop", "leg-unit-genixistest@ai-issue-70"]
        and tier_calls[1] == ["stop", "leg-agent-genixistest@ai-issue-70"]
        and len(tier_calls[2]) == 2
        and tier_calls[2][0] == "start"
        and tier_calls[2][1] == "leg-agent-genixistest@ai-issue-70"
        and len(tier_calls[3]) == 2
        and tier_calls[3][0] == "start"
        and tier_calls[3][1] == "leg-unit-genixistest@ai-issue-70",
    )
    tier_state = home / "projects" / "genixis-test" / ".claude-legs" / "ai-issue-70"
    tier_config = tier_state / "config"
    request = json.loads((tier_state / "request.json").read_text(encoding="utf-8"))
    entry = inflight_mod.inflight().get("ai/issue-70") or {}
    tier_units = entry.get("units") or []
    check(
        "the spawn writes its envelope to the leg state and records the runtime",
        (tier_state / "spawn.out").is_file()
        and len(spawns()) == spawns_before + 1
        and entry.get("config_dir") == str(tier_config)
        and isinstance(tier_units, list)
        and tier_units
        == ["leg-unit-genixistest@ai-issue-70", "leg-agent-genixistest@ai-issue-70"]
        and sessions.branch_sessions().get("ai/issue-70", {}).get("config_dir")
        == str(tier_config),
    )

    # the socket placement of the tier leg (issue 633): the prepare links the
    # socket directory of the leg state into the daemon root of the harness,
    # and the template of the leg mounts the same directory over the hardcoded
    # daemon root inside the unit (modules/services/sandbox-tier.nix, the bind
    # of the leg state), so both namespaces resolve the socket path of the
    # harness to one inode
    tier_socket_dir = tier_state / "daemon-socket"
    tier_socket_target = tier_socket_dir / runtime.daemon_socket_hash(str(tier_config))
    tier_link = (
        Path(os.environ["DISPATCHER_DAEMON_TMP_ROOT"])
        / ("cc-daemon-%d" % os.getuid())
        / runtime.daemon_socket_hash(str(tier_config))
    )
    check(
        "the prepare of a tier leg links its socket directory into the daemon root",
        tier_socket_target.is_dir()
        and tier_link.is_symlink()
        and Path(os.readlink(tier_link)) == tier_socket_target,
    )
    check(
        "the request carries the spawn argv and the per-leg env, and the tier env stays in the template",
        request["argv"][:2] == [common.PROJECT_BIN, "spawn"]
        and "ai/issue-70" in request["argv"]
        and "--plan" in request["argv"]
        and "zai" in request["argv"]
        and "--headless" in request["argv"]
        and "--permission-mode" in request["argv"]
        and "--verified-trunk" in request["argv"]
        and isinstance(request["argv"][-1], str)
        and request["env"]["CLAUDE_CONFIG_DIR"] == str(tier_config)
        and request["env"]["SSH_AUTH_SOCK"] == str(tier_state / "agent.sock")
        and request["env"]["GIT_SSH_COMMAND"].startswith("ssh -F /dev/null -p 222")
        and request["env"]["GIT_CONFIG_COUNT"] == "1"
        and "https_proxy" not in request["env"],
    )

    # the host key pin pairing (issue 644): HostKeyAlias replaces the lookup
    # name of the known-hosts database alone and carries no port on its own,
    # so the alias of the pinned ssh command must name the bracketed
    # host:port token that the committed line holds, the shape ssh-keyscan
    # writes for a port. The read of the deployed home copy binds the token
    # where ssh.nix deploys it beside the ssh config of the owner. The read
    # stays neutral where the path does not exist, for example on the runner
    # of CI
    known_hosts_token = ""
    try:
        known_hosts_token = (
            runtime.FORGE_KNOWN_HOSTS.read_text(encoding="utf-8")
            .splitlines()[0]
            .split()[0]
        )
    except (OSError, IndexError):
        pass
    check(
        "the pinned ssh command looks the host key up under the token of the committed line",
        "HostKeyAlias=[%s]:%s" % (runtime.FORGE_HOST, runtime.FORGE_SSH_PORT)
        in request["env"]["GIT_SSH_COMMAND"]
        and (
            not known_hosts_token
            or known_hosts_token
            == "[%s]:%s" % (runtime.FORGE_HOST, runtime.FORGE_SSH_PORT)
        ),
    )

    # the connect target of the transport (issue 658): the ssh of a leg keeps
    # the name of the forge ssh host, because the publish of the port DNATs
    # every connect to the container address of the forge, and the allow list
    # of a leg unit names that address, so no pin belongs in the command
    check(
        "the ssh command keeps the name route of the forge ssh host",
        "HostName=" not in runtime.git_ssh_command()
        and request["env"]["GIT_SSH_COMMAND"] == runtime.git_ssh_command(),
    )
    check(
        "the agent instance runs the ssh agent on the socket of the leg state",
        read_log(root / "ssh-agent-log.jsonl")[-1][:2] == ["-D", "-a"]
        and read_log(root / "ssh-add-log.jsonl")[-1]["argv"] == [str(push_key_file)]
        and read_log(root / "ssh-add-log.jsonl")[-1]["sock"]
        == str(tier_state / "agent.sock"),
    )

    # the release of a tier leg: the stop and the daemon stop speak to the
    # harness instance of the leg, and the units stop through systemctl on the
    # system manager, where the log holds the two pre-spawn stops and the two
    # starts of the spawn beside the stops of the release
    claude_calls_before = len(claude_calls())
    inflight_mod.release_entity(70)
    tier_stops = read_log(systemctl_log)[4:]
    check(
        "the release of a tier leg stops the session and the supervisor of its instance and ends its units",
        ["stop", "sid-ai/issue-70"] in claude_calls()[claude_calls_before:]
        and ["daemon", "stop"] in claude_calls()[claude_calls_before:]
        and claude_config_dirs()[claude_calls_before:][-2:]
        == [str(tier_config), str(tier_config)]
        and len(tier_stops) == len(tier_units)
        and all(call[:1] == ["stop"] for call in tier_stops)
        and sorted(call[1] for call in tier_stops) == sorted(tier_units),
    )

    # a second leg of the branch resumes through the config directory: the
    # transcript lands under the per-leg projects tree, so the resume check of
    # the record answers True and the spawn carries --resume
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["70"] = {"index": 70, "body": ready_body()}
    write_scenario(scenario)
    transcript = tier_config / "projects" / "-nowhere" / "uuid-ai-issue-70.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text("{}", encoding="utf-8")
    loop_comment(70, "the tier resume", delivery="tier-2")
    spool_mod.sweep()
    check(
        "a resumed tier leg reads the transcript of its own instance",
        spawns()[-1]["argv"][spawns()[-1]["argv"].index("--resume") + 1]
        == "uuid-ai-issue-70",
    )
    check(
        "the resume spawn of a tier leg relinks its socket directory",
        tier_link.is_symlink() and Path(os.readlink(tier_link)) == tier_socket_target,
    )
    inflight_mod.release_entity(70)

    # the release removes the link of the leg from the daemon root, after the
    # daemon stop that itself speaks through the link, and a link that names
    # another target stays untouched, because one config directory owns one
    # link and the removal reads the target before it unlinks (issue 633)
    check(
        "the release of a tier leg removes its link from the daemon root",
        not tier_link.is_symlink() and not tier_link.exists(),
    )
    foreign_link = (
        Path(os.environ["DISPATCHER_DAEMON_TMP_ROOT"])
        / ("cc-daemon-%d" % os.getuid())
        / ("0" * 8)
    )
    foreign_link.symlink_to(tier_socket_dir)
    runtime.remove_daemon_socket_link(str(tier_config))
    check(
        "the removal leaves a link that names another target",
        foreign_link.is_symlink(),
    )
    foreign_link.unlink()

    # the copy mode of the tier runtime (issue 607, the record of 2026-11-21
    # 12:28): the live CLAUDE.md of the user layer is store-backed and holds
    # no owner-write bit, and a copy that propagates the mode of its source
    # leaves a read-only copy after the first spawn of a branch, so every
    # later spawn of that branch dies on PermissionError and posts nothing.
    # The row prepares the runtime of a fresh branch twice over the
    # read-only source: no raise, and the copy in the leg config directory
    # stays writable and carries the content of the source
    (live_claude / "CLAUDE.md").chmod(0o444)
    readonly_source_error = ""
    try:
        runtime.prepare_leg_runtime("ai/issue-71")
        runtime.prepare_leg_runtime("ai/issue-71")
    except OSError as error:
        readonly_source_error = repr(error)
    readonly_config = (
        home / "projects" / "genixis-test" / ".claude-legs" / "ai-issue-71" / "config"
    )
    check(
        "a second prepare of a branch over a read-only source raises nothing and keeps the copy writable",
        readonly_source_error == ""
        and bool((readonly_config / "CLAUDE.md").stat().st_mode & 0o200)
        and (readonly_config / "CLAUDE.md").read_text(encoding="utf-8")
        == (live_claude / "CLAUDE.md").read_text(encoding="utf-8"),
    )
    (live_claude / "CLAUDE.md").chmod(0o644)

    # the workspace trust of the tier runtime (issue 607, the records of
    # 2026-11-21 14:10 and 14:44): the trust state of the harness lives in the
    # .claude.json of its config directory, a session of the tier answers no
    # trust dialog, and the harness refuses an untrusted working directory, so
    # each spawn died at the gate Workspace not trusted. The row gives the live
    # user an onboarding file beside the config directory, prepares the runtime
    # of a fresh branch, lets the harness state of the leg drift the way the
    # live runs made it drift (a config rewrite without the trust of the
    # worktree, and a backup that predates the seed, the restore source the
    # harness names), prepares again, and asserts the seeded state
    live_onboarding = home / ".claude.json"
    live_onboarding.write_text(
        json.dumps({"hasCompletedOnboarding": True, "projects": {}}), encoding="utf-8"
    )
    runtime.prepare_leg_runtime("ai/issue-72")
    trust_config = (
        home / "projects" / "genixis-test" / ".claude-legs" / "ai-issue-72" / "config"
    )
    trust_worktree = os.path.realpath(
        home / "projects" / "genixis-test" / "ai-issue-72"
    )
    first_seed = json.loads((trust_config / ".claude.json").read_text(encoding="utf-8"))
    (trust_config / ".claude.json").write_text(
        json.dumps({"userID": "drift", "projects": {}}), encoding="utf-8"
    )
    stale_backup = trust_config / "backups" / ".claude.json.backup.1795000000000"
    (trust_config / "backups").mkdir(exist_ok=True)
    stale_backup.write_text(json.dumps({"userID": "stale"}), encoding="utf-8")
    runtime.prepare_leg_runtime("ai/issue-72")
    reseeded = json.loads((trust_config / ".claude.json").read_text(encoding="utf-8"))
    reseeded_backup = json.loads(stale_backup.read_text(encoding="utf-8"))

    def trust_accepted(state: dict) -> bool:
        """The seeded flag of the worktree of the row, read through get chains so
        a missing seed fails the row instead of raising it.
        """
        projects = state.get("projects")
        entry = projects.get(trust_worktree) if isinstance(projects, dict) else None
        return isinstance(entry, dict) and entry.get("hasTrustDialogAccepted") is True

    check(
        "every prepare seeds the worktree trust of the branch into the config state and its backup",
        first_seed.get("hasCompletedOnboarding") is True
        and trust_accepted(first_seed)
        and reseeded.get("userID") == "drift"
        and trust_accepted(reseeded)
        and reseeded_backup.get("userID") == "stale"
        and trust_accepted(reseeded_backup)
        and json.loads(live_onboarding.read_text(encoding="utf-8")).get("projects")
        == {},
    )

    # the rebuild of the socket directory (issue 633): a supervisor of a
    # previous run that died without its own cleanup leaves its socket file
    # behind, and the prepare of a fresh spawn removes the directory, so the
    # supervisor of the spawn binds the path that the harness computes
    stale_state = home / "projects" / "genixis-test" / ".claude-legs" / "ai-issue-73"
    stale_config = str(stale_state / "config")
    stale_socket = (
        stale_state
        / "daemon-socket"
        / runtime.daemon_socket_hash(stale_config)
        / "control.sock"
    )
    runtime.prepare_leg_runtime("ai/issue-73")
    stale_socket.parent.mkdir(parents=True, exist_ok=True)
    stale_socket.write_text("", encoding="utf-8")
    runtime.prepare_leg_runtime("ai/issue-73")
    check(
        "the prepare of a leg rebuilds its socket directory without the socket of a dead supervisor",
        stale_socket.parent.is_dir()
        and not stale_socket.exists()
        and (
            Path(os.environ["DISPATCHER_DAEMON_TMP_ROOT"])
            / ("cc-daemon-%d" % os.getuid())
            / runtime.daemon_socket_hash(stale_config)
        ).is_symlink(),
    )

    # the stale agent socket of an uncleanly stopped leg (issue 678): ssh-agent
    # unlinks its socket at a clean exit, but an unclean stop of the leg or of
    # the host leaves the file on disk, and ssh-agent refuses to bind a path
    # that exists, so one stale file failed every later spawn of the branch.
    # The row seeds the leftover of a dead agent into the leg state of a fresh
    # branch and spawns the branch: the stub agent refuses an existing path, so
    # the row holds only when the prepare removes the file before the agent
    # start, and the agent of the spawn binds and the leg runs
    stale_agent_state = (
        home / "projects" / "genixis-test" / ".claude-legs" / "ai-issue-678"
    )
    stale_agent_socket = stale_agent_state / "agent.sock"
    stale_agent_state.mkdir(parents=True, exist_ok=True)
    stale_agent_socket.write_text("", encoding="utf-8")
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["678"] = {"index": 678, "body": ready_body()}
    write_scenario(scenario)
    stale_agent_calls_before = len(read_log(systemctl_log))
    stale_agent_spawns_before = len(spawns())
    loop_comment(678, "the spawn over a stale agent socket", delivery="tier-5")
    spool_mod.sweep()
    stale_agent_calls = read_log(systemctl_log)[stale_agent_calls_before:]
    check(
        "the prepare of a leg removes the stale socket of its agent, so the agent binds and the leg runs",
        len(spawns()) == stale_agent_spawns_before + 1
        and len(stale_agent_calls) == 4
        and stale_agent_calls[0] == ["stop", "leg-unit-genixistest@ai-issue-678"]
        and stale_agent_calls[1] == ["stop", "leg-agent-genixistest@ai-issue-678"]
        and stale_agent_calls[2] == ["start", "leg-agent-genixistest@ai-issue-678"]
        and stale_agent_calls[3] == ["start", "leg-unit-genixistest@ai-issue-678"]
        and stale_agent_socket.exists()
        and (stale_agent_state / "spawn.out").is_file()
        and processed("tier-5") is not None,
    )
    inflight_mod.release_entity(678)

    # the retry of a tier spawn over a live instance (issue 652): the cgroup
    # exit type of the leg template keeps the unit active while one process of
    # the cgroup stays, so a spawn that answers a retryable code can leave its
    # instance active with the supervisor of the failed attempt. A start of an
    # active unit answers success and runs nothing, so a retry that starts the
    # live instance reads the envelope of the failed attempt from the append
    # file as its own outcome, and the attempts exhaust with the code of
    # attempt one. The activation state of the stub models the live instance,
    # and the row fails one spawn with code 11 over it: the loop stops the
    # unit before the retry start, so the retry re-runs the spawn and succeeds
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["74"] = {"index": 74, "body": ready_body()}
    write_scenario(scenario)
    codes_file.write_text("11\n", encoding="utf-8")
    retry_calls_before = len(read_log(systemctl_log))
    retry_spawns_before = len(spawns())
    loop_comment(74, "retry over a live instance", delivery="tier-3")
    spool_mod.sweep()
    retry_calls = read_log(systemctl_log)[retry_calls_before:]
    retry_spawns = spawns()[retry_spawns_before:]
    check(
        "a tier retry stops the live unit of a retryable failure and re-runs the spawn",
        [s["code"] for s in retry_spawns] == [11, 0]
        and all(s["argv"][2] == "ai/issue-74" for s in retry_spawns)
        and len(retry_calls) == 6
        and retry_calls[0] == ["stop", "leg-unit-genixistest@ai-issue-74"]
        and retry_calls[1] == ["stop", "leg-agent-genixistest@ai-issue-74"]
        and retry_calls[2] == ["start", "leg-agent-genixistest@ai-issue-74"]
        and retry_calls[3] == ["start", "leg-unit-genixistest@ai-issue-74"]
        and retry_calls[4] == ["stop", "leg-unit-genixistest@ai-issue-74"]
        and retry_calls[5] == ["start", "leg-unit-genixistest@ai-issue-74"]
        and processed("tier-3") is not None,
    )
    inflight_mod.release_entity(74)

    # the corner of the clear (issue 652): a stop that the system manager
    # denies leaves the instance active, so the start of the retry runs
    # nothing. The deny list of the stub answers failure for every stop of
    # the instance and keeps it active. The loop emptied the envelope files
    # before the start, so the read of the retry names no code: the spawn
    # fails plainly, and no envelope of the failed attempt answers for the
    # attempt that ran nothing
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["75"] = {"index": 75, "body": ready_body()}
    write_scenario(scenario)
    (root / "systemctl-stop-deny.txt").write_text(
        "leg-unit-genixistest@ai-issue-75\n", encoding="utf-8"
    )
    codes_file.write_text("11\n", encoding="utf-8")
    corner_calls_before = len(read_log(systemctl_log))
    corner_spawns_before = len(spawns())
    corner_comments_before = len(
        [call for call in tea_calls() if call[:2] == ["comments", "add"]]
    )
    loop_comment(75, "retry over a denied stop", delivery="tier-4")
    spool_mod.sweep()
    corner_calls = read_log(systemctl_log)[corner_calls_before:]
    corner_spawns = spawns()[corner_spawns_before:]
    corner_comments = [call for call in tea_calls() if call[:2] == ["comments", "add"]][
        corner_comments_before:
    ]
    corner_body = " ".join(corner_comments[0][3:]) if corner_comments else ""
    check(
        "a denied stop of a tier retry runs no second spawn and reports no stale envelope",
        [s["code"] for s in corner_spawns] == [11]
        and len(corner_calls) == 8
        and corner_calls[0] == ["stop", "leg-unit-genixistest@ai-issue-75"]
        and corner_calls[1] == ["stop", "leg-agent-genixistest@ai-issue-75"]
        and corner_calls[2] == ["start", "leg-agent-genixistest@ai-issue-75"]
        and corner_calls[3] == ["start", "leg-unit-genixistest@ai-issue-75"]
        and corner_calls[4] == ["stop", "leg-unit-genixistest@ai-issue-75"]
        and corner_calls[5] == ["start", "leg-unit-genixistest@ai-issue-75"]
        and corner_calls[6] == ["stop", "leg-unit-genixistest@ai-issue-75"]
        and corner_calls[7] == ["stop", "leg-agent-genixistest@ai-issue-75"]
        and len(corner_comments) == 1
        and "75" in corner_body
        and "failed with exit code 1 and stopped" in corner_body
        and "11" not in corner_body
        and (state / "failed" / "tier-4.json").exists(),
    )

    # the failure report of a tier spawn (issue 621): a spawn that dies before
    # the envelope answers names the phase that failed and the error line of
    # that phase on the entity, the lines that only the journal of the host
    # held before. The phases here are the agent unit start, the ssh-add
    # handshake, and the leg unit start job; a spawn whose envelope answers
    # keeps the error code of the envelope as the detail. The start deny list
    # of the stub models the failed start job, and the second instance of the
    # gap, the exception of a pre-envelope phase, rides the sweep: the sweep
    # catches the exception and reports the phase that raised on the entity

    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["720"] = {"index": 720, "body": ready_body()}
    scenario["issues"]["721"] = {"index": 721, "body": ready_body()}
    scenario["issues"]["722"] = {"index": 722, "body": ready_body()}
    scenario["issues"]["723"] = {"index": 723, "body": ready_body()}
    write_scenario(scenario)

    # the agent unit start: the start of the leg-agent instance answers
    # failure, so the spawn answers no envelope and no request runs. The
    # stop of the failure return also covers this cause, and it answers a
    # unit that never started (issue 684)
    (root / "systemctl-start-deny.txt").write_text(
        "leg-agent-genixistest@ai-issue-720\n", encoding="utf-8"
    )
    agent_calls_before = len(read_log(systemctl_log))
    agent_spawns_before = len(spawns())
    agent_comments_before = len(
        [call for call in tea_calls() if call[:2] == ["comments", "add"]]
    )
    loop_comment(720, "the agent start dies", delivery="tier-6")
    spool_mod.sweep()
    agent_calls = read_log(systemctl_log)[agent_calls_before:]
    agent_comments = [call for call in tea_calls() if call[:2] == ["comments", "add"]][
        agent_comments_before:
    ]
    agent_body = " ".join(agent_comments[0][3:]) if agent_comments else ""
    check(
        "a tier spawn whose agent unit start fails names the phase and its error line on the entity and stops the agent instance",
        len(agent_calls) == 4
        and agent_calls[0] == ["stop", "leg-unit-genixistest@ai-issue-720"]
        and agent_calls[1] == ["stop", "leg-agent-genixistest@ai-issue-720"]
        and agent_calls[2] == ["start", "leg-agent-genixistest@ai-issue-720"]
        and agent_calls[3] == ["stop", "leg-agent-genixistest@ai-issue-720"]
        and len(spawns()) == agent_spawns_before
        and len(agent_comments) == 1
        and agent_comments[0][2] == "720"
        and "The agent unit start failed" in agent_body
        and "agent unit of leg-agent-genixistest@ai-issue-720 failed to start"
        in agent_body
        and "Job for leg-agent-genixistest@ai-issue-720 failed" in agent_body
        and (state / "failed" / "tier-6.json").exists(),
    )
    (root / "systemctl-start-deny.txt").write_text("", encoding="utf-8")

    # the ssh-add handshake: the ssh-add binary is missing, so the key load
    # raises before the agent answers, and the start of the leg unit never
    # runs. The stop of the failure return ends the agent instance that the
    # phase started, before the failure comment (issue 684)
    setattr(runtime, "SSH_ADD_BIN", str(stubs / "ssh-add-missing"))
    ssh_calls_before = len(read_log(systemctl_log))
    ssh_comments_before = len(
        [call for call in tea_calls() if call[:2] == ["comments", "add"]]
    )
    loop_comment(721, "the handshake dies", delivery="tier-7")
    spool_mod.sweep()
    ssh_calls = read_log(systemctl_log)[ssh_calls_before:]
    ssh_comments = [call for call in tea_calls() if call[:2] == ["comments", "add"]][
        ssh_comments_before:
    ]
    ssh_body = " ".join(ssh_comments[0][3:]) if ssh_comments else ""
    check(
        "a tier spawn whose ssh-add fails names the ssh-add handshake and its error line on the entity and stops the agent instance",
        len(ssh_calls) == 4
        and ssh_calls[0] == ["stop", "leg-unit-genixistest@ai-issue-721"]
        and ssh_calls[1] == ["stop", "leg-agent-genixistest@ai-issue-721"]
        and ssh_calls[2] == ["start", "leg-agent-genixistest@ai-issue-721"]
        and ssh_calls[3] == ["stop", "leg-agent-genixistest@ai-issue-721"]
        and len(ssh_comments) == 1
        and ssh_comments[0][2] == "721"
        and "The ssh-add handshake failed" in ssh_body
        and "ssh-add of the push key failed" in ssh_body
        and "ssh-add-missing" in ssh_body
        and (state / "failed" / "tier-7.json").exists(),
    )
    setattr(runtime, "SSH_ADD_BIN", str(stubs / "ssh-add-stub"))

    # the leg unit start job: the start of the leg-unit instance answers
    # failure with the diagnostics of the start command on its stderr, the
    # spawn files hold nothing, and the teardown of the spawn ends both units
    (root / "systemctl-start-deny.txt").write_text(
        "leg-unit-genixistest@ai-issue-722\n", encoding="utf-8"
    )
    unit_calls_before = len(read_log(systemctl_log))
    unit_spawns_before = len(spawns())
    unit_comments_before = len(
        [call for call in tea_calls() if call[:2] == ["comments", "add"]]
    )
    loop_comment(722, "the unit start dies", delivery="tier-8")
    spool_mod.sweep()
    unit_calls = read_log(systemctl_log)[unit_calls_before:]
    unit_comments = [call for call in tea_calls() if call[:2] == ["comments", "add"]][
        unit_comments_before:
    ]
    unit_body = " ".join(unit_comments[0][3:]) if unit_comments else ""
    check(
        "a tier spawn whose leg unit start job fails names the phase and its error line on the entity",
        len(unit_calls) == 6
        and unit_calls[0] == ["stop", "leg-unit-genixistest@ai-issue-722"]
        and unit_calls[1] == ["stop", "leg-agent-genixistest@ai-issue-722"]
        and unit_calls[2] == ["start", "leg-agent-genixistest@ai-issue-722"]
        and unit_calls[3] == ["start", "leg-unit-genixistest@ai-issue-722"]
        and unit_calls[4] == ["stop", "leg-unit-genixistest@ai-issue-722"]
        and unit_calls[5] == ["stop", "leg-agent-genixistest@ai-issue-722"]
        and len(spawns()) == unit_spawns_before
        and len(unit_comments) == 1
        and unit_comments[0][2] == "722"
        and "The leg unit start job failed" in unit_body
        and "Job for leg-unit-genixistest@ai-issue-722 failed" in unit_body
        and (state / "failed" / "tier-8.json").exists(),
    )
    (root / "systemctl-start-deny.txt").write_text("", encoding="utf-8")

    # the exception of a pre-envelope phase (issue 621, the second instance of
    # the gap): the sweep catches the exception, moves the event to failed/,
    # and reports the phase that raised beside the error line on the entity.
    # The raise sits in the last step of prepare_leg_runtime, so the walk of
    # the traceback names that phase and not the helper of the row
    original_remove = runtime.remove_stale_agent_socket

    def raising_remove(socket_path: str) -> None:
        """Stand in for the agent socket cleanup, and die at once."""
        raise RuntimeError(f"the agent socket cleanup of the leg died at {socket_path}")

    setattr(runtime, "remove_stale_agent_socket", raising_remove)
    exc_comments_before = len(
        [call for call in tea_calls() if call[:2] == ["comments", "add"]]
    )
    exc_spawns_before = len(spawns())
    loop_comment(723, "the prepare dies", delivery="tier-9")
    spool_mod.sweep()
    setattr(runtime, "remove_stale_agent_socket", original_remove)
    exc_comments = [call for call in tea_calls() if call[:2] == ["comments", "add"]][
        exc_comments_before:
    ]
    exc_body = " ".join(exc_comments[0][3:]) if exc_comments else ""
    check(
        "an exception in a pre-envelope phase reports the phase that raised on the entity",
        len(exc_comments) == 1
        and exc_comments[0][2] == "723"
        and "723" in exc_body
        and "prepare_leg_runtime" in exc_body
        and "the agent socket cleanup of the leg died" in exc_body
        and len(spawns()) == exc_spawns_before
        and (state / "failed" / "tier-9.json").exists(),
    )

    # the first attempt over a leftover instance (issue 653): the pre-spawn stop
    # reads no answer of its own beyond the log, so a stop that the system
    # manager denies leaves the instance of a crashed leg active, and the start
    # of an active unit answers success and runs nothing. The row seeds the
    # success envelope of a previous spawn of the branch into the leg state,
    # marks the unit active, and denies every stop of it: without the clear
    # before the first start, the read of the spawn answers the stale envelope,
    # records its old session id with code 0, and moves the event to processed
    # with no comment. The loop emptied the envelope files before the start, so
    # the read names no code: the spawn fails plainly, the failure comment
    # lands with the phase cause of issue 621, the state sentence and the kept
    # layer of issue 883 beside it, and no in-flight entry appears
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["76"] = {"index": 76, "body": ready_body()}
    write_scenario(scenario)
    leftover_state = home / "projects" / "genixis-test" / ".claude-legs" / "ai-issue-76"
    leftover_state.mkdir(parents=True, exist_ok=True)
    (leftover_state / "spawn.out").write_text(
        json.dumps(
            {
                "meta": {"exit_code": 0, "duration_ms": 1},
                "data": {"session_id": "sid-old"},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (leftover_state / "spawn.err").write_text(
        "stub: view window opened\n", encoding="utf-8"
    )
    activation = json.loads((root / "systemctl-state.json").read_text(encoding="utf-8"))
    activation["leg-unit-genixistest@ai-issue-76"] = True
    (root / "systemctl-state.json").write_text(json.dumps(activation), encoding="utf-8")
    (root / "systemctl-stop-deny.txt").write_text(
        "leg-unit-genixistest@ai-issue-76\n", encoding="utf-8"
    )
    first_calls_before = len(read_log(systemctl_log))
    first_spawns_before = len(spawns())
    first_comments_before = len(
        [call for call in tea_calls() if call[:2] == ["comments", "add"]]
    )
    first_logs_before = len(log_messages)
    loop_comment(76, "first start over a denied pre-spawn stop", delivery="tier-10")
    spool_mod.sweep()
    first_calls = read_log(systemctl_log)[first_calls_before:]
    first_comments = [call for call in tea_calls() if call[:2] == ["comments", "add"]][
        first_comments_before:
    ]
    first_body = " ".join(first_comments[0][3:]) if first_comments else ""
    first_logs = log_messages[first_logs_before:]
    check(
        "a denied pre-spawn stop leaves the first start of a tier spawn no stale envelope",
        len(spawns()) == first_spawns_before
        and len(first_calls) == 6
        and first_calls[0] == ["stop", "leg-unit-genixistest@ai-issue-76"]
        and first_calls[1] == ["stop", "leg-agent-genixistest@ai-issue-76"]
        and first_calls[2] == ["start", "leg-agent-genixistest@ai-issue-76"]
        and first_calls[3] == ["start", "leg-unit-genixistest@ai-issue-76"]
        and first_calls[4] == ["stop", "leg-unit-genixistest@ai-issue-76"]
        and first_calls[5] == ["stop", "leg-agent-genixistest@ai-issue-76"]
        and any(
            message.startswith(
                "pre-spawn stop of leg-unit-genixistest@ai-issue-76 of ai/issue-76 "
                "answered 1 and the unit still holds an active instance"
            )
            for message in first_logs
        )
        and len(first_comments) == 1
        and "76" in first_body
        and "failed with exit code 1 and stopped" in first_body
        and "The spawn itself failed" in first_body
        and "The leg unit leg-unit-genixistest@ai-issue-76 answers is-active active"
        in first_body
        and "The layer of the failed spawn stays at" in first_body
        and "sid-old" not in first_body
        and (leftover_state / "spawn.out").read_text(encoding="utf-8") == ""
        and runtime.layer_dir("ai/issue-76").is_dir()
        and inflight_mod.inflight().get("ai/issue-76") is None
        and (state / "failed" / "tier-10.json").exists(),
    )

    # the exhausting retry of a tier spawn (issue 616): the attempts of one
    # spawn append to the same two files of the leg state, so a failure comment
    # that quotes the oldest output first names the wrong attempt. The row fails
    # the first attempt with the retryable code 11 and the second with the plain
    # code 3: the clear before the retry start bounds the read of the second
    # attempt to its own output, so the failure comment quotes the error of the
    # code 3 attempt, and the stderr quote of each attempt holds one line, the
    # line of that attempt alone
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["87"] = {"index": 87, "body": ready_body()}
    write_scenario(scenario)
    (root / "systemctl-stop-deny.txt").write_text("", encoding="utf-8")
    codes_file.write_text("11\n3\n", encoding="utf-8")
    exhaust_calls_before = len(read_log(systemctl_log))
    exhaust_spawns_before = len(spawns())
    exhaust_comments_before = len(
        [call for call in tea_calls() if call[:2] == ["comments", "add"]]
    )
    exhaust_logs_before = len(log_messages)
    loop_comment(87, "exhausting retry", delivery="tier-11")
    spool_mod.sweep()
    exhaust_calls = read_log(systemctl_log)[exhaust_calls_before:]
    exhaust_spawns = spawns()[exhaust_spawns_before:]
    exhaust_comments = [
        call for call in tea_calls() if call[:2] == ["comments", "add"]
    ][exhaust_comments_before:]
    exhaust_body = " ".join(exhaust_comments[0][3:]) if exhaust_comments else ""
    exhaust_stderr = [
        message
        for message in log_messages[exhaust_logs_before:]
        if message.startswith("spawn of ai/issue-87 stderr")
    ]
    check(
        "an exhausted tier retry reports the code and the stderr of the last attempt alone",
        [s["code"] for s in exhaust_spawns] == [11, 3]
        and all(s["argv"][2] == "ai/issue-87" for s in exhaust_spawns)
        and len(exhaust_calls) == 8
        and exhaust_calls[0] == ["stop", "leg-unit-genixistest@ai-issue-87"]
        and exhaust_calls[1] == ["stop", "leg-agent-genixistest@ai-issue-87"]
        and exhaust_calls[2] == ["start", "leg-agent-genixistest@ai-issue-87"]
        and exhaust_calls[3] == ["start", "leg-unit-genixistest@ai-issue-87"]
        and exhaust_calls[4] == ["stop", "leg-unit-genixistest@ai-issue-87"]
        and exhaust_calls[5] == ["start", "leg-unit-genixistest@ai-issue-87"]
        and exhaust_calls[6] == ["stop", "leg-unit-genixistest@ai-issue-87"]
        and exhaust_calls[7] == ["stop", "leg-agent-genixistest@ai-issue-87"]
        and len(exhaust_comments) == 1
        and "failed with exit code 3 and stopped" in exhaust_body
        and "stub failure 3" in exhaust_body
        and "stub failure 11" not in exhaust_body
        and exhaust_stderr
        == ["spawn of ai/issue-87 stderr: stub: view window opened"] * 2
        and (state / "failed" / "tier-11.json").exists(),
    )

    # the separate stops of the pre-spawn stop (issue 883, the failed
    # continuation of 2026-12-11 21:51): one stop call that names both units
    # reaches no stop of the agent unit when the manager answers an error for
    # the leg unit first, and the not-loaded leg unit of a collected leg
    # answers exactly that error, so the agent start of the next spawn
    # answered the live instance of the earlier leg and ran nothing. The row
    # denies the stop of a unit that holds no active instance and grants the
    # stop of the agent unit: the stop of the inactive unit still runs, logs
    # the benign cause, and names no hazard of a start
    (root / "systemctl-stop-deny.txt").write_text(
        "leg-unit-genixistest@ai-issue-77\n", encoding="utf-8"
    )
    activation = json.loads((root / "systemctl-state.json").read_text(encoding="utf-8"))
    activation.pop("leg-unit-genixistest@ai-issue-77", None)
    (root / "systemctl-state.json").write_text(json.dumps(activation), encoding="utf-8")
    separate_logs_before = len(log_messages)
    separate_calls_before = len(read_log(systemctl_log))
    spawning.stop_leg_units(
        "leg-unit-genixistest@ai-issue-77",
        "leg-agent-genixistest@ai-issue-77",
        "ai/issue-77",
    )
    separate_calls = read_log(systemctl_log)[separate_calls_before:]
    separate_logs = log_messages[separate_logs_before:]
    check(
        "a pre-spawn stop that an inactive unit answers with an error still stops the agent unit",
        separate_calls
        == [
            ["stop", "leg-unit-genixistest@ai-issue-77"],
            ["stop", "leg-agent-genixistest@ai-issue-77"],
        ]
        and any(
            message.startswith(
                "pre-spawn stop of leg-unit-genixistest@ai-issue-77 of ai/issue-77 "
                "answered 1 and the unit holds no active instance"
            )
            for message in separate_logs
        )
        and not any("can run nothing" in message for message in separate_logs),
    )
    (root / "systemctl-stop-deny.txt").write_text("", encoding="utf-8")

    # the state line of a failed start (issues 883 and 886, the rule of
    # issue 621): the phases before the envelope print no line on either
    # stream of the leg state, above all the namespace setup of the sandbox
    # binds that died at status 226 in the journal of 2026-12-11 20:47:03,
    # and the unit is the record that stays within the reach of the dev
    # login. The rows seed the show answers of one unit in the order that
    # the real manager answers them, which differs from the order of the
    # request, and assert the sentence of the is-active word, the five
    # properties, and the verdict that the invocation record rules. The
    # first row holds the shape of a unit that ran and failed at the
    # mounts, the second the shape of the spawn of issue 874, whose start
    # job answered success over a unit that never ran, and the third the
    # shape of a name that no template of the manager resolves
    (root / "systemctl-show.json").write_text(
        json.dumps(
            {
                "leg-unit-genixistest@ai-issue-77": (
                    "SubState=dead\nResult=exit-code\nExecMainStatus=226"
                    "\nLoadState=loaded\nInvocationID=883-invocation"
                ),
                "leg-unit-genixistest@ai-issue-874": (
                    "SubState=dead\nResult=success\nExecMainStatus=0"
                    "\nLoadState=loaded\nInvocationID="
                ),
                "leg-unit-genixistest@ai-issue-999": (
                    "SubState=dead\nResult=success\nExecMainStatus=0"
                    "\nLoadState=not-found\nInvocationID="
                ),
            }
        ),
        encoding="utf-8",
    )
    check(
        "the state line of a leg unit that ran names the properties by their keys",
        spawning.unit_state_line("leg-unit-genixistest@ai-issue-77")
        == "The leg unit leg-unit-genixistest@ai-issue-77 answers is-active "
        "inactive, LoadState loaded, Result exit-code, ExecMainStatus 226, "
        "SubState dead, InvocationID 883-invocation. The unit ran and ended "
        "in this state.",
    )
    check(
        "the state line of a start that ran nothing names the missing invocation record",
        spawning.unit_state_line("leg-unit-genixistest@ai-issue-874")
        == "The leg unit leg-unit-genixistest@ai-issue-874 answers is-active "
        "inactive, LoadState loaded, Result success, ExecMainStatus 0, "
        "SubState dead, InvocationID none. The unit holds no invocation "
        "record, so no start ran ExecStart of it: a start job that answered "
        "success over this unit skipped it (issue 886).",
    )
    check(
        "the state line of a name that no unit file resolves names the load state",
        spawning.unit_state_line("leg-unit-genixistest@ai-issue-999")
        == "The leg unit leg-unit-genixistest@ai-issue-999 answers is-active "
        "inactive, LoadState not-found, Result success, ExecMainStatus 0, "
        "SubState dead, InvocationID none. The manager holds no unit of "
        "this name.",
    )
    (root / "systemctl-show.json").write_text("{}", encoding="utf-8")

    # the evidence note of a kept layer (issue 883): the overlay upper dir
    # holds whatever the unit wrote through the project-root view, so the
    # spawn streams of a start whose output reached no file of the leg state
    # sit there. The row seeds the overlay-side copy of both streams and
    # asserts the folded quote and the sentence that names the layer path
    overlay_streams = (
        runtime.layer_dir("ai/issue-78") / "upper" / ".claude-legs" / "ai-issue-78"
    )
    overlay_streams.mkdir(parents=True, exist_ok=True)
    (overlay_streams / "spawn.out").write_text(
        '{"meta": {"exit_code": 0}}\n', encoding="utf-8"
    )
    (overlay_streams / "spawn.err").write_text("", encoding="utf-8")
    evidence = runtime.layer_evidence_note("ai/issue-78")
    check(
        "the layer evidence note quotes the overlay-side streams and names the kept layer",
        evidence.startswith(
            ' the spawn.out of the layer holds: {"meta": {"exit_code": 0}}'
            " and the spawn.err of the layer holds: (no bytes)."
        )
        and evidence.endswith(
            " The layer of the failed spawn stays at "
            + str(runtime.layer_dir("ai/issue-78"))
            + " until the next spawn prunes it."
        ),
    )

    # the overlay tier (issue 827): the leg template mounts one copy-on-write
    # layer over the project root, so the dispatcher half of the contract is
    # the layer directory below the layer root, the reconcile of the shared
    # tree of the branch, and the prune that bounds the layer tree. The
    # layer root sits beside the cache carve-out, not inside it, because the
    # whole cache tree is bound into every leg unit, so a layer tree inside
    # it stays writable and readable by every leg of every project (issue
    # 866). The rows
    # below seed the git stub with the shared-tree model, because the
    # reconcile reads and moves real refs, and the layers of the branches
    # hold plain files, so the rows read them directly
    layer_root = home / ".leg-overlay" / "genixis-test"
    check(
        "the layer root of the dispatcher sits outside the cache carve-out",
        runtime.LAYER_ROOT == layer_root
        and not runtime.LAYER_ROOT.is_relative_to(home / ".cache"),
    )
    stale_layer = layer_root / "ai-issue-90" / "upper" / "stale.txt"
    stale_layer.parent.mkdir(parents=True, exist_ok=True)
    stale_layer.write_text("stale layer\n", encoding="utf-8")
    runtime.prepare_leg_layer("ai/issue-90")
    check(
        "the layer prepare of a branch rebuilds an empty layer over a stale one",
        runtime.layer_dir("ai/issue-90") == layer_root / "ai-issue-90"
        and (layer_root / "ai-issue-90" / "upper").is_dir()
        and (layer_root / "ai-issue-90" / "work").is_dir()
        and not stale_layer.exists(),
    )

    activation = json.loads((root / "systemctl-state.json").read_text(encoding="utf-8"))
    activation["leg-unit-genixistest@ai-issue-91"] = True
    (root / "systemctl-state.json").write_text(json.dumps(activation), encoding="utf-8")
    for name in ("ai-issue-91", "ai-issue-92"):
        (layer_root / name / "upper").mkdir(parents=True, exist_ok=True)
    active_reads_before = len(read_log(root / "systemctl-active-log.jsonl"))
    runtime.prepare_leg_layer("ai/issue-90")
    active_reads = read_log(root / "systemctl-active-log.jsonl")[active_reads_before:]
    read_units = [call[-1] for call in active_reads]
    check(
        "the layer prepare prunes the layers of inactive legs and keeps the live ones",
        (layer_root / "ai-issue-91").is_dir()
        and not (layer_root / "ai-issue-92").exists()
        and "leg-unit-genixistest@ai-issue-91" in read_units
        and "leg-unit-genixistest@ai-issue-92" in read_units
        and "leg-unit-genixistest@ai-issue-90" not in read_units,
    )

    tree_state = root / "git-tree.json"
    tree_state.write_text(
        json.dumps(
            {
                "refs": {
                    "refs/remotes/origin/main": "c0",
                    "refs/remotes/origin/ai/issue-90": "c2",
                    "refs/heads/ai/issue-90": "c1",
                },
                "order": ["c0", "c1", "c2"],
            }
        ),
        encoding="utf-8",
    )
    os.environ["DISPATCHER_TEST_GIT_TREE"] = str(tree_state)
    reconcile_worktree = home / "projects" / "genixis-test" / "ai-issue-90"
    reconcile_worktree.mkdir(parents=True, exist_ok=True)
    (reconcile_worktree / "tracked.txt").write_text("shared\n", encoding="utf-8")
    git_calls_before = len(read_log(git_log))
    runtime.reconcile_branch_tree("ai/issue-90")
    reconciled = json.loads(tree_state.read_text(encoding="utf-8"))
    check(
        "the reconcile removes the shared worktree of the branch and moves the local ref to the origin tip",
        not reconcile_worktree.exists()
        and reconciled["refs"]["refs/heads/ai/issue-90"] == "c2"
        and [
            "worktree",
            "remove",
            "--force",
            str(reconcile_worktree),
        ]
        in read_log(git_log)[git_calls_before:],
    )

    tree_state.write_text(
        json.dumps(
            {
                "refs": {
                    "refs/remotes/origin/ai/issue-90": "c1",
                    "refs/heads/ai/issue-90": "c2",
                },
                "order": ["c0", "c1", "c2"],
            }
        ),
        encoding="utf-8",
    )
    git_calls_before = len(read_log(git_log))
    runtime.reconcile_branch_tree("ai/issue-90")
    ahead = json.loads(tree_state.read_text(encoding="utf-8"))
    check(
        "the reconcile keeps a local ref that holds the origin tip or more",
        ahead["refs"]["refs/heads/ai/issue-90"] == "c2"
        and not any(
            call[:2] == ["branch", "-f"]
            for call in read_log(git_log)[git_calls_before:]
        ),
    )

    tree_state.write_text(
        json.dumps(
            {
                "refs": {"refs/remotes/origin/ai/issue-91": "c1"},
                "order": ["c0", "c1", "c2"],
            }
        ),
        encoding="utf-8",
    )
    runtime.reconcile_branch_tree("ai/issue-91")
    fresh = json.loads(tree_state.read_text(encoding="utf-8"))
    runtime.reconcile_branch_tree("ai/research-95")
    check(
        "the reconcile creates no local ref ahead of origin and no ref where the forge holds none",
        fresh["refs"]["refs/heads/ai/issue-91"] == "c1"
        and "refs/heads/ai/research-95"
        not in json.loads(tree_state.read_text(encoding="utf-8"))["refs"],
    )

    os.environ["DISPATCHER_TEST_GIT_FAIL"] = "worktree remove"
    fallback_worktree = home / "projects" / "genixis-test" / "ai-issue-92"
    fallback_worktree.mkdir(parents=True, exist_ok=True)
    git_calls_before = len(read_log(git_log))
    runtime.reconcile_branch_tree("ai/issue-92")
    os.environ["DISPATCHER_TEST_GIT_FAIL"] = ""
    check(
        "a worktree remove that fails falls back to the direct path and the prune",
        not fallback_worktree.exists()
        and ["worktree", "prune"] in read_log(git_log)[git_calls_before:],
    )

    (layer_root / "ai-issue-93" / "upper").mkdir(parents=True, exist_ok=True)
    runtime.teardown_leg_runtime({"config_dir": "", "units": []}, "ai/issue-93")
    check(
        "the teardown of a leg removes its overlay layer",
        not (layer_root / "ai-issue-93").exists(),
    )

    # the wiring row: one spawn through the sweep proves that the overlay
    # prepare landed between the pre-spawn stop and the starts, and that the
    # activation reads of the prune stayed out of the counted sequence
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["94"] = {"index": 94, "body": ready_body()}
    write_scenario(scenario)
    wiring_calls_before = len(read_log(systemctl_log))
    wiring_spawns_before = len(spawns())
    loop_comment(94, "the overlay tier run", delivery="tier-12")
    spool_mod.sweep()
    wiring_calls = read_log(systemctl_log)[wiring_calls_before:]
    check(
        "a tier spawn builds the layer of its branch and keeps its unit sequence countable",
        len(wiring_calls) == 4
        and wiring_calls[0] == ["stop", "leg-unit-genixistest@ai-issue-94"]
        and wiring_calls[1] == ["stop", "leg-agent-genixistest@ai-issue-94"]
        and wiring_calls[2] == ["start", "leg-agent-genixistest@ai-issue-94"]
        and wiring_calls[3] == ["start", "leg-unit-genixistest@ai-issue-94"]
        and (layer_root / "ai-issue-94" / "upper").is_dir()
        and (layer_root / "ai-issue-94" / "work").is_dir()
        and len(spawns()) == wiring_spawns_before + 1,
    )


sandbox_tier_rows()


def envrc_arm_rows() -> None:
    """The rows of the trunk envrc arming (issue 898)."""
    global scenario

    direnv_log = root / "direnv-log.jsonl"
    stub_main = home / "projects" / "genixis-test" / "main"

    # a clone that carries no .envrc arms nothing: the arming is the record
    # that the direnv chain of the project tool needs, and a project without
    # an envrc runs no chain at all, so the spawn reaches the session with
    # the unit PATH alone
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["233"] = {"index": 233, "body": ready_body()}
    write_scenario(scenario)
    loop_comment(233, "the envrc run", delivery="envrc-1")
    spool_mod.sweep()
    check(
        "a spawn of a project whose main holds no envrc runs no direnv allow",
        read_log(direnv_log) == [],
    )

    # a clone that carries an .envrc in main arms exactly that directory once
    # per spawn, host side: the record starts the allow chain of the worktree
    # claim, and the trunk content is the reviewed side it builds on
    (stub_main / ".envrc").write_text("use nix\n", encoding="utf-8")
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["234"] = {"index": 234, "body": ready_body()}
    write_scenario(scenario)
    envrc_spawns_before = len(spawns())
    loop_comment(234, "the envrc run", delivery="envrc-2")
    spool_mod.sweep()
    check(
        "a spawn of a project whose main holds an envrc allows that main once",
        read_log(direnv_log) == [["allow", str(stub_main)]]
        and len(spawns()) == envrc_spawns_before + 1,
    )

    # an allow that fails raises nothing and leaves the spawn path alive: the
    # arming logs one warning, and the session prints its own diagnostic of
    # the environment that did not load
    os.environ["DISPATCHER_TEST_DIRENV_FAIL"] = str(stub_main)
    try:
        runtime.allow_main_envrc()
        survived = True
    except Exception:
        survived = False
    os.environ["DISPATCHER_TEST_DIRENV_FAIL"] = ""
    check(
        "a direnv allow that fails raises nothing and stops no spawn",
        survived and read_log(direnv_log) == [["allow", str(stub_main)]] * 2,
    )


envrc_arm_rows()


# ------------------------------------------------------- the park write
#
# the park write of a bound trip (issue #977): the needs-owner mark is
# state of the forge that a hand-run label setup can miss, so the write is
# checked. A trip onto a missing label creates the label and retries, a
# write that fails twice posts one trace comment beside the escalation,
# and every escalation names the restart command that needs no mark
def park_write_rows() -> None:
    """The rows of the checked park write of a bound trip."""
    status_set = [
        "status/needs-spec",
        "status/agent-ready",
        "status/needs-input",
        "status/needs-review",
        "status/verified",
    ]

    # the missing label: the first write fails, the create lands, and the
    # retry parks the pull request with the mark that the forge now carries
    clear_spool()
    write_scenario(
        {
            "issues_list": [],
            "issues": {},
            "pulls_list": [{"index": 300, "head": {"ref": "ai/issue-90"}}],
            "pulls": {"300": {"head": {"ref": "ai/issue-90"}, "headSha": "x"}},
            "label_set": status_set,
        }
    )
    common.store_json(state / "wakegate.json", {"300-300": {"wakes": 2}})
    inflight_mod.take_slot("ai/review-300", "s-300", "sid-300", 300)
    event_rules.handle_payload(
        "issues",
        label_event(300, [wake_mod.WAKE_LABEL], sender=AGENT),
        "pwk-1",
    )
    calls = tea_calls()
    edits = [
        index
        for index, call in enumerate(calls)
        if call[:4] == ["issues", "edit", "300", "--add-labels"]
        and event_rules.NEEDS_OWNER_LABEL in call
    ]
    creates = [
        index
        for index, call in enumerate(calls)
        if call[:2] == ["labels", "create"] and event_rules.NEEDS_OWNER_LABEL in call
    ]
    parked = json.loads(scenario_file.read_text(encoding="utf-8"))["pulls"]["300"]
    check(
        "a park onto a missing label creates the label and parks on the retry",
        "pwk-1.json" not in events()
        and len(edits) == 2
        and len(creates) == 1
        and edits[0] < creates[0] < edits[1]
        and parked.get("labels") == [{"name": event_rules.NEEDS_OWNER_LABEL}],
    )
    bound_bodies = [
        " ".join(call[3:])
        for call in calls
        if call[:3] == ["comments", "add", "300"]
        and "passed its bound" in " ".join(call[3:])
    ]
    check(
        "the escalation of the healed park names the plain comment of a stopped thread",
        len(bound_bodies) == 1
        and "plain comment" in bound_bodies[0]
        and "needs-owner" in bound_bodies[0],
    )

    # the refused create: both writes and the create fail, so the park posts
    # one trace comment beside the escalation, and the entity holds no mark
    write_scenario(
        {
            "issues_list": [],
            "issues": {"301": {"index": 301, "body": ready_body(), "comments": []}},
            "pulls_list": [],
            "pulls": {},
            "label_set": status_set,
            "labels_create_fail": True,
        }
    )
    event_rules.handle_payload(
        "issues", label_event(301, ["status/needs-input"]), "pwk-2a"
    )
    # the person-set ask label is the human act that resets the breed bound
    # (stage 2), so the seed of the trip follows it, and the cleared ask of
    # the agent meets the spent bound
    common.store_json(state / "breedgate.json", {"301": {"starts": 2}})
    event_rules.handle_payload(
        "issues", label_event(301, [], sender=AGENT, action="label_cleared"), "pwk-2b"
    )
    calls = tea_calls()
    trace_bodies = [
        " ".join(call[3:])
        for call in calls
        if call[:3] == ["comments", "add", "301"]
        and "did not land" in " ".join(call[3:])
    ]
    check(
        "a park write that fails twice leaves one trace comment and no mark",
        "pwk-2b.json" not in events()
        and len(trace_bodies) == 1
        and "plain comment" in trace_bodies[0]
        and json.loads(scenario_file.read_text(encoding="utf-8"))["issues"]["301"].get(
            "labels"
        )
        is None
        and [
            call
            for call in calls
            if call[:4] == ["issues", "edit", "301", "--add-labels"]
            and event_rules.NEEDS_OWNER_LABEL in call
        ]
        != [],
    )

    # the stubborn write: the create lands and the retry fails, so the trace
    # comment names the failed write, and the label set holds a label that
    # no entity carries
    write_scenario(
        {
            "issues_list": [],
            "issues": {"302": {"index": 302, "body": ready_body(), "comments": []}},
            "pulls_list": [],
            "pulls": {},
            "label_set": status_set,
            "labels_edit_fail": [event_rules.NEEDS_OWNER_LABEL],
        }
    )
    event_rules.handle_payload(
        "issues", label_event(302, ["status/needs-input"]), "pwk-3a"
    )
    common.store_json(state / "breedgate.json", {"302": {"starts": 2}})
    event_rules.handle_payload(
        "issues", label_event(302, [], sender=AGENT, action="label_cleared"), "pwk-3b"
    )
    calls = tea_calls()
    after = json.loads(scenario_file.read_text(encoding="utf-8"))
    check(
        "a retry that fails after the create leaves the trace comment",
        "pwk-3b.json" not in events()
        and event_rules.NEEDS_OWNER_LABEL in after["label_set"]
        and after["issues"]["302"].get("labels") is None
        and len(
            [
                " ".join(call[3:])
                for call in calls
                if call[:3] == ["comments", "add", "302"]
                and "did not land" in " ".join(call[3:])
            ]
        )
        == 1,
    )


park_write_rows()


# ------------------------------------- the closed-entity feedback rule


# the feedback rule of a start label on a closed entity (issue 1002, the
# label shape of issue 1042, landing 2): the label router drops the
# delivery of a closed entity, and the person who set a start label learned
# no cause on the entity. One comment names the closed state, and no leg
# starts. A comment of a person on a closed entity stays silent, because
# the words of a comment name no start
def closed_entity_command_rows() -> None:
    """The rows of the closed-entity feedback of the label router."""
    clear_spool()
    comments_before = len(park_comments())
    spawns_before = len(spawns())

    # a start label of a person on a closed issue (issue 1002, the label
    # shape of issue 1042, landing 2): the router drops the entity, and one
    # comment names the closed state, so the person who set the label learns
    # why no leg started
    event_rules.handle_payload(
        "issues",
        label_event(160, [event_rules.READY_LABEL], state_name="closed"),
        "cl-1",
    )
    bodies = park_comments()[comments_before:]
    check(
        "a ready status on a closed issue posts one cause comment and starts no leg",
        len(bodies) == 1
        and "160" in bodies[0]
        and "closed" in bodies[0]
        and event_rules.READY_LABEL in bodies[0]
        and "cl-1.json" not in events()
        and len(spawns()) == spawns_before,
    )

    calls_before = len(tea_calls())
    event_rules.handle_payload(
        "issue_comment",
        comment_event(161, "/loop more work", state_name="closed", is_pr=True),
        "cl-2",
    )
    calls = tea_calls()[calls_before:]
    check(
        "a command comment on a closed pull request posts no comment with no head read",
        len([call for call in calls if call[:2] == ["comments", "add"]]) == 0
        and "cl-2.json" not in events()
        and len(park_comments()) == comments_before + 1,
    )

    event_rules.handle_payload(
        "issue_comment",
        comment_event(160, "/watch", state_name="closed"),
        "cl-3",
    )
    check(
        "a comment of a command word on a closed entity posts no comment",
        len(park_comments()) == comments_before + 1,
    )

    event_rules.handle_payload(
        "issue_comment",
        comment_event(160, "please continue", state_name="closed"),
        "cl-4",
    )
    check(
        "a plain comment on a closed entity posts no comment and starts no leg",
        len(park_comments()) == comments_before + 1 and "cl-4.json" not in events(),
    )

    # a comment of the agent login frees nothing on a closed entity either:
    # the record voice of the loop names no end, and the sweep frees the
    # entry of the ended session
    inflight_mod.take_slot("ai/issue-162", "s-162", "sid-162", 162)
    event_rules.handle_payload(
        "issue_comment",
        comment_event(162, "the leg ended", sender=AGENT, state_name="closed"),
        "cl-5",
    )
    check(
        "an agent comment on a closed entity frees nothing and posts no comment",
        "ai/issue-162" in inflight_mod.inflight()
        and "cl-5.json" not in events()
        and len(park_comments()) == comments_before + 1,
    )
    inflight_mod.release_entity(162)


closed_entity_command_rows()


# --------------------------------------------- the campaign gate rows


# the campaign of the rows (issue 1006, stage 2): alpha blocks beta and
# gamma with after-finish, delta with the stacked-on stand-in, and eps,
# zeta, theta with after-merge. eta blocks theta with after-finish beside
# the alpha edge, so theta holds one other open blocker while eta is open.
# The issues scenario seeds the state that each walk reads: 210 is the
# source that a park holds open and a merge closes, 214 is a closed
# dependent, and 215 holds an open pull request
CAMPAIGN_JSON = {
    "slug": "demo",
    "issue": 205,
    "nodes": [
        {"id": "alpha", "issue": 210},
        {"id": "beta", "issue": 211},
        {"id": "gamma", "issue": 212},
        {"id": "delta", "issue": 213},
        {"id": "eps", "issue": 214},
        {"id": "zeta", "issue": 215},
        {"id": "theta", "issue": 216},
        {"id": "eta", "issue": 217},
    ],
    "edges": [
        {"from": "alpha", "to": "beta", "semantics": "after-finish"},
        {"from": "alpha", "to": "gamma", "semantics": "after-finish"},
        {"from": "alpha", "to": "delta", "semantics": "stacked-on"},
        {"from": "alpha", "to": "eps", "semantics": "after-merge"},
        {"from": "alpha", "to": "zeta", "semantics": "after-merge"},
        {"from": "alpha", "to": "theta", "semantics": "after-merge"},
        {"from": "eta", "to": "theta", "semantics": "after-finish"},
    ],
}


def campaign_scenario(state_210: str) -> None:
    """Seed the scenario of the campaign rows: the campaign store of the git
    stub and the issues that the walks read, with the state of the source
    issue named by the row group.
    """
    write_campaign_store(
        {
            "branches": ["origin/ai/campaign-demo"],
            "files": {
                "origin/ai/campaign-demo": json.dumps(CAMPAIGN_JSON),
            },
        }
    )
    write_scenario(
        {
            "issues_list": [],
            "issues": {
                "210": {"index": 210, "state": state_210, "body": ready_body()},
                "211": {"index": 211, "state": "open", "body": ready_body()},
                "212": {"index": 212, "state": "open", "body": ready_body()},
                "213": {"index": 213, "state": "open", "body": ready_body()},
                "214": {"index": 214, "state": "closed", "body": ready_body()},
                "215": {"index": 215, "state": "open", "body": ready_body()},
                "216": {"index": 216, "state": "open", "body": ready_body()},
                "217": {"index": 217, "state": "open", "body": ready_body()},
            },
            "pulls_list": [{"index": 250, "head": {"ref": "ai/issue-215"}}],
            "pulls": {
                "219": {
                    "index": 219,
                    "state": "closed",
                    "hasMerged": True,
                    "head": {"ref": "ai/issue-210"},
                    "body": "Closes #210",
                    "labels": [],
                },
                "220": {
                    "index": 220,
                    "state": "closed",
                    "hasMerged": True,
                    "head": {"ref": "ai/issue-210"},
                    "body": "Refs #210",
                    "labels": [],
                },
                "221": {
                    "index": 221,
                    "state": "closed",
                    "hasMerged": False,
                    "head": {"ref": "ai/issue-217"},
                    "body": "Closes #217",
                    "labels": [],
                },
                "231": {
                    "index": 231,
                    "state": "closed",
                    "hasMerged": True,
                    "head": {"ref": "ai/issue-210"},
                    "body": "Closes #210",
                    "labels": [],
                },
                "250": {"index": 250, "state": "open", "head": {"ref": "ai/issue-215"}},
            },
        }
    )


def campaign_gate_rows() -> None:
    """The rows of the campaign gate and the merge edge (issue 1006, stage 2)."""
    clear_spool()
    campaign_scenario("open")
    comments_before = len(park_comments())
    spawns_before = len(spawns())
    git_before = len(git_calls())
    calls_before = len(tea_calls())

    loop_comment(211, "work it", delivery="camp-1")
    bodies = park_comments()[comments_before:]
    git_window = git_calls()[git_before:]
    calls_window = tea_calls()[calls_before:]
    check(
        "a blocked node parks before any spawn with one comment that names its blockers",
        "camp-1.json" not in events()
        and len(bodies) == 1
        and "211" in bodies[0]
        and "campaign store blocks" in bodies[0]
        and "after-finish" in bodies[0]
        and "the issue 210 is open" in bodies[0]
        and len(spawns()) == spawns_before,
    )
    check(
        "the gate fetches the clone and lists the campaign branches of the tip",
        ["fetch", "origin"] in git_window
        and any(call[:1] == ["for-each-ref"] for call in git_window)
        and any(
            call[:2] == ["show", "origin/ai/campaign-demo:campaign.json"]
            for call in git_window
        ),
    )
    check(
        "the blocked park writes no label, because no answer of a person closes a blocker",
        not any(call[:2] == ["issues", "edit"] for call in calls_window),
    )

    loop_comment(212, "watch a blocked node", delivery="camp-2", watched=True)
    bodies = park_comments()[comments_before:]
    check(
        "a watched start of a blocked node parks the same way and queues nothing",
        "camp-2.json" not in events()
        and len(bodies) == 2
        and "campaign store blocks" in bodies[1]
        and len(spawns()) == spawns_before,
    )

    loop_comment(210, "work the source", delivery="camp-3")
    check(
        "a node with no incoming edge queues its worker leg",
        queued_event("camp-3").get("kind") == "worker"
        and queued_event("camp-3").get("branch") == "ai/issue-210",
    )
    clear_spool()

    # a read of the store that fails fails the gate open, the standing rule
    # of every read of the receiver: the leg starts, and the next trigger
    # runs the gate again
    os.environ["DISPATCHER_TEST_GIT_FAIL"] = "fetch"
    loop_comment(211, "work while the clone is unreachable", delivery="camp-4")
    os.environ.pop("DISPATCHER_TEST_GIT_FAIL")
    check(
        "a failed read of the store fails the gate open and queues the leg",
        queued_event("camp-4").get("kind") == "worker"
        and len(park_comments()) == comments_before + 2,
    )
    clear_spool()

    # the readiness park precedes the campaign park: an issue whose brief
    # holds no answer and whose node holds a blocker parks on the class
    # that a person can answer
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues"]["211"]["body"] = "## Problem\nNo readiness lines.\n"
    write_scenario(scenario)
    loop_comment(211, "unready and blocked", delivery="camp-5")
    bodies = park_comments()[comments_before:]
    check(
        "the readiness park precedes the campaign park on an unready blocked issue",
        "camp-5.json" not in events()
        and len(bodies) == 3
        and "brief is not ready" in bodies[2]
        and "campaign store blocks" not in bodies[2],
    )
    scenario["issues"]["211"]["body"] = ready_body()
    write_scenario(scenario)

    # the merge edge of a merged pull request whose closing keyword closed
    # the source issue: every dependent that holds no other open blocker
    # queues through the gated path, the fan-in of the merge
    (state / "merges.json").unlink(missing_ok=True)
    campaign_scenario("closed")
    comments_before = len(park_comments())
    event_rules.handle_payload(
        "pull_request",
        pr_event("closed", 219, "ai/issue-210", "Closes #210", merged=True),
        "camp-m1",
    )
    check(
        "the merged pull request records its merge with the linked issue and the head",
        campaigns_mod.merges().get("219") == {"head": "ai/issue-210", "issue": 210},
    )
    spool = events()
    check(
        "the merge edge queues each dependent that holds no other open blocker",
        spool.get("merge-219-camp-211.json", {}).get("kind") == "worker"
        and spool.get("merge-219-camp-212.json", {}).get("kind") == "worker"
        and spool.get("merge-219-camp-213.json", {}).get("kind") == "worker"
        and "merge-219-camp-214.json" not in spool
        and "merge-219-camp-215.json" not in spool
        and "merge-219-camp-216.json" not in spool
        and len(park_comments()) == comments_before,
    )
    check(
        "the freed dependent 216 holds another open blocker, and the walk posts no comment",
        "merge-219-camp-216.json" not in spool
        and all(
            "the issue 217 is open" not in body
            for body in park_comments()[comments_before:]
        ),
    )

    # the semantics split of a Refs stage merge: the source issue stays
    # open, so the after-finish edges hold and the merge record closes the
    # stacked-on edge alone
    (state / "merges.json").unlink(missing_ok=True)
    clear_spool()
    campaign_scenario("open")
    event_rules.handle_payload(
        "pull_request",
        pr_event("closed", 220, "ai/issue-210", "Refs #210", merged=True),
        "camp-m2",
    )
    spool = events()
    check(
        "a Refs stage merge frees the stacked-on dependent and holds the after-finish dependents",
        spool.get("merge-220-camp-213.json", {}).get("kind") == "worker"
        and "merge-220-camp-211.json" not in spool
        and "merge-220-camp-212.json" not in spool,
    )

    # a pull request that closed unmerged records nothing, because the work
    # of the blocker did not land
    event_rules.handle_payload(
        "pull_request",
        pr_event("closed", 221, "ai/issue-217", "Closes #217", merged=False),
        "camp-m3",
    )
    check(
        "a pull request that closed unmerged records nothing and starts no walk",
        "221" not in campaigns_mod.merges()
        and "merge-221-camp-216.json" not in events()
        and "merge-220-camp-213.json" in events(),
    )
    clear_spool()

    # the poll path parks a blocked node with the same comment, because the
    # gate sits inside the queue path that both paths share: the start of
    # the person rides the ready edge of the label state
    (state / "poll-cursor.json").unlink(missing_ok=True)
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues_list"] = [{"index": 211}]
    scenario["issues"]["211"]["comments"] = [
        {"id": 50, "author": "jracon", "body": "work it"}
    ]
    scenario["issues"]["211"]["labels"] = []
    write_scenario(scenario)
    fallback.poll()
    scenario["issues"]["211"]["comments"].append(
        {"id": 51, "author": "jracon", "body": "still blocked"}
    )
    scenario["issues"]["211"]["labels"] = [{"name": event_rules.READY_LABEL}]
    write_scenario(scenario)
    comments_before = len(park_comments())
    fallback.poll()
    bodies = park_comments()[comments_before:]
    check(
        "the poll path parks a blocked node with the same comment",
        len(bodies) == 1
        and "campaign store blocks" in bodies[0]
        and "the issue 210 is open" in bodies[0]
        and len(events()) == 0,
    )
    clear_spool()

    # the poll half of the merge edge: an open pull request that the last
    # pass held and the listing lost gets one detail read, and the merged
    # flag of the detail records the merge and runs the shared walk
    (state / "merges.json").unlink(missing_ok=True)
    (state / "poll-cursor.json").unlink(missing_ok=True)
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues_list"] = []
    scenario["pulls_list"] = [
        {"index": 231, "head": {"ref": "ai/issue-210"}, "body": "Closes #210"},
        {"index": 250, "head": {"ref": "ai/issue-215"}},
    ]
    write_scenario(scenario)
    fallback.poll()
    check(
        "the baseline poll records the open pull requests of the pass",
        common.load_json(state / "poll-cursor.json", {}).get("open_prs")
        == {"231": "ai/issue-210", "250": "ai/issue-215"},
    )
    scenario["pulls_list"] = [{"index": 250, "head": {"ref": "ai/issue-215"}}]
    scenario["issues"]["210"]["state"] = "closed"
    write_scenario(scenario)
    fallback.poll()
    # the sweep of the poll takes the first queued event into processed/, so
    # the walk reads both directories for the events of the merge
    walk_events = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in list((state / "events").glob("poll-merge-231-*.json"))
        + list((state / "processed").glob("poll-merge-231-*.json"))
    ]
    check(
        "the poll walk of a vanished merged pull request records the merge and queues the freed dependents",
        campaigns_mod.merges().get("231") == {"head": "ai/issue-210", "issue": 210}
        and sorted(entry.get("branch") for entry in walk_events)
        == ["ai/issue-211", "ai/issue-212", "ai/issue-213"]
        and all(entry.get("kind") == "worker" for entry in walk_events),
    )
    check(
        "the vanished pull request leaves the open map of the cursor after its read",
        common.load_json(state / "poll-cursor.json", {}).get("open_prs")
        == {"250": "ai/issue-215"},
    )
    clear_spool()


campaign_gate_rows()


# --------------------------------------------- the planner route rows


# the campaign of the planner rows (issue 1006, stage 3): issue 205 is the
# room, the nodes alpha and beta name the issues 210 and 211, and the
# history of the branch seeds the mutation gate. The base commit of a person
# carries the campaign.json of its own state, so a row drives each class of
# the findings with one delta between the base and the tip
PLANNER_JSON = {
    "slug": "demo",
    "issue": 205,
    "nodes": [
        {"id": "alpha", "issue": 210},
        {"id": "beta", "issue": 211},
    ],
    "edges": [{"from": "alpha", "to": "beta", "semantics": "after-finish"}],
}

# the promotion line of the door: the message of an agent mutation names the
# comment it promotes
PROMOTION = "Promotes comment 12 of issue 205."


# the base commit of a person, with the campaign variant a row seeds
def human_base(campaign_json: str) -> dict:
    """The base commit of the planner rows, a commit of a person that holds
    the campaign state the row seeds.
    """
    return {
        "sha": "h-base-0001",
        "author": "jracon@local",
        "message": "chore: create the campaign\n\nPromotes comment 1 of issue 205.\n",
        "files": ["campaign.json", "campaign.mmd"],
        "campaign": campaign_json,
    }


def agent_mutation(sha: str, message: str, files: list) -> dict:
    """One commit of the agent in the window of a campaign branch."""
    return {
        "sha": sha,
        "author": "claude-bot@noreply.localhost",
        "message": message,
        "files": files,
    }


def planner_scenario(history: list) -> None:
    """Seed the scenario of the planner rows: the campaign store with the
    room issue 205, and the history of the campaign branch, newest first.
    """
    write_campaign_store(
        {
            "branches": ["origin/ai/campaign-demo"],
            "files": {"origin/ai/campaign-demo": json.dumps(PLANNER_JSON)},
            "history": {"origin/ai/campaign-demo": history},
        }
    )
    write_scenario(
        {
            "issues_list": [],
            "issues": {
                "205": {"index": 205, "state": "open", "body": ready_body()},
                "210": {"index": 210, "state": "closed", "body": ready_body()},
                "211": {"index": 211, "state": "open", "body": ready_body()},
            },
            "pulls_list": [],
            "pulls": {},
        }
    )


def planner_route_rows() -> None:
    """The rows of the planner route and the mutation gate (issue 1006, stage 3)."""
    clear_spool()
    planner_scenario([])
    comments_before = len(park_comments())

    loop_comment(205, "plan the campaign", delivery="plan-1")
    entry = queued_event("plan-1")
    check(
        "a ready edge on the room issue of a campaign starts the planner leg on the campaign branch",
        entry.get("kind") == "planner"
        and entry.get("branch") == "ai/campaign-demo"
        and entry.get("entity") == 205,
    )

    loop_comment(211, "work the node", delivery="plan-2")
    entry = queued_event("plan-2")
    check(
        "an issue that a campaign names as a node keeps the worker path",
        entry.get("kind") == "worker" and entry.get("branch") == "ai/issue-211",
    )
    clear_spool()

    # the watched variant of the start takes the same route
    loop_comment(205, "plan the campaign again", delivery="plan-3", watched=True)
    entry = queued_event("plan-3")
    check(
        "a watched start on the room issue starts the windowed planner leg",
        entry.get("kind") == "planner"
        and entry.get("branch") == "ai/campaign-demo"
        and entry.get("windowed") is True,
    )
    clear_spool()

    # the sweep spawns the planner leg on the campaign branch, and the spawn
    # carries no base and no resume: the branch exists, and a repeated run
    # reads the room fresh
    loop_comment(205, "plan it again", delivery="plan-4")
    spool_mod.sweep()
    argv = spawns()[-1]["argv"]
    check(
        "the sweep spawns the planner leg with no base flag and no resume flag",
        argv[:3] == ["spawn", "genixis-test", "ai/campaign-demo"]
        and "--verified-trunk" not in argv
        and "--resume" not in argv
        and "planner leg of the factory loop" in argv[-1]
        and "Promotes comment" in argv[-1]
        and "Open no pull request" in argv[-1],
    )
    clear_spool()

    # a store read that fails fails the route open: the start falls back to
    # the worker path of the room issue
    os.environ["DISPATCHER_TEST_GIT_FAIL"] = "fetch"
    loop_comment(205, "plan while the clone is unreachable", delivery="plan-5")
    os.environ.pop("DISPATCHER_TEST_GIT_FAIL")
    entry = queued_event("plan-5")
    check(
        "a failed store read fails the planner route open onto the worker path",
        entry.get("kind") == "worker" and entry.get("branch") == "ai/issue-205",
    )
    clear_spool()

    # the mutation bound, the breed template read exactly: the limit-th
    # mutation lands inside the budget, so a window of two mutations starts
    # the planner leg, and no park comment lands
    planner_scenario(
        [
            agent_mutation(
                "a-mut-0002",
                f"feat(campaign): add the node gamma\n\n{PROMOTION}\n",
                ["campaign.json", "campaign.mmd"],
            ),
            agent_mutation(
                "a-mut-0001",
                f"feat(campaign): add the node delta\n\n{PROMOTION}\n",
                ["campaign.json", "campaign.mmd"],
            ),
            human_base(json.dumps(PLANNER_JSON)),
        ]
    )
    comments_before = len(park_comments())
    loop_comment(205, "plan at the bound", delivery="plan-5b")
    entry = queued_event("plan-5b")
    check(
        "a window at the mutation bound still starts the planner leg, the limit-th mutation inside the budget",
        entry.get("kind") == "planner"
        and entry.get("branch") == "ai/campaign-demo"
        and len(park_comments()) == comments_before,
    )
    clear_spool()

    # the mutation past the bound parks the room in the needs-owner shape
    planner_scenario(
        [
            agent_mutation(
                "a-mut-0003",
                f"feat(campaign): add the node epsilon\n\n{PROMOTION}\n",
                ["campaign.json", "campaign.mmd"],
            ),
            agent_mutation(
                "a-mut-0002",
                f"feat(campaign): add the node gamma\n\n{PROMOTION}\n",
                ["campaign.json", "campaign.mmd"],
            ),
            agent_mutation(
                "a-mut-0001",
                f"feat(campaign): add the node delta\n\n{PROMOTION}\n",
                ["campaign.json", "campaign.mmd"],
            ),
            human_base(json.dumps(PLANNER_JSON)),
        ]
    )
    comments_before = len(park_comments())
    calls_before = len(tea_calls())
    loop_comment(205, "plan past the bound", delivery="plan-6")
    calls = tea_calls()[calls_before:]
    bodies = park_comments()[comments_before:]
    check(
        "a window past the mutation bound parks the room with the escalation comment and the needs-owner label",
        "plan-6.json" not in events()
        and len(bodies) == 1
        and "ai/campaign-demo" in bodies[0]
        and "past the bound of 2" in bodies[0]
        and "jracon" in bodies[0]
        and [
            "issues",
            "edit",
            "205",
            "--add-labels",
            "needs-owner",
            "--repo",
            REPO,
        ]
        in calls,
    )

    # the plain answer of a person on the stopped room takes the same route,
    # and the gate answers the prose with the finding it still holds
    event_rules.handle_payload(
        "issue_comment",
        comment_event(205, "the owner reviewed the commits", labels=["needs-owner"]),
        "plan-7",
    )
    bodies = park_comments()[comments_before:]
    check(
        "a plain answer on the stopped room re-runs the mutation gate and parks it again",
        "plan-7.json" not in events()
        and len(bodies) == 2
        and "past the bound of 2" in bodies[1],
    )
    clear_spool()

    # the walk stays on the first-parent chain of the branch: the catch-up
    # merge of the agent sits in the window as a commit that names no file,
    # the walk crosses it, and the base commit of a person below it bounds
    # the window, so a trunk that moved between campaign runs cuts nothing
    planner_scenario(
        [
            agent_mutation(
                "a-merge-0001",
                "chore: merge origin/main into ai/campaign-demo\n",
                [],
            ),
            agent_mutation(
                "a-mut-0001",
                f"feat(campaign): add the node delta\n\n{PROMOTION}\n",
                ["campaign.json", "campaign.mmd"],
            ),
            human_base(json.dumps(PLANNER_JSON)),
        ]
    )
    comments_before = len(park_comments())
    git_before = len(git_calls())
    loop_comment(205, "plan across the merge", delivery="plan-7b")
    git_window = git_calls()[git_before:]
    entry = queued_event("plan-7b")
    check(
        "the walk of a window that holds a catch-up merge reads the first-parent chain and starts the planner leg",
        entry.get("kind") == "planner"
        and any(call[:1] == ["log"] and "--first-parent" in call for call in git_window)
        and len(park_comments()) == comments_before,
    )
    clear_spool()

    # the class findings survive the merge: the base commit of a person below
    # the merge holds the campaign file, so a semantics change between it and
    # the tip escalates through the landed merge
    planner_scenario(
        [
            agent_mutation(
                "a-merge-0001",
                "chore: merge origin/main into ai/campaign-demo\n",
                [],
            ),
            agent_mutation(
                "a-mut-0001",
                f"feat(campaign): add the node delta\n\n{PROMOTION}\n",
                ["campaign.json", "campaign.mmd"],
            ),
            human_base(
                json.dumps(
                    {
                        **PLANNER_JSON,
                        "edges": [
                            {
                                "from": "alpha",
                                "to": "beta",
                                "semantics": "after-merge",
                            }
                        ],
                    }
                )
            ),
        ]
    )
    comments_before = len(park_comments())
    loop_comment(205, "plan the merged graph", delivery="plan-7c")
    body = park_comments()[comments_before:][-1]
    check(
        "a semantics change below a catch-up merge still parks the room",
        "plan-7c.json" not in events()
        and "changed its semantics from after-merge to after-finish" in body,
    )
    clear_spool()

    # a semantics change between the base of a person and the tip escalates,
    # and the message names the edge and the two semantics words
    planner_scenario(
        [
            agent_mutation(
                "a-mut-0001",
                f"feat(campaign): add the node delta\n\n{PROMOTION}\n",
                ["campaign.json", "campaign.mmd"],
            ),
            human_base(
                json.dumps(
                    {
                        **PLANNER_JSON,
                        "edges": [
                            {
                                "from": "alpha",
                                "to": "beta",
                                "semantics": "after-merge",
                            }
                        ],
                    }
                )
            ),
        ]
    )
    comments_before = len(park_comments())
    loop_comment(205, "plan the changed graph", delivery="plan-8")
    body = park_comments()[comments_before:][-1]
    check(
        "a semantics change in the window parks the room and names the edge",
        "plan-8.json" not in events()
        and "changed its semantics from after-merge to after-finish" in body
        and "jracon" in body,
    )
    clear_spool()

    # a budget change between the base of a person and the tip escalates
    planner_scenario(
        [
            agent_mutation(
                "a-mut-0001",
                f"feat(campaign): add the node delta\n\n{PROMOTION}\n",
                ["campaign.json", "campaign.mmd"],
            ),
            human_base(
                json.dumps(
                    {
                        **PLANNER_JSON,
                        "nodes": [
                            {"id": "alpha", "issue": 210, "budgets": {"hours": "2"}},
                            {"id": "beta", "issue": 211},
                        ],
                    }
                )
            ),
        ]
    )
    comments_before = len(park_comments())
    loop_comment(205, "plan the budgeted graph", delivery="plan-9")
    body = park_comments()[comments_before:][-1]
    check(
        "a budget change in the window parks the room and names the node",
        "plan-9.json" not in events() and "the node alpha changed its budgets" in body,
    )
    clear_spool()

    # the promotion door: an agent mutation that cites no comment escalates
    planner_scenario(
        [
            agent_mutation(
                "a-mut-0001",
                "feat(campaign): add the node delta\n",
                ["campaign.json", "campaign.mmd"],
            ),
            human_base(json.dumps(PLANNER_JSON)),
        ]
    )
    comments_before = len(park_comments())
    loop_comment(205, "plan the uncited graph", delivery="plan-10")
    body = park_comments()[comments_before:][-1]
    check(
        "an agent mutation that cites no comment parks the room",
        "plan-10.json" not in events() and "cites no comment it promotes" in body,
    )
    clear_spool()

    # the same-commit view: an agent mutation without the view escalates
    planner_scenario(
        [
            agent_mutation(
                "a-mut-0001",
                f"feat(campaign): add the node delta\n\n{PROMOTION}\n",
                ["campaign.json"],
            ),
            human_base(json.dumps(PLANNER_JSON)),
        ]
    )
    comments_before = len(park_comments())
    loop_comment(205, "plan the viewless graph", delivery="plan-11")
    body = park_comments()[comments_before:][-1]
    check(
        "an agent mutation without the view in the same commit parks the room",
        "plan-11.json" not in events()
        and "not campaign.mmd in the same commit" in body,
    )
    clear_spool()

    # the poll path takes the same route: the ready edge of the poll on the
    # room issue starts the planner leg through the shared queue path
    planner_scenario([])
    (state / "poll-cursor.json").unlink(missing_ok=True)
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["issues_list"] = [{"index": 205}]
    scenario["issues"]["205"]["comments"] = []
    scenario["issues"]["205"]["labels"] = []
    write_scenario(scenario)
    fallback.poll()
    scenario["issues"]["205"]["labels"] = [{"name": event_rules.READY_LABEL}]
    write_scenario(scenario)
    fallback.poll()
    poll_events = [
        entry for entry in events().values() if entry.get("kind") == "planner"
    ]
    check(
        "the ready edge of the poll on the room issue starts the planner leg",
        len(poll_events) == 1
        and poll_events[0].get("branch") == "ai/campaign-demo"
        and poll_events[0].get("entity") == 205,
    )
    clear_spool()

    # the hand route prints the same planner brief, and the naming line and
    # the usage answer the role; the catch-up merge message rides in quotes,
    # the form that one plain shell call parses
    code, text, err = run_prompt("planner", "205")
    check(
        "the prompt command prints the planner brief of the room issue",
        code == 0
        and "planner leg of the factory loop" in text
        and "room issue 205" in text
        and "Promotes comment" in text
        and "project campaign add-node" in text
        and 'merge --no-ff origin/main -m "chore:' in text
        and "Open no pull request" in text
        and prompt_naming_line() == err,
    )
    clear_spool()


planner_route_rows()


class RecordCatcher(logging.Handler):
    """Collect the level and the message of each log record, for one row."""

    def __init__(self) -> None:
        """Start with no collected line."""
        super().__init__()
        self.lines: list[tuple[str, str]] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Append the level and the formatted message of one record."""
        self.lines.append((record.levelname, record.getMessage()))


def logged(action) -> list[tuple[str, str]]:
    """The level and message pairs that one action logs."""
    catcher = RecordCatcher()
    common.log.addHandler(catcher)
    try:
        action()
    finally:
        common.log.removeHandler(catcher)
    return catcher.lines


def write_failure_rows() -> None:
    """The rows of issue 1087: a refused write leaves a trace in the journal."""
    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["comments_add_fail"] = "Error: access token does not exist\nsecond line\n"
    write_scenario(scenario)
    refused = logged(lambda: event_rules.post_comment(1087, "a refused record"))
    check(
        "a refused comment logs one error with the entity, exit status, and stderr",
        [line for line in refused if line[0] == "ERROR"]
        == [
            (
                "ERROR",
                "could not comment on entity 1087: tea answered 1: "
                "Error: access token does not exist second line",
            )
        ],
    )
    check(
        "a refused comment leaves no info line that claims the post",
        not any(level == "INFO" for level, _ in refused),
    )
    del scenario["comments_add_fail"]
    write_scenario(scenario)
    check(
        "a posted comment logs its info line",
        ("INFO", "comment on entity 1087: a posted record")
        in logged(lambda: event_rules.post_comment(1087, "a posted record")),
    )


write_failure_rows()


def write_login_rows() -> None:
    """The rows of issue 1087: a dead write login shows as one error."""
    login_error = (
        "ERROR",
        "the write login dispatcher-bot failed its authenticated read: "
        "tea answered 1: Error: access token does not exist",
    )

    def start_receiver() -> None:
        # serve() with a server that returns at once, so the start of the
        # receiver runs and the call comes back
        class StoppedServer:
            def __init__(self, *_args) -> None:
                pass

            def serve_forever(self) -> None:
                for thread in threading.enumerate():
                    if thread.name == "write-login-check":
                        thread.join()

        real = receiver.ThreadingHTTPServer
        setattr(receiver, "ThreadingHTTPServer", StoppedServer)
        try:
            receiver.serve()
        finally:
            setattr(receiver, "ThreadingHTTPServer", real)

    def writes() -> None:
        event_rules.post_comment(1087, "a lost record")
        event_rules.label_write(1087, "--add-labels", "status/needs-review")

    def walk_that_writes() -> None:
        writes()

    scenario = json.loads(scenario_file.read_text(encoding="utf-8"))
    scenario["dead_login"] = DISPATCHER
    write_scenario(scenario)
    clear_spool()
    real_walk = spool_mod.release_dead_sessions
    setattr(common, "TEA_WRITE_LOGIN", DISPATCHER)
    try:
        event_rules.login_reported.clear()
        started = logged(start_receiver)
        check(
            "the start of the receiver reports a dead write login",
            [line for line in started if line[0] == "ERROR"] == [login_error],
        )
        setattr(spool_mod, "release_dead_sessions", walk_that_writes)
        passes = [logged(spool_mod.sweep), logged(spool_mod.sweep)]
        check(
            "each sweep pass that writes reports a dead write login once",
            [lines.count(login_error) for lines in passes] == [1, 1],
        )
        # each label write alone, so no earlier report hides its own check
        for name, write in (
            (
                "label change",
                lambda: event_rules.label_write(1087, "--add-labels", "kind/bug"),
            ),
            ("label create", lambda: event_rules.label_create("kind/bug")),
        ):
            event_rules.login_reported.clear()
            check(
                f"a refused {name} alone reports a dead write login",
                logged(write).count(login_error) == 1,
            )
        del scenario["dead_login"]
        write_scenario(scenario)
        healthy = logged(start_receiver) + logged(spool_mod.sweep)
        check(
            "a live write login logs no error",
            not any(level == "ERROR" for level, _ in healthy),
        )
    finally:
        setattr(spool_mod, "release_dead_sessions", real_walk)
        setattr(common, "TEA_WRITE_LOGIN", "")
        event_rules.login_reported.clear()


write_login_rows()

os.environ["DISPATCHER_TEST_SYSTEMD_RUN_LOG"] = str(scope_log)

server.shutdown()
server.server_close()
shutil.rmtree(root, ignore_errors=True)

failed = [name for name, ok in results if not ok]
print("%d of %d checks pass" % (len(results) - len(failed), len(results)))
if failed:
    print("failed: " + ", ".join(failed))
    sys.exit(1)
