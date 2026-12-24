"""`script fleet report`'s view: a line per row, the actions and the failed checks of every repo first, then
the measures side by side, a column per repo that has them"""

import datetime as dt
from collections.abc import Mapping
from typing import Any

from shipmill.commands.script_fleet_report import FleetReport, Outcome, Row
from shipmill.views.base import Exits, View

FAILED_CHECK = "REPO_ERROR"
UNMEASURED = "-"  # a measure one repo's answer lacks


def leads(row: Row) -> bool:
    return row.action or row.state == FAILED_CHECK


def table(answer: FleetReport) -> list[str]:
    width = max(len(repo.repo) for repo in answer.repos)
    rows = [(repo.repo, row) for repo in answer.repos for row in repo.rows]
    rows.sort(key=lambda named: not leads(named[1]))
    return [f"{repo:<{width}} {row.state:<14} {row.subject:<16} {row.detail}".rstrip() for repo, row in rows]


def texts(metrics: Mapping[str, Any]) -> dict[str, str]:
    """Each measure's text by its name"""
    return {str(measure["measure"]): str(measure["text"]) for measure in metrics["measures"]}


def metrics_table(answer: FleetReport) -> list[str]:
    measured: list[tuple[str, Mapping[str, Any]]] = [
        (repo.repo, repo.metrics) for repo in answer.repos if repo.metrics is not None
    ]
    if not measured:
        return []
    first = measured[0][1]
    end = dt.datetime.fromisoformat(str(first["end"])).astimezone(dt.UTC)
    columns = [(repo, texts(metrics)) for repo, metrics in measured]
    names = list(dict.fromkeys(name for _, column in columns for name in column))
    lines = [["Measure", *(repo for repo, _ in columns)]]
    lines += [[name, *(column.get(name, UNMEASURED) for _, column in columns)] for name in names]
    widths = [max(map(len, cells)) for cells in zip(*lines, strict=True)]
    return [
        f"Metrics: the {first['days']} days to {end:%Y-%m-%d %H:%M} UTC",
        *(" ".join(f"{cell:<{w}}" for cell, w in zip(line, widths, strict=True)).rstrip() for line in lines),
    ]


def lines(answer: FleetReport, _: tuple[str, ...]) -> list[str]:
    metrics = metrics_table(answer)
    return [*table(answer), *(["", *metrics] if metrics else [])]


VIEWS = (
    View(
        FleetReport,
        text=("repos",),
        exception=lines,
        exits=Exits("outcome", {Outcome.CLEAR: 0, Outcome.ACTION: 1, Outcome.FAILED: 2}),
    ),
)
