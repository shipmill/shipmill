"""What the launch step of a tick did (spec 173, slice 17): the session it started for each item its walk held, and
when each subject it handed became ready (spec 136)"""

import datetime as dt
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace

from shipmill.domain.gate.decision import TickDecision
from shipmill.domain.gate.gate_records import Action, Ready, Wait, WaitFrom, aware
from shipmill.domain.gate.item_identity import cut
from shipmill.domain.items.listing import Listed


@dataclass(frozen=True, slots=True)
class SessionBegun:
    """#2484: a session a tick started, and when it began, read right after its process (or, interactive,
    `claude --bg`) started: what its own run counts from, never the tick's start"""

    session: str
    at: dt.datetime

    def __post_init__(self) -> None:
        if not self.session:
            raise ValueError("a session start names its session")
        aware(self.at, "a session start's time")


@dataclass(frozen=True, slots=True)
class OneLaunch:
    """What came of one item: the session it started, None when none did. verify: the check of [agents] verify
    that ran before it (S-064-6); grant: what the item opened in its sandbox, or was refused (S-087-22); follow:
    how to follow a headless session, None for `claude attach`"""

    decision: TickDecision
    session: str | None = None
    verify: str | None = None
    grant: tuple[str, ...] = ()
    follow: str | None = None


@dataclass(frozen=True, slots=True)
class TickLaunch:
    """A tick's launches as one, with when each session began and when what it was handed became ready"""

    chosen: OneLaunch
    begun: tuple[SessionBegun, ...] = ()
    ready: tuple[Ready, ...] = ()


def together(found: Sequence[OneLaunch]) -> OneLaunch:
    """S-116-8: the first launch that started a session, its line naming each other session and each item none
    started for; with none started, the first item's"""
    first = next((one for one in found if one.session is not None), found[0])
    notes = [_beside(one) for one in found if one is not first]
    if not notes:
        return first
    reason = "; ".join([first.decision.reason, *notes])
    return replace(first, decision=replace(first.decision, reason=reason))


def _beside(one: OneLaunch) -> str:
    handing = one.decision.handing
    if one.session is None or handing is None:
        return one.decision.reason
    return f"also session {one.session[:8]} on {handing.item.brief()} (tier {handing.tier})"


def claim_cut(decision: TickDecision, numbers: Sequence[int], won: Sequence[int]) -> TickDecision:
    """S-102-3: a launch cut to the subjects it claimed; with none, QUIET, and nothing is recorded, so the next
    tick walks again"""
    handing = decision.handing
    if handing is None or len(won) == len(numbers):
        return decision
    if not won:
        named = " ".join(f"#{n}" for n in numbers)
        reason = f"{named} claimed by another holder meanwhile; the next tick walks again"
        return replace(decision, action=Action.QUIET, reason=reason, handing=None, writes_as=None, asks_as=None)
    idle = tuple((n, days) for n, days in handing.idle if n in won)
    kept = replace(handing, item=cut(handing.item, won), subjects=tuple(won), idle=idle)
    return replace(decision, handing=kept)


@dataclass(frozen=True, slots=True)
class Readings:
    """What a tick read of one subject that says when it became ready: its pull request's updatedAt, or its place
    in the list read; log_end, the last write of the session its replaced hand went to; due, when that hand fell
    due by the clock"""

    updated: dt.datetime | None = None
    listed: Listed | None = None
    log_end: dt.datetime | None = None
    due: dt.datetime | None = None


def subject_ready(session: str, number: int, read: Readings, seen: dt.datetime) -> Ready:
    """S-136-2 to S-136-5: the latest of the times the tick's reads give, the first named on a tie; a subject no
    read gives a time for is ready at seen, when the tick saw it"""
    updated = read.updated
    found: list[tuple[WaitFrom, dt.datetime]] = []
    if updated is None:
        if read.listed is None:
            return Ready(session, number, seen, WaitFrom.SEEN)
        updated = read.listed.updated
        closed = (b.closed_at for b in read.listed.blockers if b.closed)
        found = [(WaitFrom.BLOCKER, at) for at in closed if at is not None]
    found = [(WaitFrom.UPDATED, updated), *found]
    found += [] if read.log_end is None else [(WaitFrom.SESSION_END, read.log_end)]
    found += [] if read.due is None else [(WaitFrom.DUE, read.due)]
    source, at = max(found, key=lambda one: one[1])  # max keeps the first of equal times
    return Ready(session, number, at, source)


def waits(
    ready: Sequence[Ready], begun: Sequence[SessionBegun], timed: Collection[str], ended: dt.datetime
) -> tuple[Wait, ...]:
    """S-136-6: each ready time as its wait to its session's start. timed: the sessions whose process start
    gate.json records (D-17); any other, an interactive one or a process gone before it was read, counts to the
    tick's end"""
    at = {one.session: one.at for one in begun if one.session in timed}
    return tuple(one.wait(at.get(one.session, ended)) for one in ready)
