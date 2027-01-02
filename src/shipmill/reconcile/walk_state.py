"""Issue 3824, step 2: what the gate's walk (`reconcile.walk`) has read, picked, met and held, `WalkState`, with the
few changes allowed on it, and `Taken`, its one answer for whether a subject is taken: free, held by an earlier item
of the walk, held by a live session, handed within retry, idle, or claimed. An item that names subjects and a
landing row, which names none but the pull request it lands, are each asked through `WalkState.take`"""

import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import Claim
from shipmill.domain.gate.gate_records import Hand, Handed, WaitedItem
from shipmill.domain.gate.item_identity import subjects
from shipmill.domain.gate.start import Held, Room
from shipmill.domain.gate.taken_again import AgainOn, Seen, taken_again
from shipmill.domain.gate.walk_order import BUILD
from shipmill.domain.gate.walk_records import Questions
from shipmill.domain.gate.walked import Picked
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.listing import Listing
from shipmill.domain.reference import ItemRef

# the first item a walk found taken: its row, the hand that took it, the key of its first subject, and
# the claim that took that subject (spec 102), the hand then None
type FirstTaken = tuple[WatchRow, Hand | None, str | None, Claim | None]


class TakenBy(StrEnum):
    FREE = "free"  # nothing holds it: the walk may hand it
    PICKED = "picked"  # an earlier item of this walk holds it (spec 116)
    RUNNING = "running"  # a live session of the gate was handed it or claims it (S-116-7)
    HANDED = "handed"  # its hand holds it: within retry, or past it in a backoff (taken_again)
    IDLE = "idle"  # its hand is idle past retry (spec 061)
    CLAIMED = "claimed"  # another holder's live claim (spec 102)


@dataclass(frozen=True, slots=True)
class Taken:
    """One subject's answer. hand: the hand that holds it, a live session's (RUNNING), the hand it was handed by
    (HANDED), or that hand marked idle with the item its marker names (IDLE); claim: the claim that holds it
    (CLAIMED); days: a free subject's idle hand's whole days, when it is handed once more after idle_days
    (spec 092)"""

    by: TakenBy
    hand: Hand | None = None
    claim: Claim | None = None
    days: int | None = None

    def __post_init__(self) -> None:
        if (self.hand is not None) != (self.by in (TakenBy.RUNNING, TakenBy.HANDED, TakenBy.IDLE)):
            raise ValueError(f"a hand goes with a running, handed or idle subject alone, got {self.by}")
        if (self.claim is not None) != (self.by is TakenBy.CLAIMED):
            raise ValueError(f"a claim goes with a claimed subject alone, got {self.by}")
        if self.days is not None and self.by is not TakenBy.FREE:
            raise ValueError(f"a due idle hand's days go with a free subject alone, got {self.by}")
        if self.by is TakenBy.IDLE and self.hand is not None and not self.hand.idle:
            raise ValueError("an idle subject's hand is marked idle")

    @property
    def free(self) -> bool:
        return self.by is TakenBy.FREE


