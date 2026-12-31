"""The spool: one sweep pass over the queued events, one spawn attempt per
pass.

This module holds the sweep lock that keeps one sweep at a time, the pace
floor that spaces the spawn attempts, and the event processing that turns
one queued event into at most one spawn. The routers of the loop call
each other in cycles, so the names this module borrows from its siblings
bind at the end of the module body, after every definition, and every
call resolves at call time.
"""

from __future__ import annotations

import fcntl
import os
import time
from pathlib import Path

from common import (
    STATE_DIR,
    as_int,
    init_state,
    load_json,
    log,
    state_lock,
    state_path,
    store_json,
)
from records import EventRecord, LegRuntime, PaceRecord, SpawnEnvelope

# one sweep pass starts at most one leg, and no pass starts a leg within this
# many seconds of the last start (issue #225): a burst of deliveries must not
# start a burst of legs. The sweep timer (one minute) drains queued events one
# leg per pass. The pace records an attempt, also one that fails at the fetch
# or the spawn, so the floor stays honest about how often the loop tried.
SPAWN_SPACING = float(os.environ.get("DISPATCHER_SPAWN_SPACING", "60"))
PROCESSED_RETENTION_DAYS = 14


class SweepLock:
    """One sweep at a time: the receiver, the timer, and the poller all
    share this lock. A second sweep exits at once, because the first one
    takes every event file with it.
    """

    def __init__(self) -> None:
        """Start with no handle, so the lock starts unlocked."""
        self.handle = None

    def __enter__(self):
        """Try to take the exclusive lock. Return True when this run holds it."""
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        self.handle = open(state_path("sweep.lock"), "w")
        try:
            fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.handle.close()
            self.handle = None
        return self.handle is not None

    def __exit__(self, *_exc) -> None:
        """Give the lock back and close its handle."""
        if self.handle is not None:
            fcntl.flock(self.handle, fcntl.LOCK_UN)
            self.handle.close()


def pace_ok() -> bool:
    """True when a leg may start now: no leg started inside the spacing. The
    events stay in events/, and the next pass of the sweep timer takes them,
    so a burst of deliveries starts its legs one pass at a time (issue #225).
    """
    pace: PaceRecord = load_json(state_path("pace.json"), {})
    last = float(pace.get("last") or 0)
    return time.time() - last >= SPAWN_SPACING


def pace_spawn() -> None:
    """Record the time of this spawn attempt, the clock of the spacing."""
    with state_lock:
        pace: PaceRecord = {"last": time.time()}
        store_json(state_path("pace.json"), pace)


def sweep() -> None:
    """Take the queued events under the sweep lock, one spawn attempt per pass."""
    init_state()
    with SweepLock() as locked:
        if not locked:
            log.info("another sweep runs, exit")
            return
        # each pass that writes reports a dead write login once (issue 1087).
        # The clear at the end lets the writes of the next delivery of the
        # receiver report it too
        login_reported.clear()
        try:
            sweep_locked()
        finally:
            login_reported.clear()


def sweep_locked() -> None:
    """The work of one sweep pass. The caller holds the sweep lock."""
    # the dead-session walk of the entries (issue 831, generalized by
    # issue 1042, landing 2) runs before the pace floor and the event
    # processing: it spends no spawn attempt, and an entry that it frees
    # removes the in-flight block of the branch, so the branch serves
    # the next event pass with no claim-time wait
    release_dead_sessions()
    if not pace_ok():
        # the events stay queued: the sweep timer takes them when the
        # spacing passes, one leg per sweep (issue #225)
        log.info("a leg started inside the spacing, keep the events")
        return
    for path in sorted(state_path("events").glob("*.json")):
        attempted = False
        event: EventRecord = load_json(path, {})
        try:
            attempted = process_event(event, path)
        except Exception as exc:  # noqa: BLE001 - one bad event stops no other
            log.exception("event %s failed", path.name)
            move_event(path, "failed")
            report_event_exception(event, exc)
            attempted = True
        if attempted:
            # one spawn attempt per pass (issue #225): the next pass of
            # the sweep timer takes the next event, so the starts space out
            break
    prune_processed()


def move_event(path: Path, target: str) -> None:
    """Move one event file to a target directory of the state."""
    os.replace(path, state_path(target, path.name))


