"""What a tick's pre-check decides (spec 103, Part 1; spec 138): whether the change check runs, why, and what
precheck.json keeps. The reads come made, what is due on the gate's side comes through the port `Side`, and
what is kept goes out through `Keep`. Lifted from `gate.py` (spec 173, slice 12)"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import cache
from typing import Protocol

from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.gate_records import InFlight, LastResult, PrecheckRun
from shipmill.domain.gate.precheck import (
    OUTSIDE_FLOOR,
    WHY_CLAIM,
    WHY_IDLE,
    WHY_MOVED,
    WHY_NEVER_CHECKED,
    WHY_NO_CURSOR,
    WHY_NO_PRECHECK,
    WHY_OUTSIDE,
    WHY_RETRY,
    WHY_SESSION,
    WHY_SWEEP,
    WHY_VERSION,
    WHY_WINDOW,
    KeptRead,
    PrecheckReads,
    Prechecks,
    digest_of,
)
from shipmill.domain.gate.walk_records import Cursor, Questions

type Keep = Callable[[Prechecks], None]
"""Keeps precheck.json, or nothing on a dry run (S-103-8)"""


class Side(Protocol):
    """The gate's side of a tick: what it holds itself, each read from its files when it is asked"""

    def cursor(self) -> Cursor | None: ...

    def retry_due(self) -> bool:
        """A hand is past retry_hours, not yet idle, no live session's"""
        ...

    def idle_due(self) -> bool:
        """An idle hand is due after idle_days (S-092-5). One whose waits names an item waits on that item,
        whose close the pre-check sees, so none is read here"""
        ...

    def session_dead(self) -> bool:
        """The last session ended dead and a hand is still held for it, or an ended one's claims are still to be
        released (S-157-1)"""
        ...

    def sweep_due(self) -> bool:
        """At the repo's phase point and past a failed sweep's back-off (spec 112)"""
        ...

    def version_new(self) -> bool:
        """proposed.json is behind the gate's version and what it proposes (D-171)"""
        ...

    def window_open(self) -> bool:
        """A pull request is queued for a land window open now (spec 056)"""
        ...

    def working(self) -> bool:
        """The last launch's session, or one the gate lists, works or waits"""
        ...

    def launched_alone(self) -> dt.datetime | None:
        """When the last session was launched at max_sessions 1; None above it, or with no launch"""
        ...

    def held(self, working: bool) -> bool:
        """Whether the sessions running stop a change check: working itself at max_sessions 1, a count above
        it (spec 116)"""
        ...


def side_reason(side: Side, now: dt.datetime) -> str | None:
    """S-103-5: a change due on the gate's side, wanted without a pre-check move, named as
    precheck.why names it (#2484), the first that holds; None when none is due. The config is
    read only once cursor.json is found"""
    cursor = side.cursor()
    if cursor is None:
        return WHY_NO_CURSOR
    if cursor.lapsed(now):  # S-102-7: a claim the last walk honoured lapsed
        return WHY_CLAIM
    due = (
        (WHY_RETRY, side.retry_due),
        (WHY_IDLE, side.idle_due),
        (WHY_SESSION, side.session_dead),
        (WHY_SWEEP, side.sweep_due),
        (WHY_VERSION, side.version_new),
        (WHY_WINDOW, side.window_open),
    )
    return next((why for why, holds in due if holds()), None)


class Origin(Protocol):
    """What settling the landing branch asks of the checkout's git"""

    def ok(self, *args: str) -> bool: ...

    def sha(self, rev: str, /) -> str: ...

    def settled(self, branch: str) -> None: ...


@dataclass(frozen=True, slots=True)
class Quiet:
    """The QUIET of a tick that runs no change check (S-103-1): its line, and what was in flight"""

    reason: str
    flight: InFlight | None


