# decisions

Register index of the repository: the law of the register, one index line for each record under docs/adr/, and the rejected list. Each record states a decision that stands, each alternative that lost, and the event that reopens it.

## Law of the Register

1. A record is one file under docs/adr/, named by a slug with no number. The record is appended, never rewritten. A supersession takes the place of the record that it replaces and names what it replaced, because the forge keeps the history.
2. A new record adds its file and one line of this index in the same commit.
3. When a review question settles the reason for a decision, the pull request that relies on the reason adds the record in the same commit (issue 199).
4. Workaround records live in the topic file of the concept that they serve, and docs/design.md holds the discipline. This file holds the index and the rejected list.

## Records

- 2026-11-06 - forge-naming-chain: The naming chain of the forge — docs/adr/forge-naming-chain.md
- 2026-11-07 - docs-tree-rebuild-campaign: The rebuild campaign of the docs tree — docs/adr/docs-tree-rebuild-campaign.md
- 2026-11-09 - scratch-description-files: A description file of the forge commands stays under the scratch directory — docs/adr/scratch-description-files.md
- 2026-11-09 - merge-before-review-deviation: Merge before review stays a rare deviation — docs/adr/merge-before-review-deviation.md
- 2026-11-09 - writing-skill-verification: The writing skill was verified against the licensed specification — docs/adr/writing-skill-verification.md
- 2026-11-09 - attribution-lines: The attribution lines stay — docs/adr/attribution-lines.md
- 2026-11-09 - issue-152-closed-as-cut: Issue 152 closed as cut — docs/adr/issue-152-closed-as-cut.md
- 2026-11-09 - stale-allow-rules-in-stage-5: The stale allow rules decision lives in stage 5 — docs/adr/stale-allow-rules-in-stage-5.md
- 2026-11-09 - probe-rule-from-the-machine: The probe rule came from the machine — docs/adr/probe-rule-from-the-machine.md
- 2026-11-11 - no-session-worktree-entry: An agent session never enters a worktree — docs/adr/no-session-worktree-entry.md
- 2026-11-11 - entity-edits-on-ask-list: Entity edits, closes, and reopens stay on the ask list — docs/adr/entity-edits-on-ask-list.md
- 2026-11-11 - project-tool-plan-tokens: The plan decisions of the project tool — docs/adr/project-tool-plan-tokens.md
- 2026-11-11 - issue-123-closed-as-dropped: Issue 123 closed as dropped — docs/adr/issue-123-closed-as-dropped.md
- 2026-11-11 - agent-knowledge-repo-and-forge: Agent knowledge lives in the repository and on the forge — docs/adr/agent-knowledge-repo-and-forge.md
- 2026-11-11 - criteria-live-at-concepts: Design criteria live at their concepts — docs/adr/criteria-live-at-concepts.md
- 2026-11-11 - agents-merge-no-pull-request: Agents merge no pull request — docs/adr/agents-merge-no-pull-request.md
- 2026-11-11 - pending-verdict-workaround-records: A workaround record can carry a pending verdict — docs/adr/pending-verdict-workaround-records.md
- 2026-11-11 - glue-novel-boundary: The boundary of glue and novel work — docs/adr/glue-novel-boundary.md
- 2026-11-11 - socratic-contract: The Socratic contract for novel work — docs/adr/socratic-contract.md
- 2026-11-12 - named-documentation-conventions: Named documentation conventions — docs/adr/named-documentation-conventions.md
- 2026-11-13 - no-load-bearing-docs-interface: No documentation file is load-bearing for an interface — docs/adr/no-load-bearing-docs-interface.md
- 2026-11-13 - deep-homes-of-subsumed-products: Deep homes of subsumed products — docs/adr/deep-homes-of-subsumed-products.md
- 2026-11-13 - one-record-shape: One record shape for workaround and register records — docs/adr/one-record-shape.md
- 2026-11-13 - earlier-records-clause-scope: The scope of the earlier-records clause of docs/adr/one-record-shape.md — docs/adr/earlier-records-clause-scope.md
- 2026-11-13 - merge-policy-of-the-loop: The merge policy of the loop — docs/adr/merge-policy-of-the-loop.md
- 2026-11-13 - gate-writing-rules: The gate enforces two writing rules of the documentation tree — docs/adr/gate-writing-rules.md
- 2026-11-13 - adr-directory-for-the-register: An adr directory for the register — docs/adr/adr-directory-for-the-register.md
- 2026-11-16 - spine-image-pins: Exact image versions for the four spine services — docs/adr/spine-image-pins.md
- 2026-11-16 - standing-basis-ruling: The standing basis ruling for repository-internal work — docs/adr/standing-basis-ruling.md
- 2026-11-17 - floor-and-ceiling-of-agent-rules: The floor and ceiling of agent rules — docs/adr/floor-and-ceiling-of-agent-rules.md
- 2026-11-18 - stale-tea-comment-rules-removed: The stale tea comment rules are removed — docs/adr/stale-tea-comment-rules-removed.md
- 2026-11-18 - remote-only-wezterm-window-layer: The remote-only WezTerm window layer — docs/adr/remote-only-wezterm-window-layer.md
- 2026-11-18 - file-tree-current-tab-only: The file tree shows in the current tab only — docs/adr/file-tree-current-tab-only.md
- 2026-11-19 - agent-wake-command: The agent wake command narrows the self-trigger rule — docs/adr/agent-wake-command.md
- 2026-11-19 - windowed-watch-command: The windowed start is its own command — docs/adr/windowed-watch-command.md
- 2026-11-19 - commands-only-triggers: Plain prose starts nothing on the loop — docs/adr/commands-only-triggers.md
- 2026-11-19 - no-rotation-cadence: No rotation cadence for tokens and keys — docs/adr/no-rotation-cadence.md
- 2026-11-19 - no-flakes-entry-point-cut: The no-flakes entry point is cut — docs/adr/no-flakes-entry-point-cut.md
- 2026-11-19 - sandbox-tier-nixos-only: The sandbox tier builds on NixOS only — docs/adr/sandbox-tier-nixos-only.md
- 2026-11-19 - interface-layer-narrows-to-the-bot: The interface layer narrows to the bot — docs/adr/interface-layer-narrows-to-the-bot.md
- 2026-11-20 - window-session-words-ride-the-forge: Window-session words ride the forge entity — docs/adr/window-session-words-ride-the-forge.md
- 2026-11-20 - spine-work-by-agents: Spine work moves to the agents — docs/adr/spine-work-by-agents.md
- 2026-11-23 - architecture-diagrams-allowed: Architecture diagrams allowed where a structure outgrows prose — docs/adr/architecture-diagrams-allowed.md
- 2026-11-25 - status-label-edges: The status labels drive the loop beside the commands — docs/adr/status-label-edges.md
- 2026-11-28 - overturned-entry-leaves-rejected-list: An overturned entry leaves the rejected list — docs/adr/overturned-entry-leaves-rejected-list.md
- 2026-11-29 - register-index-no-record-numbers: The register index carries no record numbers — docs/adr/register-index-no-record-numbers.md
- 2026-11-29 - structure-view-per-subsystem: A structure view for each subsystem of agent-written code — docs/adr/structure-view-per-subsystem.md
- 2026-11-29 - fielded-record-layout: A fielded layout for the register records — docs/adr/fielded-record-layout.md

## Rejected

A record of the nos, so a later session does not raise them again. Deferred items live in the topic file of their concept. Sources: issue 74 and issue 166.

1. Rejected permanently: the copy-on-write clone per agent, and the path remote. Tangled returns only when it has private repositories, branch protection, scoped agent auth, issue events, and a CLI. Buzz returns as a component when its approval gates and its outbound hooks are finished.
2. Rejected tool classes:
   - Orchestrators and governance layers, because the loop is continue-build.
   - Trackers and spec frameworks, because the forge is the tracker.
   - Routers and account managers, because plans and identities are declarative and a proxy is a new trust surface.
   - Git workflow tools, because the project binary owns the workflow.
   - Desktop apps and voice, because the terminal is the interface.
3. A tool enters the repository only when the phase that needs it starts, and after its probe passes.
4. Rejected permanently: a changelog, because the forge history and the decision register serve every consumer of one. Source: the structure window of issue 332, 2026-11-12.
