---
created: 2026-12-22
status: accepted
---
# A campaign branch holds the campaign store

A record of the register, made 2026-12-22. The index of the register sits in docs/decisions.md.

Made: the owner, 2026-12-21, issue 1006, the working session whose design the body of the issue carries.

## Context

Cross-issue sequencing had no home: dependencies were push-only and one hop, no pull-side check existed, and the shape of a multi-issue effort sat scattered across the bodies of its issues (issue 1006, Problem). The loop needed one reviewed artifact that names the graph, and the artifact needed a home: the tracked tree of the default branch, the forge, or a branch of its own.

## Decision

One campaign is one branch, ai/campaign-<slug>, that holds campaign.json and its generated view campaign.mmd at the root. The git history of the branch is the audit log: every mutation of the graph is one named, revertible commit, and a re-plan lands as a push, so a reader of the sweep reads the artifact from the fetched tip of origin at spawn time and never reads a stale plan. The artifact holds intent only; live state stays on the forge. The campaign store inverts one rule of the thread store on purpose: the sweep of the dispatcher reads this store and drains the graph through the standing gates, where no tool of the loop runs a step on a thread (docs/threads.md, Store Law item 3). The store verbs write files only, and the caller commits (docs/campaigns.md).

## Options that lost

The threads tree of the default branch, because routing data would ride every checkout and every re-plan would ride a pull request to the default branch, so the loop and the record tree block each other. The body of a tracking issue, because a body task list carries no edges, no semantics, and no reviewable re-plan. The native dependencies of the forge alone, because they carry one semantics, no campaign scope, and no versioned review of a graph edit (issue 1006, Alternatives 1 and 4; no numbered alternative of that issue names the threads tree).

## Consequences

The flake check validates the campaign file at the root of whatever branch runs the gate, fails on the findings of the store, and fails when the committed view and the data disagree, so a campaign branch cannot drift through its own gate (lib/checks.nix). The merge of a campaign artifact stays with the owner. Stage 2 of issue 1006 wires the sweep of the dispatcher to the artifact, and stage 3 adds the promotion door and the mutation bound.

## Status

accepted.

## Reopens

A second consumer that needs the graph inside the tracked tree of the default branch, or a forge delivery kind for dependency changes that makes the branch audit log redundant.
