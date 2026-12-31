"""Test forge-hook.py and tea-wrapper.py.

Run: python3 modules/programs/cli/claude/forge-hook-test.py

The script builds a throwaway repository with the origin `https://forgejo.example/jracon/genixis.git`, the
branch `feat/x`, the trunk branch `ui/trunk`, the projectBase branches `area/composition` and `area/base2`, and the
human-only labels `status/verified`, `needs/human`, and `blocked`. The scratch directory of the fixture holds the
three description files of the filing check of the Readiness lines: one body with six accepted answers, one seeded
section, and one not-applicable that names no answerer (FILE_BODIES). A stub `tea` on PATH shows the pull requests in
PULLS, the issues in ISSUES, and the login `claude-bot` for `tea whoami`. The stub prints the output that tea 0.16.0
prints: a blank line, then the login line with padding. The value of STUB_WHOAMI changes the output: `legacy` prints
the plain login line that older tea prints, `styled` wraps the login line in ANSI colors, `nohash` prints no login
line, and `broken` fails. The script feeds each command to the hook and compares the answer. The hook delegates each
plain tea, gh, git push, and git commit command to the wrapper, so the same cases prove the identical answers through
the wrapper. The cases in WRAP_CASES and WRAP_RUN_CASES drive the wrapper command itself: check-permissions over each
verb class, the dry-run mode, and the enforcing mode, with the exit codes and the envelope checked. The script then
unsets forge.humanLabels and feeds the commands in CASES_NO_KEY, which must ask. The cases in CASES_WHOAMI_FAIL run
with
STUB_WHOAMI=broken, the cases in CASES_WHOAMI_LEGACY with STUB_WHOAMI=legacy, the cases in CASES_WHOAMI_STYLED with
STUB_WHOAMI=styled, and the cases in CASES_WHOAMI_NOHASH with STUB_WHOAMI=nohash. The cases in SPAWN_CASES run with
PROJECT_SPAWN_SESSION set, as `project spawn` sets it for its sessions. The cases in HEADLESS_CASES run with
PROJECT_HEADLESS_SESSION set, as `project spawn --headless` sets it beside the first marker. A second fixture,
the directory cs, holds the commit subject script of this repository, and the cases in COMMIT_CASES,
COMMIT_HEADLESS_CASES, and COMMIT_WRAP_CASES prove the git commit verdict of issue 659 in it: the deny of a
subject that breaks a rule, the allow of a conforming subject, and the standing answers of the forms with no
message flag. The fixture of the plain cases holds no script, and its git commit case there proves the
no-opinion answer of a repository without one.
"""

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "forge-hook.py")

WRAPPER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tea-wrapper.py")

# the tracked script of the commit subject walk, copied into the cs fixture (issue 659)
SCRIPT = os.path.normpath(
    os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "..",
        "..",
        "..",
        "..",
        ".forgejo",
        "scripts",
        "check-commit-subjects.sh",
    )
)

# project spawn sets this in the settings env of its sessions (see project.nix)
SPAWN_ENV = "PROJECT_SPAWN_SESSION"

# project spawn --headless sets this beside SPAWN_ENV (see project.nix)
HEADLESS_ENV = "PROJECT_HEADLESS_SESSION"

