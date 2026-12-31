"""The forge policy home: the verb tables of tea and gh, the ownership rule, the trunk rules, and the
filing check of the Readiness lines.

The hook of a harness session delegates each tea, gh, git push, and git commit command here, and a
person at a terminal runs the same policy under the name tea-wrapper, which claude.nix installs in
every home. The
wrapper judges one plain command. It prints the response envelope of the project tool
(modules/programs/cli/project/internal/spec) and exits from the vendored table: 0 for an allow and for
no opinion, 2 for a wrong call, 7 for each refusal, an ask or a deny. The session plumbing stays with
the hook: the tokenizer, the compound check, and the headless conversion (forge-hook.py). See
docs/agent-context.md.
"""

import json
import os
import re
import shlex
import subprocess
import sys
import time

ALLOW, DENY, ASK = "allow", "deny", "ask"

# the one repository that every project may open issues in and comment on: the issues
# of the global instructions and the cross-instance reports of a leg live in it (see
# the global CLAUDE.md and the factory skill)
ISSUE_REPO = "jracon/genixis"

# options that choose another repository, login, or server
SELECT_LONG = {"--login", "--org", "--owner", "--remote"}
SELECT_SHORT = {"-R", "-l"}
REPO_FLAGS = {"--repo", "-r"}

# `-R` means a repository in gh and a login discovery remote in tea
GH_REPO_FLAGS = {"--repo", "-R"}

TEA_ENTITIES = {
    "c": "comments",
    "comment": "comments",
    "comments": "comments",
    "i": "issues",
    "issue": "issues",
    "issues": "issues",
    "label": "labels",
    "labels": "labels",
    "pr": "pulls",
    "pull": "pulls",
    "pulls": "pulls",
    "whoami": "whoami",
}

# the flags that tea takes before the verb, from `tea <entity> --help` of tea 0.16.0. The walk of
# verb_first needs to know which flag takes a value: a value is never a verb, and the word after a
# switch can be one. A flag that these sets do not hold asks, so a new flag of a tea release fails
# closed until a set names it. A known flag that changes its kind in a release fails open. When a
# switch starts to take a value, the walk reads that value as the verb. When a value flag becomes a
# switch, the walk joins the verb to the flag. No gate check compares the sets with tea (#1095).
GLOBAL_SWITCHES = {"--debug", "--help", "--vvv", "-h"}
TARGET_FLAGS = {
    "--login",
    "--output",
    "--remote",
    "--repo",
    "-R",
    "-l",
    "-o",
    "-r",
}
PAGE_FLAGS = {"--limit", "--lm", "--page", "-p"}
# per entity: the switches, then the flags that take a value
ENTITY_FLAGS = {
    "comments": (set(), TARGET_FLAGS | {"--description", "-d"}),
    "issues": (
        {"--comments"},
        TARGET_FLAGS
        | PAGE_FLAGS
        | {
            "--assignee",
            "--author",
            "--fields",
            "--from",
            "--keyword",
            "--kind",
            "--labels",
            "--mentions",
            "--milestones",
            "--org",
            "--owner",
            "--state",
            "--until",
            "-A",
            "-F",
            "-K",
            "-L",
            "-M",
            "-a",
            "-f",
            "-k",
            "-m",
            "-u",
        },
    ),
    "labels": (
        {"--exclude-org", "--save", "-s"},
        TARGET_FLAGS | PAGE_FLAGS | {"--org"},
    ),
    "pulls": (
        {"--comments"},
        TARGET_FLAGS | PAGE_FLAGS | {"--fields", "--state", "-f"},
    ),
    "whoami": (set(), set()),
}

# the options that add or remove labels: the edit verbs carry --add-labels and --remove-labels, the create
# verbs carry --labels, and -L is the short form of both (issue 380)
LABEL_FLAGS = {"--add-labels", "--labels", "--remove-labels", "-L"}

# the options of tea pulls merge that take a value and do not change the target or the kind of merge
MERGE_TEXT_FLAGS = {"--message", "--output", "--title", "-m", "-o", "-t"}
MERGE_STYLE_FLAGS = {"--style", "-s"}

# the options of tea issues edit and tea pulls edit that change the title or the body only
EDIT_TEXT_FLAGS = {"--description", "--description-file", "--title", "-d", "-t"}

# the flag of the create and edit verbs that posts the body of an entity from a file; the forge and its
# public mirror carry the posted file, so the scratch directory of the worktree is the only directory that
# the value may name (issue 237)
DESCRIPTION_FILE_FLAGS = {"--description-file"}
# the options of tea issues create that name the body of the issue in the command itself; the filing
# check reads the value of the last one, because a later flag overwrites an earlier one in the option
# parser of tea
DESCRIPTION_FLAGS = {"--description", "-d"}
# the other options of tea issues create that take a value; the walk of the filing check skips the value
# of each one, so a value that names a description flag steers no read of the body (issue 1021). The
# login and remote options sit in the set for completeness: the select rule asks for them before the
# filing check runs.
CREATE_VALUE_FLAGS = {
    "--assignees",
    "--deadline",
    "--labels",
    "--login",
    "--milestone",
    "--referenced-version",
    "--remote",
    "--repo",
    "--title",
    "-D",
    "-L",
    "-R",
    "-a",
    "-l",
    "-m",
    "-r",
    "-t",
    "-v",
}
SCRATCH = ".scratch"

