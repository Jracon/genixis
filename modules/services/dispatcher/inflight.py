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
# the quiet bound of the dead-session walk (issue 831): the seconds that an
# entry must sit past its spawn before the walk of the sweep may release it as
# a dead session. The bound covers the race of a fresh death: the listing of
# the harness can lag the envelope of a spawn that just started. The ended
# turn of a plain entry does not wait for this bound (IDLE_GRACE below).
# The knob is read at import time, like every knob of this module
DEAD_GRACE = int(os.environ.get("DISPATCHER_DEAD_GRACE", str(10 * 60)))
# the settle bound of an ended turn (issue 1075): the seconds that the spawn
# of a plain entry and the last transcript write of its session must both lie
# in the past before an idle session releases the entry. A session can list
# idle for a moment before its first turn, and between the end of a background
# task and the turn that reads its result. The sweep timer passes each
# minute, so a bound below one minute releases on the first or the second pass.
# The knob is read at import time, like every knob of this module
IDLE_GRACE = int(os.environ.get("DISPATCHER_IDLE_GRACE", "30"))


def inflight() -> InflightState:
    """The in-flight entries of the loop, one record per running branch."""
    state: InflightState = load_json(state_path("inflight.json"), {})
    return state


def claim_slot(branch: str) -> bool:
    """True when a leg may start on the branch. An entry younger than the
    TTL blocks the spawn while its session lives: the sweep asks the harness
    for the state of the recorded session once, and a session that the
    harness reports ended releases its entry at once, before the TTL (issue
    #605), a plain session that ended its turn releases its entry past the
    settle bound (issue 1075), and a plain session that reports working with
    no progress past the stall grace releases its entry with one comment on its entity (issue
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
    if leg_is_dead(entry, state) or leg_ended_turn(entry, branch, state):
        log.info(
            "the session of branch %s ended with no wake label, release it",
            branch,
        )
        release_inflight(branch)
        return True
    if leg_is_stalled(entry, branch, state):
        report_stalled_leg(branch, entry)
        release_inflight(branch)
        return True
    return False


def leg_is_dead(entry: InflightEntry, state: str) -> bool:
    """True when the state word of the session of one in-flight entry names
    it ended (issue #605). The caller reads the state word once for the dead,
    the ended-turn, and the stall rules together, and passes the empty word
    for an entry with no session id. A plain leg ends with the turn, so
    `done`, `failed`, and `stopped` all name a leg that will post no comment.
    The word `idle` is the rule of leg_ended_turn. A windowed leg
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


def leg_ended_turn(entry: InflightEntry, branch: str, state: str) -> bool:
    """True when the session of one plain in-flight entry ended its turn and
    the settle bound passed (issue 1075). The harness keeps such a session in
    the listing with the state `working` or `blocked`, and session_states
    answers the word `idle` for it. A windowed entry and an entry with no
    windowed mark hold, because a windowed leg waits for a person between two
    turns. A transcript that the read cannot find answers no progress, so the
    entry holds, the same rule as the stall.
    """
    if state != "idle" or entry.get("windowed") is not False:
        return False
    wrote = session_progress(branch)
    if wrote <= 0:
        return False
    return time.time() - max(wrote, float(entry.get("since") or 0)) >= IDLE_GRACE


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
        f"The leg session {entry.get('session_id')} of branch {branch} {stalled}, past the stall "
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
    wake label of the leg carries still shows on the thread and the board. The
    comment names the session, the branch, the state evidence of the listing,
    and the act of the dispatcher, and it names the start labels of a person
    as the restart route, because the release alone starts no leg. The caller
    runs the comment after the state change, and a comment of the agent login
    frees nothing (issue 1042, landing 2), so the report needs no skip rule
    of its own. An entry that names no entity comments nothing: the journal
    alone holds the death, the same shape as the stall report.
    """
    entity = as_int(entry.get("entity"))
    session_id = str(entry.get("session_id") or "")
    word = state or "no state word, and the listing names no session of the entry"
    body = (
        f"The windowed leg session {session_id} of branch {branch} ended with no wake label: the "
        f"listing of the harness answers {word}. {act} The park rule of a "
        "windowed leg waits on a live session, so the branch serves the next "
        "event and the board names no dead wait. Restart the thread with the "
        "ready status of its issue when the work must continue."
    )
    log.error("windowed leg died: %s", body)
    if entity is not None:
        post_comment(entity, body)


def release_dead_sessions() -> None:
    """One pass of the dead-session walk over the in-flight map (issue 831,
    generalized by issue 1042, landing 2): each entry past the quiet bound
    whose session ended leaves the map, so a held entry whose session is gone
    holds no branch and no board wait. A plain entry whose session ended its
    turn leaves past the settle bound of leg_ended_turn, inside the quiet
    bound too (issue 1075): the listing names that session, so no listing lag
    is in play. A windowed entry leaves with one
    comment on its entity, the forge signal that the owner ruled: the park
    wait of a windowed leg reads `done`, so the walk holds it on that word
    and frees on `failed` and `stopped`. A plain entry leaves in silence
    through release_inflight, the same release the claim-time read applies
    when the next event of its branch arrives: `done`, `failed`, and
    `stopped` all name a plain leg that set no wake label, the leg-end rule
    that issue 1012 named and issue 1042 moved here. Beside the ended turn,
    the walk holds an entry on every state word that names no end, the same
    read as leg_is_dead, and a listing that fails holds the entry, so the TTL
    stays the backstop. The quiet bound (DEAD_GRACE) keeps a fresh windowed
    or unmarked entry out of the walk. It also holds a fresh plain entry
    against every release but the ended turn, so a listing that lags the
    envelope of a spawn releases nothing. An entry
    with no session id names no session to read, and an entry with no
    windowed mark names no kind, so the claim-time shape and the TTL hold
    both. The release of a windowed entry stops no session: the session
    ended on its own, and a stop of an id that no listing names would fail
    and post the stop-fail comment on the entity. The teardown still ends
    the sandbox half of the leg.
    """
    for branch, entry in list(inflight().items()):
        session_id = str(entry.get("session_id") or "")
        if not session_id:
            continue
        try:
            quiet = time.time() - float(entry.get("since") or 0) >= DEAD_GRACE
        except (TypeError, ValueError):
            quiet = False
        if not quiet and entry.get("windowed") is not False:
            continue
        words = session_states(entry)
        if words is None:
            continue
        state = words.get(session_id)
        if not leg_ended_turn(entry, branch, state or "") and (
            not quiet or (state is not None and not leg_is_dead(entry, state))
        ):
            continue
        if entry.get("windowed") is True:
            log.info(
                "the windowed session of branch %s ended with no wake label, "
                "release its entry and signal the entity",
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
            report_dead_windowed(
                branch,
                entry,
                state or "",
                "The dispatcher released the in-flight entry of the branch, ended "
                "the sandbox of the leg, and stopped no session.",
            )
            continue
        if entry.get("windowed") is False:
            log.info(
                "the plain session of branch %s ended with no wake label, "
                "release its entry",
                branch,
            )
            release_inflight(branch)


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
    entity: int, kinds: tuple[str, ...] = ("research", "reviewer", "plain")
) -> list[tuple[str, InflightEntry]]:
    """Free the in-flight entries of one entity whose branch class sits in
    kinds, stop the session of each freed entry, and return the freed
    entries as (branch, entry) pairs. The branch class reads the prefix:
    research branches, reviewer branches, and every other branch of a leg.
    A comment of the agent login frees nothing (issue 1042, landing 2): the
    comment is the record voice of the loop, and the declared end of a leg
    is its wake label, whose consume calls this read with the class that
    the wake names. A research wake frees the research entries alone, so
    the worker leg of the same issue keeps its slot and its session
    whatever the research side posts. A verdict wake frees the reviewer
    entry alone, so a nudge that still works on the head branch keeps its
    turn: no collateral stop exists any more, and the requeue of issue 662
    lost its trigger with the comment-keyed release. A handoff wake frees
    the plain entries. The dead-session walk, the stall rule, and the ttl
    stay the ends of every leg that posts no wake label, and the closure of
    a pull request releases both of its entries through release_inflight.
    """
    with state_lock:
        state = inflight()
        free = [
            (branch, entry)
            for branch, entry in state.items()
            if as_int(entry.get("entity")) == entity and branch_class(branch) in kinds
        ]
        for branch, _ in free:
            state.pop(branch)
        if free:
            store_json(state_path("inflight.json"), state)
    for branch, entry in free:
        log.info("the wake consume on entity %s released branch %s", entity, branch)
        stop_session(entry.get("session"), entry.get("session_id"), branch, entry)
    return free


def branch_class(branch: str) -> str:
    """The class of one branch of the loop: research, reviewer, or plain.
    The wake consume frees by class, and the class reads the prefix of the
    branch alone, so no entry carries a class field that can drift from the
    branch it sits on.
    """
    if branch.startswith(RESEARCH_PREFIX):
        return "research"
    if branch.startswith(REVIEWER_PREFIX):
        return "reviewer"
    return "plain"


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

    The listing also names a status for a session whose process runs. A
    session that ended its turn keeps the state `working` or `blocked` and
    reads the status `idle`, so this read answers the word `idle` for that
    pair (issue 1075). The harness lists a running model call, a subagent, a
    background shell, and a monitor as `busy`, and a prompt as `waiting`
    (read in the listing code of Claude Code 2.1.337).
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
            word = str(item.get("state") or "")
            if word in ("working", "blocked") and item.get("status") == "idle":
                word = "idle"
            words[listed_id] = word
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
    holds the failure, and the entity of the leg holds the mark. The mark
    names the session, the branch, and the entity, so a person reading the
    entity sees the exposure before the session acts: the session can finish
    its turn at the timeout of its hung call and post its final comment, and
    a comment of the agent login frees nothing (issue 1042, landing 2), so
    the mark names the hand stop alone. An entry that names no entity
    comments nothing: the journal alone holds the failure, the same shape as
    the stall report.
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
    body = (
        f"The stop of the leg session {session_id} of branch {branch} failed: {reason}. The dispatcher "
        f"released the in-flight entry of entity {entity} and could not stop the "
        "session, so it can still finish its turn and comment here. A comment "
        "of the agent login frees nothing (issue 1042, landing 2): the comment "
        "is the record voice of the loop, and the sweep frees the entry of a "
        "session that ended. Stop the session by hand with "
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
    post_comment,
)
