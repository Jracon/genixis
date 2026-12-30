# agent-context

Claude Code context of the machines this flake builds: the settings layers, the plans, and the answers of the forge hook.

## Settings, Plans, and Hook

Three pieces form the agent context:

1. Settings layers. A user layer lives in `~/.claude/settings.json`, and each switch of a home writes it from claude.nix. A project layer lives in `.claude/settings.json` of a repository, tracked by git, and holds the build, push, and forge rules of that repository. `project spawn` and `project open` with a branch build the session settings with a copy of the permissions object of the project layer beside the spawn rules. The copy holds the rule lists and every other key of the file. The gate commands of a session hold even when its working-directory layer fails to load (issues 627 and 648).
2. Plans. An endpoint configuration names a base URL, the three model slots, and a token file. A project binary starts a session under a plan.
3. Forge hook. A PreToolUse hook answers allow, ask, or deny for each `tea`, `gh`, `git push`, and `git commit` command, by the working repository. The policy lives in the tea wrapper, and the hook delegates each command to it.

## User Settings Layer

The user layer and the project layer hold different rules. The user layer gives the read-only tools and the git workflow that every project shares. It denies command forms: a flag, a command shape, a file read. No deny rule of the user layer names a whole tool, so each project can allow the tools of its own stack. The project layer gives the build, test, and forge commands of its one repository.

An allow rule of the project layer adds to the rules of the user layer. A deny rule of the user layer overrides every allow rule. A command that no allow rule covers stops at a prompt. The owner adds the rule to the `.claude/settings.json` of the project.

Two commands stay in the project layer alone, by the ruling of the owner (issue 509). `git rm` can destroy file content that no commit holds. The user layer holds no command that destroys content. `printenv` can read a token of the tooling of another project. The user layer reads no environment beside the one variable of the tier probe (issue 803).

`nix eval` over flake attributes and `nix build` over the `system.build.toplevel` of a host sit in the project layer of this repository alone, by the ruling of the owner (issue 510). The deny rules that close `--expr` and `--apply` stay in force above the eval rule.

`git ls-remote`, `git remote -v`, and `git config --get*` sit in the user layer, by the ruling of the owner (issue 510). The first two are read verbs of the remote state. The third reads the git config keys, and it replaced `git config --get-all forge.humanLabels`, a strict subset of it. The headless probe of nvim holds no rule, by the same ruling. A rule for `nvim --headless` covers each headless call, and headless lua runs any code, so each call of the probe stops at a prompt.

`git reset --soft` sits in the user layer (issue 806). The soft reset repairs a commit below the head of an unpushed branch of a leg. It moves the branch pointer alone, and it keeps the tree and the index. It destroys no content, so the bound of issue 509 holds. Git reads the reset type from the last mode flag of the line, so a `--hard` behind the soft prefix runs a hard reset and destroys uncommitted content. Git also resolves each unique prefix of a long option, and a probe ran the hard reset through `--h` alone, so the deny rules match each spelling of the flag from `--h` (issue 807, issue 873). The push rules of the projects bound the publish of the branch.

`git switch` sits in the user layer, and the deny list closes `--discard-changes` behind its prefix (issue 807). The flag throws the local changes of the working tree away, so the command with the flag destroys content that no commit holds. The aliases `-f` and `--force` reach the same mode, and the deny list closes them too (issue 870). The deny list also closes `-C` and `--force-create`, which reset an existing branch to its start point (issue 870). It closes `--orphan` as well, which removes the tracked files of the worktree. The prefix `--d` stays ambiguous with `--detach`, so the deny rules match each spelling of the guarded flags from `--di`, `--force`, and `--or` (issue 873).

`git mv` sits in the user layer, and the deny list closes `-f` and `--force` behind its prefix (issue 870). The flag moves the file even when the target exists, so the command replaces the target and destroys its uncommitted content. `git diff` sits in the user layer, and the deny list closes the write flag `--output` behind its prefix (issue 870). A probe of 2026-12-11 wrote the diff through the exact flag, and no abbreviated spelling reached the write. The same allow prefix also matches `git difftool`, and the deny list closes its exec flags `--extcmd` and `-x` (issue 870). The flags make a read verb run a named command, the same exec class that `rg --pre` carries.

`git commit` sits in the user layer, and the deny list closes the hook-bypass flags `--no-verify` and `-n` behind its prefix (issue 807). `git push` holds no allow rule in the user layer. The project layers allow the publish form of the loop, and a deny rule overrides every allow rule. The deny list closes `--force`, `--mirror`, and `--no-verify` above the allow rules of the project layers (issues 807 and 873).

Both verbs run the option parser of git that resolves each unique prefix of a long option. The verify rules match every spelling from `--no-veri`, because other options of each table, among them the negation of `--verbose`, keep each shorter spelling ambiguous. Probes of 2026-12-16 read ambiguity errors at `--n`, `--no-v`, and `--no-ver` on both verbs, and the resolved `--no-veri` reached the command logic of each verb. The mirror rule matches from `--m`, the shortest spelling that resolves: a probe of 2026-12-16 ran a dry mirror push through it. The force rule names the full word, because `--force-with-lease` and `--force-if-includes` keep each shorter spelling ambiguous.

The short n flag closes as one token in the mid and the lead position, and through the end-anchored rule in the final position (issue 976). The mid rule needs a space after the flag, and the end-anchored rule needs the flag token at the end of the command text. A trailing star matches the empty tail, so the lead rule denies the bare form.

The wrapper of the forge hook matches the full flag strings of `git push`, so the abbreviated spellings ride its allow. The deny rules close the abbreviated spellings. The wrapper flags beyond the deny list ride issue 970.

