# The deep rules of the forge hook

This file holds the rules behind the summary of `SKILL.md`: the four answers of the hook, the full lists of the
commands that it allows, asks about, and denies, and the deep rules behind the conditions. Read the section that
names your command before you run it.

## The four answers

The hook is `forge-hook.py`. The policy lives in `tea-wrapper.py`, and the hook delegates each plain `tea`, `gh`,
`git push`, and `git commit` command to the wrapper under a 60-second bound. When the wrapper crashes or times out,
the hook gives no answer, and the permission rules decide. A person at a terminal runs the same policy under the
name `tea-wrapper`. The hook gives one of four answers:

1. Allow: the command runs with no prompt.
2. Ask: the command stops at a permission prompt.
3. Deny: the command does not run.
4. No answer: the permission rules decide. Most of these commands stop at a permission prompt.

## Commands that the hook allows

The hook allows these commands in the working repository. The working repository is the `owner/repo` of the URL of
`origin`.

1. `tea issues`, `tea issues list`, and `tea issues <n>`.
2. `tea pulls`, `tea pulls list`, `tea pulls review-comments`, and `tea pulls <n>`.
3. `tea comments list`.
4. `tea labels list`.
5. `tea whoami`.
6. `tea issues create` with no human-only label in a label option and one accepted Readiness answer per class
   A to F of the body (see "The Readiness filing check" below), `tea pulls create` with no human-only label in
   a label option (see "Human-only labels" below), `tea comments add`, and `tea comments <n> "<body>"`.
7. `tea labels create`.
8. `tea issues edit <n> --add-labels <labels>` and `--remove-labels <labels>`, when the command changes labels only,
   no label is human-only, and the repository sets the `forge.humanLabels` key. See "Human-only labels" below.
9. `tea issues edit <n>` and `tea pulls edit <n>` with `--title` (`-t`), `--description` (`-d`), or
   `--description-file`, when the login of the session owns the entity. See "Edits of an owned entity" below.
10. `tea pulls merge <n> --style squash`, when the base branch of pull request `<n>` ends in `/composition`. See
    "Merges into a composition branch" below.
11. `gh issue list`, `gh issue status`, and `gh issue view`.
12. `gh pr checks`, `gh pr diff`, `gh pr list`, `gh pr status`, and `gh pr view`.
13. A `tea` or `gh` command that ends in `--help`, when no flag stands before `--help`.
14. `git commit` with a message flag, when the subject passes the script of the working directory. See
    "`git commit`" below.

Two commands are the exceptions to the working repository: the hook allows `tea issues create --repo
jracon/genixis` and `tea comments add <n> "<body>" --repo jracon/genixis` in every project, also when the working
repository is another repository. Use the first form to open an issue for a change in the global instructions, a
global skill, or the global allowlist. Use the second form when a leg of another project reports on an entity of
`jracon/genixis`, for example a cross-instance report of the factory loop (issue 778).

Put the file of a `--description-file` flag under `.scratch/` of the worktree, and name the path relative to the
worktree root. The hook asks for every other path, also `-` for stdin. Only `tea issues create`, `tea pulls
create`, and the edit of an owned entity carry the flag. The forge and its public mirror would carry any file
that the session can read, so the hook keeps the upload inside the scratch directory.

## Commands that the hook asks about

1. `tea issues edit` in each case that "Human-only labels" and "Edits of an owned entity" below do not cover: an
   edit of a field other than the title and the body, an edit of an entity that the login does not own, an edit in
   a repository that sets no `forge.humanLabels` key, and an edit of several issues. `tea issues close` and
   `tea issues reopen` also stop at a prompt.
2. `tea pulls edit` in each case that "Edits of an owned entity" below does not cover. `tea pulls close` and
   `tea pulls reopen` also stop at a prompt.
3. `tea comments edit`.
4. `tea labels update` and `tea labels delete`.
5. A command that names, with a repository flag, a repository other than the working repository. The two exceptions
   above are the only commands with a foreign repository flag that the hook allows. The flags are `--repo` and `-r`
   in `tea`, and `--repo` and `-R` in `gh`.
