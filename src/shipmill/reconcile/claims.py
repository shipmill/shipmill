"""A tick's claims (spec 102; spec 173, slice 16): read at most once, released when the gate's own session ended,
renewed while it works, and the lapsed ones of closed items deleted by a sweep. A repo with no writer of claims
(D-54) reads and writes none; a dry run writes none"""

import datetime as dt
from collections.abc import Callable, Collection, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import Claim, Holder, Until
from shipmill.domain.gate.claim_hub import ClaimsHub
from shipmill.domain.gate.gate_records import End, Unpushed
from shipmill.domain.gate.launch import Launch
from shipmill.ops.claim import ClaimRead, delete_lapsed, others, read_claims, release_held, renew_each
from shipmill.reconcile.walking import first_line

type Timed = Callable[[str], AbstractContextManager[None]]
"""A phase of the tick, by name, on its clock (#2484)"""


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


@dataclass(slots=True)
class TickClaims:
    """The claims of one tick. make: the refs' reader and writer, asked for at the first use, None where the
    repo has no writer"""

    make: Callable[[], ClaimsHub | None]
    timed: Timed
    now: dt.datetime
    dry_run: bool = False
    _hub: list[ClaimsHub | None] = field(default_factory=list, init=False)  # () until made
    _reads: list[ClaimRead] | None = field(default=None, init=False)

    def hub(self) -> ClaimsHub | None:
        if not self._hub:
            self._hub.append(self.make())
        return self._hub[0]

    def reads(self) -> list[ClaimRead]:
        """Read once, by the first step that needs them"""
        hub = self.hub()
        if hub is None:
            return []
        if self._reads is None:
            self._reads = read_claims(hub)
        return self._reads

    def others(self, own: Collection[Holder]) -> Mapping[int, Claim]:
        """S-102-4: the live claims of holders other than own, as the walk reads them"""
        with self.timed("claims"):
            return others(self.reads(), own, self.now)

    def release(self, holder: Holder) -> tuple[int, ...]:
        """S-102-9, S-157-2: end every live claim of holder: the numbers, as read. The walk goes on from the
        released claims; a move another writer beat drops the reads, and the walk reads again"""
        hub = self.hub()
        if hub is None:
            return ()
        before = self.reads()
        done = release_held(hub, before, holder, self.now)
        self._reads = None if done.beaten else list(done.reads)
        return tuple(a.number.value for b, a in zip(before, done.reads, strict=True) if a.tip != b.tip)

    def renew(self, launch: Launch, minutes: Callable[[], int]) -> Launch:
        """S-102-9, S-116-15: a working session's claims, renewed once less than half of claim_minutes is left:
        the launch with its new until, the same one when none was due. minutes is asked only of a launch with
        claims, GitHub only when a renewal is due"""
        held = launch.claims
        if held is None or self.dry_run:
            return launch
        lease = minutes()
        if not held.due(self.now, lease):
            return launch
        hub = self.hub()
        if hub is None:
            return launch
        span = dt.timedelta(minutes=lease)
        until = Until.at(self.now + span)
        renew_each(hub, held.numbers, held.holder, until, self.now, span / 2)
        return replace(launch, claims=replace(held, until=until.value))

    def prune(self, opened: Collection[int] | None) -> str | None:
        """S-102-18: delete each lapsed claim on a number the walk's list doesn't name: the sweep record's line,
        None when there was none. It reads nothing itself: a walk that read no claims or no list deletes none"""
        if self.dry_run or self._reads is None or opened is None:
            return None
        hub = self.hub()
        if hub is None:
            return None
        with self.timed("claims"):
            done = delete_lapsed(hub, self._reads, frozenset(opened), self.now)
        if done is None:
            return None
        # a launch later in the tick creates such a ref, since there is none to move
        self._reads = [r for r in self._reads if r.number.value not in done.deleted]
        return done.line()


def release_ended(
    claims: TickClaims,
    launch: Launch,
    end: Callable[[], End],
    save: Callable[[Launch], None],
    report: LimitReport | None,
) -> Launch:
    """S-157-1: the newest launch's claims released on the tick that records its end, and the launch saved
    without them, so they are released once; then a limit end's report, whose log is read only then. report
    None: nothing writes here"""
    if launch.claims is None or claims.dry_run or claims.hub() is None:
        return launch
    with claims.timed("claims"):
        released = claims.release(launch.claims.holder)
    done = replace(launch, claims=None)
    save(done)
    if released and report is not None:
        report_limit(report, launch, end(), released, claims.now)
    return done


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
