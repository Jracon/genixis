"""The in-flight map: the branches that a live leg holds, and the
machinery that ends a leg.

This module owns inflight.json, the claim and the release of a branch
slot, the liveness and stall rules that read the session state, the stop
of the background session, and the research release of the marked
comment. The routers of the loop call each other in cycles, so the names
this module borrows from its siblings bind at the end of the module
body, after every definition, and every call resolves at call time.
"""

from __future__ import annotations

import json
import os
import subprocess
import time

from common import CLAUDE, as_int, load_json, log, state_lock, state_path, store_json
from records import InflightEntry, InflightState, LinkState
from runtime import claude_env, teardown_leg_runtime
from sessions import session_progress

# a leg that started longer ago than this is treated as crashed, so a new
# event may start a fresh leg on the same branch (recovery after a crash)
INFLIGHT_TTL = int(os.environ.get("DISPATCHER_INFLIGHT_TTL", str(2 * 3600)))
# the stall grace of a leg (issue #665): the time past which a plain session
# that the harness reports working and that wrote no progress releases its
# entry, with one comment on its entity. The transcript of the session is
# the progress signal, so a live leg on a long step keeps its budget, and
# the grace bounds the block of a hung call below the ttl. The knob is read
# at import time, like every knob of this module
STALL_GRACE = int(os.environ.get("DISPATCHER_STALL_GRACE", str(30 * 60)))
# the first words of the stall report (issue #665): the comment that the
# release of a stalled leg posts on its entity. The report rides the login
# of the agent, so the self-trigger rule must skip it: the report names the
# block of the predecessor, and the same pass spawns the replacement leg of
# the entity, whose entry a release would stop
STALL_MARK = "dispatcher: the leg session "
# the quiet bound of the dead-session walk (issue 831): the seconds that a
# windowed entry or a parked windowed record must sit past its spawn or its
# last slide before the walk of the sweep may read its session and release
# it. The bound covers the two races of a fresh death: the listing of the
# harness can lag the envelope of a spawn that just started, and the final
# comment of a leg can sit in the delivery window of the forge while its
# session ended already. The knob is read at import time, like every knob
# of this module
DEAD_GRACE = int(os.environ.get("DISPATCHER_DEAD_GRACE", str(10 * 60)))
# the first words of the dead report (issue 831): the comment that the
# dead-session walk of the sweep posts on the entity of a windowed leg whose
# session ended with no final comment. The owner ruled the forge signal, so
# the board and the thread name a death that no comment of the leg carries.
# The report rides the login of the agent, so the self-trigger rule must
# skip it: the report names a leg that the dispatcher released, and a
# release on the report would stop the successor leg of the entity together
# with its session
DEAD_MARK = "dispatcher: the windowed leg session "


def inflight() -> InflightState:
    """The in-flight entries of the loop, one record per running branch."""
    state: InflightState = load_json(state_path("inflight.json"), {})
    return state


def claim_slot(branch: str) -> bool:
    """True when a leg may start on the branch. An entry younger than the
    TTL blocks the spawn while its session lives: the sweep asks the harness
    for the state of the recorded session once, and a session that the
    harness reports ended releases its entry at once, before the TTL (issue
    #605), and a plain session that reports working with no progress past
    the stall grace releases its entry with one comment on its entity (issue
    #665). A listing that fails, names no state, or names no matching
    session changes nothing, so the TTL stays the backstop. An older entry
    is a crashed leg and is dropped.
    """
    with state_lock:
        entry = inflight().get(branch)
        if entry is None:
            return True
        expired = time.time() - float(entry.get("since", 0)) >= INFLIGHT_TTL
    if expired:
        log.info(
            "the entry of branch %s is older than the ttl, release it as a crashed leg",
            branch,
        )
        release_inflight(branch)
        return True
    session_id = str(entry.get("session_id") or "")
    state = session_state(session_id, entry) if session_id else ""
    if leg_is_dead(entry, state):
        log.info(
            "the session of branch %s ended with no comment, release it",
            branch,
        )
        entity = as_int(entry.get("entity"))
        if entity:
            hold_wake(entity, branch, entry)
        release_inflight(branch)
        return True
    if leg_is_stalled(entry, branch, state):
        report_stalled_leg(branch, entry)
        release_inflight(branch)
        return True
    return False


