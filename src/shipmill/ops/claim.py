"""Claims (spec 102): `shipmill claim`, and a gate's tick, which claims, renews and releases by the same
compare-and-swap.

A claim is `refs/shipmill/claims/<N>` at a commit whose message names its holder and the end of its
lease. Every write goes through `swap`: GitHub refuses it when the ref isn't where it was read, so of two
writers one wins, and the other reads who did"""

import datetime as dt
import shlex
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import PREFIX, Claim, ClaimNumber, Holder, Until
from shipmill.domain.gate.claim_hub import ClaimsHub, RefNotMoved, RefTip
from shipmill.domain.items.graph import Action, Answer, Take
from shipmill.domain.items.hub import Unsettled
from shipmill.domain.items.kind import Kind
from shipmill.domain.reference import ItemRef
from shipmill.ops.item_answer import Answered
from shipmill.ops.refusal import Code, refuse
from shipmill.ops.result import Result

NAME = "claim"
HOLDER_ENV = "SHIPMILL_CLAIM_HOLDER"
"""The holder a gate's session claims as, when no `--holder` names one"""

DELETES_PER_CALL = 100


@dataclass(frozen=True, slots=True)
class ClaimRead:
    """A claim's ref as read: its number, its tip, and what its commit says, None when that is no claim,
    which holds nothing"""

    number: ClaimNumber
    tip: str
    claim: Claim | None

    def live(self, now: dt.datetime) -> bool:
        return self.claim is not None and self.claim.live(now)

    def held_by(self, holder: Holder, now: dt.datetime) -> bool:
        return self.claim is not None and self.claim.live(now) and self.claim.holder == holder


def read_claims(hub: ClaimsHub) -> list[ClaimRead]:
    """Every claim's ref, by number"""
    tips = {_number_of(tip.ref): tip.sha for tip in hub.matching_refs(PREFIX)}
    messages = hub.commit_messages(list(tips.values())) if tips else {}
    said = {number: Claim.parse(messages.get(sha, "")) for number, sha in tips.items()}
    return [
        ClaimRead(number, tips[number], claim if claim is not None and claim.number == number else None)
        for number, claim in sorted(said.items(), key=lambda found: found[0].value)
    ]


def _number_of(ref: str) -> ClaimNumber:
    number = ref.removeprefix(PREFIX)
    if not ref.startswith(PREFIX) or not number.isascii() or not number.isdecimal() or number.startswith("0"):
        raise ShipmillError(f"{ref} is under {PREFIX} but names no issue or pull request number")
    return ClaimNumber(int(number))


def swap(hub: ClaimsHub, read: ClaimRead | None, claim: Claim) -> str | None:
    """Put the claim where read was, None for a number with no ref: the new tip, or None when another
    writer came first. A write GitHub refused or didn't answer is settled by where the ref points now"""
    ref = claim.number.ref
    if read is not None and read.number != claim.number:
        raise ShipmillError(f"{read.number.ref}: a claim on {claim.number} isn't written there")
    with _naming(ref):
        after = hub.create_commit(claim.message, [] if read is None else [read.tip])
        try:
            if read is None:
                return after if hub.create_ref(ref, after) else None
            hub.update_ref(ref, read.tip, after)
        except RefNotMoved as refused:
            tip = hub.ref_tip(ref)
            if tip is None or (read is not None and tip == read.tip):
                stands = "isn't there" if tip is None else f"is still at {tip}"
                raise ShipmillError(f"{ref} {stands}: {refused}") from refused
            return after if tip == after else None
        return after


@contextmanager
def _naming(ref: str) -> Iterator[None]:
    """A failure names the ref"""
    try:
        yield
    except ShipmillError as error:
        if ref in str(error):
            raise
        fix = None if isinstance(error, Unsettled) else error.fix  # a stray commit is no item to look for
        raise ShipmillError(f"claim {ref}: {error}", fix) from error


# -- `shipmill claim` ----------------------------------------------------------------------------


class Outcome(StrEnum):
    CLAIMED = "claimed"
    RELEASED = "released"
    NOT_CLAIMED = "not claimed"
    """A release with no live claim to release"""
    HELD = "held"
    """Another holder's claim is live; nothing was written"""
    NOT_READY = "not ready"
    """With `--build`, the item's start doesn't allow a build; nothing was written"""


@dataclass(frozen=True, slots=True, kw_only=True)
class Claimed(Result):
    """How a claim or a release ended. `holder` and `until` are the claim's that stands, null when none does
    or it can't be read. `take` is the start read for `--build`"""

    item: ItemRef
    outcome: Outcome
    holder: Holder | None = None
    until: Until | None = None
    take: Take | None = None