# the tracked script of the commit subject walk, read from the root of the working directory
SUBJECT_SCRIPT = os.path.join(".forgejo", "scripts", "check-commit-subjects.sh")

# an agent merges a feature pull request into its composition branch, by squash; see the global CLAUDE.md
COMPOSITION_SUFFIX = "/composition"

OWNER_REPO = re.compile(r"^[^/\s:]+/[^/\s:]+$")

# the color sequences that tea writes into a pipe also, for example in `tea --version`
ANSI = re.compile(r"\x1b\[[0-9;]*m")

# the Readiness line shape of the readiness gate (modules/services/dispatcher/events.py). The
# filing check reads the body of each tea issues create through the same rules, so no leg files
# an issue that the gate parks (issue 1016). The store ships the wrapper and the dispatcher
# apart (claude.nix and dispatcher.nix copy each file into its own store path), so no import
# binds the two parsers: this copy is a functional twin, and the readiness-parsers check of
# the flake gate proves that both parsers give the same report on one fixture set
# (lib/checks.nix)
READINESS_LINE = re.compile(
    r"^[^\S\n]*readiness[^\S\n]+([a-f])[^\S\n]*:[^\S\n]*(\S.*?)[^\S\n]*$",
    re.IGNORECASE | re.MULTILINE,
)
SEEDED_ANSWER = re.compile(r"^seeded$", re.IGNORECASE)
NO_ANSWER = re.compile(r"^no[\s-]+answer\b", re.IGNORECASE)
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

# the exit codes of the vendored table that the wrapper emits (modules/programs/cli/project/internal/spec)
SUCCESS = 0
ARG_ERROR = 2
PERMISSION_DENIED = 7
UNAVAILABLE = 12

EXIT_NAMES = {
    ARG_ERROR: "ARG_ERROR",
    PERMISSION_DENIED: "PERMISSION_DENIED",
    UNAVAILABLE: "UNAVAILABLE",
}

USAGE = (
    "usage: tea-wrapper [--dry-run] tea <command...> "
    "or tea-wrapper check-permissions -- <command...>"
)


