"""`shipmill script failed-tests`: the failing tests of a GitHub Actions run, per job, read from the log of its failed
steps, so a session reads a few lines in place of the whole log"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.gate.run_failures import JobFailures, failures
from shipmill.domain.grammar import RepoName
from shipmill.forge import gh_call
from shipmill.forge.run_log import failed_log
from shipmill.forge.shipped_reads import Gh

NAME = "script failed-tests"
HELP = "a run's failing tests, per job; exits 1 when its log names none, 3 while it is in progress"


class Outcome(StrEnum):
    """NONE: no failing test in the failed jobs' logs, so a setup or lint step may have failed. RUNNING: the run
    has no logs until it completes"""

    FOUND = "found"
    NONE = "none"
    RUNNING = "running"


@dataclass(frozen=True, slots=True)
class FailedTests(ops.Result):
    """The run, and its jobs with a failing test"""

    outcome: Outcome
    run: int
    jobs: tuple[JobFailures, ...]


def run(argv: Sequence[str], gh: Gh = gh_call.run) -> FailedTests:
    parser = arguments(NAME, f"Print {HELP}.", checkout=False)
    parser.add_argument("run_id", help="GitHub Actions run id (gh run list --json databaseId)")
    parser.add_argument("-R", "--repo", help="owner/name; default: the current checkout's repo")
    args = parser.parse_args(argv)
    if not (args.run_id.isascii() and args.run_id.isdigit()):
        parser.error(f"run id must be numeric, got {args.run_id!r}")
    number = int(args.run_id)
    log = failed_log(number, None if args.repo is None else RepoName(args.repo), gh)
    if log is None:
        return FailedTests(NAME, Outcome.RUNNING, number, ())
    jobs = failures(log)
    return FailedTests(NAME, Outcome.FOUND if jobs else Outcome.NONE, number, jobs)
