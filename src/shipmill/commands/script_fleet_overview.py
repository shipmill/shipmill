"""`shipmill script fleet overview` (#1479): what `script fleet report`, without --metrics, and `script fleet
queue` print, with one clone per repo for both. The queue's watch still runs on its own, since its trust
changes how the watch reads an item, not only which rows it prints. It reads only"""

import argparse
import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands._script_fleet.steps import Outcome as Outcome
from shipmill.commands.script_fleet_queue import Queue as Queue
from shipmill.commands.script_fleet_queue import Reader
from shipmill.commands.script_fleet_queue import read as read_queue
from shipmill.commands.script_fleet_report import FleetReport as FleetReport
from shipmill.commands.script_fleet_report import read as read_report
from shipmill.domain.errors import ShipmillError
from shipmill.forge import fleet_reads
from shipmill.forge.fleet_reads import Clones
from shipmill.policy import fleet as fleet_file
from shipmill.policy.fleet import FleetRepo

NAME = "script fleet overview"
HELP = "the fleet's report and its queue in one pass, each repo cloned once (#1479)"

JOBS = 4  # repos read at once by default


@dataclass(frozen=True, slots=True)
class Overview(ops.Result):
    """The report and the queue, each as its own command answers it; the outcome is the worse of the two"""

    outcome: Outcome
    report: FleetReport
    queue: Queue


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(microsecond=0)


def positive(text: str) -> int:
    """--jobs: a positive number of repos read at once"""
    try:
        found = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if found < 1:
        raise argparse.ArgumentTypeError(f"{found} is not a positive number")
    return found


def read(
    fleet: Sequence[FleetRepo],
    clones: Clones,
    reader: Reader,
    execute: fleet_reads.Run = fleet_reads.run,
    clock: Callable[[], dt.datetime] = now,
    jobs: int = JOBS,
) -> Overview:
    """The report over the fleet, then the queue on the same clones, each at most jobs repos at once"""
    report = read_report(fleet, clones, execute, jobs=jobs)
    queue = read_queue(fleet, clones, reader, execute, clock, jobs=jobs)
    both = (report.outcome, queue.outcome)
    return Overview(NAME, Outcome.of(Outcome.FAILED in both, Outcome.ACTION in both), report, queue)


def run(
    argv: Sequence[str], execute: fleet_reads.Run = fleet_reads.run, clock: Callable[[], dt.datetime] = now
) -> Overview:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("--fleet", required=True, type=Path, help="the fleet file: [[repos]] tables of TOML")
    parser.add_argument("--login", help="the reader (default: the authenticated gh user)")
    parser.add_argument("--bot-login", help="the gate's App, <slug>[bot], whose items are trusted (D-16)")
    parser.add_argument("--jobs", type=positive, default=JOBS, help=f"repos read at once (default {JOBS})")
    args = parser.parse_args(argv)
    try:
        fleet = fleet_file.fleet(args.fleet)
    except ShipmillError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, str(exc)) from exc
    reader = Reader.of(args.login, args.bot_login, execute)
    with fleet_reads.clones(execute) as clones:
        return read(fleet, clones, reader, execute, clock, args.jobs)
