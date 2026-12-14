---
created: 2026-12-13
status: accepted
---
# The cache carve-out names the tool caches of a leg

A record of the register, made 2026-12-13. The index of the register sits in docs/decisions.md.

Made: the worker leg of issue 867, inside the brief of the issue. The tier is security spine, so the owner reviews the templates line by line and merges (docs/adr/spine-work-by-agents.md).

## Context

The leg template of the sandbox tier bound the whole cache tree of the home read-write beside the project root, because the carve-out serves the caches of the tools of every leg. The layer tree left the carve-out (docs/adr/layer-tree-outside-the-cache-carve-out.md), but the toolchain caches stayed inside it, so one leg wrote the shared cache of every other leg of every project: a file planted in a shared cache reached the toolchain of the next leg that read it, and no bound of the tier named the channel. Issue 867 held the enumeration duty: name every cache below the cache tree that a tool of a leg writes, with the command that proves each entry, before the narrowing lands.

## Decision

The carve-out names six caches, one bind per entry in the writable sets of the leg template in the place of the whole-tree bind: the go module cache below `go` (the GOPATH of the template environment), the go build cache below `go-build`, the cargo home below `cargo` (the CARGO_HOME of the template environment), the eval, fetcher, and binary caches of the nix CLI below `nix`, the eval cache of the formatter behind `nix fmt` below `treefmt`, and the per-worktree caches of the harness below `claude-cli-nodejs` (modules/services/sandbox-tier.nix, legCacheCarveOut). Every entry carries the minus prefix, because a host holds none of the directories before its first tool run outside the tier and a hard bind would stop every leg unit at its start. The read-only set gains the model cache of qmd below `qmd` (legCacheReadBind), because the query commands of the search tools of a leg read the models and no tool of a leg writes the tree. ProtectHome=tmpfs hides the rest of the cache tree, and no read bind serves it. The enumeration with its probe commands sits quoted on issue 867, the leg-units gate holds the exact set agreement between the writable sets and the suffix list with three fixtures (lib/checks.nix), and the cache-bound control of the probe harness quotes the mounts and the two writes of the bound (modules/services/dispatcher/sandbox-probe.py).

## Options that lost

Keep the whole-tree bind, because the tier before the narrowing allowed it and every cache consumer kept one shared copy: the write channel of one leg into the cache of every other leg stayed open, and no bound named it (issue 867, the problem). Bind one per-leg cache root per leg and leave the shared caches unbound, because the go and cargo caches hold gigabytes of artifacts per host and a per-leg copy multiplies that use by the number of live legs (issue 867, rejected). Bind the whole cache tree read-only with the named caches nested read-write inside it, because every read consumer of the tree would keep working with no per-tool enumeration: the tier exercises only the semantics of a bind over the tmpfs home, the nested order of a read-only parent bind under a read-write child bind rests on no reviewed line, and the read surface would grow past the enumeration to every cache of the owner's interactive tools.

## Consequences

The write surface of one leg into the cache tree names the six caches of the enumeration, and the residual sharing stays: the six stay shared read-write between the legs of every project by design, one copy per host, and a planted file in one of them still reaches the next leg that reads it. The toolchains bound the channel themselves: the go module cache and the cargo registry verify checksums against the lock files of a project, the nix caches verify store paths and hashes, the treefmt eval cache keys by tree hash, and the harness separates its per-worktree directories by path. The go entry binds no mount until a session outside the tier creates the directory, because no gate of the tier downloads go modules: the go gate of genixis builds a std-only module with the module cache untouched, proven by the probe run of the issue, and the directory holds no host state today. The model cache of qmd keeps `qmd query` working inside a leg through the read-only bind. The caches of the interactive tools of the owner, among them bat, ccusage, fastfetch, glow, the language servers, and the Hugging Face cache of semble, hold no tool of a leg and stay unbound; semble itself dies inside a leg at the proxy before it reads its cache, a gap of the egress boundary that predates this record. The cache-bound control of the probe harness requires the model cache of the host, so the oracle runs on a host that holds the qmd models. The stale probe leftovers below the cache tree, `probe-parse-root` and the `leg-overlay` root of the era before issue 866, predate this record and stay.

## Status

accepted.

## Reopens

a tool of a leg needs a cache outside the enumeration or a read path below the tree, or the owner rules the residual sharing of one of the named caches closed.