6. A command with `--login`, `-l`, `--remote`, `--owner`, or `--org`. A `tea` command with `-R` is also in this
   group. In `gh`, `-l` is also in this group, although it selects a label in `gh pr list`.
7. A `gh` command, or a `tea` command that is not a write, with an argument in the form `owner/repo` or with `://`,
   for example a URL.
8. A command with a `$` in any argument. This includes the text of a title or a body.
9. A command with a backtick or a command substitution anywhere in it. This includes the text of a title or a body.
10. A command with a here document or a subshell.
11. A `tea` command with a flag before the verb, when the hook does not know the flag. The hook knows each flag
    that `tea <entity> --help` lists. The hook does not know `--version` and `-v`, which only `tea --help` lists. A
    verb behind a known flag gets the answer that the same verb gets in sight. For example,
    `tea issues --state all close 35` stops at a prompt, because `close` stops at a prompt.
12. A command inside another command that can run commands, for example `bash -c`, `env`, `sudo`, `nix`, `xargs`,
    `timeout`, or `tea-wrapper`.
13. `tea pulls merge` in each case that the hook does not allow or deny. See "Merges into a composition branch"
    below.
14. A `--description-file` path outside `.scratch/` of the worktree, also `-` for stdin, in `tea issues create`,
    `tea pulls create`, or the edit of an owned entity.
15. A `git commit` with a message flag and a `$` in one of the words after the word commit, in a working
    directory that holds the script. The words before the subcommand, for example the value of a `-c` pair,
    stay outside the ask. See "`git commit`" below.
16. A `tea issues create` whose body holds no accepted answer for one Readiness class A to F. See "The
    Readiness filing check" below.

## Commands that the hook denies

1. `gh pr merge`, with any flags.
2. `tea pulls merge`, when the base branch of the pull request is a trunk branch. See "`git push`" below for the
   meaning of a trunk branch.
3. `tea comments delete`.
4. `tea issues create`, `tea pulls create`, `tea issues edit`, and `tea pulls edit` with a label option, when the
   value names a human-only label. See "Human-only labels" below.
5. `git push` to a trunk branch. See "`git push`" below.
6. `git push` with `--force`, `-f`, `--force-with-lease`, `--force-if-includes`, `--all`, `--branches`, `--mirror`, or
   `--prune`.
7. `git push` with a refspec that starts with `+`.
8. A compound command in a session of `project spawn`. See "Sessions of `project spawn`" below.
9. `git commit` with a message flag, when the subject breaks a rule of the script of the working directory. See
   "`git commit`" below.

## Human-only labels

A project can make a label human-only. Only a person adds this label to an issue or a pull request, and only a
person removes it. The git config key `forge.humanLabels` of the repository lists these labels. The key can have
more than one value. Each value is a comma-separated list of label names. The hook ignores case when it compares
the names.

The hook denies each command that names a human-only label in a label option. The label options are `--labels`
(`-L`) on the create verbs and `--add-labels` (`-L`) and `--remove-labels` on the edit verbs. The deny comes first,
also when the command changes the title or the body at the same time, and also for `tea issues create --repo
jracon/genixis`. When the repository sets no key, no label is human-only, so the deny fires for no command.

The key also lets an agent change the other labels. When the repository sets the key, the hook allows `tea issues
edit <n>` with only these options: `--add-labels` (`-L`) and `--remove-labels`, and a `--repo` that names the working
repository. The command must name one issue only, and each label that it adds or removes must be outside
`forge.humanLabels`. The hook asks when the repository sets no key, and when the command also changes the title, the
body, or another field. This allow covers issues only: `tea pulls edit` with a label option asks, also when no
label is human-only.

To read the list, run `git config --get-all forge.humanLabels`. Never add a human-only label to an issue or a pull
request, also not with a create verb. Never remove a human-only label. Never change the key. If an entity needs a
change of a human-only label, tell the user.

