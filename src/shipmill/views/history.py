"""`history`'s views: a line per tick, pause and session end, in time order and in UTC (S-115-11,
S-138-9), the consecutive RUNNING ticks of one session on one line (#2861); the waits' summary
with a line per wait; the chart's file; and `--follow`'s results, a line or more each"""

from collections.abc import Sequence

from shipmill.commands.history import (
    Charted,
    FleetHistory,
    FleetWaits,
    FollowedEnd,
    FollowedPause,
    FollowedTick,
    History,
    NoTick,
    Waits,
)
from shipmill.domain.gate.gate_history import Entry, WaitReport, run_lines, runs
from shipmill.domain.gate.host_pauses import PauseLine
from shipmill.views.base import View


def led(repo: str | None, lines: Sequence[str]) -> list[str]:
    """The lines, each starting with the repo of its gate job when given"""
    return [line if repo is None else f"{repo} {line}" for line in lines]


def nothing(repo: str | None) -> str:
    return ("" if repo is None else f"{repo}: ") + "no tick recorded in that time"


def history_lines(ticks: Sequence[Entry], pauses: Sequence[PauseLine], repo: str | None = None) -> list[str]:
    """One gate's ticks and pauses in time order; a tick's lines stay in launch order"""
    if not ticks and not pauses:
        return [nothing(repo)]
    timed = [(run[0].tick.at, line) for run in runs(ticks) for line in run_lines(run)]
    timed += [(pause.at, pause.line()) for pause in pauses]
    return led(repo, [line for _, line in sorted(timed, key=lambda found: found[0])])


VIEWS = (
    View(History, ("ticks", "pauses"), lambda answer, asked: history_lines(answer.ticks, answer.pauses)),
    View(
        FleetHistory,
        ("repos",),
        lambda answer, asked: [line for g in answer.repos for line in history_lines(g.ticks, g.pauses, g.repo)],
    ),
    View(Waits, ("waits", "at_once"), lambda answer, asked: WaitReport(answer.waits, answer.at_once).lines()),
    View(
        FleetWaits,
        ("repos",),
        lambda answer, asked: [line for g in answer.repos for line in WaitReport(g.waits, g.at_once).lines(g.repo)],
    ),
    View(Charted, ("wrote",), lambda answer, asked: [f"wrote {answer.wrote}"]),
    View(NoTick, ("repo",), lambda answer, asked: [nothing(answer.repo)], stream=True),
    View(FollowedTick, ("repo", "tick"), lambda answer, asked: led(answer.repo, answer.tick.lines()), stream=True),
    View(FollowedPause, ("repo", "pause"), lambda answer, asked: led(answer.repo, [answer.pause.line()]), stream=True),
    View(
        FollowedEnd,
        ("repo", "session_end"),
        lambda answer, asked: led(answer.repo, [answer.session_end.followed()]),
        stream=True,
    ),
)
