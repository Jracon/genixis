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
16. Plan: the named file under `~/.config/project/plans` that a session starts under. It holds an environment object and one token file of two forms: a token file that becomes the `apiKeyHelper` of the settings bytes, or an OAuth token file that the session-start path reads and exports into the environment of the claude call (issue 995).
17. Identity: the git identity that a leg commits and pushes under: `agent` by default, `owner`, or a profile of `main/.claude/settings.local.json`.
18. Include lists: the optional files that name the untracked files of `main/` that a new worktree needs. `main/.worktreeinclude` is shared by every clone, and `<project dir>/.projectinclude` serves one machine.
19. Campaign: the work graph of one multi-issue effort as campaign.json on the branch `ai/campaign-<slug>`, with its generated mermaid view beside it (docs/campaigns.md).

## Project Directory and Command Groups

One project binary owns the git workflow. No state lives inside a clone, and no path is hardcoded. No second workflow tool is added while this binary answers.

Commands sit in five groups (modules/programs/cli/project/help.go):

1. Worktrees and sessions: `open`, `add`, `spawn`, `list`, `review`, `board`, `close`, `discard`, `clean`, `convert`.
2. Ask and tell: `ask`, `lmk`, `btw`.
3. Threads: `threads` with `list`, `show`, `new`, and `add`.
4. Campaigns: `campaign` with `show`, `validate`, `view`, `new`, `add-node`, and `add-edge`.
5. Ide windows: `ide` with `pop`, `close`, `reload`, and `follow`, `ide-layout`, `ide-open`, `ide-edit`, `ide-tab`, `ide-view`, `wezterm-attach`.

## Structure View of the Tool

This section is the structure view of `modules/programs/cli/project`, under the criterion of docs/design.md (Layering and Trust, item 4). It states what runs when, and what relies on what else. Each claim names the file and the function that back it. A change that adds, removes, or re-routes an event or a dependency updates this view in the same pull request.

### What runs when

The process starts in `main`, which passes the arguments to `run` (main.go, main). `dispatchArgs` routes a call through the name of the binary: the PATH symlinks `ide-edit`, `ide-layout`, `ide-open`, `ide-tab`, `ide-view`, and `wezterm-attach` select their subcommand by that name (main.go, dispatchArgs). lib/project-package.nix makes the symlinks.

One switch of `run` routes every command word and returns one exit code (main.go, run). The help paths print from one table (help.go, commandDocs), and `project help <command>` finds its screen through `findDoc` (help.go).

The commands of the five groups above land in one `cmd` file per command family. The session commands parse, validate, run, and report in that order (cmd_session.go, cmdSession). The machine-facing subcommands `add`, `spawn --headless`, and `list` print one JSON envelope on stdout (helpers.go, emitEnvelope; cmd_list.go, emitList). Every subcommand exits from the one exit-code table (internal/spec/spec.go). The campaign verbs ride one JSON file of the working tree and no forge call (cmd_campaign.go, cmdCampaign).

A session start runs one fixed order (session_run.go, runSession):

1. A spawn without `--plan` inherits the plan that `PROJECT_PLAN` names in the environment.
2. A `user@host:<dir>` argument delegates the run over ssh (remote.go, delegationForm and delegate). `open` and `spawn` alone delegate.
3. A spawn passes the memory gate before the tool makes a worktree (memorygate.go, memoryGate). The gate refuses under two GiB with exit code 12.
4. The plan loads (plans.go, loadPlan), and the prompt file reads before any worktree work (session_run.go, runSession).
5. The directory argument resolves (projectdir.go, dirArg). A missing directory creates the project (project_create.go, createProject). A plain repository offers the conversion (cmd_convert.go, cmdConvert).
6. Every run creates the `.scratch` directory of `main/`, with the `.gitignore` that makes the directory ignore itself in each repository (worktree_setup.go, ensureScratch; issue 661).
7. With no branch, the run fast-forwards main to its upstream (helpers.go, pullBehind), warms the direnv environment of the checkout (helpers.go, warmDirenv), builds the settings (session_settings.go, sessionSettings), and opens the window (windows.go, ideOpen).
8. With a branch, an existing worktree of the branch wins the claim, and the path of a new claim is `<dir>/<name>` with `/` as `-` (session_run.go, runSession).
9. The identity resolves before the claim exists (internal/identity/identity.go, Resolve). A transport conflict refuses with exit code 7 and leaves no worktree (identity.go, TransportConflictError).
10. `acquireClaim` makes the worktree (session_claim.go, acquireClaim), `setupWorktree` finishes it — the direnv allow, the include lists, and the `core.hooksPath` entry that points the repository at its tracked commit-msg hook (worktree_setup.go, setupWorktree) — the run creates the `.scratch` directory of the worktree, made or opened (worktree_setup.go, ensureScratch), and `identity.Apply` writes the per-worktree git config (identity.go, Apply). The `add` run ends here.
11. A spawn builds its settings (internal/settings/settings.go, DiscoverReads; session_settings.go, sessionSettings) and starts the session (session_spawn.go, spawnWindowed and spawnHeadless). The view window opens after the start (legview.go, legViewWindow). An `open` with a branch ends at the window (windows.go, ideOpen).

