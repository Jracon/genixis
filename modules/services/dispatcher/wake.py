"""The wake label of a leg and its bound.

A leg ends its work with a label act (issue 1042, landing 2): it sets the
wake label on the entity of its own in-flight entry, the forge delivers
the change, and this module consumes the label — it routes the wake, it
records the consume, and it removes the label, in that order, so a repeat
after a crash finds no label and starts nothing. The module also holds
the bound of the wake per entity pair, the consume record that the poll
reads for its repair, and the reset that a human act carries. The routers
of the loop call each other in cycles, so the names this module borrows
from its siblings bind at the end of the module body, after every
definition, and every call resolves at call time.
"""

from __future__ import annotations

import os
import time

from common import as_int, load_json, log, state_lock, state_path, store_json
from records import WakeconsumedState, WakegateState, WakeLabelsState

# the wake label family (issue 1042, landing 2): the fixed name names a wake
# whose target derives from the entity that carries it — a reviewer verdict
# wakes the worker nudge of the same pull request, and a research record
# starts its adversarial review — and a name with a number names a wake whose
# target is that issue, the composition handoff that no body text carries any
# more. The hook of the leg sessions allows the write of either name only on
# the entity of the in-flight entry of the session, and the routing accepts
# a wake label only from the agent login. The label is a trigger, not a mode:
# the consume removes it after the delivery record sits, so the next set of
# the same name fires a fresh delivery. A name of the family that no
# repository label set carries fails its write, so a leg creates the label
# first, the same two-step shape as every label write of the loop
WAKE_LABEL = os.environ.get("DISPATCHER_WAKE_LABEL", "wake")
# the bound of the wake, the red-gate rule as the template (issue #525): at
# most this many agent wakes per entity pair, waker entity to woken entity,
# until a human act resets. A wake past the bound comments on the entity
# that carried the label, names the owner, sets the needs-owner label,
# and starts no leg. A human comment on either entity of the pair, or the
# closure of its pull request, clears the pair and removes the label. The
# count records a queued wake, not a spawned one
WAKE_LIMIT = int(os.environ.get("DISPATCHER_WAKE_LIMIT", "2"))


def wakegate() -> WakegateState:
    """The wake state, one spent count per entity pair."""
    state: WakegateState = load_json(state_path("wakegate.json"), {})
    return state


def consumed() -> WakeconsumedState:
    """The consume records of the wake labels whose removal failed, one per
    entity (issue 1042, landing 2).
    """
    state: WakeconsumedState = load_json(state_path("wake-consumed.json"), {})
    return state if isinstance(state, dict) else {}


def wake_family(label: str) -> bool:
    """True when one label name belongs to the wake family: the fixed name,
    or a name with an issue number behind a slash.
    """
    return label == WAKE_LABEL or label.startswith(WAKE_LABEL + "/")


def note_wake_labels(entity: int, labels: list[str]) -> list[str]:
    """Record the wake labels that one delivery shows on an entity, and return
    the labels that the record did not hold (issue 1082). The delivery carries
    the state after the change and not the label that changed, so the diff
    against wake-labels.json is the one read that names an added label. A
    delivery of an open entity calls this when its sender is not the
    dispatcher login, because that login answers no wake label.
    """
    wakes = [name for name in labels if wake_family(name)]
    with state_lock:
        state: WakeLabelsState = load_json(state_path("wake-labels.json"), {})
        previous = state.get(str(entity)) or []
        if wakes != previous:
            if wakes:
                state[str(entity)] = wakes
            else:
                state.pop(str(entity))
            store_json(state_path("wake-labels.json"), state)
    drop_consumed(entity, wakes)
    return [name for name in wakes if name not in previous]


def forget_wake_labels(entity: int, labels: list[str]) -> None:
    """Drop each recorded wake label that left its entity (issue 1082). The
    poll calls this, and it covers a removal whose delivery never arrived. A
    delivery of a closed entity and a delivery of the dispatcher login call it
    too. The function adds no label. In
    the poll, the delivery of an added label can still be on its way, and that
    delivery must find the label unrecorded.
    """
    drop_consumed(entity, labels)
    with state_lock:
        state: WakeLabelsState = load_json(state_path("wake-labels.json"), {})
        previous = state.get(str(entity)) or []
        kept = [name for name in previous if name in labels]
        if kept == previous:
            return
        if kept:
            state[str(entity)] = kept
        else:
            state.pop(str(entity))
        store_json(state_path("wake-labels.json"), state)