A label family under one scope, for example `status/`, is exclusive on the forge: the forge replaces a label of the
scope with the next label of the scope that a person adds, so an entity holds at most one label of the family. The
status family of this repository carries its human-only names in the key (`status/needs-spec`, `status/agent-ready`,
`status/verified`) and its ask and report names outside the key (`status/needs-input`, `status/needs-review`), so a
leg writes the ask name and the report name with
no prompt, and every edge name of the family stays denied to a leg. The dispatcher itself writes the ready name
beside the chained starts of issue 631: the loop service runs tea outside every session, no hook governs it, and the
key keeps the name human-only for every leg, so the denial stands for each session. The key holds the live list, and
the read above
answers for it.

## The Readiness filing check

The readiness gate of the dispatcher parks an issue whose brief holds no accepted answer for each Readiness class
A to F, and no worker leg starts on a parked issue. The wrapper holds a copy of the parser of that gate
(modules/services/dispatcher/events.py). It reads the body of each `tea issues create` through the copy before
the issue exists, so no leg files an issue that the gate parks. The check asks when one class holds no accepted
answer, and the reason names each open class. A person in a session can approve a filing on purpose, so the
answer of the check is ask. The check runs on the cross-instance form `tea issues create --repo jracon/genixis`
in the same way.

The body of the check is the value of the last description flag of the command: the `--description` (`-d`) text,
or the content of the `--description-file` file. The scratch rule above keeps the file under `.scratch/` of the
worktree. A create that names no description flag posts an empty body, so the check asks with all six classes
open. A description file that the wrapper cannot read asks too, so no unreadable body files an issue.

An issue that a leg files thus holds one accepted answer for each class A to F. The factory skill states the
route of a filer that cannot answer a class: a filer in a session with a person asks the person before the
filing, and a headless leg posts the drafted body as a comment on its own entity, names each open class, and
continues its other work.

The `readiness-parsers` check of the flake gate proves that the parser of the wrapper and the parser of the gate
give the same report on one fixture set (lib/checks.nix).

## Edits of an owned entity

An entity is an issue or a pull request. The login of the `tea` session owns an entity when the login wrote the
entity. On this machine, the login of every session is `claude-bot`. The person acts as `jracon` through the web UI,
so an entity that `jracon` wrote is not owned.

The hook allows `tea issues edit <n>` and `tea pulls edit <n>` without a prompt for an owned entity. The command
must change the title or the body only, and it must meet all of these conditions:

1. It names one entity number only.
2. Its only options are `--title` (`-t`), `--description` (`-d`), `--description-file`, and a `--repo` (`-r`) that
   names the working repository.
3. The entity is in the working repository.
4. The login of the session wrote the entity.

The hook reads the entity with `tea issues <n> --output json` or `tea pulls <n> --output json`. It reads the login
with `tea whoami`, from the first stdout line that starts with a hash sign. It asks when it cannot read the entity
or the login.

The hook asks when the command names two entities or none. It asks when the command has another option: labels,
assignees, a milestone, a deadline, `--draft`, `--ready`, or an option that the hook does not know.

The deny for a human-only label comes first. The hook denies an edit that names a human-only label, also when the
edit changes the title at the same time. The allow for an edit of labels only stays as before.

## Merges into a composition branch

A composition branch is a branch whose name ends in `/composition`. A project can let an agent merge a feature pull
request into its composition branch. The `AGENTS.md` of the project gives the conditions. If the project does not
give them, do not merge.

The hook runs `tea pulls <n> --output json` to find the base branch of pull request `<n>`. It gives these answers to
`tea pulls merge <n>`:

1. Deny: the base branch is a trunk branch. This includes the default branch.
2. Allow: the base branch ends in `/composition`, and the command has `--style squash`.
3. Ask: every other case. Some examples are a merge without `--style squash`, a base branch that does not end in
   `/composition`, and a base branch that the hook cannot find.

