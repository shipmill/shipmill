"""`shipmill script fleet report` (spec 001): every repo of a fleet file, watched on a fresh clone, in one
report; with --metrics, each repo's measures over the same 30 days. It reads only: a repair stays with the
repo's own watch pass"""

import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands._script_fleet import rows, steps
from shipmill.commands._script_fleet.rows import RepoReport as RepoReport
from shipmill.commands._script_fleet.rows import Row as Row
from shipmill.commands._script_fleet.steps import Outcome as Outcome
from shipmill.commands._script_fleet.steps import StepFailed
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import label
from shipmill.forge import fleet_reads
from shipmill.forge.fleet_reads import Clones
from shipmill.policy import fleet as fleet_file
from shipmill.policy.fleet import FleetRepo
from shipmill.store import checkout

NAME = "script fleet report"
HELP = "every repo of a fleet file watched in one report, the actions first (spec 001)"


@dataclass(frozen=True, slots=True)
class FleetReport(ops.Result):
    """Each repo's rows in the fleet file's order, and what they came to"""

    outcome: Outcome
    repos: tuple[RepoReport, ...]


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(microsecond=0)


def incident_label(entry: FleetRepo, clone: Path) -> str:
    """The label the repo's incidents carry, as the watch decides it: the fleet entry's, else the clone's
    [operate] incident_label, else its default. The config is read either way, so one the watch refuses is
    refused for the measures too"""
    settings = checkout.settings(clone)
    own = label.INCIDENT if settings is None else settings.operate.incident_label
    return entry.incident_label or own


def ended(step: str, ran: fleet_reads.Ran) -> steps.Ended:
    return steps.Ended(step, ran.returncode, ran.stdout, fleet_reads.why(ran))


def of_repo(entry: FleetRepo, clones: Clones, execute: fleet_reads.Run, until: str | None) -> RepoReport:
    """One repo's rows and, given until, its measures; a step that fails is its REPO_ERROR row, after the
    watch's rows when the measures' did (#3446)"""
    repo, found = entry.repo.value, tuple[Row, ...]()
    try:
        clone, cloned = clones.of(entry.repo)
        ended(steps.CLONE, cloned).printed()
        seen = ended(steps.WATCH, execute(fleet_reads.watch_command(entry, clone)))
        found = rows.watch_rows(repo, seen.answer("rows", "notes")["rows"])
        if until is None:
            return RepoReport(repo, found)
        with steps.step(steps.INCIDENTS):
            own = incident_label(entry, clone)
        measured = ended(steps.METRICS, execute(fleet_reads.metrics_command(entry.repo, until, own)))
        return RepoReport(repo, found, rows.measures_of(measured.printed(), repo))
    except StepFailed as failed:
        return RepoReport(repo, (*found, rows.error_row(failed)))


def read(
    fleet: Sequence[FleetRepo],
    clones: Clones,
    execute: fleet_reads.Run = fleet_reads.run,
    until: dt.datetime | None = None,
    jobs: int = 1,
) -> FleetReport:
    """Every repo of the fleet, at most jobs at once; until is the end of the measures' window, None for no
    measures"""
    window = None if until is None else until.isoformat()
    repos = tuple(fleet_reads.in_order(lambda entry: of_repo(entry, clones, execute, window), fleet, jobs))
    action = any(row.action for repo in repos for row in repo.rows)
    return FleetReport(NAME, Outcome.of(any(repo.failed for repo in repos), action), repos)


def run(
    argv: Sequence[str], execute: fleet_reads.Run = fleet_reads.run, clock: Callable[[], dt.datetime] = now
) -> FleetReport:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("--fleet", required=True, type=Path, help="the fleet file: [[repos]] tables of TOML")
    parser.add_argument("--metrics", action="store_true", help="add each repo's measures over the last 30 days")
    args = parser.parse_args(argv)
    try:
        fleet = fleet_file.fleet(args.fleet)
    except ShipmillError as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, str(exc)) from exc
    until = clock() if args.metrics else None
    with fleet_reads.clones(execute) as clones:
        return read(fleet, clones, execute, until)
