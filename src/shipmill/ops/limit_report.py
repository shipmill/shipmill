"""The status comment on each item a session that ended on Claude's usage limit let go (spec 157), so the next
session finds what it left"""

import datetime as dt
from collections.abc import Callable, Sequence
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import End, Unpushed
from shipmill.domain.gate.launch import Launch


class LimitReport(Protocol):
    """Spec 157: what the report of a limit end reads and writes through"""

    def ended(self, launch: Launch, now: dt.datetime) -> dt.datetime:
        """When the session wrote its log last"""
        ...

    def unpushed(self, launched: dt.datetime, ended: dt.datetime) -> Sequence[Unpushed]: ...

    def writer(self) -> Callable[[int, str], object] | None:
        """What writes an item's status comment as the App, made at the first ask; None where nothing writes"""
        ...

    def warn(self, line: str) -> None: ...


def report_limit(report: LimitReport, launch: Launch, end: End, released: Sequence[int], now: dt.datetime) -> None:
    """S-157-6, S-157-7: a status comment on each item a session that ended on the usage limit let go. A failed
    read or write is warned and stops nothing"""
    if end is not End.LIMIT or not released:
        return
    ended = report.ended(launch, now)
    trees: Sequence[Unpushed] | None = None
    try:
        trees = report.unpushed(launch.at, ended)
    except ShipmillError as exc:
        report.warn(f"session {launch.session}'s worktrees can't be read for its limit report: {first_line(exc)}")
    write = report.writer()
    if write is None:
        return
    for number in released:
        text = limit_status(launch.session, number, ended, trees)
        try:
            write(number, text)
        except ShipmillError as exc:
            report.warn(f"#{number}'s status comment after session {launch.session}'s limit end: {first_line(exc)}")


def limit_status(session: str, number: int, ended: dt.datetime, trees: Sequence[Unpushed] | None) -> str:
    """The comment's text, with each unpushed worktree whose branch names the item (D-127); trees None: unread"""
    when = ended.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M")
    head = (
        f"The gate's session `{session}` ended on Claude's usage limit at {when} UTC before its work was done. "
        f"Its claim on #{number} was released, so the next session can take this item."
    )
    mine = [] if trees is None else [t for t in trees if t.names(number)]
    if trees is None:
        tail = "The gate couldn't read the checkout's worktrees, so unpushed commits may remain there."
    elif mine:
        named = (f"- branch `{t.branch}` @ `{t.head[:7]}` ({t.ahead} commits), worktree `{t.path}`" for t in mine)
        tail = "It left commits not pushed to origin, which the next session on this item can continue from:\n"
        tail += "\n".join(named)
    else:
        tail = "It left no unpushed worktree naming this item."
    return f"{head}\n\n{tail}"


def first_line(exc: ShipmillError) -> str:
    lines = str(exc).strip().splitlines()
    return lines[0] if lines else type(exc).__name__