The option parser of git also reads several short flags in one option token, for example `-aqn` of `git commit` and `-qf` of `git switch`. Each deny rule names a guarded short flag as one token of the command text, so a bundle misses every rule. A probe of 2026-12-16 parsed `-aqn` under the commit prefix, and a probe of 2026-12-11 parsed `-qf` under the switch prefix (issue 881). A rule that matches the letter behind each dash also stops arguments that carry the letter after a hyphen. A branch name behind the create flag of `git switch` is one argument of this class, and the prose of a commit message is another. No rule shape closes the class.

The wrapper of the forge hook reads the letter `f` inside each short option token of `git push` and denies the token. The push shape of the class closes at the hook layer alone.

The bundle residue is accepted. It re-enters review when one of four events occurs:

- the permission matcher of the harness changes,
- the deny list changes,
- the wrapper of the forge hook changes, or
- a probe runs a bundled form into a guarded mode.

The final position of the short n flag closed on 2026-12-16, by the route ruling of the owner on issue 976. The probes of that date ran a command text that ended with the flag under the allow before the rule. The same command met the denial of the rule after it. The deny-list change fired the review trigger of the bundle record. The review held the bundle residue open, because no bundle ends with the flag token. A host gains the rule in its live user layer at its next home switch.

The end-anchored rule also stops a command text that ends with the flag token as an argument value. One example is a message value `-n` behind the message flag.

`python3 -m py_compile` sits in the user layer (issue 806). The compile probe is the syntax oracle that the test steps of loop issues name. It compiles the python files that it names, and it runs no code of them. A host gains both rules at its next home switch.

`printenv CARGO_HOME` sits in the user layer (issue 803). The exact rule serves the env probe of the sandbox tier. A leg of a produced project runs the command before its cargo gates, and the answer names the cache-tree path of the tier. The rule names one variable, and the tier sets that variable to a cache path, so the rule reads no token. The bound of issue 509 holds, and each other variable of `printenv` stays a rule of a project layer. A host gains the rule at its next home switch.

`qmd trust` holds no rule, by the same ruling (issue 540). The bare command approves the checked-in config of the current tree. An approved config can run code, so the approval stays with the owner of the host. The search skill records the hand-off, and the trust state is per host and per config path.

1. Claude Code rewrites `~/.claude/settings.json` itself, for example on an always-allow choice, so the file stays mutable. Each switch adds the rules of the flake and removes only the rules that the previous switch added, through the state file `~/.claude/.genixis-permissions.json`.
2. One allow list holds the routine read-only commands, the local git writes, the compile probe of python files, the tier env probe of the loop legs, and the two index commands of `qmd`: the search tools, the read verbs of tea, gh, qmd, and semble, `qmd update` and `qmd embed` for a fresh checkout, zat, jq, `which`, `hostname`, `uname`, the session verbs of `hunk`, `mkdocs serve`, `python3 -m py_compile`, `printenv CARGO_HOME`, `git add` through `git worktree list`, `git config --get*`, `git config branch.*.projectBase`, `git rev-list`, `git pull --ff-only`, `git ls-remote`, `git remote -v`, and the project verbs that never discard. Both index rules cover the bare commands only, because `qmd update --pull` also runs `git pull`. The hunk rules cover the session verbs alone, and each destructive or interactive verb of the tool stops at a prompt.
3. One Read grant names the machine context: `Read(~/.claude/settings.json)`. The skills home and the store read through the working-directory entries of item 6. The store grant served no read beside its entry, so it left the tree (issue 598). The Read Rule Matrix below states which rule form serves a read.
4. One deny list holds the flags that make a search tool run other programs or write files, the nix forms that run code or read any file, `gh pr merge`, `git -C`, the bypassed commit and push hooks, the destructive, write, and exec flags behind the allowed git prefixes in each spelling that git resolves, every force push, `project discard`, the read and edit of `.env` files, and the write of the file tools under the skills home through the Edit entry alone (issue 614, issue 794, issue 807, issue 870, issue 873).
5. The outside-directory read block of Claude Code gates the Bash commands that it recognizes as file-reading. The probes of 2026-11-16 saw it stop rg, grep, cat, ls, and wc, and each refusal names the verb of the command. The block resolves each path argument before it decides, also a relative path that climbs out of the working directory, and it stops the call when a target sits outside the allowed working directories of the session. It acts before the allow rules. No rule shape covers such a call. The `Bash(rg *)` rule lost to it, an allow rule that matched the whole command text lost to it, and an allow rule that named the path lost to it. The switch `permissions.blockReadsOutsideWorkingDirectories`, set to false in the settings file of a nested probe, did not lift the block, and no settings layer of this host sets the switch: where the on state comes from stays unnamed. Each permission mode that asks, asks for such a call, and a session that no person answers refuses it. fd is not a command that the block recognizes, so an fd call that names an outside path runs on its `Bash(fd *)` rule. An `rg` call over the skills home ran in the print-mode probe of 2026-11-20 and in the background probe of 2026-11-21 (issue 598). The block did not stop it in either session kind. This command table is the asymmetry of issue 437. In auto mode with the built-in classifier on, the classifier answered such an rg call (issue 436).
6. The user layer names the Nix store and the skills home in `permissions.additionalDirectories`, so the read commands of item 5 run over the store tree. The store carries no Read grant: the entry alone serves every read of the tree (issue 598). An entry of a repository settings file does not count for the block, so the user layer carries each entry. The skills home entry is the ruled route of issue 585: the home is flake-built and holds instruction text only, the glob Read grant did not serve the file tool in the harness build of 2026-11-20, and the entry served the same read with no prompt, in every session that the skills serve. Each other outside path still stops its call, in every mode: the limit is final. A deny rule still denied an rg call with `--pre` over the store in the probe, so the flag surface of the search tools stays closed. The write surface of the skills home depends on the session mode, not on the entry. The write probes of 2026-11-20 (issue 601) ran in two nested print-mode sessions. One session held the skills home in `permissions.additionalDirectories`, and the other session held no entry. In both runs, the Write tool and an `rm` call under the home met the same refusal. An exact allow rule covered the `rm` call, and each refusal names the path a sensitive file. The sensitive-file ask sits above the allow rules, as the read block of item 5 does. A print-mode session that no person answers refuses each such call. The probes of 2026-11-20 (issue 604) ran the same shape in two nested background sessions of one windowed leg. One session held the entry, and the other session held no entry. In both runs, the Write tool, the Read tool, and the `rm` call under the home served with no prompt and no refusal. The log of the run without the entry shows the harness annotation `Allowed by auto mode` for the Write. The sensitive-file ask did not occur in either background run. The write surface of the home is open in a background session of the harness build of 2026-11-20, with the entry and without it. The `--print` flag and the `--bg` flag of the harness conflict, so one probe run covers one mode alone. No allow rule covers the background form of the probe. A windowed leg ran it through a prompt that a person answered. The owner ruled a bound on this surface on 2026-11-27 (issue 614): deny rules. The deny list of the user layer now holds `Edit(~/.claude/skills/**)` alone. The probe of the bound ran on 2026-12-02 in a windowed leg, in two nested background runs of the issue 604 shape: run A held no entry, run B held the skills home in `permissions.additionalDirectories` of its settings file, and each settings file held both deny rules beside the exact `rm` allow rules of the cleanup. In both runs the Write tool refused under the home in each path form, the one-slash absolute form and the tilde form, with the text `File is in a directory that is denied by your permission settings.`, so the tilde glob of the Edit rule matched the one-slash path form and the bound needs no second rule form. The Edit step of the probe was bound on a succeeded Write and did not run, so the Edit deny form rests on the harness start line of the run A log alone: `Deny rule Write(~/.claude/skills/**) never matches · use Edit(~/.claude/skills/**)`. The rule check matches each file-tool call against the Edit rules alone, so the Write entry matched no call. The harness printed the warning at the start of each headless session, so the Write entry left the list (issue 794). The Read tool still served in both runs: the read of a missing probe file answered the plain missing-file error, and factory/SKILL.md read in full. The `rm` calls denied in both runs, although the exact allow rules covered them, with the text `Permission to use Bash with command rm /home/dev/.claude/skills/614-write-probe.txt has been denied.` The deny rules are the only settings difference against the issue 604 runs, where the same calls served, so the bound stops this Bash write shape as well. A redirect write under the home stays unprobed. No file under the home was created, edited, or removed by either run, and each report landed under `.scratch/` of the worktree. A host gains the bound in its live user layer only at its next home switch.

