# project

Project binary and ide window: the git workflow of one project directory.

## Concepts

The nouns of the tool, one line each:

1. Project directory: one directory that holds `main/` and one worktree per branch beside it. The `project` binary owns the git workflow of that directory.
2. `main/`: the clone of the repository, which holds the default branch.
3. Worktree: one linked worktree of the repository of `main/`, at a path beside it, holding one branch.
4. Branch namespace: the prefix of a branch name, which names the worker. `ai/` names a dispatcher leg, `review/` an interactive agent session, `research/` an investigation, and a plain name names the owner.
5. Claim: the exclusive right to work one branch. The worktree of the branch holds the claim, so `add` and `spawn` report the same worktree twice.
6. Frontier: every claim in flight and every loose branch, each with its merge state. `list` prints it.
7. Merge slot: the point where one branch integrates: the default branch, or the projectBase of the branch.
8. ProjectBase: the base branch that a branch started from, recorded as `branch.<branch>.projectBase` in the git config. `close` and `clean` count a merge into it as merged.
9. Session: one Claude Code session in a checkout of the project. A windowed session runs in an ide window, and a headless session runs in the background.
10. Ide window: the window of one checkout: nvim over a shell in one column, the file tree in a left split of nvim, and claude in the other column.
11. View window: the window of one headless leg. It opens in the tmux session of the project after the session starts.
12. Envelope: the JSON answer of a machine-facing subcommand on stdout, with the exit code of the run.
13. Thread: one coordination record of the loop as plain markdown, one directory of the `threads/` tree.
14. Board: one view that joins the frontier with the open issues and the open pull requests of the forge.
15. Ask and tell: the question and fact pair of the live session. `ask` sends one question to the claude pane of the checkout. `btw` sends one fact to the pane or into the shared memory of the project. `lmk` answers one question with one standalone claude call.
16. Plan: the named file under `~/.config/project/plans` that a session starts under. It holds an environment object and a token file.
17. Identity: the git identity that a leg commits and pushes under: `agent` by default, `owner`, or a profile of `main/.claude/settings.local.json`.
18. Include lists: the optional files that name the untracked files of `main/` that a new worktree needs. `main/.worktreeinclude` is shared by every clone, and `<project dir>/.projectinclude` serves one machine.

## Project Directory and Command Groups

One project binary owns the git workflow. No state lives inside a clone, and no path is hardcoded. No second workflow tool is added while this binary answers.

Commands sit in four groups (modules/programs/cli/project/help.go):

1. Worktrees and sessions: `open`, `add`, `spawn`, `list`, `review`, `board`, `close`, `discard`, `clean`, `convert`.
2. Ask and tell: `ask`, `lmk`, `btw`.
3. Threads: `threads` with `list`, `show`, `new`, and `add`.
4. Ide windows: `ide` with `pop`, `close`, `reload`, and `follow`, `ide-layout`, `ide-open`, `ide-edit`, `ide-tab`, `ide-view`, `wezterm-attach`.

## Worktrees and Sessions

