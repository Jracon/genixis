---
created: 2026-12-11
status: accepted
---
# The overlay tier bounds the writes of each leg

A record of the register, made 2026-12-11. The index of the register sits in docs/decisions.md.

Made: the owner, 2026-12-11, issue 827, the agent branch flow of the loop. The tier is security spine, so the owner reviews the templates line by line (docs/adr/spine-work-by-agents.md).

## Context

The write carve-out of the leg template of the sandbox tier named the whole project root (modules/services/sandbox-tier.nix), so a leg wrote the live tree: the main checkout, every sibling worktree, the leg state of every leg, and the project memory. ProtectSystem=strict and ProtectHome=tmpfs held the bounds outside the project root, and no layer below the permission rules separated the writes of one leg from the tree that the owner and the other legs share. Issue 826 carries the record that the permission layer alone gated each tracked-file edit of a headless leg.

## Decision

Each leg runs its file writes through one copy-on-write layer. The leg template mounts one overlay at the view path of the per-leg layer directory before its session starts. The view entry of BindPaths binds the overlay over the project root. The lowerdir is the shared tree. The upperdir and the workdir sit in the per-leg layer directory below `~/.leg-overlay`, a root of its own beside the cache carve-out (modules/services/sandbox-tier.nix, legOverlayMounts, issue 866). The per-leg state of the branch stays a deliberate hole in the overlay, because the dispatcher and the leg share it. The state entry of BindPaths binds the real state directory over the view path of the overlay. The request file, the spawn streams, the harness config directory with the transcripts, and the agent socket keep their writable route to the host. The dispatcher prepares a fresh layer after the pre-spawn stop of each spawn, reconciles the shared tree of the branch with the forge before the layer mounts, removes the layer at the teardown of the leg, and prunes the layers of branches whose leg unit is inactive (modules/services/dispatcher/runtime.py). The reconcile removes the worktree of the branch from the shared tree and moves the local branch ref to its origin ref, wherever the origin ref holds the newer tip. The push and the reviewed pull request stay the only route through which a write of a leg survives (standing principle 6 of issue 74).

## Options that lost

The microVM tier, the deferred fallback of docs/adr/sandbox-tier-nixos-only.md, because one virtual machine per leg adds a memory floor and the host crossed its memory wall at sixteen GiB once (issue 672), while the overlay adds no floor. Narrowing ReadWritePaths to the worktree of the leg alone, because the worktree shares the git directory and the leg state root with the clone, so the bound stays partial. A second git clone per leg instead of a kernel overlay, beside the rejected copy-on-write clone of this register, because a second tree doubles the disk of the project and moves the reconcile of refs and objects into git, where the kernel overlay gives one view of one tree. No change, because the write carve-out then stays the whole project root and the permission layer stays the only bound inside it.

## Consequences

A write of a leg that no push carried dies with the leg, by design. A crashed leg loses its uncommitted working tree, and the warm-up of the tier loses the uncommitted changes of a pre-overlay worktree once, at the first spawn of its branch; the commits of a pre-overlay branch stay on their local ref, and the reconcile keeps a local ref that holds the origin tip or more. Both templates carry the empty capability set and the plain service filter (modules/services/sandbox-tier.nix). The mounts run through plus-prefixed control lines in the namespace of the manager, so no process of a unit mounts (docs/adr/overlay-mounts-through-the-manager-namespace.md). The uid switch of the session strips every capability, and NoNewPrivileges gives no way back. The leg-units check guards the mounts and their bounds (lib/checks.nix). The checkout-overlay control of the probe harness quotes the layer beside the other controls (modules/services/dispatcher/sandbox-probe.py). The dispatcher reconciles the shared tree at every spawn, so a hand session of a person on the same branch as a spawned leg loses its worktree to the reconcile of the spawn: the loop and a person do not share a branch while both work it.

## Status

accepted.

## Reopens

a kernel or a file system of the host that refuses the overlay mount of the template, or a leg whose ordinary flow the overlay view breaks and the dispatcher cannot repair.