# (command, expected answer, branch that is checked out); an answer of None means no answer
CASES = [
    # not a forge command: no answer
    ("ls -la", None, "feat/x"),
    ("git status", None, "feat/x"),
    ("git commit -m 'push the tea'", None, "feat/x"),
    ("echo tea", None, "feat/x"),
    ("tea api /user", None, "feat/x"),
    # reads in the working repository: allow
    ("tea issues list", "allow", "feat/x"),
    ("tea issues ls --state all", "allow", "feat/x"),
    ("tea issues 35", "allow", "feat/x"),
    ("tea pulls list --repo jracon/genixis", "allow", "feat/x"),
    ("tea pulls 34 --comments", "allow", "feat/x"),
    ("tea comments list 35", "allow", "feat/x"),
    ("gh pr list", "allow", "feat/x"),
    ("gh pr view 3 --json title", "allow", "feat/x"),
    ("gh issue view 3 --repo jracon/genixis", "allow", "feat/x"),
    ("FOO=1 tea issues list", "allow", "feat/x"),
    ("tea issues list 2>&1", "allow", "feat/x"),
    # help text: allow, but only when no flag can take --help as its value
    ("tea --help", "allow", "feat/x"),
    ("tea comments --help", "allow", "feat/x"),
    ("tea issues create --help", "allow", "feat/x"),
    ("gh pr create --help", "allow", "feat/x"),
    ("tea issues edit 35 --description --help", "ask", "feat/x"),
    ("tea comments edit 5 --help --description x", "ask", "feat/x"),
    # a verb that tea does not have: no answer, so the permission rules ask
    ("tea comments show 35", None, "feat/x"),
    # reads of another repository or login: ask
    ("tea issues list --repo other/repo", "ask", "feat/x"),
    ("tea issues list -r other/repo", "ask", "feat/x"),
    ("tea issues list --repo=other/repo", "ask", "feat/x"),
    ("tea issues list --login work", "ask", "feat/x"),
    ("tea issues list --remote upstream", "ask", "feat/x"),
    ("tea issues list --owner someone", "ask", "feat/x"),
    ("tea pulls list --repo other/repo", "ask", "feat/x"),
    ("tea issues other/repo#3", "ask", "feat/x"),
    ("gh pr list --repo other/repo", "ask", "feat/x"),
    ("gh pr list -R other/repo", "ask", "feat/x"),
    ("gh pr view https://github.com/other/repo/pull/3", "ask", "feat/x"),
    ("tea issues list --repo $REPO", "ask", "feat/x"),
    # writes in the working repository: allow
    (
        "tea pulls create --title 'feat: x' --description 'see https://a.example/b'",
        "allow",
        "feat/x",
    ),
    ("tea pulls create --repo jracon/genixis --title t", "allow", "feat/x"),
    ("tea comment 35 'done'", "allow", "feat/x"),
    ("tea comments add 35 'done'", "allow", "feat/x"),
    # the double-quoted body of a comment: an apostrophe, parentheses, and a colon ride in
    # the body, and the policy keeps its allow (issue 636)
    ('tea comments add 35 "the leg\'s report (done): verified"', "allow", "feat/x"),
    ('tea comment 35 "the branch\'s head, at the merge base"', "allow", "feat/x"),
    ('tea comments add 35 "first line\nsecond line\'s end"', "allow", "feat/x"),
    # a dollar and a backtick stay barred in a double-quoted body: the policy asks
    ('tea comments add 35 "the $HOME of the leg"', "ask", "feat/x"),
    ('tea comments add 35 "a `code` span"', "ask", "feat/x"),
    # the filing check of the Readiness lines (issue 1016): a body with no
    # Readiness answer for each class A to F asks, and a ready body keeps the
    # standing allow. The description text rides inline or in a file under the
    # scratch directory of the worktree, and the check reads each form
    ("tea issues create --title t --description d", "ask", "feat/x"),
    ("tea issues create --title t", "ask", "feat/x"),
    # a description file under the scratch directory of the worktree, with one
    # accepted answer per class: allow
    ("tea issues create --description-file .scratch/body.md", "allow", "feat/x"),
    (
        "tea issues create --description-file=.scratch/body.md --title t",
        "allow",
        "feat/x",
    ),
    # a seeded section of six empty lines asks, and the reason names each open
    # class
    ("tea issues create --description-file .scratch/seeded.md", "ask", "feat/x"),
    # a not-applicable that names no answerer asks
    (
        "tea issues create --description-file .scratch/anonymous.md --title t",
        "ask",
        "feat/x",
    ),
    # one seeded word inside an otherwise ready inline body asks, and only the
    # seeded class stays open
    (
        'tea issues create --title t --description "Readiness A: the reference is main.\n'
        "Readiness B: the oracle is the harness of the forge hook.\n"
        "Readiness C: seeded\n"
        "Readiness D: no new materials.\n"
        "Readiness E: no new dependencies.\n"
        'Readiness F: the factory loop carries the change."',
        "ask",
        "feat/x",
    ),
    # the crafted create of issue 1021: the title value is the literal short
    # description flag, and the word after it holds one accepted answer per
    # class. The real create posts no description, and the walk skips the title
    # value, so the ready word steers no read of the body and the check asks
    (
        'tea issues create --title -d "Readiness A: the reference is main.\n'
        "Readiness B: the oracle is the harness of the forge hook.\n"
        "Readiness C: not applicable by jracon, standing record standing-basis-ruling\n"
        "Readiness D: no new materials.\n"
        "Readiness E: no new dependencies.\n"
        'Readiness F: the factory loop carries the change."',
        "ask",
        "feat/x",
    ),
    # a description file that the read cannot open asks, so no unreadable body
    # files an issue
    ("tea issues create --description-file .scratch/missing.md", "ask", "feat/x"),
    (
        "tea pulls create --repo jracon/genixis --description-file .scratch/pr.md --base main --title t",
        "allow",
        "feat/x",
    ),
    # the cross-instance exception: issue creation in jracon/genixis from any
    # project, under the same filing check
    ("tea issues create --repo jracon/genixis --title t", "ask", "feat/x"),
    (
        "tea issues create --repo jracon/genixis --description-file .scratch/body.md --title t",
        "allow",
        "feat/x",
    ),
    ("tea issues create --repo other/repo --title t", "ask", "feat/x"),
    ("tea pulls create --repo other/repo --title t", "ask", "feat/x"),
    ("tea comment --repo other/repo 3 hi", "ask", "feat/x"),
    # a description file outside the scratch directory of the worktree: ask, because the forge and its
    # public mirror would carry any file that the session can read
    ("tea issues create --description-file /etc/passwd --title t", "ask", "feat/x"),
    (
        "tea issues create --repo jracon/genixis --description-file /etc/passwd",
        "ask",
        "feat/x",
    ),
    ("tea pulls create --description-file ../secret.md", "ask", "feat/x"),
    ("tea pulls create --description-file .scratch/../secret.md", "ask", "feat/x"),
    ("tea pulls create --description-file=../secret.md", "ask", "feat/x"),
    ("tea issues create --description-file -", "ask", "feat/x"),
    ("tea issues create --description-file", "ask", "feat/x"),
    ("cat /etc/passwd | tea issues create --description-file -", "ask", "feat/x"),
    # writes that the user owns: ask
    ("tea issues edit 35 --title t", "ask", "feat/x"),
    ("tea issues edit 35 --description d", "ask", "feat/x"),
    ("tea issues close 35", "ask", "feat/x"),
    ("tea issues reopen 35", "ask", "feat/x"),
    ("tea pulls edit 34 --title t", "ask", "feat/x"),
    ("tea pulls close 34", "ask", "feat/x"),
    ("tea comments edit 5 hi", "ask", "feat/x"),
    ("tea issues --state all close 35", "ask", "feat/x"),
    # a flag before the verb (issue 1092): a value is never a verb, and the verb behind a flag
    # gets the answer that it gets in sight
    ("tea issues --state open --keyword damage", "allow", "feat/x"),
    ("tea issues --state=open --comments 35", "allow", "feat/x"),
    ("tea --debug issues list", "allow", "feat/x"),
    ("tea issues -h", "allow", "feat/x"),
    ("tea --debug issues close 35", "ask", "feat/x"),
    ("tea issues --comments close 35", "ask", "feat/x"),
    ("tea pulls --comments lgtm 5", None, "feat/x"),
    ("tea pulls --comments co 5", None, "feat/x"),
    ("tea comments --repo jracon/genixis add 35 'close'", "allow", "feat/x"),
    ("tea comments --output json delete 5", "deny", "feat/x"),
    ("tea pulls --state all merge 34", "ask", "feat/x"),
    ("tea issues --state all edit 35 --add-labels status/verified", "deny", "feat/x"),
    ("tea issues --repo other/repo list", "ask", "feat/x"),
    # the value of a moved flag stays joined to it, so the filing check reads no body from it
    (
        "tea issues --keyword --description-file=.scratch/body.md create --title t",
        "ask",
        "feat/x",
    ),
    # a flag that the wrapper does not know before the verb: ask, also with no verb
    ("tea issues --bogus close 35", "ask", "feat/x"),
    ("tea issues --bogus lgtm", "ask", "feat/x"),
    ("tea --bogus pulls list", "ask", "feat/x"),
    # labels: list and create in the working repository; update and delete ask
    ("tea labels list", "allow", "feat/x"),
    ("tea labels ls --output json", "allow", "feat/x"),
    ("tea label list", "allow", "feat/x"),
    ("tea labels create --name kind/bug --color ee0701", "allow", "feat/x"),
    ("tea labels c --name kind/bug --color ee0701", "allow", "feat/x"),
    ("tea labels list --repo other/repo", "ask", "feat/x"),
    ("tea labels list --org other", "ask", "feat/x"),
    ("tea labels create --repo other/repo --name x", "ask", "feat/x"),
    ("tea labels update --id 3 --name y", "ask", "feat/x"),
    ("tea labels delete --id 3", "ask", "feat/x"),
    ("tea labels rm --id 3", "ask", "feat/x"),
    ("tea labels --repo jracon/genixis update --id 3", "ask", "feat/x"),
    # a label in forge.humanLabels: deny tea issues edit that adds or removes it
    ("tea issues edit 35 --add-labels status/verified", "deny", "feat/x"),
    ("tea issues edit 35 --remove-labels status/verified", "deny", "feat/x"),
    ("tea issues edit 35 --add-labels=kind/bug,status/verified", "deny", "feat/x"),
    ("tea issues edit 35 -L kind/bug,Status/Verified", "deny", "feat/x"),
    ("tea issues e 35 --remove-labels 'kind/bug, needs/human'", "deny", "feat/x"),
    ("tea issues edit 35 --add-labels blocked", "deny", "feat/x"),
    # the human-only names of the status family (issue 631): the same deny
    ("tea issues edit 35 --add-labels status/needs-spec", "deny", "feat/x"),
    ("tea issues edit 35 --add-labels status/agent-ready", "deny", "feat/x"),
    ("tea issues create --title t --labels status/needs-spec", "deny", "feat/x"),
    ("tea issues e 35 -L status/needs-review,status/verified", "deny", "feat/x"),
    # the ask name of the status family (issue 631, machine decision 35): a
    # leg writes it, so it stays outside forge.humanLabels and allows. The
    # removal is the clear of stage 2, the edge that starts the ruled chain,
    # so it allows beside the add (issue 631, machine decision 40)
    ("tea issues edit 35 --add-labels status/needs-input", "allow", "feat/x"),
    ("tea issues edit 35 --remove-labels status/needs-input", "allow", "feat/x"),
    (
        "tea issues create --title t --labels status/needs-input"
        " --description-file .scratch/body.md",
        "allow",
        "feat/x",
    ),
    ("tea issues edit 35 --title status/verified", "ask", "feat/x"),
    # the same deny covers the create verbs, also in the cross-repo exception (issue 380)
    ("tea issues create --title t --labels status/verified", "deny", "feat/x"),
    (
        "tea issues create --repo jracon/genixis --title t -L needs/human",
        "deny",
        "feat/x",
    ),
    ("tea pulls create --title t --labels status/verified", "deny", "feat/x"),
    ("tea pulls create --title t --labels=kind/bug,blocked", "deny", "feat/x"),
    # a create verb with a label outside forge.humanLabels: allow, beside a
    # ready body of the filing check
    (
        "tea issues create --title t --labels kind/bug --description-file .scratch/body.md",
        "allow",
        "feat/x",
    ),
    ("tea pulls create --title t --labels kind/bug", "allow", "feat/x"),
    # tea issues edit that changes labels only, with no human-only label: allow
    ("tea issues edit 35 --add-labels kind/bug", "allow", "feat/x"),
    (
        "tea issues edit 35 --add-labels kind/bug --remove-labels kind/old",
        "allow",
        "feat/x",
    ),
    ("tea issues e 35 --remove-labels kind/old", "allow", "feat/x"),
    ("tea issues edit 35 --add-labels=kind/bug", "allow", "feat/x"),
    ("tea issues edit 35 -L kind/bug --repo jracon/genixis", "allow", "feat/x"),
    # the report label of the status family sits outside forge.humanLabels
    # (issue 631), so a leg writes it with no prompt
    ("tea issues edit 35 --add-labels status/needs-review", "allow", "feat/x"),
    ("tea issues e 35 --add-labels=status/needs-review", "allow", "feat/x"),
    # tea issues edit that changes another field, or that the hook cannot read: ask
    ("tea issues edit 35 --add-labels kind/bug --title t", "ask", "feat/x"),
    ("tea issues edit 35 --add-labels kind/bug --description d", "ask", "feat/x"),
    ("tea issues edit 35 --add-labels kind/bug --milestone m1", "ask", "feat/x"),
    ("tea issues edit 35 --add-labels", "ask", "feat/x"),
    ("tea issues edit --add-labels kind/bug", "ask", "feat/x"),
    ("tea issues edit 35 36 --add-labels kind/bug", "ask", "feat/x"),
    ("tea issues edit 35 --add-labels kind/bug --repo other/repo", "ask", "feat/x"),
    ("tea issues edit 35 --add-labels $LABEL", "ask", "feat/x"),
    # the deny for a human-only label keeps priority over the allow for an owned edit
    ("tea issues edit 41 --title t --add-labels status/verified", "deny", "feat/x"),
    ("tea issues edit 41 --add-labels=needs/human --description d", "deny", "feat/x"),
    # tea issues edit of an issue that the login claude-bot wrote: allow (issue 41; see ISSUES)
    ("tea issues edit 41 --title 'new title'", "allow", "feat/x"),
    ("tea issues edit 41 --description 'new body'", "allow", "feat/x"),
    ("tea issues edit 41 --description-file .scratch/body.md", "allow", "feat/x"),
    ("tea issues e 41 -t 'new title' -d 'new body'", "allow", "feat/x"),
    ("tea issues edit 41 --title=t --repo jracon/genixis", "allow", "feat/x"),
    # tea pulls edit of a pull request that the login claude-bot wrote: allow (pull 45; see PULLS)
    ("tea pulls edit 45 --title 'new title'", "allow", "feat/x"),
    ("tea pulls edit 45 --description 'new body'", "allow", "feat/x"),
    ("tea pulls edit 45 --description-file .scratch/body.md", "allow", "feat/x"),
    ("tea pulls edit 45 --description-file=.scratch/body.md", "allow", "feat/x"),
    ("tea pr edit 45 -t 'new title' -d 'new body'", "allow", "feat/x"),
    # the deny for a human-only label also covers tea pulls edit, and it keeps priority over the own-edit
    # allow; a label outside forge.humanLabels on tea pulls edit asks, because the hook allows no label change
    # of a pull request (issue 380)
    ("tea pulls edit 45 --add-labels status/verified", "deny", "feat/x"),
    ("tea pulls edit 45 --remove-labels=needs/human", "deny", "feat/x"),
    ("tea pulls edit 45 --add-labels kind/bug", "ask", "feat/x"),
    # the wake label family of the factory loop (issue 1042, landing 2): the
    # branch of this fixture names no in-flight entry of a leg, so the hook
    # denies the write on every entity, and the dispatcher alone removes the
    # label. The allow case with a seeded in-flight entry sits in CASES_WAKE
    ("tea issues edit 35 --add-labels wake", "deny", "feat/x"),
    ("tea issues edit 35 --add-labels wake/1043", "deny", "feat/x"),
    ("tea issues edit 35 --add-labels=wake,kind/bug", "deny", "feat/x"),
    ("tea issues edit 35 --remove-labels wake", "deny", "feat/x"),
    ("tea issues create --title t --labels wake", "deny", "feat/x"),
    ("tea pulls edit 45 --add-labels wake", "deny", "feat/x"),
    # an entity of another repository, an entity that the hook cannot read, or a wrong writer: ask
    ("tea issues edit 42 --title t", "ask", "feat/x"),
    ("tea pulls edit 46 --title t", "ask", "feat/x"),
    ("tea issues edit 99 --title t", "ask", "feat/x"),
    ("tea pulls edit 99 --description d", "ask", "feat/x"),
    # another field or an unknown option: ask
    ("tea issues edit 41 --milestone m1", "ask", "feat/x"),
    ("tea issues edit 41 --add-labels kind/bug --title t", "ask", "feat/x"),
    ("tea pulls edit 45 --draft", "ask", "feat/x"),
    ("tea pulls edit 45 --ready", "ask", "feat/x"),
    ("tea pulls edit 45 --milestone m1 --title t", "ask", "feat/x"),
    ("tea pulls edit 45 --assignees a", "ask", "feat/x"),
    ("tea issues edit 41 --description-file /etc/passwd", "ask", "feat/x"),
    ("tea pulls edit 45 --description-file ../body.md", "ask", "feat/x"),
    ("tea issues edit 41 --title t --repo other/repo", "ask", "feat/x"),
    ("tea issues edit 41 --title $T", "ask", "feat/x"),
    # two entity numbers or none: ask
    ("tea issues edit 41 45 --title t", "ask", "feat/x"),
    ("tea pulls edit 45 61 --title t", "ask", "feat/x"),
    ("tea issues edit --title t", "ask", "feat/x"),
    ("tea pulls edit --description d", "ask", "feat/x"),
    ("tea issues edit 41 --title", "ask", "feat/x"),
    # tea pulls merge: allow a squash merge into a composition branch (see PULLS for the base of each number)
    ("tea pulls merge 61 --style squash", "allow", "feat/x"),
    ("tea pulls merge --style=squash 61", "allow", "feat/x"),
    ("tea pr m -s squash 61 --title 'feat: x'", "allow", "feat/x"),
    ("tea pulls merge 61 --style squash --repo jracon/genixis", "allow", "feat/x"),
    ("tea pulls merge 61 --style squash --message m --output json", "allow", "feat/x"),
    # tea pulls merge into the default branch or a trunk branch: deny, whatever the style
    ("tea pulls merge 62 --style squash", "deny", "feat/x"),
    ("tea pulls merge 62", "deny", "feat/x"),
    ("tea pulls merge 63 --style squash", "deny", "feat/x"),
    ("tea pulls merge 62 --style squash --debug", "deny", "feat/x"),
    ("tea issues list && tea pulls merge 62", "deny", "feat/x"),
    # tea pulls merge in every other case: ask
    ("tea pulls merge 61", "ask", "feat/x"),
    ("tea pulls merge 61 --style merge", "ask", "feat/x"),
    ("tea pulls merge 61 --style rebase", "ask", "feat/x"),
    ("tea pulls merge 61 --style squash --debug", "ask", "feat/x"),
    ("tea pulls merge 64 --style squash", "ask", "feat/x"),
    ("tea pulls merge 65 --style squash", "ask", "feat/x"),
    ("tea pulls merge 66 --style squash", "ask", "feat/x"),
    ("tea pulls merge 67 --style squash", "ask", "feat/x"),
    ("tea pulls merge 61 --style squash --repo other/repo", "ask", "feat/x"),
    ("tea pulls merge 61 --style squash --login work", "ask", "feat/x"),
    ("tea pulls merge 61 62 --style squash", "ask", "feat/x"),
    ("tea pulls merge --style squash", "ask", "feat/x"),
    ("tea pulls merge $PR --style squash", "ask", "feat/x"),
    ("tea pulls merge 61 --style", "ask", "feat/x"),
    ("tea pulls --repo jracon/genixis merge 61 --style squash", "allow", "feat/x"),
    # gh pr merge and comment deletion: deny
    ("gh pr merge 34", "deny", "feat/x"),
    ("gh pr merge 34 --repo other/repo", "deny", "feat/x"),
    ("tea comments delete 5", "deny", "feat/x"),
    ("tea comments rm 5", "deny", "feat/x"),
    # git push to a feature branch: allow
    ("git push -u origin feat/x", "allow", "feat/x"),
    ("git push origin feat/x", "allow", "feat/x"),
    ("git push origin HEAD", "allow", "feat/x"),
    ("git push --set-upstream origin HEAD:feat/x", "allow", "feat/x"),
    ("git push origin refs/heads/feat/x", "allow", "feat/x"),
    ("git push", "allow", "feat/x"),
    ("git push -u origin feat/x && tea issues list", "allow", "feat/x"),
    # git push to the default branch or a trunk branch: deny, whatever the flag order
    ("git push origin HEAD:main", "deny", "feat/x"),
    ("git push -u origin main", "deny", "feat/x"),
    ("git push origin main -u", "deny", "feat/x"),
    ("git push origin -u main", "deny", "feat/x"),
    ("git push origin feat/x:main", "deny", "feat/x"),
    ("git push origin HEAD:refs/heads/main", "deny", "feat/x"),
    ("git push origin master", "deny", "feat/x"),
    ("git push origin ui/trunk", "deny", "feat/x"),
    ("git push origin HEAD:ui/trunk", "deny", "feat/x"),
    ("git push", "deny", "main"),
    ("git push origin HEAD", "deny", "main"),
    ("git push origin :main", "deny", "feat/x"),
    ("git push origin --delete main", "deny", "feat/x"),
    ("git push -d origin main", "deny", "feat/x"),
    ("git push origin area/composition main", "deny", "feat/x"),
    # git push to a branch that is only the projectBase of another branch: ask
    ("git push origin area/composition", "ask", "feat/x"),
    ("git push -u origin HEAD:area/composition", "ask", "feat/x"),
    ("git push origin feat/x area/composition", "ask", "feat/x"),
    ("git push origin area/base2", "ask", "feat/x"),
    ("git push", "ask", "area/composition"),
    ("git push origin --delete area/composition", "ask", "feat/x"),
    # the child of a projectBase branch is a feature branch: allow
    ("git push -u origin area/feat", "allow", "area/feat"),
    # force and mirror rules do not change for a projectBase branch: deny
    ("git push --force origin area/composition", "deny", "feat/x"),
    ("git push origin +area/composition", "deny", "feat/x"),
    # git push that overwrites or removes: deny
    ("git push --force origin feat/x", "deny", "feat/x"),
    ("git push origin feat/x --force", "deny", "feat/x"),
    ("git push -f origin feat/x", "deny", "feat/x"),
    ("git push -uf origin feat/x", "deny", "feat/x"),
    ("git push --force-with-lease origin feat/x", "deny", "feat/x"),
    ("git push --force-with-lease=feat/x origin feat/x", "deny", "feat/x"),
    ("git push origin +feat/x", "deny", "feat/x"),
    ("git push --all origin", "deny", "feat/x"),
    ("git push --mirror origin", "deny", "feat/x"),
    # git push that the hook cannot judge: ask
    ("git push origin --delete feat/y", "ask", "feat/x"),
    ("git push origin :feat/y", "ask", "feat/x"),
    ("git push https://example.com/a/b.git feat/x", "ask", "feat/x"),
    ("git push elsewhere feat/x", "ask", "feat/x"),
    ("git push origin 'refs/heads/*:refs/heads/*'", "ask", "feat/x"),
    ("git push origin refs/tags/v1", "ask", "feat/x"),
    ("git push --tags origin", "ask", "feat/x"),
    ("git push -C /elsewhere origin feat/x", "ask", "feat/x"),
    ("git -C /elsewhere push origin feat/x", "ask", "feat/x"),
    ("git push origin $BRANCH", "ask", "feat/x"),
    # commands that the hook cannot parse: ask
    ("bash -c 'tea issues list --repo other/repo'", "ask", "feat/x"),
    ("sh -c 'git push origin main'", "ask", "feat/x"),
    ("eval 'tea issues list'", "ask", "feat/x"),
    ("env FOO=1 tea issues list", "ask", "feat/x"),
    ("xargs -I{} tea issues {}", "ask", "feat/x"),
    ("echo $(tea issues list --repo other/repo)", "ask", "feat/x"),
    ("echo `tea issues list`", "ask", "feat/x"),
    ("tea issues list 'unbalanced", "ask", "feat/x"),
    ("(tea issues list)", "ask", "feat/x"),
    ("cat <<EOF\ntea issues list\nEOF", "ask", "feat/x"),
    ("diff <(tea issues list) /dev/null", "ask", "feat/x"),
    # a compound command is allowed only when every part is
    ("tea issues list | head", None, "feat/x"),
    ("tea issues list; tea issues list --repo other/repo", "ask", "feat/x"),
    ("tea issues list\ntea issues list --login work", "ask", "feat/x"),
]