def drop_consumed(entity: int, labels: list[str]) -> None:
    """Drop the consume record of an entity when its label left the entity
    (issue 1082). A person can remove a label whose removal failed, and a
    record that stays would make the poll read the next wake of the same name
    as a repair, which routes nothing.
    """
    with state_lock:
        state = consumed()
        record = state.get(str(entity))
        if isinstance(record, dict) and record.get("label") not in labels:
            state.pop(str(entity))
            store_json(state_path("wake-consumed.json"), state)


def wake_target(label: str):
    """The issue number that one wake label of the family names, or None
    when the label is the fixed name whose target derives from its entity.
    A number that holds no digits names nothing, the answer of None for a
    malformed name, so a confused label wakes nothing.
    """
    if not label.startswith(WAKE_LABEL + "/"):
        return None
    return as_int(label[len(WAKE_LABEL) + 1 :])


def consume_wake(entity: int, label: str, delivery: str) -> None:
    """Route one wake label of the agent login (issue 1042, landing 2): free
    the entries of the class that the label names, start the leg that the
    wake rules, then record the consume and remove the label. The fixed name
    keys on the class of the freed entries: a live research entry makes the
    label the research end, which frees the research entries alone — the
    worker leg of the same issue keeps its slot — and starts the adversarial
    review inside the breed bound; a live reviewer entry makes the label a
    verdict, which frees that entry and wakes the worker nudge of the same
    pull request; a plain entry alone names no rule, and one comment reports
    the wake without a target. A name with a number is the composition
    handoff: it frees the plain entries of the entity and queues the gated
    leg of the issue that the number names, so no body text of any pull
    request feeds the routing. The eligibility rides a freed entry in every
    shape, the rule of the wake since issue #525: a label that frees no
    entry of its class starts nothing, so a stray label of a confused leg
    stays quiet. The release of the entries stops their sessions, the
    declared end of the legs that set the label.
    """
    target = wake_target(label)
    if target == entity:
        target = None
    if target is None:
        research = release_entity(entity, kinds=("research",))
        if research:
            research_review_start(entity, research, delivery)
        else:
            reviewers = release_entity(entity, kinds=("reviewer",))
            if reviewers:
                wake_verdict(entity, delivery)
            elif release_entity(entity, kinds=("plain",)):
                report_no_wake(
                    entity,
                    "the entity holds no research entry and no reviewer "
                    "entry, so no rule derives a target from the label",
                )
    elif release_entity(entity, kinds=("plain",)):
        wake_handoff(entity, target, delivery)
    else:
        report_no_wake(
            entity,
            f"the entity holds no plain entry of a worker or nudge leg, so "
            f"issue {target} queues nothing",
        )
    finish_consume(entity, label)


def finish_consume(entity: int, label: str) -> bool:
    """Record the consume of one wake label, remove the label from its
    entity, keep the record only while the removal failed, and return True
    when the removal landed (issue 1042,
    landing 2). The record between the two writes is the repair state of the
    poll: a crash of the receiver between the route and the removal leaves
    the label on the entity, the next poll reads the record beside it, and
    the level read repairs the removal that the crash skipped. A removal
    that lands drops the record at once. A delivery or a poll pass that shows
    the entity without the label drops it too (drop_consumed), so no stale
    record answers a later wake of the same entity.
    """
    with state_lock:
        state = consumed()
        state[str(entity)] = {"label": label, "since": int(time.time())}
        store_json(state_path("wake-consumed.json"), state)
    if not label_write(entity, "--remove-labels", label):
        return False
    with state_lock:
        state = consumed()
        record = state.get(str(entity))
        if isinstance(record, dict) and record.get("label") == label:
            state.pop(str(entity), None)
            store_json(state_path("wake-consumed.json"), state)
    return True


def poll_wake(number: int, labels: list[str]) -> None:
    """The level read of the poll over the wake labels of one entity (issue
    1042, landing 2). A wake label beside a consume record of the same name
    is the label of a consume whose removal failed, so the poll repairs the
    removal and routes nothing. A wake label with no record and no delivery
    is a wake whose webhook delivery never arrived, so the poll routes it
    under a stable event name that the delivery records dedupe. The poll
    reads no author of a label change, the standing deviation of its label
    path: a person-set wake label that both the webhook and the record
    missed routes here once, inside the wake bound, and the webhook removes
    every person-set wake label that it sees. The pass also drops each
    recorded wake label that left the entity.
    """
    forget_wake_labels(number, labels)
    for label in [name for name in labels if wake_family(name)]:
        record = consumed().get(str(number))
        if isinstance(record, dict) and record.get("label") == label:
            log.info(
                "the poll repairs the removal of the wake label %s of entity %s",
                label,
                number,
            )
            finish_consume(number, label)
            continue
        consume_wake(number, label, f"poll-wake-{number}-{label}")


