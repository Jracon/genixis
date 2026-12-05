#!/usr/bin/env python3
"""The dispatcher of the factory loop (issue #74, phase 4; issue #83).

One program, five entry points:

    dispatcher.py serve   the webhook receiver of the dev user on services
    dispatcher.py run     one pass over the event spool (spawn legs)
    dispatcher.py poll    the tea fallback: read gated issues, then run
    dispatcher.py prompt  print the brief of one leg, and start no leg
    dispatcher.py release free the in-flight entry of one branch at once

Vocabulary of the loop, one line per term. The reference beside this file
holds the full rule that each term serves:

    delivery        one webhook request of the forge, named by its id
    entity          one issue or pull request of the forge, by number
    event           one queued spawn order, one JSON file of events/
    leg             one agent session of the loop on one branch
    worker          the leg that works an issue and opens a pull request
    reviewer        the leg that reads a pull request and posts a verdict
    nudge           the leg that continues the open pull request of a branch
    refinement      the leg that works the brief of an issue, and writes no code
    research        the leg that records approaches of a brief, and writes no code
    research review the leg that attacks the approaches of a research record
    spawn           the start of one leg through project spawn --headless
    sweep           one pass of the run entry point over the event spool
    poll            the timed fallback that reads the forge with tea
    in-flight       the record that names the leg that holds a branch
    release         the act that frees the in-flight entries of an entity
    supersede       the recording of a delivery that a pending event displaced
    wake            the /wake first word of a final comment, with one target
    wake bound      the per-pair limit of agent wakes before a human act
    wake hold       the parked entry of a dead session, kept for its comment
    breed bound     the per-entity limit of agent-chained transitions
    red gate        a failed machine gate on the head of an open ai/ pull
    stall report    the comment that names a leg with no transcript write
    stop-fail       the comment that names a session that a stop could not end
    status labels   the status/ family: rough, ask, ready, report, verified
    ask status      the label that names a wait for a human answer
    needs-owner     the label that marks a thread that a person must act on
    readiness gate  the check of the six Readiness lines before a worker
    windowed        the leg kind whose prompts a person answers in the view
    serving trunk   the base branch of a leg, named by the clone config
    envelope        the JSON answer of a spawn, with its exit code
    self-trigger    the rule that a comment of the agent login starts no leg
    pace            the spacing floor of one spawn attempt per sweep pass
    state directory the home of every JSON record this program reads

A citation names where its fact lives: issue #N resolves on the issues of
the forge of this repository, and machine decision N resolves in the
numbered Machine decisions section of the README beside this file.

The receiver only verifies, filters, and enqueues an event file. The run
pass turns each event into one leg through the same CLI that the owner
could type: project spawn --headless. The phase 3 binary answers with one
JSON envelope and an exit code; this program parses both.

Security note: this file is part of the security spine of the repository
(standing principle 7 of issue #74). It runs as the dev user on services
and holds no secret except the path of the webhook token file. It writes
only inside its state directory and only through `project`, `git`, and
`tea comments add`.
"""

from __future__ import annotations

import fcntl
import hashlib
import hmac
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# the shared layer of the program: the state directory, its JSON helpers,
# and the knobs that name the forge, the project, and the tools (common.py).
# The record types of the state directory sit beside this file, so the
# runtime import resolves through the script directory
from common import (
    AGENT_LOGIN,
    PROJECT_DIR,
    REPO,
    STATE_DIR,
    TEA,
    as_int,
    init_state,
    label_names,
    load_json,
    log,
    ref_name,
    state_lock,
    state_path,
    store_json,
)
from sessions import (
    branch_sessions,
    record_session,
    session_progress,
    resume_uuid,
)
from runtime import (
    PROJECT_UNIT_SEGMENT,
    SYSTEMCTL_BIN,
    claude_env,
    leg_slug,
    leg_unit_environment,
    prepare_leg_runtime,
    start_leg_agent,
    teardown_leg_runtime,
)
from records import (
    EventRecord,
    LabelsState,
    PaceRecord,
    PollCursor,
    PollCiSeen,
)