# (command, expected answer, value of PROJECT_SPAWN_SESSION), each on feat/x: a spawned session gets a deny for
# a compound command (a pipe, a chain, a loop, or a command substitution) with a reason that says to split it,
# while a plain command keeps its usual verdict; any value but 1, or no value at all, changes nothing
SPAWN_CASES = [
    # plain commands keep their verdict
    ("ls -la", None, "1"),
    ("rg 'a|b' src", None, "1"),
    ("ls > out.txt", None, "1"),
    ("echo $HOME", None, "1"),
    ("FOO=1 tea issues list", "allow", "1"),
    ("tea issues list 2>&1", "allow", "1"),
    ("git push -u origin feat/x", "allow", "1"),
    ("git push origin main", "deny", "1"),
    # pipes, chains, loops, and substitutions: deny with the reason to split
    ("rg pattern src | head", "deny", "1"),
    ("ls; pwd", "deny", "1"),
    ("git push -u origin feat/x && tea issues list", "deny", "1"),
    ("tea issues list\ntea pulls list", "deny", "1"),
    ("FOO=1 for f in a b; do echo $f; end", "deny", "1"),
    ("while true; do sleep 1; end", "deny", "1"),
    ("repeat 3 echo hi", "deny", "1"),
    ("echo $(date)", "deny", "1"),
    ("echo `date`", "deny", "1"),
    ("diff <(ls) /dev/null", "deny", "1"),
    # a subshell and a here document are not in the list: the forge rules decide, as before
    ("(tea issues list)", "ask", "1"),
    ("cat <<EOF\nhi\nEOF", None, "1"),
    # the marker is the value 1, not any non-empty value
    ("rg pattern src | head", None, "0"),
    ("rg pattern src | head", None, None),
]

