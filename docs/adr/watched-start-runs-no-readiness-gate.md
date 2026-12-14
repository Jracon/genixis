---
created: 2026-12-08
status: accepted
---
# The watched start runs no readiness gate

A record of the register, made 2026-12-08. The index of the register sits in docs/decisions.md.

Made: the owner, 2026-12-08, issue 851. The issue holds the defect, the goal, and each alternative that lost.

## Context

the dispatcher ran the readiness gate before the worker start of every command comment, so a `/watch` comment took the same gate as a `/loop` comment. The incident of 2026-12-08 on issue 745 showed the defect: the owner wrote `/loop` and then `/watch`, the gate parked the issue twice with the same park comment, and no session started while the owner sat ready to answer prompts in the view window. The windowed route exists so that a person answers the prompts of a leg live (issue 470), and the readiness gate exists because a plain leg runs unattended (the factory skill, The readiness protocol). A watched leg is not unattended.

## Decision

the watched start of the worker role runs no readiness gate. A `/watch` comment on an open issue whose branch holds no open pull request starts the windowed worker whatever the Readiness lines hold, and no park comment lands before the session. The prompt of the windowed worker names the unrun gate: before the leg works the issue, it asks one question in the session for each Readiness class that holds no answer, it waits for the typed answer of the owner, and it folds each answer into its Readiness line in the body of the issue under the ownership rule of the refinement role. The typed answers ride the forge under the provenance rule of issue 563. When the owner ends the session with no answer, the park comment of the windowed park rule lands. The plain starts keep the gate: the `/loop` comment, the ready-status edge, the plain comment on a needs-owner issue, and the wake.

## Options that lost

keeping the gate before the watched start, with the classes answered on the issue first, because the windowed route exists for live answers of the owner, and the park blocked the one start that a person attended. Asking the classes only at the first mid-run park, because the leg would start work on a brief that no class proved, and the first park can sit deep in the run. A status label that marks the watched variant, because no status edge carries the windowed variant: a label names no permission mode (machine decision 26 of dispatcher/README.md).

## Consequences

`queue_issue_leg` of events.py skips `readiness_gate` when the start is windowed, so the webhook path and the poll fallback share the exemption. The windowed worker prompt carries the readiness ask, and the hand route prints it with `prompt worker N watch`. The windowed nudge leg keeps no readiness ask, because it continues work that a ready brief started. The reference of the dispatcher, the factory skill, and docs/services.md name the rule.

## Status

accepted.

## Reopens

the owner rules that a watched start must prove its brief before the session, or a second command of the loop needs its own gate exemption.