# the trunk set of a project (issue 640): the multi-valued key
# project.trunks in the git config of main/ of the project clone, the
# surface that the owner ruled on the issue (comment of 2026-12-04). The
# key sits beside the project.defaultBranch override and the projectBase
# record of a branch, and the first value is the primary trunk: the
# selection of a leg that names no trunk. A project that names no trunk
# keeps the default branch as its only trunk, the shape of this
# repository. The selection of one leg (trunk_set and selected_trunk
# below) is the projectBase of its branch when that record names a member
# of the set: a person sets the record for a fresh branch, because the
# --verified-trunk spawn records no projectBase (issue #637); a record
# outside the set is a base of another kind, so it selects nothing. The
# selection feeds the three points of a leg: the base of the spawn, the
# base of the pull request, and the branch that the catch-up merge pulls
# (rule 3 and machine decision 30). One instance serves one
# repository, so the set of its clone serves every trunk of the
# repository: a second instance of one repository is barred, because the
# branch names of the loop are one per repository (machine decision
# 25)

BIND = os.environ.get("DISPATCHER_BIND", "10.88.0.1")

PORT = int(os.environ.get("DISPATCHER_PORT", "8741"))
SECRET_FILE = os.environ.get("DISPATCHER_WEBHOOK_SECRET_FILE", "")
# the socket timeout of one receiver connection. A real delivery sends its
# whole body at once and stays far below the default. A client that sends
# no data for this long loses its thread, so a stalled connection cannot
# pin the threads of the receiver.
READ_TIMEOUT = float(os.environ.get("DISPATCHER_READ_TIMEOUT", "10"))
# the total time one request may hold its thread, from the accepted
# connection to the written reply. The socket timeout above bounds each
# read alone: a client that sends one byte at a time keeps every read
# under it and still holds the thread (issue #97). This deadline cuts
# such a connection whatever its sending pattern. The work after the
# reply, the spawn and its retries, sits outside the deadline and inside
# the spawn timeout.
REQUEST_TIMEOUT = float(os.environ.get("DISPATCHER_REQUEST_TIMEOUT", "30"))

# one sweep pass starts at most one leg, and no pass starts a leg within this
# many seconds of the last start (issue #225): a burst of deliveries must not
# start a burst of legs. The sweep timer (one minute) drains queued events one
# leg per pass. The pace records an attempt, also one that fails at the fetch
# or the spawn, so the floor stays honest about how often the loop tried.
SPAWN_SPACING = float(os.environ.get("DISPATCHER_SPAWN_SPACING", "60"))
PROCESSED_RETENTION_DAYS = 14
BODY_LIMIT = 1 << 20


def read_secret() -> bytes:
    """Read the shared secret of the webhook receiver."""
    with open(SECRET_FILE, encoding="utf-8") as handle:
        return handle.read().strip().encode()


# ---------------------------------------------------------------- events


