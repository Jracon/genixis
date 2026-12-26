# AGENTS.md - genixis Nix Configuration Repository

**Last updated:** 2026-11-19 | **Branch:** main

A declarative Nix flake monorepo. It configures NixOS, macOS (nix-darwin), and Home Manager, and runs a self-hosted media stack and productivity services in Podman OCI containers.

Origin of this repository is a self-hosted Forgejo server (`git+https://forgejo.local.jracon.xyz/jracon/genixis`), reachable on the LAN. Its name also resolves off the LAN, through the subnet route of the tailnet. README install commands use this URL. Origin is mirrored to `github:jracon/genixis`. README uses the mirror as its off-LAN fallback (see docs/ci.md).

> **Keep this file current.** Update AGENTS.md in the same commit when a change does one of these:
>
> - It adds, removes, or renames a host, an output, a flake input, a `common/` file, a module directory, a container, or a Home Manager user.
> - It changes or breaks a convention below.
>
> Update README.md in the same commit if install or rebuild steps change. If the code and this file disagree, fix whichever is wrong. Do not work around the disagreement.
>
> **Writing rules.** Write every change to this file in Simplified Technical English (ASD-STE100). Use short sentences, active voice, and one word for one meaning. Put one instruction in each sentence. Its text must also read fluently. Do not use sentence fragments or long chains of clauses. Use the `technical-english` skill when you write or rewrite a section. Compare each rewrite with its original through the `semantic-diff` skill. Code comments follow the comment register criterion of the Documentation Law (docs/design.md). Prose that restates a machine fact follows the drift-free prose standard of the Documentation Law (docs/design.md).

---

## TOOLS