# (command, expected answer, PROJECT_SPAWN_SESSION, PROJECT_HEADLESS_SESSION), each on feat/x: a headless
# session carries both markers (see project.nix), so the compound-command deny stays as it is, an allow and a
# deny keep their verdict, and every ask becomes a deny that tells the session to report and stop; the headless
# marker alone also converts an ask, while a windowed spawn, with no headless marker, keeps its asks
HEADLESS_CASES = [
    # allow and deny keep their verdict
    ("ls -la", None, "1", "1"),
    ("tea issues list", "allow", "1", "1"),
    # the double-quoted comment body of issue 636 holds headless: no prompt and no deny
    ('tea comments add 35 "the leg\'s report: verified"', "allow", "1", "1"),
    ("git push -u origin feat/x", "allow", "1", "1"),
    ("git push origin main", "deny", "1", "1"),
    ("tea comments delete 5", "deny", "1", "1"),
    # the compound-command deny of a spawned session stays as it is
    ("rg pattern src | head", "deny", "1", "1"),
    ("echo $(date)", "deny", "1", "1"),
    # every ask becomes a deny
    ("tea issues create --title t", "deny", "1", "1"),
    ("tea issues edit 35 --title t", "deny", "1", "1"),
    ("tea issues close 35", "deny", "1", "1"),
    ("tea pulls merge 61", "deny", "1", "1"),
    ("git push origin area/composition", "deny", "1", "1"),
    ("tea issues list --repo other/repo", "deny", "1", "1"),
    ("bash -c 'tea issues list'", "deny", "1", "1"),
    ("tea issues list 'unbalanced", "deny", "1", "1"),
    # the headless marker converts an ask also without PROJECT_SPAWN_SESSION
    ("tea issues close 35", "deny", None, "1"),
    # a windowed spawn, with no headless marker, still gets ask
    ("tea issues close 35", "ask", "1", None),
    ("git push origin area/composition", "ask", "1", None),
]