class Context:
    """The working repository, read from git on first use."""

    def __init__(self, cwd):
        """Hold the working directory and an empty cache of git answers."""
        self.cwd = cwd or os.getcwd()
        self._cache = {}

    def git(self, *args):
        """Run one git command in the working directory and cache its stdout, or None on a failure."""
        key = args
        if key not in self._cache:
            try:
                run = subprocess.run(
                    ["git", *args],
                    cwd=self.cwd,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                self._cache[key] = run.stdout.strip() if run.returncode == 0 else None
            except (OSError, subprocess.SubprocessError):
                self._cache[key] = None
        return self._cache[key]

    @property
    def slug(self):
        """The owner/name slug of the origin remote, or None when the remote names no URL."""
        url = self.git("remote", "get-url", "origin")
        if not url:
            return None
        parts = [
            p
            for p in re.split(r"[:/]", url.removesuffix("/").removesuffix(".git"))
            if p
        ]
        return "/".join(parts[-2:]) if len(parts) >= 2 else None

    @property
    def branch(self):
        """The name of the current branch, or None when git names none."""
        return self.git("branch", "--show-current") or None

    @property
    def remotes(self):
        """The names of the configured remotes, as a list of words."""
        return (self.git("remote") or "").split()

    @property
    def defaults(self):
        """The branch names that count as a default: main, master, the project config, and the origin head."""
        names = {"main", "master"}
        default = self.git("config", "project.defaultBranch")
        if not default:
            head = self.git("symbolic-ref", "--short", "refs/remotes/origin/HEAD")
            default = head.removeprefix("origin/") if head else None
        if default:
            names.add(default)
        return names

    @property
    def bases(self):
        """The branch names that another branch started from, one projectBase entry each."""
        # a branch that another branch started from, through `project open --from`
        lines = self.git("config", "--get-regexp", r"^branch\..*\.projectbase$") or ""
        return {
            line.split(None, 1)[-1].removeprefix("origin/")
            for line in lines.splitlines()
        }

    @property
    def human_labels(self):
        """The label names that only a person adds or removes, folded to lower case."""
        # labels that only a person adds or removes: each value of forge.humanLabels is a comma-separated list
        values = self.git("config", "--get-all", "forge.humanLabels") or ""
        return {
            name.strip().casefold()
            for line in values.splitlines()
            for name in line.split(",")
            if name.strip()
        }

    @property
    def has_human_labels(self):
        """True when the project config carries the forge.humanLabels key, also when the value names no label."""
        # a project lets an agent change labels only when it sets the key, also when the value names no label
        return self.git("config", "--get-all", "forge.humanLabels") is not None

    def is_trunk(self, name):
        """Return True when the branch name names a default branch or a trunk."""
        return name in self.defaults or name == "trunk" or name.endswith("/trunk")

    def is_base(self, name):
        """Return True when the branch name names an integration branch of the projectBase entries."""
        # an integration branch, for example a composition branch: an orchestrator can push it after a prompt
        return name in self.bases

    @property
    def login(self):
        """Return the login of the tea session, or None when tea does not show it."""
        if "whoami" not in self._cache:
            try:
                run = subprocess.run(
                    ["tea", "whoami"],
                    cwd=self.cwd,
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                # the login stands behind a hash sign, for example '# claude-bot'; tea 0.16.0 prints a blank
                # line before the login line and pads it with spaces, so the hash line is not always the first
                lines = (
                    run.stdout.splitlines()
                    if run.returncode == 0 and run.stdout
                    else []
                )
                found = ""
                for line in lines:
                    stripped = ANSI.sub("", line).strip()
                    if stripped.startswith("#"):
                        found = stripped[1:].strip()
                        break
            except (OSError, subprocess.SubprocessError):
                found = ""
            self._cache["whoami"] = found or None
        return self._cache["whoami"]

    def tea_json(self, *command):
        """Run a read-only tea command and return its JSON output as a dict, or None."""
        try:
            run = subprocess.run(
                ["tea", *command],
                cwd=self.cwd,
                capture_output=True,
                text=True,
                timeout=15,
            )
            data = json.loads(run.stdout) if run.returncode == 0 else None
        except (OSError, subprocess.SubprocessError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def issue(self, index):
        """Return issue `index` of the working repository as a dict from tea, or None."""
        return self.tea_json("issues", index, "--output", "json")

    def pull(self, index):
        """Return pull request `index` of the working repository as a dict from tea, or None."""
        return self.tea_json("pulls", index, "--output", "json")


def plain_words(words):
    """Return the words after any leading `NAME=value` assignments."""
    while words and re.match(r"^[A-Za-z_]\w*=", words[0]):
        words = words[1:]
    return words


def select_flags(args, repo_flags):
    """Return the values of repo flags and a list of reasons for flags that select a login or a server."""
    repos, reasons = [], []
    i = 0
    while i < len(args):
        arg = args[i]
        name, eq, value = arg.partition("=")
        if arg.startswith("--") and not eq:
            value = None
        if name in repo_flags:
            if eq:
                repos.append(value)
            elif i + 1 < len(args):
                repos.append(args[i + 1])
                i += 1
            else:
                reasons.append(f"{name} has no value")
        elif name in SELECT_LONG or (name in SELECT_SHORT and name not in repo_flags):
            reasons.append(f"{name} selects another login or remote")
        i += 1
    return repos, reasons


def names_repo(args, repo_flags, repo):
    """True when a repo flag of the command names `repo`."""
    found, _ = select_flags(args, repo_flags)
    return repo in found


def other_repo(args, ctx, repo_flags, allowed_extra=None, check_positional=True):
    """Return a reason when the command names a repository other than the working repository."""
    repos, reasons = select_flags(args, repo_flags)
    if reasons:
        return reasons[0]
    for repo in repos:
        if repo != ctx.slug and repo != allowed_extra:
            return f"names the repository {repo}, not the working repository"
    if check_positional:
        for i, arg in enumerate(args):
            # the value of a repo flag was judged above
            if i and args[i - 1] in repo_flags:
                continue
            if not arg.startswith("-") and ("://" in arg or OWNER_REPO.match(arg)):
                return f"the argument {arg} can name another repository"
    return None


def has_dollar(args):
    """Return True when any word of the command holds a dollar sign."""
    return any("$" in a for a in args)


def is_help(args):
    """True when `--help` is the last word and only words stand before it, so no flag can take it as a value."""
    return (
        bool(args)
        and args[-1] == "--help"
        and not any(a.startswith("-") or "$" in a for a in args[:-1])
    )


def human_label(args, ctx):
    """Return the first human-only label that a label option of the command names, or None."""
    names = []
    for i, arg in enumerate(args):
        name, eq, value = arg.partition("=")
        if name not in LABEL_FLAGS:
            continue
        if eq:
            names += value.split(",")
        elif i + 1 < len(args):
            names += args[i + 1].split(",")
    protected = ctx.human_labels
    for label in names:
        if label.strip().casefold() in protected:
            return label.strip()
    return None


def labels_only(args):
    """True when tea issues edit changes labels only: one issue number, label flags, and a repo flag."""
    labels = False
    words = []
    i = 0
    while i < len(args):
        arg = args[i]
        name, eq, _ = arg.partition("=")
        if name in LABEL_FLAGS:
            labels = True
            if not eq:
                if i + 1 >= len(args):
                    return False
                i += 1
        elif name in REPO_FLAGS:
            if not eq:
                if i + 1 >= len(args):
                    return False
                i += 1
        elif arg.startswith("-"):
            return False
        else:
            words.append(arg)
        i += 1
    return labels and len(words) == 3 and words[2].isdigit()


# the wake label family of the factory loop (issue 1042, landing 2): the end act of a leg, one fixed
# name or one name with the number of the next issue of the flow behind a slash
WAKE_LABEL_RE = re.compile(r"^wake(/\d+)?$", re.IGNORECASE)


def wake_label_parts(args):
    """The wake family labels of one tea command, as (added, removed, entity).

    The entity is the number that the command names, or None. The walk reads the same label flags
    as human_label, and the value of a flag may carry several names behind commas.
    """
    added, removed, entity = [], [], None
    i = 0
    while i < len(args):
        arg = args[i]
        name, eq, value = arg.partition("=")
        if name in LABEL_FLAGS:
            values = value.split(",") if eq else []
            if not eq and i + 1 < len(args):
                values = args[i + 1].split(",")
            wakes = [v.strip() for v in values if WAKE_LABEL_RE.match(v.strip() or "-")]
            if name == "--remove-labels":
                removed += wakes
            else:
                added += wakes
        elif not arg.startswith("-") and arg.isdigit() and entity is None:
            entity = arg
        i += 1
    return added, removed, entity


def inflight_entity(ctx):
    """The entity number that the in-flight entry of the current branch names, or None.

    The dispatcher of the factory loop holds one state directory per instance under the state home
    of the user, and each inflight.json maps the branch of a running leg to its entity. A session
    outside a leg, a branch with no entry, and an unreadable map all answer None, and the caller
    denies the write: the rule fails closed.
    """
    branch = ctx.branch
    if not branch:
        return None
    home = os.path.expanduser("~/.local/state")
    try:
        names = sorted(
            name for name in os.listdir(home) if name.startswith("dispatcher")
        )
    except OSError:
        return None
    for name in names:
        try:
            with open(
                os.path.join(home, name, "inflight.json"), encoding="utf-8"
            ) as handle:
                state = json.load(handle)
        except (OSError, ValueError):
            continue
        entry = state.get(branch) if isinstance(state, dict) else None
        if isinstance(entry, dict):
            number = entry.get("entity")
            return number if isinstance(number, int) else None
    return None


def wake_label_rule(args, ctx):
    """Judge the wake label writes of one tea command (issue 1042, landing 2).

    A leg sets the wake label only on the entity of its own in-flight entry, so the allow reads the
    in-flight map for the current branch and compares the entity. The dispatcher alone consumes the
    label, so a removal by a session is a refusal. A create verb names no running leg, so a wake
    label on a create is a refusal too. The rule runs before the plain label-edit allow, so the
    wake family never rides that route.
    """
    added, removed, entity = wake_label_parts(args)
    if not added and not removed:
        return None
    if removed:
        return DENY, "the dispatcher alone consumes a wake label, no session removes it"
    own = inflight_entity(ctx)
    if own is None or entity is None or int(entity) != own:
        return (
            DENY,
            "the wake label belongs on the entity of the in-flight entry of this branch, "
            f"and the command names entity {entity or 'none'}",
        )
    return (
        ALLOW,
        f"the wake label of the leg of branch {ctx.branch} on entity {entity}",
    )


def outside_scratch(args):
    """Return a reason when a description file flag names a path outside the scratch directory.

    The value must name a path under the scratch directory of the worktree, relative to the worktree root,
    because the forge and its public mirror carry the file that the command posts.
    """
    for i, arg in enumerate(args):
        name, eq, value = arg.partition("=")
        if name not in DESCRIPTION_FILE_FLAGS:
            continue
        if not eq:
            if i + 1 >= len(args):
                return f"{name} has no value"
            value = args[i + 1]
        path = os.path.normpath(value)
        if os.path.isabs(path) or not path.startswith(SCRATCH + os.sep):
            return (
                f"{name} names {value}, which is not under {SCRATCH}/ of the worktree"
            )
    return None


def readiness_report(body):
    """The unanswered classes of an issue body, as (missing, anonymous).

    The report holds the rules of the readiness gate of the dispatcher, word for word: a class
    counts as answered when one line of the body names it with a non-empty answer, a whole
    answer of the word seeded counts as no answer, and an answer that starts with the words no
    answer counts as no answer. The first answered line of a class counts. A not-applicable
    that names no answerer counts as anonymous. The readiness-parsers check of the flake gate
    proves that this report and the report of the gate agree on one fixture set.
    """
    answered = {}
    for letter, value in READINESS_LINE.findall(body or ""):
        if SEEDED_ANSWER.match(value) or NO_ANSWER.match(value):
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


def filing_check(args, cwd):
    """Return the ask reason of a tea issues create whose body holds an open Readiness class, or None.

    The body is the value of the last description flag of the command: the inline text, or the
    content of the description file. The walk skips the value of each other option of the create
    that takes a value, so a value that names a description flag steers no read of the body.
    The outside_scratch rule runs first, so the file sits under the scratch directory of the
    worktree. A command that names no description flag posts an empty body. A file that the
    read cannot open or decode asks, so no unreadable body files an issue. The check asks and
    names each open class, because a person in a session can approve a filing on purpose.
    """
    body, path, i = "", None, 0
    while i < len(args):
        arg = args[i]
        name, eq, value = arg.partition("=")
        if name in DESCRIPTION_FLAGS:
            if eq:
                body, path = value, None
            elif i + 1 < len(args):
                body, path = args[i + 1], None
                i += 1
            else:
                return f"{name} has no value"
        elif name in DESCRIPTION_FILE_FLAGS:
            if eq:
                body, path = "", value
            elif i + 1 < len(args):
                body, path = "", args[i + 1]
                i += 1
            else:
                return f"{name} has no value"
        elif name in CREATE_VALUE_FLAGS:
            if not eq:
                if i + 1 >= len(args):
                    return f"{name} has no value"
                i += 1
        i += 1
    if path is not None:
        try:
            with open(os.path.join(cwd, path), encoding="utf-8") as handle:
                body = handle.read()
        except (OSError, ValueError):
            return f"the hook cannot read the description file {path}"
    missing, anonymous = readiness_report(body)
    if not missing and not anonymous:
        return None
    findings = [
        f"{letter.upper()} ({READINESS_CLASSES[letter]}): no Readiness answer in the body"
        for letter in missing
    ] + [
        f"{letter.upper()} ({READINESS_CLASSES[letter]}): the not-applicable names no answerer"
        for letter in anonymous
    ]
    return (
        "the body holds no accepted Readiness answer for each class A to F, and the "
        "readiness gate parks such an issue: "
        + "; ".join(findings)
        + ". Give each open class one Readiness answer, and name the answerer of each "
        "not-applicable, before you file the issue."
    )


def merge(args, ctx):
    """Judge tea pulls merge. `args` starts after the verb.

    Allow a squash merge into a branch that ends in /composition. Deny a merge into a trunk branch. Ask in every
    other case, also when tea cannot show the base branch.
    """
    if has_dollar(args):
        return ASK, "the command uses a shell variable"
    reason = other_repo(args, ctx, REPO_FLAGS, check_positional=False)
    if reason:
        return ASK, f"tea pulls merge {reason}"
    indexes, style, unknown, i = [], None, None, 0
    while i < len(args):
        arg = args[i]
        name, eq, value = arg.partition("=")
        if name in REPO_FLAGS | MERGE_TEXT_FLAGS | MERGE_STYLE_FLAGS:
            if not eq:
                if i + 1 >= len(args):
                    return ASK, f"tea pulls merge: {name} has no value"
                value = args[i + 1]
                i += 1
            if name in MERGE_STYLE_FLAGS:
                style = value
        elif arg.startswith("-"):
            unknown = unknown or name
        else:
            indexes.append(arg)
        i += 1
    if len(indexes) != 1 or not indexes[0].isdigit():
        return ASK, "tea pulls merge needs one pull request number"
    index = indexes[0]
    pull = ctx.pull(index)
    base = pull.get("base") if pull else None
    url = pull.get("url") if pull else None
    if (
        not isinstance(base, str)
        or not base
        or not isinstance(url, str)
        or not ctx.slug
    ):
        return (
            ASK,
            f"tea pulls merge: the hook cannot find the base branch of pull request {index}",
        )
    if not url.removesuffix("/").endswith(f"/{ctx.slug}/pulls/{index}"):
        return (
            ASK,
            f"tea pulls merge: pull request {index} is not in the working repository",
        )
    if ctx.is_trunk(base):
        return (
            DENY,
            f"tea pulls merge into {base}: the user merges into the default branch and trunk branches",
        )
    if unknown:
        return ASK, f"tea pulls merge: the hook does not judge the option {unknown}"
    if not base.endswith(COMPOSITION_SUFFIX):
        return ASK, f"tea pulls merge into {base}, which is not a composition branch"
    if style != "squash":
        return ASK, "tea pulls merge into a composition branch without --style squash"
    return ALLOW, f"tea pulls merge --style squash into the composition branch {base}"


def edit(args, ctx, entity):
    """Judge tea issues edit and tea pulls edit. `args` starts after the verb.

    Allow an edit that changes the title or the body of the one issue or pull request that the login of the
    session wrote. Ask in every other case, also when tea cannot show the entity or the login.
    """
    word = "issue" if entity == "issues" else "pull request"
    indexes, unknown, i = [], None, 0
    while i < len(args):
        arg = args[i]
        name, eq, _ = arg.partition("=")
        if name in REPO_FLAGS | EDIT_TEXT_FLAGS:
            if not eq:
                if i + 1 >= len(args):
                    return ASK, f"tea {entity} edit: {name} has no value"
                i += 1
        elif arg.startswith("-"):
            unknown = unknown or name
        else:
            indexes.append(arg)
        i += 1
    if len(indexes) != 1 or not indexes[0].isdigit():
        return ASK, f"tea {entity} edit needs one {word} number"
    if unknown:
        return ASK, f"tea {entity} edit: the hook does not judge the option {unknown}"
    reason = outside_scratch(args)
    if reason:
        return ASK, f"tea {entity} edit: {reason}"
    index = indexes[0]
    data = ctx.issue(index) if entity == "issues" else ctx.pull(index)
    user = data.get("user") if data else None
    url = data.get("url") if data else None
    if (
        not isinstance(user, str)
        or not user
        or not isinstance(url, str)
        or not ctx.slug
    ):
        return ASK, f"tea {entity} edit: the hook cannot read the {word} {index}"
    if not url.removesuffix("/").endswith(f"/{ctx.slug}/{entity}/{index}"):
        return (
            ASK,
            f"tea {entity} edit: the {word} {index} is not in the working repository",
        )
    login = ctx.login
    if not login:
        return ASK, f"tea {entity} edit: the hook cannot read the login of the session"
    if user != login:
        return (
            ASK,
            f"tea {entity} edit: {user} wrote the {word} {index}, not the login {login}",
        )
    return (
        ALLOW,
        f"tea {entity} edit of the {word} {index} that the login {login} wrote",
    )


def verb_first(args):
    """Move the verb of a tea command right after the entity, as (args, unknown flag).

    tea takes flags before the entity and between the entity and the verb, so the rules judge the
    command in one shape. Each flag that stood before the verb moves to the end, and a value joins
    its flag as `flag=value`, so no rule reads a value as a verb, a number, or a flag. The second
    item names a flag before the verb that the flag sets do not hold, else None. A command of an
    entity that the hook does not judge keeps its words.
    """
    word, moved, i = None, [], 0
    switches, values = GLOBAL_SWITCHES, set()
    while i < len(args):
        arg = args[i]
        if not arg.startswith("-"):
            if word is not None:
                return [word, arg, *args[i + 1 :], *moved], None
            if arg not in TEA_ENTITIES:
                return args, None
            word = arg
            own_switches, values = ENTITY_FLAGS[TEA_ENTITIES[word]]
            switches = GLOBAL_SWITCHES | own_switches
        else:
            name, eq, _ = arg.partition("=")
            if name in values and not eq and i + 1 < len(args):
                arg = f"{arg}={args[i + 1]}"
                i += 1
            elif name not in values and name not in switches:
                return args, name
            moved.append(arg)
        i += 1
    return ([word, *moved] if word else args), None


def tea(args, ctx):
    """Judge a tea command. `args` omits the word tea."""
    if is_help(args):
        return ALLOW, "tea help"
    args, unknown = verb_first(args)
    if unknown and any(a in TEA_ENTITIES for a in args):
        return (
            ASK,
            f"tea has the flag {unknown} before the subcommand, and the hook does not know it",
        )
    positional = [a for a in args if not a.startswith("-")]
    entity = TEA_ENTITIES.get(positional[0]) if positional else None
    # verb_first put the verb of a judged entity right after it
    verb = args[1] if entity and len(args) > 1 and not args[1].startswith("-") else None

    kind = None
    if entity == "issues":
        if verb in (None, "list", "ls") or (verb or "").isdigit():
            kind = "read"
        elif verb in ("create", "c"):
            label = human_label(args, ctx)
            if label:
                return (
                    DENY,
                    f"tea issues create: only a person adds the label {label} (forge.humanLabels)",
                )
            wake = wake_label_rule(args, ctx)
            if wake is not None:
                return wake
            kind = "issue-create"
        elif verb in ("edit", "e"):
            label = human_label(args, ctx)
            if label:
                return (
                    DENY,
                    f"tea issues edit: only a person adds or removes the label {label} (forge.humanLabels)",
                )
            wake = wake_label_rule(args, ctx)
            if wake is not None:
                return wake
            kind = (
                "label-edit"
                if ctx.has_human_labels and labels_only(args)
                else "own-edit"
            )
        elif verb in ("close", "reopen", "open"):
            kind = "ask"
    elif entity == "pulls":
        if (
            verb in (None, "list", "ls", "review-comments", "rc")
            or (verb or "").isdigit()
        ):
            kind = "read"
        elif verb in ("create", "c"):
            label = human_label(args, ctx)
            if label:
                return (
                    DENY,
                    f"tea pulls create: only a person adds the label {label} (forge.humanLabels)",
                )
            wake = wake_label_rule(args, ctx)
            if wake is not None:
                return wake
            kind = "write"
        elif verb in ("merge", "m"):
            return merge(args[2:], ctx)
        elif verb in ("edit", "e"):
            label = human_label(args, ctx)
            if label:
                return (
                    DENY,
                    f"tea pulls edit: only a person adds or removes the label {label} (forge.humanLabels)",
                )
            wake = wake_label_rule(args, ctx)
            if wake is not None:
                return wake
            kind = "own-edit"
        elif verb in ("close", "reopen", "open"):
            kind = "ask"
    elif entity == "comments":
        if verb in ("list", "ls"):
            kind = "read"
        elif verb in ("delete", "rm"):
            return DENY, "tea comments delete: agents never delete comments"
        elif verb in ("add", "a") or (verb or "").isdigit():
            kind = "comment"
        elif verb in ("edit", "e"):
            kind = "ask"
    elif entity == "labels":
        if verb in ("list", "ls"):
            kind = "read"
        elif verb in ("create", "c"):
            kind = "write"
        elif verb in ("update", "delete", "rm"):
            kind = "ask"
    elif entity == "whoami":
        kind = "read"

    if has_dollar(args):
        return ASK, "the command uses a shell variable"
    # the cross-instance route: the one repository that every project opens issues in
    # and comments on, also when the working repository is another repository
    cross = kind in ("issue-create", "comment")
    extra = ISSUE_REPO if cross else None
    reason = other_repo(
        args, ctx, REPO_FLAGS, extra, check_positional=kind in ("read", None)
    )
    if reason:
        return ASK, f"tea {reason}"
    if kind == "ask":
        return ASK, f"tea {positional[0]} {verb} changes something that the user owns"
    if kind == "label-edit":
        return (
            ALLOW,
            "tea issues edit changes labels only, and no label is human-only (forge.humanLabels)",
        )
    if kind == "own-edit":
        return edit(args[2:], ctx, entity)
    if kind in ("read", "write", "issue-create", "comment"):
        reason = outside_scratch(args)
        if reason:
            return ASK, f"tea {positional[0]} {verb or ''}".strip() + f": {reason}"
        if kind == "issue-create":
            # the filing check of the Readiness lines (issue 1016): the body of
            # the create runs through the parser of the readiness gate, so no
            # leg files an issue that the gate parks
            reason = filing_check(args, ctx.cwd)
            if reason:
                return ASK, f"tea {positional[0]} {verb or ''}".strip() + f": {reason}"
        scope = " in the working repository"
        route = cross and ISSUE_REPO != ctx.slug
        if route and names_repo(args, REPO_FLAGS, ISSUE_REPO):
            scope = f" on {ISSUE_REPO}, the cross-instance route of every project"
        return (
            ALLOW,
            f"tea {positional[0]} {verb or ''}".strip() + scope,
        )
    return None, None


def gh(args, ctx):
    """Judge a gh command. `args` omits the word gh."""
    if is_help(args):
        return ALLOW, "gh help"
    positional = [a for a in args if not a.startswith("-")]
    group = positional[0] if positional else None
    verb = positional[1] if len(positional) > 1 else None
    if group == "pr" and verb == "merge":
        return DENY, "gh pr merge: the user merges pull requests"
    if has_dollar(args):
        return ASK, "the command uses a shell variable"
    reason = other_repo(args, ctx, GH_REPO_FLAGS, check_positional=True)
    if reason:
        return ASK, f"gh {reason}"
    reads = {
        "issue": {"list", "status", "view"},
        "pr": {"checks", "diff", "list", "status", "view"},
    }
    if group in reads and verb in reads[group]:
        return ALLOW, f"gh {group} {verb} in the working repository"
    return None, None


def push(args, ctx):
    """Judge a git push. `args` starts after the word push."""
    delete = False
    positional = []
    i = 0
    while i < len(args):
        arg = args[i]
        name = arg.split("=", 1)[0]
        if arg == "--":
            positional += args[i + 1 :]
            break
        if name in (
            "--force",
            "--force-with-lease",
            "--force-if-includes",
            "--all",
            "--branches",
            "--mirror",
            "--prune",
        ):
            return DENY, f"git push {name} can overwrite or remove branches"
        if name == "--delete":
            delete = True
        elif name in ("--repo", "--receive-pack", "--exec"):
            return ASK, f"git push {name} changes the target"
        elif name == "--tags":
            return ASK, "git push --tags pushes tags"
        elif name == "--push-option":
            i += 0 if "=" in arg else 1
        elif arg.startswith("-") and not arg.startswith("--"):
            letters = arg[1:]
            if "f" in letters:
                return DENY, "git push -f can overwrite branches"
            if "d" in letters:
                delete = True
            if "o" in letters:
                i += 1
        elif arg.startswith("-"):
            pass
        else:
            positional.append(arg)
        i += 1

    remote = positional[0] if positional else None
    refspecs = positional[1:]
    # a force mark on a refspec overwrites the target branch
    for spec in refspecs:
        if spec.startswith("+"):
            return DENY, f"git push +{spec[1:]} forces the update"
    if remote and remote not in ctx.remotes:
        return (
            ASK,
            f"git push to {remote}, which is not a named remote of this repository",
        )

    current = ctx.branch
    targets = []
    if not refspecs:
        mode = ctx.git("config", "push.default")
        if mode in ("matching", "upstream"):
            return ASK, f"git push without a refspec and push.default={mode}"
        if not current:
            return ASK, "git push without a refspec and no current branch"
        targets.append(current)
    for spec in refspecs:
        if re.search(r"[*?\[]", spec):
            return ASK, f"git push {spec} is a pattern"
        src, colon, dst = spec.partition(":")
        if colon and not dst:
            return ASK, f"git push {spec} has no target"
        name = dst if colon else src
        if colon and not src:
            delete = True
        name = name.removeprefix("refs/heads/")
        if name == "HEAD":
            if not current:
                return ASK, "git push HEAD with no current branch"
            name = current
        if name.startswith("refs/"):
            return ASK, f"git push {spec} targets a ref that is not a branch"
        targets.append(name)

    for name in targets:
        if ctx.is_trunk(name):
            return (
                DENY,
                f"git push to {name}: the default branch and trunk branches take changes by pull request",
            )
    for name in targets:
        if ctx.is_base(name):
            return (
                ASK,
                f"git push to {name}, which is the projectBase of another branch",
            )
    if delete:
        return ASK, "git push deletes a branch"
    return ALLOW, f"git push to {', '.join(targets)}, which is not a protected branch"


def commit(args, ctx):
    """Judge a git commit with a message flag. `args` starts after the word commit."""
    subject = None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            break
        if arg == "--message":
            subject = args[i + 1] if i + 1 < len(args) else ""
            break
        if arg.startswith("--message="):
            subject = arg.split("=", 1)[1]
            break
        if arg.startswith("-") and not arg.startswith("--") and "m" in arg[1:]:
            # a short flag bundle, for example -am: the value glues to the m, and a bare
            # m or an m at the end of the bundle reads the next word
            rest = arg[1:]
            glued = rest[rest.find("m") + 1 :]
            subject = glued or (args[i + 1] if i + 1 < len(args) else "")
            break
        i += 1
    # a form with no message flag keeps its standing path: the merge conclusion of the
    # factory skill and an amend with no edit hold none, and the range walk reads their
    # subjects
    if subject is None:
        return None, None
    script = os.path.join(ctx.cwd, SUBJECT_SCRIPT)
    # a repository that holds no script leaves no opinion, so it answers as before
    if not os.path.isfile(script):
        return None, None
    if has_dollar(args):
        # the wrapper cannot read a subject that a shell variable carries
        return ASK, "the command uses a shell variable"
    try:
        run = subprocess.run(
            ["bash", script, "--subject", subject],
            cwd=ctx.cwd,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        # a run that fails or times out leaves no opinion, so the permission rules
        # decide: the five-second bound here sits inside the sixty-second delegation
        # bound of the hook
        return None, None
    if run.returncode == 0:
        return ALLOW, "git commit -m with a subject that passes the script"
    if run.returncode == 1:
        # the stdout of the script names the rule that the subject breaks
        return DENY, "git commit -m: " + " ".join(run.stdout.split())
    # an exit outside the table of the script leaves no opinion
    return None, None


def git(args, ctx):
    """Judge a git command. Push and commit hold a verdict."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] in (
            "-C",
            "-c",
            "--git-dir",
            "--work-tree",
            "--namespace",
            "--exec-path",
        ):
            i += 2
        else:
            i += 1
    if i >= len(args):
        return None, None
    redirected = any(
        a in ("-C", "--git-dir", "--work-tree")
        or a.startswith(("--git-dir=", "--work-tree="))
        for a in args[:i]
    )
    if args[i] == "push":
        if redirected:
            return ASK, "git push in a directory other than the working directory"
        if has_dollar(args):
            return ASK, "the command uses a shell variable"
        return push(args[i + 1 :], ctx)
    if args[i] == "commit":
        if redirected:
            # the script of the subject walk sits in the working directory, so a
            # redirected commit keeps its standing answer
            return None, None
        return commit(args[i + 1 :], ctx)
    return None, None


def policy(words, ctx):
    """Return the verdict and reason for one plain command, or (None, None) for no opinion."""
    words = plain_words(words)
    if not words:
        return None, None
    name = os.path.basename(words[0])
    if name == "tea":
        return tea(words[1:], ctx)
    if name == "gh":
        return gh(words[1:], ctx)
    if name == "git":
        return git(words[1:], ctx)
    return None, None


def answer(code, verdict, reason, message, command, started):
    """Print the response envelope of one answer and return the exit code.

    The verdict and the reason sit in the data field, and each refusal repeats its reason in the error
    object, so both a machine and a person read the same envelope.
    """
    error = None
    if code != SUCCESS:
        error = {"code": EXIT_NAMES[code], "message": message}
    envelope = {
        "ok": code == SUCCESS,
        "data": {"verdict": verdict, "reason": reason},
        "error": error,
        "warnings": [],
        "meta": {
            "command": command,
            "duration_ms": int((time.monotonic() - started) * 1000),
            "exit_code": code,
        },
    }
    print(json.dumps(envelope))
    return code


def check_permissions(argv, started):
    """Answer for the words of one plain command that stand after a double dash."""
    words = argv[1:]
    if not words or words[0] != "--" or len(words) < 2:
        return answer(ARG_ERROR, None, None, USAGE, "check-permissions", started)
    words = words[1:]
    verdict, reason = policy(words, Context(None))
    code = SUCCESS if verdict in (None, ALLOW) else PERMISSION_DENIED
    return answer(
        code, verdict, reason, reason, "check-permissions " + shlex.join(words), started
    )


def run_tea(argv, started):
    """Judge one tea command, then run it or refuse it.

    The dry-run mode prints the envelope and runs nothing. The enforcing mode runs tea when the policy
    allows it or holds no opinion, and refuses on an ask and a deny: the decision of an ask belongs to
    the person at the terminal, who reads the reason and runs tea directly when the decision is theirs.
    """
    words = list(argv)
    dry = False
    if words[:1] == ["--dry-run"]:
        dry = True
        words = words[1:]
    command = ("--dry-run " if dry else "") + shlex.join(words)
    if not words or os.path.basename(words[0]) != "tea":
        return answer(ARG_ERROR, None, None, USAGE, command, started)
    verdict, reason = policy(words, Context(None))
    if dry or verdict in (ASK, DENY):
        code = SUCCESS if verdict in (None, ALLOW) else PERMISSION_DENIED
        return answer(code, verdict, reason, reason, command, started)
    try:
        os.execvp(words[0], words)
    except OSError as error:
        message = f"the wrapper cannot run tea: {error}"
        return answer(UNAVAILABLE, None, None, message, command, started)
    return SUCCESS


def main():
    """Route one wrapper call to the permission check or to the tea run."""
    started = time.monotonic()
    argv = sys.argv[1:]
    if argv[:1] == ["check-permissions"]:
        return check_permissions(argv, started)
    return run_tea(argv, started)


if __name__ == "__main__":
    sys.exit(main())