## The Read Rule Matrix

1. The probes of 2026-11-21 measured each `Read` rule form for the file tools, with reads of paths outside the working directories (issue 598). A rule serves a read when the read runs with no prompt. A rule refuses a read when the read stops at a permission refusal.
2. The print-mode probes covered each rule form (exact and glob), each path form (tilde, one leading slash, two leading slashes), and each layer (user, project, settings file of a spawn). The background session kind cannot cover that full set. A session that `project spawn --headless` started reads its layers at its start. A started session cannot relocate its config directory. No allow rule covers the background form of a nested probe (issue 601). Each background session measured the cells that its own layers hold. Two background sessions of 2026-11-21 measured these cells. Each cell gave the same answer as its print-mode counterpart:

   a. The spawn rules of the session settings, exact form with two slashes, on the target `main/.git/HEAD`: serves, in both background sessions.
   b. The spawn rules of the session settings, glob form with two slashes, on the target `main/.git/refs/heads/main`: serves, in both background sessions.
   c. The grant `Read(~/.claude/settings.json)` of the live user layer of the host, exact form with a tilde, on the target `~/.claude/settings.json`: serves, in the second background session.
   d. The grant `Read(~/.claude/skills/**)` of the live user layer of the host, glob form with a tilde, on the target `~/.claude/skills/factory/SKILL.md`: refuses, in the second background session.

   The state file of the probe host still held the skills grant that main dropped (issue 585), because no home switch of the host had run after that drop. Cell d measured that live state.
3. This item and its table hold for the probe target of item 4. Over that target, the path form of the rule alone decides the answer. The rule form, the layer, and the session kind change nothing. The skills home of item 6 is the exception: no probed rule form serves a read of that tree.

| Path form of the rule | Exact rule | Glob rule |
| --- | --- | --- |
| Tilde | Serves | Serves |
| One leading slash | Refuses | Refuses |
| Two leading slashes | Serves | Serves |