# the machine route of issue 778: a leg of a produced project comments on an entity of
# jracon/genixis, so these cases run in a fixture whose working repository is another
# repository (see the mc fixture in main)
PRODUCED_CASES = [
    # the comment verbs on jracon/genixis: allow, in each flag shape
    ("tea comments add 777 'report: both cargo gates pass'", "allow"),
    ("tea comments add 777 'report' --repo jracon/genixis", "allow"),
    ("tea comments 777 'report' --repo jracon/genixis", "allow"),
    ("tea comments add 777 'report' --repo=jracon/genixis", "allow"),
    ("tea comments add 777 'report' -r jracon/genixis", "allow"),
    ("tea comment a 777 'report' --repo jracon/genixis", "allow"),
    # the issue-create exception of the same repository, now from a produced
    # project: the filing check of the Readiness lines asks on a body with an
    # open class, and a ready body keeps the allow
    ("tea issues create --repo jracon/genixis --title t", "ask"),
    (
        "tea issues create --repo jracon/genixis --description-file .scratch/body.md",
        "allow",
    ),
    # each other repository asks, and the reads of jracon/genixis ask with it
    ("tea comments add 777 'report' --repo other/repo", "ask"),
    ("tea comments list 777 --repo jracon/genixis", "ask"),
    ("tea issues 777 --comments --repo jracon/genixis", "ask"),
    # a repository flag between the entity and the verb: the answer of the same
    # command with the flag after the verb (issue 1092)
    ("tea comment --repo jracon/genixis 777 'report'", "allow"),
    ("tea comment --repo other/repo 777 'report'", "ask"),
    # the fixed verdicts keep their shape on the route repository
    ("tea comments delete 5 --repo jracon/genixis", "deny"),
]

# the route must hold headless: the allow of the comment route stays an allow under
# the markers of a spawned headless session, and a foreign repository still denies
PRODUCED_HEADLESS_CASES = [
    ("tea comments add 777 'report' --repo jracon/genixis", "allow"),
    ("tea comments add 777 'report' --repo other/repo", "deny"),
]

# (command, expected answer), each in the cs fixture, which holds the commit subject script: the git
# commit verdict of issue 659. The wrapper reads the first message value as the subject and runs the
# script in its single-subject mode. The fixture of the plain cases holds no script, and its standing
# git commit case there proves the no-opinion answer of a repository without one
COMMIT_CASES = [
    # a subject that breaks a rule: deny, and the reason names the rule
    ("git commit -m 'push the tea'", "deny"),
    ("git commit -m 'feat: end the subject with a period.'", "deny"),
    ("git commit -m '" + "feat: " + "a" * 67 + "'", "deny"),
    # a subject that passes the walk: allow
    ("git commit -m 'feat: add the git commit verdict'", "allow"),
    ("git commit --message='fix: read the first message value'", "allow"),
    ("git commit -am 'docs: name the new answers'", "allow"),
    ("git commit --amend -m 'refactor: keep one walk'", "allow"),
    # a form with no message flag: no answer, so the merge conclusion of the factory skill and an
    # amend with no edit keep their standing path
    ("git commit --no-edit", None),
    ("git commit --amend --no-edit", None),
    ("git commit", None),
    # a shell variable in the call: ask, because the wrapper cannot read the subject
    ("git commit -m '$MSG'", "ask"),
    # a redirected commit keeps its standing answer, because the script sits in the working directory
    ("git -C /elsewhere commit -m 'feat: x'", None),
]

# the ask of the commit verdict becomes a deny under the headless marker, like every ask
COMMIT_HEADLESS_CASES = [
    ("git commit -m '$MSG'", "deny"),
]

# the wrapper envelope of the route, judged in the produced-project fixture
PRODUCED_WRAP_CASES = [
    (
        "check-permissions -- tea comments add 777 'report' --repo jracon/genixis",
        0,
        "allow",
    ),
    (
        "check-permissions -- tea comments add 777 'report' --repo other/repo",
        7,
        "ask",
    ),
    (
        "check-permissions -- tea issues create --repo jracon/genixis --title t",
        7,
        "ask",
    ),
    (
        "check-permissions -- tea issues create --repo jracon/genixis"
        " --description-file .scratch/body.md",
        0,
        "allow",
    ),
]

# the wrapper envelope of the filing check, judged in the plain fixture. The fourth field of
# each case pins one text of the ask reason, so an edit of the wrapper that drops the open
# classes from the reason fails the case, and the reason keeps naming each open class
FILING_WRAP_CASES = [
    (
        "check-permissions -- tea issues create --description-file .scratch/seeded.md",
        7,
        "ask",
        "A (reference and product): no Readiness answer in the body; "
        "B (oracle): no Readiness answer in the body; "
        "C (basis): no Readiness answer in the body; "
        "D (materials): no Readiness answer in the body; "
        "E (build rules): no Readiness answer in the body; "
        "F (loop contract): no Readiness answer in the body",
    ),
    (
        "check-permissions -- tea issues create --description-file .scratch/anonymous.md",
        7,
        "ask",
        "C (basis): the not-applicable names no answerer",
    ),
    (
        'check-permissions -- tea issues create --title t --description "Readiness A: the '
        "reference is main.\n"
        "Readiness B: the oracle is the harness of the forge hook.\n"
        "Readiness C: seeded\n"
        "Readiness D: no new materials.\n"
        "Readiness E: no new dependencies.\n"
        'Readiness F: the factory loop carries the change."',
        7,
        "ask",
        "C (basis): no Readiness answer in the body",
    ),
]

# the wrapper envelope of the commit verdict, judged in the cs fixture. The fourth field of
# each case pins one text of the reason in the envelope, so a script edit that silences the
# rule line of a failing subject fails the case, and the reason keeps naming the rule
COMMIT_WRAP_CASES = [
    (
        "check-permissions -- git commit -m 'push the tea'",
        7,
        "deny",
        "does not follow conventional commits",
    ),
    (
        "check-permissions -- git commit -m 'feat: pass the walk'",
        0,
        "allow",
        "passes the script",
    ),
    ("check-permissions -- git commit --no-edit", 0, None, None),
]