type Start = Callable[[Claim | None], Answered]
"""The item's graph read live, and its take beside it (spec 162 section 9), given another holder's
live claim on it"""


def claim(
    hub: ClaimsHub,
    item: ItemRef,
    holder: Holder,
    until: Until,
    now: dt.datetime,
    start: Start | None = None,
    asked: int | None = None,
) -> Claimed:
    """Take the item's claim, take over one that holds nothing, or renew the holder's own, which ends no
    sooner than it did unless until is the minutes asked for by name. With start, only when the item may be
    built now"""
    number = ClaimNumber(item.number)
    reads = read_claims(hub)
    read = _of(reads, number)
    own = read.claim if read is not None and read.held_by(holder, now) else None
    if own is not None and asked is None:
        until = max(until, own.until, key=lambda end: end.value)
    wanted = Claim(number, holder, until)
    take = None
    if start is not None:
        take = _start_take(start(others(reads, (holder,), now).get(item.number)), item)
        if (take.answer, take.action) != (Answer.YES, Action.BUILD):
            return Claimed(NAME, item=item, outcome=Outcome.NOT_READY, take=take)
    if read is not None and read.live(now) and not read.held_by(holder, now):
        return _ended(item, Outcome.HELD, read.claim, take)
    try:
        if swap(hub, read, wanted) is not None:
            return _ended(item, Outcome.CLAIMED, wanted, take)
        stands = _standing(hub, number, now)
    except ShipmillError as error:  # a rerun with another holder would read this run's own claim as someone's
        build = "" if start is None else " --build"  # the rerun reads the start again
        minutes = "" if asked is None else f" --minutes {asked}"  # without them it keeps a longer lease
        again = f"run `{cli_command()} claim {item.number}{build}{minutes} --holder {shlex.quote(str(holder))}` again"
        raise ShipmillError(str(error), error.fix or again) from error
    renewed = stands is not None and stands.holder == holder  # the holder's other renewal won
    return _ended(item, Outcome.CLAIMED if renewed else Outcome.HELD, stands, take)


def release(hub: ClaimsHub, item: ItemRef, holder: Holder, now: dt.datetime) -> Claimed:
    """End the holder's own live claim now. Its ref stays until a sweep finds its item closed"""
    number = ClaimNumber(item.number)
    read = _of(read_claims(hub), number)
    if read is None or not read.live(now):
        return Claimed(NAME, item=item, outcome=Outcome.NOT_CLAIMED)
    if not read.held_by(holder, now):
        return _ended(item, Outcome.HELD, read.claim)
    ended = Claim(number, holder, Until.at(now))
    if swap(hub, read, ended) is not None:
        return _ended(item, Outcome.RELEASED, ended)
    return _ended(item, Outcome.HELD, _standing(hub, number, now))


def _ended(item: ItemRef, outcome: Outcome, found: Claim | None, take: Take | None = None) -> Claimed:
    holder, until = (None, None) if found is None else (found.holder, found.until)
    return Claimed(NAME, item=item, outcome=outcome, holder=holder, until=until, take=take)


def _of(reads: Sequence[ClaimRead], number: ClaimNumber) -> ClaimRead | None:
    return next((read for read in reads if read.number == number), None)


def _standing(hub: ClaimsHub, number: ClaimNumber, now: dt.datetime) -> Claim | None:
    """The live claim another writer left"""
    read = _of(read_claims(hub), number)
    return read.claim if read is not None and read.live(now) else None


def _start_take(found: Answered, item: ItemRef) -> Take:
    """S-162-34: the root's take `ops/item_answer.py` gives beside its graph, no node's"""
    node = found.graph.nodes[found.graph.root]
    if node.kind is not Kind.ISSUE:
        kind = "an unread item" if node.kind is None else f"a {node.kind.value}"
        said = f"claim --build takes an issue, and {item} is {kind}; no claim was written"
        raise refuse(Code.NOT_THIS_KIND, said, rule="S-161-38")
    return found.take


@dataclass(frozen=True, slots=True)
class Listed:
    """A claim of `claim --list`; `unreadable` when its ref's commit says no claim"""

    number: int
    holder: Holder | None
    until: Until | None
    unreadable: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class ClaimList(Result):
    """The claims of open items. `unread` is why the items' states couldn't be read, and then every claim is
    listed"""

    claims: tuple[Listed, ...]
    unread: str | None = None


type Closed = Callable[[Sequence[int]], Collection[int]]
"""Which of the numbers are closed items"""