def prune_processed() -> None:
    """Remove the processed event files past their retention."""
    cutoff = time.time() - PROCESSED_RETENTION_DAYS * 86400
    for path in state_path("processed").glob("*.json"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            pass


def spawned_event_record(
    event: EventRecord,
    path: Path,
    envelope: SpawnEnvelope | None,
    runtime: LegRuntime | None,
    plan: str,
    served: int = 0,
) -> None:
    """Record the spawn that answered: the in-flight entry of the branch,
    the session record, the cursor of the branch, and the move of the event
    to processed/. The session record of the branch (issue #524) survives
    the release of the in-flight entry, so it lands before the event leaves
    the spool. The plan names the plan the spawn resolved (issue 996), and
    the record carries it as the plan the session runs under. No code
    compares it (issue 1042, landing 4). The served id names the highest
    comment id the prompt carried (issue 1042, landing 3). The cursor
    write takes it, so the next wake of the branch serves the comments
    above it. A spawn that fails never reaches this record, so its cursor
    stays.
    """
    data = (envelope or {}).get("data") or {}
    take_slot(
        str(event.get("branch") or ""),
        str(data.get("session") or ""),
        str(data.get("session_id") or ""),
        as_int(event.get("entity")) or 0,
        bool(event.get("windowed")),
        runtime,
        str(event.get("kind") or ""),
    )
    # the envelope of the latest spawn names the transcript UUID that a
    # later worker, nudge, or refinement leg of the branch resumes, and
    # the worktree its transcript sits under. The config directory of the
    # tier rides the same record, so the resume of a branch finds the
    # transcript in its own harness instance
    record_session(
        str(event.get("branch") or ""),
        str(data.get("session_uuid") or ""),
        str(data.get("worktree") or ""),
        bool(event.get("windowed")),
        runtime,
        plan,
    )
    record_cursor(str(event.get("branch") or ""), served)
    move_event(path, "processed")


def process_event(event: EventRecord, path: Path) -> bool:
    """Turn one queued event into at most one spawn attempt. Return True when
    this pass spent its attempt on the event, also an attempt that failed, and
    False when the event stays queued for a later pass.
    """
    kind = event.get("kind")
    entity = as_int(event.get("entity")) or 0
    branch = str(event.get("branch") or "")
    if (
        kind
        not in (
            "worker",
            "nudge",
            "reviewer",
            "refinement",
            "research",
            "research-review",
            "planner",
        )
        or not branch
    ):
        log.warning("event %s has no usable shape, drop", path.name)
        move_event(path, "failed")
        return True
    if not claim_slot(branch):
        # the event stays in events/: the next sweep retries it, so a nudge
        # that arrives during a live leg runs when the leg ends, not never
        log.info("branch %s is in flight, keep the event for a later sweep", branch)
        return False
    # the pass commits to this event here: record the pace before the fetch
    # and the spawn, so a failure spends the floor like a start does
    pace_spawn()
    # the trunk set of the project rides the clone config (issue 640): the
    # pass reads it before the fetch, the fetch updates the remote refs,
    # and the pass verifies each named trunk against them after the fetch
    trunks = trunk_set()
    # no fetch, no spawn: a leg never starts on a base that the clone cannot
    # show current against the origin of the serving trunk (issue #100)
    if not refresh_clone():
        move_event(path, "failed")
        report_stale_base(kind, entity, branch, trunks)
        return True
    # a named trunk that no remote ref holds is a defect of the set, not an
    # outage: the sweep reports it and starts no leg on it (issue 640)
    missing = verify_trunks(trunks)
    if missing:
        move_event(path, "failed")
        report_missing_trunk(kind, entity, branch, missing)
        return True
    if kind == "reviewer":
        prepare_review_branch(branch, str(event.get("head_branch") or ""))
    code, envelope, runtime, failure_cause, plan, served = spawn_leg(
        kind,
        entity,
        branch,
        event.get("issue"),
        event.get("cause"),
        bool(event.get("windowed")),
        trunks,
    )
    if code == 0:
        spawned_event_record(event, path, envelope, runtime, plan, served)
        return True
    move_event(path, "failed")
    report_failure(kind, entity, branch, code, envelope, failure_cause)
    return True


# the borrows of the sibling modules, bound after every definition above:
# the routers of the loop call each other in cycles, so a borrow at the top
# of the module body would read a partially initialized sibling
from events import login_reported  # noqa: E402
from inflight import (  # noqa: E402
    claim_slot,
    release_dead_sessions,
    take_slot,
)
from sessions import record_cursor, record_session  # noqa: E402
from spawning import (  # noqa: E402
    prepare_review_branch,
    refresh_clone,
    report_event_exception,
    report_failure,
    report_missing_trunk,
    report_stale_base,
    spawn_leg,
    trunk_set,
    verify_trunks,
)