def person_wake(entity: int, label: str) -> None:
    """Remove one wake label that a person set (issue 1042, landing 2). The
    wake label is the end act of a leg of the loop, and no start of a person
    rides it: the person surface holds the start labels and the prose of a
    stopped thread. One comment names the result of the removal, so the person
    who set the label learns why no leg started, the feedback shape of issue
    1002. The removal runs first, because the comment states its result (issue
    1082). A failed removal keeps its consume record, so the poll repairs the
    removal and routes nothing.
    """
    if finish_consume(entity, label):
        outcome = "The label was removed."
    else:
        outcome = (
            "The removal of the label failed, so the label stays on the "
            "entity. Remove it by hand: while it stays, a label change of "
            "this entity starts no leg."
        )
    body = (
        f"dispatcher: a person set the wake label {label} on entity {entity}. "
        "The wake label is the end act of a leg, no start of a person rides "
        f"it, and no leg started. {outcome} The start labels of "
        "a person sit on the issue of the work, and a plain comment "
        "continues a thread that the needs-owner mark stopped."
    )
    log.error("person-set wake label on entity %s: %s", entity, body)
    post_comment(entity, body)


def research_review_start(entity: int, freed: list, delivery: str) -> None:
    """Start the adversarial review of a research record whose leg set the
    wake label (issue 631, stage 2, the label shape of issue 1042, landing
    2). Each freed entry of the research kind starts one review inside the
    breed bound. A freed entry of the review kind chains nothing, so the
    verdict of a review ends its own thread and the person reads record and
    verdict as the last words.
    """
    for branch, entry in freed:
        if str(entry.get("kind") or "") != "research":
            continue
        if not breed_allowed(entity):
            return
        cause = (
            f"The research record of issue {entity} started this adversarial "
            "review. Attack each approach of the record comment of this issue: "
            "name what breaks it, what it costs, and what it misses, and post "
            "one verdict comment on this issue."
        )
        if enqueue(
            delivery + "-review",
            "research-review",
            entity,
            branch,
            None,
            "wake of a research record",
            cause=cause,
        ):
            breed_count(entity)


def wake_verdict(pr: int, delivery: str) -> None:
    """The verdict continuation (issue #525): wake the worker nudge of the
    pull request whose reviewer set the wake label. The pair of the bound is
    the pull request on both sides, so a verdict-and-fix cycle on one pull
    request spends one bound.
    """
    head = pr_head(pr)
    if not head.startswith(AI_PREFIX):
        report_no_wake(
            pr, f"the pull request names no head branch that starts with {AI_PREFIX}"
        )
        return
    if not wake_allowed(pr, pr):
        return
    cause = (
        f"The reviewer verdict on pull request {pr} holds blocking findings or "
        "absorbed findings, and its wake label woke this leg. Address each "
        "blocking finding by name, and land the fix of each absorbed finding as "
        "its own commit."
    )
    if enqueue(
        delivery,
        "nudge",
        pr,
        head,
        None,
        "wake of a reviewer verdict",
        head,
        cause,
    ):
        wake_count(pr, pr)


def wake_handoff(entity: int, target: int, delivery: str) -> None:
    """The composition handoff (issue #525, the label shape of issue 1042,
    landing 2): wake the issue that the number of the wake label names. No
    body text of any pull request feeds the routing, the ruling of the
    windowed run of 2026-12-29 on issue 1042: the number rides the label
    name, and the target queues through the branch-state rule of a start on
    an issue, readiness gate included.
    """

    def cause(issue_number: int, pull: int) -> str:
        return (
            f"The wake label of entity {entity} named this issue as the next "
            f"work of the flow, and the branch of issue {issue_number} already "
            f"holds pull request {pull}."
        )

    if not wake_allowed(entity, target):
        return
    if queue_issue_leg(delivery, target, "wake of a composition handoff", cause):
        wake_count(entity, target)