- `nix fmt` formats the repository. Use it, not `nixfmt` directly. `nixd` is the Nix language server.
- `gofmt -l modules/programs/cli/project` lists the Go files with formatting drift. `gofmt -w` with the same path fixes the drift. The rules cover the module path only, and the check phase of the project package runs the same gate (lib/project-package.nix).
- `go test -C modules/programs/cli/project ./...` runs the tests of the Go module. Run it beside the worker gate when a diff touches the Go module. When `go` is not on `PATH`, or the command is denied, write that in the closing comment and leave the run to CI.
- `python3 modules/programs/cli/claude/forge-hook-test.py` runs the harness of the forge hook and of the tea wrapper. Run it beside the gate when a diff touches the forge hook (docs/agent-context.md holds the harness rules).
- `python3 --version` probes whether the session holds a `python3`. Run it before you leave a harness run to CI (docs/ci.md).
- `python3 -m py_compile <python file>` compiles one file as a syntax probe. The command runs no code of the file, and it writes `__pycache__` beside the source. The user layer allows the form.
- `nix build .#checks.x86_64-linux.<check> --no-link` builds one check of the gate alone, so a session verifies a change without the full nix flake check run. The allow rule matches each command that starts with `nix build .#checks.x86_64-linux.`.
- `nh` runs builds and switches, through the fish functions `rebuild` and `rehome`. Do not run a rebuild unless the user asks.
- modules/services/dispatcher/README.md holds the deep reference of the factory loop, and the gate sweeps it (docs/adr/deep-homes-of-subsumed-products.md).
- `.claude/settings.json` is the command allowlist of this repository. Git tracks the file, so every worktree gets it. Read the file for the exact allowed forms, and run each allowlisted command in that exact form. docs/agent-context.md holds the hook behavior and the settings layers. The command inventory of docs/agent-context.md maps each command that this repository names for agent work to its allowing layer.
- On services, a sandboxed Bash command cannot read origin over ssh. No key file answers inside the sandbox, and ssh stops at the owner check of a root-owned config include. Read origin over https instead. The section Reads of origin inside a sandbox (docs/agent-context.md) names the failure lines and the two commands of the path.
- `printenv CARGO_HOME` answers the path of the cargo home of a leg. The cargo home sits inside the cache tree of the sandbox tier. The user layer allows the exact form, and each other variable stays a rule of a project layer.
- `bash .forgejo/scripts/check-commit-subjects.sh` with one commit range checks each subject of the range against the rules of section COMMITS. The worker gate of a leg runs it with the range `origin/main..HEAD`. The range names `origin/main` because the local `main` of the clone can sit behind the merges of the forge. The allow rule covers each range argument, so a branch with another base keeps the rule. Pass `--subject <subject>` to check one subject. The tracked hook of `.forgejo/hooks/` calls this mode at commit time. The project tool points `core.hooksPath` at that directory where the tree of the main checkout tracks it (docs/ci.md, section Commit Subject Check).
- `git reset --soft <commit>` moves the branch pointer to the named commit, and keeps the tree and the index. Use it to reword a commit below the head of your unpushed branch. Rebuild the commits above it with `git commit`. The user layer allows the form, and it destroys no content.
- Post a comment with `tea comments add <n> "<body>"`: the double quotes carry an apostrophe, parentheses, and a multi-line span in the body. The forgejo skill holds the verb tables, the hook answers, and the pull request conventions.
- An issue filed on this forge carries the six `Readiness` lines of the issue template (.forgejo/ISSUE_TEMPLATE/issue.md), filled or seeded.
- `git rm` with one or more paths removes tracked files of the worktree. Its allowlist holds no rule for `rm`.
- `git config branch.NAME.projectBase` reads the projectBase entry of a branch. Convention 1 of the forgejo skill uses the entry as the base of a pull request.
- `git config --get-all forge.humanLabels` reads the human-only labels of the repository. The Human-only labels section of the forgejo skill names the form.
- `claude -p --settings .scratch/*` starts a nested print-mode session, for a probe of the settings behavior. Write the settings file under `.scratch/` of the worktree, and name the path relative to the worktree root. Put the commands of the probe in a command file under `.scratch/`, and name that file in the prompt. The nested session runs each line of the file as one command. No probe names a command in prompt prose. A background session runs its probe in a worktree: the isolation guard blocks its `.scratch/` writes in the main checkout (docs/agent-context.md).
- `mkdocs serve` at the root of a checkout serves the docs tree on localhost, with Mermaid diagrams rendered. The default bind answers a browser on the same host only. docs/cli.md holds the viewer rules. The user layer allows `mkdocs serve`. An issue that verifies a page through the viewer names the serve route that reaches the page. For a page under `docs/`, name the root serve. For a page in any other directory, name the directory route. The directory route is one `mkdocs.yml` with `docs_dir` set to the directory that holds the page. The Local Markdown Viewer section of docs/cli.md holds the directory route.
- The `hunk session` verbs read and annotate a live diff review session: `list`, `get`, `context`, `review`, `navigate`, `reload`, `comment add`, `comment apply`, `comment list`, `highlight add`, and `highlight clear`. The user layer allows each session verb. The destructive verbs (`comment rm`, `comment clear`, `daemon restart`, `feedback`) and the TUI commands (`diff`, `show`) hold no rule, so each call of them stops at a prompt. The hunk-review skill holds the command forms.
- The qmd index rules and the zat command form sit in the search skill, beside the search procedure.
- If a tool is missing from the environment, report it. The global denies of `claude.nix` sit in docs/agent-context.md.

## STRUCTURE