def leg_is_dead(entry: InflightEntry, state: str) -> bool:
    """True when the state word of the session of one in-flight entry names
    it ended (issue #605). The caller reads the state word once for the dead
    and the stall rules together, and passes the empty word for an entry
    with no session id. A plain leg ends with the turn, so `done`, `failed`,
    and `stopped` all name a leg that will post no comment. A windowed leg
    holds on `done`: its park question waits for the answer of the owner,
    and a session at that wait reads `done` (issue #505). An entry with no
    windowed mark predates the mark and names no kind, so `done` holds it
    too: a windowed leg of the code before the mark parks at a wait that
    reads `done`, and the first sweep of the new code must not release it.
    `failed` and `stopped` name a session that ended of either kind, so
    they release every entry. An empty word answers False: a read that
    fails, and a listing that names no state word keep the entry, and the
    TTL stays their backstop.
    """
    if not state:
        return False
    windowed = entry.get("windowed")
    if windowed is None or windowed:
        # a windowed leg, or an entry with no mark: done holds both, the
        # park wait of the first and the unknown kind of the second
        return state in ("failed", "stopped")
    return state in ("done", "failed", "stopped")


def leg_is_stalled(entry: InflightEntry, branch: str, state: str) -> bool:
    """True when the session of one plain in-flight entry reports working
    and wrote no progress past the stall grace (issue #665). The transcript
    of the session is the progress signal: the harness appends to it as the
    session works, so a state word of working beside a transcript that no
    write touched past the grace names a hung call, and the entry releases
    below the ttl instead of holding the branch to it. A windowed entry and
    an entry with no windowed mark release never on the stall: the wait at
    a permission prompt or at a park question shows no progress and is no
    hang, so the ttl stays their backstop, the same asymmetry as
    leg_is_dead. An entry that names no entity comments nothing, so it
    holds too. A transcript that the read cannot find answers no progress,
    so the grace judges nothing and the entry holds: a failed read must not
    release a live leg.
    """
    if state != "working":
        return False
    windowed = entry.get("windowed")
    if windowed is None or windowed:
        return False
    if as_int(entry.get("entity")) is None:
        return False
    wrote = session_progress(branch)
    if wrote <= 0:
        return False
    return time.time() - wrote >= STALL_GRACE