4. The tilde probe rule was `Read(~/projects/genixis/main/README.md)`. The one-slash probe rule was `Read(/home/dev/projects/genixis/main/README.md)`. The two-slash probe rule was `Read(//home/dev/projects/genixis/main/README.md)`.
5. The user-layer row ran with a relocated config directory (`CLAUDE_CONFIG_DIR` in the settings file of the probe), so no live rule masked the probe rule. The project-layer row ran with `.claude/settings.local.json` of the worktree. The settings-file row ran with the `--settings` file of the probe, which carries the rule shapes that a spawn writes.
6. The tree `~/.claude/skills` refuses every rule form of the print-mode probes, in every layer. The second background session read the tree against the live tilde glob grant of its host, and the read refused (cell d of item 2). The working-directory entry of the user layer names the serving route of the skills home (issue 585).
7. The store needs no Read grant. The `additionalDirectories` entry of the user layer serves every read of the store tree, and the one-slash glob form serves no read in any layer.
8. The grant `Read(~/.claude/settings.json)` is alive. A probe that held no rule refused the read of the settings file. The exact tilde form serves the read in every probed layer, and the live grant served the same read in the second background session (cell c of item 2).
9. The Read rules that a spawn writes use the two-slash form (modules/programs/cli/project/internal/settings/settings.go). The form serves in the print-mode probes and in both background sessions (cells a and b of item 2), so the spawn settings carry no dead Read rule.

## Machine Context of a Session

1. `~/.claude/CLAUDE.md` is built from modules/programs/cli/claude/CLAUDE.md, with the installed-tools list appended from the `genixis.claude.tools` option.
2. Skills land in `~/.claude/skills`: adr, diataxis, drift-free-prose, factory, forgejo with its reference, project, search, semantic-diff, technical-english. One hunk skill comes from its package, so no vendored copy drifts.
3. A spawned leg of the loop reads the same tree from its own copy: the sandbox tier gives each leg one harness instance under `<project>/.claude-legs/<branch>/config` (dispatcher/README.md), and the dispatcher copies the live user layer into it before each spawn, so the settings, the instructions, and the skills of the machine reach the leg unchanged and the writes of the session stay inside the carve-outs of the unit.
4. Agent tools themselves come from the llm-agents input, with `claude-code`, and each tool declares one description sentence beside its install.
5. Session recap stays off through a declared variable, because the settings file cannot hold it reliably.

## Reads of origin inside a sandbox

The remote origin of each worktree is an ssh URL. A spawned leg reads and pushes origin over the transport that the dispatcher builds. The environment of the leg carries `GIT_SSH_COMMAND`, which pins every ssh option, and `SSH_AUTH_SOCK`, which names the agent of the leg that holds the push key alone. `git fetch origin` and `git push -u origin ai/<branch>` run over this transport with no manual approval. The transport connects by the name of the forge ssh host: the ssh port of the forge is the publish of its container, the publish DNATs every connect to the container address, and the allow list of a leg unit names that address (modules/services/dispatcher/README.md, machine decision 32).

A session that runs ssh without that transport cannot read origin over ssh. No key file answers the ssh command of such a session, and ssh stops at the owner check of a root-owned config include before authentication. A ssh fetch that does not use the transport answers with exit code 128 and lines of this shape:

```
Warning: Identity file /home/dev/.ssh/claude-bot not accessible: No such file or directory.
Bad owner or permissions on /nix/store/...-systemd-262/lib/systemd/ssh_config.d/20-systemd-ssh-proxy.conf
fatal: Could not read from remote repository.
```

The store path of the Bad owner line varies with the host. The Warning line and the Bad owner line name the failure.

Read origin over https instead when the ssh route of the transport does not answer. The https transport reads no key and no ssh config:

```
git ls-remote https://forgejo.local.jracon.xyz/jracon/genixis.git
git fetch https://forgejo.local.jracon.xyz/jracon/genixis.git +refs/heads/main:refs/remotes/origin/main
```

The first command answers with the refs of origin. The second command updates the remote-tracking ref of one branch and fetches the objects that a catch-up merge needs. Put the branch name in the place of `main` in the refspec. The user layer allows `git fetch` and `git ls-remote` (modules/programs/cli/claude.nix), so both commands run inside the sandbox with no manual approval. A session inside the unit of the sandbox tier reaches the URL through its forward proxy, which lists the forge as an allowed destination (modules/services/sandbox-tier.nix).

The https path changes no boundary. A push keeps ssh and its project rule, `git push -u origin ai/*`.

## Plans

1. A plan is on for every user exactly when its encrypted token file is committed: `zai` through zai_token, `claude` through claude_oauth. A secret that agenix cannot decrypt fails every secret of the user, so the token file gates the plan (docs/secrets.md).
2. One token file lands inside `~/.config/project/plans` for each plan: `zai.token` holds the API key, which the session reads through the helper of the plan, and `claude.oauth` holds the OAuth setup token, which the session-start path of the project tool reads and exports as `CLAUDE_CODE_OAUTH_TOKEN` into the process environment of the claude call (issue 995). No session reads a token from a settings value.
3. Each plan file holds the endpoint variables, and no token.
4. The zai plan sets `CLAUDE_CODE_AUTO_MODE_SERVER` to 0. The endpoint does not pass the server-side safety check of auto mode through, so auto mode without the variable asks about each Bash call that no allow rule covers, and a session that no person answers refuses the call. The variable keeps the built-in classifier of auto mode on (issue 436).

## Forge Hook Answers

