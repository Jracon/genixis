---
created: 2026-12-11
status: accepted
---
# The layer tree sits outside the cache carve-out

A record of the register, made 2026-12-11. The index of the register sits in docs/decisions.md.

Made: the worker leg of issue 866, inside the brief of the issue. The tier is security spine, so the owner reviews the templates line by line and merges (docs/adr/spine-work-by-agents.md).

## Context

The overlay tier of issue 827 placed the per-leg layer tree below the cache tree of the home (docs/adr/overlay-tier-per-leg.md), and the leg template binds the whole cache tree read-write beside the project root, because the carve-out serves the caches of the tools of every leg: the go module cache and the cargo home of the template environment, the go build cache, the eval and fetcher caches of the nix CLI, and the per-worktree cache directories of the harness. The layer tree inside that carve-out stayed writable and readable by every leg of every project: one leg planted a file into the upper directory of a sibling, and the sibling saw the file in its project-root view, and one leg wrote the upper directory of a live sibling and corrupted its overlay (issue 866). Issue 866 held one candidate: narrow the cache carve-out to the toolchain caches and bind one per-leg layer directory into each unit.

## Decision

The layer tree sits in a root of its own, below the hidden directory leg-overlay of the home with one directory per project, and the leg template binds the layer directory of the unit's own leg alone into each unit (modules/services/sandbox-tier.nix, layerTreeOf and legBinds). The dispatcher prepares, prunes, and removes the per-leg directories below the same root (modules/services/dispatcher/runtime.py, LAYER_ROOT). The cache carve-out stays whole and keeps serving the caches of the tools of every leg, and the narrowing of that shared surface stays open as issue 867. The leg-units gate guards the root of the tree and the per-leg shape of the bind (lib/checks.nix), and the probe harness quotes the bound beside the checkout-overlay control (modules/services/dispatcher/sandbox-probe.py).

## Options that lost

Narrow the cache carve-out to the toolchain caches, the held candidate of issue 866, because the carve-out serves caches beyond the two toolchain homes that the template names: the go build cache, the eval and fetcher caches of the nix CLI, and the per-worktree cache directories of the harness, read live on the host services. The narrowing must enumerate every cache consumer of a leg or break the gates of the legs, and that enumeration reworks the toolchain caches that issue 866 holds out of scope, so the narrowing is its own work (issue 867). Keep the tree inside the carve-out and accept the channel, because the tier before the overlay allowed the stronger direct write to the worktree of a sibling: the channel defeated the private-layer goal of issue 827 between legs, and the read half was new, because the layer of a sibling held the uncommitted work of that leg (issue 866, rejected). One inaccessible path over the layer tree below the whole cache bind, with the per-leg layer bind nested inside it, because systemd.exec(5) states that no bind nests inside a path of InaccessiblePaths, so the per-leg bind cannot punch through an inaccessible layer tree. The layer tree below the per-leg leg state, because the leg state is a staged member of the backup set (docs/backups.md), and a layer that exists to be discarded would enter every archive.

## Consequences

A leg reaches the layer of its own leg alone: a write into the layer directory of another leg and a read of it fail inside the unit, and the layer-tree control of the probe harness quotes the bound. The leg template gains one writable bind, and the probe harness alone reads the layer through it. The overlay mount lines carry the plus prefix and run in the namespace of the manager. They resolve their paths through the root of the manager, not through the writable bind. The fail-closed bound rides the hard view entry of BindPaths and the mount line (docs/adr/overlay-mounts-through-the-manager-namespace.md). The host services never ran the overlay tier before this record, because the mount table of the leg of issue 866 named no overlay at its project root, so no layer ever lived below the old root and no migration runs. The cache carve-out stays whole: every cache below the cache tree stays shared read-write between the legs of every project, and issue 867 carries the narrowing with its enumeration probe. The tree sits outside the staged members of the backup set, as the old root did.

## Status

accepted.

## Reopens

a live layer below the old root in the cache carve-out, or a ruling of the owner that the cache carve-out narrows instead of the layer tree moving.
