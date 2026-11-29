---
created: 2026-11-13
status: accepted
---
# The gate enforces two writing rules of the documentation tree

Record 27 of the register. The index of the register sits in docs/decisions.md.

27. The gate enforces two writing rules of the documentation tree. Made: 2026-11-13, issue 355, item M7, campaign M of issue 350.

## Context

record 19 deferred the style sweeps of the gate. Campaign M of issue 350 carries the two writing rules that name exact character shapes, so a machine check of them allows one reading only.

## Decision

the documentation check of the gate rejects a citation with a line number and a sub-list item that is not lettered, in every file of docs and in AGENTS.md, with docs/decisions.md exempt because its register is append-only. This record reopens the style-sweep deferral of record 19: the two rules that a fixed pattern checks are enforced, and each further writing rule stays deferred until it holds a machine-checkable form.

## Options that lost

the full house style in the gate, because most writing rules need a judgment of style; no sweep, because a rule without enforcement drifts (issue 350, Principle 1).

## Consequences

docs/ci.md names the two rules in the step list of the gate.

## Status

accepted.

## Reopens

a writing rule that no fixed pattern can check.
