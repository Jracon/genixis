"""The session record of the branches (issue #524).

One record per branch in sessions.json. It holds the latest transcript
UUID of the leg of the branch, the worktree it runs in, and under the
sandbox tier the config directory that holds the transcript. The record
survives the release of the in-flight entry, so a later leg of the branch
can resume the session. The cursor record of the branch (issue 1042,
landing 3) sits in cursors.json beside it: the highest comment id that a
spawn of the branch served, the read line of the wake prompt.
"""

from __future__ import annotations

import re
from pathlib import Path

from common import load_json, state_lock, state_path, store_json
from records import CursorsState, SessionsState


def branch_sessions() -> SessionsState:
    """The session records of the branches, one record per branch."""
    state: SessionsState = load_json(state_path("sessions.json"), {})
    return state


def branch_cursor(branch: str) -> int:
    """The highest comment id that a spawn of this branch has served (issue
    1042, landing 3), or 0 when no spawn of the branch served a comment. The
    comment ids of the forge are one sequence of the repository, so one id
    per branch covers the issue and the pull request of the thread alike.
    The record survives the release of the in-flight entry and the end of
    the session, like the session record beside it, so the wake prompt of
    the next leg of the branch reads it whatever ended the prior leg.
    """
    state: CursorsState = load_json(state_path("cursors.json"), {})
    value = state.get(branch)
    return value if isinstance(value, int) and value > 0 else 0


def record_cursor(branch: str, served: int) -> None:
    """Write the cursor of one branch after a spawn that served comments
    (issue 1042, landing 3). The caller runs this only for a spawn that
    answered, so a spawn that fails writes nothing and the next wake serves
    the same comments again. An id that names no growth, 0 and every id at
    or below the record, writes nothing: a wake that served no message
    leaves the cursor where it was.
    """
    if served <= 0:
        return
    with state_lock:
        state: CursorsState = load_json(state_path("cursors.json"), {})
        record = state.get(branch)
        if isinstance(record, int) and record >= served:
            return
        state[branch] = served
        store_json(state_path("cursors.json"), state)


def record_session(
    branch: str,
    uuid: str,
    worktree: str,
    windowed: bool,
    runtime=None,
    plan: str = "",
) -> None:
    """Write the session record of one branch (issue #524). The record holds
    the latest transcript UUID of the branch, the worktree it runs in, and
    whether a windowed leg holds it. The record is loop mechanics state in
    the family of inflight.json and redgate.json, beside links.json. It
    survives the release of the in-flight entry, so a later leg of the
    branch can resume the session. An envelope without a uuid gives no
    resume handle. The entry of the branch then ends, because the record
    keeps only the latest transcript, and a stale entry would resume a
    session older than the work of a whole leg. The record also carries the
    config directory of the tier, so a resume reads the transcript from the
    harness instance of the leg. The record marks whether the background
    isolation switch reached the session (issue 823): a plain headless
    spawn of this dispatcher starts its session under the switch, and a
    windowed spawn starts none. A record without the mark resumes nothing,
    so no resume writes the mark over a session that lacks it. The record
    names the plan of the session too (issue 996), the label plan or the
    environment knob that the spawn resolved. No code compares the plan
    any more (issue 1042, landing 4): the field names what the recorded
    session runs under, a fact a person reads in the state file.
    """
    with state_lock:
        state = branch_sessions()
        if uuid:
            state[branch] = {
                "uuid": uuid,
                "windowed": windowed,
                "worktree": worktree,
                "isolation_switch": not windowed,
                "plan": plan,
            }
            if isinstance(runtime, dict) and runtime.get("config_dir"):
                state[branch]["config_dir"] = runtime["config_dir"]
            else:
                state[branch].pop("config_dir", None)
        else:
            state.pop(branch, None)
        store_json(state_path("sessions.json"), state)


def transcript_path(worktree: str, uuid: str, config_dir: str = ""):
    """The path of the transcript of one session, or None when no path can
    be derived. The transcripts of a working directory sit at
    ~/.claude/projects/<name>/<session-id>.jsonl. Here <name> is the path
    with every non-alphanumeric character as a hyphen (the harness docs,
    Where transcripts are stored, and the same rule as TranscriptExists of
    the project tool). A leg of the tier holds its transcripts under the
    config directory of its branch, so that root replaces the home of the
    user. A name over 200 characters takes a truncated form with a hash
    suffix. This function does not derive that form: it returns None, and
    the caller treats the transcript as absent.
    """
    if not worktree or not uuid:
        return None
    name = re.sub(r"[^A-Za-z0-9]", "-", worktree)
    if not 0 < len(name) <= 200:
        return None
    root = Path(config_dir) if config_dir else Path.home() / ".claude"
    return root / "projects" / name / (uuid + ".jsonl")


def transcript_exists(worktree: str, uuid: str, config_dir: str = "") -> bool:
    """True when the harness holds the transcript of one session. A
    transcript that the 30-day cleanup removed returns False.
    """
    path = transcript_path(worktree, uuid, config_dir)
    if path is None:
        return False
    try:
        return path.is_file()
    except OSError:
        return False


def session_progress(branch: str) -> float:
    """The mtime of the transcript of the recorded session of one branch, or
    0.0 when no transcript can be read (issue #665). The harness appends to
    the transcript as the session works, so the mtime is the last progress
    the harness wrote. The stall grace of claim_slot reads it as the
    progress signal. The record of the branch (sessions.json, issue #524)
    holds the transcript UUID, the worktree, and the config directory of
    the tier, so the read derives the same path the resume reads. An entry
    that predates the record, and a transcript that the 30-day cleanup
    removed, return 0.0. The caller treats that as no readable progress:
    the grace judges nothing, and the ttl stays the backstop.
    """
    record = branch_sessions().get(branch)
    if not isinstance(record, dict):
        return 0.0
    path = transcript_path(
        str(record.get("worktree") or ""),
        str(record.get("uuid") or ""),
        str(record.get("config_dir") or ""),
    )
    if path is None:
        return 0.0
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def resume_uuid(branch: str) -> str:
    """The UUID that a worker, nudge, or refinement leg of this branch
    resumes, or "". A record exists only after a spawn of the branch
    returned its envelope
    (issue #524). A record of a windowed leg resumes nothing: a resumed
    session keeps its launch flags. The waiting mode of a windowed launch
    would hang an unattended leg that the owner does not watch. A record
    whose transcript is gone resumes nothing, so the leg starts fresh with
    the full brief. A record whose session started without the background
    isolation switch resumes nothing too (issue 823). A resumed session
    keeps the launch state of its recording, the switch included. No
    carrier of a new spawn reaches that state. The leg then starts fresh,
    and its record carries the mark.

    The plan of the new spawn guards nothing (issue 1042, landing 4). A
    record whose plan differs resumes anyway. The spawn passes the
    recorded uuid with the new flags, and the harness starts a copy of
    the session. The copy keeps the whole conversation under the new
    setting. The envelope of the copy names its own uuid, and the record
    of the branch takes it (spool.py, spawned_event_record). The record
    then names the id of the copy and the plan it runs under. The copy
    loses the prompt cache, the cost of the carry. A record that names no
    plan predates the field and resumes the same way.
    """
    entry = branch_sessions().get(branch)
    if not isinstance(entry, dict):
        return ""
    uuid = str(entry.get("uuid") or "")
    if (
        entry.get("windowed")
        or not entry.get("isolation_switch")
        or not transcript_exists(
            str(entry.get("worktree") or ""), uuid, str(entry.get("config_dir") or "")
        )
    ):
        return ""
    return uuid
