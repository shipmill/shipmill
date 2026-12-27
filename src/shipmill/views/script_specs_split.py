"""`script specs split`'s view: each issue's title and body, then the lines of the spec's Issues section"""

from shipmill.commands.script_specs_split import Outcome, Split
from shipmill.domain.gate.spec_split import SplitIssue
from shipmill.views.base import Exits, View


def issue_lines(issue: SplitIssue) -> list[str]:
    return [
        "",
        f"=== {issue.key} (depends on {', '.join(issue.depends_on) or 'nothing'})",
        f"title: {issue.title}",
        *([] if issue.milestone is None else [f"milestone: {issue.milestone}"]),
        "",
        *issue.body.splitlines(),
    ]


def lines(answer: Split, _: tuple[str, ...]) -> list[str]:
    match answer.outcome:
        case Outcome.DONE:
            return [f"{answer.spec}: every criterion is in a build issue already"]
        case Outcome.PROBLEMS:
            return [*answer.problems, f"{answer.spec} must pass check before it is split"]
        case Outcome.CONTRADICTED:
            why = f"{answer.spec} names what {answer.base} or the decisions log lacks; settle each before it is split"
            return [*answer.problems, why]
        case Outcome.SPLIT:
            return [
                f"{answer.spec}: {len(answer.issues)} build issue(s) for {answer.path}, to file in this order.",
                "Replace each {Bk} with that issue's number once it is filed, and link it to each issue it depends on:",
                "shipmill link #<it> --blocked-by #<that one> (spec 160: the relation is the dependency).",
                *(line for issue in answer.issues for line in issue_lines(issue)),
                "",
                "The spec's Issues section, once they are filed:",
                "",
                *(issue.issues_line for issue in answer.issues),
            ]


VIEWS = (
    View(
        Split,
        text=("outcome", "spec", "path", "base", "issues", "problems"),
        exception=lines,
        exits=Exits("outcome", {Outcome.SPLIT: 0, Outcome.DONE: 0, Outcome.PROBLEMS: 1, Outcome.CONTRADICTED: 1}),
    ),
)
