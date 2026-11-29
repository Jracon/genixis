---
created: 2026-11-29
status: accepted
---
# A structure view for each subsystem of agent-written code

A record of the register, made 2026-11-29. The index of the register sits in docs/decisions.md.

Made: the owner, 2026-11-25, issue 675, stated in the dispatcher review window of 2026-11-25. The body of the issue holds the words of the owner: "Not just for the dispatcher though. This should be something applicable to all agent-written human-reviewed code."

## Context

the factory loop writes code in every subsystem of the repository, and the owner reviews and merges each change. Each review reconstructed the structure of the touched subsystem by hand: what runs when, and what relies on what else. The dispatcher carried this structure in one file, modules/services/dispatcher/dispatcher.py. The file held 3306 lines at the filing of the issue, and 4799 lines at the sweep re-check of 2026-11-27, comment 7930 of the issue. The gate rows of lib/checks.nix gate format, lint, and analysis per surface, and no row and no docs file carried a structure view. Each subsystem needed its own review window before a review could start, and the expectation sat on no record that an agent reads.

## Decision

agent-written code in a subsystem carries and keeps the structure view of that subsystem. The view states what runs when, and what relies on what else. The view lives beside the subsystem that it describes, in the topic file or the deep reference of the subsystem. The review of a change reads the view before the diff. A change that adds, removes, or re-routes an event or a dependency updates the view in the same pull request. The criterion lives in the Layering and Trust section of docs/design.md. The worker role of the factory skill (modules/programs/cli/claude/skills/factory/SKILL.md) names the view that its change touches, and the pull request links it. A worker on a subsystem with no view parks on the question, and the park names the missing view. Instances: the end-to-end view of the loop in docs/services.md, drawn under issue 639 and pull request 670, is the view that stands at this record. Issue 673, the event-state map of the dispatcher deep reference, is the first instance drawn under the rule.

## Options that lost

the rule only in the worker role of the factory skill, because the repository-wide criteria live in docs/design.md, and the worker step points at the criterion. A structure view per pull request, because the view of a subsystem is stable across changes, and per-change views drift and duplicate. The view only in the body of each pull request, because the view lives beside the subsystem that it describes, and the pull request links it.

## Consequences

each subsystem that holds agent-written code and no view holds a gap, and the next worker leg on it parks on the question until the view lands. Each change that re-routes a subsystem carries the view update beside the code change. The reviews of the loop read the views before the diffs, so no review window reconstructs a subsystem by hand. The instances land outside this record, one issue per subsystem.

## Status

accepted.

## Reopens

the owner withdraws the criterion, or the authorship scheme of docs/design.md changes so that agents write no code that a person reviews.