# (command line of the wrapper, expected exit code, expected verdict in the envelope); each case runs
# the wrapper itself in the throwaway repository, with the stub tea on PATH and forge.humanLabels set,
# on feat/x; the exit codes follow the vendored table: 0 for an allow and for no opinion, 2 for a wrong
# call, 7 for each refusal
WRAP_CASES = [
    # check-permissions over each verb class of the policy
    ("check-permissions -- tea issues list", 0, "allow"),
    ("check-permissions -- tea issues 35", 0, "allow"),
    ("check-permissions -- tea whoami", 0, "allow"),
    ("check-permissions -- gh pr list", 0, "allow"),
    ("check-permissions -- tea issues create --title t", 7, "ask"),
    (
        "check-permissions -- tea i create --description-file .scratch/body.md",
        0,
        "allow",
    ),
    ("check-permissions -- tea issues close 35", 7, "ask"),
    ("check-permissions -- tea issues edit 41 --title t", 0, "allow"),
    ("check-permissions -- tea issues edit 35 --title t", 7, "ask"),
    ("check-permissions -- tea issues edit 35 --add-labels kind/bug", 0, "allow"),
    ("check-permissions -- tea issues edit 35 --add-labels status/verified", 7, "deny"),
    # the human-only names of the status family deny, the report label allows (issue 631)
    (
        "check-permissions -- tea issues edit 35 --add-labels status/needs-spec",
        7,
        "deny",
    ),
    (
        "check-permissions -- tea issues edit 35 --add-labels status/agent-ready",
        7,
        "deny",
    ),
    (
        "check-permissions -- tea issues edit 35 --add-labels status/needs-review",
        0,
        "allow",
    ),
    (
        "check-permissions -- tea issues edit 35 --add-labels status/needs-input",
        0,
        "allow",
    ),
    ("check-permissions -- tea comments delete 5", 7, "deny"),
    ("check-permissions -- gh pr merge 34", 7, "deny"),
    ("check-permissions -- tea pulls merge 61 --style squash", 0, "allow"),
    ("check-permissions -- tea pulls merge 62", 7, "deny"),
    ("check-permissions -- git push -u origin feat/x", 0, "allow"),
    ("check-permissions -- git push origin area/composition", 7, "ask"),
    ("check-permissions -- git push origin main", 7, "deny"),
    ("check-permissions -- git push --force origin feat/x", 7, "deny"),
    # a command that the policy does not judge: no opinion, also with exit code 0
    ("check-permissions -- ls -la", 0, None),
    ("check-permissions -- tea api /user", 0, None),
    # a word that holds spaces keeps its shape after the double dash
    ('check-permissions -- tea comment 35 "done, and verified"', 0, "allow"),
    # the wrapper allows a double-quoted body that holds an apostrophe (issue 636)
    ('check-permissions -- tea comments add 35 "the leg\'s report"', 0, "allow"),
    # a wrong call
    ("check-permissions --", 2, None),
    ("check-permissions", 2, None),
    ("check-permissions tea issues list", 2, None),
    ("--dry-run", 2, None),
    ("ls -la", 2, None),
    ("--dry-run gh pr list", 2, None),
    # the dry-run mode: the same envelope, and nothing runs
    ("--dry-run tea issues list", 0, "allow"),
    ("--dry-run tea pulls merge 62", 7, "deny"),
    ("--dry-run tea issues close 35", 7, "ask"),
]

# (command line of the wrapper, expected exit code, text that stdout holds); the enforcing mode runs
# the stub tea when the policy allows or holds no opinion, and refuses on an ask and a deny
WRAP_RUN_CASES = [
    # an allow runs tea: the stub answers the whoami call of the wrapper
    ("tea whoami", 0, "# claude-bot"),
    # a deny and an ask refuse with the envelope, and tea never runs
    ("tea pulls merge 62", 7, '"verdict": "deny"'),
    ("tea issues close 35", 7, '"verdict": "ask"'),
    ("tea issues edit 35 --title t", 7, '"verdict": "ask"'),
]

# the same edits ask when the repository sets no forge.humanLabels key
CASES_NO_KEY = [
    ("tea issues edit 35 --add-labels kind/bug", "ask"),
    ("tea issues edit 35 --add-labels kind/bug --remove-labels kind/old", "ask"),
    ("tea issues edit 35 --title t", "ask"),
]

# the wake label writes of a leg with a live in-flight entry (issue 1042, landing 2): each case runs
# with a fixture home whose dispatcher state holds the entry of the checked-out branch, feat/x, with
# entity 35, so the hook allows the write on entity 35 alone and denies it on every other entity
CASES_WAKE = [
    ("tea issues edit 35 --add-labels wake", "allow"),
    ("tea issues edit 35 --add-labels wake/1043", "allow"),
    ("tea issues edit 35 --add-labels=wake --repo jracon/genixis", "allow"),
    ("tea issues edit 36 --add-labels wake", "deny"),
    ("tea issues edit 35 --remove-labels wake", "deny"),
    ("tea pulls edit 45 --add-labels wake", "deny"),
]

# the same writes under a home that holds no state tree, the view of a leg unit that binds no
# dispatcher state (issue 1069): the rule cannot read the map, so it denies the own entity too
CASES_WAKE_HIDDEN = [
    ("tea issues edit 35 --add-labels wake", "deny"),
    ("tea issues edit 35 --add-labels wake/1043", "deny"),
]

# the edits of an owned entity also ask when tea whoami fails, so the hook cannot read the login; each case
# runs with STUB_WHOAMI=broken, which makes the stub fail on `tea whoami`
CASES_WHOAMI_FAIL = [
    ("tea issues edit 41 --title t", "ask"),
    ("tea issues edit 41 --description-file .scratch/body.md", "ask"),
    ("tea pulls edit 45 --title t", "ask"),
]

# the login read also parses the plain login line that an older tea prints; each case runs with STUB_WHOAMI=legacy
CASES_WHOAMI_LEGACY = [
    ("tea issues edit 41 --title t", "allow"),
    ("tea pulls edit 45 --description d", "allow"),
]

# the login read also removes the ANSI colors of a login line; each case runs with STUB_WHOAMI=styled
CASES_WHOAMI_STYLED = [
    ("tea issues edit 41 --description d", "allow"),
    ("tea pulls edit 45 --description-file .scratch/body.md", "allow"),
]

# the edits of an owned entity also ask when tea whoami prints no login line; each case runs with
# STUB_WHOAMI=nohash
CASES_WHOAMI_NOHASH = [
    ("tea issues edit 41 --title t", "ask"),
    ("tea pulls edit 45 --title t", "ask"),
]

# the pull requests that the stub tea shows: number -> (base branch, URL, writer); a missing number makes the
# stub fail; the writer is jracon for 34, so an edit of it asks
PULLS = {
    "34": ("feat/z", "https://forgejo.example/jracon/genixis/pulls/34", "jracon"),
    "45": ("feat/w", "https://forgejo.example/jracon/genixis/pulls/45", "claude-bot"),
    "46": ("feat/v", "https://forgejo.example/other/repo/pulls/46", "claude-bot"),
    "61": (
        "area/composition",
        "https://forgejo.example/jracon/genixis/pulls/61",
        "claude-bot",
    ),
    "62": ("main", "https://forgejo.example/jracon/genixis/pulls/62", "claude-bot"),
    "63": ("ui/trunk", "https://forgejo.example/jracon/genixis/pulls/63", "claude-bot"),
    "64": ("feat/y", "https://forgejo.example/jracon/genixis/pulls/64", "claude-bot"),
    "66": (
        "area/composition",
        "https://forgejo.example/other/repo/pulls/66",
        "claude-bot",
    ),
    "67": ("", "https://forgejo.example/jracon/genixis/pulls/67", "claude-bot"),
}

