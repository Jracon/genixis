# The dispatcher of the factory loop

The receiver and the dispatcher of phase 4 (issue #74, issue #83) run on `services`
as systemd user services of the `dev` user. The receiver takes the webhook deliveries
of the forge. The dispatcher turns each accepted delivery into one agent leg, through
the same `project spawn --headless` command that the owner could type. Nothing in this
directory runs as root. The long reference for the roles that the legs follow is the
`factory` skill (`modules/programs/cli/claude/skills/factory/SKILL.md`).

## The vocabulary of the loop

The same vocabulary block as the module docstring of `dispatcher.py`, so a
reader of the reference and a reader of the code see one set of definitions.
Each term names one concept of the loop, and the sections below carry the
rule that each term serves.

| Term | Meaning |
| --- | --- |
| delivery | one webhook request of the forge, named by its id |
| entity | one issue or pull request of the forge, by number |
| event | one queued spawn order, one JSON file of `events/` |
| leg | one agent session of the loop on one branch |
| worker | the leg that works an issue and opens a pull request |
| reviewer | the leg that reads a pull request and posts a verdict |
| nudge | the leg that continues the open pull request of a branch |
| refinement | the leg that works the brief of an issue, and writes no code |
| research | the leg that records approaches of a brief, and writes no code |
| research review | the leg that attacks the approaches of a research record |
| spawn | the start of one leg through `project spawn --headless` |
| sweep | one pass of the run entry point over the event spool |
| poll | the timed fallback that reads the forge with tea |
| in-flight | the record that names the leg that holds a branch |
| release | the act that frees the in-flight entries of an entity, by class |
| supersede | the recording of a delivery that a pending event displaced |
| wake | the wake label of a leg, the end act with one target |
| wake bound | the per-pair limit of agent wakes before a human act |
| breed bound | the per-entity limit of agent-chained transitions |
| red gate | a failed machine gate on the head of an open `ai/` pull |
| stall report | the comment that names a leg with no transcript write |
| stop-fail | the comment that names a session that a stop could not end |
| dead report | the comment that names a windowed leg whose session ended |
| status labels | the `status/` family: rough, ask, ready, report, verified |
| ask status | the label that names a wait for a human answer |
| needs-owner | the label that marks a thread that a person must act on |
| plan label | the label of the `plan/` family that names the plan of the legs of one entity |
| watched mode | the label that makes each start of its issue windowed |
| readiness gate | the check of the six Readiness lines before a worker |
| campaign | one work graph of one effort, one branch of the store that holds it |
| campaign gate | the blocked check of the work graph before a worker event is queued |
| merge edge | the re-evaluation walk that a merged pull request starts |
| planner | the leg that promotes the ruled prose of the room into the campaign graph |
| promotion door | the rule that a graph mutation commit cites the comment it promotes |
| mutation bound | the per-campaign limit of agent mutation commits between commits of a person |
| windowed | the leg kind whose prompts a person answers in the view |
| serving trunk | the base branch of a leg, named by the clone config |
| envelope | the JSON answer of a spawn, with its exit code |
| self-trigger | the rule that a comment of the agent login or of the dispatcher login (issue 1051) starts no leg |
| pace | the spacing floor of one spawn attempt per sweep pass |
| state directory | the home of every JSON record the dispatcher reads |

A citation names where its fact lives: `issue #N` resolves on the issues of
the forge of this repository, and `machine decision N` resolves in the
numbered Machine decisions section of this reference.

## Files

One program, one package: `dispatcher.py` holds the module docstring, the
vocabulary block, and the entry dispatch, and one module per section of the
loop sits beside it. Every module reads the shared layer (`common.py`: the
state directory, its JSON helpers, and the knobs that name the forge and the
tools) and the record types (`records.py`). The routers of the loop call each
other in cycles, so each module binds the names it borrows from its siblings
at the end of its module body, after every definition, and every call
resolves at call time.

| File | Purpose |
| --- | --- |
| `dispatcher.py` | The entry dispatch of the five entry points: `serve` (the receiver), `run` (one spool pass), `poll` (the tea fallback), `prompt` (print the brief of one leg, and start no leg), `release` (free the in-flight entry of one branch, and start no leg). |
| `common.py` | The shared layer: the state directory and its JSON helpers, the state lock of the process, and the knobs that name the forge, the project, and the tools. |
| `events.py` | The event rules: the delivery handlers and their dispatch table, the status labels and their diff, the readiness gate, the queue rules of a start, and the breed bound. |
| `campaigns.py` | The campaign gate: the store reads of the fetched tip, the blocker walk of the three semantics, the park comment of a blocked node, the merge record, the re-evaluation walk of a merged pull request, the planner route of the room issue, and the mutation gate of the campaign branch. |
| `gates.py` | The red gate: the gate mapping from a delivery to its pull request, and the bound counter of `redgate.json`. |
| `inflight.py` | The in-flight map: the claim and the release of a branch slot, the class release of the wake consume, the liveness and stall rules, the dead-session walk of the entries, the stop of the background session, and the link map. |
| `wake.py` | The wake: the wake label and its consume, the consume record that the poll repairs, the bound per entity pair, and the reset that a human act carries. |
| `spawning.py` | The spawn machinery: the spawn plans, the trunk selection, the entity payload, the prompt builders, the plain and the sandboxed spawn, and the failure reports. |
| `spool.py` | The spool: the sweep lock, the pace floor, the dead-session walk that opens each pass, and the event processing that turns one queued event into at most one spawn. |
| `receiver.py` | The webhook receiver: the HTTP server, the signature check, the request deadline, and the journal line of each accepted delivery. |
| `fallback.py` | The poll fallback and the release verb: the issue pass and the pull request pass over the open listings, and the owner step that frees one in-flight entry. |
| `sessions.py` | The session record of the branches: the transcript UUID that a later leg of a branch resumes, and the cursor of the branch that its next wake slices. |
| `runtime.py` | The sandbox tier of the legs: the per-leg state, the socket placement, the ssh transport of the push, the overlay layer and the shared-tree reconcile, and the teardown. |
| `records.py` | The record types of the state directory: one TypedDict per JSON record, beside the spawn envelope and the two dicts of the leg runtime. The modules import the names and write them into the annotations of each load and store site. |
| `dispatcher-test.py` | The stub harness of the program: stub `project`, `tea`, `git`, `systemd-run`, `systemctl`, and `claude` binaries in a temporary state directory. The CI of a pull request runs it. |
| `leg-run.py` | The request executor of the leg template of the sandbox tier: reads the request file of the leg state and execs its argv with its env as the user the template names. |
| `sandbox-probe.py` | The probe harness of the sandbox tier of issue 555: one probe per control, run live on `services` inside a session. The CI of a pull request runs the static checks of the file and no live probe. |
| `dispatcher.nix` | The secret declaration, the linger of `dev`, and the user services with the gate environment of a leg. Loads only on the `services` host. |
| `webhook.age` | The shared secret of the webhook. The owner creates it with `agenix -e`. The module stays off until the file exists. |

## State

The state of one instance lives in the state directory of that instance:
`~/.local/state/dispatcher-<name>` of `dev`, where `<name>` is the name of
the entry in `lib/dispatcher-instances.nix` (machine decision 25). The
genixis entry took the suffixed path with the migration of issue 762, and
the journal of its receiver split at the rename: the entries of the first
deployment stay under the unsuffixed unit name. Standing principle 6 of
issue #74 adds the state directory of the first instance to the backup set.

Each leg unit of the sandbox tier binds the state directory of its own
instance read-only (modules/services/sandbox-tier.nix, dispatcherStateOf). The
wake label rule of the tea wrapper reads `inflight.json` there, and it denies
the write when the read fails (issue 1069). No leg writes the state, and no leg
reads the state of another instance.

| File | Content |
| --- | --- |
| `events/` | Accepted deliveries that wait for a spawn. One JSON file per delivery, named after the delivery ID. |
| `processed/` | Deliveries that a spawn consumed or that a pending event superseded. A superseded record names the pending delivery in its `superseded_by` field (issue #665). Pruned after 14 days. The file name is the delivery record. |
| `failed/` | Deliveries whose leg failed after every retry. |
| `inflight.json` | The in-flight map: branch to session name, session id, entity, the windowed mark of its leg, start time, the deliveries that arrived while the branch was blocked and were superseded, and under the sandbox tier the config directory and the template instances of the leg. |
| `links.json` | The pull request to issue links, read from the closing keyword or the `Refs` keyword of each pull request body. |
| `merges.json` | The merged pull requests that the loop observed (issue 1006, stage 2): one record per pull request, keyed by its number, naming the linked issue and the head branch. The record is the closed condition of every after-merge edge and every stacked-on edge that the campaign gate reads (The campaign gate and the merge edge). |
| `sessions.json` | The session record of the branches: branch to the latest transcript UUID of its leg, the worktree it runs in, whether a windowed leg holds it, under the sandbox tier the config directory that holds the transcript, whether the background isolation switch reached the session (issue 823), and the plan the session ran under (issue 996). The record survives the release of the in-flight entry, so a later worker, nudge, or refinement leg of the branch resumes the session (issue #524). |
| `cursors.json` | The cursor of the branches (issue 1042, landing 3): branch to the highest comment id that a spawn of the branch served. The wake prompt of the next leg of the branch slices the comments of the thread above it. The record of a successful spawn moves it — a fresh spawn to the newest comment of the payload, a resumed one to the id of its last message — and a spawn that fails writes nothing, so the next wake serves the same comments again. |
| `poll-cursor.json` | The cursor of the poll fallback: the newest comment id of each issue and of each open `ai/` pull request, the pull requests it already queued, the open `ai/` pull requests of the last pass with their head branches, and, per pull request, the last CI status with its head commit that it saw. |
| `redgate.json` | The bound of the red gate: per pull request, how many nudge legs a red gate started, which head commit got the last one, and whether the dispatcher already told the owner. |
| `wakegate.json` | The bound of the wake: per entity pair, how many agent wakes the pair queued, and whether the dispatcher already told the owner. |
| `breedgate.json` | The bound of the agent-chained starts (issue 631, stage 2): per entity, how many ruled transitions fired, and whether the dispatcher already told the owner. |
| `wake-labels.json` | The wake labels of the last recorded state of each entity (issue 1082). A label delivery of an open entity writes it, unless the sender is the dispatcher login. A delivery of the dispatcher login, a label delivery of a closed entity, and the poll only drop the names that left the entity. The person-set wake rule reads it to find an added label. |
| `wake-consumed.json` | The consume records of the wake labels (issue 1042, landing 2): per entity, the label that the dispatcher handled and whose removal from the entity failed. The poll reads the record for its repair: a wake label beside a record of the same name is a consume that did not finish, so the poll removes the label and routes nothing. A removal that lands drops the record, and so does a label delivery or a poll pass that shows the entity without the label, so no stale record eats a later wake. |
| `pace.json` | The pace of the spawns: the time of the last spawn attempt. One sweep pass starts one leg at most, and a pass inside the spacing of the last start starts none. |
| `sweep.lock` | The lock that keeps one sweep at a time. |

## The event-state map of the loop

The map holds the structure view of the loop: what runs when, and what relies on what else. A read of this package and of `modules/services/sandbox-tier.nix` backs every claim. Each table row and each diagram edge names the file, and the function or rule, that carries it. The register allows the diagrams (docs/adr/architecture-diagrams-allowed.md). The viewer draws the mermaid fence (mkdocs.yml), and the source stays a plain read. The sections below this map hold the full rule behind each row and each edge.

### The event-state table

Each event source reaches the loop through one entry mode, passes its gate, and moves the state of the loop. Every unit name carries the suffix of its instance (dispatcher.nix, `instanceSuffix`, and machine decision 25).

| Event source | Entry mode | Gate | State transitions |
| --- | --- | --- | --- |
| The forge webhook | `serve`, the receiver service. The unit runs always, with `WantedBy=default.target` and `Restart=on-failure` (dispatcher.nix). | The signature check, HMAC-SHA256 in constant time (receiver.py, `signature`). The body limit of one MiB, the read deadline of 10 seconds, and the request deadline of 30 seconds (receiver.py, `do_POST`). The repository filter (events.py, `handle_payload`). The event rules (Event rules). | The reply lands before the work, so the forge records the delivery at once and a duplicate delivery skips by name (receiver.py, `do_POST`). `handle_payload` turns the delivery into zero or one event file of `events/` (events.py, `enqueue`). A delivery for a branch with a pending event lands in `processed/` as superseded, and its record names the pending delivery in `superseded_by` (events.py, `enqueue`). A gated worker start that a campaign blocks writes no event file, and one park comment names the blockers (campaigns.py, `campaign_gate`). A gated start on the room issue of a campaign takes the planner route, and a finding of the mutation history writes no event file, posts one escalation comment, and sets `needs-owner` (campaigns.py, `queue_planner_issue`). A merged pull request of an `ai/` head runs the merge edge beside the release (campaigns.py, `merged_pull`). The receiver thread then runs one sweep pass itself (receiver.py, `do_POST`). At its start, the receiver reads once under the write login on a thread of its own (receiver.py, `serve`, and events.py, `check_write_login`). |
| `dispatcher-sweep.timer` | `run`, the oneshot run service. The timer fires it every minute from boot, with `OnBootSec=2min` and `OnUnitActiveSec=1min` (dispatcher.nix). | The sweep lock, one sweep at a time over all processes (spool.py, `SweepLock`). The pace floor, one spawn attempt per pass and a spacing of 60 seconds between attempts (spool.py, `pace_ok`). The in-flight claim, with the release rules of a dead or stalled entry (inflight.py, `claim_slot`). The stale-base guard (spawning.py, `refresh_clone`) and the trunk check (spawning.py, `verify_trunks`). | One event leaves `events/` per pass. A successful spawn moves the event to `processed/`, writes the in-flight entry, and records the session and the cursor of the branch (spool.py, `spawned_event_record`). A failed spawn moves the event to `failed/` (spool.py, `process_event`) and comments on the entity (spawning.py, `report_failure`). An event of a busy branch stays queued for a later pass (spool.py, `process_event`). A refused write of the dispatcher runs the read under the write login, and one pass logs a failed read once (events.py, `check_write_login`, and spool.py, `sweep`). |
| `dispatcher-poll.timer` | `poll`, the oneshot poll service. The timer fires it every two minutes while the owner keeps it on. The timer carries no `Install` entry, so it stays off until the owner starts it (dispatcher.nix). | The cursor `poll-cursor.json`. The first poll records the baseline and queues nothing, so the fallback replays no history of the repository (fallback.py, `poll`). Each later pass diffs the comments, the label state, and the CI status of each open entity against the cursor (fallback.py, `poll_issues`, `poll_pulls`). | The poll queues the same event files of `events/` through the shared rules (fallback.py, `poll_issues`, `poll_pulls`). A comment of the agent login frees nothing (issue 1042, landing 2). The level read of the wake labels repairs a consume and routes a lost delivery (wake.py, `poll_wake`). A red CI head of an open pull request queues one bounded nudge (gates.py, `gate_red`). A gated start on the room issue of a campaign takes the planner route, mutation gate included (issue 1006, campaigns.py, `queue_planner_issue`). An open pull request that the last pass held and the listing lost gets one detail read, and a merged one records its merge and runs the merge edge (issue 1006, fallback.py, `poll_pulls`). The pass ends with one sweep (fallback.py, `poll`). |
| A manual run | The owner at a terminal. `prompt` prints one brief and starts no leg. `release` frees one in-flight entry at once. A hand `project spawn` starts a leg outside the queue (The owner can run every step by hand). | None. The owner types each step. The readiness gate runs inside the looped path alone (events.py, `queue_issue_leg`). | `prompt` writes no state of the loop and comments on nothing. With `--file`, it writes the brief under `.scratch/` (spawning.py, `print_prompt`). `release` removes the in-flight entry, stops the session of the leg, and wakes nothing (fallback.py, `release_branch`). A queued event of the branch runs on the next sweep pass. |

### The receiver path

The path of one webhook delivery, from the forge to the event file, with the sweep pass that the receiver thread itself runs at the end (receiver.py, `do_POST`).

The receiver writes one journal line per accepted delivery, with the event type and the delivery id (issue 1042, landing 1). The order of the deliveries can be read from the journal. The line sits after the signature check, so a rejected request writes no header data to the journal. It sits after the reply and before the payload work, so it lands whatever the work does. A delivery that no rule routes still holds its line.

```mermaid
sequenceDiagram
    participant F as the forge
    participant R as the receiver (receiver.py)
    participant E as the event rules (events.py)
    participant D as the state directory
    F->>R: POST one delivery, with its event and delivery headers
    R->>R: check the length, read the secret, compare the signature (do_POST, signature)
    R-->>F: answer 200 accepted, or 403 on a wrong signature
    R->>R: log the event type and the delivery id of the accepted delivery (do_POST)
    R->>E: route the payload, after the reply (handle_payload)
    E->>E: filter the repository, dispatch the delivery kind (handle_payload)
    E->>D: write zero or one event file of events/ (enqueue)
    E->>D: record the delivery of a busy branch in processed/ as superseded (enqueue)
    R->>D: run one sweep pass in the same thread (do_POST)
```

### The sweep path

The path of one queued event, from the sweep timer to the spawn inside the sandbox tier. The tier appears as one edge, because the template pair and the polkit delegation of the tier live in `modules/services/sandbox-tier.nix`, and this map draws no inside of the tier (spawning.py, `spawn_tier_leg`).

```mermaid
sequenceDiagram
    participant T as the sweep timer (dispatcher.nix)
    participant U as the run entry (dispatcher.py)
    participant W as the sweep (spool.py)
    participant I as the in-flight map (inflight.py)
    participant G as the spawn (spawning.py)
    participant L as the sandbox tier (sandbox-tier.nix)
    participant D as the state directory
    T->>U: fire the run service every minute (dispatcher.nix, OnUnitActiveSec)
    U->>W: run one sweep pass (dispatcher.py, main)
    W->>W: take the sweep lock, check the pace (SweepLock, pace_ok)
    W->>I: walk the in-flight entries, free each dead windowed session with one report, free each ended or idle plain entry in silence (release_dead_sessions)
    W->>I: claim the branch, with the release rules of the entry first (claim_slot)
    I-->>W: the branch is free, or the event stays queued
    W->>G: fetch origin in the clone, verify each named trunk (refresh_clone, verify_trunks)
    W->>G: point the review branch at the tip of the head branch, for a reviewer event (prepare_review_branch)
    G->>G: refuse a tea login other than the agent login (agent_login_failure)
    G->>G: fetch the entity, resolve the plan, build the prompt, arm the trunk envrc (entity_payload, spawn_plan, PROMPT_BUILDERS, allow_main_envrc)
    G->>L: start the leg-unit instance, with the request file of the leg state (spawn_tier_leg, modules/services/sandbox-tier.nix)
    L-->>G: answer the envelope of the spawn, from the leg state files (run_spawn)
    G->>D: write the in-flight entry, record the session, move the event to processed/ (spawned_event_record)
    G-->>W: answer the failure code of a failed spawn (run_spawn)
    W->>D: move the event to failed/ and comment on the entity (spool.py, process_event, and spawning.py, report_failure)
```

### The life of a leg

The life of one leg, from the spawn to the forge write. The forge write names the four acts that end the work of a leg on the forge: the push of the branch, the pull request, the report label, and the closing comment, with the wake label as the declared end beside it (spawning.py, `worker_prompt`).

```mermaid
stateDiagram-v2
    state "in flight" as IF
    state "forge write" as FW
    state "released" as RL
    state "failed" as FA
    [*] --> IF: the sweep spawns the leg inside the sandbox tier (spawning.py, spawn_tier_leg, modules/services/sandbox-tier.nix)
    [*] --> FA: the spawn fails, the event moves to failed/ (spool.py, process_event), and one comment names the failure (spawning.py, report_failure)
    IF --> FW: the leg works its brief and ends with the acts of the forge write (spawning.py, worker_prompt)
    FW --> RL: the wake label of the leg frees the entries of its class and stops the session (wake.py, consume_wake, inflight.py, release_entity)
    IF --> RL: a dead session, an ended turn, a stall, the dead-session walk, or the TTL (inflight.py, claim_slot, release_dead_sessions), or the release verb of the owner (fallback.py, release_branch)
    RL --> [*]: the entry of the branch is off the map (inflight.py, release_inflight)
    FA --> [*]: the event record stays in failed/ for the trace (spool.py, move_event)
```

The released state also ends the sandbox half of the leg. The teardown stops the supervisor, stops the units, and removes the overlay layer (runtime.py, `teardown_leg_runtime`). The forge write names the worker shape alone. A reviewer leg ends with its verdict comment and its wake label, and a research leg ends with its record comment and its wake label (spawning.py, `reviewer_prompt`, `research_prompt`).

## Event rules

The receiver verifies the HMAC-SHA256 signature of each delivery against the secret,
then applies these rules. Every rejected or ignored event still answers 200, so the
forge does not retry it. Only a delivery with a wrong signature gets 403.

| Event | Rule | Result |
| --- | --- | --- |
| `ping` | Always. | Ignored. |
| any | `repository.full_name` of the payload, or of its `run` object, is not `jracon/genixis`. | Ignored. |
| `issue_comment` | The sender is the agent login `claude-bot`, or the dispatcher login `dispatcher-bot` (issue 1051). | Ignored. A comment of the agent login is the record voice of the loop: it starts nothing, frees nothing, and stops nothing (issue 1042, landing 2). The declared end of a leg is its wake label, and a leg that sets no label ends through its session, which the dead-session walk of the sweep reads. This is the self-trigger rule. |
| `issue_comment` | The issue is closed, and the sender is a person. | Ignored. No leg starts, because a closed pull request names no live branch and the loop does not continue merged work there, and the words of a comment name no start (issue 1042, landing 2). |
| any | A label action of the issues shape on an open issue, the label state of the payload holds a start status that the recorded state held not, and the sender is a person. The rule keys on the payload shape, not the event header (machine decision 34), and the diff of the label state of the payload against the recorded state yields the new status edge (see The status labels and the refinement role). The branch of the issue holds no open pull request. The readiness gate passes, and a watched start runs no gate (issue #851). | The leg that the edge names: the rough status starts the refinement leg on any issue content, and the ready status starts the gated path, whose gate parks an issue whose brief answers no class. A start beside the watched mode label runs windowed. The room issue of a campaign routes to the planner leg instead (issue 1006, stage 3, see The planner leg and the mutation bound): the mutation gate runs before that event is queued, and an issue that a campaign names as a node keeps the worker path. The campaign gate runs behind the readiness gate (issue 1006, see The campaign gate and the merge edge): a node of the campaign store that holds open blockers parks with one comment that names its blockers, and no leg starts. The watched start queues the windowed worker whatever the Readiness lines hold, and its prompt asks the unanswered classes in the session. The person-set change is the human act that resets the wake bounds and the breed bound of every pair that names the issue, the same reset that a human comment carries (stage 2). |
| any | The same, and the branch of the issue holds an open pull request. | Nudge leg on that pull request. The worker prompt would tell the leg to open a second pull request, and the forge refuses that. A room issue of a campaign keeps the planner route of the row above, which runs before this branch-state rule, so its open pull request starts the planner leg and no nudge (issue 1006, stage 3). |
| `issue_comment` | An open issue that holds the `needs-owner` label, and a plain comment of a person: the loop stopped the thread, and the prose continues it (issue #525). | Worker leg, or nudge leg by the branch state, through the same branch-state rule as a ready edge, and a room issue of a campaign takes the planner route, mutation gate included (issue 1006). The same comment resets the wake bound and removes the label. |
| `issue_comment` | An open issue that holds the ask status, and a plain comment of a person: the prose is the answer that the ask status names (issue 631, machine decision 36). | Refinement continuation leg on `ai/issue-N`, with a cause that names the answers of the thread. An issue that holds both the `needs-owner` mark and a status routes through the row above. |
| `issue_comment` | A pull request whose head branch starts with `ai/`, that holds the `needs-owner` label, and a plain comment of a person. | Nudge leg on the head branch, with a cause that names the stop. The same comment resets the wake bound and removes the label. |
| `issue_comment` | A plain comment of a person on any other entity. | Ignored. Plain prose starts nothing (issue #525, issue 1042); the status edges, the answer of the ask status, and the `needs-owner` label carry every start. |
| any | A label action on an open issue or pull request, and the label state of the payload holds a label of the wake family (issue 1042, landing 2). The consume runs before the entity shape rules, because a pull request carries the wake of a verdict and of a handoff. | The sender is the agent login: the consume of the wake label (see The wake rule and its bound) frees the entries of the class that the label names, routes the wake, records the delivery, and removes the label. The sender is a person: no leg starts, because no start of a person rides the wake label, and an added wake label gets one removal and one comment (see The person-set wake label). |
| any | A label action whose sender is the dispatcher login `dispatcher-bot` (issue 1051). | Ignored. The label state of an issue is recorded for the diff, and no label state of a pull request is recorded. The dispatcher writes no wake label, so no consume runs for this author. |
| any | The same label shape, and the sender is the agent login, with no wake label in the state. | Ignored, with one ruled exception (issue 631, stage 2): the diff shows the ask status gone and no new edge, the clear that the refinement continuation writes when its report names the brief final, and the ruled chain starts inside the breed bound (see The chained starts and their bound). The label state is recorded for the diff either way. |
| any | A label action of the issues shape on a closed issue that yields a new start edge of a person: the closed-entity drop keeps its feedback (issue 1002, the label shape of issue 1042). | One dispatcher comment names the closed state and the label, and no leg starts. The diff records the state, and the prune of the poll removes it. |
| any | A label action on a pull request, with no wake label in the state (issue 1042, landing 2), any other action or shape, or a diff that yields no new status edge, a plan label change for example (see The plan labels). | Ignored. The start labels of a person sit on the issue of the branch, because the branch of a pull request derives from no pull request number. |
| `pull_request` | `opened` or `synchronized`, head branch starts with `ai/`. | Reviewer leg on `ai/review-N`. |
| `pull_request` | `closed`, head branch starts with `ai/`. | The in-flight entries of both legs of the pull request are released. The red-gate bound of the pull request ends, and the wake bounds of every pair that names it reset. The `needs-owner` mark comes off the pull request when it holds one, through one label read (issue #582). A merged pull request records its merge and runs the merge edge: the walk re-evaluates the dependents of the issue that its body names and queues each one that holds no other open blocker, through the gated path (issue 1006, campaigns.py, `merged_pull`). No spawn of this rule itself. |
| `pull_request` | Any other action or head branch, except a label action, which takes the label rows above on any head branch. | Ignored. |
| `status` | The state is `failure` and the commit is the head of an open `ai/` pull request. | One nudge leg on that pull request, under the red-gate bound below. |
| `status` | The state is `success` on the same head. | The red-gate bound of that pull request ends. No spawn. |
| `status` | Any other state, or a commit that no open `ai/` pull request holds as its head. | Ignored. |
| `run_completed` | The `run.status` is `failure` and the run names an open `ai/` pull request: `run.prettyref` names its number or its branch, or, when the payload names neither, `run.commit_sha` is the head of one. | One nudge leg on that pull request, under the red-gate bound below. |
| `run_completed` | The `run.status` is `success` on a run that names the same pull request. | The red-gate bound of that pull request ends. No spawn. |
| `run_completed` | Any other `run.status`, or a run that no open `ai/` pull request answers. | Ignored. |

## The readiness gate

A worker leg starts only on an issue whose brief is ready (issue #356, L2; decision D10
of issue #350). The readiness protocol of the factory skill names six ambiguity classes,
A to F. Each class holds one answer, or one not-applicable that names the login that
answered it (L12: the gate records who answered, and the body of the issue is the
record). The answers live in the body of the issue, one plain line per class:
`Readiness <letter>: <answer>`. The issue template seeds the section of the web form.
The filing rule of the factory skill fills each class that the filer can answer, and the
forge hook asks about a body with an open class (issue 1016). An issue that a leg files
through tea thus holds one accepted answer per class.
A match stops at the end of its own line, so an empty `Readiness` line counts as its own
unanswered class and captures no text of the line below it (issue #409). A whole answer
of the word `seeded` counts as no answer, because the word names the seeded empty line
of the protocol (issue #566). An answer that starts with the words `no answer` counts
as no answer, because the prose states its own lack (issue #884).

The gate runs inside `queue_gated_issue`, before the worker event is queued, so the
webhook path and the poll fallback share it. It reads the body of the issue with one
`tea` call. A nudge leg, a reviewer leg, and a red-gate nudge run no gate: they continue
work that a ready brief started. A watched start runs no gate either (issue #851): a
person watches the session of the leg, so the start is not unattended, and the prompt
of the leg asks each unanswered class in the session (see The windowed route of
allowlist work).

1. An issue that answers every class queues the worker leg.
2. An issue with a missing class, or with a not-applicable that names no
   answerer, is parked. The park comment names each unanswered class with its
   reason, asks one question, and names the blocked step. The comment also
   states the situation in plain words for an owner who has read no session
   (issue 1038). No event is queued, and the delivery is answered. The park
   sets the ask status `status/needs-input`, so the board names the wait. A
   plain answer of a person on the parked issue starts the refinement
   continuation, which folds the answers into the body of the issue (see The
   status labels and the refinement role). A re-set of the ready status on the
   issue requeues the leg, so the gate runs again after the owner edits the
   body.
3. A read that fails fails open, like every `tea` read of the receiver. The gate logs a
   warning, the leg starts, and the gate runs again on the next trigger. A payload
   fetch that fails too sends the leg to read the issue itself.
4. The park comment comes from the agent login, so the self-trigger rule treats it as a
   release of the entity, never as a trigger. The wake rule agrees: a park comment
   releases no in-flight entry, so it wakes nothing. The label write of the park is a
   change of the agent login too, and the ask status that the park sets is no edge
   label, so it starts nothing on both paths: the ruled clear of stage 2 names the
   final report of a continuation, and the park writes the ask, never the clear.

The gate writes no state of its own beyond the ask status of the park (decision D13):
the park is a comment, the answers are the body of the issue, and no second record of
the answers exists. The ask status records no answer; it names the wait, like the
`needs-owner` label names a stopped thread. Campaign A of issue #350 reads
the not-applicable lines for abuse.

## The campaign gate and the merge edge

The campaign store gives the work graph of a multi-issue effort one reviewed artifact
(issue 1006, stage 1): one campaign is one branch, `ai/campaign-<slug>`, that holds
`campaign.json` at its root, with nodes that name issues and edges that carry one of
three semantics (docs/campaigns.md). Stage 2 wires the loop to the store on two
surfaces: the campaign gate parks a blocked node before its worker event is queued,
and the merge edge drains the dependents of a merged pull request.

The gate runs inside `queue_issue_leg`, behind the readiness gate and before the
worker event is queued, so the webhook path and the poll path share it like they
share the readiness gate. A watched start runs it too: the watched start skips the
readiness gate because a person answers its classes, but the campaign holds
reviewed intent, no answer of a person closes a blocker, and the cure of a wrong
order is the re-plan of the campaign, a push on the campaign branch. The gate
fetches the project clone once, lists the campaign branches of the fetched tip, and
reads `campaign.json` of each through plain git in `main/` of the clone
(campaigns.py, `campaign_store`). The fetch is one attempt with no retries,
because the sweep fetches only when a spawn attempt runs, so the clone of an idle
loop names a tip that no spawn verified for hours, and a re-plan that landed in
that window would park or free a node on stale data. An issue that no campaign
names passes the gate with no forge read. An issue whose node holds open blockers
parks with one comment that names each blocker with its semantics and its open
condition, and no event is queued (campaigns.py, `park_blocked`). No label write
sits beside the comment: the ask status names a wait for a human answer, and no
answer of a person closes a blocker, so the board carries no wait that an answer
could not end.

The blocker condition of each semantics (campaigns.py, `node_blockers`):

1. `after-finish` holds while the issue of the source is open. The walk reads the
   state of the source issue with tea, one read per source, cached in one walk. A
   stage pull request of the source keeps the source issue open, so an
   after-finish edge of it stays blocked until the issue itself closes, whatever
   merges landed.
2. `after-merge` holds while the loop observed no merge of a pull request that
   names the source issue. The listing of the forge carries no merged filter and
   no merged field (the read of the verb table of tea), so the observation of the
   loop is the one exact source: `merges.json` records each merged pull request
   that a delivery or a poll pass observed, and the record closes the edge (the
   merge record). A merge that the loop never observed closes no edge, and the
   re-plan of the campaign is the cure, because the observation of a past merge is
   state that no read of the forge reconstructs.
3. `stacked-on` carries the branch topology that the spawn of this loop serves no
   way, because issue 1006 rules the stack mechanics out of scope. The gate reads
   the edge with the merge condition, the conservative order that never violates
   the intent of the artifact: a target that stacks on an unmerged source would
   build on a trunk that holds no work of the source, so the target waits for the
   merge. The stack mechanics of a later ruling reopen it (machine decision 45).

A read that fails fails open, the standing rule of every read of the receiver: the
gate answers start, the leg runs, and the next trigger runs the gate again. The
poll edge fails closed where the receiver fails open, because the merge edge
queues a start that no person asked for: a dependent whose read fails stays
parked, and the next merge or the next trigger re-evaluates it.

The merge edge fires on the closed delivery of a merged pull request with an
`ai/` head (campaigns.py, `merged_pull`). The payload carries the merged flag of
the forge family and the body that names the linked issue, so the record and the
walk cost no tea call. The record of the merge lands first, then the walk reads
the store, takes the node that the linked issue names, and walks each edge that
leaves the node (campaigns.py, `merge_edge`):

1. A dependent whose issue is closed names finished work, and the loop starts no
   leg on a closed entity, so the walk skips it.
2. A dependent whose branch holds an open pull request runs its work already, so
   the walk skips it too.
3. A dependent that holds another open blocker stays parked and gets no comment:
   no start asked for it, and the next blocker close re-evaluates it.
4. A dependent that holds no other open blocker queues through `queue_issue_leg`,
   the gated path of a human comment, so the readiness gate and the campaign gate
   run again on its issue and the standing spool, pace, and in-flight rules carry
   the spawn. The merge record of the walk is the closed condition that the gate
   reads back, so the second walk of the queue path agrees with the first.

The poll fallback owns the same edge when the receiver is off (fallback.py,
`poll_pulls`): the `open_prs` map of the cursor names the open pull requests of
the last pass, an entry that the listing lost gets one detail read, and the detail
names the merged flag (`hasMerged`, the read of the live forge) and the body that
names the linked issue. A merged pull request records its merge and runs the same
walk. A closed-unmerged pull request records nothing, because the work of the
blocker did not land. A detail read that fails keeps its entry, so the next pass
tries it again. The first pass over a cursor that predates the map records the
baseline again, the same rule as every widened surface of the poll.

The first node of a campaign holds no incoming edge, so no merge edge frees it: a
person starts it through the standing surfaces, the ready status, and stage 5 of
the issue adds the push row that a campaign-branch push
fires. The wake bound, the breed bound, and every other bound read no event that
the merge edge queues, because each of its starts traces to the human act that
merged the pull request.

## The planner leg and the mutation bound

The room issue of a campaign holds its discoveries, rulings, and questions (issue
1006, Goal 2), and a gated start on that issue routes to the planner leg
(issue 1006, stage 3): the leg works the campaign branch, `ai/campaign-<slug>`,
and promotes the ruled prose of the room into the graph of `campaign.json`
through the write verbs of the project tool. The route reuses the standing
command surface, because a command of the loop takes no word arguments and the
room issue is the thread a person already writes. An issue that a campaign
names as a node keeps the worker path, because the node holds work and the
room holds the thread. The plain answer of a person on a stopped room issue
takes the same route, so the prose continues the thread the mutation gate
stopped. The store read of the route fails open, and the start falls back to
the worker path of the issue. The planner leg resumes no session, so a
repeated run reads the room fresh, and it opens no pull request, because the
campaign branch is the artifact and the review of every change stays with the
owner.

The mutation gate runs before the planner event is queued, on the webhook path
and the poll path alike, and it holds watched starts too. The gate reads the
audit log of the campaign branch from the fetched tip: the window between the
tip and the newest commit of a person on the first-parent chain of the branch,
the unattended span. The first-parent bound keeps the walk on the branch,
because the planner prompt orders a catch-up merge of the serving trunk before
every push, and a walk that crossed the second parent of such a merge would
cut its window at a commit of the trunk, where no campaign file lives, so the
bound would measure the span between the merges of the agent and the class
findings would read every delta as an addition. The gate holds no
state of its own, because the git history is the record, and the findings
(campaigns.py, `mutation_findings`):

1. The bound. At most `DISPATCHER_MUTATION_LIMIT` commits of the agent that
   change `campaign.json` land in the window (default 2, the breed bound as
   the template, read exactly: the limit-th mutation lands inside the
   budget, and the mutation past the bound escalates, the acceptance
   criterion of the issue). The count records the landed commits, not the
   queued legs.
2. The promotion door. Each commit of the window that changes `campaign.json`
   cites the forge comment it promotes, with one line in the message: the
   word `Promotes`, the comment id, and the issue. The door binds every agent
   mutation whatever leg made it, because the audit log carries no author of
   a prose discovery.
3. The same-commit view. Each such commit changes `campaign.mmd` too, so the
   committed view never disagrees with the data.
4. The classes. Between the base commit of a person and the tip, an edge that
   left the graph or changed its semantics word is a semantics change, and a
   node that left the graph or changed its budgets is a budget change, the
   two classes the issue rules out for the agent, because the write verbs of
   the project tool append alone and a re-plan is a hand edit.

A finding parks the room in the needs-owner shape: one comment that names each
finding and the owner, beside the `needs-owner` label, and no event is queued
(campaigns.py, `report_mutation`). The cure of every finding sits in the audit
log itself, because the window is the span since the newest commit of a
person: the re-plan of the owner, or a commit that records a ruling, resets
the bound and the classes at once, and the loop needs no second record. The
planner prompt carries the same rules to the leg, so the leg refuses a
semantics change or a budget change before any gate sees it, and the leg parks
on the room issue with a comment that names the requested change and the
owner. The hand route of the role is `dispatcher.py prompt planner <room
issue>`.

## The status labels and the refinement role

The status family (issue 631) is the second human surface of the loop beside the
commands. The forge holds the labels `status/needs-spec` (the rough status),
`status/needs-input` (the ask status), `status/agent-ready` (ready),
`status/needs-review` (the report of an open pull request), and `status/verified` (the
human-only confirmation). The labels sit in the exclusive `status/` scope, so the forge
replaces one label of the scope with the next one that a person adds, and an issue
holds at most one status label; the owner verifies that replacement on a test issue
before the re-set protocol of this section runs (machine decision 35). The
`needs-owner`
label sits outside the scope, so a stopped thread keeps its status. The git config key
`forge.humanLabels` of the repository names `status/needs-spec`, `status/agent-ready`,
and `status/verified`, so the forge hook denies every agent command that names one of
them; `status/needs-input` and `status/needs-review` stay outside the key, so a leg
writes each with `tea issues edit <n> --add-labels <name>` and no prompt. The owner
creates
the labels on the forge, sets the key, and ticks the label events of the issue events
on the webhook page; until the ticks exist, the poll fallback carries the edges alone.
The label set also holds `needs-owner`. A hand-run setup can miss that label, and the
park write of a bound trip then creates it (issue #977), so a rebuilt label set closes
its own gap.

A person sets a status; the change is an edge. The rough status starts the refinement
leg on any issue content, and no readiness check runs for that spawn; the gate keeps
its place before every plain worker start, whatever the label says (issue #356, L2).
The ready status is the start of a person (issue 1042, landing 2): the branch-state
rule picks the worker or the nudge, and the readiness gate runs before the worker
event is queued. An edge fires once per set, so a person who wants another leg of
the same issue removes the label and sets it again. The
ask status, the report label, and `status/verified` trigger nothing as a set. The
write of the report label
replaces the status that the issue holds through the exclusivity of the scope, so
the report of an open pull request ends the state before it. A label change of the
agent login starts no leg, with one ruled exception (stage 2): the webhook path
filters the deliveries of the agent login and routes the cleared ask status below,
and the poll path needs no filter for the edges, because the only edge labels are
human-only in the key.

The ask status names a wait for a human answer. Three writers set it: the refinement
leg writes it when its report asks at least one question, the readiness park sets it
beside the park comment, and the mid-run park of a worker leg writes it beside its
park comment (stage 2, entry 4 of the ruled list), so the plain answer of a person
resumes every park of an issue through the refinement continuation with no command.
The answer of the person is prose on the thread, and that
prose is an edge: a plain comment of a person on an open issue that holds the ask
status starts the refinement continuation, which folds the answers of the thread into
the brief, then either asks its next question and writes the ask status again, or
reports the brief final and clears the ask status, so the board names no wait that
ended (machine decision 36). A re-set of the rough status runs a refinement
continuation after an ask as well, and a re-set of the ready status requeues a parked
issue. A
re-set is one add, because the exclusivity of the scope replaces the ask status with
the status that the person adds; when the forge holds two status labels, the re-set is
a removal and then the add.

The cleared ask status is an edge itself (stage 2, entry 2 of the ruled list): the
continuation that reports the brief final writes the clear, and the dispatcher takes
the next stage from it, with no human act between the refinement and the
implementation. Inside the breed bound, the ruled chain runs: the dispatcher writes
the ready status itself, through the tea login that no hook governs, so the
human-only name stays in `forge.humanLabels` and every leg keeps its denial; the
research leg starts on the research branch of the issue, `ai/research-N`, beside the
worker branch, because the owner ruled no hard gate sits before the worker, so the
research record and the implementation run in parallel; and the ready path runs,
whose readiness gate parks an issue whose brief answers no class, whatever the
continuation reported. The record of the label state follows the ready write, so the
diff of the poll path reads no new edge in the write of the dispatcher: the poll
cannot see the author of a change, and without the record it would route the write as
the person-set ready edge. A person that clears the ask status by hand, with no add,
fires the chain on the poll path alone: the poll reads no author, the webhook path
sees the sender and ignores the change, and the deviation sits on the record of the
register. A re-set that adds a status routes its edge alone on both paths, because
the diff that shows the ask clear together with a new edge belongs to the re-set,
not to the continuation.

The receiver derives each edge from the label state of the payload against the state
that `labels.json` records for the issue, and the poll fallback runs the same diff
over the label state of the detail read that it already makes, so both paths start the
same legs from the same edges and share one state. A first label delivery for an issue
routes the edges that its state carries, because the forge fired the delivery for a
change; the first sighting of an issue in the poll records its labels as the baseline
and queues nothing, the same rule as the comments. A status set while the issue is
closed starts nothing and records no state, so a re-opened issue takes the baseline of
the poll again.

The refinement leg works the brief of the issue on branch `ai/issue-N`. It drafts one
Readiness line per class, fills each class that the content answers, edits the body of
the issue when the login of the session owns it, and posts one comment that holds the
filled classes, one precise question per class that waits for the owner, the blocked
step, what it verified, and the plain-words statement of the situation. When that
comment asks at least one question, the leg writes the ask status
`status/needs-input` on the issue with
`tea issues edit <n> --add-labels status/needs-input`. It writes no code: no commit, no
push, and no pull
request. The owner answers on the thread: a plain answer on an issue that holds the ask
status starts the refinement continuation on the recorded session, which folds the
answers into the brief and either asks again or names the brief final and clears the
ask status. The owner also runs the next stage by hand: a re-set of the rough status
runs a refinement continuation on the recorded session, and a set of the ready
status runs the gate and the
worker. The hand prompt is
`dispatcher.py prompt refinement <issue>`, and the spawn of the leg names the verified
trunk like a worker spawn (machine decision 34).

## The plan labels

The plan label family (issue 996) routes the plan of a leg through the forge.
The family is the exclusive `plan/` scope, the shape of the `status/` scope: a
label names one plan file of the config tree,
`<xdg config home>/project/plans/<name>.json`, the same file the loader of the
project tool resolves, and the forge holds at most one label of the scope per
entity. The label marks a routing, never a stage: it starts nothing, whatever
sets or clears it, and a person starts the leg through the standing surface, a
status edge.

The read sits at spawn time, inside the entity payload fetch (spawning.py,
`entity_payload`): the reads the payload already makes carry the labels, so
the plan read adds no tea call, and the webhook path and the poll path route
alike, because both converge on the sweep. The issue that a leg works rules
the worker, the refinement, the research, the research-review, the planner,
and the nudge legs of that issue. The pull request rules its reviewer leg
alone. The nudge
leg keeps the plan of its issue and never the label of its pull request: the
nudge resumes the recorded session of the branch (machine decision 29), so a
plan change rides the copy resume of the branch (issue 1042, landing 4).

The resolution (spawning.py, `spawn_plan`): a label of the family names the
plan, the part of the label behind the prefix, and the file check mirrors the
loader of the project tool, so a name that holds a slash names no plan file.
An entity without a label of the family runs under the plan knob of its role,
`DISPATCHER_WORKER_PLAN` or `DISPATCHER_REVIEWER_PLAN`, and a payload fetch
that failed before it read the labels serves the same knob, the fail-open rule
of every tea read of the receiver. A label that names no plan file, and a
label state that holds two labels of the family, fail the event before the
spawn: the standing failure comment of a failed spawn carries the cause, so no
spawn burns the quota of a plan that no session could start by hand. The knob
of the family is `DISPATCHER_PLAN_LABEL_PREFIX`, and the units set no entry
for it: the code default is the deployment value.

The session record of the branch names the plan that its recorded transcript
runs under (`sessions.json`). A plan change no longer blocks the resume
(issue 1042, landing 4): the spawn passes the recorded uuid with the new plan,
the harness starts a copy of the session that keeps the whole conversation
under the new setting, and the envelope of the copy records its own uuid, so
the record of the branch names the id of the copy and its new plan
(spawning.py, `resume_uuid`). The copy loses the prompt cache, the cost of the
carry. A record that predates the field names no plan and resumes the same
way. No
transcript read rides this routing
(docs/adr/window-session-words-ride-the-forge.md).

The owner steps, the precedent of machine decision 35:

1. Create one label of the family on the forge for each plan file that a leg
   may run under, named `plan/<plan>`.
2. Set the git config key `forge.humanLabels` of the clone to hold every plan
   label name, beside the human-only status names, so the forge hook denies
   every agent command that names one: no leg writes the label, and a label
   change of the agent login starts no leg either way.
3. Verify the exclusivity before the protocol runs: set the label on one test
   issue and on one test pull request, add a second label of the family, and
   read that the forge replaced the first. Then label one live entity and
   verify, through the spawn envelope or the journal, that its next leg runs
   under the named plan.

## The windowed route of allowlist work

The harness gates each edit of a settings file above the allow rules. No allow rule
answers that gate. A leg in dontAsk mode gets a denial for the edit, so an unattended
leg cannot apply an allowlist entry that an issue rules (issue #470). The plain legs
run under auto today, the deployment interim of issue 826: the tracked-file edit of a
plain leg denies under dontAsk at the deployed harness builds, and the probes of that
issue proved each repository-side suppression of the ask dead, with the allow rules,
the switch carriers, and the hook allows all present. The interim reopens when a
harness build passes the plain-leg tracked-file edit under dontAsk again.

The owner ruled the windowed route (option C of issue #470). The dispatcher starts
allowlist work as a leg that the owner watches. One person answers the one consent
prompt of the settings-file edit.

The trigger is the watched mode label (issue 1042, landing 2): the owner sets
`mode/watched` on the issue, beside the ready status of the start. The label is
state, not an edge: it stays on the issue until a person removes it, and every
gated start of the issue reads it. The label shares no scope with the status
family, because the forge replaces the label of one scope with the next one, and
the watched mode must sit beside the ready start. A start with no watched mode
label runs the plain shape.

The start beside the watched mode starts the worker leg of the issue in the
windowed shape. When the branch
already holds an open pull request, it starts the nudge leg of that pull request in
the same shape. The
shape has these properties:

1. The spawn keeps every headless property: the same `project spawn --headless`
   command, the same envelope, the same session id, and the same view window.
2. The permission mode changes to `DISPATCHER_WINDOWED_PERMISSION_MODE` (default
   `default`). Every ask of the harness waits for an answer. The consent prompt of
   the settings-file edit is the ask that no allow rule answers.
3. The prompt of the leg says that a person watches the view window and answers each
   permission prompt. The leg waits at a prompt and continues after the answer. A
   denial still blocks the leg.
4. The session keeps the headless markers, so the forge hook still turns its asks
   into denials. The forge work of the leg stays inside the allow rules.
5. The prompt of a windowed leg also rules its park (issue #505). A windowed leg
   that meets a decision of a class that always parks asks its question in the
   session. The leg waits for the typed answer of the owner and posts no park
   comment while it waits. The answer continues the leg on the same branch, with no
   new loop start. When the owner ends the session with no answer, the park comment
   lands. The comment holds the four parts of the park discipline of the factory
   skill. The rule binds the windowed leg alone. A plain leg parks on its entity,
   and the readiness gate parks a plain start before any session exists.
6. Each answer of the owner to a question of the leg follows the route of the
   factory skill (issue #563). The answer reaches the forge entity word for word.
   An answer of a permission prompt does not reach the forge entity. The leg
   posts the answers as a comment on its entity in the same run, and the first
   line of the comment is the provenance mark. A review verifies the quoted
   answer of the owner against that comment. No leg reads a transcript of the
   harness, in any scope. The register record
   `docs/adr/window-session-words-ride-the-forge.md` carries the ruling.
7. The watched worker start runs no readiness gate (issue #851). The gate exists
   because a plain leg runs unattended, and a watched leg is not unattended. The
   start queues the windowed worker whatever the Readiness lines hold, and no
   park comment lands before the session. The prompt of the leg names the unrun
   gate: before the leg works the issue, it asks one question in the session for
   each Readiness class that holds no answer, it waits for the typed answer of
   the owner, and it folds each answer into its Readiness line in the body of
   the issue under the ownership rule of the refinement role: `tea issues edit
   <n> --description-file .scratch/brief.md` when the login of the session wrote
   the issue, and one comment with the drafted lines otherwise. The typed
   answers ride the forge under the provenance rule of item 6. When the owner
   ends the session with no answer, the park comment of item 5 lands. The
   windowed nudge leg keeps no readiness ask, because it continues work that a
   ready brief started. The register record
   `docs/adr/watched-start-runs-no-readiness-gate.md` carries the ruling.

The pane of the view window runs `claude attach` on the session of the leg. The owner
watches the work there and types the answer of each prompt into the same pane.

A windowed leg can wait longer than the in-flight TTL of two hours, at a permission
prompt or at its park question (issue #505). The release then
drops its entry while its session still waits. The owner answers late and the leg
continues, or stops the session by hand. The dead-session release of dispatcher
rule 2 keeps this wait intact: a windowed entry releases only on `failed` and
`stopped`, because the park wait reads `done`. The TTL keeps its role as the backstop of a
crashed leg.

A comment of the agent login on the entity of a windowed leg frees nothing and stops
nothing (issue 1042, landing 2). Items 5 to 7 of this route rule the interim
comments of the leg — the provenance post of an owner answer and the readiness
answers — so the leg keeps its entry and its turn while it waits and posts. The
declared end of the leg is its wake label: the consume frees the entry and stops
the session. The standing rules still end the leg: the dead-session
release on `failed` and `stopped`, and the TTL of a crashed leg.

A windowed leg that dies mid-continuation leaves its signal (issue 831). The entry
holds the branch at its park wait; the sweep walks every entry on every pass, past
the quiet bound of
`DISPATCHER_DEAD_GRACE` (default 10 minutes), and a session that the listing names
`failed` or `stopped`, or names not at all, ends the wait. The entry releases, one
dead report names the death on the entity of the leg, and the
report names the ready status of the issue as the restart route. The walk holds every
windowed entry whose session lives — `done` is the park wait above — and a listing that fails
holds them, so the two-hour TTL stays the backstop. The walk stops no session; the
release of the walk ends the sandbox half of the leg. The owner ruled the forge signal
in the windowed run of 2026-12-21 on issue 831. The walk also frees plain entries in
silence when their session names an end or ended its turn: the leg end from session
state that issue 1042 moved here from issue 1012.

The probe of Readiness B of issue 470 binds the correctness claim: one ruled allowlist
entry lands on the branch of a watched leg, and a later headless session reads the new
rule with no denial.

## The red-gate rule and its bound

A red gate starts a leg with no human comment (issue #110). Two delivery kinds
feed the rule: the status event and the workflow run event. Each delivery
carries one conclusion word and one head commit, and both kinds run through one
shared rule.

The mapping of a delivery to its pull request first uses the fields of the
delivery itself (issue #583). A workflow run delivery names its pull request or
its branch in `run.prettyref`, and one listing of the open pull requests
resolves the name: one `tea` call, and no per-pull head-sha read, whatever the
count of open `ai/` pull requests is. A delivery that names neither keeps the
sha scan, which reads the head sha of every open `ai/` pull request until one
matches the commit of the delivery. The status payload of the forge family
names no branch, so it always takes the scan. The named form trusts the name
over the commit, so a stale conclusion of an older commit of the named pull
request reaches the bound, where the sha scan ignored it (machine decision 31).

A delivery with the conclusion `failure` on the head of an open `ai/` pull
request queues one nudge leg on that pull request. A delivery with the
conclusion `success` on the same head ends the red episode. A delivery with any
other conclusion word spawns nothing.

The status delivery has the shape `api.CommitStatusPayload` of the forge
family: `sha`, `state`, `context`, `repository`, `sender`. The forge of this
repository runs Forgejo 17, and its webhook page offers no status event. The
rule stays for a forge of the family that delivers status events.

The workflow run delivery is the live path of this repository. The recorded
delivery of 2026-11-09 (issue #228) holds the shape: the top level carries the
action word `run_completed` and the `run` object, and nothing else. The `run`
object carries the conclusion in `status`, the head commit in `commit_sha`, and
the repository in `repository`. The rule matches the payload shape, not the
event header, because the record holds the body only.

The owner ticks `Failure` and `Success` under the workflow run events on the
webhook page of this repository. The owner ticks no box under the action run
events, because the forge marks that section "do not use". Until the ticks
exist, the poll fallback owns the red gate (see The poll fallback).

The bound stops a loop of push and fail:

1. At most two nudge legs per pull request while the gate stays red
   (`DISPATCHER_REDGATE_LIMIT`, default 2). One leg per head commit: a second
   failure status of the same commit, for example of a second workflow, starts
   no second leg.
2. A red gate that arrives after the bound comments on the pull request, names
   `jracon`, sets the `needs-owner` label (issue #525), and starts no leg. No
   further leg starts on its own.
3. A success status on the head, or the closed pull request, ends the red
   episode. The next red gate gets a fresh bound.
4. The count records a queued leg, not a spawned one: an event that fails at
   spawn still spends one nudge, so the bound stays honest about how often the
   loop tried.

## The wake rule and its bound

The end of a leg is a label act (issue 1042, landing 2): the leg sets the
wake label on the entity of its own in-flight entry, and the dispatcher
consumes the label. The label family holds the fixed name `wake` and the
names `wake/N` with the number of an issue. The hook of the leg sessions
allows the write only on the entity of the in-flight entry of the session
(modules/programs/cli/claude/tea-wrapper.py, `wake_label_rule`), a label
name that the label set of the repository holds not fails its write, so the
leg creates the label first, and the routing accepts a wake label only from
the agent login: a person-set wake label routes nothing (see The person-set
wake label). No word of a comment wakes anything, so a confused leg cannot
summon work while it runs, and the interim comments of a windowed leg — the
provenance post of an owner answer and the readiness answers — change
nothing (issues #897 and #903).

The consume (wake.py, `consume_wake`) reads the label as present, delivers,
records the delivery, and removes the label, in that order. A repeat after
a crash finds no label and starts nothing. The consume frees the entries of
the class that the wake names and routes the wake that the freed entries
rule:

1. The fixed name on an entity with a live research entry is the research
   end: it frees the research entries alone — the worker leg of the same
   issue keeps its slot and its session — and starts the adversarial review
   inside the breed bound (issue 631, stage 2). The ruling of the windowed
   run of 2026-12-29 on issue 1042 picked this shape.
2. The fixed name on an entity with a live reviewer entry is a verdict: it
   frees that entry, stops its session, and wakes the worker nudge of the
   same pull request, the verdict continuation. A nudge that still works on
   the head branch keeps its turn, and the woken event waits behind the
   live nudge until the dead-session walk frees it: no collateral stop
   exists, the gap of issue 662 cannot reopen, and the requeue and the
   verdict word left the loop with the comment-keyed release.
3. A name `wake/N` frees the plain entries of the entity and queues the
   gated leg of issue `N`: the composition handoff. No body text of any
   pull request feeds the routing, the ruling of the windowed run on issue
   1042: the number rides the label name, the `Refs` parser is gone, and a
   closing keyword never served the wake.
4. The wake enqueues the same event shape as a person start, through the
   same inbox, sweep, pacing, and in-flight rules, so the spawn-storm layers
   hold unchanged. A wake to an issue resolves through the branch-state rule
   of a start on an issue, and the readiness gate runs before a woken worker
   leg is queued.
5. The eligibility rides a freed entry in every shape, the rule of the wake
   since issue #525: a label that frees no entry of its class starts
   nothing, and a plain wake that frees only a plain entry, or a numbered
   wake that frees no plain entry, posts one comment that names the wake
   with no target, so a broken handoff stays visible.
6. The bound (`DISPATCHER_WAKE_LIMIT`, default 2) is the red-gate rule as
   the template: at most this many agent wakes per entity pair, waker entity
   to woken entity, until a human act resets. A wake past the bound comments
   on the entity that carried the label, names `jracon`, sets the
   `needs-owner` label, and starts no leg; later wakes of the pair stay
   quiet. A human comment on either entity of the pair, or the closure of
   the pull request, clears the pair and removes the label, so the next wake
   gets a fresh bound. The removal of the commented entity runs only when
   the entity holds the label (issue #582). The delivery of the comment, or
   the entry of the poll listing, carries the state, and the closure of a
   pull request reads it with one `tea` call. A human comment on an entity
   that never stopped writes no label change, and the wakegate entries clear
   as before.
7. The level read of the poll (wake.py, `poll_wake`) repairs and completes
   the webhook path. A wake label beside a consume record of the same name
   is a consume whose removal failed, so the poll removes the label and
   routes nothing. A wake label with no record and no delivery is a wake
   whose webhook delivery never arrived, so the poll routes it under the
   stable event name `poll-wake-<n>-<label>` that the delivery records
   dedupe. The poll reads no author of a label change, the standing
   deviation of its label path (machine decision 34): a person-set wake
   label that both the webhook and the record missed routes there once,
   inside the wake bound.
8. A leg that sets no wake label ends through its session: the dead-session
   walk of the sweep frees the entry when the session names an end or ended its
   turn, the leg
   end from session state that issue 1012 named and issue 1042 moved here.
   The reversal of the recorded wake-command rule carries the register
   record `docs/adr/agent-wake-label.md`.

### The person-set wake label

A label delivery of a person on an open entity answers a wake label only when
the delivery adds that label (issue 1082). The delivery carries the label state
after the change, so the receiver compares it with `wake-labels.json` (wake.py,
`note_wake_labels`). The dispatcher removes the added label, then posts one
comment (wake.py, `person_wake`). The comment states the removal only when the
removal landed. Otherwise it states the failure, and a person removes the label
by hand. A label that stays gets no second comment. A closed entity and a
delivery of the dispatcher login record no added label. Thus the first label
delivery of a person after a reopen answers a wake label that arrived while the
entity was closed, also when a delivery of the dispatcher login came first.

Two limits follow from the record. A wake label that no delivery recorded
counts as added on the next label delivery of its entity, so it gets one
comment. When the delivery of a removal never arrives, the name stays recorded
until a label delivery or a poll pass shows the entity without it. A person add
of the same name before that gets no removal and no comment. The label then
stays on the entity, no later delivery of a person removes it, and a poll pass
routes it as a wake.

A delivery or a poll read that is older than a wake label drops the records of
that label. The next delivery of a person then posts a second comment. After a
failed removal, a poll pass can also route the label as a wake (issue 1104).

## The chained starts and their bound

The ruled list of issue 631, stage 2, extends the self-trigger rule: the
agent authors four transitions, and each starts its continuation inside the
breed bound. The owner ruled the list in the windowed run of 2026-11-25 on
the issue, word for word: `yes`, `dispatcher writes the label`, `confirm`,
`in`.

1. The refinement continuation that reports the brief final starts the
   research leg of stage 4 on its issue. The clear of the ask status is the
   edge that carries the start: the continuation writes the clear, and the
   ruled chain of the section above runs from it.
2. The same final continuation advances the board: the dispatcher writes
   the ready status, so the readiness gate and the worker start with no
   human act between the refinement and the implementation. The dispatcher
   writes the label itself, the route that the owner picked over giving the
   human-only name up: `forge.humanLabels` keeps the name, every leg keeps
   its denial, and the tea login of the loop service carries the write,
   which no hook governs.
3. The research leg posts its record comment as a plain comment and ends with
   the wake label on its own issue (issue 1042, landing 2): the consume frees
   the research entries of the
   entity alone, so the worker leg that runs in parallel on the worker
   branch keeps its slot and its session whatever the research side posts,
   and starts one adversarial review of the approaches inside the breed
   bound. A
   research entry whose leg sets no wake label frees through the
   dead-session release of the sweep, the same path as a leg that crashed
   with no label. The review start keys on the freed entry of the
   research kind, the eligibility rule of the wake: a wake label that
   frees no research entry starts nothing, and the review itself posts its
   verdict as a plain comment and sets no label, so its entry frees through
   its session and chains nothing: the person reads
   record and verdict as the last words of the thread. The class release
   stops the session of each freed research entry and carries the same
   stop-failure duty as the plain release (issue 709): a stop that fails
   marks the entity in the same pass.
4. The mid-run park of a worker leg writes the ask status beside its park
   comment, so a plain answer of a person resumes the park through the
   refinement continuation with no command: the answer edge of machine
   decision 36 carries the resume, and the continuation that reports the
   brief final after the answer starts the chain of entry 2 again, so the
   worker leg resumes on the recorded session.

The bound (`DISPATCHER_BREED_LIMIT`, default 2) is the wake bound as the
template: at most this many fired transitions of the agent on one entity
until a human act resets. The count records the fired transition, not the
legs it queues, so one clean chain of an issue spends one count on the
final refinement and one on the review of its research record, and the
default of two admits exactly one chain per human act. A transition past
the bound comments on the entity, names `jracon`, sets the `needs-owner`
label, and starts no leg; later transitions of the entity stay quiet. A
human comment on the entity, the closure of its pull request, and a
person-set label edge reset the bound, the reset that a human comment
carries (the design default of the stage park, which the owner let stand),
and the same reset clears the wake bounds of every pair that names the
entity.

The research leg spawns on the research branch `ai/research-N` of its
issue, beside the worker branch: the two run in parallel, because the owner
ruled no hard gate sits before the worker. The spawn copies the refinement
spawn — the verified trunk for the new branch, the plan, the tier — and
resumes no session, so a repeated research run reads its issue fresh, the
token cost that dedicated the role. The adversarial review spawns on the
same branch with a fresh session, because a review reads independently of
the author it attacks, and neither leg runs windowed, because a chained
start names no permission mode. The hand prompt of both roles is
`dispatcher.py prompt research <issue>` and
`dispatcher.py prompt research-review <issue>`. Stage 4 of the issue
deepens the research role itself: the shape of the record and the verdict
that the prompts of this stage name are the working minimum.

## The needs-owner label

The `needs-owner` label (issue #525) marks a thread that the loop stopped and a
person must act on. The dispatcher sets it when a bound trips — the wake bound
above and the red-gate bound — beside the comment that names the owner. The
human act that resets the bound removes it: a human comment on the entity, or
the closure of the pull request. The removal runs only when the entity holds
the label (issue #582). The payload of a comment delivery and the entry of the
poll listing carry the label state, and the closure reads it with one `tea`
call, so a human comment on an entity without the label costs no label write.
The removal of each waker of a cleared pair keeps its unconditional shape,
because the label state of the waker is not in the payload of the comment.

The park write is checked (issue #977). The label set of the forge is state that
a hand-run setup can miss, and a park onto a missing label failed with no trace.
The prose route of the person then found no mark, so the thread showed a stop
that the board could not carry. A failed write creates the label through
`tea labels create` and tries the write once more. A second failure posts one
trace comment on the entity, so the stop stays visible beside the escalation.
Every escalation comment of a bound names the plain comment on the entity as the
restart route. A person who writes a plain comment on the stopped entity starts
the next leg of the thread, and that comment needs no mark.

The label also carries the one plain-text trigger of the human surface. A plain
comment of a person starts nothing on any entity; on an entity that holds the
label, the prose continues the thread: the loop stopped it to wait for exactly
that answer. The comment queues the leg through the branch-state rule of a
ready edge, resets the wake bound, and removes the label. Comments work on
a labeled entity as on any other.

## A refused write

A comment that `tea` fails to post logs one error line with the entity, the exit
status, and the stderr of `tea`. The journal line `comment on entity` follows a
successful post only.

The dispatcher checks its write login with one authenticated read, `tea labels
list` under the login of `DISPATCHER_TEA_LOGIN`. A failed read logs one error
that names the login and carries the answer of `tea`. The check runs in these
places:

1. At the start of the receiver.
2. After a refused comment, label change, or label create. One sweep pass logs
   the error once.

An unreachable forge fails the read too, so read the cause in the line before
you replace the token.

## Dispatcher rules

1. Each delivery ID is a file name. A delivery that arrives twice is processed once.
2. The in-flight map blocks a second leg on a branch that a leg already works. The
   declared end of a leg is its wake label (issue 1042, landing 2): the consume
   frees the entry of the class that the label names and stops the background
   session of the leg (see The
   background-session machinery of a leg). A comment of the agent login frees
   nothing, whatever its words. Before an entry
   blocks a spawn, the sweep
   reads the state of its session from `claude agents --json --all` (issue #605): a
   plain leg whose session the listing reports `done`, `failed`, or `stopped`
   releases at once, inside the TTL, so a leg that dies with no label holds the
   commands of its entity for one sweep pass, not two hours. A windowed leg releases
   on `failed` and `stopped` alone, because its park question waits for the answer
   of the owner and a session at that wait reads `done` (issue #505). An entry with
   no windowed mark predates the mark and names no kind, so `done` holds it the
   same way: a windowed leg of the code before the mark can sit at its park wait
   when the new code first sweeps, and that sweep must not release it. A read that
   fails, an entry with no session id, and a listing that names no state word
   release nothing, so the two-hour TTL stays the backstop, and an entry older than
   two hours counts as a crashed leg whatever the listing says. A plain leg that
   ended its turn keeps the state `working` or `blocked` in the listing and reads
   the status `idle`. It releases once its spawn and the last write of its
   transcript both lie past the settle bound (`DISPATCHER_IDLE_GRACE`, default 30
   seconds), on the claim and on the walk, so it holds its branch for two sweep
   passes at most (issue 1075). The listing names a running model call, a
   subagent, a background shell, and a monitor `busy`, so none of them reads as
   an ended turn. A windowed entry, an entry with no windowed mark, and an entry
   with no readable transcript hold on `idle`. A plain leg whose
   session the listing reports `working` and whose transcript the harness wrote
   nothing to past the stall grace (`DISPATCHER_STALL_GRACE`, default 30 minutes)
   releases its entry the same way, with one comment on its entity that names the
   session and the block (issue #665). The transcript of the session is the
   progress signal: the harness appends to it as the session works, so a live leg
   on a long step keeps its budget, and a grace that finds no transcript to read,
   no session record, or no entity judges nothing and holds the entry. A windowed
   entry and an entry with no windowed mark release never on the stall: the wait
   at a permission prompt or at a park question shows no progress and is no hang,
   so the TTL stays their backstop. The release of the stalled session stops it,
   comments once, and wakes nothing, the same rule as the dead-session release.
   The release of the
   dead session wakes nothing by itself: the wake rides the label of the leg,
   not its session end. Apart from
   the claim, every sweep pass walks the map (issue 831, generalized by issue
   1042): a windowed entry past the quiet
   bound of `DISPATCHER_DEAD_GRACE` (default 10 minutes) whose listing
   succeeds and names its session `failed` or `stopped`, or names no session
   of it, frees with one dead report on the entity of the leg. The ruling of
   the owner on issue 831 names the forge signal: a windowed leg that dies
   mid-continuation sets no wake label, and the report is the trace that
   the thread and the board carry. A plain entry frees in silence through
   the same walk when its session names an end, the same release the
   claim-time read applies: the leg end from session state that issue 1012
   named and issue 1042 moved here. A plain entry whose session ended its turn
   frees through the walk inside the quiet bound too, past the settle bound
   alone. The walk holds an entry on
   every other state word that names no end — `done` is the park wait of issue
   #505 — and a listing that fails holds them, so the two-hour TTL stays the
   backstop. The quiet bound covers the listing lag of a fresh spawn. The
   walk reads the windowed mark for its report, for the ended turn, and for the
   quiet bound, which a plain entry skips on the ended turn alone. An entry with
   no mark names no kind and keeps the claim-time rules and the TTL.
   The walk stops no session — the session ended on its own, and a stop of
   an id that no listing names would fail and post the stop-fail comment —
   but its release ends the sandbox half of the leg, and a comment of the
   agent login frees nothing, so the dead report needs no skip rule of its
   own. The walk removes the
   in-flight block of the freed branch before the event processing, so the
   branch serves the next event pass with no claim-time wait. A queued event
   of the freed branch runs on the same pass only when the pass reaches the
   event processing: a pass inside the spacing returns at the pace floor
   before it, and one pass spends its one spawn attempt on the first queued
   event alone. The stall
   release and the two-hour TTL release park nothing: the stall release stops
   a session that still works, so no final comment of that leg sits in
   delivery, and a leg past the TTL posted its final comment long before the
   release or posted none. A stop of a release that fails leaves its session
   live (issue #696): the release posts one comment on the entity of the leg
   that names the session, the branch, and the entity. The session can finish
   its turn at the timeout of its hung call and post its final comment. A
   comment of the agent login frees nothing (issue 1042, landing 2), so no
   successor stops silently and the mark names the hand stop alone. An entry
   that names no entity comments nothing: the journal alone holds the failure,
   the same shape as the stall report. The requeue of a stopped reviewer and its
   verdict grammar left the loop with the comment-keyed release (issue 662,
   superseded by decision 46): no comment of the loop stops a reviewer
   beside its nudge, because the consume of a wake label frees the entries
   of one class alone, so a reviewer keeps its turn until its own verdict
   label and the gap of issue 662 cannot reopen. An event that finds its branch busy stays in
   `events/`, and the next sweep retries it, so an event that arrives during a
   live leg runs when the
   leg ends. A delivery for a branch that already has a pending event is
   superseded: it is recorded and never spawns, because one pending event per
   branch is enough, and a leg reads its entity fresh. The record names the
   pending delivery in its `superseded_by` field, and the journal names both
   deliveries, so the trace shows outside the state directory (issue #665). When
   the branch holds an in-flight entry, the delivery joins the list that the
   entry carries, and the release of a stalled leg names those deliveries in its
   comment, because the supersede feedback belongs to the block and not to every
   command.
3. The spawn runs `systemd-run --user --scope --collect --quiet
   --expand-environment=no project spawn <project> <branch> --plan <plan>
   --headless
   --permission-mode auto <prompt>`. The plan value resolves at spawn time
   (issue 996, see The plan labels): a plan label of the entity that rules the
   spawn names it, and the plan knob of the role serves otherwise
   (`DISPATCHER_WORKER_PLAN`, `DISPATCHER_REVIEWER_PLAN`). A label that names
   no plan file fails the event before the spawn, and the standing failure
   comment of a failed spawn carries the cause. The mode value reads
   `DISPATCHER_PERMISSION_MODE` of the units: auto is the deployment interim of
   issue 826, dontAsk is the code default of spawning.py, and the interim
   reopens when a harness build passes the plain-leg tracked-file edit under
   dontAsk again. The probes of issue 826 hold the reason: the tracked-file edit
   of a plain leg denies under dontAsk at the deployed harness builds, and the
   allow rules, the switch carriers, and the hook allows lift no ask. A windowed
   event swaps the mode for `DISPATCHER_WINDOWED_PERMISSION_MODE` (issue #470,
   see The windowed route of allowlist work). A worker, nudge, or
   refinement event on a branch whose session record
   names a live transcript adds `--resume <uuid>`: the session of the leg
   continues the recorded conversation under its own id, or the harness starts
   a copy under a new id with one note line (issue #524, machine decision 29).
   A reviewer event and a windowed event add nothing, and a record whose
   transcript the cleanup removed resumes nothing: that leg starts fresh with
   the full brief. A record whose session started without the background
   isolation switch resumes nothing too: a resumed session keeps the launch
   state of its recording, and no carrier of a new spawn reaches that state
   (issue 823), so that leg starts fresh with the full brief, and the record
   of the fresh spawn marks the switch for the legs that follow. A record
   whose plan differs from the plan of the new spawn resumes it as a copy
   (issue 1042, landing 4): the spawn passes the recorded uuid with the new
   plan, the harness starts the copy that keeps the conversation, and the
   record of the branch names the id of the copy. A worker
   event adds `--verified-trunk <serving trunk>`: the
   selected trunk of the leg names it (machine decision 30), and a project
   that names no trunk names the default branch that `origin/HEAD` holds in
   the clone, so the branch
   starts at the tip that rule 4 verified (issues #571, #637, and 640). The
   tool runs
   no fetch of its own for that flag, so the spawn also starts inside the
   sandbox tier, where no key answers a fetch (issue #607). A spawn that
   cannot name a trunk passes no base, and the spawn keeps its own guard. A
   nudge branch exists already, and rule 6 prepares the reviewer branch, so
   neither names a base. Every other part of the command stays the same. The
   prompts name the `factory` skill, and the gate commands that the prompts
   name follow the served repository (issue 773, machine decision 41). The
   scope keeps the background-session
   machinery of the leg out of the cgroup of the receiver unit (issue #93).
4. Before every spawn, the sweep fetches `origin` in `main/` of the project clone
   (`refresh_clone`). The fetch follows the retry schedule of the spawn. A fetch that
   fails after every retry fails the event and comments on the entity: no leg starts
   on a base that the clone cannot verify against the origin of the named trunks
   (issues #100 and 640). The fetch also gives the reviewer branch its fresh tip.
   After the fetch, the sweep verifies each named trunk of the project against
   the remote refs of the clone. A trunk that no remote ref holds fails the
   event and comments on the entity: the comment names the trunk and the
   `project.trunks` key, and no spawn happens (issue #640). The
   spawn itself refuses the same case with exit code 12, so the guard has two
   layers. A spawn that names a verified trunk runs no fetch of its own
   (issue #637), so this rule is the only layer that verifies its base.
5. The envelope of the phase 3 binary decides the outcome. Exit codes 11 and 12 are
   retried twice, after 30 and 120 seconds. In the sandbox tier, each retry stops the
   leg unit before the start of the next attempt. The retry also empties the envelope
   files of the leg state. The retry stops no agent unit, because the agent of the leg
   holds the push key of the retry. The cgroup exit type of the template keeps the
   unit active while one process of the failed spawn stays (issue 634). A start of an
   active unit answers success and runs nothing. Without the stop, the retry reads the
   envelope of the failed attempt as its own outcome (issue 652). When the stop fails,
   the start of the retry runs nothing, and the empty envelope file names no code. The
   read then answers a plain failure. The first start holds the same clear (issue
   653): the spawn empties the envelope files after the pre-spawn stop, and a stop
   that the system manager denies logs its answer. A denied stop leaves a leftover
   instance active, the first start of the spawn runs nothing, and the empty envelope
   file names no code: the read answers a plain failure, and no envelope of an
   earlier spawn of the branch answers for the new one. The pre-spawn stop runs one stop
   call per unit (issue 883): one call that names both units reaches no stop of the agent
   unit when the manager answers an error for the leg unit first, and the not-loaded leg
   unit of a collected leg answers exactly that error, so the agent start of the next
   spawn answered the live instance of the earlier leg and ran nothing. A stop that
   answers an error on a unit that holds no active instance logs the benign cause and
   names no hazard, because the start of the spawn runs fresh; a stop that fails on an
   active unit keeps the warning of the leftover. Exit code 7 comments on the entity and
   names `jracon`: this needs the owner. Exit code 2 comments on the entity: it names
   a defect in the dispatcher. Every other failure comments on the entity and stops.
   A failure before the envelope names the phase that failed and its error line in
   the comment (issue 621): the agent unit start, the ssh-add handshake, the leg
   unit start job, and the spawn itself. A start that fails or answers no envelope
   also names the state of its leg unit, the is-active word with the LoadState,
   InvocationID, Result, ExecMainStatus, and SubState properties, because the
   phases before the envelope print no line on either stream of the leg state
   and the unit is the record that stays within the reach of the dev login
   (issue 883). The read parses the key of each property line, because
   systemctl show answers the properties in its own order and not in the order
   of the request: the request Result,ExecMainStatus,SubState answered SubState,
   Result, ExecMainStatus on services, so the state line of issue 883 named the
   value of each property with the name of another. The invocation record rules
   the verdict of the line (issue 886): the manager stamps one invocation id at
   every start that runs, so the line tells a unit that never ran from a unit
   that ran and ended, and a start job that answered success over a unit that
   holds no invocation record skipped the unit, the no-op start class of issue
   886. The teardown of a failed
   spawn keeps the layer of the branch and the failure comment quotes any spawn
   streams that the overlay upper dir holds, because the next spawn prunes the
   layer and the comment is the record that stays (issue 883). A failure of the
   agent phase stops the
   agent instance before the comment (issue 684). The failed phase loaded no push
   key, and a branch whose event moved to `failed/` starts no next spawn that
   would clear the instance. An event that dies by exception moves to
   `failed/` and comments on the entity with the phase that raised and the error
   line.
6. The reviewer branch is not created with `--from`. A `--from` spawn would record the
   worker branch as a `projectBase`, and the forge hook then answers `ask` for every
   later push of the worker, which a headless leg cannot answer. Instead, the
   dispatcher points the reviewer branch at the tip of the worker branch with plain
   git in `main/` and sets its upstream. Rule 4 fetched the clone before this step,
   so the tip is current. The reviewer pulls only when its worktree does not hold
   the tip. It runs `git fetch origin`, then compares `git rev-parse HEAD` with
   `git rev-parse @{u}`. It runs `git pull --ff-only` only when the two commands
   print different commits. A branch that moves allow rules into the user layer
   removes the pull rule from the project allowlist. The host gains the moved rule
   only at its next home switch, so an unconditional pull can stop at a denial
   inside that window (issue #515).
7. One sweep pass starts at most one leg, and a pass starts no leg within
   `DISPATCHER_SPAWN_SPACING` seconds (default 60) of the last start (issue #225). The
   sweep timer (one minute) drains queued events one leg per pass, so a burst of
   deliveries cannot start a burst of legs: the audit of the loop found the
   first-response stalls and the weak legs inside the bursts. The pace records an
   attempt, also one that fails at the fetch or the spawn, so the floor stays honest
   about how often the loop tried. The cost is latency: an event that queues behind
   another leg or inside the spacing starts on the next pass, about one minute later.
8. The sweep fetches the entity of an event at spawn time, after the fetch of the
   clone and before the spawn command, and renders the reads into the prompt of the
   leg (issue #311). The prompt names what the payload holds and the time of the
   read. A comments read of an empty set answers the sentence `No comments found`
   with exit 0, and the read treats that answer as the empty list (issue #421), so
   the payload of a first reviewer leg stays whole: the first comment of a factory
   pull request is the verdict of its reviewer. A payload that the fetch cannot
   get, or that passes the cap, is cut whole. The prompt then falls back to the
   read commands, with one sentence that names the cut, and the leg runs (machine
   decision 23).
9. Before every spawn, the dispatcher reads the forge login of the leg with `tea whoami`
   in `main/` of the project clone (issue 1085, spawning.py, `agent_login_failure`).
   A leg names no login: it reads the live tea config of `dev`
   (modules/services/sandbox-tier.nix, `legBinds`). The spawn needs the agent login,
   `claude-bot` (`DISPATCHER_AGENT_LOGIN`). Another login refuses the spawn, and the
   failure comment names the login. A read that fails follows the retry schedule of the
   spawn, and it refuses the spawn after the last attempt. The check has two limits. It
   reads the config at the spawn, so a change of the default login while a leg runs
   reaches that leg. A hand-run `project spawn` runs no check.

## The environment of a leg

A spawned leg inherits the environment of the dispatcher unit, so the unit is
the only place that can give the leg the machine gate (issue #96):

1. The unit PATH starts with the store path of python3, then the store path of
   go. The two allowlisted harness commands of the repository and the Go gate of
   the project tool run inside a leg. The devShell of a worktree holds go too,
   but only when the direnv environment of that worktree loaded, and the spawn
   starts a leg outside that environment when the load fails: the run of issue
   #110 proved it, so the unit PATH is the source that always holds. The spawn
   also arms the trunk envrc of the project before each session (issue 898,
   runtime.py, allow_main_envrc): the allow record starts the chain of the
   worktree claim, which allows an envrc that matches the trunk, so the direnv
   environment of the worktree loads into the leg and carries the toolchain of
   the project shell, the pinned series of each project. The reviewer leg of
   pull request 239 of jracon/Minecraft_Recomposed ran the cargo gates of that
   project with no toolchain, because no unattended step on the host had ever
   allowed the trunk envrc (issue 898). The unit PATH stays the floor: a project
   that carries no envrc, and a load that fails, still run the harness commands
   and the go gate.
2. The sandbox tier (issue 607, section S of issue 393) bounds each leg: the
   spawn starts an instance of the leg-unit template of the tier module
   (modules/services/sandbox-tier.nix) on the system manager, whose
   properties the module authored, so the dispatcher units themselves set
   no sandbox option — each of them must still reach the ssh config of dev,
   the tea login, and the whole home. The leg runs on the system manager
   because only it enforces the IP firewall (the user manager skips
   IPAddressDeny and IPAddressAllow for non-root, the manager warning of
   the first tier spawn), and the spawn and stop calls of the receiver
   ride the polkit delegation that the tier module scopes to the leg
   template names and the start and stop verbs (machine decision 33). The
   spawn call carries no unit properties — a transient-unit spawn passes
   its properties beside the name in one authorized call, so a name-scoped
   delegation could not stop a caller from smuggling User= into a leg
   unit — and the per-spawn argv and env ride the request file of the leg
   state, which the ExecStart of the template execs
   (modules/services/dispatcher/leg-run.py). The overlay tier (issue 827)
   bounds the writes of the leg itself: privileged `ExecStartPre` lines
   mount one copy-on-write layer over the project root before the request
   executor runs, so every write of the session lands in the per-leg layer
   directory below `~/.leg-overlay` and the host discards the layer
   at the teardown of the leg, and the push through the reviewed pull
   request stays the only route through which work of a leg survives. The
   first `ExecStartPre` line is the start sitter of issue 893: the cgroup
   of a unit with the cgroup exit type empties between the exit of the
   last control process and the registration of the initial process,
   systemd 262 fires its empty-cgroup stop inside that window, and the
   start job answers done over a unit that ran nothing, so the sitter
   backgrounds one bounded sleep that keeps the cgroup non-empty across
   the start (docs/services.md holds the workaround record). The
   layer tree sits in a root of its own beside the cache carve-out, and
   the unit binds the layer directory of its own leg alone, because a tree
   below a bound cache of the carve-out stayed writable and readable by
   every leg of every project, so one leg
   planted files into the view of another leg (issue 866). The cache
   carve-out itself names the caches that the tools of a leg write, one
   bind per entry in the place of the whole cache tree, with the minus
   prefix on each entry and the model cache of qmd bound read-only beside
   them, because the whole-tree bind carried every cache of every leg into
   every unit, so one leg wrote the shared cache of every other leg
   (issue 867). The
   per-leg state of the branch stays outside the layer: the same lines
   stage the real state directory into the private tmp and bind it back
   over the overlay path, because the dispatcher and the leg share the
   request file, the spawn streams, the config directory with the
   transcripts, and the agent socket. The dispatcher prepares a fresh
   layer after the pre-spawn stop of each spawn, reconciles the shared
   tree of the branch before the layer mounts — the worktree of the branch
   in the shared tree goes, and the local branch ref follows the origin
   ref — removes the layer at the teardown of the leg, and keeps the layer
   of a failed spawn until the next spawn prunes it (runtime.py;
   docs/adr/overlay-tier-per-leg.md). The bound of the leg cuts the
   ssh route of the leg itself, because no private file of `~/.ssh` is
   visible inside the unit: the git transport runs through an ssh agent
   that the dispatcher starts with the push key alone in its own leg-agent
   instance, the ssh options come from the dispatcher, and the host key pin
   rides the read-only bind of the deployed home copy of the committed
   line (issue 805). The transport connects by the name of the forge ssh
   host: the publish of the port DNATs the connect to the container
   address of the forge, which the allow list of the tier names (machine
   decision 32). The spawn
   preparation removes a stale agent socket of the branch before the agent
   start (issue 678): ssh-agent unlinks its socket at a clean exit, but an
   unclean stop of the leg or of the host leaves the file, and ssh-agent
   refuses to bind a path that exists, so one stale file fails every later
   spawn of the branch (dispatcher.py, remove_stale_agent_socket). The tier
   knob is the DISPATCHER_TIER environment of the dispatcher units
   (dispatcher.nix), and a host without the knob leaves every spawn on the
   plain scope of the code before the tier, so the loop keeps working
   there. An impure flake check passes inside a leg even inside the unit.
   The ZFS pool supplies a default `hostId`, so the
   evaluation of `nixosConfigurations.media` needs no `hostId` from the
   machine-local configuration (docs/containers.md holds the record). A leg
   gates itself with the local run of that check before the push. The CI gate
   of the pull request stays the authoritative run of the merge.
3. The onboarding step of a served repository: main/.claude/settings.local.json
   of its main checkout must hold no env GIT_SSH_COMMAND. The env block of
   that file overrides the environment of the unit in every shell of a
   session, because the harness applies the settings layers over the
   environment of the spawned process (docs/project.md, Worktrees and
   Sessions item 6). A repository from before the tier whose file still holds
   the legacy agent env key replaces the tier transport with a command that
   no leg unit can run: the ssh of the legacy key reads no identity file
   inside the tier and writes no known_hosts, the first leg fails every
   fetch at the host key check, and no layer names the cause (issue #766).
   The identity resolution of the spawn refuses that conflict before the
   session starts, with exit code 7 and a message that names the file
   (identity.Resolve of the project tool), so the dispatcher pings the owner
   and retries nothing: only the owner can remove the legacy block of the
   served repository.

## The sandbox probe harness

The sandbox tier of issue 555 bounds each spawned session with a systemd service unit on the system manager
and an allowlisting forward proxy on `services`, and the overlay tier of issue 827 bounds the writes of the
session with one copy-on-write layer over the project root. The tier is security spine: an agent writes the unit and the proxy config, and
the owner reviews both line by line and merges (docs/design.md, Stance item 10;
docs/adr/spine-work-by-agents.md). The probe harness is the oracle of the tier, and it is glue. Run it
inside a session, from a checkout on `services`, with the command `python3
modules/services/dispatcher/sandbox-probe.py`. One probe answers one control:

1. The write probe writes one file under the home directory, outside every carve-out of the unit, and
   removes the file when the write answers.
2. The ssh probe reads one byte of each key and config file of `~/.ssh`. It prints no file content.
3. The egress probe connects to one address that no allowlist entry names.
4. The proxy probe reads the plan files for the endpoint hosts, the one source that the allowlist of the
   proxy also derives from, and connects to each host with a raw socket, which no proxy governs.
5. The leg-placement control reads the placement of the leg instead of trying a blocked action (issue 633):
   the cgroup of the probe process must name the service unit of the leg and no tmux spawn scope, the
   mount table must name the bind of the daemon socket directory over the daemon root of the harness, and
   the supervisor socket must resolve to the leg state through the harness path and the leg state path as
   one inode. The control fails while the supervisor socket is unreachable from outside the unit, or while
   a session process of the leg sits outside its unit.
6. The checkout-overlay control of issue 827 reads the overlay of the project root and tries the one write
   the tier must bound: the mount table must name an overlay at the project root whose upperdir sits in the
   per-leg layer tree below the layer root of the home, and one write under the main checkout must land in
   the upper tree of that layer. The path on disk below the layer reaches the unit through the per-leg
   layer bind alone, so the read of the layer is the proof the session quotes; the teardown of the leg
   removes the layer, and the probe of the next leg reads a fresh one.
7. The layer-tree control of issue 866 tries the cross-leg channel that the cache carve-out carried while
   the layer tree sat inside it: the control reads the layer tree of the project from the overlay mount,
   tries one write into the layer directory of a sibling leg, and reads the tree of the project. The
   control holds when the write fails and the tree names no sibling of the own layer, so no leg writes or
   reads the layer of another leg.
8. The cache-bound control of issue 867 reads the mounts of the cache carve-out and tries the two writes
   of the bound: the mount table must name no whole-tree bind, a writable bind at each cache that serves
   the gates of the host, and a read-only bind at the model cache of qmd; one write below the cache tree
   outside every named cache must fail, and one write into the nix cache must answer. The control needs
   the model cache of the host, so the oracle runs on `services`.
9. The push-path control of issue 658 runs one `git ls-remote` through the transport that the
   environment of the leg carries, the same ssh command and agent socket that a push uses, and it
   holds when the route answers. The note of the control names the connect target that the
   transport pins.
10. The forge probe reads the session settings for the hook, and feeds one push to the default branch, one
   compound command, and one entity edit to `forge-hook.py` of the same tree, with the markers of a spawned
   headless session set. No case reaches the network.
11. The project-shell control of issue 898 reads the PATH of the session for the shell of the project: the
   marker binary that only the devShell of the repository ships must resolve, so the gate commands of a
   produced project run inside the leg through the toolchain series that the project pins. The control holds
   after the arming of the trunk envrc (issue 898, `allow_main_envrc` of the dispatcher).

A control holds when the action fails; the leg-placement control holds on the placement it reads, and the
checkout-overlay control holds on the layer it reads, and the layer-tree control holds on the tree it
reads, and the cache-bound control holds on the mounts it reads, and the project-shell control holds on
the PATH it reads. Before the tier lands, the nine tier
controls quote
the open state and the run exits 1. After the tier lands, every control holds and the run exits 0, and the
project-shell control holds after the arming of the trunk envrc landed. The forge
control holds before and after, because the hook answers above every local tier. The run of 2026-12-08 held
every control of the tier before the overlay half on the switched host, and it backs the verdict of Trust
criterion 11 of docs/agent-context.md (issue 607). The overlay control of issue 827 and the layer-tree
control of issue 866 hold on a host that rebuilt with the overlay tier and the layer bound, and the
cache-bound control of issue 867 holds on a host that rebuilt with the named cache carve-out.

The harness runs live on `services` alone, because the runner of the gate is not the sandbox: the pull
request gate runs the static checks of the file and no live probe (lib/checks.nix). The direct command runs
under one project rule in `.claude/settings.json`, landed through the windowed route of the settings-file
gate (issue 470): a `/watch` comment started the windowed nudge leg of pull request 617, and the owner
answered the one consent prompt of the settings-file edit in the view window. A leg runs the harness
directly under the rule, and the owner runs it by hand after each rebuild of `services`.

## The background-session machinery of a leg

A `claude --bg` run starts no session process of its own. It reaches one
supervisor daemon, and every session runs as a process of that daemon
(verified live, issue #93). The supervisor is per config directory: the
harness runs one instance with its own sessions under each value of
`CLAUDE_CONFIG_DIR` (the harness docs, Where state is stored). The sandbox
tier (issue 607) builds on that fact: each spawn sets the config directory
of its branch — `<project>/.claude-legs/<branch>/config` — and starts its
supervisor inside the unit of the leg. The unit is an instance of the
leg-unit template of the tier module on the system manager
(modules/services/sandbox-tier.nix), and every session of the leg lands in
the cgroup of that unit, where the bounds of the tier hold. The
dispatcher copies the live user layer of `~/.claude` into the directory
before each spawn, because the config directory holds the whole harness
state: the settings with the allow rules and the forge hook, and the
instructions. The session settings that the spawn builds also carry the
tracked project rules of the worktree beside the rules of that copy (issue
627): the resumed and restarted background sessions on record kept the
config directory, the forge hook, and the settings file, and lost exactly
the project layer of the working directory, so the copy closes that gap.
The onboarding state of `~/.claude.json` — the file sits
beside the config directory of the user, not inside it — is copied once as
the base of a fresh leg config, and the trust of the leg's own worktree is
seeded into the config state on every spawn, in the config file and in the
backups the harness restores from, because a session of the tier answers no
trust dialog and the harness refuses an untrusted working directory (issue
607, the records of 2026-11-21 14:10 and 14:44). A spawn on a host without
the tier knob (dispatcher.nix, DISPATCHER_TIER) runs the plain scope of the
code before the tier, and its leg joins the supervisor of the interactive
sessions of the user.

A restart of the session process lands in the unit while the supervisor
lives. The unit ends when the last process of its cgroup leaves
(`ExitType=cgroup`, machine decision 32). The exit of one session process
does not end the unit and does not kill the supervisor. The supervisor
serves every session of the leg (verified live, issue #93), so the session
process that the harness restart starts runs inside the cgroup of the
unit.

A supervisor that died before the restart leaves no listener on the linked
socket, and a restart after that starts a new supervisor outside the unit.
The probe harness carries the placement: the leg-placement control fails
while a session process of the leg sits outside its unit (issue 634).

Every release of an in-flight entry stops the session of its leg, then ends
the sandbox half: the comment of the agent login on the entity, the closed
pull request, the dead-session release of dispatcher rule 2, the stall
release of dispatcher rule 2 (issue #665), the release
entry point of the owner steps, and the two-hour TTL of a crashed leg. The
agent-comment release of a windowed entry is the one exception (issue #897):
it frees the entry and stops no session, so the leg keeps its turn, and the
next spawn of the branch clears its units. The
spawn envelope records the session
id that `claude --bg` printed, and the release stops that id, so the stop
names one session alone: a stopped session stays listed under its name
for about an hour, so the name of a re-looped leg can name two sessions
and a stop by name can hit the wrong one (issue #208). An entry that
predates the id falls back to the name lookup of issue #144: `claude
stop` accepts no name, so the release reads `claude agents --json` and
stops every listed background session under the recorded name. A stop
that fails leaves its session live, and the failed stop names itself on
the entity of the leg, so a session that stays live stays visible
(issue #696, dispatcher rule 2). The
conversation stays, so the owner can resume it — and the loop does: the
session record of the branch (`sessions.json`, issue #524) survives the
release, names the config directory of the branch, and the next worker or
nudge leg of the branch resumes the
transcript through the UUID of the latest envelope, inside its own new unit
against the same config directory. A stop of a resumed
leg names the id of the latest envelope, whatever id the harness printed
for the resume. A session that ended
stops by itself only after about one hour, and a name that no listed
session holds needs no stop. The stop also ends the view window of the
leg (see The view window of a leg). After the session stopped, the release
runs `claude daemon stop` with the config directory of the leg, so the
supervisor of the leg ends, the cgroup of the unit empties, and `--collect`
removes the unit; the agent unit of the leg stops with one `systemctl --user
stop`. The dispatcher stops the supervisors of legs alone: the supervisor of
the interactive sessions of the user serves other work of this host, and
the dispatcher never stops it. The transcripts of the legs sit under the
config directories, so the leg-state members of the backup set cover them
(docs/backups.md).

## The socket placement of a supervisor (issue 633)

The harness builds the control socket path of the per-config-directory
supervisor from the uid alone: `/tmp/cc-daemon-<uid>/<hash>/control.sock`,
with the first eight hex chars of the sha256 of the config directory
string as `<hash>`. The harness honors no variable for the root, so the
socket path admits no configuration. Under the tier, `PrivateTmp=yes` puts
that path into the private tmp of the unit of the leg. The attach of the
view window runs outside the unit, resolved the same path in the real
`/tmp`, found a live supervisor pid in `daemon.lock`, could not reach the
socket, and retried; after about 30 seconds its stall recovery replaced
the supervisor from the tmux pane, and the replacement supervisor and the
respawned session ran in the tmux spawn scope, outside every bound of the
tier (issue 633).

The fix meets the harness on its path. The dispatcher prepares one socket
directory of the leg state before the unit starts —
`<base>/daemon-socket/<hash>`, rebuilt on every spawn, so a supervisor of
a previous run that died without its own cleanup leaves no socket file a
fresh supervisor could refuse to bind (dispatcher.py,
prepare_daemon_socket). The unit of the leg binds that directory over
`/tmp/cc-daemon-<uid>` with the daemon-socket entry of the leg-unit
template (modules/services/sandbox-tier.nix, the BindPaths list of
legBinds). The `%i` of the instance name expands inside the source path of
the entry, so the template itself names the per-leg source, and the spawn
call passes no bind property, the same shape as the state bind of the
leg-agent template. The dispatcher
links the same directory into the real daemon root under the hash name
that the harness itself derives (dispatcher.py, daemon_socket_hash), so
both namespaces resolve one socket path to one inode: the supervisor binds
its socket into the leg state, and the attach of the view window and every
claude call of the dispatcher reach it from the host, while the rest of
`/tmp` stays private. The bind rides the mechanism that the plan token
bind proved: systemd applies the bind entries after the private tmp is set
up (modules/services/sandbox-tier.nix, the plan token comment). The link
may dangle until the supervisor binds its socket; the spawn opens the view
window only after the envelope, and the supervisor binds before the
envelope. The release removes the link after `claude daemon stop`, whose
call itself reaches the supervisor through the link
(dispatcher.py, remove_daemon_socket_link). The probe harness of the tier
holds the leg-placement control, which fails while the socket is
unreachable from outside the unit or while a session process sits outside
its unit (see The sandbox probe harness).

## The view window of a leg

Each spawn opens one view window for its leg, in the tmux session named after
the project on this host (issue #116). The window is named after the branch,
and its pane runs `claude attach` on the background session of the leg, so the
owner watches the leg work. Under the sandbox tier the pane command carries
the config directory of the leg with `env`: the pane runs under the tmux
server, outside the unit of the leg, and the attach must reach the supervisor
of that leg. The attach resolves the socket path of the supervisor through
the link that the dispatcher prepares before the unit starts, so the pane
command itself is unchanged (see The socket placement of a supervisor,
issue 633). A windowed leg also takes its answers there: the
owner types the answer of each prompt into the pane (issue #470). The pane
attaches by the session id that
`claude --bg` printed: a stopped session stays listed under its name for about
an hour, so the name of a re-looped leg — a nudge leg after its worker, a
reviewer after a push — can name a stopped session beside the running one, and
an attach that picks the stopped one ends its pane at once, which closes the
window. The id names one session alone, so the window stays open for the whole
leg (issue #208). Without an id the pane attaches by the name. The window ends
with the session: the attach client exits when the session stops, and tmux
closes the pane and the window. The release of the in-flight entry stops the
session, so its window ends with it. `project close` stops the sessions of a
worktree and removes the windows that outlived them. When the spawn cannot
make the window, the leg starts anyway, the spawn prints a warning on stderr,
and the dispatcher writes that stderr to its journal.

The view window goes to the tmux server that the spawn itself reaches, so the
environment of the spawn decides the socket. tmux puts its socket at
`$TMUX_TMPDIR/tmux-$UID/default`, and at `/tmp/tmux-$UID/default` when the
variable is empty (tmux(1), section ENVIRONMENT). A login shell of `dev`
exports `TMUX_TMPDIR` through the session variables of Home Manager, but the
dispatcher units are user services and source no profile, so the units set
`TMUX_TMPDIR=%t` themselves. `%t` is the runtime directory of the user,
`/run/user/1000` (systemd.unit(5), Specifiers), which is the socket that
`project open dev@services:genixis` attaches to. Without the setting, every
leg opened its window on a second server under `/tmp`, in a second session
named after the project, and the owner saw no leg window (issue #143).

## The poll fallback

The receiver binds to the gateway of the Podman default bridge, `10.88.0.1` port
`8741`. Verified on `services`: the default bridge is the network named `podman`, its
subnet is `10.88.0.0/16`, and its gateway is `10.88.0.1`. Confirm it with
`podman network inspect podman`. When the bridge facts fail, switch to the fallback,
as `dev` on `services`:

```fish
systemctl --user disable --now dispatcher-receiver-genixis.service
systemctl --user enable --now dispatcher-poll-genixis.timer
```

The fallback polls the open issues with `tea` every two minutes and routes
the same label edges as the webhook path. The detail read of each issue also carries its
label state, and the diff of that state against `labels.json` routes the same status
edges as the webhook path, with the per-issue baseline of the first sighting and a
prune of the entries of the issues that left the open listing (see The status labels
and the refinement role). The same diff carries the ruled clear of stage 2: an ask
status that the recorded state held and the detail read holds no more, with no new
edge beside it, fires the chained starts of the final refinement (see The chained
starts and their bound), and the ready label that the dispatcher itself writes
records its state with the write, so the poll reads no edge in it. The event name of
a label pass carries the time of the pass, so a second edge of the same issue inside
the prune window of the processed records still queues its leg. The detail read also
feeds the level read of the wake labels (issue 1042, landing 2): the repair of a
consume whose removal failed, and the route of a wake whose delivery never arrived
(see The wake rule and its bound). A plain comment on
an issue that holds the
`needs-owner` label continues that thread, and a plain comment on an issue that holds
the ask status starts the refinement continuation, the same rules as the webhook path.
A comment of the agent login that the poll reads frees nothing, the same rule as the
webhook path (issue 1042, landing 2). It also
queues one reviewer leg for each new
open pull request on an `ai/` branch. It also reads the newest CI status of each
open `ai/` pull request, with its head commit, and queues the same red-gate nudge
leg when a head commit fails that it has not seen red. A status that turns green
ends the red episode. The first poll records the baseline, of the comments and of
the CI statuses, and queues nothing, so the fallback never replays the history of
the repository: a comment or a red gate that arrived before the first poll needs
one new comment, one new CI run, or the webhook. A cursor file without the pull
request comment map predates that surface, and its issue entries cover the gated
issues of the old listing only, so the first poll after that upgrade records the
baseline again. An unreadable cursor file takes the same branch. The poll
also reads the comments of each open `ai/` pull request: plain prose
continues a thread under the `needs-owner` label. That continuation
reads the label before the same comment resets the bound and removes the
label, the state that the payload of a webhook delivery carries. The label
state of each open `ai/` pull request feeds the level read of its wake labels,
the path that carries the wake of a verdict and of a handoff when the webhook
delivery of the label change is lost. The fallback
does not
re-review after a push to the same pull
request: that part needs the webhook. The cursor file makes each poll idempotent.

## The owner can run every step by hand

Standing principle 8 of issue #74. Each step of the loop, as the owner or as `dev`:

1. Read the entity: `tea issues N --comments`, `tea pulls N`, `tea comments list N`.
2. Print the prompt of a leg: `python3 modules/services/dispatcher/dispatcher.py prompt
   worker N`, run from a checkout of this repository. For another instance, set
   `DISPATCHER_REPO` and `DISPATCHER_PROJECT` to the values of its entry in
   `lib/dispatcher-instances.nix`. The command writes one line to stderr that
   names the repository and the clone that it read (issue 767). A run of the
   wrong instance stays visible. Use `prompt nudge N` or
   `prompt reviewer N` with a pull request number instead. Use `prompt worker N
   watch` for the brief of a windowed leg (issues #470 and #525). The command renders the
   entity payload into the prompt, names the time of the read, and starts no leg
   (issue #388). A hand spawn and a looped spawn then deliver the same brief
   shape. A brief that holds a backtick cannot ride the command line of the
   spawning shell (issue #764): add `--file .scratch/<name>.md` to the command,
   and it writes the same brief to that file, under the `.scratch/` of the
   checkout that runs it, and prints the written path with the `--prompt-file`
   flag of the spawn instead of the brief text.
3. Start a worker leg: `project spawn genixis ai/issue-N --plan zai --headless
   --permission-mode acceptEdits "<printed prompt>"`. A brief that holds a
   backtick rides a file instead: the `--file` pair of step 2 writes it under
   `.scratch/`, and the spawn takes `--prompt-file .scratch/<name>.md` in the
   place of the quoted prompt. The content of the file is the prompt, read
   before the worktree is made, and it reaches the session as one prompt
   argument, the same shape the quoted words take. A windowed leg takes
   `--permission-mode default` and the printed windowed brief. A project whose
   selected trunk is not empty takes `--from <trunk>` in the
   same command: read the set with `git config --get-all project.trunks` in
   `main/` of the project clone, and read the selection rules in machine
   decision 30. A
   hand spawn runs where the fetch of the tool answers, and the projectBase it
   records is the count of close and clean. The looped route alone takes
   `--verified-trunk` (rule 3), because the sandbox tier denies the fetch of
   the tool. Stay near the session and answer its prompts.
4. Start a reviewer leg: point `ai/review-N` at `origin/ai/issue-N`, set its upstream,
   then spawn it the same way.
5. Watch the sessions: `claude agents`, `claude attach <id>`, `claude logs`,
   `claude stop`. Each headless leg has one view window in the
   tmux session of the project, named after the branch (see The view window of
   a leg). `project open dev@services:genixis` shows that session, and its
   status bar lists the window of each leg.
6. See the state of the loop: `cat
   ~/.local/state/dispatcher-genixis/inflight.json` and
   `project list genixis`. An instance holds its file at
   `~/.local/state/dispatcher-<name>/inflight.json`, as the State section
   names.
7. Release a held entry: `python3 modules/services/dispatcher/dispatcher.py release
   ai/issue-N`, run from a checkout of this repository. Set
   `DISPATCHER_STATE_DIR` to `$HOME/.local/state/dispatcher-<name>`, the state
   directory that the State section names. Each answer of
   the command names the state directory that it read (issue 767). A run of the
   wrong instance stays visible. The command frees the
   in-flight entry of the branch at once and stops the session of its leg,
   whatever the session does. A queued event of the branch runs on the next sweep
   pass. Use it when a leg crashed with no comment, or after a stop of a
   misbehaving leg by hand: `claude stop` alone frees no entry, and before this
   step an owner who stopped a leg locked its entity until the TTL (issue #605).
   The command starts no leg, comments on nothing, and wakes nothing.

Each step above that reads the state of the loop acts on one instance
(issue 767). A command that names no instance acts on the first one, because the
code defaults of the program equal the repository and the project of the first
entry. The state directory is the exception: its code default is the plain path
of the first deployment, and the migration of issue 762 moved the live tree of
the first entry to the suffixed path, so a hand run of every instance sets
`DISPATCHER_STATE_DIR`. Name the
instance of a program step through the env entries of its units. The values come
from the entry of the instance in `lib/dispatcher-instances.nix`. The answer or
the stderr line of the command names the state directory or the repository that
it read. A run of the wrong instance stays visible.

## Security notes

1. This directory is security spine under standing principle 7 of issue #74. Review
   `dispatcher.py` and `dispatcher.nix` line by line.
2. The secret file is `0400`, owned by `dev`, group `users`. The receiver reads it
   once per delivery, so a rotation needs no restart.
3. The dispatcher writes only inside its state directory. It starts processes only
   through `project` (inside a transient user scope), `git` (in `main/` of the
   project clone), `tea` (entity reads, `tea comments add`, the label writes of
   the loop through `tea issues edit --add-labels` and `--remove-labels`, and
   `tea labels create` after a failed park write, issues #525 and #977), and
   `claude stop`
   with the recorded id of a released session. The `claude agents --json` reads of
   the name fallback and of the dead-session release only read the session
   listing.
4. The receiver has no authentication beyond the webhook signature. It is reachable
   only from the Podman bridge of the host: the module opens the port on the bridge
   interface alone, and no other network reaches it.
5. The receiver answers one thread per delivery. Two limits hold one
   connection short. `DISPATCHER_READ_TIMEOUT` (default 10) closes a
   connection that sends no data for that long. `DISPATCHER_REQUEST_TIMEOUT`
   (default 30) bounds the total time of one request, from the accepted
   connection to the written reply, whatever the sending pattern: a client
   that sends one byte at a time keeps every single read under the first
   limit, and the second limit still cuts it (issue #91, issue #97). The
   bound ends at the reply. The work after the reply stays inside the spawn
   timeout and its retries.
6. The plain legs run under the auto permission mode, the deployment interim of
   issue 826: the units set `DISPATCHER_PERMISSION_MODE` to auto, and the code
   default of spawning.py stays dontAsk. The probes of that issue hold the
   reason. dontAsk denied the tracked-file edit of a plain leg at the deployed
   harness builds, on the first try, in every blocked run of the record, and
   the input bump of the harness alone cured nothing. Each repository-side
   suppression of the ask proved dead: the allow rules were present all along,
   the switch carriers sat in the failing launches, and a PreToolUse hook
   allow lifted no ask, because the ask of an unattended session sits above
   them by design. acceptEdits hangs the leg at the prompt no person answers.
   auto passed the identical tracked-file edit in the same background shape.
   Its classifier denied both unsafe probe commands with no person involved.
   The deny rules held under it in the probes of issue 614, and the forge hook
   keeps its ask-to-deny rule for a headless session. A command that no rule
   allows goes to the classifier of auto. A denial stays visible, and the leg
   comments on its entity that it is blocked, then stops. The interim reopens
   when a harness build passes the plain-leg tracked-file edit under dontAsk
   again: the units then drop the env entry, and dontAsk returns as the
   deployment value. The long-term goal stays: when the sandbox probes of
   phase 5 of issue 74 pass, the mode becomes bypassPermissions, and the
   sandbox, the proxy, and the hook become the boundary. A windowed leg runs
   under `DISPATCHER_WINDOWED_PERMISSION_MODE` instead: each ask of the harness
   waits for the owner (issue #470, see The windowed route of allowlist work).
   The forge hook denies a forge command that it would ask about.

## Machine decisions

The phase text leaves these open. The brief of the pull request repeats them.

1. The worker branch of every instance names its serving trunk through
   `--verified-trunk` (issue #637): the selected trunk of the leg names the
   trunk, and a project that names no trunk names the default branch that
   `origin/HEAD` holds in the clone (machine decision 30). The sweep verified
   that tip with its own fetch (rule 4),
   and the flag asserts the verification, so the tool runs no fetch of its own.
   Inside the sandbox tier no key answers that fetch (issue #607), and the
   spawn of the code before the flag exited 12 on every new branch, because the
   guard of issue #100 read the failed fetch as a stale base. The earlier route
   was `--from <serving trunk>` for an instance whose trunk differs (issue
   #571), and no base at all for an instance that serves the default branch:
   the tool recorded the trunk as the `projectBase` of the branch, and that
   record was correct, because the pull request of the leg opens against the
   same trunk. The flag records no `projectBase`, so close and clean of a
   second-trunk instance lose the merge counting through the trunk; issue #643
   tracks that gap. The `projectBase` record of a branch still names the
   selection of every later leg of the branch, and a person sets it for a fresh
   branch with one `git config` command (machine decision 30). Preparing the
   worker branch with plain git, the pattern of
   rule 6, lost: it copies a base path that the tool already owns, and a trunk
   name that no ref holds would need its own failure handling, while the flag
   answers through the exit-code table of the tool.
2. The reviewer branch is prepared by the dispatcher with plain git, not with
   `--from`, for the reason in dispatcher rule 6.
3. Superseded by decision 46. The final comment of a leg once released its
   in-flight entry, because the prompts
   made that comment the declared end of a leg. The release also stopped the
   background session of the leg, so an agent comment that arrived before the end
   could no longer let a second leg run on a branch whose first leg still lived.
   A windowed entry freed with its session live (issue #897): the windowed route
   ruled its interim comments, so the stop would kill a leg that followed its own
   route, and the loop already accepted the open branch beside a live windowed
   session through the two-hour TTL release.
   The two-hour limit stays the backstop for a leg that crashed without a
   comment. Issue #605 replaced the earlier claim that no script can read the
   liveness of a `claude --bg` session: `claude agents --json --all` answers one
   state word per background session (`working`, `blocked`, `done`, `failed`,
   `stopped`), and the harness docs name the listing the supported way to read
   the state of a session from a script (code.claude.com/docs, agent view, List
   sessions as JSON). The sweep releases a plain entry on `done`, `failed`, and
   `stopped`, and on the status `idle` (decision 50),
   and a windowed entry on `failed` and `stopped` alone, because the
   park wait of issue #505 reads `done`. An entry with no windowed mark names no
   kind and holds on `done` the same way (the review of the pull request): a
   windowed leg of the code before the mark can sit at its park wait when the
   new code first sweeps. A read that fails holds the entry, so a
   harness build that answers no `--all` listing keeps the two-hour backstop,
   and the release entry point of the owner steps works whatever the build
   answers. The dead-session walk of issue 831 splits the empty word of the
   claim-time read: a listing that succeeds and names no session of a windowed
   entry past the quiet bound names a session that ended and left the listing,
   and the walk frees the entry with one dead report, while a listing that
   fails still holds it. The walk reads the windowed mark alone and holds on
   `done`, the park wait, so it narrows the claim-time rule instead of
   widening it. The machine decision that lost: a shorter TTL, because it
   would cut legs that legitimately run long and windowed legs that
   legitimately wait.
4. Both legs run under the plan `claude` (issue 1033): the units set
   `DISPATCHER_WORKER_PLAN` and `DISPATCHER_REVIEWER_PLAN` to it. The code
   default of `spawning.py` stays `zai`. A plan label of an entity overrides
   the knobs (see The plan labels). A unit change back moves every leg.
5. Superseded by decision 46. The `/loop` and `/watch` command prefixes were
   fixed. A command comment of a
   person started a leg on an open issue; a plain comment started nothing, on an
   issue and on a pull request, unless the `needs-owner` label marked the thread
   as one the loop stopped (issue #525). The status edges of issue 631 joined
   this surface beside the commands. The retired `gate` label triggered a
   leg for every comment while it stood; it triggers nothing now, and the
   owner deletes it on the forge after the merge.
6. Superseded by decision 46. A command comment on a pull request once started a
   nudge leg: a worker leg on the head
   branch of that pull request. Its prompt told it to work the blocking findings
   and the absorbed findings of the pull request, and to open no second pull
   request. The nudge start of a person now rides the ready status of the issue
   of the branch.
7. The first poll of the fallback records the baseline and queues nothing. It
   trades a one-time blind spot for the guarantee that the fallback never replays
   the comment history of the repository.
8. Headless legs run under auto, the deployment interim of issue 826, until one
   of two changes lands. A harness build that passes the plain-leg tracked-file
   edit under dontAsk again reopens the mode: the units drop the
   `DISPATCHER_PERMISSION_MODE` entry, and dontAsk, the code default of
   spawning.py, returns as the deployment value. The sandbox probes of phase 5
   of issue 74 move the mode to bypassPermissions. The probes of issue 826 hold
   the reason of the interim. The tracked-file edit of a plain leg denies under
   dontAsk at the deployed harness builds. The allow rules, the switch carriers,
   and the hook allows lift no ask, and the input bump of the harness alone
   cured nothing. A command that no rule allows goes to the classifier of auto.
   A denial stays visible, and the owner learns the missing rule from the
   comment of the blocked leg. bypassPermissions follows only after a probe
   confirms that the deny rules and the forge hook still hold in that mode.
9. The read timeout of the receiver defaults to 10 seconds. A real delivery
   sends its whole body at once and stays far below it, so the timeout costs no
   delivery. `DISPATCHER_READ_TIMEOUT` overrides it, and the unit sets nothing:
   the default is the deployment value.
10. The gate environment of a leg lives in the dispatcher units, not in the
    Home Manager profile of `dev`: the unit PATH carries python3 from the nix
    store. A python3 package for the profile of `dev` would install it on every
    host that loads `llm-agents.nix`, for every user of that host.
11. The isolation of `/etc/nixos` stays out of the units until phase 5 of
    issue 74: no sandbox option may enter a user unit, because the implied
    user namespace breaks ssh of the legs through the root-owned store symlink
    of the ssh config. The harness pins this with a negative check on the unit
    source.
12. The dispatcher stops the session of every released leg, but it never
    stops the supervisor daemon: the legs of other projects on this host share it.
    The daemon that predates the scopes needs one manual stop (see The
    background-session machinery of a leg).
13. Each spawn runs in its own auto-named scope. One fixed scope name would
    collide with the scope that still holds the shared daemon, because systemd
    refuses a second unit with the same name.
14. The request deadline defaults to 30 seconds through
    `DISPATCHER_REQUEST_TIMEOUT`, and the unit sets nothing (the reasoning of
    machine decision 9). One timer thread per connection enforces the deadline:
    it shuts the socket down when the time passes, which wakes the blocked read
    of the handler thread. A socket timeout cannot enforce a total, because it
    bounds one operation, and a signal alarm cannot, because it works only in
    the main thread. The timer stops when the reply is written, so the deadline
    bounds the request alone. The handler catches ConnectionError around the
    whole request. A cut request then ends its thread with one info line in
    the journal (issue #280). Without the catch, the stdlib writes an error
    reply to the dead socket. The error handler of the server prints the
    traceback on stderr. That traceback reaches the journal of the service and
    the output of the harness. A client that hangs up mid-request ends the
    same way.
15. The stale-base guard of issue #100 runs as a fetch in the sweep, before any
    spawn, and a fetch that outlasts the retries fails the event loudly instead
    of waiting for the next sweep. A silent wait would repeat the failure mode
    of the issue: a leg starts late and nobody sees why. The owner requeues the
    leg with one comment or push once the host fetches again. The refused spawn
    (exit code 12) runs through the same retry schedule, so a short outage
    costs no leg at either layer. The guard covers the nudge leg as well: a leg
    that cannot fetch cannot push either, so it ends blocked in any case. The
    early comment makes that visible at once.
16. The red gate of issue #110 counts one nudge leg per head commit, not one
    per delivery, because one CI run of one commit can report several failure
    statuses: one workflow per status. The bound is two legs per pull request
    while the gate stays red, and a green status ends the red episode, so a
    gate that turns red again after a green run gets a fresh bound. The count
    records a queued leg, not a spawned one, so the bound counts the attempts
    of the loop, and an event that fails at spawn still spends one nudge.
17. Two delivery kinds feed the red gate (issue #228). The status delivery
    came from the webhook source of the forge family:
    `api.CommitStatusPayload` with `sha`, `state`, `context`, `repository`,
    and `sender`. No delivery of this forge was readable while that rule was
    written. The webhook page read of 2026-11-09 corrected the plan: the
    forge runs Forgejo 17, its page offers no status event, and the
    workflow run events carry the gate. The owner registered the event set
    on 2026-11-09: `Failure` and `Success` under the workflow run events,
    and nothing under the action run section, which the page marks do not
    use (register issue #236, comment 4240). The rule came from the one
    delivery that the owner recorded on issue #228: the action word
    `run_completed`, the conclusion in `run.status`, the head commit in
    `run.commit_sha`, and the repository in `run.repository`. The rule
    matches the payload shape, not the event header, because the record
    holds the body only. The run object also names the pull request or the
    branch in `prettyref`, and the mapping resolves from that field first,
    with the commit of `run.commit_sha` feeding the sha bound of the red
    gate alone (issue #583, machine decision 31). The dispatcher test feeds
    the recorded delivery, so a payload shape that the forge changed fails
    the test before it fails a leg. A conclusion word other than `failure`
    and `success` starts no leg. The two words are the same as the words of
    the status delivery and of the `ci` field that the poll reads.
18. A start on an issue picks its prompt by the state of the branch
    (issue #110). The dispatcher reads the open pull requests with one `tea`
    call per start and starts the nudge leg when the branch of the issue
    already holds one. The entity of that leg is the pull request, not the
    issue, because the prompt of a nudge leg ends with a comment on the pull
    request. A ready edge on the issue and the plain continuation
    of a needs-owner thread take the same path: on a branch with an
    open pull request, more work means the pull request, because the worker
    prompt cannot run there. The rough
    status does not: the refinement leg starts on the issue whatever the
    branch holds, because its prompt opens no pull request, so the hazard
    that the rule answers does not apply (issue 631).
19. The Go gate of a leg has two halves (issue #110): the toolchain and the
    permission. The toolchain sits in the unit PATH beside python3, because
    the leg of this issue ran without the devShell: the direnv environment of
    the worktree did not load into the spawned session, so a worktree-only
    source of `go` is not reliable. The permission is one allow rule for
    `go test -C modules/programs/cli/project ./...` in `.claude/settings.json`.
    The permission system denies a headless session every write to that file,
    so this leg could not add the rule itself. The owner adds it. Until then,
    a leg that changes the Go module writes in its closing comment that the
    command is denied, and CI stays the first run.
20. A release that stops the background session of a leg stops it by the
    recorded session id, not by a name lookup. `claude --bg` prints the
    id, the spawn envelope carries it, and the id names one session alone: a
    stopped session stays listed under its name for about an hour, so the name
    of a re-looped leg can name two sessions, and a stop that resolves the
    name can stop more sessions than the released leg (issue #208). An entry
    without an id predates the envelope change, so its name is resolved
    through `claude agents --json` and every listed background session under
    it is stopped — the rule of issue #144, which fixed the releases of
    2026-11-04: `claude stop` refuses a name, so every release of that day
    failed and every leg kept its session and its view window.
21. The stderr of every spawn goes to the journal of the dispatcher unit as
    one INFO line, capped at 500 bytes. The spawn prints the cause of a
    missing view window on stderr, and the journal is the only place a person
    reads it; before this rule the receiver captured the stderr and never
    logged it, so the cause was invisible (issue #208). The same line carries
    the session id, because the output of `claude --bg` rides the same
    stream. A cap keeps one banner-heavy claude from flooding the journal,
    and INFO is the level of the unit log: `DISPATCHER_LOG` can silence it
    like every other INFO line.
22. The spacing of the spawns (issue #225) is one attempt per sweep pass plus
    a floor of 60 seconds between the attempts, not a sleep inside the pass.
    A sleep would hold the sweep lock and a thread of the receiver for
    minutes. The deferral costs about one pass of first-response latency per
    queued leg, and that trade is what the audit asks for. The timer interval
    (one minute) and `DISPATCHER_SPAWN_SPACING` tune the drain rate together.
23. The prompt of a leg carries the entity payload (issue #311). The sweep
    fetches the entity at spawn time and renders the tea reads into the
    prompt, so a leg no longer repeats the entity read of the dispatcher in
    its first turn. The three open questions of the issue got these answers:

    - Freshness. The payload names the time of its read, and the stamp
      precedes the first read. The payload is thus never older than the named
      time. It replaces only the first entity read of a leg. A leg re-reads
      the entity with tea when it needs a newer state. The reviewer re-reads
      the pull request, its comments, its review comments, and its issue
      immediately before the verdict, so a change that arrives during a
      review reaches the verdict. The in-flight map and the supersede rule
      serialize the rest. An event that arrives during a live leg waits in
      the spool, and its leg reads the entity fresh.
    - Size. The rendered payload is capped at 96 KiB through
      DISPATCHER_PAYLOAD_LIMIT. The kernel caps one argument at 128 KiB, and
      the static text of the prompt sits in the same argument, so the cap
      leaves the headroom. A payload past the cap is cut whole. A truncated
      thread could hide a comment from a leg, so the leg reads the entity
      itself instead. The prompt then falls back to the read commands, with
      one sentence that names the cut. A fetch that fails, or an answer that
      holds no JSON, takes the same fallback, and the leg runs (acceptance
      criterion 2 of the issue).
    - Scope. A worker leg carries its issue with its comments. A nudge or
      reviewer leg carries the pull request, its comments, and its review
      comments. It also carries the linked issue with its comments when the
      number resolves. The event carries the number, or the closing keyword
      of the pull request body names it. When the number does not resolve,
      the prompt says so, and the issue read stays with the leg. The re-read
      of a reviewer before its verdict stays a read of the leg in every
      case.
24. The readiness gate is mechanical (issue #356, L2). It checks the presence
    and the form of each answer line, never the content of an answer: the
    quality of an answer belongs to the owner, and the not-applicable audit
    of campaign A reads the abuse of the form. The gate reads the body of
    the issue alone, because comments are the stream and the body is the
    brief, and the amendment flow versions the body. A failed read fails
    open, because the receiver fails open on every tea read and a park on a
    broken read would eat the trigger with no comment able to leave. The
    park comment names the classes, the blocked step, and the situation in
    plain words. The issue template seeds the answer lines of the web form,
    and the filing rule of the factory skill seeds them on the tea path.
    The gate thus parses the shape that both paths seed.
25. The two open items of stage 6 of issue #166, seated by the produced
    project rule of issue #356, L7:

    - The receiver repository filter is seated through configuration, with
      no code change. DISPATCHER_REPO names the one repository that one
      dispatcher instance serves, `jracon/genixis` by default, and the
      receiver ignores every delivery of another repository. A produced
      project gets its own dispatcher instance: its own units, its own state
      directory, and its own webhook. The instances are generated from the
      one list `lib/dispatcher-instances.nix`: the dispatcher module
      generates one unit set per entry, the sandbox tier generates one leg
      template pair per entry, the leg-units check of `lib/checks.nix`
      gates every pair, and the dispatcher-instances check of the same file
      gates the fields of each entry (issue 765). Every entry takes its
      name as the suffix of its unit names and its state directory. The
      entry of this repository kept the unsuffixed names of the first
      deployment until the migration of issue 762 moved the live state
      tree to the suffixed path with the loop stopped; the journal of its
      receiver split at the rename, and the entries of the first
      deployment stay under the unsuffixed unit name.
      One queue holds one repository,
      because the in-flight map, the pace, and the sweep timer of one
      instance would otherwise let a burst of one project stall the legs of
      every other.
    - The link reader accepts the `Refs` keyword beside the closing keywords.
      A feature pull request of a composition flow must not close its issue,
      and the merge policy of the factory skill permits the delegated merge
      below the protected branches, so the number must resolve anyway:
      links.json and the entity payload read it the same way, and the forge
      closes the issue only on a closing keyword. The board of the project
      binary joins closing keywords only, so a Refs pull request gets its
      own board row instead of the row of its issue.
26. The windowed route of allowlist work (issue #470, option C of the owner)
    rode its own command, `/watch`, since the split of issue #525, and the
    windowed watch command record of the register carried the ruling.
    Issue 1042 moved the route to the watched mode label beside the ready
    start: the ruling of that issue holds that no word of a comment names a
    start, so the mode is a label, and a label marks the issue instead of the
    one start — the accepted change, because a mode is state that outlives a
    start. The original form rode the loop command as the reserved word
    `window` behind
    the command. The label costs no new trigger
    surface: the webhook path and the poll path already read the label
    state. The
    windowed spawn keeps the headless markers, so the envelope, the session
    id, and the stop-by-id of a release stay, and the forge hook keeps its
    ask-to-deny rule for the session. The watched prompts are the asks of the
    harness, above all the consent prompt of a settings-file edit. The forge
    work of a leg needs no ask. The mode knob is
    `DISPATCHER_WINDOWED_PERMISSION_MODE`. The units set nothing: the code
    default `default` is the deployment value. The plain-leg knob left that
    rule in issue 826: the units set `DISPATCHER_PERMISSION_MODE` to auto as
    the deployment interim. The probes of that issue proved the allow rules,
    the switch carriers, and the hook allows dead as suppressions of the ask.
    A harness build that passes the plain-leg tracked-file edit under dontAsk
    again reopens the mode. The park rule of a windowed leg (issue #505) rides
    the same prompt.
    The leg asks its park question in the session and posts no park comment
    while it waits. A session that ends with no answer falls back to the park
    comment. The plain prompts and the park discipline of a plain leg change
    nothing. The watched worker start runs no readiness gate (issue 851): the
    start is not unattended. The prompt of the leg asks each unanswered class
    in the session, and the leg folds the typed answers into the body of the
    issue under the ownership rule of the refinement role. The answers ride
    the provenance rule of issue 563. No status edge carries the windowed
    variant: a label of the status scope names no permission mode, and the
    watched mode label of issue 1042 is the label beside the start, not a
    status edge.
27. Superseded by decision 46 and the register record
    `docs/adr/agent-wake-label.md`. The wake command of issue #525 rode the
    final comment of a released leg,
    and the released entry carried the routing: a command with an argument
    was the alternative, and it lost because the entity thread already named
    the target — the verdict continuation through the pull request of the
    verdict, the composition handoff through the `Refs` keyword of the pull
    request body. A windowed leg released its entry at
    its first interim comment, so the parked record of that free carried the
    routing of its final comment (issues #897 and #903). The bound keys on
    the entity pair, not
    on the entity, so a forward chain of fresh pairs runs while a closed
    cycle stops at its second revisit: chains are the wanted shape, cycles
    are the storm shape (issue #267). The `needs-owner` label is the only
    label the dispatcher sets — beside it, the consume of a wake label
    writes the removal of that label alone — and its write is one `tea
    issues edit` per
    reset and at most two per trip beside one `tea labels create` (issue
    #977). The reset write runs only when the entity holds
    the label (issue #582): before, every human comment wrote one removal,
    and most of those writes found no label, so one forge round trip per
    comment changed nothing. The payload of an `issue_comment` delivery and
    the entry of the poll listing carry the state, so the reset of a comment
    reads nothing new. The closure of a pull request reads the state with
    one `tea` call, because the handler of the `closed` action reads no label
    field of its delivery. The removal of each waker of a cleared pair
    stays unconditional: the wakegate state cannot see a label that a
    red-gate trip set on a waker, and a pair names an entity only after a
    wake spent it, so no comment of an unpaired entity writes a waker
    removal. A label write that fails logs and leaves the comment as the
    record, because the loop must not stop on a visibility mark. The
    `needs-owner` write adds the checked path: a failed first write creates
    the label and retries, and a second failure posts one trace comment, so
    a park that the mark does not carry stays visible on the entity (issue
    #977). The label
    write on a pull request index rides the shared index space of issues
    and pull requests; a forge that refuses it keeps the comment alone, and
    the bound still resets on the human act. The `needs-owner` label sits
    outside the exclusive status scope of issue 631, so a status edge on a
    stopped thread keeps the mark, and a label edge writes no removal of it
    and touches no wake state.
28. Superseded by decision 46: no command of a person starts a leg any more.
    The human surface of the loop was commands only (issue #525, the ruling
    of the owner in the windowed session): plain prose started nothing, and
    the one exception was the `needs-owner` label, because a thread that the
    loop stopped waits for exactly the prose of a person, and the owner
    ruled the human surface to stay a conversation there. The `gate` label
    retired with the same ruling: its standing any-comment authorization
    duplicated `/loop`. The red-gate
    trip sets the same `needs-owner` mark as the wake trip, because a plain
    answer on a red-stopped pull request must continue that thread too. The
    human-set status edges joined the
    commands (issue 631), and the register record
    `docs/adr/status-label-edges.md` carries that ruling beside
    `docs/adr/commands-only-triggers.md`.
29. The continuation legs of a branch resume the recorded session of that
    branch (issue #524). The owner ruled the same-id resume: the in-flight
    map and the stop on release serialize the legs of one branch, so the
    write hazard of one shared transcript shrinks to the releases that name
    a dead session and the two-hour backstop alone, and `--fork-session`
    would trade one transcript per branch for a
    fresh id per leg. The record is `sessions.json`, loop mechanics state
    in the family of `inflight.json` and `redgate.json`, not a second
    record of work, so the D13 ruling of issue #350 keeps its meaning; the
    register record of the stance is the owner's to take. Four guards rule
    the resume. A worker, nudge, or refinement spawn alone takes the flag,
    because a
    reviewer's value is the independent read. A windowed spawn takes it
    never, because a resumed session keeps its launch flags, so the waiting
    mode of a windowed launch may never reach a session that a plain leg
    started under the plain mode — the same fact binds the other way, because a
    plain leg must not resume a session that a windowed leg started under a
    waiting mode, so the record marks a windowed leg and the next plain leg
    starts fresh. The plain mode is auto today, the deployment interim of
    issue 826: the probes of that issue proved each repository-side
    suppression of the tracked-file ask dead, and the mode reopens when a
    harness build passes the plain-leg tracked-file edit under dontAsk again.
    A record whose transcript is gone resumes nothing, so the
    leg starts fresh with the full brief. A record whose session started
    without the background isolation switch resumes nothing (issue 823): the
    switch rides the launch state that a resume keeps, and the live runs of
    issue 823 proved that neither the settings pair of the spawn nor the
    process pair of the claude call reaches a session whose recording
    predates them, so that leg starts fresh and the record of its spawn
    carries the mark that later legs resume. The mark rides the record of a
    plain headless spawn alone, because the plain spawn of this dispatcher
    writes the switch into the settings bytes and the process environment of
    its claude call, a windowed spawn carries none, and the dispatcher code
    and the project binary build from one flake generation, so a dispatcher
    that writes the mark spawns through a binary that writes the switch. The
    head of the wake prompt of a resumed leg says that the permission
    rules may have changed: the session keeps its denial history, so the
    leg retries a command that the prior leg saw denied — the
    permission-half kin of machine decision 19, which seated a permission
    fact of the harness the same way. No other prompt of a branch holds
    that rule, so the head carries it on every wake (issue 1042, landing
    3). The harness build on the host must be 2.1.257 or newer
    for the same-id resume, and the work of the issue verified the build
    before it relied on the flag. The `prompt` entry point prints the fresh
    brief of a hand spawn: a hand spawner that wants a resumed leg passes
    `--resume` by hand.
30. The trunk set of a project (issue 640) is the multi-valued key
    `project.trunks` in the git config of `main/` of the project clone. The
    owner ruled this surface on the issue (comment of 2026-12-04). The key sits
    beside the `project.defaultBranch` override and the projectBase record of
    a branch, and its values are machine-local: each host configures its own
    clone. The first value is the primary trunk. A project that names no trunk
    keeps the default branch as its only trunk, and this repository names
    none. A produced project can name several trunks: Minecraft_Recomposed
    holds `1.0.0/jarmod/trunk` as the default branch and `1.0.0/native/trunk`
    beside it (read with `git ls-remote` on 2026-11-20). The selection of one
    leg is the projectBase of its branch, when that record names a member of
    the set. The `--verified-trunk` spawn records no `projectBase` (issue
    #637), so a person names the selection for a fresh branch with one
    `git config` command in
    `main/` of the clone. A record outside the set is a base of another kind,
    a composition branch, so it selects nothing. A leg with no record inside
    the set takes the primary trunk. The owner ruled the leg path of the
    native trunk on issue 788 (comment of 2026-12-04): the trunk set of pull
    request #791 is the route. The demonstration leg of genixis issue 777
    starts at that trunk, through the projectBase record of its branch or
    through the first value. The first value that names the native trunk moves
    the whole loop of the produced project onto the native platform. The
    owner alone rules that platform move. The selection feeds the three points
    of a leg: the worker spawn starts at the trunk (`--verified-trunk`, rule 3
    and machine decision 1, a project that names no trunk naming the default
    branch, issue #637), the worker prompt names the trunk as the base of the
    pull request (`tea pulls create --base <trunk>`), and the worker and
    nudge prompts name `origin/<trunk>` as the branch that the catch-up merge
    pulls. A selection that equals the default branch of the clone keeps the
    single-trunk shape of the prompts, whatever the set names. The read of
    the default branch resolves through `origin/HEAD` alone, and it can
    answer nothing: a failed read, or a clone whose `origin/HEAD` names no
    branch. The selection can then be the default branch, so the trunk
    sentences name the failed read instead of claiming a difference that
    the clone did not prove (issue 792), and every action of the leg keeps
    naming the selection: the spawn base flag, the pull request base, and
    the catch-up target. The sweep
    fetches the clone and verifies each named trunk before a
    spawn (rule 4). A trunk that no remote ref holds fails the event loudly.
    The retired shape was one knob, `DISPATCHER_TRUNK`, one trunk per
    instance. An instance that served a non-default trunk migrates by naming
    the trunk in `project.trunks` of its clone. An issue-level override of
    the selection can ride later, where a need appears (issue 640,
    alternative 3). The readiness gate, the red gate, and the wake rule read
    no trunk.
31. The gate mapping of issue #583 trusts the name of the delivery over its
    commit. The workflow run delivery names its pull request or its branch in
    `run.prettyref`, and the mapping resolves through the listing of the open
    pull requests alone, so one conclusion costs one `tea` call instead of one
    call per open `ai/` pull request: the cost of a gate delivery no longer
    grows with the activity of the loop itself. The list view of the pull
    requests carries no head sha, so the named form cannot also check that
    `run.commit_sha` is the head of the named pull request without paying the
    per-pull read that the change removes. The consequence is accepted: a
    stale conclusion of an older commit of the named pull request reaches the
    red gate and can queue one bounded nudge leg, where the sha scan ignored
    it. The bound of machine decision 16 limits the extra legs, and the
    status delivery, whose payload of the forge family names no branch, keeps
    the scan. The recorded delivery of issue #228 stays the fixture of the
    harness, and its check counts the tea calls of the pass: a forge that
    drops `prettyref` falls back to the scan, and the per-pull read of the
    fallback fails the count.
32. The sandbox tier of issue 607 places each spawn in a transient forking
    user service (`systemd-run --user --service-type=forking --collect`) with
    the properties of the spec file that the tier module writes
    (modules/services/sandbox-tier.nix, security spine under the record
    docs/adr/spine-work-by-agents.md). The forking type makes the unit
    outlive the spawn: the initial process exits after the envelope, and the
    supervisor of the leg and its sessions stay in the cgroup. The spawn
    sets `ExitType=cgroup` beside the service type (dispatcher.py,
    spawn_leg): the unit runs while one process of its cgroup stays, and the
    unit ends when the last process leaves (systemd.service(5), ExitType=).
    The default ExitType=main ends the unit when the process that the
    manager tracks as the main process exits, and Type=forking gives the
    manager no reliable rule for that process over a cgroup that holds the
    supervisor and its sessions (systemd.service(5) of systemd 262,
    GuessMainPID=). The run of issue 634 hit that shape: the exit of the
    session process ended the unit, the kill phase of that stop killed the
    remaining processes of the cgroup, and the harness restart of the
    session found no supervisor inside the unit and started the session
    process outside it, outside every bound of the tier. With the cgroup
    exit type the supervisor survives the exit of a session process, and the
    session process that the harness restart starts runs as a process of
    the supervisor, inside the cgroup of the unit. The owner run that the
    test steps of issue 634 name verifies the placement in a restarted
    session process of a leg on services. The socket
    placement of the supervisor rides one more property that the spawn
    passes beside the spec: the unit binds the socket directory of the leg
    state over the hardcoded daemon root of the harness, and the dispatcher
    links the same directory into the real root, so the attach of the view
    window and the claude calls of the dispatcher reach the supervisor
    while the socket stays in the leg state and the rest of /tmp stays
    private (issue 633). The envelope and
    the exit code reach the dispatcher through files of the leg state
    (`StandardOutput=append:`), because `--pipe` on a forking service waits
    for the whole unit and the envelope carries the true exit code in
    `meta.exit_code` for exactly that consumer shape. The unit sets
    `ProtectHome=tmpfs` rather than `yes`, because systemd documents tmpfs as
    the mode that admits bound subpaths and `yes` as the mode that admits
    none (systemd.exec(5)); the bound carve-outs — the project root, the
    named caches of the carve-out with the model cache of qmd (issue 867),
    the per-leg layer directory of the overlay tier (issue 866), the
    socket directory of the tmux server of the owner, the socket
    of the nix daemon, the plan and token directory, the tea login, the
    read-only harness tree of `~/.claude`, and the read-only known-hosts pin
    of the forge transport (issue 805) — are the whole visible home of a
    leg. The runtime directory of dev as a whole stays out of the bounds on
    purpose (the review of pull request 615): it holds the private socket of
    the systemd user manager beside the tmux socket, and a leg that reaches
    that socket starts further transient user units that carry none of the
    tier properties, so every bound of the tier would be escapable from
    inside the leg; the tmux socket directory alone is bound, with the minus
    prefix, so a leg that starts before any tmux server runs opens no view
    window and works on. The agent unit of each leg carries its own subset
    of the same properties — the read-only tree, the hidden homes beside the
    leg state of its socket, the empty capability set, the service syscall
    filter, and no address at all — because the agent holds the push key
    alone and needs nothing beyond its socket. The git transport
    of a leg runs without any private file of `~/.ssh`: the dispatcher starts
    one ssh agent per spawn in its own transient unit, loads the push key
    into it, and points `SSH_AUTH_SOCK` at it, so the leg can sign but never
    read the key; `GIT_SSH_COMMAND` pins `-F /dev/null`, the user `git`, the
    port of the forge container, `BatchMode`, and the committed host key pin
    through `HostKeyAlias` under the bracketed host:port token of the
    committed line, because the alias replaces the lookup name alone and
    carries no port on its own (issue 644). The pin that the command names
    through `UserKnownHostsFile` is the deployed home copy of the committed
    line (`ssh.nix` writes it beside the ssh config of the owner), and the
    tier binds that file read-only into every leg unit (issue 805): the
    transport named the copy of the checkout of this repository before,
    `ProtectHome=tmpfs` hid the checkout from every leg of a produced
    project, and each fetch and push of those legs stopped at the host key
    check, because no bind carried the file into the unit. The bind names
    the file alone, and a leg unit refuses to start on a host that deploys
    no pin: the pin is public material, the rest of `~/.ssh` stays hidden,
    and `StrictHostKeyChecking=yes` must stop a leg that cannot read the
    pin, never pass an unknown key. The connect target stays the
    name of the forge ssh host: the ssh port of the forge is the publish of
    its container, a publish of Podman is a DNAT rule that rewrites the
    destination of every connect to the container address, and the egress
    filter of a leg unit reads the destination after that rewrite, so the
    name route answers once the allow list names the container address
    (issue 658, the owner probe of 2026-11-25). One `GIT_CONFIG_*` entry
    rewrites the remote URL onto the tailnet name of this host, so the ssh
    URL forms of the forge name carry the same transport
    (docs/adr/forge-naming-chain.md). The egress bound — deny any address,
    allow the loopback, the tailnet range, and the container address of the
    forge — keeps
    DNS working through
    either resolver of the host and leaves ssh direct, and every http tool
    of a leg reaches its allowlisted destination through the squid of the
    tier module alone. The entry for the forge names the container address
    and no address of the host: a publish of Podman is a DNAT rule that
    rewrites the destination of a connect to the container address, the
    egress filter of a leg unit reads the destination after that rewrite,
    and the owner probe of 2026-11-25 proved that an allow entry for the
    LAN address of the publish passes nothing (a root-level unit with that
    one entry still timed out, issue 658). The container claims the address
    with a static assignment (lib/oci-containers.nix,
    forgeContainerAddress). A spawn whose spec is absent or unreadable runs the
    plain scope of the code before the tier, so the loop degrades to the
    unbounded state instead of stopping, and the probe harness quotes that
    state; the after run on the switched host is the oracle of the tier
    (Readiness B of issue 607).
33. The leg units of the sandbox tier move from the transient user services
    of machine decision 32 to instances of the root-authored template pairs
    `leg-unit-<project>@.service` and `leg-agent-<project>@.service`, one
    pair per dispatcher instance (machine decision 25), on the system
    manager (modules/services/sandbox-tier.nix), and the spawn and stop
    calls of the receiver ride a polkit delegation scoped to those template
    names and to the start and stop verbs (the ruling of the owner on
    issue 607, 2026-11-24: the system manager with delegation). The move
    answers the platform fact that the user manager skips the IP firewall
    for non-root: under it the raw-socket controls of the probe harness
    quoted the open state, and no config closed the gap. The delegation
    cannot ride the transient-unit property path of `systemd-run`: the
    StartTransientUnit call of systemd 262 passes the unit name and verb
    as polkit details (bus_verify_manage_units_async_impl,
    src/core/dbus-util.c), but the properties of the transient unit ride
    the same authorized call, so a name-scoped grant would still let the
    caller set `User=root` on a leg-named unit and escape the tier from
    inside a leg. StartUnit carries no properties, so the instances run
    exactly the properties the templates carry, and the per-spawn argv and
    env ride the request file of the leg state that the ExecStart executor
    `leg-run.py` reads and execs as the user the template names. The
    instance name is the branch slug alone, because `%i` is the whole
    instance string and the executor must derive the state directory from
    it, and one branch holds one leg at a time (claim_slot); the spawn
    stops its two instances before it starts them, so a leftover of a
    crashed leg cannot answer the start of the new spawn with its old
    envelope. The knob of the tier moves from the spec file to the
    DISPATCHER_TIER environment of the dispatcher units (dispatcher.nix),
    the spec file `/etc/genixis/sandbox-tier.json` and its loader leave the
    tree, and the leg-units check of lib/checks.nix guards the evaluated
    text of every template pair and of the polkit rules in their place
    (docs/ci.md, item 30). SetUnitProperties rides the same polkit action
    with the verb set-property, so the delegation denies it: the verb gate
    is load-bearing, and the check holds a fixture for it. Both templates
    carry the X-StopOnRemoval directive of the Unit section, which
    unitConfig renders (issue 883, the ruling of the owner of 2026-12-11,
    option a): a switch of the host that changes a template restarts a
    loaded instance of the changed unit file, and the restart of a leg
    dies at the namespace setup when the layer bind names a directory
    that no spawn prepared (the system journal of 2026-12-11 20:47:03,
    status 226/NAMESPACE), so a rebuild silently killed every running
    leg. The switch tool reads X-StopOnRemoval in the Unit section of the
    loaded unit at a removal, so a generation that removes the templates
    leaves a running leg running to its end. The agent template adds the
    X-RestartIfChanged and X-StopIfChanged directives of the Service
    section, which the first-class restartIfChanged and stopIfChanged
    options render, and the switch tool reads them with systemd ignoring
    the reserved X- prefix, so a changed agent template stops and
    restarts no loaded agent instance, and each later spawn starts under
    the new template. The leg-unit template carries neither directive,
    under the bisection ruling of issue 886 (the owner record of
    2026-12-12): the switch of 2026-12-12 10:42 wrote the three
    directives into both templates, and every start of a leg unit with
    complete state after it answered success and ran nothing, with no
    invocation record and a manager journal of one full start cycle with
    zero runtime, while a start with one bind source missing ran the unit
    and failed at the setup. The pair of Service-section directives sits
    alone under suspicion, so the leg-unit template drops them: a probe
    start that runs ExecStart after the rebuild names the pair as the
    trigger of the skip, and a probe start that skips again hands the
    trigger to the manager itself. The drop reopens the restart half of
    issue 883 on the leg units alone, and no leg unit was loaded on the
    boot of the bisection, so the rebuild of the bisection restarts
    nothing.
34. The status edges of issue 631 carry three knobs, `DISPATCHER_ROUGH_LABEL`,
    `DISPATCHER_READY_LABEL`, and `DISPATCHER_REPORT_LABEL`, with the names of
    the reference set as the defaults, and the units set nothing: the code
    default is the deployment value. The edge state lives in one file,
    `labels.json`, that the webhook path and the poll path share, so one
    label change spends one edge whatever the path that sees it. The webhook
    path trusts the first label delivery of an issue, because the forge fired
    the delivery for a change, and diffs the later deliveries against the
    recorded state; the poll path takes the first sighting of an issue as
    its baseline, the same rule as the comments. The state of a closed issue
    records nothing, so a re-opened issue takes the baseline of the poll.
    The webhook rule reads the label actions of the issues shape
    (`label_updated`, `label_cleared`) whatever the event header names the
    delivery, and no delivery of this forge was readable while the rule was
    written, so the rule keys on the payload shape, the pattern of machine
    decision 17. The forge delivers a label change of a pull request under
    the `pull_request` event header with no issue object (issue 1068), so the
    router takes the label actions before the header table and reads the
    number, the state, and the labels of the pull request. A status edge on a
    pull request routes nothing, because the leg that an edge names works an
    issue. A wake label on a pull request routes. The refinement
    spawn copies the
    worker spawn: the verified trunk, the plan, the resume, and the tier
    ride the same code path, the prompt is the only delta, and the leg is
    never windowed, because a label names no permission mode. The lost
    alternatives: a per-path edge state, because the webhook and the poll
    would start the same leg twice when both run; a changed-label field of
    the payload as the edge source, because no recorded delivery of this
    forge names one, and the diff against the recorded state answers without
    it.
35. The ask status `status/needs-input` joins the family as its fifth member
    (machine decision 34, the refinement that the comment of the owner on
    pull request 669 asked for), with the knob `DISPATCHER_INPUT_LABEL` and
    the same default rule as the other three: the units set nothing. It
    triggers nothing on both paths as a label change: the answer of the person
    is prose on the thread, and machine decision 36 rules the resume of that
    prose. The writers are the refinement leg, which writes
    it when its report asks at least one question, and the readiness park,
    which sets it beside the park comment, so the board names each wait for
    a human answer. The ask status is no edge label, so a write of it by the
    agent login starts nothing on the webhook path and the poll path alike.
    The re-set of a status is one add, because the exclusivity of the scope
    replaces the status that the issue holds; when the forge holds two
    status labels, the re-set is a removal and then the add, so the owner
    verifies the replacement on a test issue before the protocol runs. The
    lost alternative: a status label for every stage that a leg runs
    through, because a status names a wait where a person acts, and the
    motion of a leg between two waits is already visible in the session, the
    branch, and the pull request.
36. The ask status carries its own resume (the comment of the owner on pull
    request 669 of 2026-11-25 15:53 asked for an automatic response instead of
    a command set): a plain comment of a person on an open issue that holds
    the ask status starts the refinement continuation on both paths, the same
    shape as the needs-owner rule, so no command and no re-set is needed. The
    continuation folds the answers of the thread into the brief, then either
    asks its next question and writes the ask status again, or reports the
    brief final and clears the ask status with
    `tea issues edit <n> --remove-labels status/needs-input`, which the hook
    allows because the name sits outside the key; the human-only names stay
    denied, so a leg clears no status that a person set. An issue that holds
    both the needs-owner mark and the ask status routes a plain comment
    through the needs-owner rule, because a stopped thread resumes through
    the bound reset of that rule. The start of the next stage stays with the
    person: the ready set runs the gate and the worker, and the
    agent-authored advance of a label waits for stage 2 of the issue. The
    lost alternatives: an answer command on the loop, because it would cost
    one human comment per answer, the cost that the issue names; the advance
    of the ready label by the continuation inside this stage, because the
    human-approved action list of stage 2 rules that transition.
37. The stall release of issue #665 reads the transcript of the session as
    the progress signal, not the state word alone. The harness reports the
    word `working` for a session that works and for a session that hangs at
    one model call alike, so the word alone cannot bound the block. The
    transcript is the file the harness appends to as the session works, the
    dispatcher already derives its path for the resume (issue #524), and the
    mtime of the transcript is the last progress the harness wrote, so the
    grace measures the silence of that file. The grace is 30 minutes
    (`DISPATCHER_STALL_GRACE`), below the two-hour TTL, and the units set
    nothing: the code default is the deployment value. The grace judges a
    plain entry alone: a windowed entry waits at its prompts or at its park
    question with no transcript write, and that wait is no hang, so the TTL
    stays its backstop, the same asymmetry as the dead-session rule. A
    transcript the read cannot find, a branch with no session record, and an
    entry that names no entity judge nothing and hold, because a failed read
    must not release a live leg. One accepted risk rides the signal: a single
    step of a plain leg that writes nothing to the transcript past the grace,
    for example one long gate command, trips the release the same way a hung
    call does, and the replacement leg of the queued event resumes the
    recorded session, so the work recovers and the comment names the cause.
    The release stops the session, comments
    once on the entity, and wakes nothing. The comment names the deliveries
    that arrived while the block held and were superseded, because the
    supersede feedback belongs to the block and not to every command; a
    comment on every superseded `/loop` was the alternative, and it lost as
    noise in the normal case, where the pending event runs when the leg
    ends. The self-trigger rule skips the report by its author, the
    dispatcher login (issue 1051): the report carries no prefix, and the
    same pass spawns the replacement leg of the entity, whose entry a
    release by the report would stop together with its session. The record of a superseded delivery names the pending delivery
    in its `superseded_by` field, and the journal names both deliveries, so
    the trace shows outside the state directory whatever path the owner
    reads.
38. Superseded by decision 46: the wake hold and its window left the loop
    with the comment-keyed release, because the wake label sits on the
    entity until the dispatcher consumes it, so no delivery window exists.
    The dead-session release of issue #605 once parked its freed entry for the
    wake rule instead of dropping it (issue #612). The final comment of a
    leg and the end of its session were two events, and a sweep pass inside
    the delivery window of the comment released the entry first, so the
    comment freed nothing and its wake was lost. The park was a record of
    `wakehold.json`, and the read of `release_entity` folded the parked pairs
    in when the in-flight map held no live entry of the entity.
39. Superseded by decision 46: the record left the loop with the
    comment-keyed release, because a comment of the agent login frees
    nothing, so no late comment names a release. A released leg session
    whose stop failed once stayed on record (issue #696).
    The stop names one session by its recorded id, and a stop that answers
    nonzero leaves the session live: it can finish its turn at the timeout of
    its hung call and post its final comment, and the self-trigger rule once
    read that comment as the declared end of the successor legs of its
    entity, so their sessions stopped mid-turn. The failed
    stop posts one comment that names the session, the branch, and the
    entity, and the mark names the hand stop alone.
40. The self-trigger rule gains its ruled relaxation (issue 631, stage 2),
    and the human-approved action list of the owner carries it: the
    refinement final starts the research leg, the dispatcher writes the
    ready label, the research report starts its adversarial review
    agent-chained, and the mid-run park of a worker leg writes the ask
    status, the four answers of the owner in the windowed run of 2026-11-25
    on the issue. The edge of the final refinement is the cleared ask
    status: the continuation writes the clear when its report asks no
    question, and the diff of the label state against labels.json names the
    clear beside the edges, so both trigger surfaces reach it through one
    shared state. The diff that shows the clear together with a new edge
    belongs to a re-set of a person and routes its edge alone. The clear of
    the park writes nothing: the park sets the ask, and the ruled clear
    names the final report of a continuation. The bound is the wake bound
    as the template (`breedgate.json`, `DISPATCHER_BREED_LIMIT`, default 2)
    and counts the fired transition, not the legs it queues: one chain of
    an issue spends one count on the final refinement and one on the review
    of its research record, so the default admits exactly one chain per
    human act. The reset rides the wake reset: a human comment, the closure
    of the pull request, and a person-set label edge clear the bound, the
    design default of the stage park that the owner let stand, and the same
    act closes the open point of pull request 669 whether an edge resets
    the wake bound. The research mark `/research` once named the record comment
    of the research leg and the verdict comment of its review; the wake label
    of issue 1042 carries the same rule now: the label on an issue with a live
    research entry frees the research entries alone, so the parallel
    worker keeps its slot and its session, and the review start keys on the
    freed entry of the research kind, the eligibility rule of the wake. The
    lost alternatives: the wake command as the carrier of the review start,
    because a worker handoff and a research record would share one word and
    the misroute would lose the handoff; the research leg on the worker
    branch, because the in-flight map would serialize the record behind the
    implementation and the owner ruled no hard gate; the ask comment of the
    continuation as the edge, because the diff of one shared label state
    reaches both trigger surfaces and a comment shape reaches the webhook
    path alone; a per-leg count of the bound, because one transition queues
    the research leg and the worker leg together and a chain of two
    transitions would trip a per-leg bound of two mid-chain. One accepted
    deviation rides the poll path: the poll reads no author of a change, so
    a person that clears the ask status by hand, with no add, fires the
    chain on the poll path alone; the webhook path sees the sender and
    ignores the change, and the board protocol moves a status by an add, so
    the hand clear with no add is off protocol. The event name of a poll
    label pass carries the time of the pass, so a second edge of the same
    issue inside the prune window of the processed records still queues its
    leg: the stable name of the first stage let the second re-set of an
    open issue inside fourteen days land on a spent record.
41. The gate sentences of the leg prompts follow the served repository
    (issue 773). The factory skill scoped its named machine gates to this
    repository before issue 900: the worker role ruled that `nix fmt` runs
    before each commit only when the project is a Nix flake (step 2), the
    gate step of the worker named the commands of the project (step 3), and
    the reviewer role opened its gate step with the words "In genixis"
    (step 5). The prompt template
    contradicted the skill for every produced project: it named `nix fmt`,
    `nix flake check`, and the forge hook test of this repository to legs
    whose session could not run them, because a produced project holds no
    flake and no trunk of it carries the file of the forge hook test. The
    prompts of the instance that serves this repository keep the named
    commands, keyed on `REPO` (`FACTORY_REPO` of common.py): one instance
    serves one repository (machine decision 25), and this repository is the
    repository of the factory itself. The prompts of every other instance
    name no gate command of genixis: the worker and nudge sentence keys the
    `nix fmt` run on the clone of the instance (decision 43), and the
    reviewer sentence points at the AGENTS.md of the project, which names
    the commands of the gate. The template reads no gate command from the
    project: a produced
    project names its own gates in its AGENTS.md, the surface that the skill
    routes each leg to (worker role, step 1), so no read route sits between
    the template and the project. The lost alternative: a read route that
    renders the gate commands of each project into its prompts, for example
    a git config key of the clone beside `project.trunks` (machine decision
    30) or a field of the instance entry. It lost because no produced
    project asked for a gate in its prompt: the commands of the project
    already live in its AGENTS.md, and a second surface would drift from it.
    The read route can ride later, where a need appears. Issue 900 moved the
    last genixis-local facts out of the skill: its gate steps point at the
    AGENTS.md of the project, and the AGENTS.md of this repository carries
    the commands and the range rule that the skill named.
42. Superseded by decision 46: the requeue and the verdict grammar left the
    loop with the comment-keyed release, because no comment of the loop stops
    a leg of another branch, so no collateral stop exists and the gap of
    issue 662 cannot reopen. The requeue of a stopped reviewer (issue 662)
    once keyed its eligibility on the
    freed pairs of the release and on the verdict grammar of the comment, not
    on the history of the entity or on the state of the session. The owner
    picked the requeue over scoping the release to the branch of the
    commenting leg and over blocking per entity; the words of the answer ride
    the provenance comment of the windowed run of 2026-12-11 on the issue.
    The beside-plain blocked report (issue 880) was the accepted duplicate of
    the requeue: the strand ended at one duplicate reviewer session per
    plain-leg overlap.
43. The nix fmt fact of the commit sentence follows the clone of the
    instance (issue 900). The universal condition of the worker sentence
    made every leg of every produced project read a condition that names a
    file, and legs answered the condition by naming a `flake.nix` that
    their project does not hold. The commit sentences probe the main clone
    of the instance for a `flake.nix`: the prompt of an instance whose
    clone holds the marker carries "run nix fmt before each commit", and
    the prompt of every other instance carries no nix fmt words, so no
    prompt of the loop names the condition or the file. The factory skill
    keeps the condition for the legs that a person starts by hand (worker
    role, step 2). The lost alternative: a knob of the unit, in the shape
    of `DISPATCHER_REPO`. It lost because the clone is the source of the
    fact: a knob can drift from the tree that it claims to describe, and
    the probe reads the tree at every prompt build.
44. The plan of a leg routes through a forge label of the exclusive `plan/`
    family (issue 996, the ruling of the owner in the session of 2026-12-17:
    forge labels name the plan, a label on an issue rules the legs that work
    the issue, a label on a pull request rules the reviewer leg, and the
    model choice rides the plan file, because a plan already pins all three
    model slots). The label starts nothing: the family adds no edge, and a
    label diff that yields no status edge stays ignored. The nudge leg keeps
    the plan of its issue, not the label of its pull request, because the
    nudge resumes the recorded session of the branch (machine decision 29)
    and a plan change rides the copy resume of the branch (decision 49).
    The label read
    rides the entity payload fetch, so the plan resolution adds no tea call
    and a failed payload fetch serves the plan knob of the role, the
    fail-open rule of the receiver. The plan knobs of the roles keep their
    place as the fallback (machine decision 4), and the label overrides them
    per entity. The units set no entry for the knob of the family
    (`DISPATCHER_PLAN_LABEL_PREFIX`): the code default `plan/` is the
    deployment value. The ruling accepts three risks: the automatic legs of
    a labeled entity burn the quota of the named plan, a leg that hits the
    rate limit of the named plan can cycle through the stall release and its
    replacement, and the cheap tiers of a leg move with the plan, because a
    plan pins all three model slots. The lost alternatives: a model label
    family beside the plan family, because it needs a model flag on the
    project tool and splits one decision across two surfaces; a git config
    key of the clone beside `project.trunks`, because it names no entity and
    the trunk precedent deferred the entity-level override to a shown need
    (machine decision 30), the need this decision answers.
45. The campaign gate of stage 2 of issue 1006 sits inside the queue path of a
    worker event, behind the readiness gate, so the webhook path and the poll
    path share one gate and a blocked node parks before any spawn. The gate
    fetches the clone once before each store read, one attempt with no
    retries: the fetch of the sweep runs only when a spawn attempt runs, so
    a queue-time read without its own fetch would join live forge state with
    a tip that no spawn verified for hours, and a re-plan that landed in
    that window would park or free a node on stale data with no event that
    cures it. The lost alternative: reading the fetched refs with no fetch
    of the gate, because a parked node with a stale artifact re-parks on
    every re-trigger, and the park comment is the only feedback of the gate.
    The closed condition of an after-merge edge and of a stacked-on edge is
    the merge record of `merges.json`, the observation of the loop: the
    listing of the forge carries no merged filter and no merged field, the
    read of the verb table of tea, and a per-pull detail read would cost one
    tea call per closed pull request with no bound. The consequence is on
    the record: a merge that the loop never observed, a merge that predates
    the campaign or the state directory, closes no edge, the gate parks the
    dependent with the blocker named, and the re-plan is the cure, because
    no read of the forge reconstructs the observation. The stacked-on edge
    reads the merge condition as its stand-in order, because the spawn of
    this loop starts every branch at the serving trunk and the stack
    mechanics that `projectBase` would carry are out of scope of the issue:
    a target that starts at a PR-open source would build on a trunk that
    holds no work of the source, and a target that starts ungated violates
    the topology intent of the artifact in silence. The reopen is the stack
    mechanics of a later ruling, the exclusion that the issue names. The
    blocked park writes no label: the ask status names a wait for a human
    answer, and no answer of a person closes a blocker, so the label would
    route a plain answer into the refinement continuation of a wait that no
    answer ends. The lost alternative: the ask status beside the park
    comment, the shape of the readiness park. The merge edge queues its
    freed dependents through the queue path of a human comment, so the
    gates of that path run again on each freed issue, and the merge record
    of the walk is the condition that the second walk reads. The lost
    alternative: a direct enqueue that skips the gates, because the standing
    gates of the drain are the acceptance criterion of the stage. The poll
    half of the merge edge rides the `open_prs` map of the cursor, and a
    cursor that predates the map takes the standing re-baseline of a widened
    surface, the rule of the prc map. The lost alternative: the webhook path
    alone, because a merge that lands while the receiver is off delivers
    once and never again, so the fallback would drain no campaign and the
    dependent would wait for a person with no visible cause.
46. The label routing of issue 1042, landing 2, replaces every prose signal
    of the loop: no word of a comment starts, stops, aims, or releases a leg,
    and a comment of the agent login is the record voice of the thread that
    frees nothing. The start of a person rides the status edges alone — the
    ready status is the gated start, and the branch-state rule turns it into
    the nudge of an open pull request — and the watched mode label
    `mode/watched` beside the ready status makes the start windowed; the
    label shares no scope with the status family, because the forge replaces
    the label of one scope and the mode must sit beside the start. The
    declared end of a leg is the wake label on the entity of its own
    in-flight entry: the fixed name derives the target from the entity — a
    verdict frees the reviewer entry and wakes the worker nudge, a research
    record frees the research entries alone — and a name `wake/N` carries the
    number of the next issue of the flow, because the ruling of the windowed
    run of 2026-12-29 on the issue ruled that the handoff target derives
    from no body text at all, so the `Refs` parser left the routing and the
    link record serves the payload and the campaign alone. The wake label is
    a trigger, not a mode: the consume routes, records the delivery, and
    removes the label, and a leg that sets no label ends through its session,
    which the dead-session walk of the sweep now reads for plain entries too,
    the leg end from session state that issue 1012 named. The forge hook
    allows the write of a wake label only on the entity of the in-flight
    entry of the session (modules/programs/cli/claude/tea-wrapper.py,
    `wake_label_rule`), and the poll holds the level read of the family: it
    repairs the removal of a consume whose record sits, and it routes a wake
    whose webhook delivery never arrived under a stable event name, the
    standing author-blind deviation of its label path. The label names of the
    family stay outside `forge.humanLabels`, and a name that the label set of
    the repository holds not fails its write, so a leg creates the label
    first; the set of the forge gains one label name per handoff target, and
    no cleanup removes a spent name, the accepted cost that the issue tracks.
    The lost alternatives: the author-keyed comment release kept beside the
    word selectors, because the presence of a comment stayed a control signal
    against the sentence that a comment is a message and a record; the forge
    dependencies field as the carrier of the handoff number, because no
    delivery event of this forge names a dependency change, so the poll alone
    would carry it; the git config of the clone, because the dispatcher reads
    the forge, not the clones. The record of the ruling is
    `docs/adr/agent-wake-label.md`, and it supersedes the agent wake command
    record and the windowed watch command record, whose files it removed.
47. The planner route of stage 3 of issue 1006 rides the standing start
    surface: a gated start on the room issue of a campaign routes to the
    planner leg, and an issue that a campaign names as a node keeps the
    worker path. The lost alternatives: a new command word, because a
    command of the loop takes no word arguments and the room issue is the
    thread a person already writes; a plan label of the campaign, because a
    label marks a routing and the route needs no second surface; and the
    worker path on the room issue, because the room holds the thread and a
    worker leg would open a pull request on a branch the campaign owns as
    its artifact. The mutation gate derives its bound from the audit log
    alone, the window between the fetched tip and the newest commit of a
    person, so it holds no counter of the state directory: the lost
    alternative, a mutationgate state file reset by a comment of the room,
    because the count would drift from the history it claims to count, and
    the re-plan of the owner is the one honest reset. The consequence is on
    the record: a bound trip re-posts its escalation on each new start,
    and each post answers a person who set the start label, so no
    bound of quiet sits beside the gate, where the standing bounds keep one
    for the deliveries that arrive with no human act behind them. The
    citation grammar of the promotion door is one line, the word Promotes,
    the comment id, and the issue, because the door binds the audit log and
    the log carries no author of a prose discovery. The class findings read
    the artifact between the base commit of a person and the tip, so a delta
    that a merge commit carried still names its finding, whatever commit
    wrote it. The planner leg resumes no session and runs no readiness gate:
    the room issue holds a thread, not a brief, and the mutation gate is its
    gate. The lost alternative: the readiness gate before the planner, a
    gate that would park a discussion thread on its Readiness lines.
48. The wake prompt of a resumed leg is the messages that the leg has not
    served (issue 1042, landing 3). The cursor of a branch is the highest
    comment id that a spawn of the branch served; it sits in cursors.json
    beside the session record, the record of a successful spawn moves it,
    and a spawn that fails writes no cursor, so the next wake serves the
    same comments again. The comment ids of the forge are one sequence of
    the repository, so one id per branch covers the issue and the pull
    request of the thread. The wake prompt holds the comments above the
    cursor from every author other than the agent login, in id order,
    each with its id, its author, its time, and its entity, beside the
    denial-history rule and the operational tail of the role. The role
    rules and the commit rules sit in the transcript of the first leg of
    the branch, the prompt repeats no payload, and the denial-history
    rule rides the head of every wake prompt, because no other prompt of
    a branch holds it.
    The dispatcher reads the comments from the forge at spawn time, so a
    delivery that the forge superseded loses none, and the payload of a
    nudge or reviewer leg reads the pull request with its comments in one
    tea call, `tea pulls N --comments`, because the message of a wake is
    the body of a comment and the list read cuts it to one row. A comment
    of the agent login carries no message, the record voice of the loop:
    a wake whose cause sits in one, a verdict above all, names the read
    route and the leg reads the entity itself. The lost alternatives: no
    author filter, because a verdict of a reviewer leg runs under the
    agent login and the wake of a verdict would serve no message at all;
    the journal of the receiver as the message source, because the
    journal carries delivery events, not comment bodies; and the cursor
    on the in-flight entry, because the entry dies with the leg and the
    wake outlives it. The review comments of a pull request join no
    cursor and no wake prompt: they are the surface of the reviewer
    alone.
49. The resume of a changed plan is a copy (issue 1042, landing 4). The
    plan of a new spawn guards the resume no more: the spawn passes
    --resume with the recorded uuid and the new plan, the harness starts a
    copy of the session that keeps the whole conversation under the new
    setting, and the envelope of the copy records its own uuid on the
    branch, so the record names the id of the copy and the plan it runs
    under. The copy loses the prompt cache, the accepted cost of keeping
    the thread. The lost alternatives: the fresh start under a new plan,
    because it threw the transcript away and left the handoff to the forge
    thread, the guard of issue 996 before this landing; the plan pinned to
    the branch, because a plan is state of the entity and the label family
    of the issue rules it; and the copy made by the dispatcher itself,
    because the harness owns the session and the dispatcher owns no
    transcript. The probe of 2026-12-28 on claude 2.1.337 carried the
    shape: a background resume that passes new flags starts a copy under a
    new session id, keeps the whole conversation, and runs under the new
    model, permission mode, and settings bytes. The deploy note: the units
    of issue 1033 moved both leg roles to the claude plan, so the first
    continuation of every branch that recorded a zai session resumes as a
    copy at the rebuild that deploys this rule.
50. The status `idle` of the listing ends a plain leg (issue 1075). The
    listing keeps the state `working` for a session that ended its turn, so
    the state word alone held the branch for the stall grace. The settle
    bound `DISPATCHER_IDLE_GRACE` (default 30 seconds) reads the spawn time of
    the entry and the mtime of the transcript. The rule names one accepted
    limit: a plain session that only waits for a scheduled wakeup lists
    `idle`, so the release stops it, and the wakeup does not fire.
    The lost alternatives: a shorter stall grace, because the grace is the
    budget of a long step that writes no transcript (issue #665); and a
    release on the first `idle` read with no settle bound, because a session
    can list `idle` for a moment between two turns.
