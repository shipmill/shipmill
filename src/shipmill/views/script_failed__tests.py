"""`script failed-tests`' view: each job with its summary, its failing tests and what the log says of them"""

from shipmill.commands.script_failed__tests import FailedTests, Outcome
from shipmill.views.base import Exits, View


def lines(answer: FailedTests, _: tuple[str, ...]) -> list[str]:
    match answer.outcome:
        case Outcome.RUNNING:
            return [f"run {answer.run} is still in progress; logs appear once it completes"]
        case Outcome.NONE:
            return [
                f"run {answer.run}: no failing test found in the failed-job logs (a setup or lint step may have failed)"
            ]
        case Outcome.FOUND:
            return [
                line
                for job in answer.jobs
                for line in (
                    f"== {job.job}",
                    *(f"  summary: {summary}" for summary in job.summary),
                    *(f"  failed: {test}" for test in job.tests),
                    *(f"  {detail}" for detail in job.details),
                )
            ]


VIEWS = (
    View(
        FailedTests,
        text=("outcome", "run", "jobs"),
        exception=lines,
        exits=Exits("outcome", {Outcome.FOUND: 0, Outcome.NONE: 1, Outcome.RUNNING: 3}),
    ),
)
