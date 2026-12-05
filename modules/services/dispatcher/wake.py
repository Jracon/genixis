"""The wake: the final comment of a leg starts the next leg, under a bound
per entity pair.

This module holds the wake command and its bound, the wake hold that
parks a dead-session release for the final comment in delivery, the
stop-failure records, and the reset that a human act carries. The routers
of the loop call each other in cycles, so the names this module borrows
from its siblings bind at the end of the module body, after every
definition, and every call resolves at call time.
"""

from __future__ import annotations

import os
import subprocess
import time

from common import as_int, load_json, log, state_lock, state_path, store_json
from records import (
    InflightEntry,
    StopfailRecord,
    StopfailState,
    WakegateState,
    WakeholdRecord,
    WakeholdState,
)

# the wake command of the loop (issue #525): the first word of the final
# comment of a leg, the comment that releases the in-flight entries of its
# entity. The command takes no arguments and names no target: the released
# entry carries the routing. A released reviewer branch wakes the worker
# nudge of the same pull request, and a released worker or nudge branch
# wakes the issue that the Refs keyword of the branch's open pull request
# names. The self-trigger rule narrows to this word: every other agent
# comment still starts nothing
WAKE_COMMAND = os.environ.get("DISPATCHER_WAKE_COMMAND", "/wake")
# the bound of the wake, the red-gate rule as the template (issue #525): at
# most this many agent wakes per entity pair, waker entity to woken entity,
# until a human act resets. A wake past the bound comments on the entity
# that carried the command, names the owner, sets the needs-owner label,
# and starts no leg. A human comment on either entity of the pair, or the
# closure of its pull request, clears the pair and removes the label. The
# count records a queued wake, not a spawned one
WAKE_LIMIT = int(os.environ.get("DISPATCHER_WAKE_LIMIT", "2"))
# the wake hold (issue #612): the seconds that the dead-session release keeps
# a freed entry parked for the wake rule. The final comment of a leg and the
# end of its session are two events: the webhook of the forge delivers the
# comment seconds after the session ends, and the poll fallback reads it on
# its two-minute timer, so a sweep pass inside that window releases the entry
# before the comment lands. The parked entry answers the first comment of the
# agent login on the entity, and a record older than this window answers
# nothing, so a late stray comment wakes no leg. Ten minutes cover the
# delivery window and several passes of the slowest timer of the dispatcher
WAKE_HOLD = int(os.environ.get("DISPATCHER_WAKE_HOLD", str(10 * 60)))
# the stop-failure window (issue #696): the seconds that a released session
# whose stop failed stays on record. The session can finish its turn at the
# timeout of its hung call and post its final comment, and that comment
# releases the in-flight entries of its entity like every comment of the
# agent login, so each release of the entity inside the window posts one comment
# that names the exception. The window equals the in-flight TTL, the standing
# bound of the loop for a leg past its end. The knob is read at import time,
# like every knob of this module
STOPFAIL_HOLD = int(os.environ.get("DISPATCHER_STOPFAIL_HOLD", str(2 * 3600)))
# the first words of a stop-failure report (issue #696): the comment that the
# release of a leg session posts on its entity when the stop of the session
# fails, and the comment that names the exception when a comment of the agent
# login releases in-flight entries of the same entity under such a record.
# Both ride the login of the agent, so the self-trigger rule must skip them:
# both name a session that the dispatcher released, and a release on either
# report would stop the successor leg of that session together with its
# session
STOPFAIL_MARK = "dispatcher: the stop of a leg session "


def wakegate() -> WakegateState:
    """The wake state, one spent count per entity pair."""
    state: WakegateState = load_json(state_path("wakegate.json"), {})
    return state


def wakehold() -> list:
    """The parked entries of the dead-session release (issue #612), one record
    per freed entry: the entity, the branch, the entry itself, and the time of
    the release.
    """
    held: WakeholdState = load_json(state_path("wakehold.json"), [])
    return held if isinstance(held, list) else []


def wake_hold_fresh(record: WakeholdRecord) -> bool:
    """True when one parked record sits inside the wake window (issue #612).
    A record older than the window answers no comment, so a late stray
    comment wakes no leg.
    """
    try:
        return time.time() - float(record.get("since") or 0) < WAKE_HOLD
    except (TypeError, ValueError):
        return False