### What relies on what else

Seven packages under `internal/` hold the seams:

| Package | What it holds | Consumers |
| --- | --- | --- |
| `spec` | the exit-code table and the JSON envelope (spec.go, ExitCode, Envelope, Build, Write) | main.go run, every `cmd_*.go`, helpers.go emitEnvelope |
| `backend` | the worktree and branch layer behind role interfaces (backend.go, Backend), with git as the only implementation (git.go, Git) | every command file, identity.go Resolve and Apply |
| `coord` | the claim, merge-slot, and frontier vocabulary (coord.go, Claim, MergeSlot, FrontierEntry) | session_run.go runSession, cmd_list.go frontierOf, cmd_close.go mergeSlotOf, cmd_clean.go cmdClean |
| `settings` | the frozen settings bytes, the copy of the permissions object of the tracked project layer, the plan loader of both token forms, the read discovery, and the spawn markers (settings.go, Build, LoadProjectRules, LoadPlanFile, DiscoverReads, SpawnMarkers) | session_run.go runSession, session_settings.go sessionSettings, windows.go replan |
| `ide` | the pure parts of the window builder: the socket path, the layout sizes, the fish escape, the start script, and the option writes (ide.go) | cmd_ide.go ideBuild, cmd_ide_scripts.go viewerCommand, ide_verbs.go, ide_pane.go, windows.go ideOpen |
| `identity` | the per-worktree git identity and its profiles (identity.go, Resolve, Apply) | session_run.go runSession |
| `shell` | the POSIX single-quote of a command-line word (shell.go, Quote) | settings.go Build, cmd_ide_scripts.go viewerCommand |

The subcommands speak in worktrees, branches, merge decisions, and config keys, never in git command lines (backend.go, Backend). A jj backend can sit behind the same surface (see Decisions Behind the Tool).

The settings bytes are a frozen consumer contract. `settings.Build` renders them by hand, because the byte shape is part of the contract (settings.go, Build). The tests pin the bytes against golden fixtures that jq produced (internal/settings/testdata/GENERATE.md). The marker `PROJECT_SPAWN_SESSION` also feeds the `@ide_spawn` window option (ide.go, ExtractSpawn), and the switch `CLAUDE_BG_ISOLATION` feeds the background isolation guard of the harness (settings.go, SpawnMarkers). A plan of the OAuth token form writes no `apiKeyHelper` key: its token reaches the claude process through the environment alone, and the golden fixtures pin that shape beside the others (issue 995).

`ideBuild` builds every ide window (cmd_ide.go, ideBuild). The follow hook of the settings file runs `project ide follow` after each file write, and `ideFollow` reads the tool payload from stdin (ide_follow.go, ideFollow). The pane start script of the agent pane carries the OAuth export line of a plan: the shell of the pane reads the token file itself and exports `CLAUDE_CODE_OAUTH_TOKEN`, so the token rides the environment of the claude process and the script holds the path alone (ide.go, ClaudeStartScript; issue 995). The script holds no byte of the settings JSON and no byte of the prompt (issue 1026). The tool writes both to files of mode 0600 beside the script, named from the script path: `<socket>-claude-settings.json` and `<socket>-claude-prompt.txt` (ide_pane.go, claudePaneStart; ide.go, ClaudeInputFiles). The script reads the prompt into one argument with `string collect -N`, removes the prompt file, passes the settings by path, and removes the settings file after claude returns, also when claude fails to start. The flag `-N` keeps the trailing newlines, which `string collect` without it and the `$(cat file)` form both trim. A delegated spawn runs this code on the host that runs the session (remote.go, delegate), so the files sit on that host. An interrupted pane, or a replan that kills the old claude before its removal line runs, leaves the settings file until the next start of the same window replaces it. The headless path passes both as exec arguments and writes no file. wezterm.go is the WezTerm window layer, the remote half alone, and every path that puts a session on screen goes through `weztermHostTab` (wezterm.go, weztermHostTab). The pane of a remote tab runs sh, and sh runs the ssh of the tab in a loop (wezterm.go, sshTabArgs). A dead ssh line ends at a prompt, and one Enter re-establishes the ssh (issue 882). A clean logout exits the loop and closes the pane.