def report_stalled_leg(branch: str, entry: InflightEntry) -> None:
    """One comment on the entity of a stalled leg (issue #665): the release
    names the block, so a person reading the entity sees why no leg started.
    The comment names the session and the state word, the time past the
    last transcript write, the release and the stop, and the deliveries
    that arrived while the block held and were superseded. The comment
    rides the release, and the entry is off the map when it lands, so the
    self-trigger rule of an agent comment releases nothing: the comment
    starts no leg and wakes nothing.
    """
    entity = as_int(entry.get("entity"))
    if entity is None:
        return
    wrote = session_progress(branch)
    idle = max(int((time.time() - wrote) // 60), 0) if wrote > 0 else None
    stalled = (
        f"reports working but wrote no progress for {idle} minutes"
        if idle is not None
        else "reports working with no progress the read could find"
    )
    dropped = [str(one) for one in entry.get("superseded_deliveries") or [] if str(one)]
    body = (
        STALL_MARK
        + f"{entry.get('session_id')} of branch {branch} {stalled}, past the stall "
        f"grace of {STALL_GRACE // 60} minutes. The dispatcher released the "
        "in-flight entry and stopped the session, and the queued command runs on "
        "this pass of the sweep. The transcript of the session is the progress "
        "signal of the grace, so a live leg on a long step keeps its budget."
    )
    if dropped:
        body += (
            " The deliveries that arrived while the branch was blocked and were "
            "superseded: " + ", ".join(dropped) + "."
        )
    log.error("leg stalled: %s", body)
    post_comment(entity, body)


def report_dead_windowed(
    branch: str, entry: InflightEntry, state: str, act: str
) -> None:
    """One comment on the entity of a windowed leg whose session ended (issue
    831): the ruling of the owner names the forge signal, so a death that no
    comment of the leg carries still shows on the thread and the board. The
    comment names the session, the branch, the state evidence of the listing,
    and the act of the dispatcher, and it names the command comment as the
    restart route, because the release alone starts no leg. The caller runs
    the comment after the state change, and the entry or the record is off
    the state when it lands, so the self-trigger rule of an agent comment
    releases nothing, the same shape as the stall report. The mark opens the
    body, so is_dispatcher_note skips the delivery of the comment itself. An
    entry that names no entity comments nothing: the journal alone holds the
    death, the same shape as the stall report.
    """
    entity = as_int(entry.get("entity"))
    session_id = str(entry.get("session_id") or "")
    word = state or "no state word, and the listing names no session of the entry"
    body = (
        DEAD_MARK + f"{session_id} of branch {branch} ended with no final comment: the "
        f"listing of the harness answers {word}. {act} The park rule of a "
        "windowed leg waits on a live session, so the branch serves the next "
        "event and the board names no dead wait. Restart the thread with a "
        "command comment when the work must continue."
    )
    log.error("windowed leg died: %s", body)
    if entity is not None:
        post_comment(entity, body)


def release_dead_windowed() -> None:
    """One pass of the dead-session walk over the in-flight map (issue 831):
    each windowed entry past the quiet bound whose session ended leaves the
    map with one comment on its entity, so a held entry whose session is gone
    holds no branch and no board wait. The walk holds an entry on every state
    word that names no end, the same read as leg_is_dead: `done` is the park
    wait of issue #505, and `working` and `blocked` name a leg at its turn. A
    listing that fails holds the entry, the same rule as the claim-time read,
    so the TTL stays the backstop. The quiet bound (DEAD_GRACE) keeps a fresh
    entry out of the walk, so a listing that lags the envelope of a spawn
    releases nothing. The walk reads an entry that carries the windowed mark
    alone: a plain entry keeps the claim-time rules and the TTL, and an entry
    with no mark names no kind, so the TTL stays its backstop too. An entry
    with no session id names no session to read, and the claim-time shape
    holds it. The release stops no session, the windowed rule of issue #897:
    the session ended on its own, and a stop of an id that no listing names
    would fail and post the stop-fail comment on the entity. The teardown
    still ends the sandbox half of the leg, and the release parks the freed
    entry in the wake hold with the delivery cause, the same park as the
    claim-time dead release, so a final comment that sits in the delivery
    window of the forge still wakes its target (issue #612).
    """
    for branch, entry in list(inflight().items()):
        if entry.get("windowed") is not True:
            continue
        session_id = str(entry.get("session_id") or "")
        if not session_id:
            continue
        try:
            quiet = time.time() - float(entry.get("since") or 0) >= DEAD_GRACE
        except (TypeError, ValueError):
            quiet = False
        if not quiet:
            continue
        words = session_states(entry)
        if words is None:
            continue
        state = words.get(session_id)
        if state is not None and not leg_is_dead(entry, state):
            continue
        entity = as_int(entry.get("entity"))
        log.info(
            "the windowed session of branch %s ended with no comment, release "
            "its entry and signal the entity",
            branch,
        )
        with state_lock:
            state_map = inflight()
            freed = state_map.pop(branch, None)
            if freed is not None:
                store_json(state_path("inflight.json"), state_map)
        if freed is None:
            continue
        teardown_leg_runtime(entry, branch)
        if entity:
            hold_wake(entity, branch, entry)
        report_dead_windowed(
            branch,
            entry,
            state or "",
            "The dispatcher released the in-flight entry of the branch, ended "
            "the sandbox of the leg, and stopped no session.",
        )


def take_slot(
    branch: str,
    session: str,
    session_id: str,
    entity: int,
    windowed: bool = False,
    runtime=None,
    kind: str = "",
) -> None:
    """Record the in-flight entry of one branch with its session and its runtime."""
    with state_lock:
        state = inflight()
        state[branch] = {
            "entity": entity,
            "kind": kind,
            "session": session,
            "session_id": session_id,
            "windowed": windowed,
            "since": int(time.time()),
        }
        if isinstance(runtime, dict):
            state[branch]["config_dir"] = runtime.get("config_dir") or ""
            state[branch]["units"] = runtime.get("units") or []
        store_json(state_path("inflight.json"), state)


def release_inflight(branch: str) -> None:
    """Remove the in-flight entry of one branch, and stop the session that it names."""
    with state_lock:
        state = inflight()
        entry = state.pop(branch, None)
        if entry is not None:
            store_json(state_path("inflight.json"), state)
    if entry is not None:
        stop_session(entry.get("session"), entry.get("session_id"), branch, entry)


def release_entity(
    entity: int, comment: str = "", delivery: str = ""
) -> list[tuple[str, InflightEntry]]:
    """Free every in-flight entry whose entity matches, and return the freed
    entries as (branch, entry) pairs. A comment of the agent login on an
    entity is the declared end of its leg, so the entry no longer blocks the
    next event of that entity. A windowed entry is the one exception (issue
    #897). The windowed route rules the interim comments of its leg, so a
    comment of the agent login names no declared end of a windowed leg. The
    interim comments are the provenance post of an owner answer, the
    readiness answers, and the owner words. The release frees the entry and
    stops no session of it, so the leg keeps its turn and posts its work
    after the comment. The branch then serves the next event beside a live
    session, the same shape as the ttl release of a windowed leg that waits
    at its park question. The standing rules still end the leg: the
    dead-session release on failed and stopped, and the ttl of a crashed
    leg. An entry with no windowed mark names no kind, so it holds the
    exception the same way, the same read as leg_is_dead and leg_is_stalled.
    The comment and its delivery name the leg
    that ended: a comment that frees a reviewer entry beside a plain entry
    and holds no verdict word requeues the reviewer event (issue 662, see
    requeue_stopped_reviewer). The research branches are no part of this
    release (issue 631, stage 2): the research leg and the worker leg of one
    issue run in parallel on their own branches, and the marked comment
    alone frees a research entry, so the closing comment of the worker never
    stops the research mid-run. A research entry whose leg posts no marked
    comment frees through the dead-session release of the sweep. The TTL
    stays the backstop for a leg that crashed without a comment. The caller
    reads the freed entries for the wake rule (issue #525): only the comment
    that releases an entry is the final comment of a leg, so only that
    comment may wake the next leg. The windowed park keeps that grammar on
    the leg that comments mid-run (issues #897 and #903): each interim
    comment that frees the entry parks it again with the windowed cause, the
    record survives every later interim comment of the leg, and the final
    comment reads the parked pair and wakes its target. The dead-session
    release of a sweep can
    free the entry of a plain leg inside the delivery window of its final
    comment (issue #612): the release parks the entry in the wake hold, and
    this read answers the parked pairs when the map holds no live entry of
    the entity, so the wake of that comment still lands. The read consumes
    the parked records of the delivery cause in every case, and a record of
    the windowed cause survives the interim comments of its leg (see
    take_wake_hold). The read stops no session of a parked pair: the release
    that parked a delivery record stopped it already, and a windowed record
    names a session that keeps its turn.
    The comment that frees a live entry may also come from a session that a
    release freed and could not stop (issue #696): the comment is the
    declared end of the successor legs of the entity as much as of the leg
    that wrote it, and no rule tells the two apart, so the release keeps its
    shape and the entity names the exception (name_stop_fail_release).
    """
    with state_lock:
        state = inflight()
        free = [
            (branch, entry)
            for branch, entry in state.items()
            if as_int(entry.get("entity")) == entity
            and not branch.startswith(RESEARCH_PREFIX)
        ]
        for branch, _ in free:
            state.pop(branch)
        if free:
            store_json(state_path("inflight.json"), state)
    held = take_wake_hold(entity, bool(free) or is_wake_command(comment))
    for branch, entry in free:
        if entry.get("windowed") is None or entry.get("windowed"):
            # a windowed leg, or an entry with no mark: the comment rules
            # no end of it, so the session keeps its turn, and the entry
            # parks for the wake of the final comment of the leg
            log.info(
                "agent comment on entity %s released branch %s, its windowed "
                "session keeps running",
                entity,
                branch,
            )
            hold_wake(entity, branch, entry, HOLD_WINDOWED)
            continue
        log.info("agent comment on entity %s released branch %s", entity, branch)
        stop_session(entry.get("session"), entry.get("session_id"), branch, entry)
    if free:
        requeue_stopped_reviewer(entity, free, comment, delivery)
        name_stop_fail_release(entity, free)
        return free
    return held


def requeue_stopped_reviewer(
    entity: int,
    freed: list[tuple[str, InflightEntry]],
    comment: str,
    delivery: str,
) -> None:
    """Queue the reviewer event again when the release stopped a reviewer
    that holds no verdict (issue 662). Two legs of one open pull request
    run at the same time: a reviewer on the review branch and a nudge on
    the head branch, two branches of one entity, so the in-flight map
    blocks neither. The closing comment of the nudge releases both entries
    and stops both sessions, a reviewer that dies mid-run posts no verdict,
    and the poll fallback re-reviews nothing after a push, so the pull
    request waits with no verdict until a person acts. The repair keys on
    the freed pairs: a plain freed entry beside a freed reviewer entry
    names a comment of another leg of the entity, so the stopped reviewer
    is collateral damage and its event queues again for the next sweep
    pass. A comment that frees the reviewer entry alone is the final
    comment of the reviewer itself, a verdict or a blocked report, and it
    requeues nothing: the eligibility needs the plain entry. The mirror case
    is the accepted duplicate of issue 880. The blocked report of the
    reviewer itself lands while a plain leg of the entity runs, and the
    release frees both entries together. No rule of the release names the
    commenter (issue #612), so the requeue fires on the final comment of
    the reviewer itself. The rerun hits the same denial, and it ends the
    strand: its own report frees the reviewer entry alone, so no
    further requeue runs. One duplicate reviewer session per plain-leg
    overlap is the bound, and the reference records the acceptance. A
    comment that holds the verdict word is the verdict whatever it frees,
    so a verdict that lands while a plain leg runs requeues nothing. The
    requeue counts
    toward no bound of its own: it queues the reviewer kind, which no
    red-gate count and no wake count reads, and every plain leg that can
    start the strand traces to a human act or to a bound, so the requeue
    adds no cycle that runs on its own. The head branch of the requeued
    event is the branch of the plain freed entry, the head branch of the
    pull request that the nudge entry held, so the sweep prepares the
    review branch on the tip it must read.
    """
    reviewers = [pair for pair in freed if pair[0].startswith(REVIEWER_PREFIX)]
    plains = [branch for branch, _ in freed if not branch.startswith(REVIEWER_PREFIX)]
    if not reviewers or not plains or is_verdict_comment(comment):
        return
    branch = reviewers[0][0]
    head = plains[0]
    log.info(
        "the comment on entity %s stopped the reviewer of branch %s with no "
        "verdict, requeue its event",
        entity,
        branch,
    )
    enqueue(
        delivery + "-requeue" if delivery else f"review-requeue-{entity}",
        "reviewer",
        entity,
        branch,
        None,
        "release stopped a reviewer that holds no verdict",
        head,
    )


def release_research(entity: int) -> list[tuple[str, InflightEntry]]:
    """Free the in-flight entries of the research branches of one entity
    (issue 631, stage 2), and return the freed entries as (branch, entry)
    pairs. The research mark routes here: a comment of the agent login that
    begins with the mark is the record of a research leg or the verdict of
    its adversarial review, and it declares the end of that leg alone. The
    plain entries of the entity stay, so the worker leg of the same issue
    keeps its slot and its session whatever the research side posts. The
    wake hold answers nothing here: a parked pair of a dead research session
    belongs to the wake rule, and the mark starts no wake. The marked comment
    that frees an entry may also come from a session that a release freed and
    could not stop (issues #696 and 709): no rule tells the late marked
    comment of a released session from the genuine record or verdict of the
    leg that holds the entry, so the release keeps its shape and the entity
    names the exception (name_stop_fail_release).
    """
    with state_lock:
        state = inflight()
        free = [
            (branch, entry)
            for branch, entry in state.items()
            if as_int(entry.get("entity")) == entity
            and branch.startswith(RESEARCH_PREFIX)
        ]
        for branch, _ in free:
            state.pop(branch)
        if free:
            store_json(state_path("inflight.json"), state)
    for branch, entry in free:
        log.info("marked comment on entity %s released branch %s", entity, branch)
        stop_session(entry.get("session"), entry.get("session_id"), branch, entry)
    if free:
        name_stop_fail_release(entity, free)
    return free


def research_record_comment(number: int, delivery: str) -> None:
    """Route the marked comment of the agent login on one entity (issue 631,
    stage 2): the research leg posted its record, or the adversarial review
    posted its verdict. The mark frees the research entries of the entity,
    and each freed entry of the research kind starts one adversarial review
    inside the breed bound. A freed entry of the review kind chains nothing,
    so the verdict ends its own thread and the person reads record and
    verdict as the last words. The eligibility rides the freed entry, the
    same rule as the wake: a marked comment that frees no research entry
    starts nothing, so a stray mark of a confused leg stays quiet.
    """
    for branch, entry in release_research(number):
        if str(entry.get("kind") or "") != "research":
            continue
        if not breed_allowed(number):
            return
        cause = (
            f"The research record of issue {number} started this adversarial "
            "review. Attack each approach of the record comment of this issue: "
            "name what breaks it, what it costs, and what it misses, and post "
            "one verdict comment that begins with the research mark."
        )
        if enqueue(
            delivery + "-review",
            "research-review",
            number,
            branch,
            None,
            "research record comment",
            cause=cause,
        ):
            breed_count(number)


def name_stop_fail_release(entity: int, freed: list) -> None:
    """One comment on the entity of a release that ran under a recorded stop
    failure (issue #696): a comment of the agent login released in-flight
    entries of the entity, and the comment may come from a released session
    whose stop failed, not from the legs that held the entries. The release
    stopped the session of each freed branch, so a leg can have lost its turn
    here, and the comment names that exception, so no successor stops
    silently. The comment starts with the mark of the failed stop, so the
    self-trigger rule of its own delivery releases nothing. The read skips a
    record whose session sits among the freed entries: the release that wrote
    that record freed the failed session itself, and the exception names a
    successor of it, not the failed session. A record past the window answers
    nothing, and the read prunes the expired records of every entity.
    """
    stopped = {str(entry.get("session_id") or "") for _, entry in freed}
    records = [
        record
        for record in stop_fail_records(entity)
        if str(record.get("session_id") or "") not in stopped
    ]
    if not records:
        return
    failed = "; ".join(
        f"{record.get('session_id')} of branch {record.get('branch')}"
        for record in records
    )
    branches = ", ".join(sorted(branch for branch, _ in freed))
    body = (
        STOPFAIL_MARK
        + f"{failed} failed earlier. A comment of the agent login on entity "
        f"{entity} released the in-flight entries of the branches {branches}, and "
        "the comment may come from that released session, not from the legs that "
        "held the entries. The release stopped the session of each freed branch, so "
        "a leg can have lost its turn here. Check the released session before you "
        "trust the work of the freed branches."
    )
    log.error("a release of entity %s ran under a failed stop: %s", entity, body)
    post_comment(entity, body)


def background_sessions(entry: InflightEntry | None = None) -> list[tuple[str, str]]:
    """The background sessions of the user, as (id, name) pairs, read with
    `claude agents --json`. The stop of a release names the recorded id of
    its session (issue #208), so this read serves only the fallback for an
    in-flight entry that predates the id: it bridges the session name that
    an old spawn envelope recorded and the stop call that ends the session
    (issue #144). An entry of the tier names the config directory of its
    leg, and the listing runs against that harness instance (claude_env).
    """
    try:
        result = subprocess.run(
            [CLAUDE, "agents", "--json"],
            capture_output=True,
            text=True,
            timeout=60,
            env=claude_env(entry),
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("could not list the background sessions: %s", err)
        return []
    if result.returncode != 0:
        log.info(
            "claude agents --json answered %s: %s",
            result.returncode,
            (result.stderr or "").strip()[:200],
        )
        return []
    try:
        listed = json.loads(result.stdout or "")
    except ValueError:
        log.warning("claude agents --json printed no json")
        return []
    if not isinstance(listed, list):
        log.warning("claude agents --json printed no list")
        return []
    pairs = []
    for entry in listed:
        if not isinstance(entry, dict) or entry.get("kind") != "background":
            continue
        session_id = str(entry.get("id") or "")
        name = str(entry.get("name") or "")
        if session_id and name:
            pairs.append((session_id, name))
    return pairs


def session_states(entry: InflightEntry | None = None) -> dict[str, str] | None:
    """The state words of every background session, as one id-to-word mapping
    read with `claude agents --json --all`, or None when the listing fails.
    The claim-time read flattens a listing that names no session of the map
    into the empty word (session_state), which holds the entry, and the
    dead-session walk of the sweep needs the difference: a listing that
    succeeds and names no session of a windowed entry names a session that
    ended and left the listing, while a listing that fails names nothing and
    must hold the entry, the same rule as the claim-time read. The entry
    names the config directory of its leg under the tier, and the listing
    runs against that harness instance (claude_env).
    """
    try:
        result = subprocess.run(
            [CLAUDE, "agents", "--json", "--all"],
            capture_output=True,
            text=True,
            timeout=60,
            env=claude_env(entry),
        )
    except (OSError, subprocess.SubprocessError) as err:
        log.warning("could not list the sessions for the liveness read: %s", err)
        return None
    if result.returncode != 0:
        log.info(
            "claude agents --json --all answered %s: %s",
            result.returncode,
            (result.stderr or "").strip()[:200],
        )
        return None
    try:
        listed = json.loads(result.stdout or "")
    except ValueError:
        log.warning("claude agents --json --all printed no json")
        return None
    if not isinstance(listed, list):
        log.warning("claude agents --json --all printed no list")
        return None
    words: dict[str, str] = {}
    for item in listed:
        if not isinstance(item, dict):
            continue
        listed_id = str(item.get("id") or "")
        if listed_id:
            words[listed_id] = str(item.get("state") or "")
    return words


def session_state(session_id: str, entry: InflightEntry | None = None) -> str:
    """The state word of one background session, read with
    `claude agents --json --all`. The listing of the harness names one state
    word per background session — `working`, `blocked`, `done`, `failed`, or
    `stopped` — and the harness docs name this listing the supported way to
    read the state of a session from a script (code.claude.com/docs, agent
    view, List sessions as JSON). The `--all` form keeps sessions whose task
    ended in the listing, so a dead leg stays readable. A call that fails,
    prints no JSON list, or names no matching entry answers "", and the
    caller treats "" as unknown: a failed read must not release a live leg.
    The entry names the config directory of its leg under the tier, and the
    listing runs against that harness instance (claude_env).
    """
    words = session_states(entry)
    if words is None:
        return ""
    return words.get(session_id, "")


def stop_session(
    session, session_id, branch: str, entry: InflightEntry | None = None
) -> None:
    """Stop the background session of a finished leg. The spawn envelope
    recorded the id that `claude --bg` printed, and `claude stop` takes that
    id, so the release stops that one session and no other: a stopped
    session stays listed under its name for about an hour (verified live,
    issue #93), so the name of a re-looped leg can name two sessions and a
    name lookup can stop the wrong one (issue #208). An entry without an id
    predates the envelope change, so its name is resolved through
    `claude agents --json` and every listed background session under it is
    stopped (issue #144): `claude stop` accepts no name, and a release that
    failed before that rule can have left a second session under the same
    name. `claude stop` keeps the conversation, so the owner can still
    resume it. A name that no listed session holds needs no stop: that
    session ended already. The entry of the tier names the harness instance
    of the leg, so both the stop and the fallback listing reach it, and the
    release ends the sandbox half of the leg after the session stopped
    (teardown_leg_runtime). A stop that fails leaves its session live, and
    the failed stop names itself on the entity of the leg (report_stop_fail,
    issue #696).
    """
    if session_id:
        ids = [str(session_id)]
    elif session:
        ids = [
            listed_id
            for listed_id, name in background_sessions(entry)
            if name == str(session)
        ]
        if not ids:
            log.info(
                "no background session named %s for branch %s, nothing to stop",
                session,
                branch,
            )
            teardown_leg_runtime(entry, branch)
            return
    else:
        teardown_leg_runtime(entry, branch)
        return
    for listed_id in ids:
        stop_by_id(listed_id, branch, entry)
    teardown_leg_runtime(entry, branch)


def report_stop_fail(
    session_id: str,
    branch: str,
    entry: InflightEntry | None = None,
    reason: str = "",
) -> None:
    """Name one released session whose stop failed (issue #696): the journal
    holds the failure, the entity of the leg holds the mark, and the state
    holds the record. The mark names the session, the branch, and the entity,
    so a person reading the entity sees the exposure before the session acts:
    the session can finish its turn at the timeout of its hung call and post
    its final comment, and that comment releases the in-flight entries of the
    entity like every comment of the agent login. The mark starts with
    STOPFAIL_MARK, so the self-trigger rule of its own delivery releases
    nothing. An entry that names no entity comments nothing and records
    nothing: the journal alone holds the failure, the same shape as the stall
    report.
    """
    entity = as_int((entry or {}).get("entity"))
    log.error(
        "the stop of session %s of branch %s failed, the session stays live: %s",
        session_id,
        branch,
        reason,
    )
    if entity is None:
        return
    record_stop_fail(entity, session_id, branch, reason)
    body = (
        STOPFAIL_MARK
        + f"{session_id} of branch {branch} failed: {reason}. The dispatcher "
        f"released the in-flight entry of entity {entity} and could not stop the "
        "session, so it can still finish its turn and comment here. Such a comment "
        "releases the in-flight entries of this entity like every comment of the "
        "agent login, and the dispatcher names each release here while the record "
        f"lives {STOPFAIL_HOLD // 60} minutes. Stop the session by hand with "
        f"claude stop {session_id}."
    )
    post_comment(entity, body)


def stop_by_id(
    session_id: str, branch: str, entry: InflightEntry | None = None
) -> None:
    """Stop one background session by its recorded id. A stop that fails
    leaves the session live, and the release that called the stop is done
    with the entry either way, so the failure names itself on the entity of
    the leg (report_stop_fail, issue #696): a session that stays live can
    still finish its turn and comment on its entity, and the entity names the
    release that such a comment causes.
    """
    try:
        result = subprocess.run(
            [CLAUDE, "stop", session_id],
            capture_output=True,
            text=True,
            timeout=60,
            env=claude_env(entry),
        )
    except (OSError, subprocess.SubprocessError) as err:
        report_stop_fail(session_id, branch, entry, f"claude stop did not run: {err}")
        return
    if result.returncode != 0:
        report_stop_fail(
            session_id,
            branch,
            entry,
            "claude stop answered "
            + str(result.returncode)
            + ": "
            + (result.stderr or "").strip()[:200],
        )


def record_link(pr: int, issue) -> None:
    """Record the issue number of one pull request in the link map of the loop."""
    with state_lock:
        links: LinkState = load_json(state_path("links.json"), {})
        links[str(pr)] = issue
        store_json(state_path("links.json"), links)


# the borrows of the sibling modules, bound after every definition above:
# the routers of the loop call each other in cycles, so a borrow at the top
# of the module body would read a partially initialized sibling
from events import (  # noqa: E402
    RESEARCH_PREFIX,
    REVIEWER_PREFIX,
    breed_allowed,
    breed_count,
    enqueue,
    is_verdict_comment,
    is_wake_command,
    post_comment,
)
from wake import (  # noqa: E402
    HOLD_WINDOWED,
    STOPFAIL_MARK,
    STOPFAIL_HOLD,
    hold_wake,
    record_stop_fail,
    stop_fail_records,
    take_wake_hold,
)
