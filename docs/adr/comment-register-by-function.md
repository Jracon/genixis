---
created: 2026-12-04
status: accepted
---
# The comment register follows the function of the sentence

A record of the register, made 2026-12-04. The index of the register sits in docs/decisions.md.

Made: the owner, 2026-12-04, issue 793. The readiness line C of the issue holds the ruling: explanation in plain English, instruction and provenance in the full rule set, with no assumption of repeat readers.

## Context

Repository practice wrote each code comment and docstring under the full rule set of the technical-english skill (modules/programs/cli/claude/skills/technical-english/SKILL.md). The skill scoped itself to instructions to agents, and no text of the repository stated the register of a comment sentence. A comment most often explains, and two rules of the full set harm explanation. The rule against hedge words forces false certainty, and a description of incomplete knowledge needs words such as "usually" and "probably". The rule of one word for one meaning flattens prose into a dialect: the docstring of label_write in modules/services/dispatcher/dispatcher.py writes "The answer of True names the write that landed", and a plainer sentence carries the same fact. At the same time, a comment sentence can instruct: the interface comments of modules/programs/cli/project/internal/backend/backend.go write "the caller must guard force behind its own gates", and a plain-English rule alone would leave such a sentence open to two readings that cause two different actions.

## Decision

The register of a comment sentence follows the function of the sentence. A comment sentence that explains reads as conventional English under the sentence-rule core of the technical-english skill. A comment sentence that instructs, rules, or states a contract keeps the full rule set of that skill, until a line-by-line provenance layer carries each ruling, and that layer records its rulings in the full rule set. The deciding test places a sentence in one register: when two readings of a sentence cause two different actions, the sentence follows the full rule set, and when two readings cause one slower read, the sentence follows the sentence-rule core. The skill states the test once, in its Scope section, beside the named sentence-rule core. The rule line of the global instructions names the boundary (modules/programs/cli/claude/CLAUDE.md). The criterion lives in the Documentation Law of docs/design.md, and AGENTS.md points at it in one line. The review path of the factory skill names the deciding test (modules/programs/cli/claude/skills/factory/SKILL.md).

## Options that lost

The full rule set for every comment, the practice before this record, because it falsifies each statement of incomplete knowledge and costs the first-contact reader fluency, and the owner rejected it on 2026-12-04. Plain English for every comment with no island of the full rule set, because a sentence that instructs loses the one-reading property before a provenance layer exists. The wait for the provenance layer with no register law in the meantime, because each new comment would hold no register rule for an unknown time, and the correct end state does not serve the present.

## Consequences

Each new comment sentence follows its register from this record on, and standing comments keep their wording until their migration rewrites them. Two readability issues that follow this record carry the migration, one for the dispatcher and one for the project tool, as style commits per module, and this record settles the register before those issues restructure each codebase. A sentence that sits between explanation and instruction can draw a dispute, and the deciding test settles it by the readings that it allows. Text that agents read keeps the full rule set and the one-reading law of the Documentation Law, and the sentence-rule core governs comment sentences alone. The sentence-rule core and the deciding test live in the technical-english skill, so each project that the skill reaches holds the same register law with no copy of its own.

## Status

accepted.

## Reopens

the provenance layer lands and takes each ruling of a comment sentence, or the owner withdraws the ruling of 2026-12-04.