### Outside ties

1. The fish stub: `programs.fish.functions.project` wraps `command project` with the cd stub (modules/programs/cli/project.nix). The stub reads the path from `PROJECT_CD_FILE` after the binary ends (lib/project-cd.nix). `writeCDFile` writes that file, and `close`, `convert`, and the `ide` build reach it (helpers.go, writeCDFile; cmd_close.go, cmdClose; cmd_convert.go, cmdConvert; cmd_ide.go, ideBuild, in the lone-pane case).
2. The completion file: `fish/completions/project.fish` names the subcommands and forwards the command line to the binary (modules/programs/cli/project.nix). The hidden word `__complete` answers with the completion lines (cmd_complete.go, cmdComplete).
3. The forge hook reads the session markers that `settings.SpawnMarkers` writes: `PROJECT_SPAWN_SESSION` keeps a spawned session to one plain command per call, and `PROJECT_HEADLESS_SESSION` turns each ask into a deny (modules/programs/cli/claude/forge-hook.py, SPAWN_ENV and HEADLESS_ENV).
4. The dispatcher reads the envelope of a spawn, its exit code, and the session id (modules/services/dispatcher/README.md). Exit codes 11 and 12 tell the caller to retry (spec.go, Retryable). The end-to-end view of the loop lives in docs/services.md.
5. The nvim side and the tmux hooks read the window state that the builder writes: the editor pane listens on the socket, and the `@ide_*` options carry the pane ids and paths (ide.go, SocketPath and OptionWrites).

## Worktrees and Sessions

