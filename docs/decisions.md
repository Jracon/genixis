# decisions

Register index of the repository: the law of the register, one index line for each record under docs/adr/, and the rejected list. Each record states a decision that stands, each alternative that lost, and the event that reopens it.

## Law of the Register

1. A record is one file under docs/adr/, named by a slug with no number. The record is appended, never rewritten. A supersession takes the place of the record that it replaces and names what it replaced, because the forge keeps the history.
2. A new record adds its file and one line of this index in the same commit. The line names the record by its created day and its slug, and the slug of the line names the record file.
3. When a review question settles the reason for a decision, the pull request that relies on the reason adds the record in the same commit (issue 199).
4. Workaround records live in the topic file of the concept that they serve, and docs/design.md holds the discipline. This file holds the index and the rejected list.

## Records

- 2026-11-06 - forge-naming-chain: The naming chain of the forge
- 2026-11-07 - docs-tree-rebuild-campaign: The rebuild campaign of the docs tree
- 2026-11-09 - scratch-description-files: A description file of the forge commands stays under the scratch directory
- 2026-11-09 - merge-before-review-deviation: Merge before review stays a rare deviation
- 2026-11-09 - writing-skill-verification: The writing skill was verified against the licensed specification
- 2026-11-09 - attribution-lines: The attribution lines stay
- 2026-11-09 - issue-152-closed-as-cut: Issue 152 closed as cut
- 2026-11-09 - stale-allow-rules-in-stage-5: The stale allow rules decision lives in stage 5
- 2026-11-09 - probe-rule-from-the-machine: The probe rule came from the machine
- 2026-11-11 - no-session-worktree-entry: An agent session never enters a worktree
- 2026-11-11 - entity-edits-on-ask-list: Entity edits, closes, and reopens stay on the ask list
- 2026-11-11 - project-tool-plan-tokens: The plan decisions of the project tool
- 2026-11-11 - issue-123-closed-as-dropped: Issue 123 closed as dropped
- 2026-11-11 - agent-knowledge-repo-and-forge: Agent knowledge lives in the repository and on the forge
- 2026-11-11 - criteria-live-at-concepts: Design criteria live at their concepts
- 2026-11-11 - agents-merge-no-pull-request: Agents merge no pull request
- 2026-11-11 - pending-verdict-workaround-records: A workaround record can carry a pending verdict
- 2026-11-11 - glue-novel-boundary: The boundary of glue and novel work
- 2026-11-11 - socratic-contract: The Socratic contract for novel work
- 2026-11-12 - named-documentation-conventions: Named documentation conventions
- 2026-11-13 - no-load-bearing-docs-interface: No documentation file is load-bearing for an interface
- 2026-11-13 - deep-homes-of-subsumed-products: Deep homes of subsumed products
- 2026-11-13 - one-record-shape: One record shape for workaround and register records
- 2026-11-13 - earlier-records-clause-scope: The scope of the earlier-records clause of docs/adr/one-record-shape.md
- 2026-11-13 - merge-policy-of-the-loop: The merge policy of the loop
- 2026-11-13 - gate-writing-rules: The gate enforces two writing rules of the documentation tree
- 2026-11-13 - adr-directory-for-the-register: An adr directory for the register
- 2026-11-16 - spine-image-pins: Exact image versions for the four spine services
- 2026-11-16 - standing-basis-ruling: The standing basis ruling for repository-internal work
- 2026-11-17 - floor-and-ceiling-of-agent-rules: The floor and ceiling of agent rules
- 2026-11-18 - stale-tea-comment-rules-removed: The stale tea comment rules are removed
- 2026-11-18 - remote-only-wezterm-window-layer: The remote-only WezTerm window layer
- 2026-11-18 - file-tree-current-tab-only: The file tree shows in the current tab only
- 2026-11-19 - agent-wake-command: The agent wake command narrows the self-trigger rule
- 2026-11-19 - windowed-watch-command: The windowed start is its own command
- 2026-11-19 - commands-only-triggers: Plain prose starts nothing on the loop
- 2026-11-19 - no-rotation-cadence: No rotation cadence for tokens and keys
- 2026-11-19 - no-flakes-entry-point-cut: The no-flakes entry point is cut
- 2026-11-19 - sandbox-tier-nixos-only: The sandbox tier builds on NixOS only
- 2026-11-19 - interface-layer-narrows-to-the-bot: The interface layer narrows to the bot
- 2026-11-20 - window-session-words-ride-the-forge: Window-session words ride the forge entity
- 2026-11-20 - spine-work-by-agents: Spine work moves to the agents
- 2026-11-23 - architecture-diagrams-allowed: Architecture diagrams allowed where a structure outgrows prose
- 2026-11-25 - status-label-edges: The status labels drive the loop beside the commands
- 2026-11-28 - overturned-entry-leaves-rejected-list: An overturned entry leaves the rejected list
- 2026-11-29 - register-index-no-record-numbers: The register index carries no record numbers
- 2026-11-29 - structure-view-per-subsystem: A structure view for each subsystem of agent-written code
- 2026-11-29 - fielded-record-layout: A fielded layout for the register records
- 2026-12-04 - comment-register-by-function: The comment register follows the function of the sentence
- 2026-12-08 - watched-start-runs-no-readiness-gate: The watched start runs no readiness gate
- 2026-12-11 - overlay-tier-per-leg: The overlay tier bounds the writes of each leg
- 2026-12-11 - layer-tree-outside-the-cache-carve-out: The layer tree sits outside the cache carve-out
- 2026-12-11 - known-hosts-pin-of-the-transport: The known-hosts pin of the leg transport rides a read-only bind
- 2026-12-12 - trivial-finding-fixes-on-branch: A trivial non-blocking finding takes the fix-on-branch disposition
- 2026-12-13 - scratch-self-ignore: The scratch self-ignore replaces the global ignore entry
- 2026-12-13 - cache-carve-out-names-tool-caches: The cache carve-out names the tool caches of a leg
- 2026-12-14 - leg-units-row-enumeration-rides-review: The fixture enumeration of the leg-units row rides review
- 2026-12-14 - gate-list-holds-full-rule-set: The gate list holds the full rule set
- 2026-12-16 - no-per-instance-memory-members: No per-instance memory members in the backup set
- 2026-12-17 - plan-oauth-token-carrier: The OAuth token of a plan rides the claude process environment
- 2026-12-21 - plan-labels-route-legs: A forge label of the plan family routes the legs of its entity
- 2026-12-22 - campaign-branch-as-store: A campaign branch holds the campaign store
- 2026-12-24 - general-law-rules-live-in-skills: The general rules of the Documentation Law live in the global skills
- 2026-12-29 - agent-wake-label: The agent wake label replaces the prose signals of the loop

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
