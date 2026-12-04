---
created: 2026-11-29
status: accepted
---
# The register index carries no record numbers

A record of the register, made 2026-11-29. The index of the register sits in docs/decisions.md.

Made: the owner, 2026-11-28, issue 726, the Unit 1 sitting of campaign #721. The body of the issue holds the words of the owner: "if we are no longer numbering things, I see no reason for a discrepancy."

## Context

docs/adr/adr-directory-for-the-register.md moved the register to one file per record and ended the number sequence at record 27. Its number-mapping sentences kept the numbers alive in the index after the split: each of the twenty-six index lines of the earlier records carried its number as a prefix, and one clause above the list explained the numbers. The record bodies keep their numbers, because a record file is appended and never rewritten, so the index and the record bodies disagreed on each earlier record.

## Decision

the index lines carry no number prefixes, and the clause above the list is removed. This record takes the place of the number-mapping sentences of docs/adr/adr-directory-for-the-register.md, the sentences that keep the numbers of the earlier records in the index and that map each number to its file. A number citation of the forge history resolves through the git history of docs/decisions.md, which keeps each number prefix beside its line. The other content of the superseded record stands: one file per record, the slug names, the index line as the append anchor, and the one-read reason of the index. A citation of a record names the record file, and each tree file outside docs/adr/ that cited a record by number names the record file from this change.

## Options that lost

the numbers and the clause as they stood, because the owner ruled the discrepancy out, and the mapping served the old citations of the forge, which the git history of the index keeps. A continuous renumber from 1, because numbers were the defect that moved the register to one file per record (docs/adr/adr-directory-for-the-register.md).

## Consequences

the index lists each record by its title and its path. The record bodies keep their numbers as history. The index title that cited a record by number names the cited record by its file. A reader that meets a number citation in the forge history reads the git history of docs/decisions.md for the index line that carried the number.

## Status

accepted.

## Reopens

the owner rules that the index carries record numbers again.
