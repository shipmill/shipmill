"""`review history`'s view: the pull request and the span on the first line, then each kind with a
line per item, `none` for a kind without one (S-073-5)"""

import datetime as dt
from collections.abc import Sequence

from shipmill.commands.review_history import ReviewHistory
from shipmill.domain.items.area_history import Incident, OpenPullRequest, Revert, SettledDecision
from shipmill.views.base import View

FILES_SHOWN = 5  # an item's shared files its line names before `and K more`
TITLE_CHARS = 200  # a title is cut here, so one item stays one short line


def titled(text: str) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= TITLE_CHARS else flat[: TITLE_CHARS - 1] + "…"


def listed(files: Sequence[str]) -> str:
    more = len(files) - FILES_SHOWN
    return ", ".join(files[:FILES_SHOWN]) + (f" and {more} more" if more > 0 else "")


def day(moment: dt.datetime) -> str:
    return moment.astimezone(dt.UTC).strftime("%Y-%m-%d")


def by(author: str | None) -> str:
    return "" if author is None else f", @{author}"


def revert_line(item: Revert) -> str:
    number = "" if item.pull is None else f" #{item.pull}"
    undone = f": reverts {', '.join(item.reverts)}" if item.reverts else ""
    return (
        f"{item.id} revert {item.commit[:12]}{number} {titled(item.title)} ({day(item.date)}{by(item.author)}){undone};"
        f" shares {listed(item.files)}"
    )


def settled_line(item: SettledDecision) -> str:
    head = f"{item.id} #{item.pull} {titled(item.title)} ({day(item.date)})"
    if item.answer is None:
        followed = "a veto followed" if item.vetoed else "no veto followed"
        return f'{head}: decided "{titled(item.question)}" by @{item.author}; {followed}'
    return f'{head}: asked "{titled(item.question)}"; @{item.author} answered "{" ".join(item.answer.split())}"'


def incident_line(item: Incident) -> str:
    if item.issue is None:
        return f"{item.id} postmortem {item.path} {titled(item.title)} ({day(item.date)}); names {listed(item.files)}"
    return (
        f"{item.id} incident #{item.issue} {titled(item.title)} ({item.state}, {day(item.date)}{by(item.author)});"
        f" names {listed(item.files)}"
    )


def open_line(item: OpenPullRequest) -> str:
    where = ", ".join(part for part in (item.head, by(item.author).removeprefix(", ")) if part)
    return f"{item.id} #{item.pull} {titled(item.title)} ({where}); shares {listed(item.files)}"


def section(name: str, lines: Sequence[str], matched: int) -> list[str]:
    """A kind's lines, with how many it holds when not every one is shown"""
    if not lines:
        return [f"{name}: none"]
    cut = [f"- H: {len(lines)} of {matched} {name} shown"] if matched > len(lines) else []
    return [f"{name}:", *(f"- {line}" for line in lines), *cut]


def lines(answer: ReviewHistory, asked: tuple[str, ...]) -> list[str]:
    files = "file" if len(answer.files) == 1 else "files"
    until = answer.until.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M UTC")
    held = f" (--before {answer.before[:12]})" if answer.before else ""
    matched = answer.matched
    return [
        f"#{answer.pull} touches {len(answer.files)} {files}; history of {answer.days} days to {until}{held}",
        *section("reverts", [revert_line(item) for item in answer.reverts], matched.reverts),
        *section(
            "settled decisions", [settled_line(item) for item in answer.settled_decisions], matched.settled_decisions
        ),
        *section("incidents", [incident_line(item) for item in answer.incidents], matched.incidents),
        *section(
            "open pull requests", [open_line(item) for item in answer.open_pull_requests], matched.open_pull_requests
        ),
    ]


VIEWS = (
    View(
        ReviewHistory,
        text=(
            "pull",
            "files",
            "days",
            "until",
            "before",
            "reverts",
            "settled_decisions",
            "incidents",
            "open_pull_requests",
            "matched",
        ),
        exception=lines,
    ),
)