def wake_allowed(waker: int, target: int) -> bool:
    """True when the pair of waker and target holds an unspent wake
    (issue #525), the red-gate rule as the template: at most WAKE_LIMIT
    agent wakes per entity pair until a human act resets. A wake past the
    bound escalates once, with one comment that names the owner and one
    needs-owner label, and every later wake of the pair stays quiet.
    """
    key = f"{waker}-{target}"
    with state_lock:
        state = wakegate()
        entry = state.get(key) or {}
        if int(entry.get("wakes") or 0) < WAKE_LIMIT:
            return True
        if entry.get("escalated"):
            return False
        entry["escalated"] = True
        state[key] = entry
        store_json(state_path("wakegate.json"), state)
        escalate = True
    if escalate:
        report_wake_bound(waker, target)
    return False


def wake_count(waker: int, target: int) -> None:
    """Record one queued wake of the pair (issue #525). The count records
    the queue, not the spawn, so the bound stays honest about how often the
    loop tried, the same rule as the red gate.
    """
    with state_lock:
        state = wakegate()
        key = f"{waker}-{target}"
        entry = state.get(key) or {}
        entry["wakes"] = int(entry.get("wakes") or 0) + 1
        state[key] = entry
        store_json(state_path("wakegate.json"), state)


def wake_reset(entity: int, held: bool) -> None:
    """The human act that resets (issue #525): a human comment on an entity,
    or the closure of its pull request, clears the bound of every pair that
    names the entity and removes the needs-owner label of each waker, so the
    next wake of each cleared pair gets a fresh bound and no thread shows an
    open stop after the person acted. The same act clears the breed bound of
    the entity (issue 631, stage 2): the chained transitions count against
    the human acts of their entity, and a person-set label edge reaches this
    reset through the routing of its edge. The entity itself loses its label
    only when it holds one: the caller passes the label state from the
    delivery or the listing that carried the comment, so a human comment on
    an entity that never stopped writes no label change (issue #582). The
    removal of each waker stays unconditional, because the wakegate state
    cannot see a label that a red-gate trip set on a waker, and a pair names
    the entity only after a wake spent it.
    """
    with state_lock:
        state = wakegate()
        keys = [key for key in state if str(entity) in key.split("-")]
        wakers = [int(key.split("-")[0]) for key in keys]
        for key in keys:
            state.pop(key)
        if keys:
            store_json(state_path("wakegate.json"), state)
        breed = breedgate()
        if str(entity) in breed:
            breed.pop(str(entity))
            store_json(state_path("breedgate.json"), breed)
    for waker in wakers:
        clear_needs_owner(waker)
    if held:
        clear_needs_owner(entity)


def report_wake_bound(waker: int, target: int) -> None:
    """Report that the agent wakes of one pair passed the bound, and park the waker."""
    body = (
        f"dispatcher: the wake from entity {waker} to entity {target} passed its "
        f"bound of {WAKE_LIMIT} agent wakes without a human act, so no further leg "
        "starts on its own. jracon: this needs your decision. To start the next "
        "leg of this thread, write a plain comment on this entity: the "
        "needs-owner mark names the thread that the prose of a person "
        "continues."
    )
    log.error("wake past the bound: %s", body)
    post_comment(waker, body)
    set_needs_owner(waker)


def report_no_wake(entity: int, reason: str) -> None:
    """Report that a wake label named a wake that no rule derives."""
    body = (
        f"dispatcher: the wake label of entity {entity} woke nothing: {reason}. "
        "No leg woke, and the consume removed the label. The wake label "
        f"belongs on the entity of the leg that ends its work: the name "
        f"{WAKE_LABEL} on a pull request wakes its worker after a reviewer "
        f"verdict, the name {WAKE_LABEL} on an issue starts the review of a "
        f"research record, and a name {WAKE_LABEL}/N wakes issue N as the next "
        "work of the flow."
    )
    log.error("wake without a target: %s", body)
    post_comment(entity, body)


# the borrows of the sibling modules, bound after every definition above:
# the routers of the loop call each other in cycles, so a borrow at the top
# of the module body would read a partially initialized sibling
from events import (  # noqa: E402
    AI_PREFIX,
    breed_allowed,
    breed_count,
    breedgate,
    clear_needs_owner,
    enqueue,
    label_write,
    post_comment,
    pr_head,
    queue_issue_leg,
    set_needs_owner,
)
from inflight import release_entity  # noqa: E402