1. The hook delegates each command to the tea wrapper, which reads the working repository, the branch, the remotes, and the login from git and tea.
2. It allows the read verbs and the create verbs of the working repository, the `--help` forms, and the read verbs of gh. A `tea issues create` allows only when each Readiness class A to F of its body holds an accepted answer, the filing check of issue 1016. Two exceptions hold in every project: the hook allows `tea issues create` and `tea comments add` with `--repo jracon/genixis`, the repository where the issues of the global instructions and the cross-instance reports of a leg live (issue 778).
3. It asks about a `tea issues create` whose body holds no accepted Readiness answer for each class, the entity edits, closes, reopens, merges, and label changes, a command that names another repository or login outside the two exceptions above, a command that holds a dollar, a backtick, or a substitution, a tea, gh, or push command inside another command, and a description file outside the scratch directory of the worktree.
4. It denies the delete of a comment, a merge of a pull request through gh, a merge into a trunk branch, a create verb or an edit that names a human-only label, a push that overwrites or removes branches, and a commit whose subject breaks a rule of the script of the working directory.
5. A spawned session gets a deny for a compound command (a pipe, a chain, a loop, or a substitution), so it splits the command into one plain command for each shell call. A headless session turns every ask into a deny, so the session reports on its entity and stops. The settings of a spawn carry the marker, and a replan of an ide window restores it from the recorded session kind of the window (docs/project.md).
6. Full verb tables and deep rules sit in the forgejo skill and its reference file.
7. A hook allow skips the prompt in the manual and dontAsk permission modes. A deny rule still beats a hook allow, and a hook ask overrides an allow rule. Its probes ran through the nested print-mode session. The other permission modes are untested.
8. The merge check of the hook reads the pull request with tea under a 15-second timeout. When the read fails, for example at the timeout, the hook asks. The owner accepted this behavior on 2026-11-18 (issue 381). A failed read never becomes an allow. A session that a person watches gets the decision, and a headless leg reports on its entity and stops.
9. The merge check reads the base branch of the pull request one time and trusts this answer. The merge command carries no base, so the forge merges into the base that the pull request holds at the merge. The base can change between the read and the merge, and the merge then lands on the new base. The owner accepted this window on 2026-11-18 (issue 381). The only allow form is a squash merge into a composition branch. The window is seconds wide, and the forge answers last on the default branch, where the agent login cannot merge.
10. The policy home is `tea-wrapper.py` (modules/programs/cli/claude/): the verb tables of tea and gh, the ownership rule, and the trunk rules. The hook delegates each plain `tea`, `gh`, `git push`, or `git commit` command to the wrapper. The delegation runs the wrapper with the interpreter of the hook under a 60-second bound. A wrapper that crashes or times out leaves the hook with no answer, so the permission rules decide (Trust criterion 13e).
11. The wrapper also runs at a terminal under the name `tea-wrapper`, and each home of this flake installs it (claude.nix). It prints the response envelope of the project tool and exits from the vendored table: 0 for an allow and for no opinion, 2 for a wrong call, and 7 for each refusal. The command `tea-wrapper check-permissions -- <command>` answers for one plain command. The command `tea-wrapper --dry-run tea <command>` prints the envelope and runs nothing. The command `tea-wrapper tea <command>` runs tea when the policy allows it or holds no opinion, and refuses on an ask and a deny. The decision of an ask belongs to the person at the terminal (docs/runbook.md).
12. The hook asks about a `tea-wrapper` command in a session. The wrapper runs a tea command inside it, so it sits in the wrapper table of the hook, beside `bash` and `env`.
13. The wrapper holds a verdict for `git commit` with a message flag (issue 659). It reads the first `-m` value as the subject. When the root of the working directory holds `.forgejo/scripts/check-commit-subjects.sh`, it runs the script in its single-subject mode under `bash`, inside a five-second bound. A failing subject denies the call before the commit exists, and the reason names the rule. A passing subject allows the call. A repository without the script leaves no opinion. A form with no message flag and a redirected form also leave no opinion. The merge conclusion of the factory skill keeps its standing path. The wrapper holds no copy of the rules: the script is the one home of the walk (issue 439).

Human-only labels: the wrapper reads the git config key `forge.humanLabels` of the repository, and each value is a comma-separated list. A repository that sets no key gets an ask on every label edit. No step of this repository writes the key: each clone sets it by hand, and the produced-project runbook step lives in docs/runbook.md.

## The Command Inventory

The table maps each command form that this repository names for agent work to the layer that allows it. The layers are the project rules of `.claude/settings.json`, the user rules of `claude.nix`, and the allow answers of the forge hook. A form with no rule names the reason that covers it. Issue 538 holds the probe evidence of the audit of 2026-11-19.