An allowed merge can have only these options: `--style` (`-s`), `--title` (`-t`), `--message` (`-m`), `--output`
(`-o`), and a `--repo` (`-r`) that names the working repository. With another option, the hook does not allow the
merge. Give one pull request number only.

Run the merge in this form: `tea pulls merge <n> --style squash`.

## Pipes and chains

The hook reads each part of a pipe or a chain. If it denies one part, it denies the full command. Otherwise, if it asks
about one part, it asks about the full command. It allows the full command only when it allows each part. A part that
it does not answer for, for example `head`, removes the answer, and the command stops at a prompt. Run one plain
command in each shell call. Do not pipe the output of `tea` or `gh`.

## Sessions of `project spawn`

`project spawn` sets the environment variable `PROJECT_SPAWN_SESSION=1` for its session. In such a session, the hook
denies a compound command: a pipe, a chain, a loop, or a command substitution. The reason tells the agent to split the
command into one plain command for each shell call. A deny gives the reason at once, so the agent can correct the
command and continue. A prompt would stop the session until a person answers. In a session without the variable, the
hook gives no answer for these commands.

`project spawn --headless` sets a second variable, `PROJECT_HEADLESS_SESSION=1`, beside the first. Under that marker,
every answer of ask becomes deny. The reason tells the session to report on its entity and stop. No person sits behind
the prompts of a headless session. A windowed spawn keeps its prompts.

## `git push`

A trunk branch is `main`, `master`, the default branch, or a branch named `trunk` or `*/trunk`. The default branch
is `project.defaultBranch` in the git config. If that key is not set, it is the branch that `origin/HEAD` names.

A worktree push uses the push key of the machine, `~/.ssh/claude-bot`. The forge sees the account `claude-bot`.

The hook denies `git push` to a trunk branch. It allows `git push` to a branch that is not a trunk branch. These
forms stop at a prompt:

1. A push to a branch that is the `projectBase` of another branch, for example a composition branch. A `projectBase`
   that is also a trunk branch gets a deny.
2. A remote that is not a named remote of the repository.
3. `--delete`, `-d`, or a refspec with an empty source, such as `:feat/x`.
4. `--tags`, or a refspec that is a pattern or a ref outside `refs/heads/`.
5. `--repo`, `--receive-pack`, or `--exec`.
6. A `git push` with no refspec when `push.default` is `matching` or `upstream`.

Push the current branch with `git push -u origin <branch>`.

The forge backs these rules with branch protection. On the default branch, only `jracon` may push and merge, and the
forge denies force push and deletion. On every other branch, the forge denies force push.

A push that passes the hook can still fail at the forge. Treat that failure as a stop. Report it. Do not retry with
other flags.

## `git commit`

The wrapper reads the message flags of the command and takes the first value as the subject. It reads `-m` with the
next word, a value that glues to the `-m`, a short flag bundle that holds the letter `m`, for example `-am`, and
`--message` with its `=` form. A word after `--` is a path, so the read stops there.

The check runs only when the root of the working directory holds the script
`.forgejo/scripts/check-commit-subjects.sh`. The wrapper runs `bash` on the script with `--subject` and the subject,
under a five-second bound that sits inside the 60-second delegation bound of the hook. The script is the one home of
the subject rules (issue 439), so the wrapper holds no copy of them.

The wrapper answers by the exit of the script. Exit 0 allows the command. Exit 1 denies the command, and the reason
names the rule that the script states. Each other answer leaves no opinion. A run that fails or times out also
leaves no opinion, so the permission rules decide.

A form with no message flag gets no answer: the merge conclusion `git commit --no-edit` of the factory skill and an
amend with no edit keep their standing path, and the range walk reads their subjects. The `-F` form and the editor
form carry no message flag, so they get no answer. A working directory that holds no script gets no answer. A
`git commit` that redirects the working directory, for example through `-C`, also gets no answer, because the script
sits in the working directory.
