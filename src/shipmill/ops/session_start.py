"""A session's start (specs 004, 087, 102 and 116; spec 173, slice 17): its own worktree above max_sessions 1, its
sandbox, its claims, then its process. Each comes before the next, and a start that fails leaves no worktree"""

import datetime as dt
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from shipmill.domain.gate.claim import Holder, Until
from shipmill.domain.gate.claim_hub import ClaimsHub
from shipmill.domain.gate.host import Worktrees
from shipmill.domain.gate.launch import Claimed, Process
from shipmill.ops.claim import ClaimRead, claim_each
from shipmill.ops.worktrees import Say, add_session, drop_session


@dataclass(frozen=True, slots=True)
class Confined[Box]:
    """A session's sandbox as it is built, and what its item's labels granted or were refused, line by line"""

    box: Box
    grant: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class HeadlessStart[Box]:
    """A headless session to start: its prompt, its folder, None for the gate's checkout, its sandbox and the
    holder its claims were written for"""

    session: uuid.UUID
    text: str
    tree: Path | None
    box: Box | None
    holder: Holder | None


class Starts[Box](Protocol):
    """Claude Code as the gate starts and stops sessions with it, under its credential, its App's environment and
    its session name"""

    def attached(self, text: str, holder: Holder | None) -> str:
        """An interactive session, started in the background: its id"""
        ...

    def headless(self, start: HeadlessStart[Box]) -> int:
        """Its pid"""
        ...

    def process(self, pid: int) -> Process:
        """The pid with its start time, so a reused one is told from it (D-17)"""
        ...

    def own(self) -> Process:
        """The tick's own process, on record until the session's is (#3809)"""
        ...

    def stop(self, session: str) -> None: ...

    def confined(self, number: int | None, bot_login: str | None, tree: Path | None) -> Confined[Box] | None:
        """The sandbox of a session, with the grant of the one item it is handed; None where the gate uses none.
        It is read at each launch, so a host that can't confine starts nothing"""
        ...

    def clear_drafts(self) -> None:
        """S-005-22: the checkout's tmp/ emptied of the drafts headless sessions leave"""
        ...


def begin_attached[Box](starts: Starts[Box], text: str, holder: Holder | None) -> str:
    """An interactive session under Claude Code's own id"""
    return starts.attached(text, holder)


def begin_headless[Box](starts: Starts[Box], start: HeadlessStart[Box]) -> int:
    """A headless session, detached from the tick: its pid"""
    return starts.headless(start)


def stop_finished[Box](starts: Starts[Box], sessions: Sequence[str]) -> None:
    """The interactive sessions whose work is done, stopped before the next one starts"""
    for session in sessions:
        starts.stop(session)


def clear_drafts[Box](starts: Starts[Box]) -> None:
    starts.clear_drafts()


def in_own_tree[Made](
    trees: Worktrees, session: str, say: Say, start: Callable[[Path], Made], began: Callable[[], bool]
) -> Made:
    """S-116-10: start in a worktree of the session's own, created first and removed again when the session
    didn't start, whatever raised; a session that began keeps it even when its record couldn't be completed
    (#3809)"""
    tree = add_session(trees, session)
    try:
        return start(tree)
    finally:
        if not began():
            drop_session(trees, session, say)


def gate_holder(session: str) -> Holder:
    """Who a gate's launch claims as"""
    return Holder(f"gate {session}")


def take(
    hub: ClaimsHub, reads: Sequence[ClaimRead], numbers: Sequence[int], session: str, minutes: int, now: dt.datetime
) -> Claimed | None:
    """S-102-3, S-102-8: each subject claimed as the session about to start, before any session is stopped or
    started: the claims won, None when another holder won every one"""
    holder, until = gate_holder(session), Until.at(now + dt.timedelta(minutes=minutes))
    won = claim_each(hub, reads, numbers, holder, until, now)
    return Claimed(holder, won, until.value) if won else None
