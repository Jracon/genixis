---
created: 2026-12-16
status: accepted
---
# The overlay view rides the manager namespace

A record of the register, made 2026-12-16. The index of the register sits in docs/decisions.md.

Made: the owner, 2026-12-16, issue 936, the windowed worker leg of the overlay cause.

## Context

the overlay tier of issue 827 mounted the copy-on-write layer through `!`-prefixed `ExecStartPre` lines under the belief that they stay inside the mount namespace of the unit (docs/adr/overlay-tier-per-leg.md). The loaded template of the host ran the lines, and no session ever saw the overlay: the manager of systemd 262 builds one fresh mount namespace for every process it forks for a unit, because the fork of each command calls the namespace setup on its own and the setup unshares CLONE_NEWNS per fork (src/core/exec-invoke.c and src/core/namespace.c of systemd 262), and the `!` prefix skips only the user and group credentials (systemd.service(5), Table 2). The mkdir of the first line landed in the per-unit private tmp that every fork shares, the mounts of the following lines died with their control processes, no overlay reached a session, the write bound inside the project root was the permission layer alone, and the probe harness quoted the checkout-overlay and layer-tree controls NOT HELD (issue 936).

## Decision

the overlay mounts through the `+` prefix in the namespace of the manager, which skips every bound of the unit. The mount line targets the view path of the per-leg layer directory, below the write surface of the shared tree, so the host keeps its plain project root. The view entry of `BindPaths` binds the overlaid tree over the project root of every process that the manager forks for the unit, because the sources of bind entries resolve through the root that the manager still sees (src/core/namespace.c, the chase of a bind source in apply_one_mount). The state entry binds the real leg state directory over the view path, the deliberate hole of the view. An `ExecStopPost` line with the plus prefix and the minus prefix takes the view down at the stop of the unit. The privilege drop stays with the manager: the request executor of ExecStart keeps its user, and no script of the unit holds root.

## Options that lost

the root wrapper on ExecStart that mounts in the initial process and drops to the user of the template, because the record of the start sitter already rejected it: it moves the privilege drop from the manager into a script and widens the spine (docs/services.md, the workaround record of issue 893). BindPaths lines alone with a unit option for the overlay, because systemd 262 carries no writable overlay option, and the sort order of the mount list, prefixes first with same-path dedup, leaves no way to stack a view over a root bind and keep the state bind above the view. The transient-unit property path of systemd-run, because machine decision 33 rejects it for every spawn.

## Consequences

each leg holds one overlay mount on the host at the view path of its layer for the life of its unit, and a stop that leaves the view mounted, a killed manager or a killed host, strands it: the prune of the next spawn runs as rmtree under ignore_errors, so it cannot die on the busy mountpoint, the stale view survives it, and the next start stacks its fresh overlay over the stale view, which stays on the host until a person unmounts it. The leg template carries no capability and no mount syscall group for the mounts, because the `+` lines skip every bound, and the empty capability set and the plain service filter hold every process that the bounds reach. The record of overlay-tier-per-leg names the first shape of the mounts, the `!`-prefixed lines that stage the state through the private tmp; this record replaces that mechanism, and the decision of that record, one copy-on-write layer per leg, stands.

## Status

accepted.

## Reopens

a systemd release that gives the control processes and the main processes of a unit one shared mount namespace again, or a kernel or a file system of the host that refuses the overlay mount of the template.
