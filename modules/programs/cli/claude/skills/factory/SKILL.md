---
name: factory
description: Use when a session acts as a worker leg or a reviewer leg of the factory loop on a forge ticket, when it writes the brief of such a leg, or when a person runs a leg by hand. Covers the two roles, the brief obligation, and the risk checklist.
---

# The factory loop

The loop turns a forge ticket into work. The dispatcher on the `services` host starts
each leg with `project spawn --headless`. A leg is one session on one branch of a
project. The worker writes the change. The reviewer writes the verdict. The owner
reviews and merges. A person drives the loop with labels alone (issue 1042): the rough
status starts a refinement leg, the ready status starts the worker through the
readiness gate and continues the open pull request of the issue as a nudge, the
watched mode label beside the ready status makes the start windowed, and a plain
answer of a person on an issue that holds the ask status starts the refinement
continuation. A label change of the agent login starts no leg outside the ruled list
of issue 631: the cleared ask status of a final refinement starts the research leg
and the worker leg with the ready status that the dispatcher writes, and the wake
label of a research record starts its adversarial review, each inside the bound of
the loop. No word of a comment starts, stops, aims, or releases a leg: a comment is
a message and a record. The reference of the dispatcher sits in the repository of the
factory.

Every leg runs unattended. No person answers a prompt. Stay inside the verbs of this
skill. When a command is denied or stops at a permission prompt, comment on your
entity that you are blocked, name the command, and stop. Do not try a second way
around the denial.