@dataclass(frozen=True, slots=True)
class Prechecked:
    """A tick's pre-check and what it decided (spec 103): the precheck.json to keep, whether the
    change check runs, whether one is wanted, the record, the cursor a QUIET line names, and
    the reads this tick's pre-check made. kept holds the reads the tick started with while the
    change check is wanted, so a tick that stops before its change check went through leaves
    the move to be read again (S-138-13); else this tick's"""

    kept: Prechecks
    runs: bool
    wanted: bool
    run: PrecheckRun
    cursor: Cursor | None
    head: str | None = None  # the digest of kept.default's head, when the tick may trust it (D-158)
    reads: tuple[KeptRead, ...] = ()

    def settle(self, git: Origin) -> bool:
        """D-158: origin/<default> marked current on git when the head read's digest is its
        sha's, so the tick fetches it no more, and whether it was; anything else leaves it to
        Git.track"""
        branch = self.kept.default
        if self.head is None or branch is None:
            return False
        ref = f"refs/remotes/origin/{branch}"
        if not git.ok("rev-parse", "--verify", "-q", f"{ref}^{{commit}}"):
            return False
        if digest_of(git.sha(ref)) != self.head:
            return False
        git.settled(branch)
        return True

    def holding(self, hold: tuple[str, ...], keep: Keep) -> Prechecked:
        """S-103-7: a tick that runs the change check reads the hold first and keeps it, with
        the reads it started with until its change check goes through (S-138-13)"""
        found = replace(self, kept=replace(self.kept, hold=hold))
        keep(found.kept)
        return found

    def held(self, keep: Keep) -> None:
        """A tick an open shipmill-hold issue stops keeps the reads it made with the hold it read:
        the hold's close moves the issues read, and the change check that move runs reads every
        change since the cursor, so a move the hold kept is read then, and the ticks between
        read no hold (S-103-7)"""
        keep(replace(self.kept, reads=self.reads))

    def checked(self, changes: Changes, now: dt.datetime, keep: Keep, outside: bool) -> Prechecked:
        """S-103-8: the change check's reads went through: checked is the tick's start and the
        reads are this tick's; what was in flight and the default branch it read are kept, and
        whether it found a wait on another repo's item (outside, #2483). The pre-check as it
        kept it"""
        default = changes.known.get("default_branch")
        kept = replace(
            self.kept,
            reads=self.reads,
            checked=now,
            flight=self.kept.flight if changes.flight is None else InFlight.of(changes.flight, None),
            default=default if isinstance(default, str) else self.kept.default,
            outside=outside,
        )
        found = replace(self, kept=kept)
        keep(found.kept)
        return found

    def quiet(
        self,
        now: dt.datetime,
        result: LastResult | None,
        questions: Questions | None = None,
        hands: Callable[[InFlight], InFlight] | None = None,
    ) -> Quiet:
        """The QUIET of a tick that runs no change check (S-103-1): no change was wanted, as a
        tick with no session of the gate working runs every change check it wants (S-138-12).
        questions, the [agents] questions limit the last walk found reached (questions.json,
        spec 120), is named on a tick with no change seen (S-120-7). hands adds to what was in
        flight the hands handed.json holds on it (S-138-10); None adds none"""
        if self.wanted or self.cursor is None:
            raise ValueError("a QUIET tick wants no change check and has a cursor")
        since = self.cursor.at.isoformat(timespec="minutes")
        reason = f"no change since {since}; pre-check unchanged"
        if questions is not None:
            reason = f"{reason}; {questions.line()}"
        flight = None if self.kept.flight is None else replace(self.kept.flight, result=result)
        if flight is not None and hands is not None:
            flight = hands(flight)
        if flight is not None:
            reason = f"{reason}; {flight.line(now)}"
        return Quiet(reason, flight)


def prechecked(
    before: Prechecks | None,
    default: str,
    found: PrecheckReads,
    side: Side,
    now: dt.datetime,
    forced: tuple[str, ...],
) -> Prechecked:
    """Spec 103, amended by spec 138: whether the change check runs after the pre-check found what it
    read of default against before, what precheck.json kept: whenever it is wanted (a move, a change
    due on the gate's side, the sweep among them, the last launch's session ended at max_sessions 1
    with no change check since its launch, #2499, or no checked yet; and 60 minutes since checked
    while the last change check found a wait on another repo's item, outside, #2483) and no session of
    the gate works, on that tick whatever checked says, with no window (S-138-12); --walk and --sweep
    force it (forced, the flags given). A session still working or waiting runs none either, as busy
    and still working would stop the tick before it, so the hold is read no more often than the
    change check runs. A move keeps the reads the tick started with in precheck.json until a change
    check goes through, so the next pre-check reads it again (S-138-13).

    #2484: a tick whose change check runs records why, each reason that held, in WHY's words:
    the move, no precheck.json or no change check yet, the outside wait, the gate side's reason
    (read on that tick whatever else wanted it), and each forcing flag"""
    kept = Prechecks() if before is None else before
    gate_reason = cache(lambda: side_reason(side, now))  # read once a tick, and only when asked
    working, launched = side.working(), side.launched_alone()
    reasons = [WHY_MOVED] if found.moved else []
    if kept.checked is None:
        reasons.append(WHY_NO_PRECHECK if before is None else WHY_NEVER_CHECKED)
    elif kept.outside and now - kept.checked >= OUTSIDE_FLOOR:
        reasons.append(WHY_OUTSIDE)
    # #2499: at max_sessions 1 the tick that finds the last launch's session ended (no change
    # check since its launch, whose tick set checked) wants the change check, as a dead one does
    if launched is not None and not working and (kept.checked is None or kept.checked <= launched):
        reasons.append(WHY_SESSION)
    wanted = bool(reasons) or gate_reason() is not None
    held = side.held(working)
    runs = bool(forced) or (wanted and not held)  # S-138-12: whatever checked says
    why: tuple[str, ...] = ()
    if runs:  # #2484: every reason that held, the gate side's read now if a cheaper one wanted it
        named = gate_reason()
        why = (*reasons, *(() if named is None or named in reasons else (named,)), *forced)
    run = PrecheckRun(found.moved, len(found.reads), found.not_modified, why)
    # S-138-13: a move is kept unread until a change check goes through (Prechecked.checked)
    keeps = replace(kept, reads=kept.reads if found.moved else found.reads, default=default)
    return Prechecked(keeps, runs, wanted, run, side.cursor(), found.head, found.reads)
