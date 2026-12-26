# campaigns

The campaign store: the work graph of a multi-issue effort as one reviewed artifact on one branch.

## The Campaign Store

1. One campaign is one branch, ai/campaign-<slug>, and the branch holds campaign.json at its root: the nodes that name the issues of the campaign, the edges between them, and the plan, the role, and the budgets of each node. The register carries the decision that made the branch the home of the store (docs/adr/campaign-branch-as-store.md).
2. The git history of the campaign branch is the audit log of the campaign: every mutation of the graph is one commit, revertible on its own, and a re-plan lands as a push. The loop reads the artifact from the fetched tip of origin: the campaign gate of the dispatcher fetches the tip before a worker event is queued and parks a node whose blockers hold, and the merge edge reads the artifact at the merge of a blocker and queues each dependent that holds no other open blocker, so the artifact of a running campaign never goes stale and a blocked node parks before any spawn (issue 1006, stage 2; modules/services/dispatcher/README.md, The campaign gate and the merge edge). Stages 3 to 5 of the issue carry the promotion door and the mutation bound, the room read, and the push row of the dispatch table.
3. The artifact holds intent only: which issues belong to the campaign, which order they run in, and what each node costs. Live state stays on the forge — the open pull request of a node, the label of an issue, the verdict of a review — and the dispatcher joins the artifact and the forge at spawn time (docs/design.md, Stance 8).
4. The campaign issue of the forge holds the discoveries, the rulings, and the questions of the campaign. The room read folds the recent discoveries of the room into the prompt of each leg of the campaign (issue 1006, stage 4).

## Format of a Campaign

1. campaign.json holds one JSON object under a strict schema: a key that the schema does not name is a finding of the validate verb. The keys:
   a. slug: the slug of the campaign, lowercase letters, digits, and hyphens. The branch name joins ai/campaign- and the slug.
   b. issue: the number of the campaign issue, the room. Optional.
   c. nodes: the nodes of the graph. A node holds id, unique in the campaign; issue, the number of the issue whose work the node holds, one issue per node; plan, a plan name that the legs of the node run under, optional (issue 996); role, a role word, optional; and budgets, one name and one value per line, optional.
   d. edges: the edges of the graph. An edge holds from and to, the ids of its nodes, and semantics. The semantics after-finish means that the target runs after the issue of the source closes; after-merge means that the target runs after the pull request of the source merges; stacked-on means that the branch of the target stacks on the branch of the source.
2. The findings of the validate verb: a name outside its grammar, a repeated id, a repeated issue, an edge that names no node, a repeated pair, and a cycle of the graph. A write verb refuses its write and names the finding, so the branch never holds an invalid artifact through a verb.
3. campaign.mmd holds the generated mermaid view of the graph, beside the data. The view verb writes it deterministic: the nodes in sorted id order and the edges in sorted pair order, so the committed view of a branch regenerates byte for byte. The flake check fails when the view and the data disagree (lib/checks.nix).

## Commands of the Store

`project campaign` reads and writes the store (modules/programs/cli/project). A write verb writes the file only: the caller commits the write on the campaign branch.

1. `project campaign show` prints the head, one line per node in file order, and one line per edge in file order.
2. `project campaign validate` prints one line per finding, or one ok line.
3. `project campaign view` prints the mermaid view of the graph.
4. `project campaign new <slug>` writes a fresh campaign file. `--issue <n>` records the room.
5. `project campaign add-node --id <id> --issue <n>` appends one node. `--plan`, `--role`, and `--budget <name>=<value>` set the optional fields.
6. `project campaign add-edge --from <id> --to <id> --semantics <word>` appends one edge.
7. The commands share the exit-code table of the tool: a missing file answers 5, and an argument error answers 2 (docs/project.md).

## Store Law

Store Law of this topic, at its application (docs/design.md holds the map):

1. A campaign is one JSON file beside one generated view. A person reads the graph with the view and an editor alone, and the format, not the tool, is the contract.
2. No secret and no session transcript enters the artifact. The artifact holds ids, issues, semantics, plans, roles, and budgets, and nothing else (docs/secrets.md, Security Law item 8).
3. This store inverts one rule of the thread store on purpose, and the record of the register names the inversion: the sweep of the dispatcher reads campaign.json and drains the graph through the standing gates, where no tool of the loop runs a step on a thread (docs/adr/campaign-branch-as-store.md; docs/threads.md, Store Law item 3). The store itself still runs no step of the loop: the verbs write files, the caller commits, and the forge reviews and merges.
4. Every write leaves a valid artifact, and a refused write changes no file. An agent mutates the graph through the write verbs, and the commit of a mutation cites the forge comment that it promotes, with one line in its message: the word Promotes, the comment id, and the issue. The dispatcher gates the agent mutations on the audit log of the branch: at most a bound of commits that change the file lands between commits of a person, the breed-bound template, and a semantics change, a budget change, and a bound trip park the room issue in the needs-owner shape (issue 1006, stage 3; modules/services/dispatcher/README.md, The planner leg and the mutation bound).

## Purpose of the Store

Purpose of the topic: the repository carries the shape of a multi-issue effort as one reviewed artifact, so the loop drains a set of issues inside bounds and the owner reads one view instead of a scatter of issue bodies. Store Law above states the criteria.

## Use and Change the Store

Read a campaign: open campaign.json, or run `project campaign show`. The mermaid view serves the graph at a glance, and any mermaid renderer draws the committed campaign.mmd.

Write a campaign: run the write verbs inside a checkout of the campaign branch, then commit the files that they wrote. Regenerate campaign.mmd with the view verb in the same commit as a mutation that changes the graph. An agent write cites the forge comment it promotes in the commit message, and the loop gates the agent mutations of the branch on the audit log (Store Law item 4, the promotion door). A re-plan that removes or changes what the graph holds is a hand edit of a person: the write verbs append alone.

Change the store: edit this file, the commands, and the go tests in one commit (docs/design.md, Documentation Law item 2).
