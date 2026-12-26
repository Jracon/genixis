"""The record types of the state directory of the dispatcher.

One TypedDict per JSON record that the state directory holds, plus the
spawn envelope and the two dicts of the leg runtime that the spawn reads
and writes beside it. Each type names the shape that the writers of the
package build and the readers parse, so a first-contact reader
learns each shape from one file instead of reverse engineering the
writers.

A record type changes no byte at run time: a TypedDict is a plain dict,
every key is optional (total=False), and a record that the dispatcher
loaded from disk can predate a field, so each site keeps its defensive
.get() reads. The dispatcher imports these names and writes them into
the annotations of each load and store site of the state directory, and
the JSON files keep the exact fields they hold today.
"""

from __future__ import annotations

from typing import TypedDict


class EventRecord(TypedDict, total=False):
    """One queued spawn order: the record of events/, processed/, and failed/."""

    branch: str
    cause: str
    delivery: str
    entity: int
    head_branch: str
    issue: int | None
    kind: str
    reason: str
    received: int
    superseded: bool
    superseded_by: str
    windowed: bool


class InflightEntry(TypedDict, total=False):
    """One running leg of inflight.json: the branch is the key of the record."""

    config_dir: str
    entity: int
    kind: str
    session: str
    session_id: str
    since: int
    superseded_deliveries: list[str]
    units: list[str]
    windowed: bool


class SessionRecord(TypedDict, total=False):
    """One branch of sessions.json: the transcript a later leg of the branch
    resumes, whether the background isolation switch reached its session
    (issue 823), and the plan the session ran under (issue 996).
    """

    config_dir: str
    isolation_switch: bool
    plan: str
    uuid: str
    windowed: bool
    worktree: str


class LabelRecord(TypedDict, total=False):
    """One issue of labels.json: the label state that the edge diff reads."""

    labels: list[str]


class RedgateEntry(TypedDict, total=False):
    """One pull request of redgate.json: the spent bound of the red gate."""

    escalated: bool
    nudges: int
    sha: str


class WakegateEntry(TypedDict, total=False):
    """One entity pair of wakegate.json: the spent bound of the wake."""

    escalated: bool
    wakes: int


class BreedgateEntry(TypedDict, total=False):
    """One entity of breedgate.json: the spent bound of the chained starts."""

    escalated: bool
    starts: int


class WakeholdRecord(TypedDict, total=False):
    """One parked entry of wakehold.json: a freed entry kept for the comment
    of its leg. The cause names the release that parked it: the delivery race
    of a dead session, or the windowed leg whose final comment sits behind
    its interim comments (issues #612 and #897).
    """

    branch: str
    cause: str
    entity: int
    entry: InflightEntry
    since: int


class StopfailRecord(TypedDict, total=False):
    """One released session of stopfail.json whose stop failed."""

    branch: str
    reason: str
    session_id: str
    since: int


class PaceRecord(TypedDict, total=False):
    """The whole of pace.json: the time of the last spawn attempt."""

    last: float


class PollCiSeen(TypedDict, total=False):
    """One pull request of the ci map of the cursor: the last head sha it saw red or green."""

    sha: str


class PollCursorRequired(TypedDict):
    """The keys every cursor file holds: the id cursors of the issues and
    the queued reviews. A file that lacks them predates the first poll of
    this code, and the poll reads them straight, so the type names them
    required.
    """

    issues: dict[str, int]
    prs: list[str]


class PollCursor(PollCursorRequired, total=False):
    """The whole of poll-cursor.json: the id cursors, the queued reviews,
    the ci map, and the open pull requests of the last pass. The ci, prc,
    and open_prs keys arrived after the first deployment, so a loaded
    cursor can hold none of them until the poll fills each.
    """

    ci: dict[str, PollCiSeen]
    open_prs: dict[str, str]
    prc: dict[str, int]


class MergeRecord(TypedDict, total=False):
    """One merged pull request of merges.json: the observation that closes
    every after-merge edge and every stacked-on edge of the issue that the
    body of the pull request names (issue 1006, stage 2). The pull request
    number is the key of the record.
    """

    head: str
    issue: int


class EnvelopeData(TypedDict, total=False):
    """The data half of one spawn envelope: the session of the spawned leg."""

    session: str
    session_id: str
    session_uuid: str
    worktree: str


class EnvelopeError(TypedDict, total=False):
    """The error half of one spawn envelope."""

    code: int
    message: str


class EnvelopeMeta(TypedDict, total=False):
    """The meta half of one spawn envelope: the true exit code of the unit."""

    exit_code: int


class SpawnEnvelope(TypedDict, total=False):
    """The JSON answer of one spawn: data, error, and meta."""

    data: EnvelopeData
    error: EnvelopeError
    meta: EnvelopeMeta


class LegRuntimeBase(TypedDict):
    """The keys every leg runtime holds: the state directory of the branch,
    the harness config directory, and the agent socket. The prepare of the
    runtime writes all three.
    """

    agent_socket: str
    base: str
    config_dir: str


class LegRuntime(LegRuntimeBase, total=False):
    """The per-leg state of one sandboxed branch, built before its unit
    starts. The units key names the template instances the spawn started,
    and it joins the record after the first start.
    """

    units: list[str]


class SpawnRequest(TypedDict, total=False):
    """The request file of one spawn: the argv and env that the leg unit execs."""

    argv: list[str]
    env: dict[str, str]


InflightState = dict[str, InflightEntry]
SessionsState = dict[str, SessionRecord]
LabelsState = dict[str, LabelRecord]
RedgateState = dict[str, RedgateEntry]
WakegateState = dict[str, WakegateEntry]
BreedgateState = dict[str, BreedgateEntry]
StopfailState = dict[str, list[StopfailRecord]]
WakeholdState = list[WakeholdRecord]
LinkState = dict[str, int | None]
MergeState = dict[str, MergeRecord]