1. `open` opens main/ or the worktree of a branch in an ide window. It makes the worktree when needed: an existing branch is checked out, a remote-only branch is tracked, and a new branch starts from the default branch.
2. Machine-facing subcommands `add`, `spawn --headless`, and `list` print one JSON envelope on stdout, and they share one exit-code table with the interactive subcommands: 0 success, 1 general error, 2 argument error, 5 not found, 7 permission denied, 12 unavailable, and 11 reserved for a rate limit. Dispatcher reads the envelope and the code (modules/services/dispatcher/README.md).
3. Two commands, `close` and `convert`, change the directory of the shell of the caller, which a child process cannot do. Each of them writes the target to the file that `PROJECT_CD_FILE` names, and the fish stub of project.nix reads it after the binary ends.
4. Settings bytes that start a session are a frozen contract, pinned by the tests and by the environment markers `PROJECT_SPAWN_SESSION` and `PROJECT_HEADLESS_SESSION` that the forge hook reads. They hold one PostToolUse hook that runs the follow of the ide window, so the editor pane follows the files that the session writes (issue 190; ide.lua of the nvim config; ide_follow.go). The headless shapes also hold `CLAUDE_BG_ISOLATION=none` in the env object. A headless spawn session runs as a background session of the harness in the worktree of its branch, and the switch lifts the background isolation guard for that session, so the file tools of the leg write the tree that the session holds with no isolation step (issue 814; docs/agent-context.md). The headless claude call carries the switch in its process environment too. Both carriers reach a fresh session alone: a session resumed from a recording that predates the switch kept its guarded launch state on the live runs of the rebuilt host (issue 823), so no carrier of a new spawn lifts the guard for it, and the dispatcher resumes only recordings whose session started under the switch (modules/services/dispatcher/README.md).
5. `--from <base>` starts a branch at another base and records it as `branch.<branch>.projectBase`. Commands `close` and `clean` count a merge into that base as merged. `--verified-trunk <branch>` (spawn alone) starts a branch at a base the caller verified against origin: the command runs no fetch of its own, so the claim also works inside a sandbox tier that denies the fetch (issue 637), `origin/<branch>` wins over the local `<branch>`, and no projectBase is recorded.
6. `--identity <name>` sets the git identity of the leg: agent by default, owner, or a profile of the machine-local `main/.claude/settings.local.json`. The identity resolution refuses a transport conflict (issue 766): when the resolved identity holds an ssh command and the environment of the spawn already holds `GIT_SSH_COMMAND`, two transports exist, and the env block of the settings file overrides that variable in every shell of the session, because the harness applies the settings layers over the environment of the spawned process. The spawn stops with exit code 7, and the message names the file and both values. The refusal sits before the worktree claim, so a refused spawn leaves no worktree behind, and the dispatcher pings the owner instead of retrying.
7. `spawn` starts a headless session in the worktree. It runs `claude --bg` with the name `project: branch`, from the worktree, inside its direnv environment when the status allows it.
8. The prompt of a spawn is the trailing words after the branch, or the whole content of the file that `--prompt-file <path>` names: spawn reads the file before it makes the worktree, and the content reaches the session as one prompt argument, the shape the trailing words take, so a brief that a command line cannot carry, for example one with a backtick, rides the file (issue 764). The file and the trailing words name one prompt, so they never mix, and a delegated spawn reads the file on the host that runs the session.
9. Machine contract of a spawned session: `claude --bg` prints the id of the session on its way out, and that id is the one handle that attaches and stops exactly this session. Both output streams land in one buffer, and the whole output reaches stderr after the run (issue 208). The envelope also carries `session_uuid`, the full session UUID that `claude agents --json` answers for the session in its `sessionId` field: the printed id is the short form, and `claude --resume` accepts the UUID alone, so a later leg can continue the session of its branch (issue 524). A listing that names no UUID leaves the field out with one warning; the id and the name keep their roles.
10. `spawn --headless --resume <uuid>` continues the session that the UUID names: the tool passes `--resume <uuid>` to `claude --bg`, and the harness continues the session under its own id, or starts a copy under a new id with one note line (build 2.1.257 or newer). A resumed session keeps its launch flags, the permission mode among them, so the flag needs `--headless` alone and refuses the windowed route: the mode of a windowed launch may never reach a session that a plain launch started (issue 524). The kept flags hold the settings bytes of the first launch, and the kept launch state holds the isolation switch with them: neither carrier of the new call reached a resumed session whose recording predates the switch (issue 823), so the dispatcher passes the flag only for recordings whose session started under the switch. The dispatcher owns this path and passes the flag on worker, nudge, and refinement spawns alone (modules/services/dispatcher/README.md).
11. A view window opens in the tmux session of the project after the session starts, and a failure there never costs the leg.
12. Before `spawn` and `ide open`, the tool reads the memory headroom of the host and refuses under two GiB, with exit code 12 (memorygate.go). This gate is the fourth resilience layer of the host services; docs/services.md holds the layers.
13. `open <user>@<host>:<dir>` runs on a remote host over ssh, and a tab of the local window attaches.