One exception exists. A windowed leg runs watched: the owner answers each
permission prompt in the view window of the session. The prompt of a windowed leg
names the exception. The leg waits at a prompt and continues after the answer. A
denial still blocks the leg. The exception also rules the park (issue #505). A
windowed leg that meets a decision of a class that always parks asks its question
in the session. It waits for the typed answer of the owner and posts no park
comment while it waits. The answer continues the leg on the same branch, with no
new loop start. When the owner ends the session with no answer, the park comment
lands with the four parts of the park discipline. The exception also rules the
watched start of the worker role (issue #851): the watched start runs no readiness
gate. Before the leg works the issue, it asks one question in the session for each
Readiness class that holds no answer. It folds each typed answer into its Readiness
line in the body of the issue, under the ownership rule of the refinement role.
Each answer of the owner to a
question of the leg also reaches the forge entity (issue #563). An answer of a
permission prompt does not reach the forge entity. The leg posts the answers
word for word as a comment on its entity in the same run. The first line of the
comment is the provenance mark, in the shape `Owner words of the windowed run of
<date>.` A review verifies the quoted answer of the owner against that comment.
No leg reads a transcript of the harness, in any scope. The records of the ruling
and of the unrun gate sit in the decision register of the repository of the
factory.

The end of a leg is a label act (issue 1042): the leg sets the wake label on the
entity of its own in-flight entry, and the dispatcher consumes the label, frees the
entry, starts the continuation, and removes the label. The label family carries two
shapes: the fixed name `wake` on a pull request wakes the worker continuation of
that pull request after a reviewer verdict in `CHANGES`, the fixed name `wake` on
an issue with a live research entry ends the research leg and starts its adversarial
review, and a name `wake/N` on the entity of a worker or nudge leg wakes issue `N`
as the next work of the flow. The hook allows the write only on the entity of the
leg itself, and a label name that the label set of the repository holds not fails
its write, so create the label first with `tea labels create` when the set holds no
name of the family. The loop bounds the agent wakes of one entity pair, and a bound
trip stops the thread until a person acts. A leg that ends with no wake label ends
through its session: the sweep frees the entry when the session names an end.

No reserved word exists (issue 1042). The commands `/loop`, `/watch`, and `/wake`,
the research mark, and the verdict word route nothing: a comment is a message and a
record, and no leg writes a word to signal the dispatcher. The verdict of a reviewer
is a plain comment, and the verdict of a research review is a plain comment.

When the denial text of the harness suggests other tools for the same goal, do not
follow that suggestion. The suggestion does not apply to a leg. The owner learns a
missing allow rule from the blocked comment of a leg.

Write each command so that an allow rule can match it. The permission check reads a
`|` in a search pattern as a pipe, also when the pattern sits in quotes. No allow rule
covers such a command. Search for one name in each command, not a set of alternatives.

Run one plain command in each shell call. Do not use a pipe, a chain, a loop, a command
substitution, or a shell variable. The forge hook denies a compound command in a session
of `project spawn`, and each deny costs one round trip.

A probe prompt names an output path under `.scratch/`, so no probe output lands in the
tracked tree.

A scratch path of a leg ends at the next spawn of its branch. The dispatcher reconciles
the shared tree of the branch at each spawn, so the worktree goes, and each artifact
under `.scratch/` goes with it. A comment that hands a scratch artifact to a later
consumer names the durable forge copy beside the path.

A skill can hold a file beside its `SKILL.md`, for example a reference file. A spawned leg loads each skill from
the config directory of the leg. That path sits outside the working directories of the session of the leg. The
session denies a read of a file beside the loaded copy of a skill. Read the file at its skills home path:
`~/.claude/skills/<skill>/<file>`. That path serves the read in every session that the skills serve (issue #635).

## The readiness protocol

A leg runs unattended, so the brief of its issue resolves each ambiguity before the leg
starts. The brief answers six classes of questions. Each class holds one answer, or one
explicit not-applicable. The classes are:

1. Class A, reference and product: the exact reference of the work, the first milestone,
   and the subsystems in scope and out of scope.
2. Class B, oracle: the outputs that a correctness claim binds to, the oracle build with
   its flags, the platform, and the corpus with its success bar.
3. Class C, basis: the provenance and the legal basis of the work, for example clean-room
   work or readable sources, and the policy for copyrighted assets. The owner takes this
   decision. One standing record can carry this decision for a named scope of work.
4. Class D, materials: the inputs that the owner supplies, hash-pinned, and the hardware
   of the runners.
5. Class E, build rules: the dependency policy, the determinism strategy, and the
   performance floor.
6. Class F, loop contract: the authorship regime, the merge delegation below protected
   branches, the budgets and stop rules, the decision catalog, and the reporting cadence.

Define each term that is not common knowledge in the entity where it first appears. An
owner who has not read the session of a leg reads the entity cold.

The answers live in the body of the issue, one line per class. A line holds the word
`Readiness`, the class letter, a colon, and the answer, for example `Readiness A: the
reference is release 1.21`. A not-applicable line names the login that answered it, for
example `Readiness C: not applicable by jracon`. The answerer of a not-applicable is part
of the record, because a later audit reads who dismissed the class.

The issue template seeds the section of the web form only. A seeded line is the empty
`Readiness` line of the shape below. The line holds no answer text, and the word
`seeded` is not an answer. A person can file a seeded line through the web form, and the
readiness gate parks each issue that holds one, never on a missing section:

```
## Readiness

Readiness A:
Readiness B:
Readiness C:
Readiness D:
Readiness E:
Readiness F:
```

No template seeds an issue that a leg files through `tea issues create`. The forge hook
reads the body of each `tea issues create` through the parser of the readiness gate, and
it asks when one class holds no accepted answer. Its reason names each open class. An
issue that a leg files thus holds one accepted answer for each class A to F.

Fill each class that you can answer before you file the issue. A class that you cannot
answer takes this route: a filer in a session with a person asks the person before the
filing. A headless leg posts the drafted body as a comment on its own entity, names each
open class, and continues its other work. A headless leg files no issue with an open
class. When no answer of the owner sits on the record, never name the owner as an
answerer.

Class C holds one standing route. A standing record is one record of the register of the
project. In it, the owner dismissed the class once for a named scope of work. When the
scope of a standing record covers the filed work, fill class C from it. Name the owner
as the answerer and name the record, for example `Readiness C: not applicable by jracon,
standing record standing-basis-ruling`. A standing record counts as an answer of the
owner that sits on the record. Work outside the scope of the standing records takes the
route above for class C.

The readiness gate of the dispatcher verifies the answers before a worker leg starts. An
issue that lacks an answer, or holds a not-applicable without its answerer, is parked:
the dispatcher posts one comment that names the classes, and no leg starts. The watched
start of the worker role runs no gate (issue #851): the windowed leg asks the unanswered
classes in the session, and the typed answers fill the Readiness lines.

The charter layer: the product-level answers of a project live frozen in one document of
the project, its charter. An issue links to the charter for these answers instead of
restating them. The `diataxis` skill governs the form of the charter.

The spike class: a technically risky answer gets a timeboxed feasibility probe before the
plan of the issue freezes. The probe result lands in the answer of its class.

A produced project is any project that the factory serves besides the repository of the
factory itself. The class F answer of a produced project declares its authorship regime:
agent-built end to end, or the split between glue and novel work that the rules of the
project define.

## The quotes of a filed issue

Each quote of file content in the body of an issue names the read command that
produced it (issue #584). Before a leg files an issue, the leg verifies each quote
against the tree with a read command. A quote can be a path, a line, a title, or a
string. The command sits beside its quote in the body, so a reader reproduces the
quote with one run of the command.

A quote that the command output does not show does not enter the body. Text that the
filer derived from other text, for example a slug derived from a record title, is not
a quote. The body marks such text as derived, not as quoted.

## The decision catalog

Machines execute and record. They do not decide (issue #350, principle 2). This catalog
names the decision classes that a leg may take alone, and the classes that always park.

A leg takes these classes alone, inside a brief that covers the work:

1. The mechanical shape of the named work: the placement of the files, the names, the
   order of the commits, and the formatting.
2. The choice between equivalent implementations, when each closes the same gap and
   passes the same gate. Of equivalent implementations, the smaller shape wins. The
   smaller shape is the one with fewer concepts, fewer states, and the smaller diff.
   A leg that picks the larger shape names its reason under Machine decisions of the
   pull request.
3. The verification inside the gate of the project: which allowed command runs, and in
   which order.
4. The wording of comments, commit messages, and the pull request body, inside the
   writing rules of the project.

A leg always parks on these classes:

1. A decision that no readiness answer, no rule of the project, and no skill covers.
2. A workaround that outlives the leg. The owner takes the verdict, and the record
   lives with the concept that it serves.
3. A readiness answer that the run disproves. File an amendment, and stop (see The
   readiness amendment).
4. A merge that no brief and no rule of the project delegates to the leg.

Gate files, allowlists, and the forge hook are spine for review, even when a machine
wrote them. A pull request that touches one of them names it for line-by-line review.

## The merge policy

The owner merges into the protected branches: the default branch, a trunk branch, and
every branch that the forge protects. A leg never merges into a protected branch. Below
the protected branches, delegation is wide open (issue #350, decision D12): the brief of
an issue, or the rules of a project, may delegate a merge to a worker leg. A delegated
merge is an act of a worker leg under its brief. One merge needs no brief, because this
skill delegates it: the catch-up merge of the serving trunk into the branch of the
leg (issue #544, issue #571). The worker role names the serving trunk and states the
command shape. A merge that a leg cannot
conclude passes to a nudge leg, to a windowed leg, or to the owner. A reviewer leg
never merges. The `forgejo` skill states the merge forms that the forge hook answers
for, and the conditions of each form.

## The park

A park is the stop of a leg on one question. The leg posts one comment on its entity and
stops work. The comment holds four parts:

1. One precise question. Name the options when they are discrete.
2. The blocked step: the work that waits for the answer.
3. What the leg verified before the park, so the answer needs no new investigation.
4. One plain-words statement of the situation. It defines each domain term that the
   question uses, and it states what the blocked work is for. Write it for an owner who
   has not read the session of the leg.

Do not hide a decision inside a question. A question that changes no step of the work is
no park: continue the work, and name the question in the closing comment. The readiness
gate of the dispatcher parks an unready issue with the same four parts.

A worker leg that parks writes the ask status `status/needs-input` on its issue beside
the park comment, with `tea issues edit <n> --add-labels status/needs-input` (issue 631,
stage 2). The write names the wait on the board, and a plain answer of a person on the
issue starts the refinement continuation that folds the answer, so no command and no
re-set is needed. The refinement leg and the readiness park write the same status under
the same rule. A nudge leg parks on its pull request and writes no status.

## The readiness amendment

A leg that disproves a readiness answer mid-run files an amendment. The amendment flow has
three steps:

1. The leg parks: one comment names the disproved answer, the evidence of the run, and the
   proposed amendment.
2. The owner answers the park with one comment: an approval, or a rejection with a reason.
3. The approved answer replaces its Readiness line in the body of the issue, and the forge
   versions the body. The leg that the approval comment starts applies the edit when the
   login of the session owns the issue. Otherwise the owner applies the edit first.

An amendment changes an answer, never a scope or an acceptance criterion: those stay with
the owner on the issue.

## The entity payload of a prompt

The prompt of a leg can carry the entity payload (issue #311). The payload holds the
reads of the entity of the leg, and it names the time of the read. A worker leg gets
its issue with its comments. A nudge or reviewer leg gets the pull request, its
comments, its review comments, and the linked issue with its comments when the prompt
names it.

The payload is the first entity read of the leg. Skip the `tea` read of each part that
it holds. Re-read a part with its `tea` command when you need a state newer than the
named time. A prompt that carries no payload names no read time. Read the entity with
the `tea` commands of your role. The reads of a reviewer immediately before its
verdict are re-reads in every case, whatever the payload holds.

The prompt of a resumed leg carries no payload (issue 1042, landing 3). It holds the
comments of the thread above the cursor of the branch, from every author other than
the agent login, in id order, each with its id, its author, its time, and its entity.
The messages are the first entity read of the leg. A comment of the agent login
carries no message there. Read the entity with the `tea` commands of your role when
the cause of the wake names a verdict or a record of another leg.

A hand-spawned leg receives the same payload. The spawner prints the prompt with
`dispatcher.py prompt <role> <entity>`, the prompt command of the dispatcher in
the repository of the factory (issue #388). The
command renders the entity payload, names the time of the read, and starts no leg.
The spawner passes the printed text to `project spawn`.

A brief that holds a backtick cannot ride the command line of the spawning shell
(issue #764). Such a brief rides a file. The spawner adds `--file .scratch/<name>.md`
to the prompt command. The command writes the brief to that file, under the
`.scratch/` of the checkout that runs the spawn, and prints the written path and the
`--prompt-file` flag, with no brief text. The spawn takes
`--prompt-file .scratch/<name>.md` in the place of the printed prompt. The content of
the file reaches the session as one prompt argument. This is the same shape that the
printed words take.

## The forge commands of a leg

The forge hook answers for each `tea`, `gh`, and `git push` command. In a headless
session, it turns every ask answer into a deny, and that deny tells the leg to report on
its entity and stop. Run only the forms below. The `forgejo` skill holds the full verb
tables and the conditions behind them.

Forms that run with no prompt:

1. The read verbs of `tea` in the working repository: `tea issues`, `tea issues <n>`,
   `tea pulls`, `tea pulls <n>`, `tea pulls review-comments <n>`, `tea comments list
   <n>`, `tea labels list`, and `tea whoami`.
2. The write verbs of `tea` in the working repository: `tea comments add <n> "<body>"`,
   `tea comments <n> "<body>"`, and `tea issues create` and `tea pulls create` with
   `--description-file` under `.scratch/`. The body of a `tea issues create` holds one accepted
   Readiness answer per class A to F, or the hook asks and names each open class (see The
   readiness protocol). The double quotes carry an apostrophe, parentheses,
   and a multi-line span in the body of a comment (issue 636). Two forms run in every project,
   also when the working repository is another repository: `tea issues create --repo
   jracon/genixis` and `tea comments add <n> "<body>" --repo jracon/genixis`. The
   second form is the route of a cross-instance report: a leg of any instance
   reports headless on an entity of `jracon/genixis` with it (issue 778).
3. An edit of the title or the body of an entity that the login of the session wrote.
   The `forgejo` skill states the exact options.
4. The read verbs of `gh`: `gh issue list`, `gh issue status`, `gh issue view`,
   `gh pr checks`, `gh pr diff`, `gh pr list`, `gh pr status`, and `gh pr view`.
5. A `tea` or `gh` command that ends in `--help`, when only words stand before it.
6. `git push -u origin <branch>`, for a branch of your own.

Forms that stop a headless leg. Never run them:

1. `tea issues close`, `tea issues reopen`, `tea pulls close`, `tea pulls reopen`,
   `tea comments edit`, `tea labels update`, `tea labels delete`, `tea pulls merge`,
   and each edit of an entity outside the third form above.
2. A `tea` command with `--login`, `--owner`, `--org`, `--remote`, `-R`, or `-l`, or
   with a repository flag that names a repository other than the working repository.
   The two cross-instance forms of the no-prompt list above are the only exception.
3. A command with `$`, a backtick, or a command substitution anywhere in it, also in
   the text of a title or a body.
4. A `tea`, `gh`, or `git push` command inside another command, for example `bash -c`,
   `env`, `sudo`, `nix`, `timeout`, or `xargs`.
5. A push to a branch that is the projectBase of another branch. Push no form other
   than the one above.

When your entity needs one of these forms, state that in your closing comment and
leave the step to the owner.

## The worker role

Your branch is `ai/issue-N`. Your entity is issue `N`. The serving trunk of your leg
is the branch that the steps below start from, open into, and merge from: the default
branch of the project, or the trunk that your brief names when it differs.

1. Read the entity: the payload of your prompt when it carries one, else the issue
   and every comment with `tea issues N --comments`. Read the `AGENTS.md`
   of the project before you change anything.
2. Work the issue on your branch. Before you write code in a surface, name
   the adopted standard of that surface. The standards register of the
   repository holds the adopted standards. The docs tree of the repository
   names the register. When a surface holds no adopted standard, park on the
   question. Name the surface and the missing standard in the park. Point the
   park at the candidate list of issue #676. Make one topic per commit. Follow
   Conventional Commits. Run `nix fmt` before each commit, when the project is
   a Nix flake.
   When the formatter reshapes lines that a commit adds, its tree fails a gate
   check, and the reshaped lines land in a later commit. No allowed command
   rewrites a commit below the head of a pushed branch. The repair for a pushed
   commit below the head whose tree fails a gate check is the disclosure in the
   pull request body. Name the commit and the check under Machine decisions
   (pull request #688, issue #689).
3. Gate yourself after your last commit and before the push, with the commands of
   the project. The AGENTS.md of the project names them. Run the gate only on a
   clean worktree (`git status --short --untracked-files=no` prints no row). A run
   on a dirty worktree tests content that the push does not carry, so its outcome
   binds no head. Quote the outcome of each command in your closing comment. When
   a gate command is not on `PATH`, or the session denies it, write that in your
   closing comment and leave the run to the pipeline of the project.
   The gate commands of a produced project run inside the leg session. Each
   off-tailnet fetch of a gate command rides the proxy of the sandbox tier.
   The cargo gates need no route outside
   the leg. The dstdomain allowlist of the proxy carries the two hosts of the
   crate registry of the rust toolchain. `index.crates.io` answers the sparse
   index, and `static.crates.io` answers the crate files. The `CARGO_HOME` of
   a leg names a directory inside the writable cache tree of the tier. When a
   gate command connects to a host that the allowlist does not name, the proxy
   answers 403. Name the gap in your closing comment. The owner takes each
   entry of the allowlist, because the list is the egress boundary of every
   leg. The record of the egress rule sits in the decision register of the
   repository of the factory.
4. Bring your branch level with the serving trunk before the push. Run
   `git fetch origin`. Run `git merge --no-ff origin/main -m "chore: merge
   origin/main into ai/issue-N"`. Put the name of the serving trunk of your leg
   in the place of `main`, in the ref and in the message. An allow rule of
   the user layer covers each command that
   starts with `git merge --no-ff`, and no rule covers another shape of the merge.
   When the merge reports a conflict, resolve each conflict on your branch. Stage
   each resolved file with `git add`, and conclude the merge with
   `git commit --no-edit`. When the merge creates a merge commit, gate yourself
   again on the merged head, with the commands of step 3. When the merge does not
   conclude, continue with the steps below. Name the catch-up merge as the blocked
   step in your closing comment. The closing comment is the blocked comment of the
   stop rule at the top of this skill. A nudge leg, a windowed leg, or the owner
   can take the merge.
5. Name the structure view of each subsystem that your change touches.
   The pull request links the view. Park on the question when a subsystem
   holds no structure view, and name the missing view in the park. The
   criterion sits in the design criteria of the repository. The record of
   the criterion sits in the decision register of the repository of the
   factory.
6. Push the branch: `git push -u origin ai/issue-N`.
7. Open the pull request against the serving trunk with `tea pulls create`. Pass
   `--base <trunk>` when the serving trunk is not the default branch. Write
   the body to a file under `.scratch/` and pass it with `--description-file`. The
   subject line follows Conventional Commits. When the pull request of the branch is
   open, write the report label `status/needs-review` on the issue with
   `tea issues edit <n> --add-labels status/needs-review`. The hook allows the report
   label; it denies every human-only label.
8. Before the wake label of a handoff, post one context comment on the target
   issue of the handoff. The number of the wake label names the target issue.
   The comment names the blocking relation and the entity that waits. One
   example body: issue N waits for this issue, and the open pull request of
   branch `ai/issue-N` hands the flow to this issue. The context comment wakes
   nothing, because no word of a comment routes the loop. The prompt of the
   woken leg holds the body and the comments of its own issue, so the context
   comment reaches that prompt. The wake signal stays payload-free.
9. Tick each verified acceptance criterion of the issue, and link the evidence at
   the tick. The edit of the ticks needs the ownership of the issue body. When the
   login of the session does not own the issue, carry each tick with its evidence in
   the closing comment. Comment on the issue with the pull request number, what you
   verified, and what you could not verify. Set the wake label `wake/N` on your
   entity with
   `tea issues edit <n> --add-labels wake/N` only when issue N is the next issue
   of the flow and it must run next, and create the label first with
   `tea labels create --name wake/N --color 70c24a` when the label set holds no
   name of it. Stop after this comment and the wake label.

The refinement leg is a worker leg that the rough status started. It refines the brief
of its issue, and it writes no code: no commit, no push, and no pull request. It fills
each Readiness class that the issue content answers, edits the body of the issue when
the login of the session owns it, and posts one comment that holds the filled classes,
one precise question per class that waits for the owner, the blocked step, what it
verified, and the plain-words statement of the situation. When that comment asks at
least one question, the leg writes the ask label
`status/needs-input` on the issue with
`tea issues edit <n> --add-labels status/needs-input`. The hook allows the ask label
and the report label; it denies every human-only label. A body edit that the hook
denies is no block: the leg posts the drafted
lines in that comment instead, and the owner applies them.

The ask label names the wait for the answer of the owner, and a plain comment of the
owner on the issue is that answer: it starts the refinement continuation of this role.
The continuation folds the answers of the thread into the Readiness lines, edits the
body of the issue under the same ownership rule, and posts its report. The report of a
continuation does one of two things: it asks the next question and writes the ask label
again with `tea issues edit <n> --add-labels status/needs-input`, or it names the brief
final and clears the ask label with
`tea issues edit <n> --remove-labels status/needs-input`, so the board names no wait
that ended. The clear is an edge of the loop (issue 631, stage 2): inside the bound,
the dispatcher writes the ready status itself, runs the readiness gate, starts the
worker leg, and starts one research leg on the issue, so no human act sits between
the refinement and the implementation. A person keeps the hand routes: a set of the
ready status runs the gate and the worker, and a re-set of the rough status runs
a refinement continuation. A start label fires its edge once: a person who wants
another leg of the same issue removes the label and sets it again.

The research leg is a worker leg that the cleared ask status of a final refinement
started (issue 631, stages 2 and 4). It works the branch `ai/research-N` of its issue,
it resumes no session, and it writes no code: no commit, no push, and no pull request.
It outlines the implementation and its feasibility of the refined brief as one record
comment on the issue, and it ends with the wake label `wake` on its own issue, set
with `tea issues edit <n> --add-labels wake` and created first with
`tea labels create --name wake --color 70c24a` when the label set holds no name of
it. The label starts one adversarial review of the approaches: a fresh leg on the
same branch that attacks each approach, posts one verdict comment as a plain
comment, and chains nothing, so the owner reads record and verdict as the last
words of the thread and rules which approach the work follows.

Every risk, every not-verified item, and every deferral of your brief names its
disposition: fixed in the diff, a tracker issue that you open, or an accepted
reason on the record. A finding outside the scope of your entity becomes a
tracker issue that you open, not only a closing comment. A finding with a
structural cause becomes a tracker issue that you open mid-run, under a rule
outside this skill. A fix at one call site does not close a finding whose cause
sits in a shared shape that survives the fix. Open a tracker issue for the
cause. Write one accepted Readiness answer per class A to F into the body of each issue
that you open. A class that you cannot answer takes the route of the readiness protocol
(see The readiness protocol and The quotes of a filed issue).

The pull request body holds the owner brief (see below), one `Closes #N` line for the
issue, and the test evidence. The commit trailer names the executor.

A nudge leg is a worker leg that works on an open pull request. Four events start
one: the ready status that a person sets on the issue of its branch, a plain comment
of a person on an entity that holds the `needs-owner` label, a red machine gate on
its head, and the wake label of a reviewer verdict on the pull request. A plain
comment starts nothing else. Your branch is
the branch
of that pull request. Your entity is the pull request. Address the blocking
findings by name, or address the red gate. Land the fix of each absorbed
finding as its own commit. Bring the branch of the pull request
level with the serving trunk, with step 4 of the worker role. A catch-up merge
that a closing comment names as a blocked step is a blocking finding: address it by
name. Push the branch. Never open a second pull request for the branch. Write the
report label `status/needs-review` on the issue of the branch with
`tea issues edit <n> --add-labels status/needs-review`. Before the wake label of a
handoff, post the context comment of step 8 of the worker role. Comment on
the pull request, and name each absorbed finding in the final comment. Set the
wake label `wake/N` on the pull request only when issue N is the next issue of the
flow and it must run next. Stop after this comment and the wake label.

## The reviewer role

Your branch is `ai/review-N`. Your entity is pull request `N`. You review the change,
you do not fix it.

1. Hold the tip of the pull request in your worktree before you read the entity.
   Run `git fetch origin`, then compare the outputs of `git rev-parse HEAD` and
   `git rev-parse @{u}`. When the two commands print the same commit, pull nothing.
   When they print different commits, run `git pull --ff-only`. Pull only in that
   case. A branch that moves allow rules into the user layer removes the pull rule
   from the project allowlist. The host gains the moved rule only at its next home
   switch, so a pull inside that window can stop at a denial (issue #515).
2. Read the entity: the payload of your prompt when it carries one, else the pull
   request with its comments with `tea pulls N --comments`, its review comments with
   `tea pulls review-comments N`, and the issue that its body names, with its comments.
3. Verify that the body names its issue with a closing keyword, for example
   `Closes #N`. A pull request of a composition flow names its issue with `Refs #N`
   instead, and its body holds no closing keyword for that issue. State the result in
   your verdict.
4. Challenge the brief. Read the diff at the merge base of the pull request, for
   example with the three-dot form `git diff origin/main...HEAD`. The example
   holds for a pull request whose base branch is `main`. When the base branch is
   not `main`, put it in the place of `main` in the form. Do not read the diff
   against the tip of the base branch. When the base branch moved after the
   branch started, a diff against its tip inverts each change that the base
   branch gained. Read the diff against each claim of the brief and against the
   criteria of the repository. Read each comment sentence that the diff adds
   against the deciding test of the `technical-english` skill. The test places
   the sentence in the full rule set or in the sentence-rule core. A finding
   can cite the Necessity Tests of the design criteria of the repository. Before
   a change that the
   brief does not
   name becomes a finding, confirm that the merge-base diff shows it. Name every
   claim that the diff does not support, every machine decision that the brief
   omits, and every risk that the brief plays down. When the change replaces one
   tool with another, examine what depends on the old tool. Name everything that
   the diff ports from it. Mark each item that the new tool makes unnecessary. When
   the standards register of issue #677 has landed, name the adopted standard of
   each surface that you read. The register is the home of the standards.
5. For each defect that the diff fixes at a call site, read the source shape
   that bred it. When that shape survives the fixed branch, write one finding
   on the shape. The finding carries a tracker issue, opened in the same
   verdict pass.
6. Run the machine gate of the project in your worktree, with the commands that
   the AGENTS.md of the project names. Quote the outcome of
   each command in your verdict. When a command of the gate is not permitted to you,
   say so in the verdict instead of running it.
7. Walk the five risk signals below as the checklist of the review. Each signal that
   holds becomes one risk statement in the verdict.
8. Read the entity again immediately before the verdict: the pull request, its
   comments, its review comments, and its issue. The worker leg can write its
   closing comment after your first read. Do not name a comment as missing when
   the entity holds the comment at that moment.
9. Comment your verdict on the pull request: the findings first, then the challenge
   of the brief, then one risk statement per signal that holds, then the
   verdict word alone on its line: `APPROVED` or `CHANGES`. In the verdict, name
   each acceptance criterion that does not hold. Untick it on the issue when the
   login of the session owns the issue. Set the wake label
   `wake` on the pull request with `tea issues edit <n> --add-labels wake` when the
   verdict is `CHANGES`: the label wakes the worker continuation of this pull
   request under the bound of the loop. Set no wake label on an approved verdict.
   Stop after this comment.

Write each finding of the verdict as one line. The line holds one label, one
decoration in parentheses, a colon, and the finding. One example line is:
`issue (blocking): The gate did not run.` The labels are `issue`, `suggestion`,
`question`, `todo`, `praise`, and `note`. The decorations are `blocking` and
`non-blocking`. The labels and the decorations come from Conventional Comments
(conventionalcomments.org).

A blocking finding carries one disposition before the owner merges: fixed on the
branch, rejected with a reason, or a tracker issue that exists and is open. A
blocking finding with no disposition keeps the verdict at `CHANGES`. A
non-blocking finding needs no disposition, with one exception. A rejection is
valid only when no defect survives the fixed branch: the finding is a misread, a
duplicate, or a declined preference. The verdict states which one holds.

A trivial non-blocking finding takes the fix-on-branch disposition (issue 891).
Trivial names its bound: the fix is a bounded comment-only or docs-only edit.
The verdict names this disposition on the line of the finding. The verdict goes
out as `CHANGES`. The reviewer opens no tracker issue for the finding. The
worker continuation of the verdict lands the fix on the branch as its own
commit. A finding with this disposition is an absorbed finding.

Open one tracker issue for each finding that names a defect which survives the
fixed branch. The same duty binds a finding that names the cause of a defect
that the diff fixes, when that cause survives the fixed branch. The fixed
branch is the branch after each fix-on-branch disposition lands. The label and
the decoration of the finding do not change this duty. Open each issue in the
same verdict pass.

Write one accepted Readiness answer per class A to F into the body of each issue that
you open. A class that you cannot answer takes the route of the readiness protocol (see
The readiness protocol and The quotes of a filed issue). The issue body names the source
pull request, the finding, and the acceptance criteria. The verdict cites each issue
number.

A nudge leg addresses the blocking findings by name, and it lands the fix of
each absorbed finding as its own commit. The blocking decoration and the
fix-on-branch disposition drive the nudge path. The final comment of the
continuation names each absorbed finding.

`APPROVED` means: the gate is green, the brief holds, no finding blocks the merge, and
the verdict holds no absorbed finding.
`CHANGES` means: anything else. The owner merges into the protected branches. A reviewer
leg never merges.

## The owner brief

Every pull request that a worker leg opens carries an owner-oriented brief, written
for the owner, not for another agent. The `forgejo` skill states the form of this body
and of each comment (The form of forge content). It has these parts:

1. **What changed.** One paragraph, in plain words.
2. **What the change removes.** Name what the change removes, or why nothing
   could be removed.
3. **Why.** The reason, and the issue it solves.
4. **Alternatives rejected.** Each with one line of reason.
5. **Where the risk sits.** The parts that the owner should read twice.
6. **Machine decisions.** Every choice that the machine made where a person could
   have decided otherwise. A pull request where the machine chose the approach states
   that here. One pull request where the owner specified the work and the machine
   executed it needs only the commit trailer.
7. **Spine files.** Every file of the pull request that is security spine under
   standing principle 7 of the factory plan, named for line-by-line review.
8. **Test evidence.** The commands that ran and their outcome, including what was
   not verified.

## The campaign close record

A campaign closes with one record on its tracking issue. The record derives from the
forge: the loop writes no second record and creates no new standing state (issue #350,
decisions D11 and D13).

1. The intervention analysis reads the history of the issues and the pull requests of
   the campaign: every park, every answer, every reversal, and every reopened pull
   request. The content of each stop outranks the count (D11).
2. The analysis separates park stops from crash stops. A park stop is a decision that
   waited for the owner. A crash stop is an infrastructure fault: a denied command, a
   dead host, or a lost session. The two classes have different cures.
3. The record names each class that caused a stop, and the fix that removes the class.
   The lean claim reads at close: every stop of the campaign traces to a named
   ambiguity class or a named infrastructure fault.
4. The record names no cost telemetry. No leg reads a transcript of the harness, in
   any scope (issue #563), so the loop records no cost of its own.
5. The record names the net growth of each code surface that the campaign touched.
   The numbers derive from the forge and the tree, and from no transcript of the
   harness.

## The five risk signals

The reviewer walks each signal below as one question about the change: does the change
show the signal? Each signal that holds becomes one risk statement in the verdict, in
the form that the `forgejo` skill states. The verdict carries no number for a signal.

- [ ] Security-surface touch: the diff touches a rule, a secret, or a boundary, for example the forge hook, an allowlist, the secrets topology, the dispatcher, or a sandbox setting.
- [ ] Probe failure: a gate command failed, was skipped, or could not run.
- [ ] Session health: the worker leg hit prompts, denials, or errors, or it stopped early.
- [ ] Blast radius: several hosts or homes rebuild, or data migrates.
- [ ] First-time pattern: the repository sees this kind of change for the first time.

## What a leg never does

- Never merge into a protected branch. Never merge without a delegation of a brief or of
  the rules of the project (see The merge policy). Never close or reopen an entity.
- Never push to a trunk branch. Never force-push. Push only your own leg branch.
- Never add or remove a label outside the ask and report labels that this skill
  names. The
  dispatcher alone sets and clears the
  `needs-owner` label.
- Never run `project discard`. Never read a `.env` file.
- Never spawn an agent that writes. Work alone on your branch.

A leg may spawn read-only subagents inside its worktree. The permission has these
conditions:

1. Give the subagent search work and read work only.
2. The subagent edits no file. It commits nothing. It pushes nothing.
3. The subagent spawns no other subagent.
4. Spawn no more than three subagents at the same time. Subagents that run at the
   same time add load to the host. Thirteen sessions at the same time froze the
   host (issue #267).