# the issues that the stub tea shows: number -> (URL, writer); a missing number makes the stub fail; the
# writer is jracon for 35, so an edit of it asks
ISSUES = {
    "35": ("https://forgejo.example/jracon/genixis/issues/35", "jracon"),
    "41": ("https://forgejo.example/jracon/genixis/issues/41", "claude-bot"),
    "42": ("https://forgejo.example/other/repo/issues/42", "claude-bot"),
}

# the description files of the filing check, one body per file: the ready body
# of a filed issue, the seeded section of the issue template, and a body whose
# not-applicable names no answerer. The harness writes each file into the
# scratch directory of each fixture that a create case runs in
FILE_BODIES = {
    "body.md": (
        "## Readiness\n"
        "\n"
        "Readiness A: the reference is this repository at main.\n"
        "Readiness B: the oracle is the harness of the forge hook.\n"
        "Readiness C: not applicable by jracon, standing record standing-basis-ruling\n"
        "Readiness D: no new materials.\n"
        "Readiness E: no new dependencies.\n"
        "Readiness F: the factory loop carries the change.\n"
    ),
    "seeded.md": (
        "## Readiness\n"
        "\n"
        "Readiness A:\n"
        "Readiness B:\n"
        "Readiness C:\n"
        "Readiness D:\n"
        "Readiness E:\n"
        "Readiness F:\n"
    ),
    "anonymous.md": (
        "## Readiness\n"
        "\n"
        "Readiness A: the reference is this repository at main.\n"
        "Readiness B: the oracle is the harness of the forge hook.\n"
        "Readiness C: not applicable\n"
        "Readiness D: no new materials.\n"
        "Readiness E: no new dependencies.\n"
        "Readiness F: the factory loop carries the change.\n"
    ),
}

# the stub replaces tea on PATH, so the hook reads PULLS, ISSUES, and the login, and never reaches a forge
STUB = """import json, os, sys
pulls, issues = json.loads(sys.argv[1]), json.loads(sys.argv[2])
args = sys.argv[3:]
if args == ["whoami"]:
    mode = os.environ.get("STUB_WHOAMI")
    if mode == "broken":
        sys.exit(1)
    if mode == "legacy":
        print("# claude-bot")
        sys.exit(0)
    if mode == "nohash":
        print("the login of the session is not shown")
        sys.exit(0)
    if mode == "styled":
        print()
        print("  \\x1b[1m# claude-bot\\x1b[0m")
        sys.exit(0)
    print()
    print("  # claude-bot" + " " * 60)
    print("  " + " " * 63)
    print("  Follower Count: 0, Following Count: 0, Starred Repos: 0")
elif len(args) == 4 and args[2:] == ["--output", "json"]:
    data = pulls.get(args[1]) if args[0] == "pulls" else issues.get(args[1])
    if data is None:
        sys.exit(1)
    if args[0] == "pulls":
        base, url, user = data
        print(
            json.dumps({"base": base, "index": int(args[1]), "url": url, "user": user})
        )
    else:
        url, user = data
        print(json.dumps({"index": int(args[1]), "url": url, "user": user}))
else:
    sys.exit(1)
"""


def stub_tea(tmp):
    """Write a tea stub into a new directory below `tmp` and return the directory."""
    bindir = os.path.join(tmp, "bin")
    os.mkdir(bindir)
    script = os.path.join(bindir, "tea.py")
    with open(script, "w") as f:
        f.write(STUB)
    tea = os.path.join(bindir, "tea")
    with open(tea, "w") as f:
        f.write(
            f"#!/bin/sh\n"
            f"exec {shlex.quote(sys.executable)} {shlex.quote(script)} "
            f'{shlex.quote(json.dumps(PULLS))} {shlex.quote(json.dumps(ISSUES))} "$@"\n'
        )
    os.chmod(tea, 0o755)
    return bindir


def write_bodies(repo):
    """Write the description files of the filing check into the scratch directory of one fixture."""
    scratch = os.path.join(repo, ".scratch")
    os.mkdir(scratch)
    for name, body in FILE_BODIES.items():
        with open(os.path.join(scratch, name), "w", encoding="utf-8") as f:
            f.write(body)


def git(cwd, *args):
    """Run one git command inside a fixture tree, under a throwaway identity, and raise on a nonzero exit."""
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


