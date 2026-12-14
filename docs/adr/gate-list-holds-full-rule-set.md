---
created: 2026-12-14
status: accepted
---
# The gate list holds the full rule set

A record of the register, made 2026-12-14. The index of the register sits in docs/decisions.md.

Made: the worker leg of issue 946, inside the brief of the issue. The owner rules the register at the merge of the pull request of the issue (Readiness F of the issue).

## Context

The step list of docs/ci.md names each step of the pull request gate. Documentation Law item 1 binds the list to Simplified Technical English with the writing skills (docs/design.md). The full rule set of the technical-english skill holds the word limits: 20 words for an instruction sentence and 25 words for a description sentence. The review of pull request 944 flagged item 33 (issue 946): its opening sentence holds 80 words. Each standing item shares the shape of long chained spans. The gate enforces two writing rules alone, and each further writing rule stays deferred until it holds a machine-checkable form (docs/adr/gate-writing-rules.md). No record named the register of the gate-list items, so review held no word-limit rule for the list.

## Decision

Each item of the step list of docs/ci.md follows the full rule set of the technical-english skill. The word limits of that set bind each sentence of each item, and the gate list holds no register of its own. Each new or edited item complies at once, and the section intro of docs/ci.md names this record. The standing items keep their wording until the migration of issue 948 rewrites them, in the pattern of the comment register (docs/adr/comment-register-by-function.md).

## Options that lost

A register of their own with no word limits lost, because it licenses the long chained spans that the review of pull request 944 flagged. The fluency sentence of the skill forbids long chains of clauses, and the word limits serve the one-reading law (issue 946). A register of their own with higher limits lost, because it adds machinery that no criterion asks for (docs/design.md, Stance 12). The sentence-rule core as their register lost, because it holds the same word limits and drops word-choice rules that keep one reading. The rewrite of every standing item in the pull request of this record lost, because one review cannot hold a rewrite of 33 citation-dense items. The migration rides issue 948, the pattern of the comment register.

## Consequences

Each new or edited gate-list item follows the word limits at once, and review carries the register, because the gate holds no word-count row. Item 33 complies from this record on: the pull request of this record rewrites it. The standing items 1 to 32 wait for the migration of issue 948. A review that passes a long item repeats the finding of pull request 944. This record rules the step list alone. The scheduled-reports list and the other prose of the docs tree stay under Documentation Law item 1 as before.

## Status

accepted.

## Reopens

the owner rules a register of their own for the gate list, or a machine-checkable form of the word limits reaches the gate.
