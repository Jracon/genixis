---
created: 2026-11-29
status: accepted
---
# A fielded layout for the register records

A record of the register, made 2026-11-29. The index of the register sits in docs/decisions.md.

Made: the owner, 2026-11-29, issue 728. The format ruling came from the Unit 1 sitting of campaign #721 on 2026-11-28. The owner words of the windowed run of 2026-11-29 on the issue, comment 8040, ruled the frontmatter rows, the empty label rows, and the index line shape, and owner comment 8041 on the issue ruled the creation-day order of the index. The owner comment of 2026-11-29 on pull request 741 ruled the path pointer off each index line.

## Context

Each record file under docs/adr/ packed every field into one paragraph after the title and the index pointer line. The fields are standing law: docs/adr/one-record-shape.md rules them, and the adr skill (modules/programs/cli/claude/skills/adr/SKILL.md) names them with no layout rule. A reader found no decision sentence and no reopen trigger without reading the whole block, and a machine read took no field out of a record. The owner ruled the format in on 2026-11-28, in the Unit 1 sitting of campaign #721. The owner words of the windowed run of 2026-11-29 on the issue, comment 8040, and owner comment 8041 on the issue ruled three further shapes: the port adds frontmatter rows to every record beside the labels; every file prints all six labels, and a field that a record never held leaves its label row with no text under it; and the index line takes the shape "{creation day} - {slug}: {summary}" in the place of the alphabetical order by slug. Each index line then ended on a path pointer to the record file. The owner asked on the pull request of this record whether a line needs its pointer, because the home of the records and the slug of the line already name the file, and ruled the pointer out.

## Decision

Each record file holds one labeled block per field of docs/adr/one-record-shape.md. The labels are Context, Decision, Options that lost, Consequences, Status, and Reopens, each as a `##` heading row, and each block holds the text of its field as one paragraph on one line. Every file prints the six labels in this order, under the frontmatter block, the title, the index pointer line, and the Made sentences. A field that the record never held leaves its label row with no text under it. The frontmatter block holds two rows: created holds the day the record names as its own, and status holds the value of the Status field. A record whose text names no day holds in created the day its text first entered the register, read from the git history of the single-file register before the split of docs/adr/adr-directory-for-the-register.md. A record whose Status field holds no text states accepted in status, because the index of docs/decisions.md holds that each record states a decision that stands. An amendment keeps its lead sentences above the labels, and each field block holds one paragraph per decision unit in order. The index lines of docs/decisions.md hold the shape "- {created} - {slug}: {summary}", ordered by the created day. Lines that share a day keep the order of the index before this change, each line keeps the summary of the index line that it reformats, and the line of a record that enters the index from this record on holds the title of the record. No line carries a path pointer: the law of the register names docs/adr/ as the home of the records, the slug of a line names the record file, and the law of the index states the derivation. The documentation check of the gate requires each record file in the index by one line that starts with the created day of the record and the slug of the file name. The port of the standing records rides this record, in the pattern of the port of docs/adr/adr-directory-for-the-register.md: it moves the held text of each field into its block with no change of wording, and the six inline delimiters of the old paragraph became the label rows, so the delimiter "Alternatives that lost:" carries the label "Options that lost" that the field list names.

## Options that lost

The one-paragraph shape as it stood, because the fields existed with no findable structure and the owner ruled the format in. A rewrite of the records with new wording per field, because the register is append-only in its content and the port moves layout alone. A layout rule in the adr skill, because the skill serves every project and the register law of this repository owns its record shape. Frontmatter rows for new records only, because the words of the owner rule them for all records. Labels only for the fields that a record holds, because the words of the owner rule one empty label row for a missing field. An alphabetical order of the index by slug, because the owner named the creation day in the place of the alphabetical order. The path pointer on each index line, because the owner ruled it out on the pull request of this record: the home of the records and the slug of the line name the file, and the pointer repeated the path on every line of the index.

## Consequences

Each record file answers a search with one label row per field, and rg -n 'Decision' docs/adr prints the label row of every record. A reader finds the decision sentence and the reopen trigger by their label rows, and a machine read takes one field out of a record by its label row. The index of docs/decisions.md holds one line per record in the new shape, ordered by the creation day, and a reader derives each record file from the slug of its line. The adr skill keeps no layout rule. The documentation sweep of the gate changes with this record: it takes each record file into the index by a line that starts with the created day and the slug of the file name, in the place of the path grep, and the writing rules of the sweep leave the record files outside their glob. Each new record follows the layout from this record on.

## Status

accepted.

## Reopens

the owner rules a further field of the record shape, or a consumer of the frontmatter needs a row beyond created and status.