def hold_wake(entity: int, branch: str, entry: InflightEntry) -> None:
    """Park one entry that the dead-session release freed (issue #612). The
    final comment of the parked leg can sit in the delivery window of the
    forge when the release runs, and a comment that frees no entry derives no
    wake target, so the release keeps the entry for the rule: the read of
    release_entity folds the parked pairs in when the in-flight map holds no
    live entry of the entity. The record answers the first comment of the
    agent login on the entity and lives no longer than the wake window, so
    the record of one release wakes no leg that a later comment names.
    """
    with state_lock:
        records = [record for record in wakehold() if wake_hold_fresh(record)]
        records.append(
            {
                "entity": entity,
                "branch": branch,
                "entry": entry,
                "since": int(time.time()),
            }
        )
        store_json(state_path("wakehold.json"), records)
    log.info(
        "the dead-session release of branch %s parked its entry for the wake "
        "of a final comment in delivery",
        branch,
    )


def take_wake_hold(entity: int) -> list[tuple[str, InflightEntry]]:
    """Consume the parked records of one entity (issue #612) and return their
    (branch, entry) pairs, only the records inside the wake window. The
    consumption runs on every read of the entity: a comment of the agent
    login that frees a live entry of the same entity spends the record too,
    because that comment matched a live leg and the parked entry names a leg
    that already ended. The read prunes the expired records of every entity,
    so the file holds only the open windows.
    """
    with state_lock:
        records = wakehold()
        fresh = [record for record in records if wake_hold_fresh(record)]
        mine = [
            record
            for record in fresh
            if as_int(record.get("entity")) == entity and record.get("branch")
        ]
        rest = [record for record in fresh if as_int(record.get("entity")) != entity]
        if len(fresh) != len(records) or mine:
            store_json(state_path("wakehold.json"), rest)
        return [
            (str(record.get("branch")), record.get("entry") or {}) for record in mine
        ]


def stopfail() -> StopfailState:
    """The released sessions whose stop failed (issue #696), one list of
    records per entity: the session id, the branch, the reason of the failed
    stop, and the time of it.
    """
    held: StopfailState = load_json(state_path("stopfail.json"), {})
    return held if isinstance(held, dict) else {}


def stop_fail_fresh(record: StopfailRecord) -> bool:
    """True when one stop-failure record sits inside the window (issue #696).
    A record older than the window answers nothing: a session that the
    harness ended long ago names no release of its entity.
    """
    try:
        return time.time() - float(record.get("since") or 0) < STOPFAIL_HOLD
    except (TypeError, ValueError):
        return False


def prune_stop_fail(records: StopfailState) -> StopfailState:
    """The stop-failure records with every expired record gone (issue #696):
    the read keeps only the open windows and drops every key that no record
    fills, the same prune as the wake hold.
    """
    fresh = {}
    for key, value in records.items():
        kept = (
            [record for record in value if stop_fail_fresh(record)]
            if isinstance(value, list)
            else []
        )
        if kept:
            fresh[key] = kept
    return fresh


def record_stop_fail(entity: int, session_id: str, branch: str, reason: str) -> None:
    """Record one released session whose stop failed (issue #696), one record
    per session id: a repeated failure of the same session replaces its
    record. The record names the session for the exception of a later
    release, and the window of the record bounds how long a comment of the
    session can change what the dispatcher says about a release of its
    entity.
    """
    with state_lock:
        records = prune_stop_fail(stopfail())
        mine = [
            record
            for record in records.get(str(entity), [])
            if str(record.get("session_id") or "") != session_id
        ]
        mine.append(
            {
                "branch": branch,
                "reason": reason,
                "session_id": session_id,
                "since": int(time.time()),
            }
        )
        records[str(entity)] = mine
        store_json(state_path("stopfail.json"), records)


def stop_fail_records(entity: int) -> list[StopfailRecord]:
    """The fresh stop-failure records of one entity (issue #696). The read
    prunes the expired records of every entity, and it consumes nothing: a
    released session can post more than one comment after its release, and
    every comment of the agent login on the entity that releases in-flight
    entries names the exception while the window holds.
    """
    with state_lock:
        records = stopfail()
        fresh = prune_stop_fail(records)
        if fresh != records:
            store_json(state_path("stopfail.json"), fresh)
        mine = fresh.get(str(entity), [])
        return mine if isinstance(mine, list) else []


