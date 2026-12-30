"""The red gate: a failed machine gate on the head of an open ai/ pull
request starts one nudge leg, under a bound.

This module holds the gate mapping from a delivery to its pull request,
the bound counter of redgate.json, and the conclusion words that a gate
delivery carries. The routers of the loop call each other in cycles, so
the names this module borrows from its siblings bind at the end of the
module body, after every definition, and every call resolves at call
time.
"""

from __future__ import annotations

import os

from common import load_json, log, state_lock, state_path, store_json
from records import RedgateState

# a red gate starts a nudge leg with a bound (issue #110): at most this many
# red-gate nudge legs per pull request while the gate stays red. The next red
# gate after the bound comments on the pull request and names the owner, and
# no further leg starts on its own. The bound stops a loop of push and fail.
REDGATE_LIMIT = int(os.environ.get("DISPATCHER_REDGATE_LIMIT", "2"))
# the conclusion words of a gate delivery. A status delivery of the forge
# family (api.CommitStatusPayload: sha, state, context, repository, sender)
# carries them in state, with the words pending, success, error, failure. A
# workflow run delivery of this forge carries them in run.status, with the
# words blocked, cancelled, failure, running, skipped, success, waiting
RED_STATE = "failure"
GREEN_STATE = "success"


def redgate() -> RedgateState:
    """The red-gate state, one bound counter per pull request."""
    state: RedgateState = load_json(state_path("redgate.json"), {})
    return state


def gate_delivery(
    state: str, sha: str, delivery: str, number=None, branch: str = ""
) -> None:
    """The shared rule of every gate delivery, today the status event and
    the workflow run event. A red gate on the head of an open ai/ pull
    request starts one nudge leg, with the bound of gate_red (issue #110).
    A green gate on the head ends the red episode. A conclusion of any
    other state, or a delivery that no open ai/ pull request answers, is
    ignored, so the daily run of main spawns nothing. The mapping first
    uses the fields of the delivery itself (issue #583): a delivery that
    names its pull request or its branch resolves through one listing of
    the open pull requests, and a delivery that names neither keeps the sha
    scan, which pays one head-sha read per open ai/ pull request. The
    named form trusts the name over the commit, so a stale conclusion of an
    older commit of the named pull request still reaches gate_red, and its
    bound limits what it starts (machine decision 31 of the README).
    """
    if not sha or state not in (RED_STATE, GREEN_STATE):
        return
    if number is not None or branch:
        pull, head = open_ai_pull_by_ref(number, branch)
    else:
        pull, head = open_ai_pull_by_sha(sha)
    if pull is None:
        return
    if state == GREEN_STATE:
        gate_green(pull)
        return
    gate_red(pull, head, sha, delivery)


def gate_red(number: int, head: str, sha: str, delivery: str) -> None:
    """Queue one nudge leg for a red gate, with a bound (issue #110): at
    most REDGATE_LIMIT red-gate nudge legs per pull request while the gate
    stays red. The count keys on the head sha, so a second status of the
    same commit, for example of a second workflow, starts no second leg. A
    red gate that arrives after the bound comments on the pull request,
    names the owner, and starts no leg. A green gate or a closed pull
    request clears the entry, so the next red gate gets a fresh bound. The
    count records the queued leg, not the spawned one: an event that fails
    at spawn still spends one nudge, which keeps the bound honest about
    how often the loop tried.
    """
    with state_lock:
        state = redgate()
        entry = state.get(str(number)) or {}
        if entry.get("sha") == sha:
            return
        spent = int(entry.get("nudges") or 0)
        if spent >= REDGATE_LIMIT:
            if entry.get("escalated"):
                return
            entry["escalated"] = True
            state[str(number)] = entry
            store_json(state_path("redgate.json"), state)
            escalate = True
        else:
            escalate = False
    if escalate:
        report_redgate_bound(number)
        return
    cause = (
        f"The machine gate of the repository is red on the head of pull request {number}. "
        "The comments of the pull request quote the failing CI run."
    )
    if enqueue(
        delivery,
        "nudge",
        number,
        head,
        None,
        "red gate on the pull request head",
        head,
        cause,
    ):
        with state_lock:
            state = redgate()
            entry = state.get(str(number)) or {}
            entry["nudges"] = int(entry.get("nudges") or 0) + 1
            entry["sha"] = sha
            state[str(number)] = entry
            store_json(state_path("redgate.json"), state)


def gate_green(number: int) -> None:
    """End the red episode of a pull request: a later red gate starts a
    fresh bound.
    """
    with state_lock:
        state = redgate()
        if state.pop(str(number), None) is not None:
            store_json(state_path("redgate.json"), state)


def report_redgate_bound(number: int) -> None:
    """Report that the gate of a pull request stayed red past the nudge bound, and park it."""
    body = (
        f"dispatcher: the gate of pull request {number} stayed red after "
        f"{REDGATE_LIMIT} nudge legs, so no further leg starts on its own. "
        "jracon: this needs your decision. To start the next leg of this "
        "thread, write a plain comment on this entity: the needs-owner mark "
        "names the thread that the prose of a person continues."
    )
    log.error("red gate past the bound: %s", body)
    post_comment(number, body)
    # the same mark as a wake trip (issue #525): the thread waits for a
    # person, and the plain prose of that person continues it
    set_needs_owner(number)


# the borrows of the sibling modules, bound after every definition above:
# the routers of the loop call each other in cycles, so a borrow at the top
# of the module body would read a partially initialized sibling
from events import (  # noqa: E402
    enqueue,
    open_ai_pull_by_ref,
    open_ai_pull_by_sha,
    post_comment,
    set_needs_owner,
)