| Command form | Allowed by | Named by |
| --- | --- | --- |
| `nix fmt` | project rule | AGENTS.md |
| `nix fmt -- --ci` | project rule | AGENTS.md |
| `nix flake check --impure` | project rule | AGENTS.md |
| `nix build .#checks.x86_64-linux.<check> --no-link` | project rule | AGENTS.md |
| `nix build .#nixosConfigurations…` (dry build) | project rule | AGENTS.md |
| `nix eval .#…` | project rule | AGENTS.md |
| `nix eval --raw .#darwinConfigurations.m2pro-mbp.system.drvPath` | project rule | AGENTS.md |
| `nix flake archive --json --dry-run` | project rule | docs/flake.md |
| `bash .forgejo/scripts/check-commit-subjects.sh <range>` | project rule | AGENTS.md |
| `go test -C modules/programs/cli/project ./...` | project rule | AGENTS.md |
| `gofmt -l modules/programs/cli/project`, `gofmt -w` on the same path | project rule | AGENTS.md |
| `python3 --version` | project rule | AGENTS.md, docs/ci.md |
| `python3 modules/programs/cli/claude/forge-hook-test.py` | project rule | AGENTS.md |
| `python3 modules/services/dispatcher/dispatcher-test.py` | project rule | docs/services.md |
| `python3 modules/services/dispatcher/sandbox-probe.py` | project rule | dispatcher/README.md, docs/services.md |
| `python3 -m py_compile <python file>` | user rule | AGENTS.md, issue 806 |
| `claude -p --settings .scratch/<file>` | project rule | AGENTS.md |
| `claude --bg <prompt>` (nested background probe) | no rule. A windowed leg runs it through a person-answered prompt, and a headless leg gets a denial (issue 601, issue 604, issue 614) | docs/agent-context.md item 6 |
| `git push -u origin ai/<branch>` | project rule | factory skill |
| `git push <args>` | deny rules of the user layer close `--force` at the full word, `--mirror` from `--m`, and `--no-verify` from `--no-veri`, above the project allow of the publish form | issue 807, issue 873 |
| `git rm <paths>` | project rule | AGENTS.md |
| `printenv <name>` | project rule | no source names it for agent work. Issue 509 keeps the rule as an orientation command of legs |
| `printenv CARGO_HOME` | user rule | AGENTS.md, issue 803 |
| `project campaign add-node`, `project campaign add-edge`, `project campaign view` | user rule | docs/campaigns.md, dispatcher README (the planner leg) |
| `tea pulls create --repo jracon/genixis --description-file .scratch/<file>` | project rule, hook allow | factory skill, forgejo skill |
| `rg <pattern> <path>` | user rule | search skill |
| `fd <pattern> <path>` | user rule. Deny rules close the exec flags | search skill |
| `qmd update`, `qmd embed` | user rule, bare form only | search skill |
| `qmd search`, `qmd query`, `qmd vsearch`, `qmd get`, `qmd multi-get`, `qmd status`, `qmd doctor`, `qmd collection list`, `qmd trust list`, `qmd --help` | user rule | search skill |
| `semble search <query>`, `semble find-related <file> <line>` | user rule | search skill |
| `zat <file>` | user rule | search skill |
| `mkdocs serve` | user rule | AGENTS.md, docs/cli.md |
| `hunk session <session verb>` | user rule | AGENTS.md |
| `git status`, `git log`, `git show`, `git rev-parse`, `git rev-list`, `git fetch`, `git merge-base` | user rule | factory skill |
| `git fetch https://forgejo.local.jracon.xyz/jracon/genixis.git <refspec>`, `git ls-remote` on the same URL | user rule, through `git fetch` and `git ls-remote` | AGENTS.md, docs/agent-context.md |
| `git add`, `git commit`, `git pull --ff-only` | user rule | factory skill |
| `git commit -m <subject>` | user rule, and the hook answers beside it in a working directory that holds the subject script: a deny before the commit when the subject breaks a rule, an allow when it passes (issue 659) | forgejo skill |
| `git commit <args>` | deny rules close the hook-bypass flag `--no-verify` from `--no-veri` and the short form `-n` as one token in the mid and the lead position. The end-anchored rule closes the final position (issue 976), and a bundled short flag rides the accepted residue of the bundle record (issue 881) | issue 807, issue 873, issue 881, issue 976 |
| `git reset --soft <commit>` | user rule. Deny rules close the `--hard` forms from each spelling that git resolves, starting at `--h` | AGENTS.md, issue 806, issue 807, issue 873 |
| `git switch <branch>` | user rule. Deny rules close `--discard-changes` with its `-f` and `--force` spellings, `-C` and `--force-create`, and `--orphan`, from each spelling that git resolves | issue 807, issue 870, issue 873 |
| `git mv <source> <destination>` | user rule. Deny rules close `-f` and `--force` from each spelling that git resolves | issue 870 |
| `git diff <args>` | user rule. Deny rules close the write flag `--output`, which meets no abbreviation on the diff parser | factory skill, issue 870 |
| `git difftool <args>` | user rule through the `git diff*` prefix. Deny rules close the exec flags `--extcmd` and `-x` | issue 870 |
| `git merge --no-ff origin/main -m <subject>` | user rule | factory skill |
| `git merge origin/main` | no rule. The catch-up merge runs in the `--no-ff` shape that the user layer allows (issue 544) | factory skill |
| `git config branch.<name>.projectBase` | user rule | AGENTS.md |
| `git config --get-all forge.humanLabels` | user rule, through `git config --get*` | AGENTS.md |
| `tea issues`, `tea issues <n> --comments` | hook allow | factory skill, forgejo skill |
| `tea pulls`, `tea pulls <n>`, `tea pulls review-comments <n>` | hook allow | factory skill |
| `tea comments list <n>` | hook allow, user rule | factory skill |
| `tea labels list`, `tea whoami` | hook allow | factory skill |
| `tea comments add <n> "<body>"` | hook allow | AGENTS.md |
| `tea issues create --repo jracon/genixis` | hook allow, cross-instance exception, when each Readiness class A to F of the body holds an accepted answer | forgejo skill |
| `tea comments add <n> "<body>" --repo jracon/genixis` | hook allow, cross-instance exception | factory skill, forgejo skill |
| `tea issues create --description-file .scratch/<file>` | hook allow, in the working repository, when each Readiness class A to F of the body holds an accepted answer | factory skill |
| `tea issues create --repo jracon/genixis --description-file .scratch/<file>` | user rule, and the hook allows it when each Readiness class A to F of the body holds an accepted answer | factory skill |
| the comment delete, `tea comments <verb> <id>`, `tea comment <verb> <id>`, `tea c <verb> <id>`, verbs `delete` and `rm` | deny rules of the user layer close each form above a project allow, and the hook denies the verb, so the delete stays closed under no answer (issue 1015) | issue 1015, forgejo skill |
| `tea-wrapper tea <command>`, `tea-wrapper --dry-run tea <command>` | no rule. The wrapper serves the owner at a terminal, and the hook asks about it in a session (issue 556) | docs/runbook.md, forgejo skill |
| `tea-wrapper check-permissions -- <command>` | no rule. The hook is the one caller, through its delegation (issue 556) | forgejo skill, reference.md of the skill |
| read verbs of `gh` | hook allow, user rule | forgejo skill |
| `qmd trust` | no rule in any layer. The bare command approves the checked-in config of the current tree, and the approval stays with the owner of the host (issue 540) | search skill |
| `nix repl .#…` | deny rule of the user layer. The AGENTS.md block that names it serves a person at a terminal | AGENTS.md |
| `nix flake update` | no rule. The update workflow runs it (docs/ci.md) | AGENTS.md |
| `nixos-rebuild`, `darwin-rebuild`, `home-manager switch`, `rebuild`, `rehome` | no rule. The TOOLS section of AGENTS.md forbids a rebuild by an agent | AGENTS.md |
| destructive and TUI verbs of `hunk session` | no rule. Each call stops at a prompt (issue 510) | AGENTS.md |
| entity edits of `tea`: `close`, `reopen`, `edit`, `labels update`, `labels delete`, each merge | hook asks. A headless session gets a deny | forgejo skill |