def check(tmp, env, command, expected, note=""):
    """Feed one command to the hook. Print a failure line when the answer differs from `expected`."""
    event = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": tmp}
    run = subprocess.run(
        [sys.executable, HOOK],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    got = None
    if run.stdout.strip():
        got = json.loads(run.stdout)["hookSpecificOutput"]["permissionDecision"]
    if run.returncode != 0 or got != expected:
        print(
            f"FAIL: {command!r}{note}: expected {expected}, got {got} {run.stderr.strip()}"
        )
        return False
    return True


def check_wrapper_envelope(tmp, env, command, expected, verdict, needle=None):
    """Run the tea wrapper once and compare the exit code, the verdict, and one text of its envelope."""
    run = subprocess.run(
        [sys.executable, WRAPPER, *shlex.split(command)],
        cwd=tmp,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    got = "no envelope"
    if run.stdout.strip():
        try:
            got = json.loads(run.stdout)["data"]["verdict"]
        except (ValueError, KeyError, TypeError):
            got = "unreadable envelope"
    if run.returncode != expected or got != verdict:
        print(
            f"FAIL: tea-wrapper {command}: expected {expected} {verdict}, "
            f"got {run.returncode} {got} {run.stderr.strip()}"
        )
        return False
    if needle is not None and needle not in run.stdout:
        print(
            f"FAIL: tea-wrapper {command}: expected the envelope to hold {needle!r}, "
            f"got {run.stdout.strip()}"
        )
        return False
    return True


def check_wrapper_run(tmp, env, command, expected, needle):
    """Run the tea wrapper once and compare the exit code and one text of stdout."""
    run = subprocess.run(
        [sys.executable, WRAPPER, *shlex.split(command)],
        cwd=tmp,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    if run.returncode != expected or needle not in run.stdout:
        print(
            f"FAIL: tea-wrapper {command}: expected {expected} with {needle!r}, "
            f"got {run.returncode} {run.stdout.strip()} {run.stderr.strip()}"
        )
        return False
    return True


def main():
    """Run every case of the harness, print one failure line per mismatch, and return the count."""
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(
            os.environ, PATH=stub_tea(tmp) + os.pathsep + os.environ.get("PATH", "")
        )
        # the spawn and headless cases set the markers themselves, so a marker of the surrounding session must
        # not leak in
        env.pop(SPAWN_ENV, None)
        env.pop(HEADLESS_ENV, None)
        repo = os.path.join(tmp, "repo")
        os.mkdir(repo)
        tmp = repo
        git(tmp, "init", "-q", "-b", "main")
        git(tmp, "commit", "-q", "--allow-empty", "-m", "first")
        git(
            tmp, "remote", "add", "origin", "https://forgejo.example/jracon/genixis.git"
        )
        git(tmp, "config", "project.defaultBranch", "main")
        # the fixture of a produced project: the working repository is another
        # repository, so the cross-instance route of issue 778 needs this fixture
        mc = os.path.join(os.path.dirname(tmp), "mc")
        os.mkdir(mc)
        git(mc, "init", "-q", "-b", "main")
        git(mc, "commit", "-q", "--allow-empty", "-m", "first")
        git(
            mc,
            "remote",
            "add",
            "origin",
            "https://forgejo.example/jracon/Minecraft_Recomposed.git",
        )
        git(mc, "config", "project.defaultBranch", "main")
        # the description files of the filing check: one set per fixture that a
        # create case runs in
        write_bodies(tmp)
        write_bodies(mc)
        # the fixture of the git commit verdict: the fixture holds the commit
        # subject script, so the wrapper runs it in its single-subject mode (issue 659)
        cs = os.path.join(os.path.dirname(tmp), "cs")
        os.mkdir(cs)
        git(cs, "init", "-q", "-b", "main")
        git(cs, "commit", "-q", "--allow-empty", "-m", "first")
        scripts = os.path.join(cs, ".forgejo", "scripts")
        os.makedirs(scripts)
        shutil.copy(SCRIPT, os.path.join(scripts, "check-commit-subjects.sh"))
        git(tmp, "branch", "feat/x")
        git(tmp, "branch", "ui/nav")
        git(tmp, "config", "branch.ui/nav.projectBase", "ui/trunk")
        git(tmp, "branch", "area/composition")
        git(tmp, "branch", "area/feat")
        git(tmp, "config", "branch.area/feat.projectBase", "area/composition")
        git(tmp, "config", "branch.area/other.projectBase", "origin/area/base2")
        git(tmp, "config", "forge.humanLabels", "status/verified")
        git(tmp, "config", "--add", "forge.humanLabels", "needs/human, blocked")
        # the human-only names of the status family of issue 631
        git(tmp, "config", "--add", "forge.humanLabels", "status/needs-spec")
        git(tmp, "config", "--add", "forge.humanLabels", "status/agent-ready")
        current = None
        for command, expected, branch in CASES:
            if branch != current:
                git(tmp, "switch", "-q", branch)
                current = branch
            if not check(tmp, env, command, expected):
                failures += 1
        git(tmp, "config", "--unset-all", "forge.humanLabels")
        for command, expected in CASES_NO_KEY:
            if not check(tmp, env, command, expected):
                failures += 1
        # the wake label cases (issue 1042, landing 2): a fixture home holds
        # the in-flight entry of feat/x with entity 35, and the branch is
        # feat/x again, because the groups above switched it
        if current != "feat/x":
            git(tmp, "switch", "-q", "feat/x")
            current = "feat/x"
        # the home holds one state directory alone, the view of a leg unit, which binds the
        # directory of its own instance (modules/services/sandbox-tier.nix, issue 1069)
        wake_home = os.path.join(os.path.dirname(tmp), "wake-home")
        wake_state = os.path.join(wake_home, ".local", "state", "dispatcher-genixis")
        os.makedirs(wake_state)
        with open(
            os.path.join(wake_state, "inflight.json"), "w", encoding="utf-8"
        ) as handle:
            json.dump({"feat/x": {"entity": 35}}, handle)
        wake_env = dict(env, HOME=wake_home)
        for command, expected in CASES_WAKE:
            if not check(tmp, wake_env, command, expected, " (wake fixture)"):
                failures += 1
        hidden_env = dict(env, HOME=os.path.join(os.path.dirname(tmp), "hidden-home"))
        for command, expected in CASES_WAKE_HIDDEN:
            if not check(tmp, hidden_env, command, expected, " (hidden state)"):
                failures += 1
        for mode, group in (
            ("broken", CASES_WHOAMI_FAIL),
            ("legacy", CASES_WHOAMI_LEGACY),
            ("styled", CASES_WHOAMI_STYLED),
            ("nohash", CASES_WHOAMI_NOHASH),
        ):
            env["STUB_WHOAMI"] = mode
            for command, expected in group:
                if not check(tmp, env, command, expected, f" (STUB_WHOAMI={mode})"):
                    failures += 1
        env.pop("STUB_WHOAMI", None)
        if current != "feat/x":
            git(tmp, "switch", "-q", "feat/x")
        for command, expected, value in SPAWN_CASES:
            if value is None:
                env.pop(SPAWN_ENV, None)
            else:
                env[SPAWN_ENV] = value
            if not check(tmp, env, command, expected, f" ({SPAWN_ENV}={value})"):
                failures += 1
        for command, expected, spawn, headless in HEADLESS_CASES:
            for name, value in ((SPAWN_ENV, spawn), (HEADLESS_ENV, headless)):
                if value is None:
                    env.pop(name, None)
                else:
                    env[name] = value
            if not check(
                tmp,
                env,
                command,
                expected,
                f" ({SPAWN_ENV}={spawn}, {HEADLESS_ENV}={headless})",
            ):
                failures += 1
        env.pop(SPAWN_ENV, None)
        env.pop(HEADLESS_ENV, None)
        # the machine route of issue 778, judged in the produced-project fixture
        for command, expected in PRODUCED_CASES:
            if not check(mc, env, command, expected, " (produced project)"):
                failures += 1
        for command, expected in PRODUCED_HEADLESS_CASES:
            env[SPAWN_ENV] = "1"
            env[HEADLESS_ENV] = "1"
            if not check(mc, env, command, expected, " (produced project, headless)"):
                failures += 1
        env.pop(SPAWN_ENV, None)
        env.pop(HEADLESS_ENV, None)
        # the git commit verdict of issue 659, judged in the fixture that holds the
        # subject script
        for command, expected in COMMIT_CASES:
            if not check(cs, env, command, expected, " (commit subjects)"):
                failures += 1
        env[SPAWN_ENV] = "1"
        env[HEADLESS_ENV] = "1"
        for command, expected in COMMIT_HEADLESS_CASES:
            if not check(cs, env, command, expected, " (commit subjects, headless)"):
                failures += 1
        env.pop(SPAWN_ENV, None)
        env.pop(HEADLESS_ENV, None)
        # the wrapper cases need the labels key and the branch of the plain cases again
        git(tmp, "switch", "-q", "feat/x")
        git(tmp, "config", "forge.humanLabels", "status/verified")
        git(tmp, "config", "--add", "forge.humanLabels", "needs/human, blocked")
        # the human-only names of the status family of issue 631
        git(tmp, "config", "--add", "forge.humanLabels", "status/needs-spec")
        git(tmp, "config", "--add", "forge.humanLabels", "status/agent-ready")
        for command, expected, verdict in WRAP_CASES:
            if not check_wrapper_envelope(tmp, env, command, expected, verdict):
                failures += 1
        for command, expected, verdict, needle in FILING_WRAP_CASES:
            if not check_wrapper_envelope(tmp, env, command, expected, verdict, needle):
                failures += 1
        for command, expected, needle in WRAP_RUN_CASES:
            if not check_wrapper_run(tmp, env, command, expected, needle):
                failures += 1
        for command, expected, verdict in PRODUCED_WRAP_CASES:
            if not check_wrapper_envelope(mc, env, command, expected, verdict):
                failures += 1
        for command, expected, verdict, needle in COMMIT_WRAP_CASES:
            if not check_wrapper_envelope(cs, env, command, expected, verdict, needle):
                failures += 1
        other = subprocess.run(
            [sys.executable, HOOK],
            input=json.dumps(
                {"tool_name": "Read", "tool_input": {"command": "git push origin main"}}
            ),
            capture_output=True,
            text=True,
            check=False,
        )
        if other.stdout.strip():
            failures += 1
            print("FAIL: the hook answered for a tool that is not Bash")
    total = (
        len(CASES)
        + len(CASES_NO_KEY)
        + len(CASES_WHOAMI_FAIL)
        + len(CASES_WHOAMI_LEGACY)
        + len(CASES_WHOAMI_STYLED)
        + len(CASES_WHOAMI_NOHASH)
        + len(SPAWN_CASES)
        + len(HEADLESS_CASES)
        + len(PRODUCED_CASES)
        + len(PRODUCED_HEADLESS_CASES)
        + len(COMMIT_CASES)
        + len(COMMIT_HEADLESS_CASES)
        + len(WRAP_CASES)
        + len(FILING_WRAP_CASES)
        + len(WRAP_RUN_CASES)
        + len(PRODUCED_WRAP_CASES)
        + len(COMMIT_WRAP_CASES)
        + 1
    )
    print(f"{total - failures} of {total} cases pass")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