def pull_body(number: int) -> str:
    """The body of a pull request, or the empty string when the read fails.
    The Refs reader of the wake needs it (issue #525). A failed read makes
    the wake find no target, and the no-target comment names the pull
    request, so the failure stays visible.
    """
    try:
        pull = tea_read("pulls", str(number))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not read pull request %s for the wake: %s", number, err)
        return ""
    return str(pull.get("body") or "") if isinstance(pull, dict) else ""


def wake_released(entity: int, freed: list, delivery: str) -> None:
    """Derive the wake target from the entries that the final comment
    released (issue #525). A released reviewer branch names the worker nudge
    of the same pull request: the verdict continuation. A released worker or
    nudge branch names the issue of the Refs keyword of the branch's open
    pull request: the composition handoff. A release that freed a reviewer
    entry beside a worker entry rules by the reviewer entry, because the
    worker entry of the same release is the debris of a crashed leg. One
    wake per comment: no path here queues a second event.
    """
    if any(branch.startswith(REVIEWER_PREFIX) for branch, _ in freed):
        wake_verdict(entity, delivery)
        return
    branches = [branch for branch, _ in freed if not branch.startswith(REVIEWER_PREFIX)]
    if branches:
        wake_handoff(entity, branches[0], delivery)


def wake_verdict(pr: int, delivery: str) -> None:
    """The verdict continuation (issue #525): wake the worker nudge of the
    pull request whose reviewer verdict released its branch. The pair of the
    bound is the pull request on both sides, so a verdict-and-fix cycle on
    one pull request spends one bound.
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
        f"The reviewer verdict on pull request {pr} holds blocking findings, and its "
        "final comment woke this leg. Address each blocking finding by name."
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


def wake_handoff(entity: int, branch: str, delivery: str) -> None:
    """The composition handoff (issue #525): wake the issue that the Refs
    keyword of the open pull request of the released branch names. A closing
    keyword names the work of the same branch, so it wakes nothing (issue
    #356, L7). The target queues through the branch-state rule of a human
    comment on an issue, readiness gate included.
    """
    linked, _head = open_ai_pull_on_branch(branch)
    if linked is None:
        report_no_wake(entity, f"branch {branch} holds no open pull request")
        return
    target = refs_issue(pull_body(linked))
    if target is None:
        report_no_wake(
            entity,
            f"the body of pull request {linked} names no issue with a Refs keyword",
        )
        return

    def cause(issue_number: int, pull: int) -> str:
        return (
            f"The final comment of the leg on entity {entity} woke this leg: "
            f"pull request {pull} names issue {issue_number} with a Refs keyword."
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
        "starts on its own. jracon: this needs your decision."
    )
    log.error("wake past the bound: %s", body)
    post_comment(waker, body)
    set_needs_owner(waker)


def report_no_wake(entity: int, reason: str) -> None:
    """Report that the final comment of a leg named a wake that no rule derives."""
    body = (
        f"dispatcher: the final comment of the leg on entity {entity} began with "
        f"{WAKE_COMMAND}, but no wake target derives from it: {reason}. No leg woke. "
        f"The word {WAKE_COMMAND} belongs on the final comment of a leg whose "
        "continuation the loop can derive: a reviewer verdict on a pull request "
        "wakes its worker, and a final comment wakes the issue that the Refs keyword "
        "of the open pull request of its branch names."
    )
    log.error("wake without a target: %s", body)
    post_comment(entity, body)


# the borrows of the sibling modules, bound after every definition above:
# the routers of the loop call each other in cycles, so a borrow at the top
# of the module body would read a partially initialized sibling. While the
# split of issue 801 runs, the spawn reads still live in dispatcher.py, and
# the move of spawning retrargets the borrow at its new module
from dispatcher import tea_read  # noqa: E402
from events import (  # noqa: E402
    AI_PREFIX,
    REVIEWER_PREFIX,
    breedgate,
    clear_needs_owner,
    enqueue,
    open_ai_pull_on_branch,
    post_comment,
    pr_head,
    queue_issue_leg,
    refs_issue,
    set_needs_owner,
)