## Trust Criteria

1. The forge hook is one enforcement layer that an agent session cannot influence, beside the OS, the network, and the identity (Stance item 3, docs/design.md).
2. Least privilege per identity. Each machine holds one scoped token and one push key. A missing scope is added alone, and a wider role is never the answer. Its agent login holds no admin role.
3. Env-tier denies stay at every tier. A commit can carry a secret out through the forge and the public mirror, so no local sandbox replaces the upper tiers.
4. A headless session never waits for a person. What enforcement would ask about, it denies, and the session reports on its entity and stops.
5. Enforcement stands in two layers. A local gate answers first, and the forge answers last. Both hold the same trunk rules. docs/ci.md holds the gate side.
6. A replacement lands and passes its probe before the rule it replaces is deleted.
7. Each plan token reaches its process through the file that the process reads, under the token rule of docs/secrets.md (docs/adr/project-tool-plan-tokens.md). The OAuth token of a plan rides the environment of the claude process, which the session-start path of the project tool builds from the file it reads (docs/adr/plan-oauth-token-carrier.md).
8. A description file reaches the forge only from the scratch directory of the worktree, because the forge and its mirror would carry any file that a session can read (docs/adr/scratch-description-files.md).
9. Rules, skills, and memory stay harness-neutral in their source. Each harness materializes its own format from one declarative source, so a second harness changes no policy.
10. Hook, hook rules, sandbox profiles, branch protection, and the tea wrapper are security spine: an agent writes them, and the owner reviews them line by line and merges them (docs/adr/spine-work-by-agents.md).
11. Workaround record, the local permission rules of claude.nix (docs/adr/earlier-records-clause-scope.md). Context: the sandbox probes of phase 5 of issue 74 have not passed, so no probe backs a rule. Decision: the rules stay temporary until the probes pass. Options that lost: none on record. Consequences: no probe verifies a rule of the local layer, and the env-tier denies of item 3 stay load-bearing. Status: solve, with issue 607 as the source. The reopen trigger fired: the run of 2026-12-08 on the switched host quoted all seven controls held and exited 0 (issue 607). The verdict deletes no rule, because no control of the tier replaces the job of a rule. The tier bounds the spawned legs of `services` alone, and the layer serves every session of every host. An allowed command that runs other programs hides the verbs of the forge from the hook, and the proxy of the tier lists the forge. The exec-flag denies and the code-running denies close that route, and no control of the tier closes it. The push and merge denies keep the local layer of item 5. The env-tier denies of item 3 stay load-bearing. Reopen trigger: a control of the tier covers the job of a named rule.
12. Deferred with a trigger: per-agent forge users, while the single scoped login with branch protection stands.
13. Acceptance record, the heuristic limits of the forge hook (issue 378). Context: the hook reads each
    command with a tokenizer and word tables, so its reading is heuristic. The risks of pull request 37
    named five limits of that design, and no record held a decision on them. The owner took each decision
    in the windowed session of the issue, and ruled the route of the text: an agent writes this record.
    Decision: the owner accepts each limit as a stated design, for the reasons below. Options that lost:
    a fix or a tracker for each limit. The layers behind the hook hold each gap, so no fix is scheduled.
    The limits follow, each with its reason and its review trigger.
    a. Heuristic parse. The tokenizer needs only the plain command shapes that the global instructions
       prescribe. A shape that it cannot read falls through to a prompt or a deny, not to an allow.
       Review trigger: a rewrite of the hook.
    b. The `Bash` tool only. The forge verbs run through the `Bash` tool. The other tools hold no shell
       to hide a command in, and the settings layers gate them. Review trigger: a forge verb that runs
       through another tool.
    c. The interpreter and the PATH. Every home this flake builds puts `git` and `tea` on PATH. The
       store `python3` pins the interpreter against the host. A missing binary degrades to an ask where
       the hook needs it. Review trigger: a host that runs the hook without `git` or `tea` on PATH.
    d. The stray-verb check. No allow rule covers a `tea` command with flags before the entity word, so
       the shape still stops at a prompt or a headless refuse. The taught forms put the entity first.
       Review trigger: an allow rule that covers flag-first shapes.
    e. No answer on a crash or a timeout. The allow rules and the deny rules of the settings layers stay
       in force under no answer. A crashed or timed-out hook degrades to the pre-hook permission state,
       never to an open gate. The comment delete has a settings backing: the deny list of the user layer
       holds one rule for each form (issue 1015, modules/programs/cli/claude.nix). The merge into a
       trunk branch stays a deliberate hook-only deny. A deny rule still beats a hook allow (item 7 of
       the Forge Hook Answers), and a settings pattern cannot see the base branch. A deny of
       `tea pulls merge` also blocks the squash merge into a composition branch that the hook allows.
       Review trigger: a hook answer that becomes load-bearing for a deny that no settings rule backs.
    Consequences: no entity tracks a fix, because no limit was rejected. The ruling on the text covers
    this file alone. The hook code and the settings rules stay hand-authored (item 10, issue 378). The
    probe status of the permission modes stays out of scope (issue 378). Status: keep as a stated design.
    Reopen trigger: a change that a review trigger above names.

