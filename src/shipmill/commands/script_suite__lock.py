"""`shipmill script suite-lock`: a command, such as a repo's full test suite, run once a machine-wide slot is free, its
output its own and its exit code the command's. Parallel agents that each run a full suite starve each other of
CPU: ten suites of five minutes at once took ten minutes and hit the agents' timeouts. `host.suite_lock` holds
the slot"""

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.host import suite_lock

NAME = "script suite-lock"
HELP = "run a command once a machine-wide slot is free, and exit with its code"
ERRORS_AS_LINES = True


@dataclass(frozen=True, slots=True)
class Locked(ops.Result):
    """The command's exit code; its output went out as it came"""

    code: int


def say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def run(argv: Sequence[str]) -> Locked:
    parser = arguments(NAME, f"{HELP.capitalize()}.", checkout=False)
    parser.add_argument("--slots", type=int, default=1, help="how many commands may run at once (default 1)")
    parser.add_argument("--dir", type=Path, help="the folder of lock files, one per user and machine by default")
    parser.add_argument("words", nargs=argparse.REMAINDER, metavar="command", help="the command, after --")
    args = parser.parse_args(argv)
    command = args.words[1:] if args.words[:1] == ["--"] else args.words
    if not command:
        parser.error("give the command after --")
    if args.slots < 1:
        parser.error("--slots must be at least 1")
    return Locked(NAME, suite_lock.locked(command, args.dir or suite_lock.default_dir(), args.slots, say))