```
genixis/
├── flake.nix                # Outputs: checks, darwinConfigurations, devShells, formatter, homeConfigurations, nixosConfigurations, packages
├── home.nix                  # Home Manager base (stateVersion, standalone homeDirectory fallback)
├── agenix-rules.nix           # agenix public keys
├── common/                    # Modules shared across hosts — see flake.nix's module lists for which file goes where
├── lib/                       # Non-module helpers that modules import (no host lists it, so expandModules never loads it)
│   ├── checks.nix             # the gate and report check derivations of the workflows (docs/ci.md)
│   ├── dispatcher-instances.nix  # the one list of the dispatcher instances; the dispatcher module, the sandbox tier, and the leg-units check generate their units from it
│   ├── glyphs.nix             # the one list of the powerline glyphs; tmux and starship draw their caps and arrows from it
│   ├── host-toplevels-broken-target.nix  # the throwing import target of the teeth fixture of the host-toplevels check (lib/checks.nix)
│   ├── keymap.nix             # the one list of terminal bindings; tmux, wezterm, and fish derive their bind lines from it
│   ├── oci-containers.nix     # the shared shapes of the container modules: the media id pair, its environment, and the arr pair builder
│   ├── project-cd.nix         # the fish cd stub that fish.nix and project.nix write around the project binary
│   ├── project-package.nix    # buildGoModule of the project tool (also the flake check, so go test runs on the runner)
│   ├── read-local.nix         # the one read of the machine-private local.nix files of docs/flake.md
│   ├── syncthing.nix          # Syncthing devices + folders (shared by the NixOS and Home Manager modules)
│   └── user-module.nix        # the optional load of users/<name>.nix for the home of one user
├── modules/
│   ├── hardware/               # cachyos-kernel, windows-dual-boot (desktop), user-slice-memory, watchdog, zram (services)
│   ├── programs/cli/           # One .nix per CLI tool, loaded on every platform
│   ├── programs/darwin/        # macOS-only Home Manager extras
│   ├── programs/gui/           # GUI apps (macOS, and NixOS with local.gui = true)
│   ├── programs/nixos/         # NixOS-only Home Manager extras
│   ├── services/                # backup/ (backup set timer), dispatcher/ (factory loop), sandbox-tier.nix (leg bounds and proxy), reticulum.nix, syncthing.nix, tailscale/
│   └── virtualisation/
│       ├── podman.nix           # backend config + daily autoPrune
│       └── oci-containers/      # self-hosted services, one subdir per group
├── users/                       # optional per-user Home Manager overrides (users/<name>.nix, loaded if present)
├── disk-layouts/                # disko partitioning templates
├── threads/                     # the thread store: one directory of markdown per coordination record (docs/threads.md)
└── docs/                        # the documentation tree; see The docs tree below
```

docs/ holds the documentation tree of the repository. docs/design.md holds the repository-wide design criteria, and each topic file holds the criteria of its topic. Each file of the tree is named in the section below.

## The docs tree

Reference text of this repository lives in docs/. Read a file only when the task needs it. A session loads the index first.

Each checkout holds its own qmd index under `.qmd/`. The search skill holds the index procedure and the query grammar.

One file holds one topic, and each criterion lives with the concept that it governs. The Criteria Map of docs/design.md names the criteria of each topic file.

- `docs/design.md` — the repository-wide criteria and the map to the topic files.
- `docs/audit.md` — the records of the nine audit passes of campaign A: machine input, method, findings, and dispositions.
- `docs/flake.md` — the flake outputs and the module loading.
- `docs/secrets.md` — the key channels, the tokens, and the secret inventory.
- `docs/keymap.md` — the modifier layers, the transport chain of the chords, and the conflict checks.
- `docs/terminal-aesthetic.md` — the rules of the four terminal surfaces and the frame.
- `docs/cli.md` — the shell, the editor, the plain-word commands, and the tmux server of Darwin.
- `docs/project.md` — the project binary and the ide window.
- `docs/threads.md` — the thread store: the format of a thread and the commands of the store.
- `docs/campaigns.md` — the campaign store: the artifact of a campaign branch, the commands of the store, and the Store Law.
- `docs/agent-context.md` — the settings layers, the plans, the answers of the forge hook, and the command inventory.
- `docs/containers.md` — the container groups, the services, and the reverse proxy.
- `docs/services.md` — the dispatcher loop, the tailnet, the sync, the naming chain of the forge, and the spawn-storm resilience layers.
- `docs/backups.md` — the backup set of the agent state and the forge data, with the check of a restore.
- `docs/ci.md` — the workflows, the runner, and the templates of the forge.
- `docs/runbook.md` — the operating procedures of the repository, for the owner at a terminal.
- `docs/tutorial.md` — the walkthroughs, one section per lesson; the machine rebuild walkthrough comes first.
- `docs/adr/` — the decision records of the register, one file per record, named by a slug with no number.
- `docs/decisions.md` — the register index, the law of the register, and the rejected list.
- `docs/standards.md` — the standards register: one row per surface, and each row names the adopted standards of that surface and the file where each standard lives.

