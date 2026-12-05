#!/usr/bin/env python3
"""The dispatcher of the factory loop (issues #74 phase 4 and #83).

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


if __name__ == "__main__":
    sys.exit(main(sys.argv))
