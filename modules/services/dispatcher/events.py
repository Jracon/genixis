"""The event rules of the receiver: deliveries, labels, and the gates that
sit before a spawn.

This module turns one verified forge delivery into zero or one queued
event, routes the status edges and the comment classes, runs the readiness
gate before a plain worker start, and holds the breed bound of the ruled
agent-chained starts. The routers of the loop call each other in cycles,
so the names this module borrows from its siblings bind at the end of the
module body, after every definition, and every call resolves at call time.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time

from common import (
    AGENT_LOGIN,
    REPO,
    TEA,
    as_int,
    label_names,
    load_json,
    log,
    ref_name,
    state_lock,
    state_path,
    store_json,
)
from records import (
    BreedgateState,
    EventRecord,
    LabelRecord,
    LabelsState,
)

# the word of the prompt entry point, which prints the brief of a watched
# leg for a hand spawner: a plain word of the command line of the
# dispatcher, and no signal of the forge
WATCH_WORD = "watch"
AI_PREFIX = "ai/"
WORKER_BRANCH = "ai/issue-{n}"
REVIEWER_PREFIX = "ai/review-"
REVIEWER_BRANCH = REVIEWER_PREFIX + "{n}"
# the research branch of one issue (issue 631, stage 2): the research leg and
# its adversarial review work it beside the worker branch of the same issue,
# because the owner ruled no hard gate sits before the worker, so the record
# and the implementation run in parallel. The branch also isolates the
# release: a comment of the agent login frees the entries of the research
# branches of an entity only when it carries the research mark, so the record
# of the research never stops the worker mid-run
RESEARCH_PREFIX = "ai/research-"
RESEARCH_BRANCH = RESEARCH_PREFIX + "{n}"

# the label of a thread that the loop stopped and a person must act on
# (issue #525): the dispatcher sets it when a wake bound trips, and the
# human act that resets the bound removes it
NEEDS_OWNER_LABEL = os.environ.get("DISPATCHER_NEEDS_OWNER_LABEL", "needs-owner")
# the color of a label that the dispatcher creates (issue #977): the status
# family of the forge carries this green, and a created label takes it too,
# so one label set keeps one look
LABEL_COLOR = "70c24a"
# the status family of the loop (issue 631): the rough status starts a
# refinement leg on any issue content, the ready status starts the gated
# path that runs the readiness gate, the ask status names a wait for a human
# answer, and the report label is the one that a leg writes for an open pull
# request. The five sit in the exclusive status scope of the forge, and the
# human-only names stay in forge.humanLabels, so a label change of the agent
# login can write no edge label. The ask status, the report label, and the
# confirmation label trigger nothing. The units set nothing: the code default
# is the deployment value
ROUGH_LABEL = os.environ.get("DISPATCHER_ROUGH_LABEL", "status/needs-spec")
READY_LABEL = os.environ.get("DISPATCHER_READY_LABEL", "status/agent-ready")
INPUT_LABEL = os.environ.get("DISPATCHER_INPUT_LABEL", "status/needs-input")
REPORT_LABEL = os.environ.get("DISPATCHER_REPORT_LABEL", "status/needs-review")
# the watched-start mode (issue 1042, landing 2): a mode label is state, so
# it stays on the issue until a person removes it, and every gated start of
# the issue reads it and spawns a windowed leg. It shares no scope with the
# status family, because the forge replaces the label that an issue holds in
# one scope, and the watched mode must sit beside the ready start. The word
# of a comment names no start: the label alone rules the mode
WATCHED_LABEL = os.environ.get("DISPATCHER_WATCHED_LABEL", "mode/watched")
# the bound of the agent-chained starts (issue 631, stage 2), the wake bound
# as the template: at most this many fired transitions of the agent on one
# entity until a human act resets. The count records the fired transition,
# not the legs it queues, so one clean chain of an issue spends one count on
# the final refinement and one on the review of its research record, and the
# default of two admits exactly one chain per human act. A transition past
# the bound comments on the entity, names the owner, sets the needs-owner
# label, and starts no leg. A human comment on the entity, the closure of
# its pull request, and a person-set label edge reset the bound, the reset
# that a human comment carries. The units set nothing: the code default is
# the deployment value
BREED_LIMIT = int(os.environ.get("DISPATCHER_BREED_LIMIT", "2"))
# the research mark (issue 631, stage 2): the first word of the record
# comment of a research leg and of the verdict comment of its adversarial
# review, the grammar of the wake command. The marked comment of the agent
# login frees the research entries of its entity and nothing else, and a
# freed entry of the research kind starts one adversarial review inside the
# breed bound. The mark rides the login of the agent, so the sender check of
# the comment rule comes first and a person writing the word starts nothing
RESEARCH_MARK = os.environ.get("DISPATCHER_RESEARCH_MARK", "/research")
# the verdict words of a reviewer verdict comment (issue 662): the word
# alone on its own line closes the verdict, the form that the reviewer role
# of the factory skill rules. The requeue of a stopped reviewer reads the
# grammar, so the verdict comment of the reviewer itself requeues nothing,
# whatever entries of the entity the release of that comment frees
VERDICT_WORDS = ("approved", "changes")
# the conclusion words of a gate delivery. A status delivery of the forge
# family (api.CommitStatusPayload: sha, state, context, repository, sender)
# carries them in state, with the words pending, success, error, failure. A
# workflow run delivery of this forge carries them in run.status, with the
# words blocked, cancelled, failure, running, skipped, success, waiting
RED_STATE = "failure"
GREEN_STATE = "success"
# the action word of the workflow run delivery of this forge: the run ended,
# so run.status holds the conclusion of the run
RUN_COMPLETED = "run_completed"

# the link keyword of the factory loop (issue #356, L7): a closing keyword
# names the issue that a pull request solves, and Refs names the issue of a
# composition flow, whose pull request must not close it (the merge policy of
# the factory skill). The link reader accepts both, because links.json and
# the entity payload resolve the linked issue either way
LINK_KEYWORD = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd]?)?|resolve[sd]?|refs?)\s+#(\d+)", re.IGNORECASE
)

# the Refs keyword alone (issue #525): the wake target of a released worker
# or nudge branch is the issue that a Refs keyword names, never the issue of
# a closing keyword. A closing keyword names the work of the same branch,
# while Refs names the next stage of a composition flow
REFS_KEYWORD = re.compile(r"\brefs?\s+#(\d+)", re.IGNORECASE)

# the readiness gate (issue #356, L2): a worker leg starts only on an issue
# whose brief answers each ambiguity class of the readiness protocol of the
# factory skill, or marks the class not applicable with its answerer named.
# The answers live in the body of the issue, one plain line per class:
#     Readiness A: <answer>
#     Readiness C: not applicable by <login>
# A not-applicable that names no answerer counts as unanswered, because the
# record must hold who dismissed the class (issue #356, L12)
# Every whitespace run of the pattern stops at the line end (issue #409), so
# a match never reaches into the line below: an empty Readiness line holds
# no match, and it counts as its own unanswered class
READINESS_LINE = re.compile(
    r"^[^\S\n]*readiness[^\S\n]+([a-f])[^\S\n]*:[^\S\n]*(\S.*?)[^\S\n]*$",
    re.IGNORECASE | re.MULTILINE,
)
# A whole answer of the word seeded counts as no answer (issue #566): the
# word names the seeded empty line of the protocol, so the gate reads the
# form of that one word and no other content of an answer
SEEDED_ANSWER = re.compile(r"^seeded$", re.IGNORECASE)
# An answer that starts with the words no answer counts as no answer
# (issue #884): the Readiness C line of issue 883 read "no answer yet: the
# owner has not ruled", that prose states its own lack, and the gate counted
# it as an answer, so a worker leg started on an issue whose brief held an
# open class. The rule reads the start of the answer and no other place of
# it, so prose that holds the words in another place keeps the class
# answered
NO_ANSWER = re.compile(r"^no[\s-]+answer\b", re.IGNORECASE)
NOT_APPLICABLE = re.compile(r"^not[\s-]+applicable\b", re.IGNORECASE)
ANSWERER = re.compile(r"\bby\s+(\S+)", re.IGNORECASE)
READINESS_CLASSES = {
    "a": "reference and product",
    "b": "oracle",
    "c": "basis",
    "d": "materials",
    "e": "build rules",
    "f": "loop contract",
}


def linked_issue(body: str):
    """Return the issue number that a link keyword names, or None. A link
    keyword is a closing keyword or the Refs keyword of a composition flow
    (issue #356, L7): the number feeds links.json and the entity payload
    either way, and the forge closes the issue only on a closing keyword.
    """
    if not body:
        return None
    match = LINK_KEYWORD.search(body)
    return int(match.group(1)) if match else None


def is_wake_command(body: str) -> bool:
    """True when the first word of the body is the wake command (issue #525).
    The word rides the final comment of a leg, the comment that releases the
    in-flight entries of its entity, and the prose of the comment may sit on
    the same line or on later lines, the same grammar as the loop command.
    A word that only starts with it, for example /wakeup, is prose, and no
    wake fires.
    """
    words = body.split()
    return bool(words) and words[0].lower() == WAKE_COMMAND.lower()


def is_research_record(body: str) -> bool:
    """True when the first word of the body is the research mark (issue 631,
    stage 2). The research leg begins its record comment with the word, and
    the adversarial review begins its verdict the same way, so the marked
    comment names the class of the entry it frees: the research branches of
    the entity alone. The prose of the record may sit on the same line or
    on later lines, the same grammar as the commands. A word that only
    starts with it, for example /researching, is prose.
    """
    words = body.split()
    return bool(words) and words[0].lower() == RESEARCH_MARK.lower()


def is_verdict_comment(body: str) -> bool:
    """True when one line of the body is a verdict word alone (issue 662):
    APPROVED or CHANGES on a line of its own, whatever its case, the
    closing word of the verdict comment that the reviewer role of the
    factory skill rules. The findings sit above the word, so a word that
    shares its line with other text is prose and names no verdict. The
    wake command in front of a CHANGES verdict sits above the word too:
    the word still closes the body.
    """
    return any(
        line.strip().lower() in VERDICT_WORDS for line in (body or "").splitlines()
    )


def is_stall_report(body: str) -> bool:
    """True when the body is the stall report of the dispatcher (issue
    #665), the comment that the release of a stalled leg posts on its
    entity. The report rides the login of the agent, so the self-trigger
    rule must skip it: the report names the block of the predecessor, and
    the same pass spawns the replacement leg of the entity, whose entry a
    release would stop together with its session.
    """
    return body.startswith(STALL_MARK)


def is_stopfail_report(body: str) -> bool:
    """True when the body is a stop-failure report of the dispatcher (issue
    #696): the mark that the release of a leg session posts on its entity
    when the stop of the session fails, or the exception that a comment of
    the agent login names when it releases in-flight entries of the same
    entity under such a record. Both name a session that the dispatcher
    released and could not stop, so the self-trigger rule must skip them: a
    release on either report would stop the successor leg of that session
    together with its session.
    """
    return body.startswith(STOPFAIL_MARK)


def is_dead_report(body: str) -> bool:
    """True when the body is the dead report of the dispatcher (issue 831):
    the comment that the dead-session walk of the sweep posts on the entity
    of a windowed leg whose session ended with no final comment. The report
    rides the login of the agent, so the self-trigger rule must skip it: the
    report names a leg that the dispatcher released, and a release on the
    report would stop the successor leg of the entity together with its
    session.
    """
    return body.startswith(DEAD_MARK)


def is_dispatcher_note(body: str) -> bool:
    """True when the body is a report of the dispatcher itself, so no comment
    of the agent login declares the end of a leg on it: the stall report of
    issue #665, the stop-failure report of issue #696, and the dead report
    of issue #831.
    """
    return is_stall_report(body) or is_stopfail_report(body) or is_dead_report(body)


def refs_issue(body: str):
    """Return the issue number that a Refs keyword names, or None. The wake
    of a released worker or nudge branch reads the Refs keyword of the open
    pull request of its branch (issue #525), never a closing keyword.
    """
    if not body:
        return None
    match = REFS_KEYWORD.search(body)
    return int(match.group(1)) if match else None


def enqueue(
    delivery: str,
    kind: str,
    entity: int,
    branch: str,
    issue,
    reason: str,
    head: str = "",
    cause: str = "",
    windowed: bool = False,
) -> bool:
    """Write one event file, named after the delivery ID. The file is the
    delivery record: while it sits in events/, processed/, or failed/, the
    same delivery is skipped. A delivery for a branch that already has a
    pending event is recorded as superseded and spawns nothing: one pending
    event per branch is enough, because a leg reads its entity fresh. The
    record names the pending delivery in its superseded_by field, and the
    log names both deliveries (issue #665). The cause is the opening
    sentence of the prompt of a nudge leg: it says what started the leg.
    The windowed flag (issue #470) passes to the spawn: the leg waits at
    its permission prompts, and the owner answers them.
    """
    name = re.sub(r"[^A-Za-z0-9._-]", "_", delivery)
    state_path("events").mkdir(parents=True, exist_ok=True)
    for done in ("events", "processed", "failed"):
        if state_path(done, name + ".json").exists():
            log.info("delivery %s already known (%s), skip", delivery, done)
            return False
    event: EventRecord = {
        "branch": branch,
        "cause": cause,
        "delivery": delivery,
        "entity": entity,
        "head_branch": head,
        "issue": issue,
        "kind": kind,
        "reason": reason,
        "received": int(time.time()),
        "windowed": windowed,
    }
    with state_lock:
        for pending_path in state_path("events").glob("*.json"):
            pending: EventRecord = load_json(pending_path, {})
            if pending.get("branch") != branch:
                continue
            # the supersede trace (issue #665): the record names the pending
            # delivery that superseded it, and the log names both deliveries,
            # so the trace shows outside the state directory. When the branch
            # holds an in-flight entry, the delivery joins the list that the
            # entry carries, so the release of a stalled leg names the
            # deliveries that arrived while the block held
            event["superseded"] = True
            event["superseded_by"] = str(pending.get("delivery") or pending_path.stem)
            state = inflight()
            held = state.get(branch)
            if isinstance(held, dict):
                dropped = held.get("superseded_deliveries")
                held["superseded_deliveries"] = (
                    dropped if isinstance(dropped, list) else []
                ) + [delivery]
                state[branch] = held
                store_json(state_path("inflight.json"), state)
            store_json(state_path("processed", name + ".json"), event)
            log.info(
                "delivery %s for branch %s is superseded: the pending delivery %s keeps the spool",
                delivery,
                branch,
                event["superseded_by"],
            )
            return False
        store_json(state_path("events", name + ".json"), event)
    log.info("queued %s leg for entity %s branch %s (%s)", kind, entity, branch, reason)
    return True


def run_named_ref(run: dict):
    """The pull request number and the branch name that a workflow run
    delivery names in run.prettyref, as (number, branch). The field holds
    #<number> for a run of a pull request and the short branch name for a
    run of a branch (the PrettyRef rule of the forge family source, and
    the recorded delivery of issue #228 shows the field of this forge). A
    payload that holds no field, or a malformed reference, names nothing,
    and its delivery falls back to the sha scan.
    """
    ref = str(run.get("prettyref") or "")
    if not ref.startswith("#"):
        return None, ref
    number = as_int(ref[1:])
    return (number, "") if number is not None else (None, "")


def handle_agent_comment(number, comment: str, delivery: str) -> None:
    """Route one comment of the agent login. The self-trigger rule narrows
    here (issue #525): every comment of the agent login still starts
    nothing, but the one comment that releases the in-flight entries of
    its entity is the final comment of a leg, and its first word may be
    the wake command. The stall report of a stalled leg rides the same
    login (issue #665): it names the block of the predecessor, and the
    same pass spawns the replacement leg of the entity, so the report
    releases nothing. A stop-failure report releases nothing for the same
    cause (issue #696): it names a session that a release could not stop,
    and the successor leg of that session may hold the slot when the
    delivery arrives. The dead report of the dead-session walk releases
    nothing for the same cause (issue 831): it names a windowed leg that
    the dispatcher released, and a release on the report would stop the
    successor leg of the entity together with its session.
    """
    if number is None or is_dispatcher_note(comment):
        return
    if is_research_record(comment):
        # the research mark (issue 631, stage 2): the comment is the record
        # of a research leg or the verdict of its adversarial review, and it
        # frees the research entries of the entity alone, so a parallel
        # worker leg of the same issue keeps its slot and its session
        research_record_comment(number, delivery)
        return
    freed = release_entity(number, comment, delivery)
    if freed and is_wake_command(comment):
        wake_released(number, freed, delivery)


def handle_pull_comment(number: int, comment: str, issue: dict, delivery: str) -> None:
    """Route one comment of a person on a pull request. A comment holds no
    command (issue 1042, landing 2): the words of a comment route nothing,
    and the start of a person sits on the labels of the issue of the branch.
    A plain comment is prose and starts nothing, unless the pull request
    holds the needs-owner label: the loop stopped that thread, and the
    prose of a person continues it (issue #525).
    """
    head = pr_head(number)
    if not head.startswith(AI_PREFIX):
        return
    if NEEDS_OWNER_LABEL in label_names(issue.get("labels")):
        cause = (
            f"A person answered on pull request {number}, which a bound of the "
            "loop had stopped. Address the cause that the bound comment named."
        )
        enqueue(
            delivery,
            "nudge",
            number,
            head,
            None,
            "plain comment on a needs-owner pull request",
            head,
            cause,
        )


def handle_issue_comment(number: int, comment: str, issue: dict, delivery: str) -> None:
    """Route one comment of a person on an issue. A comment holds no command
    (issue 1042, landing 2): the words of a comment route nothing, and the
    start of a person sits on the label edges of the issue. Plain prose
    starts nothing unless a label names the thread that the prose continues.
    """
    labels = label_names(issue.get("labels"))
    if NEEDS_OWNER_LABEL in labels:
        # a stopped thread resumes through its own rule, whose comment
        # resets the wake bound: an issue that holds both marks routes
        # through the stop, not through the ask
        queue_held_issue(delivery, number)
        return
    if INPUT_LABEL in labels:
        # the ask status names a wait for a human answer, and the prose of
        # a person is that answer (issue 631, machine decision 36)
        queue_answered_issue(delivery, number)


def handle_comment_delivery(payload: dict, sender: str, delivery: str) -> None:
    """Route one comment delivery by its author: the agent login holds the
    record voice of the loop, and a person continues the thread. The words
    of a comment name no command (issue 1042, landing 2), so the comment of
    a closed entity needs no feedback: the drop of the closed entity stays,
    no rule of the loop starts a leg there, and the person who wants work
    reads the label state of the entity.
    """
    issue = payload.get("issue") or {}
    number = as_int(issue.get("number"))
    comment = (payload.get("comment") or {}).get("body") or ""
    if sender == AGENT_LOGIN:
        handle_agent_comment(number, comment, delivery)
        return
    if number is None:
        return
    if issue.get("state") != "open":
        return
    # a human comment on an entity is the human act that resets every
    # wake bound of a pair which names the entity (issue #525). The
    # delivery carries the label state of the entity, so the reset
    # writes no label removal when the entity holds none (issue #582)
    wake_reset(number, NEEDS_OWNER_LABEL in label_names(issue.get("labels")))
    if issue.get("pull_request") is not None:
        handle_pull_comment(number, comment, issue, delivery)
        return
    handle_issue_comment(number, comment, issue, delivery)


def handle_label_delivery(
    payload: dict, issue_payload: dict, sender: str, delivery: str
) -> None:
    """Route one label delivery of the forge family (issue 631):
    api.IssuePayload with the action words of the label changes, the issue
    object carrying the label state after the change, and the sender naming
    the author. The rule keys on the payload shape, not the event header,
    because no delivery of this forge was readable while the rule was
    written, the pattern of machine decision 17. A payload whose issue
    object carries a pull request routes nothing, and a closed entity
    answers one feedback comment on a start edge of a person (issue 1002).
    The other actions of the issues event match no shape here and route
    nothing.
    """
    number = as_int(issue_payload.get("number"))
    if number is None:
        return
    if issue_payload.get("pull_request") is not None:
        # a label change of a pull request routes nothing: the start labels
        # of a person sit on the issue of the branch, because the branch of
        # a pull request derives from no pull request number. The drop keeps
        # the state record out of a shape that no rule of the loop reads
        return
    labels_now = label_names(issue_payload.get("labels"))
    edges, ask_cleared = label_diff(number, labels_now, trusted=True)
    if issue_payload.get("state") != "open":
        # the closed-entity drop keeps its feedback (issue 1002, the label
        # shape): a person who sets a start label on a closed entity gets
        # one comment that names the closed state, so the person learns why
        # no leg started. The diff ran first, so the state record of the
        # closed entity sits, and the prune of the poll removes it
        if sender != AGENT_LOGIN and edges:
            report_closed_start(number, edges[0])
        return
    if sender == AGENT_LOGIN:
        # the self-trigger rule (issue 631): a label change of the agent
        # login starts no leg, because the human-only names of the key
        # deny the agent every edge label. The state record above covers
        # the diff of the poll path either way. One class of agent
        # authorship is ruled (stage 2): the cleared ask status, the
        # write of the refinement continuation whose report names the
        # brief final, starts the ruled chain inside the breed bound.
        # The edges stay inert also here, so the ready label that the
        # dispatcher itself writes as part of the chain routes nothing
        # when its own delivery arrives
        if ask_cleared and not edges:
            final_refinement(delivery, number)
        return
    route_label_edges(
        delivery,
        number,
        edges,
        NEEDS_OWNER_LABEL in labels_now,
        labels_now,
    )


def report_closed_start(number: int, label: str) -> None:
    """Report one start label of a person on a closed entity (issue 1002,
    the label shape of issue 1042, landing 2). The router drops the label
    delivery of a closed entity, so the person who set a start label learned
    no cause on the entity. One comment names the closed state, and no leg
    starts.
    """
    body = (
        f"dispatcher: a person set the label {label} on entity {number}, but "
        "the entity is closed, and no rule of the loop starts a leg on a "
        "closed entity. No leg started. The start labels belong on the open "
        f"issue of the work: {label} on an open issue starts its leg, and the "
        "issue of an open pull request continues the work of that pull "
        "request."
    )
    log.error("start label on a closed entity: %s", body)
    post_comment(number, body)


def handle_pull_delivery(payload: dict, sender: str, delivery: str) -> None:
    """Route one pull request delivery of an ai/ head: the closed action
    releases the legs of the pull request, and the opened and synchronized
    actions queue the reviewer. The closed action of a merged pull request
    also runs the merge edge of the campaign store: the merge re-evaluates
    the dependents of the issue that the body names and queues each one that
    holds no other open blocker (issue 1006, stage 2). The sender names no
    rule here, and the uniform signature of the dispatch table carries it
    anyway.
    """
    number = as_int(payload.get("number"))
    pull = payload.get("pull_request") or {}
    head = ref_name(pull.get("head"))
    if number is None or not head.startswith(AI_PREFIX):
        return
    if payload.get("action") == "closed":
        release_inflight(head)
        release_inflight(REVIEWER_BRANCH.format(n=number))
        gate_green(number)
        # the closed pull request is the human act that ends the wake
        # bounds of every pair which names it (issue #525). The closure
        # reads the label state of the pull request, because this
        # receiver reads no label field of a pull_request delivery, and
        # the reset writes the removal only when it holds the label
        # (issue #582)
        wake_reset(number, NEEDS_OWNER_LABEL in pull_labels(number))
        # a merged pull request is the completion edge of the campaign
        # (issue 1006, stage 2): the record of the merge closes every
        # after-merge edge and stacked-on edge of the issue that the body
        # names, and the walk queues the freed dependents through the
        # gated path
        merged_pull(number, head, pull)
        return
    if payload.get("action") not in ("opened", "synchronized"):
        return
    link = linked_issue(pull.get("body") or "")
    record_link(number, link)
    enqueue(
        delivery,
        "reviewer",
        number,
        REVIEWER_BRANCH.format(n=number),
        link,
        "pull request " + str(payload.get("action")),
        head,
    )


def handle_status_delivery(payload: dict, sender: str, delivery: str) -> None:
    """Route one status delivery of the forge family: state and sha. The
    sender names no rule here, and the uniform signature of the dispatch
    table carries it anyway.
    """
    gate_delivery(
        str(payload.get("state") or "").lower(),
        str(payload.get("sha") or ""),
        delivery,
    )


def handle_run_delivery(payload: dict, run: dict, delivery: str) -> None:
    """Route one workflow run delivery of this forge, which offers no status
    event on its webhook page (Forgejo 17): run.status holds the conclusion
    and run.commit_sha holds the head commit. The rule keys on the payload
    shape, not on the event header, because the recorded delivery of issue
    #228 holds the body only. The run object also names its pull request or
    its branch, so the gate mapping resolves from the payload itself (issue
    #583).
    """
    number, branch = run_named_ref(run)
    gate_delivery(
        str(run.get("status") or "").lower(),
        str(run.get("commit_sha") or ""),
        delivery,
        number,
        branch,
    )


# the dispatch table of the receiver: one named handler per delivery kind
# that the event header names. The label rule and the workflow run rule
# key on the payload shape, so they sit beside the table in the router,
# not in it
DELIVERY_HANDLERS = {
    "issue_comment": handle_comment_delivery,
    "pull_request": handle_pull_delivery,
    "status": handle_status_delivery,
}


def handle_payload(event_type: str, payload: dict, delivery: str) -> None:
    """Turn one forge event into zero or one queued event. The three
    header-named kinds route through the dispatch table, and the two
    shape-keyed rules follow it. The self-trigger rule lives in the
    comment handlers: a comment of the agent login never spawns a leg,
    but it releases the in-flight entries of its entity, because the
    prompts make the final comment the declared end of a leg.
    """
    # the workflow run delivery carries its repository inside the run
    # object, and nothing at the top level besides the action word (the
    # recorded delivery of issue #228)
    payload_run = payload.get("run")
    run = payload_run if isinstance(payload_run, dict) else {}
    repository = payload.get("repository") or run.get("repository") or {}
    if repository.get("full_name") != REPO:
        log.info("event of repository %s, ignore", repository.get("full_name"))
        return
    sender = ((payload.get("sender") or {}).get("login") or "").lower()
    handler = DELIVERY_HANDLERS.get(event_type)
    if handler is not None:
        handler(payload, sender, delivery)
        return
    issue_payload = payload.get("issue")
    action = str(payload.get("action") or "")
    if action in ("label_updated", "label_cleared") and isinstance(issue_payload, dict):
        handle_label_delivery(payload, issue_payload, sender, delivery)
        return
    if payload.get("action") == RUN_COMPLETED and run:
        handle_run_delivery(payload, run, delivery)


def pr_head(number: int) -> str:
    """Read the head branch of a pull request with tea. Used only for a
    human comment on a pull request, where the payload carries no head.
    """
    try:
        out = subprocess.run(
            [TEA, "pulls", str(number), "--output", "json", "--repo", REPO],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        ).stdout
        return ref_name(json.loads(out).get("head"))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not read pull request %s: %s", number, err)
        return ""


def pull_head_sha(number: int) -> str:
    """Read the head commit of a pull request with tea. The list view of the
    pull requests carries no head sha, so this one read per pull request is
    the only way to map a commit status to its pull request.
    """
    try:
        out = subprocess.run(
            [TEA, "pulls", str(number), "--output", "json", "--repo", REPO],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        ).stdout
        return str(json.loads(out).get("headSha") or "")
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not read pull request %s: %s", number, err)
        return ""


def open_pulls() -> list:
    """The open pull requests of the repository, as (number, head) pairs."""
    try:
        out = subprocess.run(
            [
                TEA,
                "pulls",
                "list",
                "--state",
                "open",
                "--fields",
                "index,head",
                "--output",
                "json",
                "--repo",
                REPO,
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        ).stdout
        pairs = []
        for pull in json.loads(out):
            number = as_int(pull.get("index"))
            head = ref_name(pull.get("head"))
            if number is not None:
                pairs.append((number, head))
        return pairs
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not list the open pull requests: %s", err)
        return []


def open_ai_pull_by_sha(sha: str):
    """The open ai/ pull request whose head commit is sha, as (number, head),
    or (None, ""). Statuses of other branches, of main, and of an older
    commit of a branch match nothing here. This scan is the fallback of the
    gate mapping (issue #583): it pays one head-sha read per open ai/ pull
    request, because the list view of the pull requests carries no sha, so
    a delivery that names its pull request or its branch resolves through
    open_ai_pull_by_ref instead.
    """
    for number, head in open_pulls():
        if not head.startswith(AI_PREFIX):
            continue
        if pull_head_sha(number) == sha:
            return number, head
    return None, ""


def open_ai_pull_by_ref(number, branch: str):
    """The open ai/ pull request that a gate delivery names, as (number,
    head), or (None, ""). A workflow run delivery names its pull request or
    its branch (issue #583), so the mapping resolves through the listing of
    the open pull requests alone: one tea call, whatever the count of open
    ai/ pull requests is, and no per-pull head-sha read. A named pull
    request or branch that no open ai/ pull request holds matches nothing
    here, so the daily run of main concludes from the listing alone.
    """
    if number is None and not branch:
        return None, ""
    for found, head in open_pulls():
        if not head.startswith(AI_PREFIX):
            continue
        if (number is not None and found == number) or (branch and head == branch):
            return found, head
    return None, ""


def open_ai_pull_on_branch(branch: str):
    """The open pull request whose head branch is branch, as (number, head),
    or (None, "").
    """
    for number, head in open_pulls():
        if head == branch:
            return number, head
    return None, ""


def pull_labels(number: int) -> list:
    """The label names of a pull request, or the empty list. The needs-owner
    continuation of the poll path needs them (issue #525): the webhook
    payload carries the labels of the issue object, and the poll reads them
    from the pull request before the reset of the same comment removes the
    label.
    """
    try:
        pull = tea_read("pulls", str(number))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not read pull request %s for its labels: %s", number, err)
        return []
    return label_names(pull.get("labels") if isinstance(pull, dict) else None)


def issue_body(number: int):
    """The body of an issue, read with tea, or None when the read fails. The
    readiness gate needs the body before a worker leg starts. A failed read
    fails open, like every tea read of the receiver: the gate then runs on
    the next trigger, and a payload fetch that fails too sends the leg to
    read the issue itself.
    """
    try:
        issue = tea_read("issues", str(number))
        return str((issue if isinstance(issue, dict) else {}).get("body") or "")
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not read issue %s for the readiness gate: %s", number, err)
        return None


def readiness_report(body: str) -> tuple[list[str], list[str]]:
    """The unanswered classes of a brief, as (missing, anonymous). A class
    counts as answered when one line of the body names it with a non-empty
    answer. A whole answer of the word seeded counts as no answer, because
    the word names the seeded empty line of the protocol (issue #566). An
    answer that starts with the words no answer counts as no answer,
    because the prose states its own lack (issue #884). The first answered
    line of a class counts. An empty Readiness line holds no match, so it
    counts as its own unanswered class, and it captures no text of the line
    below it (issue #409). A not-applicable that names no answerer counts
    as anonymous, because the record must hold who dismissed the class
    (issue #356, L12).
    """
    answered = {}
    for letter, value in READINESS_LINE.findall(body or ""):
        if SEEDED_ANSWER.match(value) or NO_ANSWER.match(value):
            continue
        answered.setdefault(letter.lower(), value)
    missing = []
    anonymous = []
    for letter in sorted(READINESS_CLASSES):
        value = answered.get(letter)
        if value is None:
            missing.append(letter)
        elif NOT_APPLICABLE.match(value) and not ANSWERER.search(value):
            anonymous.append(letter)
    return missing, anonymous


def post_comment(entity: int, body: str) -> None:
    """One comment on an entity, through the only write path of the
    dispatcher that talks to a thread. A failure logs and returns: the loop
    keeps running, and the next event carries the state again.
    """
    log.info("comment on entity %s: %s", entity, body[:200])
    try:
        subprocess.run(
            [TEA, "comments", "add", str(entity), body, "--repo", REPO],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.error("could not comment on entity %s: %s", entity, err)


def label_write(entity: int, flag: str, label: str) -> bool:
    """One label change on an entity (issue #525), through tea issues edit.
    A pull request shares the index space of the issues, so the verb serves
    both shapes. A failure logs and returns False: the label is a visibility
    mark, the comment beside it is the record, so a failed write never
    blocks the loop. A return of True means the write landed, and the
    ready write of stage 2 records the label state only on it, so a
    failed write leaves the diff of the poll free to read the change the
    moment a later write carries it.
    """
    try:
        result = subprocess.run(
            [TEA, "issues", "edit", str(entity), flag, label, "--repo", REPO],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("label change on entity %s failed: %s", entity, err)
        return False
    if result.returncode != 0:
        log.warning(
            "label change on entity %s answered %s: %s",
            entity,
            result.returncode,
            (result.stderr or "").strip()[:200],
        )
        return False
    return True


def label_create(label: str) -> bool:
    """Create one label on the forge (issue #977). The label set of the
    forge is state that a hand-run setup can miss, and a park write onto a
    missing label fails, so the park path creates the label before its
    retry. A create of a label that exists fails, and a create of a new
    label can fail like every forge write: the caller decides on its
    retry, never on this answer alone.
    """
    try:
        result = subprocess.run(
            [
                TEA,
                "labels",
                "create",
                "--name",
                label,
                "--color",
                LABEL_COLOR,
                "--repo",
                REPO,
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("label create of %s failed: %s", label, err)
        return False
    if result.returncode != 0:
        log.warning(
            "label create of %s answered %s: %s",
            label,
            result.returncode,
            (result.stderr or "").strip()[:200],
        )
        return False
    return True


def set_needs_owner(entity: int) -> None:
    """Write the needs-owner label, the park of a decision that only the
    owner takes. The write is checked (issue #977): the label set of the
    forge once missed the label, the write failed with no trace, and the
    prose route of the person then found no mark, so a thread showed a
    stop that the board could not carry. A failed write creates the label
    and tries the write once more. A second failure posts one trace
    comment on the entity, so the stop stays visible beside the escalation
    comment, which names the plain comment that continues a stopped thread.
    """
    if label_write(entity, "--add-labels", NEEDS_OWNER_LABEL):
        return
    label_create(NEEDS_OWNER_LABEL)
    if label_write(entity, "--add-labels", NEEDS_OWNER_LABEL):
        return
    body = (
        f"dispatcher: the mark {NEEDS_OWNER_LABEL} did not land on entity "
        f"{entity}: the label write of the forge failed twice. The thread "
        "stays stopped. To start the next leg of this thread, write a plain "
        "comment on this entity: the needs-owner mark names the thread that "
        "the prose of a person continues."
    )
    log.error("the needs-owner mark did not land on entity %s", entity)
    post_comment(entity, body)


def clear_needs_owner(entity: int) -> None:
    """Remove the needs-owner label, the answer of the owner that unparks the entity."""
    label_write(entity, "--remove-labels", NEEDS_OWNER_LABEL)


def set_input_label(entity: int) -> None:
    """Set the ask status of a park (issue 631, machine decision 35): the
    board names the wait for a human answer while the ready status is gone.
    A failed write logs and returns: the park comment beside it is the
    record.
    """
    label_write(entity, "--add-labels", INPUT_LABEL)


def park_readiness(number: int, missing: list[str], anonymous: list[str]) -> None:
    """Park an issue whose brief is not ready (issue #356, L2, decision D10
    of issue #350): one comment on the issue names each unanswered class,
    asks one question, and names the blocked step. The comment also states
    the situation in plain words for an owner who has read no session
    (issue 1038). No leg starts. The park sets the ask status, so the board
    names the wait for a human answer while the ready status is gone. The
    comment is the answer of the loop, and the body of the issue stays the
    record of the answers: the gate writes no state of its own beyond that
    label, which records no answer (decision D13).
    """
    findings = [
        f"{letter.upper()} ({READINESS_CLASSES[letter]}): no Readiness answer in the body of this issue"
        for letter in missing
    ] + [
        f"{letter.upper()} ({READINESS_CLASSES[letter]}): the not-applicable names no answerer"
        for letter in anonymous
    ]
    plain_words = (
        "The situation in plain words: this issue asks the factory loop to do the work of one "
        "change. The loop writes that change in one worker leg, an agent session on the "
        f"branch ai/issue-{number} of this repository. One Readiness answer is one line of the "
        "body of this issue, for example Readiness A: the reference is main. One class "
        "names one boundary of the work: A the reference and the product, B the oracle, "
        "C the basis, D the materials, E the build rules, F the loop contract. "
        "A not-applicable line is a Readiness answer that dismisses its class, and it "
        "names the person who dismissed it. "
        "The readiness gate reads the Readiness answers before a worker leg starts. It parked "
        "this issue because the classes named above hold no accepted answer."
    )
    body = (
        f"dispatcher: the worker leg on branch ai/issue-{number} did not start, because this issue is "
        f"parked: its brief is not ready. The readiness gate found these classes unanswered: "
        + "; ".join(findings)
        + ". "
        + plain_words
        + " Question: give each class named above one answer, or one not-applicable line that names "
        "who answered it. Write each answer as one line in the body of this issue: the word Readiness, "
        "the class letter, a colon, and the answer. The blocked step: the worker leg on this issue "
        "starts when every class A to F holds an answer or a named not-applicable. The park set the "
        f"ask status {INPUT_LABEL}: a plain answer of a person on this issue starts the refinement "
        "continuation, which folds the answers into the body of this issue. A re-set of "
        f"{READY_LABEL} or a new /loop comment on this issue requeues the leg through the gate."
    )
    log.error("issue %s parked, unanswered classes: %s", number, " ".join(findings))
    post_comment(number, body)
    set_input_label(number)


def readiness_gate(number: int) -> bool:
    """Verify the readiness of an issue before its worker event is queued
    (issue #356, L2, D10). True starts the leg. False parks the issue, and
    the caller queues no event. A read that fails fails open: the leg
    starts, and the gate runs again on the next trigger.
    """
    body = issue_body(number)
    if body is None:
        return True
    missing, anonymous = readiness_report(body)
    if not missing and not anonymous:
        return True
    park_readiness(number, missing, anonymous)
    return False


def queue_gated_issue(
    delivery: str, number: int, windowed: bool = False, started: str = ""
) -> None:
    """Queue the leg for one start on an issue, by the state of the branch
    (issue #110). The ready status edge of a person is the start (issue
    1042, landing 2), and the watched mode label of the issue rules the
    windowed variant: the leg of the start waits at its permission prompts,
    whatever its kind. started names the actor of the start for the cause of
    a nudge, because the dispatcher itself writes the ready status of a
    final refinement, and a cause that names a person there would read
    wrong on the thread.
    """
    started = started or f"A person set the ready status on issue {number}."

    def cause(issue_number: int, linked: int) -> str:
        return (
            f"{started} The branch of that issue already holds pull request {linked}."
        )

    queue_issue_leg(
        delivery,
        number,
        "ready status edge on the issue",
        cause,
        windowed,
    )


def queue_held_issue(delivery: str, number: int) -> None:
    """Queue the leg for one plain human comment on an issue that holds the
    needs-owner label (issue #525). The loop stopped the thread, the label
    marks the stop, and the prose of a person continues it: the human
    surface stays a conversation where the loop waits for one. The wake
    reset of the same comment clears the bound and removes the label
    before this queue runs.
    """

    def cause(issue_number: int, linked: int) -> str:
        return (
            f"A person answered on issue {issue_number}, which a bound of the loop "
            f"had stopped, and the branch of that issue already holds pull request "
            f"{linked}."
        )

    queue_issue_leg(delivery, number, "plain comment on a needs-owner issue", cause)


def queue_issue_leg(
    delivery: str,
    number: int,
    reason: str,
    nudge_cause,
    windowed: bool = False,
) -> bool:
    """Queue the leg for one start on an issue, by the state of the branch
    (issue #110). The worker leg serves a branch that holds no open pull
    request: the worker prompt tells the leg to open one, and the readiness
    gate runs first, so an issue whose brief answers no class is parked and
    queues nothing. The campaign gate runs behind the readiness gate, before
    the worker event is queued (issue 1006, stage 2): a node of the campaign
    store that holds open blockers parks with one comment that names them,
    on the webhook path and the poll path alike, and no spawn happens. The
    campaign gate holds watched starts too, while the readiness gate skips
    them: a person watches the session of a watched start, but the campaign
    holds reviewed intent, and the re-plan of the campaign is the cure of a
    wrong order. A windowed start (issue #851) runs no readiness gate: a
    person watches the session of the leg, so its prompt asks each
    unanswered class in the session, and the start queues whatever the
    Readiness lines hold.
    The nudge leg continues the open pull request of the
    branch, because the forge refuses a second pull request on one branch.
    nudge_cause builds the opening sentence of the nudge prompt from the
    issue number and the pull request number. Returns True when a leg was
    queued, and False when the start parked the issue or superseded.
    """
    branch = WORKER_BRANCH.format(n=number)
    linked, head = open_ai_pull_on_branch(branch)
    if linked is None:
        if not windowed and not readiness_gate(number):
            return False
        if not campaign_gate(number):
            return False
        return enqueue(
            delivery,
            "worker",
            number,
            branch,
            None,
            reason,
            windowed=windowed,
        )
    return enqueue(
        delivery,
        "nudge",
        linked,
        branch,
        None,
        reason,
        head,
        nudge_cause(number, linked),
        windowed,
    )


def label_diff(
    number: int, labels_now: list[str], trusted: bool = False
) -> tuple[list[str], bool]:
    """Derive the status edges and the ask clear of one label state against
    the state that labels.json records for the issue (issue 631), and record
    the new state. An edge is a status label that the state carries now and
    the recorded state did not: a removal starts nothing, so only the two
    edge labels can come back here. The ask clear is the second answer: the
    ask status sat in the recorded state and the new state holds it no more,
    the clear that the refinement continuation writes when its report names
    the brief final (stage 2). The webhook path calls with trusted=True for
    a first sighting, because the forge fired the delivery for a change.
    The poll path calls with trusted=False, so its first sighting of an issue
    records the baseline and queues nothing, the same rule as the comments.
    The two paths share one state, so a delivery and a poll cannot both
    spend one edge or one clear. A label change of the agent login is
    recorded but starts no leg: the webhook path filters the sender, and the
    poll path needs no filter for the edges, because the human-only names of
    forge.humanLabels deny the agent every edge label.
    """
    with state_lock:
        state: LabelsState = load_json(state_path("labels.json"), {})
        entry: LabelRecord | None = state.get(str(number))
        previous = (
            [str(name) for name in entry.get("labels") or []]
            if isinstance(entry, dict)
            else ([] if trusted else list(labels_now))
        )
        edges = [
            label
            for label in (ROUGH_LABEL, READY_LABEL)
            if label in labels_now and label not in previous
        ]
        ask_cleared = INPUT_LABEL in previous and INPUT_LABEL not in labels_now
        state[str(number)] = {"labels": list(labels_now)}
        store_json(state_path("labels.json"), state)
    return edges, ask_cleared


def route_label_edges(
    delivery: str,
    number: int,
    edges: list[str],
    held: bool,
    labels_now: list[str] | None = None,
) -> None:
    """Queue the leg that each new status edge of a person names (issue 631).
    The rough status starts the refinement leg on any issue content, and no
    readiness check runs for that spawn. The ready status starts the gated
    path, whose gate parks an issue whose brief answers no class. The report
    label and the human-only confirmation label trigger nothing, so they name
    no edge here. The watched mode label of the issue rides the ready start
    as its windowed variant, and labels_now carries the label state of the
    delivery that holds the edge, so the mode read costs no forge call. The
    person-set change is the human
    act that resets the bounds of the entity (stage 2, the design default
    that the owner let stand): the wake bounds and the breed bound of every
    pair that names the issue clear beside the routing, the same reset that
    a human comment carries, and held names whether the entity holds the
    needs-owner mark, so the reset removes no label that no entity holds
    (issue #582).
    """
    wake_reset(number, held)
    windowed = WATCHED_LABEL in (labels_now or [])
    for label in edges:
        if label == ROUGH_LABEL:
            queue_refinement_issue(delivery, number)
        elif label == READY_LABEL:
            queue_gated_issue(delivery, number, windowed)


def queue_refinement_issue(delivery: str, number: int) -> None:
    """Queue the refinement leg for one rough-status edge of a person (issue
    631). The refinement leg works the brief of the issue on any content, so
    the readiness gate does not run for that spawn. The gate keeps its place
    before every plain worker start, whatever the label says. The spawn names
    the verified trunk like a worker spawn, and the tool applies a base to a
    new branch alone, so the state of the branch needs no read here.
    """
    enqueue(
        delivery,
        "refinement",
        number,
        WORKER_BRANCH.format(n=number),
        None,
        "rough status edge on the issue",
    )


def queue_answered_issue(delivery: str, number: int) -> None:
    """Queue the refinement continuation for one plain comment of a person on
    an issue that holds the ask status (issue 631, machine decision 36). The
    ask status names a wait for a human answer, and the prose of the person is
    that answer: the continuation folds it into the brief, then either asks
    the next question or reports the brief final and clears the ask status.
    The spawn takes the branch of the refinement leg whatever the branch
    holds, because the continuation writes no code and opens no pull request,
    the same rule as the rough edge (machine decision 5).
    """
    cause = (
        f"A person answered on issue {number}, which holds the ask status. "
        "Fold the answers of the thread into the brief of the issue, then ask "
        "the next question or report the brief final."
    )
    enqueue(
        delivery,
        "refinement",
        number,
        WORKER_BRANCH.format(n=number),
        None,
        "plain comment on an ask-status issue",
        cause=cause,
    )


def final_refinement(delivery: str, number: int) -> None:
    """The ruled agent transition of the cleared ask status (issue 631,
    stage 2). The refinement continuation cleared the ask status, and its
    report names the brief final: the human-approved action list rules what
    follows, all inside the breed bound. The dispatcher writes the ready
    status itself, the label write that the hook denies to every leg, so
    the board names the next stage with no human act. The research leg
    starts on the research branch of the issue, beside the worker branch,
    and the ready path runs, whose readiness gate parks an issue whose
    brief answers no class, whatever the continuation reported. The count
    records the fired transition once: one clean chain of an issue spends
    one count here and one on the review of its research record, so the
    default bound of two admits exactly one chain per human act.
    """
    if not breed_allowed(number):
        return
    advance_ready(number)
    queue_research_issue(delivery, number)
    queue_gated_issue(
        delivery,
        number,
        watched_recorded(number),
        f"The cleared ask status of a final refinement on issue {number} "
        "advanced the board to the ready status.",
    )
    breed_count(number)


def watched_recorded(number: int) -> bool:
    """True when the recorded label state of one issue holds the watched mode
    (issue 1042, landing 2). The ruled chain of a final refinement writes the
    ready status itself, and the chain runs from the label delivery of the
    ask clear, whose state the diff records before the chain fires: the
    record is the one read that names the mode of the issue at the moment of
    the chained start, and it costs no forge call. An issue that the record
    never names answers False, the answer of an empty record.
    """
    with state_lock:
        state: LabelsState = load_json(state_path("labels.json"), {})
        entry: LabelRecord | None = state.get(str(number))
        labels = (
            [str(name) for name in entry.get("labels") or []]
            if isinstance(entry, dict)
            else []
        )
    return WATCHED_LABEL in labels


def advance_ready(number: int) -> None:
    """Write the ready status of a final refinement (issue 631, stage 2).
    The owner ruled the dispatcher writes the label itself, so the
    human-only name stays in forge.humanLabels and every leg keeps its
    denial. The write goes through the tea login of the dispatcher, which
    no hook governs: the hook binds the sessions of agents, and the
    dispatcher is the loop service. The record of the label state follows
    the write that landed, so the diff of the poll path reads no new edge
    in it: the poll cannot see the author of a change, and without the
    record it would route the write of the dispatcher as the person-set
    ready edge. A failed write logs and skips the record: the transition
    still queues its legs, the board alone names no stage, and the next
    poll reads the state that the forge holds.
    """
    if not label_write(number, "--add-labels", READY_LABEL):
        return
    with state_lock:
        state: LabelsState = load_json(state_path("labels.json"), {})
        entry: LabelRecord | None = state.get(str(number))
        labels = (
            [str(name) for name in entry.get("labels") or []]
            if isinstance(entry, dict)
            else []
        )
        labels = [name for name in labels if name != INPUT_LABEL]
        if READY_LABEL not in labels:
            labels.append(READY_LABEL)
        state[str(number)] = {"labels": labels}
        store_json(state_path("labels.json"), state)


def queue_research_issue(delivery: str, number: int) -> None:
    """Queue the research leg of one final refinement (issue 631, stage 2).
    The leg works the research branch of the issue, beside the worker
    branch of the same transition: the research record and the
    implementation run in parallel, because the owner ruled no hard gate
    sits before the worker. The spawn starts the branch at the verified
    trunk like a worker spawn, resumes no session, and runs never windowed:
    a chained start names no permission mode. The name of the event carries
    the suffix of the research, so the second leg of one transition owns
    its own delivery record beside the gated worker event.
    """
    cause = (
        f"The refinement of issue {number} reported its brief final, and this "
        "research leg started from it inside the bound. Outline the "
        "implementation and its feasibility of the refined brief as one record "
        "on the issue."
    )
    enqueue(
        delivery + "-research",
        "research",
        number,
        RESEARCH_BRANCH.format(n=number),
        None,
        "cleared ask status of a final refinement",
        cause=cause,
    )


def breedgate() -> BreedgateState:
    """The fired agent-chained transitions of the breed bound, one count per entity."""
    state: BreedgateState = load_json(state_path("breedgate.json"), {})
    return state


def breed_allowed(entity: int) -> bool:
    """True when the entity holds an unspent chained start (issue 631, stage
    2), the wake bound as the template: at most BREED_LIMIT fired
    transitions of the agent on one entity until a human act resets. A
    transition past the bound escalates once, with one comment that names
    the owner and one needs-owner label, and every later transition of the
    entity stays quiet.
    """
    with state_lock:
        state = breedgate()
        entry = state.get(str(entity)) or {}
        if int(entry.get("starts") or 0) < BREED_LIMIT:
            return True
        if entry.get("escalated"):
            return False
        entry["escalated"] = True
        state[str(entity)] = entry
        store_json(state_path("breedgate.json"), state)
        escalate = True
    if escalate:
        report_breed_bound(entity)
    return False


def breed_count(entity: int) -> None:
    """Record one fired transition of the entity (issue 631, stage 2). The
    count records the fired transition, not the legs it queues and not the
    spawns it reaches: one transition queues the research leg and the
    worker leg together, and a queued event that fails at spawn still spent
    the transition, the same honesty as the wake count.
    """
    with state_lock:
        state = breedgate()
        entry = state.get(str(entity)) or {}
        entry["starts"] = int(entry.get("starts") or 0) + 1
        state[str(entity)] = entry
        store_json(state_path("breedgate.json"), state)


def report_breed_bound(entity: int) -> None:
    """Report that the agent-chained starts of an entity passed the breed bound, and park it."""
    body = (
        f"dispatcher: the agent-chained starts of entity {entity} passed their "
        f"bound of {BREED_LIMIT} transitions without a human act, so no further "
        "leg starts on its own. jracon: this needs your decision. To start "
        "the next leg of this thread, write a plain comment on this entity: "
        "the needs-owner mark names the thread that the prose of a person "
        "continues."
    )
    log.error("agent-chained starts past the bound: %s", body)
    post_comment(entity, body)
    set_needs_owner(entity)


# the borrows of the sibling modules, bound after every definition above:
# the routers of the loop call each other in cycles, so a borrow at the top
# of the module body would read a partially initialized sibling
from campaigns import campaign_gate, merged_pull  # noqa: E402
from gates import gate_delivery, gate_green  # noqa: E402
from inflight import (  # noqa: E402
    DEAD_MARK,
    STALL_MARK,
    inflight,
    record_link,
    release_entity,
    release_inflight,
    research_record_comment,
)
from spawning import tea_read  # noqa: E402
from wake import (  # noqa: E402
    STOPFAIL_MARK,
    WAKE_COMMAND,
    wake_released,
    wake_reset,
)