1. `open` opens main/ or the worktree of a branch in an ide window. It makes the worktree when needed: an existing branch is checked out, a remote-only branch is tracked, and a new branch starts from the default branch.
2. Machine-facing subcommands `add`, `spawn --headless`, and `list` print one JSON envelope on stdout, and they share one exit-code table with the interactive subcommands: 0 success, 1 general error, 2 argument error, 5 not found, 7 permission denied, 12 unavailable, and 11 reserved for a rate limit. Dispatcher reads the envelope and the code (modules/services/dispatcher/README.md).
3. `close`, `convert`, and the `ide` build in the lone-pane case change the directory of the shell of the caller, which a child process cannot do. Each of them writes the target to the file that `PROJECT_CD_FILE` names, and the fish stub of project.nix reads it after the binary ends.
4. Settings bytes that start a session are a frozen contract, pinned by the tests and by the environment markers `PROJECT_SPAWN_SESSION` and `PROJECT_HEADLESS_SESSION` that the forge hook reads. They hold one PostToolUse hook that runs the follow of the ide window, so the editor pane follows the files that the session writes (issue 190; ide.lua of the nvim config; ide_follow.go). The headless shapes also hold `CLAUDE_BG_ISOLATION=none` in the env object. A headless spawn session runs as a background session of the harness in the worktree of its branch, and the switch lifts the background isolation guard for that session, so the file tools of the leg write the tree that the session holds with no isolation step (issue 814; docs/agent-context.md). The headless claude call carries the switch in its process environment too. Both carriers reach a fresh session alone: a session resumed from a recording that predates the switch kept its guarded launch state on the live runs of the rebuilt host (issue 823), so no carrier of a new spawn lifts the guard for it, and the dispatcher resumes only recordings whose session started under the switch (modules/services/dispatcher/README.md).
5. `--from <base>` starts a branch at another base and records it as `branch.<branch>.projectBase`. Commands `close` and `clean` count a merge into that base as merged. `--verified-trunk <branch>` (spawn alone) starts a branch at a base the caller verified against origin: the command runs no fetch of its own, so the claim also works inside a sandbox tier that denies the fetch (issue 637), `origin/<branch>` wins over the local `<branch>`, and no projectBase is recorded.
6. `--identity <name>` sets the git identity of the leg: agent by default, owner, or a profile of the machine-local `main/.claude/settings.local.json`. The identity resolution refuses a transport conflict (issue 766): when the resolved identity holds an ssh command and the environment of the spawn already holds `GIT_SSH_COMMAND`, two transports exist, and the env block of the settings file overrides that variable in every shell of the session, because the harness applies the settings layers over the environment of the spawned process. The spawn stops with exit code 7, and the message names the file and both values. The refusal sits before the worktree claim, so a refused spawn leaves no worktree behind, and the dispatcher pings the owner instead of retrying.
7. `spawn` starts a headless session in the worktree. It runs `claude --bg` with the name `project: branch`, from the worktree, inside its direnv environment when the status allows it. Under a plan of the OAuth token form, the tool reads the OAuth token file before the call and exports `CLAUDE_CODE_OAUTH_TOKEN` into the process environment of the claude call, beside the isolation switch: no settings value, no command line, and no output line of the tool carries the token, and the read trims the surrounding space of the file, because a token that ends in a newline would carry it into the credential header (issue 995). The model names of the plan file reach the session through the env object of the settings bytes, which the harness applies over the environment of the spawned process, so a session under the plan uses the model names of the plan file whatever model names the parent environment carries.
8. The prompt of a spawn is the trailing words after the branch, or the whole content of the file that `--prompt-file <path>` names: spawn reads the file before it makes the worktree, and the content reaches the session as one prompt argument, the shape the trailing words take, so a brief that a command line cannot carry, for example one with a backtick, rides the file (issue 764). The file and the trailing words name one prompt, so they never mix, and a delegated spawn reads the file on the host that runs the session.
9. Machine contract of a spawned session: `claude --bg` prints the id of the session on its way out, and that id is the one handle that attaches and stops exactly this session. Both output streams land in one buffer, and the whole output reaches stderr after the run (issue 208). The envelope also carries `session_uuid`, the full session UUID that `claude agents --json` answers for the session in its `sessionId` field: the printed id is the short form, and `claude --resume` accepts the UUID alone, so a later leg can continue the session of its branch (issue 524). A listing that names no UUID leaves the field out with one warning; the id and the name keep their roles.
10. `spawn --headless --resume <uuid>` continues the session that the UUID names: the tool passes `--resume <uuid>` to `claude --bg`, and the harness continues the session under its own id, or starts a copy under a new id with one note line (build 2.1.257 or newer). A resumed session keeps its launch flags, the permission mode among them, so the flag needs `--headless` alone and refuses the windowed route: the mode of a windowed launch may never reach a session that a plain launch started (issue 524). The kept flags hold the settings bytes of the first launch, and the kept launch state holds the isolation switch with them: neither carrier of the new call reached a resumed session whose recording predates the switch (issue 823), so the dispatcher passes the flag only for recordings whose session started under the switch. The dispatcher owns this path and passes the flag on worker, nudge, and refinement spawns alone (modules/services/dispatcher/README.md).
11. A view window opens in the tmux session of the project after the session starts, and a failure there never costs the leg.
12. Before `spawn` and `ide open`, the tool reads the memory headroom of the host and refuses under two GiB, with exit code 12 (memorygate.go). This gate is the fourth resilience layer of the host services; docs/services.md holds the layers.
13. `open <user>@<host>:<dir>` runs on a remote host over ssh, and a tab of the local window attaches.
14. Every worktree claim points the repository at its tracked commit-msg hook: `setupWorktree` writes `core.hooksPath` with the relative value `.forgejo/hooks`, git resolves the entry against the root of each working tree, and the main checkout and every worktree run the hook copy that their own tree tracks, so a commit with a wrong subject fails at commit time (issue 657). The write lands only where the tree of the main checkout tracks the hook directory (worktree_setup.go, treeTracksHook): a repository that tracks no hook directory keeps its own hooks, because git resolves `core.hooksPath` once per repository and a directory that no tree holds answers no hook. The write thus reaches no produced project, which owns its git rules (docs/runbook.md, Run a Produced Project). The tool runs the write when it creates a clone (project_create.go, createProject), when `convert` moves a repository into a project directory (cmd_convert.go, cmdConvert), and at every worktree claim, so a clone of an older revision heals at its next claim after its tree carries the directory. The user-layer deny of the bypassed commit hooks keeps an agent session from skipping the hook (modules/programs/cli/claude.nix).
15. Every run of `open`, `add`, and `spawn` creates the `.scratch` directory of `main/` and of the worktree of the claim, made or opened, when the directory does not exist. The directory comes with a `.gitignore` that holds the single line `*`, so it ignores itself in each repository, with no global ignore entry and no repository entry (worktree_setup.go, ensureScratch; the rule of issue 660, the creation of issue 661). A directory that exists stays as it is, whatever it holds, and the write is best-effort, like the rest of the worktree setup. The `review` command reaches the same creation through its open of the review worktree.

