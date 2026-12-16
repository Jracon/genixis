---
created: 2026-12-16
status: accepted
---
# No per-instance memory members in the backup set

A record of the register, made 2026-12-16. The index of the register sits in docs/decisions.md.

Made: the owner, 2026-12-15, issue 877. The owner words of the comment of 2026-12-15 on the issue rule the decision: "there should be no per-instance memory, but we should back it up just in case."

## Context

The dispatcher members of the backup set derive from the instance list since issue 761: each entry adds its state directory and its leg state root, so a new instance joins the set with no edit of the module. The memory member stayed a fixed path of the genixis project, so the memory tree of every other instance sat outside the set, and nothing gated the coverage of a new entry. The class of the gap was structural, the same class that issue 761 closed for the dispatcher members. Two sources pulled the coverage in opposite directions. The user instructions layer of this machine rules the project-local memory empty: the `.claude/memory` directory beside the checkouts holds nothing, and a durable fact goes into the repository or onto the forge (modules/programs/cli/claude/CLAUDE.md, docs/adr/agent-knowledge-repo-and-forge.md). Standing principle 5 of docs/services.md names memory among the agent-generated state that joins the backup set as it appears. The genixis member measured 11 KB at the design date of the backup set, so the rule and the kept state disagreed in degree (docs/backups.md).

## Decision

The memory member derives from no instance list. No per-instance memory members exist, and no later dispatcher instance adds one, because the user instructions layer rules each project-local memory tree empty. The single memory member of the genixis project stays in the set as the safety net of the owner, because the rule and the kept state disagree in degree. The module, the fixture of the restore check, and the member list of the docs tree carry this ruling (modules/services/backup/default.nix, lib/checks.nix, docs/backups.md).

## Options that lost

Derive the memory members from the instance list the way the dispatcher members derive, the first arm of the goal of issue 877, because a derivation holds the coverage of each new entry with no edit: the user instructions layer rules each project-local memory tree empty, so the derivation stages one empty tree per instance and claims a coverage that no state backs. Drop the memory member from the set, because the rule then wins in full and the set holds only state that the rule keeps: the owner words on issue 877 keep the copy of the genixis tree, and the tree held 11 KB at the design date.

## Consequences

The memory coverage of a new dispatcher instance is no gap. The instance joins the set through its dispatcher-state member and its leg-state member alone, and the memory tree of the instance stays outside the set by design. A session that writes a memory tree of another project against the rule gets no archive copy of it. The genixis member keeps its fixed path beside the derived members, and the restore fixture keeps one fixed memory entry (lib/checks.nix). The rule and the tree can keep disagreeing in degree, and the archive holds whatever the genixis tree holds at the run.

## Status

accepted.

## Reopens

the user instructions layer rules a project-local memory a durable store, or the owner withdraws the safety net of the genixis member.