## Purpose of the Agent Context

Purpose of the topic: agent sessions act inside rules they cannot change, on every machine this flake builds, and the same rules answer on every forge command. Trust criteria above and docs/design.md state the rules.

## Run and Change the Rules

Run a forge command: read the forgejo skill first. It holds the verbs and the forms that run with no prompt.

Change the rules of a repository: edit `.claude/settings.json` of that repository. State each allowed command in the AGENTS.md of the repository, and update the command inventory, in the same commit. A rule matches the start of a command only. One allow rule of this repository, `tea comment` with a body, learned that limit under dontAsk: a multi-line body did not match the rule, and the verb form `tea comments add`, which carries its body as the last argument, replaced it for comments (issue 226). The flag-first rule `tea comment --repo jracon/genixis *` and its two deny rules left the project layer on 2026-11-18, because no consumer remained (issue 509, docs/adr/stale-tea-comment-rules-removed.md).

Change the user layer: edit modules/programs/cli/claude.nix, never `~/.claude` itself, and rebuild the home.

Change the allowlist from the loop: the gate of the harness on a settings file sits above the allow rules, and a headless leg gets a denial for an edit (issue 470). The owner starts the windowed leg with one `/watch` comment, on the gated issue or on the open pull request of the branch (issue 516). The command is the first word of the comment, and the prose of the ruling may sit on the same line or on later lines. A command of the loop takes no word arguments, so the word `window` behind `/loop` is prose: `/loop window` starts a plain leg (issue 525, docs/adr/windowed-watch-command.md). The dispatcher spawns the windowed leg with a permission mode that waits, and the owner answers the consent prompt in the view window of the session. The route and its probe live in modules/services/dispatcher/README.md.

Write files from a background session: the isolation guard of the harness also sits above the allow rules (issue 511). It rejects each edit of a background session in a shared checkout until the session isolates its changes. No allow rule lifts it. The guard names two isolation routes, and the global instructions forbid both.

A background session in the main checkout therefore writes no file under `.scratch/`. The owner ruled the route on 2026-11-18. The guard stays, and each background session starts in a worktree. The session writes the tree that it holds, and each dispatcher leg already runs this way.

The settings of a headless spawn session carry the guard switch (issue 814): `project spawn --headless` writes `CLAUDE_BG_ISOLATION=none` into the env object of the settings bytes, and the harness reads the variable before every settings layer, so the guard blocks no session of that spawn. The headless claude call also carries the pair in its process environment. Both carriers reach a fresh session alone. A session resumed from a recording that predates the pair kept its guarded launch state on the live runs of the rebuilt host: the retried edits of the resumed leg denied while fresh legs of the same window wrote their tracked files (issue 823). No carrier of a new spawn lifts the guard for such a session, so the dispatcher starts the legs of these recordings fresh by rule, and the record of the fresh spawn marks the switch (modules/services/dispatcher/README.md, machine decision 29). A headless spawn session runs in the worktree of its branch, and the guard protects the checkout that a person works in: no headless spawn session runs there. The switch changes no allow rule and no deny rule, so the permission layers of the session stay as they were. The windowed shapes and the open shapes carry no switch: a person answers the prompts of a windowed session, and an open session runs attended. The option that lost below stays rejected: that option lifted the guard for the full checkout, and this switch reaches one spawned session alone.

The shell of a session can answer empty for a CLAUDE_-prefixed name that the harness read at startup. Thus, a printenv probe of such a switch can answer a false negative. The worker leg of issue 817 ran on 2026-12-05 in a fresh headless session. Its shell answered 1 for `PROJECT_HEADLESS_SESSION` and answered empty for `CLAUDE_BG_ISOLATION` (pull request 818, test evidence, item 5). The edits of the leg passed, so the harness read the switch at the startup of the session. The behavior of the tool that reads the switch is the oracle, not the answer of a printenv probe.

Options that lost: the `worktree` switch with `bgIsolation` set to `none`. It lifts the guard for the full checkout, so a background session would also write the tracked files of the main checkout. The prompt-approval route lost, because each watched background session repeats the round trip of the consent prompt. Consequences: a watched background session in the main checkout writes only through an approved consent prompt. That approval is no standing answer, and an unwatched background session writes no file there. Reopen trigger: a switch of the harness that lifts the guard for the scratch directory alone.

Probe the settings behavior: start the nested print-mode session with the scratch settings file that the AGENTS.md of the repository names. Each scratch settings file must carry the `env` block of the plan and the `apiKeyHelper` of the plan. A plan reaches a session only through its settings file. Without them, the nested run dies on `unrecognized_model` and a `401` answer (issue 236). A background session runs each probe in its worktree (issue 511).

A probe prompt names a command file under `.scratch/`. The nested session runs each line of that file as one command. No probe names a command in prompt prose (issue 495). Punctuation of the prompt text can attach itself to a command as a trailing argument. The call then misses the rule under test.

Test the hook: run `python3 modules/programs/cli/claude/forge-hook-test.py`. The harness drives the hook and the wrapper. CI runs it on every pull request. Add one case to the harness for each new rule, and change the forgejo skill in the same commit, because the skill tells agents the answers of the hook.