## Include Lists

1. Two optional files list the untracked files of main/ that a new worktree needs: `main/.worktreeinclude`, committed and shared by every clone, and `<project dir>/.projectinclude`, the entries of one machine (includes.go). Both are always read from main/, never from the branch of a worktree.
2. Lines use gitignore syntax, and the matching runs through the exclude machinery of git itself.
3. A leading `@` makes a symlink instead of a copy, and a leading `~` makes a copy that close discards without a comparison.
4. A copy is copy-on-write where the file system supports it.
5. This repository commits no `.worktreeinclude` today.

## Thread Store

1. `threads` reads and writes the thread store of the repository, and docs/threads.md holds the format, the commands, and the Store Law.
2. The write verbs write files only. The caller commits the write, so a write lands through a pull request and the tool runs no step of the loop.

## Ide Window

1. `open` builds the window: nvim over a shell in one column, with the file tree in a left split of nvim, and claude in the other column. Its builder is ideBuild of cmd_ide.go.
2. The session reaches its person through the terminal itself: outside tmux, `open` attaches the session in the current terminal, and inside tmux an ide window of another session comes in front of the client through select-window and switch-client. A detached build prints the attach hint on stderr, unless a caller switches this client to the window right after, as the in-tmux `open` does. Only a shell behind the socket forward of a remote host window gets a WezTerm tab, and the delegated `open <user>@<host>:<dir>` opens its local attach tab (issue 520; docs/adr/remote-only-wezterm-window-layer.md).
3. `ask` sends one question to the claude pane of the window whose working tree is the current checkout. Text goes in through the tmux buffer as a bracketed paste, and an Enter submits it.
4. One editor pane follows the session: `ide-follow` reads the tool payload and points the pane at the touched file, and the nvim side holds the rules (ide.lua of the nvim config). A file under `.scratch/` of the working directory of the payload changes nothing in the pane. The Go side holds this one rule, because it reads the working directory that a relative payload path resolves against (issue 351). While a client of the session sits at the editor pane of the window, the follow sends nothing to the pane: the person edits in that pane, and the follow would swap the buffer under their cursor or switch the tab page (issues 504 and 564).
5. `project open` with a plan that the open window of the checkout does not run restarts the claude pane under the new settings (windows.go). The pane session starts with a session id that the socket of the window derives, and the restart resumes that id. The restart carries over exactly the conversation of the pane. A `--continue` alone would pick the most recent conversation of the directory (issue 218, entry 14). A window of an older build pinned no id, so its restart falls back to `--continue`. The window records its session kind as `@ide_spawn`. The restart of a spawn window sets the spawn marker in the pane environment, so the forge hook keeps its compound-command deny (issue 218, entry 15).
6. `wezterm-attach` attaches one session in the current terminal. From a shell behind the socket forward of a remote host window it opens the tab of the session in the window of the GUI instead. An environment of the forward names HOME and USER only when the socket path sits in the home directory of the user of the GUI (issue 160).

## Build of the Tool

1. lib/project-package.nix builds the binary with buildGoModule and adds the symlinked entry points `ide-edit`, `ide-layout`, `ide-open`, `ide-tab`, `ide-view`, and `wezterm-attach`.
2. A check phase fails on an unformatted file and runs the go tests, which drive real git repositories.
3. One flake check builds this package on both systems, so every gate run tests the tool.

## Workflow Law

Workflow Law of this topic, at its application (docs/design.md holds the map):

