#!/usr/bin/env python3
"""The dispatcher of the factory loop (issues #74 phase 4 and #83).

One program, five entry points:

    dispatcher.py serve   the webhook receiver of the dev user on services
    dispatcher.py run     one pass over the event spool (spawn legs)
    dispatcher.py poll    the tea fallback: read gated issues, then run
    dispatcher.py prompt  print the brief of one leg to stdout or a file, and start no leg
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
    requeue         the reviewer event that a release queues again when the stopped reviewer holds no verdict
    supersede       the recording of a delivery that a pending event displaced
    wake            the /wake first word of a final comment, with one target
    wake bound      the per-pair limit of agent wakes before a human act
    wake hold       the parked entry of a dead session, kept for its comment
    breed bound     the per-entity limit of agent-chained transitions
    red gate        a failed machine gate on the head of an open ai/ pull
    stall report    the comment that names a leg with no transcript write
    stop-fail       the comment that names a session that a stop could not end
    dead report     the comment that names a windowed leg whose session ended
    status labels   the status/ family: rough, ask, ready, report, verified
    ask status      the label that names a wait for a human answer
    needs-owner     the label that marks a thread that a person must act on
    plan label      the label of the plan/ family that names the plan of the legs of one entity
    readiness gate  the check of the six Readiness lines before a worker
    campaign        one work graph of one effort, one branch of the store that holds it
    campaign gate   the blocked check of the work graph before a worker event is queued
    merge edge      the re-evaluation walk that a merged pull request starts
    planner         the leg that promotes the ruled prose of the room into the campaign graph
    promotion door  the rule that a graph mutation commit cites the comment it promotes
    mutation bound  the per-campaign limit of agent mutation commits between commits of a person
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
JSON envelope and an exit code, and this program parses both.

Security note: this file is part of the security spine of the repository
(standing principle 7 of issue #74). It runs as the dev user on services
and holds no secret except the path of the webhook token file. It writes
only inside its state directory and only through `project`, `git`, and
`tea comments add`.
"""

from __future__ import annotations

import logging
import os
import sys

# the package split of issue 801: this file holds the module docstring,
# the vocabulary block, and the entry dispatch alone, and one module per
# section of the loop sits beside it. The modules read the shared layer
# (common.py) and the record types (records.py) through the script
# directory
from common import as_int
from events import WATCH_WORD
from fallback import poll, release_branch
from receiver import serve
from spawning import print_prompt
from spool import sweep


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
        len(argv) >= 4
        and argv[1] == "prompt"
        and argv[2]
        in (
            "worker",
            "nudge",
            "reviewer",
            "refinement",
            "research",
            "research-review",
            "planner",
        )
    ):
        entity = as_int(argv[3])
        # the optional words after the entity: the watch word of the windowed
        # worker brief first (issue #470), then the --file pair that carries
        # the brief past the command line of the spawning shell (issue #764)
        windowed = False
        out_file = ""
        rest = argv[4:]
        if rest and rest[0] == WATCH_WORD:
            windowed = True
            rest = rest[1:]
        if len(rest) == 2 and rest[0] == "--file" and rest[1]:
            out_file = rest[1]
            rest = rest[2:]
        if (
            entity is not None
            and entity > 0
            and not rest
            and (not windowed or argv[2] == "worker")
        ):
            return print_prompt(argv[2], entity, windowed, out_file)
    print(
        "usage: dispatcher.py serve|run|poll\n"
        "       dispatcher.py release <branch>\n"
        f"       dispatcher.py prompt worker <issue> [{WATCH_WORD}] [--file <path>]\n"
        "       dispatcher.py prompt refinement <issue> [--file <path>]\n"
        "       dispatcher.py prompt research|research-review <issue> [--file <path>]\n"
        "       dispatcher.py prompt planner <room issue> [--file <path>]\n"
        "       dispatcher.py prompt nudge|reviewer <pull request> [--file <path>]",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