## COMMITS

Use [Conventional Commits](https://www.conventionalcommits.org/): `<type>(<scope>)!: <summary>`.

- **Summary:** lowercase, imperative, no trailing period. A whole subject line holds at most 72 characters.
- **Types:**
  a. `feat` — a new capability: a service, program, host, user, or option.
  b. `fix` — a correction of wrong or unsafe behavior.
  c. `refactor` — a restructuring with no behavior change (ideally identical derivations).
  d. `style` — `nix fmt` or layout-only changes.
  e. `chore` — dependency and lock bumps, removals, housekeeping.
  f. `ci` — `.forgejo/workflows/`.
  g. `docs` — AGENTS.md, docs/, README, comments only.
  h. `revert`.
- **Scope** (optional): the one thing that the commit touches. Omit it when a commit spans several things.
  a. A host: `media`, `desktop`, `darwin`.
  b. A service or container: `romm`, `caddy`, `tailscale`.
  c. A program: `fish`, `nvim`.
  d. An area: `flake`, `home`, `common`, `containers`, `agenix`.
- **Breaking (`!` + `BREAKING CHANGE:` footer):** use it for anything that needs a manual step on the next rebuild. Examples: data migration, re-login, file cleanup. Its footer says what to do.
- **Body:** explain *why*, and anything that the diff does not show. Use one topic for each commit. Each commit must evaluate on its own.
- No probe content reaches a commit. A person answers the permission prompt of a probe. An allowlist entry, a nix store path, a temporary test command, or an edit of `AGENTS.md` or of a settings file does not answer it.
- The CI bot commit `chore: update flake inputs` already fits this standard. Leave it as it is.

## COMMANDS

```bash
nix fmt                                                          # Format all .nix files
nix fmt -- --ci                                                  # Check formatting (matches CI)
nix flake check --impure                                        # Validate (matches CI)
nixos-rebuild switch --impure --flake .#${ROLE}                  # Apply NixOS + Home Manager (local checkout)
sudo darwin-rebuild switch --impure --flake .#${HOSTNAME}        # Apply macOS + Home Manager (local checkout)
home-manager switch --impure --flake .#${USERNAME}                # Standalone Home Manager, non-NixOS only
nix build .#nixosConfigurations.${HOSTNAME}.config.system.build.toplevel   # Dry build
nix eval .#nixosConfigurations.${HOSTNAME}.config.networking.hostName   # Evaluate any flake attribute
nix eval --raw .#darwinConfigurations.m2pro-mbp.system.drvPath   # Evaluate Darwin (flake check skips it)
nix repl .#nixosConfigurations.<host>.config                     # Debug interactively
nix flake update                                                 # Bump all inputs
```

Fish functions `rebuild` and `rehome` (see docs/runbook.md) do the same against `git+https://forgejo.local.jracon.xyz/jracon/genixis` instead of `.`. They are for machines without a local checkout.

Sometimes the forge does not answer within 3 seconds (for example in WSL while the Windows host is on the work VPN). Then the functions fall back to the GitHub mirror, `git+https://github.com/jracon/genixis`. They also override the `themes` input with its mirror `git+https://github.com/jracon/themes` at the locked revision.

Use `git+https://`. Never use `github:` refs. They resolve through the rate-limited, unauthenticated GitHub API.

You must `git add` new files before the flake can see them.