1. One project binary owns the git workflow. No second workflow tool is added while it answers.
2. No state lives inside a clone, and no path is hardcoded.
3. Branch namespaces name the worker: `ai/` for a dispatcher leg, `review/` for an interactive agent session, `research/` for an investigation, and a plain name for the owner.
4. No force push, and no bypassed hook. A rejection at a gate or at the forge is a stop: the failure is reported, and it is not retried with other flags.
5. An area under review justifies its present lines before it gains new ones.
6. Merging into a protected branch belongs to the owner alone. Below the protected branches, only a delegation of a brief or of the rules of a project lets a leg merge (docs/adr/merge-policy-of-the-loop.md; the factory skill states the policy).
7. Each record carries the executor: the login, the commit trailers, and the branch namespace. A brief discloses which decisions the machine made.

Security Law of this topic, at its application:

8. A command that destroys work beyond recovery answers to a person at a terminal only. It lists the work that it will remove, and it asks for a fresh confirmation code that it reads from the terminal. Plain `git rm` stays allowlisted, because git recovers its removals. Force forms prompt through the deny rules. Known hole, kept as a note: a force flag written mid-command evades a prefix deny. Destructive paths of this binary are security spine: an agent writes them, and the owner reviews them line by line and merges them.

## Decisions Behind the Tool

9. An agent session never enters a worktree. A tool starts the session inside it (docs/adr/no-session-worktree-entry.md).
10. Session ids are the one handle of a session, because a re-looped leg needs a view window that attaches to exactly the right session. A name lookup lost, because a stopped session stays listed under its name for about an hour, so a name can name two sessions (issue 208). Reopens: none named.
11. Include lists keep the exact gitignore meaning of the earlier fish implementation. A custom matcher lost, because the tool must not reimplement gitignore. Reopens: git grows an include path of its own.
12. An environment of a socket forward names directories of the machine that runs the GUI, not of the remote host, and it omits HOME and USER when the socket path names no home. Always sending both lost, because their values would name the remote host, which the GUI cannot use (issue 160). Reopens: none named.
13. The WezTerm window layer serves the remote half alone: a local shell attaches in its own terminal, and only a shell behind a socket forward, the delegated open, and `ide pop` reach the layer. Two on-screen paths for one local shell lost, because the grouping served the remote workflows alone and the Necessity Tests of docs/design.md retire a path that no consumer needs; a config switch between the two lost for the same reason (issues 101 and 520; docs/adr/remote-only-wezterm-window-layer.md). Reopens: a local workflow needs the grouping of the host window, for example a person who wants every local session as one tab of one window.
14. Workaround record, the wezterm-cli role of the dev server. Context: the dev server holds no GUI home, and the remote half of the window layer needs the wezterm binary on the host, because the socket forward opens the tabs of the host in the window of the GUI (issue 141; common/wezterm-cli.nix). Decision: the role file stays until the project tool review settles the remote path that the binary serves. Options that lost: the removal now, because the remote path of the project tool loses its host-side binary. Consequences: the dev server carries the wezterm package while the record stands. Status: deferred. Cause: the owner wants the role gone eventually, and expects the removal to ride the project tool review of campaign 721. Trigger and end: the project tool review lands, and its ruling removes the role with this record or restates it.

Deferred with a trigger: jj as a backend, behind the backend interface, when its churn settles.

## Purpose of the Tool

Purpose of the topic: one command starts a checkout, a session, or a leg on any host, with the identity, the plan, and the base branch recorded, so the forge and the owner see the same state. Workflow Law above states the criteria.

## Use and Change the Tool

A person runs `project` at a terminal; fish functions of docs/cli.md wrap the frequent paths. An agent session follows the project skill. In the factory loop, `spawn --headless` runs with a permission mode, and the dispatcher owns that path (docs/services.md).

Change the tool:

1. Write the change under modules/programs/cli/project/, with the help text in help.go.
2. Cover it with the go tests, which the flake check runs.
3. Run `nix fmt`, then `nix flake check --impure`.

Add an included file of main/ to the worktrees: list it in `main/.worktreeinclude`, with `@` for a shared symlink or `~` for a regenerated copy.