@dataclass(slots=True)
class WalkState:
    """What a walk has read, picked, met and held so far. The settings it is built with stay; the rest changes by
    its methods, or grows as the walk reads (read, rows, met, held). live: the subjects a live session of the gate
    holds, by number, with the hand it holds each by; claimed: the claims reader, called at most once, when a
    subject would be handed and not before (S-102-10), None: no claim is read"""

    now: dt.datetime
    retry: dt.timedelta
    idle_days: int = 0
    questions: int | None = None
    wip: int | None = None
    live: Mapping[int, Hand] = field(default_factory=dict)
    claimed: Callable[[], Mapping[int, Claim]] | None = None
    waited: dict[ItemRef, WaitedItem] = field(default_factory=dict)  # what hands wait on, as read so far
    picks: list[Picked] = field(default_factory=list)  # spec 116: the untaken items held so far, in walk order
    picked: set[int] = field(default_factory=set)  # and the subjects they hold
    read: list[int] = field(default_factory=list)  # the tiers read, in order
    rows: list[WatchRow] = field(default_factory=list)  # every row the tiers read
    first: FirstTaken | None = None  # the first item found taken
    marked: dict[str, ItemRef | None] = field(default_factory=dict)  # the idle hands, by key, with what each waits on
    met: set[str] = field(default_factory=set)  # the subjects this walk met, by key
    holding: dict[str, Claim] = field(default_factory=dict)  # spec 102: the subjects a claim took, by key
    checks: dict[str, str] = field(default_factory=dict)  # S-137-11: subjects waiting on a new head's checks
    asked: tuple[int, ...] | None = None  # spec 120: the waiting items, once the questions limit is reached
    back: set[int] = field(default_factory=set)  # and the issues of the build rows held back for it
    freed: set[str] = field(default_factory=set)  # the held subjects whose idle hand was due, by key: they drop
    held: dict[int, tuple[Held, ...]] = field(default_factory=dict)  # spec 130: the candidates the predicate held
    flying: tuple[int, ...] | None = None  # S-130-9: the agents' issues in progress, once tier 6 is read
    listing: Listing | None = None  # spec 123: the list read, once read: the blocker clause's waits
    claims: Mapping[int, Claim] | None = None  # the claims, once read

    def claim_on(self, number: int) -> Claim | None:
        """Another holder's live claim on number, the claims read the first time one is asked for (S-102-10)"""
        if self.claimed is None:
            return None
        if self.claims is None:
            self.claims = self.claimed()
        return self.claims.get(number)

    def take(
        self,
        n: int,
        had: Hand | None,
        seen: Callable[[Hand], Seen] | None = None,
        claim: Callable[[int], Claim | None] | None = None,
    ) -> Taken:
        """Whether subject n is taken, asked in this order: an earlier item of the walk holds it, a live session
        does, its hand had does by taken_again's answer (#4028) on what seen says of it, or another holder's
        claim does, read through claim (claim_on when None) only when nothing before holds it. A landing row's
        subject has no hand of its own, so had is None and seen is never asked"""
        if n in self.picked:
            return Taken(TakenBy.PICKED)
        if (busy := self.live.get(n)) is not None:
            return Taken(TakenBy.RUNNING, busy)
        days = None
        if had is not None:
            if seen is None:
                raise ValueError(f"subject {n}: a hand is asked about with what is seen of its subject")
            again = taken_again(had, self.now, self.retry, self.idle_days, seen(had))
            if again.on is AgainOn.NOW:
                days = (self.now - had.at).days if again.idle else None  # spec 092: handed once more, on time
            elif not again.idle:
                return Taken(TakenBy.HANDED, had)
            else:
                return Taken(TakenBy.IDLE, replace(had, idle=True, waits=again.waits))
        claimed_by = (self.claim_on if claim is None else claim)(n)
        if claimed_by is not None:  # S-102-4: another holder works it
            return Taken(TakenBy.CLAIMED, claim=claimed_by)
        return Taken(TakenBy.FREE, days=days)

    def found_taken(self, item: WatchRow, hand: Hand | None, key: str | None, claim: Claim | None) -> None:
        """The first item the walk found taken, kept; a later one changes nothing"""
        if self.first is None:
            self.first = (item, hand, key, claim)

    def claim_holds(self, key: str, claim: Claim) -> None:
        """Spec 102: a claim took the subject; its hand drops at the walk's end"""
        self.holding[key] = claim

    def park(self, key: str, parked: Hand) -> None:
        """An idle hand keeps its mark, with the item its marker names (S-092-2)"""
        self.marked[key] = parked.waits

    def pick(self, picked: Picked, numbers: tuple[int, ...] = ()) -> None:
        """An untaken item held to hand, with the subjects it holds (spec 116)"""
        self.picks.append(picked)
        self.picked.update(numbers)

    def full(self, room: int) -> bool:
        """The walk holds as many items as the gate may start sessions (S-116-8)"""
        return len(self.picks) >= room

    def holds_row(self, item: WatchRow) -> bool:
        """Spec 116: a row two tiers print is held once"""
        return any(p.item == item for p in self.picks)

    def building(self) -> int:
        """S-130-9: the build subjects the walk already holds to hand, which count in progress"""
        return sum(len(subjects(p.item) or ()) for p in self.picks if p.item.kind in BUILD)

    def holds_build(self) -> bool:
        return any(p.item.kind in BUILD for p in self.picks)

    def wip_room(self, more: int = 0) -> Room | None:
        """S-130-9: the room under wip, the agents' issues in progress and the build subjects held, with more"""
        if self.wip is None:
            return None
        if self.flying is None:
            raise ShipmillError(
                "watch_state.py's tier 6 read printed no ISSUES_IN_PROGRESS row while [agents] wip is set;"
                " the gate and its watch_state.py read the config differently"
            )
        return Room(self.wip, self.flying, self.building() + more)

    def limit(self) -> Questions | None:
        """Spec 120: the questions limit, once reached, with the issues of the build rows it held back"""
        if self.questions is None or self.asked is None:
            return None
        return Questions(self.questions, self.asked, tuple(sorted(self.back)))

    def ending(self, handed: Handed) -> Handed:
        """The walk's hands less those of the subjects a claim took (spec 102), and of the held build subjects
        whose idle hand was due (spec 120)"""
        return Handed({k: h for k, h in handed.hands.items() if k not in self.holding and k not in self.freed})

    def lapse(self) -> dt.datetime | None:
        """The first time a claim that took a subject lapses"""
        return min((c.until.value for c in self.holding.values()), default=None)
