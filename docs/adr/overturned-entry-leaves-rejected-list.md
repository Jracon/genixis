---
created: 2026-11-28
status: accepted
---
# An overturned entry leaves the rejected list

A record of the register, made 2026-11-28. The index of the register sits in docs/decisions.md.

Made: the owner, 2026-11-28, issue 723, the Unit 1 sitting of campaign #721. The body of the issue holds the words of the owner: "overturned rejections should be removed, because they lead only to confusion."

## Context

rejected entry 5 of docs/decisions.md banned architecture diagrams. The record docs/adr/architecture-diagrams-allowed.md amended the entry on 2026-11-23, and the entry stayed in the list with its amendment note. docs/cli.md took the entry as standing law after pull request 670 landed a mermaid fence in docs/services.md. The original rationale then lived in two homes, the entry and the context of the record. Documentation Law item 9 of docs/design.md states that one source holds each fact.

## Decision

a rejected entry that an amendment overturns is removed from the rejected list when its supersession record lands. The supersession record carries the original rationale in its context, so the entry text lives on in the record and in the forge history.

## Options that lost

the amended entry with its note, because the owner ruled the confusion risk out and the stale sentence of docs/cli.md shows the risk realized. A rewrite of the entry in place, because register text moves by record and the removal rule needs its own record.

## Consequences

rejected entry 5 leaves the rejected list in the commit that lands this record. Each later amendment removes the entry that it overturns. The forge history keeps each removed entry, and the supersession record keeps its rationale.

## Status

accepted.

## Reopens

the owner rules that the rejected list keeps each removed entry in the file.