## Include Lists

1. Two optional files list the untracked files of main/ that a new worktree needs: `main/.worktreeinclude`, committed and shared by every clone, and `<project dir>/.projectinclude`, the entries of one machine (includes.go). Each worktree reads the `.worktreeinclude` that its own tree tracks, and a tree that tracks none reads the copy of main/ (includes.go, trackedListPath). The listed files are untracked files of main/, so the copy always comes from main/.
2. Lines use gitignore syntax, and the matching runs through the exclude machinery of git itself.
3. A leading `@` makes a symlink instead of a copy, and a leading `~` makes a copy that close discards without a comparison.
4. A copy is copy-on-write where the file system supports it.
5. This repository commits no `.worktreeinclude` today.

## Thread Store

1. `threads` reads and writes the thread store of the repository, and docs/threads.md holds the format, the commands, and the Store Law.
2. The write verbs write files only. The caller commits the write, so a write lands through a pull request and the tool runs no step of the loop.

## Campaign Store

1. `campaign` reads and writes the campaign store, the work graph of one campaign as campaign.json on the branch of the campaign, and docs/campaigns.md holds the format, the commands, and the Store Law.
2. The write verbs write the file only, and every write leaves a valid artifact: a refused write changes no file. The caller commits the write on the campaign branch, so a re-plan lands as a push and the history of the branch is the audit log.
3. The view verb prints the deterministic mermaid view of the graph, and the flake check compares the committed view of a campaign branch with the data (lib/checks.nix).

## Ide Window

1. `open` builds the window: nvim over a shell in one column, with the file tree in a left split of nvim, and claude in the other column. Its builder is ideBuild of cmd_ide.go.
2. The session reaches its person through the terminal itself: outside tmux, `open` attaches the session in the current terminal, and inside tmux an ide window of another session comes in front of the client through select-window and switch-client. A detached build prints the attach hint on stderr, unless a caller switches this client to the window right after, as the in-tmux `open` does. Only a shell behind the socket forward of a remote host window gets a WezTerm tab, and the delegated `open <user>@<host>:<dir>` opens its local attach tab (issue 520; docs/adr/remote-only-wezterm-window-layer.md). A sleep of the machine of the GUI kills the ssh lines of the remote tabs. Each tab holds a prompt after the wake, and one Enter re-establishes the attach: the tmux session on the remote host survives the sleep (issue 882). A deliberate logout still closes its tab.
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
15. A worktree provisions its untracked files by the `.worktreeinclude` that its own tree tracks, and a tree that tracks none keeps the list of main/ (includes.go, trackedListPath). The copy of main/ alone lost, because a tracked change to the list reaches a new worktree only after main/ pulls the change, and a spawned leg can neither pull main/ nor start itself again: one pull lag of a produced project cost one duplicate issue and one review round that could not verify its citations (issue 999; issues 280, 286, and 287 of jracon/Minecraft_Recomposed). A spawn that refuses inside the lag lost, because the refusal stalls the loop until a person pulls main/, and the stall costs the same round trip that the incident already paid. The dispatcher pulling main/ before each spawn lost, because a pull that refuses needs its own route, and every refusal case reopens the window. The copy source stays main/: the listed files are untracked files of main/, so no branch state of main/ moves them. Reopens: the worktrees of one machine must share one list that no tree of those worktrees can carry.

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