# --------------------------------------------------------------- spool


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
) -> None:
    """Record the spawn that answered: the in-flight entry of the branch,
    the session record, and the move of the event to processed/. The
    session record of the branch (issue #524) survives the release of the
    in-flight entry, so it lands before the event leaves the spool.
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
    # later worker or nudge leg of the branch resumes, and the worktree its
    # transcript sits under. The config directory of the tier rides the
    # same record, so the resume of a branch finds the transcript in its
    # own harness instance
    record_session(
        str(event.get("branch") or ""),
        str(data.get("session_uuid") or ""),
        str(data.get("worktree") or ""),
        bool(event.get("windowed")),
        runtime,
    )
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
    code, envelope, runtime, failure_cause = spawn_leg(
        kind,
        entity,
        branch,
        event.get("issue"),
        event.get("cause"),
        bool(event.get("windowed")),
        trunks,
    )
    if code == 0:
        spawned_event_record(event, path, envelope, runtime)
        return True
    move_event(path, "failed")
    report_failure(kind, entity, branch, code, envelope, failure_cause)
    return True


# --------------------------------------------------------------- receiver


class Receiver(BaseHTTPRequestHandler):
    """The webhook receiver: one thread per delivery, with a request deadline
    and a signature check before any payload work.
    """

    server_version = "genixis-dispatcher/1"
    # StreamRequestHandler.setup() applies this to the socket. A read that
    # exceeds it raises socket.timeout, and handle_one_request() answers by
    # closing the connection, so no thread waits for a silent client.
    timeout = READ_TIMEOUT

    def handle(self) -> None:
        """Run one connection under the request deadline, and end quietly on a dead connection."""
        # one deadline for the whole request, whatever the sending pattern.
        # Every socket timeout bounds a single operation, so a client that
        # dribbles one byte at a time stays under all of them. The timer
        # closes the socket at the deadline, so a blocked read ends at once
        # and a dribbling read ends on its next byte, and the thread
        # returns. _reply() cancels the timer, so the deadline bounds the
        # request, not the work that follows the reply.
        self.request_timer = threading.Timer(REQUEST_TIMEOUT, self._expire)
        self.request_timer.daemon = True
        self.request_timer.start()
        try:
            super().handle()
        except ConnectionError as err:
            # a cut connection, or a client that hangs up mid-request, ends a
            # read or a write on a dead socket, and the stdlib answers a
            # failed parse with an error reply on it. The thread ends the
            # request quietly here, or the error handler of the server
            # prints the traceback on stderr (issue #280).
            log.info(
                "request from %s ended on a dead connection: %s",
                self.address_string(),
                err,
            )
        finally:
            self.request_timer.cancel()

    def _expire(self) -> None:
        # shutdown() wakes the blocked read of the handler thread; close()
        # alone does not
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _reply(self, status: int, text: str) -> None:
        raw = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)
        self.wfile.flush()
        # the reply is written, so the request is complete: stop the timer
        self.request_timer.cancel()

    def do_GET(self) -> None:
        """Answer the health check."""
        if self.path == "/healthz":
            self._reply(200, "ok\n")
        else:
            self._reply(404, "not found\n")

    def do_POST(self) -> None:
        """Check one delivery, queue its payload, and sweep the spool."""
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > BODY_LIMIT:
            self._reply(400, "bad length\n")
            return
        body = self.rfile.read(length)
        try:
            secret = read_secret()
        except OSError:
            log.error("cannot read the webhook secret file")
            self._reply(500, "no secret\n")
            return
        if not hmac.compare_digest(signature(self.headers, body, secret), "ok"):
            self._reply(403, "bad signature\n")
            return
        try:
            payload = json.loads(body)
        except ValueError:
            self._reply(400, "bad json\n")
            return
        event_type = (
            self.headers.get("X-Forgejo-Event")
            or self.headers.get("X-Gitea-Event")
            or self.headers.get("X-GitHub-Event")
            or ""
        )
        delivery = (
            self.headers.get("X-Forgejo-Delivery")
            or self.headers.get("X-Gitea-Delivery")
            or self.headers.get("X-GitHub-Delivery")
            or ""
        )
        delivery = delivery or hashlib.sha256(body).hexdigest()[:16]
        # answer first, then work: forgejo records the delivery as soon as
        # it has the response, and a duplicate delivery is skipped by name
        self._reply(200, "accepted\n")
        try:
            if event_type == "ping":
                log.info("ping delivery, ignore")
            else:
                handle_payload(event_type, payload, delivery)
        except Exception:  # noqa: BLE001 - the receiver must stay up
            log.exception("payload handling failed")
        sweep()

    def log_message(self, fmt: str, *args) -> None:  # journal, not stderr noise
        """Route the access log of the stdlib server to the journal."""
        log.info("%s - %s", self.address_string(), fmt % args)


def signature(headers, body: bytes, secret: bytes) -> str:
    """Compare the HMAC-SHA256 of the raw body with the header, in
    constant time. Returns "ok" or a different string, never the digest.
    """
    expected = hmac.new(secret, body, hashlib.sha256).hexdigest()
    for header in ("X-Forgejo-Signature", "X-Gitea-Signature", "X-Hub-Signature-256"):
        given = headers.get(header)
        if given is None:
            continue
        if given.startswith("sha256="):
            given = given[len("sha256=") :]
        if hmac.compare_digest(given.strip().lower(), expected):
            return "ok"
    return "mismatch"


def serve() -> None:
    """Run the webhook receiver until the process ends."""
    if not SECRET_FILE:
        log.error("DISPATCHER_WEBHOOK_SECRET_FILE is not set")
        sys.exit(2)
    init_state()
    server = ThreadingHTTPServer((BIND, PORT), Receiver)
    log.info(
        "receiver on %s:%s, project %s, repository %s", BIND, PORT, PROJECT_DIR, REPO
    )
    server.serve_forever()


# ------------------------------------------------------------- fallback


def poll_issue_detail(number: int) -> dict:
    """The detail read of one issue, with its comments and its labels."""
    detail = subprocess.run(
        [
            TEA,
            "issues",
            str(number),
            "--comments",
            "--output",
            "json",
            "--repo",
            REPO,
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    ).stdout
    return json.loads(detail)


def poll_issue_labels(number: int, detail_data: dict, baseline: bool) -> bool:
    """Route the status edges of one open issue from the label state of its
    detail read (issue 631), and answer whether the issue holds the ask
    status. The diff against the state that labels.json records reaches the
    same edges as the webhook path. The first sighting of an issue records
    its baseline, the same rule as the comments, and the only edge labels
    are human-only in forge.humanLabels, so the diff needs no filter on the
    author of the change: the ready label that the dispatcher itself writes
    records its state with the write, so this diff never sees it. The ask
    clear routes as the ruled transition of stage 2 when no edge came with
    it: a re-set that adds a status routes its edge alone, and a person that
    clears the ask status by hand fires the chain on this path alone, the
    deviation that the record names, because the poll reads no author. The
    event name of a pass carries the time of it, so a second edge of the
    same issue inside the prune window of the processed records still
    queues its leg.
    """
    poll_labels = label_names(detail_data.get("labels"))
    poll_name = f"poll-label-{number}-{int(time.time())}"
    edges, ask_cleared = label_diff(number, poll_labels)
    if not baseline and edges:
        route_label_edges(
            poll_name,
            number,
            edges,
            NEEDS_OWNER_LABEL in poll_labels,
        )
    elif not baseline and ask_cleared:
        final_refinement(poll_name, number)
    return INPUT_LABEL in poll_labels


def poll_issue_comments(
    number: int,
    issue: dict,
    comments: list,
    asks: bool,
    baseline: bool,
    seen: int,
) -> None:
    """Route each new comment of one open issue: the agent comments release,
    and the comments of a person take the same human surface as the webhook
    path (issue #525): the comment resets the wake bounds, a command queues
    the leg, and plain prose continues a thread that the loop stopped under
    the needs-owner label. The listing entry carries the label state, so the
    reset writes no label removal when the issue holds none (issue #582).
    """
    for comment in comments:
        comment_id = as_int(comment.get("id")) or 0
        if comment_id <= seen:
            continue
        body = str(comment.get("body") or "")
        if str(comment.get("author", "")).lower() == AGENT_LOGIN:
            # the stall report of a stalled leg releases nothing
            # (issue #665): it names the block of the predecessor,
            # and the replacement leg of the same entity may already
            # hold the slot when the poll reads the report. A
            # stop-failure report releases nothing for the same cause
            # (issue #696). The research mark (issue 631, stage 2)
            # frees the research entries of the entity alone and
            # starts the adversarial review, the same surface as the
            # webhook path
            if is_dispatcher_note(body):
                continue
            if is_research_record(body):
                research_record_comment(number, f"poll-{comment_id}")
                continue
            freed = release_entity(number)
            if freed and is_wake_command(body):
                wake_released(number, freed, f"poll-{comment_id}")
            continue
        held = NEEDS_OWNER_LABEL in label_names(issue.get("labels"))
        wake_reset(number, held)
        if not baseline:
            if is_loop_command(body) or is_watch_command(body):
                queue_gated_issue(f"poll-{comment_id}", number, body)
            elif held:
                queue_held_issue(f"poll-{comment_id}", number)
            elif asks:
                queue_answered_issue(f"poll-{comment_id}", number)


def poll_issues(
    cursor: PollCursor,
    ci: dict[str, PollCiSeen],
    prc: dict[str, int],
    baseline: bool,
) -> None:
    """The issue pass of the poll fallback: read the open issues, route the
    label edges and the new comments of each, and prune the label state of
    the issues that left the open listing, so a re-opened issue takes the
    baseline of the poll again (issue 631, machine decision 34). The ci and
    prc maps serve the pull request pass alone, and the uniform signature
    of the dispatch table carries them anyway.
    """
    listing = subprocess.run(
        [
            TEA,
            "issues",
            "list",
            "--state",
            "open",
            "--output",
            "json",
            "--repo",
            REPO,
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    ).stdout
    open_issues = []
    for issue in json.loads(listing):
        number = as_int(issue.get("index"))
        if number is None:
            continue
        open_issues.append(number)
        detail_data = poll_issue_detail(number)
        comments = detail_data.get("comments") or []
        asks = poll_issue_labels(number, detail_data, baseline)
        seen = as_int(cursor["issues"].get(str(number))) or 0
        poll_issue_comments(number, issue, comments, asks, baseline, seen)
        if comments:
            cursor["issues"][str(number)] = max(
                seen, max(as_int(c.get("id")) or 0 for c in comments)
            )
    with state_lock:
        label_state: LabelsState = load_json(state_path("labels.json"), {})
        for key in [key for key in label_state if as_int(key) not in open_issues]:
            label_state.pop(key, None)
        store_json(state_path("labels.json"), label_state)


def poll_new_pull(
    cursor: PollCursor, number: int, head: str, pull: dict, baseline: bool
) -> None:
    """Queue the reviewer leg of one pull request the cursor has not seen,
    and record it as queued.
    """
    if str(number) not in cursor["prs"]:
        if not baseline:
            enqueue(
                f"poll-pr-{number}",
                "reviewer",
                number,
                REVIEWER_BRANCH.format(n=number),
                linked_issue(pull.get("body") or ""),
                "poll: new pull request",
                head,
            )
        cursor["prs"].append(str(number))


def poll_pull_comments(
    number: int, head: str, baseline: bool, prc: dict[str, int]
) -> None:
    """Route each new comment of one open pull request (issue #525): the
    poll reads them for the same surface as the webhook. The final comment
    of a released leg wakes through the same rule, a command comment of a
    person continues the work, and plain prose continues a thread that the
    loop stopped under the needs-owner label. The prc map is the comment
    cursor of the pull requests, filled by the caller before the pass.
    """
    try:
        listed = tea_read("comments", "list", str(number))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        log.warning("could not read the comments of pull request %s: %s", number, err)
        listed = []
    comments = listed if isinstance(listed, list) else []
    seen_prc = as_int(prc.get(str(number))) or 0
    for comment in comments:
        comment_id = as_int(comment.get("id")) or 0
        if comment_id <= seen_prc:
            continue
        body = str(comment.get("body") or "")
        if str(comment.get("author", "")).lower() == AGENT_LOGIN:
            # the stall report of a stalled leg releases nothing
            # (issue #665): it names the block of the predecessor,
            # and the replacement nudge leg of the same pull request
            # may already hold the slot when the poll reads the
            # report. A stop-failure report releases nothing for the
            # same cause (issue #696)
            freed = None if is_dispatcher_note(body) else release_entity(number)
            if freed and is_wake_command(body):
                wake_released(number, freed, f"poll-prc-{comment_id}")
            continue
        # the continuation decides on the label state before the
        # reset (issue #525), the state that the payload of a webhook
        # delivery carries: the reset below removes the label of this
        # entity when it holds one, so a read after it finds no
        # label, and no plain comment would ever continue a stopped
        # thread. The same state rules the label write of the reset
        # (issue #582)
        held = NEEDS_OWNER_LABEL in pull_labels(number)
        wake_reset(number, held)
        if baseline:
            continue
        if is_loop_command(body) or is_watch_command(body):
            enqueue(
                f"poll-prc-{comment_id}",
                "nudge",
                number,
                head,
                None,
                "poll: command comment on the pull request",
                head,
                windowed=is_watch_command(body),
            )
        elif held:
            cause = (
                f"A person answered on pull request {number}, which a bound of "
                "the loop had stopped. Address the cause that the bound comment "
                "named."
            )
            enqueue(
                f"poll-prc-{comment_id}",
                "nudge",
                number,
                head,
                None,
                "poll: plain comment on a needs-owner pull request",
                head,
                cause,
            )
    if comments:
        prc[str(number)] = max(
            seen_prc, max(as_int(c.get("id")) or 0 for c in comments)
        )


def poll_pull_ci(
    pull: dict, number: int, head: str, baseline: bool, ci: dict[str, PollCiSeen]
) -> None:
    """Read the newest CI status of one open pull request, the same red gate
    the status delivery tells the receiver: a failure on a head that the
    cursor has not seen red starts one nudge leg, with the bound of
    gate_red. A pending or unreadable status changes nothing, because the
    webhook owns the transitions. The ci map is the CI cursor, filled by
    the caller before the pass.
    """
    status = str(pull.get("ci") or "").lower()
    seen = ci.get(str(number)) or {}
    sha = str(seen.get("sha") or "")
    if status == RED_STATE:
        fresh = pull_head_sha(number)
        if fresh and (baseline or sha != fresh):
            if not baseline:
                gate_red(number, head, fresh, f"poll-red-{number}-{fresh[:12]}")
        if fresh:
            ci[str(number)] = {"sha": fresh}
    elif status == GREEN_STATE:
        if not baseline:
            gate_green(number)
        ci[str(number)] = {"sha": sha} if sha else {}
    else:
        ci[str(number)] = {"sha": sha} if sha else {}


def poll_pulls(
    cursor: PollCursor,
    ci: dict[str, PollCiSeen],
    prc: dict[str, int],
    baseline: bool,
) -> None:
    """The pull request pass of the poll fallback: read the open ai/ pull
    requests, queue the reviewer of each new one, route the new comments and
    the newest CI status of each, and prune the ci entries of the pull
    requests that left the open listing.
    """
    pulls = subprocess.run(
        [
            TEA,
            "pulls",
            "list",
            "--state",
            "open",
            "--output",
            "json",
            "--fields",
            "ci,index,head,body",
            "--repo",
            REPO,
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    ).stdout
    open_numbers = []
    for pull in json.loads(pulls):
        number = as_int(pull.get("index"))
        head = ref_name(pull.get("head"))
        if number is None or not head.startswith(AI_PREFIX):
            continue
        open_numbers.append(str(number))
        poll_new_pull(cursor, number, head, pull, baseline)
        poll_pull_comments(number, head, baseline, prc)
        poll_pull_ci(pull, number, head, baseline, ci)
    for gone in [key for key in ci if key not in open_numbers]:
        ci.pop(gone)


# the dispatch table of the poll fallback: one named handler per forge
# surface, with the label its failure log names. A failure of one pass
# costs the other pass nothing, the same shape the two try blocks held.
# Both rows carry the cursor and its two filled maps, so one signature
# serves every row
POLL_PASSES = (
    ("poll of the issues", poll_issues),
    ("poll of the pull requests", poll_pulls),
)


def poll() -> None:
    """The fallback of the bridge receiver: read the open issues with tea,
    queue a worker event for each new command comment, route the status
    edges of each open issue from the label state of its detail read (issue
    631), read the newest CI status of each open ai/ pull request, then
    sweep. The cursor file holds
    the newest comment id of each issue and of each open ai/ pull request,
    the pull requests it already queued for review, and the last CI status
    with its head sha that it saw on each of them. A first poll without a
    usable cursor records the baseline and queues nothing, so the fallback
    never replays the whole comment or CI history of the repository. A
    cursor without the prc map is no usable baseline (issue #525): it
    predates the pull request comments, and its issue entries cover the
    gated issues of the old listing only, so the widened surface would read
    the whole history as new once.
    """
    init_state()
    cursor_path = state_path("poll-cursor.json")
    cursor: PollCursor = load_json(cursor_path, {"issues": {}, "prs": [], "ci": {}})
    # a cursor without the prc map is pre-upgrade, and the default of
    # load_json answers a missing or unreadable cursor file the same way:
    # both record the baseline, or the first poll after the upgrade would
    # replay every comment that the widened surface newly reads
    baseline = "prc" not in cursor
    ci: dict[str, PollCiSeen] = cursor.setdefault("ci", {})
    prc: dict[str, int] = cursor.setdefault("prc", {})
    if baseline:
        log.info("no usable poll cursor: record the baseline, queue nothing")
    for fail_label, run_pass in POLL_PASSES:
        try:
            run_pass(cursor, ci, prc, baseline)
        except (OSError, ValueError, subprocess.SubprocessError) as err:
            log.warning("%s failed: %s", fail_label, err)
    store_json(cursor_path, cursor)
    sweep()


def release_branch(branch: str) -> int:
    """Free the in-flight entry of one branch at once (issue #605): the
    owner step for an entry that a crashed or a misbehaving leg holds. The
    release drops the entry and stops the session of the leg, the same
    machinery as every other release, and it wakes nothing: the wake rule
    reads only the comment of the agent login. A queued event of the branch
    runs on the next sweep pass. The command starts no leg and reads no
    forge entity, so it works whatever the harness and the forge answer.
    """
    entry = inflight().get(branch)
    if not isinstance(entry, dict):
        print(f"no in-flight entry holds the branch {branch}")
        return 1
    release_inflight(branch)
    print(
        f"released the entry of {branch}: the session "
        f"{entry.get('session_id') or entry.get('session')} stopped, and a "
        "queued event of the branch runs on the next sweep pass"
    )
    return 0


def main(argv: list[str]) -> int:
    """Route one command line to serve, sweep, poll, release, or the prompt printer."""
    logging.basicConfig(
        level=os.environ.get("DISPATCHER_LOG", "INFO"),
        format="%(levelname)s %(name)s %(message)s",
    )
    if len(argv) == 2 and argv[1] in ("serve", "run", "poll"):
        {"serve": serve, "run": sweep, "poll": poll}[argv[1]]()
        return 0
    if len(argv) == 3 and argv[1] == "release" and argv[2]:
        return release_branch(argv[2])
    if (
        len(argv) in (4, 5)
        and argv[1] == "prompt"
        and argv[2]
        in (
            "worker",
            "nudge",
            "reviewer",
            "refinement",
        )
        and (len(argv) == 4 or (argv[2] == "worker" and argv[4] == WATCH_WORD))
    ):
        entity = as_int(argv[3])
        if entity is not None and entity > 0:
            return print_prompt(argv[2], entity, len(argv) == 5)
    print(
        "usage: dispatcher.py serve|run|poll\n"
        "       dispatcher.py release <branch>\n"
        f"       dispatcher.py prompt worker <issue> [{WATCH_WORD}]\n"
        "       dispatcher.py prompt refinement <issue>\n"
        "       dispatcher.py prompt nudge|reviewer <pull request>",
        file=sys.stderr,
    )
    return 2


# the interim wiring of the package split of issue 801: the events, gates,
# in-flight, wake, and spawning modules moved out, and the routers of the
# loop call each other in cycles, so the names that the sections still here
# borrow from them bind after every definition above
from events import (  # noqa: E402
    AI_PREFIX,
    INPUT_LABEL,
    NEEDS_OWNER_LABEL,
    REVIEWER_BRANCH,
    WATCH_WORD,
    enqueue,
    final_refinement,
    handle_payload,
    is_dispatcher_note,
    is_loop_command,
    is_research_record,
    is_wake_command,
    is_watch_command,
    label_diff,
    linked_issue,
    pull_head_sha,
    pull_labels,
    queue_answered_issue,
    queue_gated_issue,
    queue_held_issue,
    route_label_edges,
)
from gates import GREEN_STATE, RED_STATE, gate_green, gate_red  # noqa: E402
from inflight import (  # noqa: E402
    claim_slot,
    inflight,
    release_entity,
    release_inflight,
    research_record_comment,
    take_slot,
)
from spawning import (  # noqa: E402
    prepare_review_branch,
    print_prompt,
    refresh_clone,
    report_event_exception,
    report_failure,
    report_missing_trunk,
    report_stale_base,
    spawn_leg,
    tea_read,
    trunk_set,
    verify_trunks,
)
from wake import wake_released, wake_reset  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv))
