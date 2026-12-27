"""`script release-ready`'s view: PASS or FAIL per check, then the open pull requests; exit 1 when a check fails"""

from shipmill.commands.script_release__ready import ReleaseReady
from shipmill.views.base import Exits, View


def lines(answer: ReleaseReady, _: tuple[str, ...]) -> list[str]:
    report = answer.report
    return [
        *(f"{'PASS' if check.passed else 'FAIL'}  {check.name:<10} {check.detail}" for check in report.checks),
        "",
        f"Open PRs ({len(report.open_pulls)}), judge which belong in {report.tag}:",
        *(f"  #{pull.number:<5} {pull.updated[:10]}  {pull.title[:70]}" for pull in report.open_pulls),
    ]


VIEWS = (
    View(ReleaseReady, text=("report",), exception=lines, exits=Exits("ready", {True: 0, False: 1}), record="report"),
)
