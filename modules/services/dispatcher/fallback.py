"""The fallback: the poll that reads the forge with tea when the webhook
path is silent, and the release verb of a held branch.

This module holds the issue pass and the pull request pass of the poll,
their dispatch table, and the owner step that frees one in-flight entry
at once. The routers of the loop call each other in cycles, so the names
this module borrows from its siblings bind at the end of the module
body, after every definition, and every call resolves at call time.
"""

from __future__ import annotations

import json
import subprocess
import time

from common import (
    AGENT_LOGIN,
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
from records import LabelsState, PollCiSeen, PollCursor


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
    detail read (issue 631), and return whether the issue holds the ask
    status. The diff against the state that labels.json records reaches the
    same edges as the webhook path. The first sighting of an issue records
    its baseline, the same rule as the comments, and the only edge labels
    are human-only in forge.humanLabels, so the diff needs no filter on the
    author of the change: the ready label that the dispatcher itself writes
    records its state with the write, so this diff never sees it. The ask
    clear routes as the ruled transition of stage 2 when no edge came with
    it. A re-set that adds a status routes its edge alone, and a person that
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
            # (issue #696). A dead report of the dead-session walk
            # releases nothing for the same cause (issue 831). The
            # research mark (issue 631, stage 2)
            # frees the research entries of the entity alone and
            # starts the adversarial review, the same surface as the
            # webhook path
            if is_dispatcher_note(body):
                continue
            if is_research_record(body):
                research_record_comment(number, f"poll-{comment_id}")
                continue
            freed = release_entity(number, body, f"poll-{comment_id}")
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
            # same cause (issue #696). A dead report of the
            # dead-session walk releases nothing for the same cause
            # (issue 831)
            freed = (
                None
                if is_dispatcher_note(body)
                else release_entity(number, body, f"poll-prc-{comment_id}")
            )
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
    the newest CI status of each, re-evaluate the dependents of each pull
    request that left the open listing since the last pass (issue 1006,
    stage 2), and prune the ci entries of the pull requests that left the
    open listing.

    The merge edge of the poll rides the open_prs map of the cursor, the
    open pull requests of the last pass: an entry that the listing lost
    closed or merged since, and one detail read names which, because the
    listing carries no merged filter and no merged field (the read of the
    verb table of tea). A merged pull request records its merge and runs the
    shared walk of the receiver, so the fallback drains a campaign through
    its merges while the receiver is off. A pull request that closed
    unmerged records nothing. A detail read that fails keeps its entry, so
    the next pass tries it again: the poll owns no other observation of the
    merge. The first pass records the listing and walks nothing, the
    baseline rule of the poll, and a cursor without the open_prs map predates
    the walk, so the poll records the baseline again over it.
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
    open_heads: dict[str, str] = {}
    for pull in json.loads(pulls):
        number = as_int(pull.get("index"))
        head = ref_name(pull.get("head"))
        if number is None or not head.startswith(AI_PREFIX):
            continue
        open_numbers.append(str(number))
        open_heads[str(number)] = head
        poll_new_pull(cursor, number, head, pull, baseline)
        poll_pull_comments(number, head, baseline, prc)
        poll_pull_ci(pull, number, head, baseline, ci)
    for gone in [key for key in ci if key not in open_numbers]:
        ci.pop(gone)
    previous: dict[str, str] = cursor.get("open_prs") or {}
    if not baseline:
        for number in [key for key in previous if key not in open_numbers]:
            head = str(previous.get(number) or "")
            try:
                pull = tea_read("pulls", number)
            except (OSError, ValueError, subprocess.SubprocessError) as err:
                log.warning(
                    "could not read pull request %s for the merge edge: %s",
                    number,
                    err,
                )
                continue
            previous.pop(number, None)
            if not (isinstance(pull, dict) and bool(pull.get("hasMerged"))):
                continue
            issue = linked_issue(str(pull.get("body") or ""))
            if issue is None:
                continue
            head = str(ref_name(pull.get("head")) or head)
            record_merge(as_int(number) or 0, issue, head)
            merge_edge(f"poll-merge-{number}-{int(time.time())}", issue, head)
    cursor["open_prs"] = {**previous, **open_heads}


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
    # load_json serves a missing or unreadable cursor file the same way:
    # both record the baseline, or the first poll after the upgrade would
    # replay every comment that the widened surface newly reads. A cursor
    # without the open_prs map predates the merge edge of the pull request
    # pass (issue 1006, stage 2), and it takes the same branch
    baseline = "prc" not in cursor or "open_prs" not in cursor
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
    Both answers name the state directory that the command read (issue
    767). A hand run that names no instance targets the first one, so the
    name keeps a wrong-instance run visible.
    """
    entry = inflight().get(branch)
    if not isinstance(entry, dict):
        print(
            f"no in-flight entry holds the branch {branch} in the state "
            f"directory {STATE_DIR}"
        )
        return 1
    release_inflight(branch)
    print(
        f"released the entry of {branch} in the state directory {STATE_DIR}: "
        f"the session {entry.get('session_id') or entry.get('session')} stopped, "
        "and a queued event of the branch runs on the next sweep pass"
    )
    return 0


# the borrows of the sibling modules, bound after every definition above:
# the routers of the loop call each other in cycles, so a borrow at the top
# of the module body would read a partially initialized sibling
from campaigns import merge_edge, record_merge  # noqa: E402
from events import (  # noqa: E402
    AI_PREFIX,
    INPUT_LABEL,
    NEEDS_OWNER_LABEL,
    REVIEWER_BRANCH,
    enqueue,
    final_refinement,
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
    inflight,
    release_entity,
    release_inflight,
    research_record_comment,
)
from spawning import tea_read  # noqa: E402
from spool import sweep  # noqa: E402
from wake import wake_released, wake_reset  # noqa: E402
