# standards

The standards register of the repository: one row per surface. Each row names the adopted standards of that surface and the file where each standard lives.

- The Nix files: the nixfmt-tree formatter (flake.nix), the deadnix row, and the statix row (lib/checks.nix).
- The Go module: gofmt (lib/project-package.nix), the go-vet row, and the staticcheck row (lib/checks.nix).
- The Python harnesses: the ruff row, the ruff-format row, the vulture row, and the basedpyright row (lib/checks.nix).
- The shell scripts: the shfmt row and the shellcheck row (lib/checks.nix).
- The Lua tree: the stylua row and the luacheck row (lib/checks.nix).
- The embedded lua of the wezterm config: the wezterm-lua row (lib/checks.nix).
- The YAML files: the yamllint row, the prettier row, and the actionlint row (lib/checks.nix).
- The Caddyfile: the caddy row (lib/checks.nix).
- The spelling of the tree: the typos row (lib/checks.nix).
- The commit subjects: the commit rules (AGENTS.md) and the commit subject script (.forgejo/scripts/check-commit-subjects.sh).
- The forge content, each body and comment of the forge: the forge-content form (the `forgejo` skill, its section The form of forge content).
- The documentation that a person reads, in every project: the reader-first principle (the `reader-first-docs` skill).
- The docs tree: the Documentation Law (docs/design.md), the drift-free prose standard (the `drift-free-prose` skill), the two gate writing rules (docs/adr/gate-writing-rules.md), and the docs row (lib/checks.nix).
- The comments of the code: the drift-free prose standard (the `drift-free-prose` skill).
- AGENTS.md: the writing rules (AGENTS.md) and the drift-free prose standard (the `drift-free-prose` skill).
- The subsystems of agent-written code: the structure view (docs/design.md, docs/adr/structure-view-per-subsystem.md).
