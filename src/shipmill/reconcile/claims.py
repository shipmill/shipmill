"""A tick's claims (spec 102; spec 173, slice 16): read at most once, released when the gate's own session ended,
renewed while it works, and the lapsed ones of closed items deleted by a sweep. A repo with no writer of claims
(D-54) reads and writes none; a dry run writes none"""

import datetime as dt
from collections.abc import Callable, Collection, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import Claim, Holder, Until
from shipmill.domain.gate.claim_hub import ClaimsHub
from shipmill.domain.gate.gate_records import End
from shipmill.domain.gate.launch import Launch
from shipmill.ops.claim import ClaimRead, delete_lapsed, others, read_claims, release_held, renew_each
from shipmill.ops.limit_report import LimitReport, report_limit

type Timed = Callable[[str], AbstractContextManager[None]]
"""A phase of the tick, by name, on its clock (#2484)"""


@dataclass(slots=True)
class TickClaims:
    """The claims of one tick. make: the refs' reader and writer, asked for at the first use, None where the
    repo has no writer; urgent: the same refs read and written at the write's reserve (D-238), for a renewal on
    a tick the bucket's pause ends, make's where it is None"""

    make: Callable[[], ClaimsHub | None]
    timed: Timed
    now: dt.datetime
    dry_run: bool = False
    urgent: Callable[[], ClaimsHub | None] | None = None
    _hub: list[ClaimsHub | None] = field(default_factory=list, init=False)  # () until made
    _urgent: list[ClaimsHub | None] = field(default_factory=list, init=False)
    _reads: list[ClaimRead] | None = field(default=None, init=False)

    def hub(self) -> ClaimsHub | None:
        if not self._hub:
            self._hub.append(self.make())
        return self._hub[0]

    def urgent_hub(self) -> ClaimsHub | None:
        if self.urgent is None:
            return self.hub()
        if not self._urgent:
            self._urgent.append(self.urgent())
        return self._urgent[0]

    def due(self, launch: Launch, minutes: Callable[[], int]) -> bool:
        """S-102-9: whether a renewal of the launch's claims is due, GitHub unread"""
        held = launch.claims
        return held is not None and not self.dry_run and held.due(self.now, minutes())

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

    def give_back(self, holder: Holder) -> None:
        """#3676: end the claims of a session that didn't start, read again, since the tick's reads predate them. A
        release that fails leaves them to lapse, and the start's own error stays the tick's"""
        hub = self.hub()
        if hub is None:
            return
        self._reads = None
        try:
            release_held(hub, read_claims(hub), holder, self.now)
        except ShipmillError:
            return

    def renew(self, launch: Launch, minutes: Callable[[], int], *, urgent: bool = False) -> Launch:
        """S-102-9, S-116-15: a working session's claims, renewed once less than half of claim_minutes is left:
        the launch with its new until, the same one when none was due. minutes is asked only of a launch with
        claims, GitHub only when a renewal is due; urgent, through the hub at the write's reserve (D-238)"""
        held = launch.claims
        if held is None or self.dry_run:
            return launch
        lease = minutes()
        if not held.due(self.now, lease):
            return launch
        hub = self.urgent_hub() if urgent else self.hub()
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