def listing(hub: ClaimsHub, closed: Closed, now: dt.datetime) -> ClaimList:
    """The live claims of open items, the one that lapses first at the top, then the unreadable ones by number"""
    reads = read_claims(hub)
    live = sorted((r.claim for r in reads if r.claim and r.claim.live(now)), key=lambda c: c.until.value)
    rows = [Listed(c.number.value, c.holder, c.until, False) for c in live]
    rows += [Listed(r.number.value, None, None, True) for r in reads if r.claim is None]
    if not rows:
        return ClaimList(NAME, claims=())
    try:
        done = closed([row.number for row in rows])
    except ShipmillError as error:
        return ClaimList(NAME, claims=tuple(rows), unread=str(error))
    return ClaimList(NAME, claims=tuple(row for row in rows if row.number not in done))


# -- a gate's tick -------------------------------------------------------------------------------


def others(reads: Sequence[ClaimRead], own: Collection[Holder], now: dt.datetime) -> dict[int, Claim]:
    """Each live claim of a holder that isn't one of own, by number"""
    return {r.number.value: r.claim for r in reads if r.claim and r.claim.live(now) and r.claim.holder not in own}


def claim_each(
    hub: ClaimsHub, reads: Sequence[ClaimRead], numbers: Sequence[int], holder: Holder, until: Until, now: dt.datetime
) -> tuple[int, ...]:
    """Claim each number for a launch, from the claims its walk read: the numbers won, in order. A live
    claim is never the launch's"""
    found = {read.number.value: read for read in reads}
    free = [n for n in numbers if n not in found or not found[n].live(now)]
    return tuple(n for n in free if swap(hub, found.get(n), Claim(ClaimNumber(n), holder, until)) is not None)


def renew_each(
    hub: ClaimsHub, numbers: Collection[int], holder: Holder, until: Until, now: dt.datetime, within: dt.timedelta
) -> int:
    """Renew to until each of the holder's live claims on numbers that ends in less than within: how many"""
    due = [
        read
        for read in read_claims(hub)
        if read.number.value in numbers
        and read.held_by(holder, now)
        and read.claim is not None
        and read.claim.until.value - now < within
    ]
    return sum(swap(hub, read, Claim(read.number, holder, until)) is not None for read in due)


@dataclass(frozen=True, slots=True)
class Released:
    """The claims as they stand after a release, and whether another writer moved one meanwhile, so the
    reads are stale"""

    reads: tuple[ClaimRead, ...]
    beaten: bool = False


def release_held(hub: ClaimsHub, reads: Sequence[ClaimRead], holder: Holder, now: dt.datetime) -> Released:
    """End now each of the holder's live claims among the reads, reading none again"""
    after = list(reads)
    beaten = False
    for place, read in enumerate(reads):
        if not read.held_by(holder, now):
            continue
        ended = Claim(read.number, holder, Until.at(now))
        tip = swap(hub, read, ended)
        if tip is None:
            beaten = True
        else:
            after[place] = ClaimRead(read.number, tip, ended)
    return Released(tuple(after), beaten)


@dataclass(frozen=True, slots=True)
class Pruned:
    """What a sweep did with the lapsed claims of closed items: the numbers deleted, those left, and why the
    first was left"""

    deleted: tuple[int, ...]
    failed: tuple[int, ...] = ()
    error: str | None = None

    def line(self) -> str:
        """The sweep record's line"""
        total = len(self.deleted) + len(self.failed)
        said = f"deleted {len(self.deleted)} of {total} lapsed {'claim' if total == 1 else 'claims'} of closed items"
        if not self.failed:
            return said
        return f"{said}; not deleted: {', '.join(f'#{n}' for n in self.failed)}: {self.error}"


def delete_lapsed(
    hub: ClaimsHub, reads: Sequence[ClaimRead], opened: Collection[int], now: dt.datetime
) -> Pruned | None:
    """Delete each lapsed claim on a number opened doesn't name, None when there is none. A refused batch
    is tried again one ref at a time, and a ref that still can't be deleted is named, never raised"""
    gone = [r for r in reads if r.claim and not r.live(now) and r.number.value not in opened]
    if not gone:
        return None
    why: dict[int, str] = {}
    for at in range(0, len(gone), DELETES_PER_CALL):
        batch = gone[at : at + DELETES_PER_CALL]
        if len(batch) > 1 and _undeleted(hub, batch) is None:
            continue
        for read in batch:
            error = _undeleted(hub, [read])
            if error is not None:
                why[read.number.value] = error
    deleted = tuple(r.number.value for r in gone if r.number.value not in why)
    return Pruned(deleted, tuple(why), next(iter(why.values()), None))


def _undeleted(hub: ClaimsHub, reads: Sequence[ClaimRead]) -> str | None:
    """Why the reads' refs weren't deleted, in one line; None when they were"""
    try:
        hub.delete_refs([RefTip(r.number.ref, r.tip) for r in reads])
    except ShipmillError as error:
        return next(iter(str(error).splitlines()), type(error).__name__)[:300]
    return None
