"""Claims on issues and pull requests, as refs on GitHub (spec 102)

A claim is `refs/shipmill/claims/<N>` pointing to a commit on the empty tree whose message
names its holder and the end of its lease. Every write is a compare-and-swap: a take creates
the ref, which GitHub refuses when it exists; a renewal, take-over, or release moves it with
GraphQL's `updateRefs` from the tip read, which GitHub refuses when the tip has moved. Either
refusal reads as taken, never as an error. A sweep deletes the lapsed claims of closed items
with `updateRefs` too, each at the tip read (S-102-18). Claims call no issue, comment, label, or pull
request endpoint, so a claim notifies nobody and leaves the issue's `updatedAt` alone.
"""

import datetime as dt
import re
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from shipmill.errors import ReleaseError
from shipmill.github import RefNotMoved, RefTip

PREFIX = "refs/shipmill/claims/"
_HOLDER = re.compile(r"^\S(?:[^\x00-\x1f\x7f]*\S)?$")  # one line, no edge whitespace
_UNTIL = re.compile(r"\A\d{4}-\d{2}-\d{2}T\d{2}:\d{2}Z\Z", re.ASCII)  # ASCII digits only
_UNTIL_FORMAT = "%Y-%m-%dT%H:%MZ"
_SHA = re.compile(r"^[0-9a-f]{40}$")
_MESSAGE = re.compile(r"\Ashipmill claim #([1-9]\d*)\nholder: (.+)\nuntil: (\S+)\n?\Z", re.ASCII)
CLAIM_MINUTES = 60  # [agents] claim_minutes' default: a lease's length (S-102-15)
MINUTES_MIN, MINUTES_MAX = 15, 24 * 60  # claim_minutes' and `shipmill claim --minutes`' range
HOLDER_ENV = "SHIPMILL_CLAIM_HOLDER"  # the holder `shipmill claim` writes as, when no --holder names one


@dataclass(frozen=True)
class ClaimNumber:
    """The issue or pull request number a claim is on"""

    value: int

    def __post_init__(self) -> None:
        if isinstance(self.value, bool) or not isinstance(self.value, int) or self.value < 1:
            raise ReleaseError(f"a claim's number is a positive integer; got {self.value!r}")

    @property
    def ref(self) -> str:
        return f"{PREFIX}{self.value}"

    def __str__(self) -> str:
        return f"#{self.value}"


@dataclass(frozen=True)
class Holder:
    """Who holds a claim: `gate <session id>`, or the id `shipmill claim` printed"""

    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or not _HOLDER.match(self.value):
            raise ReleaseError(f"a claim's holder is one line without edge whitespace; got {self.value!r}")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True)
class Until:
    """A lease's end, in UTC to the minute"""

    value: dt.datetime

    def __post_init__(self) -> None:
        moment = self.value
        if moment.utcoffset() != dt.timedelta(0) or moment.second or moment.microsecond:
            raise ReleaseError(f"a claim's until is a UTC time to the minute; got {moment.isoformat()}")

    @classmethod
    def at(cls, moment: dt.datetime) -> Until:
        """The minute the moment falls in; a naive moment is refused"""
        if moment.tzinfo is None:
            raise ReleaseError(f"a claim's until needs a time zone; got {moment.isoformat()}")
        return cls(moment.astimezone(dt.UTC).replace(second=0, microsecond=0))

    @classmethod
    def parse(cls, text: str) -> Until:
        if not _UNTIL.match(text):
            raise ReleaseError(f"a claim's until is YYYY-MM-DDTHH:MMZ; got {text!r}")
        try:
            moment = dt.datetime.strptime(text, _UNTIL_FORMAT)
        except ValueError as error:  # the shape fits, the date doesn't, as 2026-13-01
            raise ReleaseError(f"a claim's until is no date: {text!r}") from error
        return cls(moment.replace(tzinfo=dt.UTC))

    def __str__(self) -> str:
        return self.value.strftime(_UNTIL_FORMAT)


@dataclass(frozen=True)
class CommitSha:
    """A claim commit's sha"""

    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or not _SHA.match(self.value):
            raise ReleaseError(f"a commit sha is 40 lowercase hex digits; got {self.value!r}")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True)
class Claim:
    """What a claim commit says: the number, its holder, and the lease's end"""

    number: ClaimNumber
    holder: Holder
    until: Until

    @property
    def message(self) -> str:
        return f"shipmill claim {self.number}\nholder: {self.holder}\nuntil: {self.until}"

    def live(self, now: dt.datetime) -> bool:
        """Live while until is after now; lapsed from then on"""
        return self.until.value > now

    @classmethod
    def parse(cls, message: str) -> Claim | None:
        """The claim a commit's message says, or None for a message that isn't its three lines"""
        found = _MESSAGE.match(message)
        if found is None or not _HOLDER.match(found[2]):
            return None
        try:
            until = Until.parse(found[3])
        except ReleaseError:
            return None  # an until that is no time: no claim, which holds nothing (spec 102)
        return cls(ClaimNumber(int(found[1])), Holder(found[2]), until)


@dataclass(frozen=True)
class ClaimRead:
    """A claim ref as read: its number, its tip, and the claim its message says (None when the
    message isn't one, an unreadable claim that holds nothing)"""

    number: ClaimNumber
    tip: CommitSha
    claim: Claim | None

    def live(self, now: dt.datetime) -> bool:
        return self.claim is not None and self.claim.live(now)


class Written(StrEnum):
    """How a claim write ended: it landed, or another writer holds the ref"""

    WRITTEN = "written"
    TAKEN = "taken"


class ClaimsHub(Protocol):
    """What claims ask of GitHub (GhCli is one): git commits and refs, nothing else"""

    def create_commit(self, message: str, parents: Sequence[str]) -> str: ...

    def create_ref(self, ref: str, sha: str) -> bool: ...

    def update_ref(self, ref: str, before: str, after: str) -> None: ...

    def ref_tip(self, ref: str) -> str: ...

    def matching_refs(self, prefix: str) -> list[RefTip]: ...

    def commit_messages(self, shas: Sequence[str]) -> dict[str, str]: ...

    def delete_refs(self, tips: Sequence[RefTip]) -> None: ...


class SplitHub:
    """A gate tick's ClaimsHub (#2201): the claims read (matching refs and commit messages) goes
    through reader, the tick's reads (spec 093), and the writes, with the read-back of a refused
    updateRefs, through the writer write makes at the first write, once; a tick that writes no
    claim makes none, so it mints no write token"""

    __slots__ = ("_reader", "_write", "_writer")

    def __init__(self, reader: ClaimsHub, write: Callable[[], ClaimsHub]) -> None:
        self._reader = reader
        self._write = write
        self._writer: ClaimsHub | None = None

    def _written(self) -> ClaimsHub:
        if self._writer is None:
            self._writer = self._write()
        return self._writer

    def create_commit(self, message: str, parents: Sequence[str]) -> str:
        return self._written().create_commit(message, parents)

    def create_ref(self, ref: str, sha: str) -> bool:
        return self._written().create_ref(ref, sha)

    def update_ref(self, ref: str, before: str, after: str) -> None:
        self._written().update_ref(ref, before, after)

    def ref_tip(self, ref: str) -> str:
        """A failed move's read-back, through the writer whose move it reads (S-102-16)"""
        return self._written().ref_tip(ref)

    def delete_refs(self, tips: Sequence[RefTip]) -> None:
        self._written().delete_refs(tips)

    def matching_refs(self, prefix: str) -> list[RefTip]:
        return self._reader.matching_refs(prefix)

    def commit_messages(self, shas: Sequence[str]) -> dict[str, str]:
        return self._reader.commit_messages(shas)


def read_claims(hub: ClaimsHub) -> list[ClaimRead]:
    """Every claim ref with its tip and what its message says, by number"""
    tips = [(_number_of(tip.ref), CommitSha(tip.sha)) for tip in hub.matching_refs(PREFIX)]
    messages = hub.commit_messages([str(sha) for _, sha in tips]) if tips else {}
    reads = []
    for number, sha in tips:
        message = messages.get(str(sha))  # none: the ref points to no commit
        claim = None if message is None else Claim.parse(message)
        reads.append(ClaimRead(number, sha, None if claim is None or claim.number != number else claim))
    return sorted(reads, key=lambda r: r.number.value)


def _number_of(ref: str) -> ClaimNumber:
    suffix = ref.removeprefix(PREFIX)
    if not ref.startswith(PREFIX) or not suffix.isascii() or not suffix.isdecimal() or suffix.startswith("0"):
        raise ReleaseError(f"{ref} is under {PREFIX} but names no issue or pull request number")
    return ClaimNumber(int(suffix))


def take(hub: ClaimsHub, claim: Claim) -> Written:
    """Take a free number: create its ref at a parentless claim commit; TAKEN when the ref
    exists (GitHub's 422), with nothing more written"""
    ref = claim.number.ref
    with _naming(ref):
        sha = CommitSha(hub.create_commit(claim.message, []))
        return Written.WRITTEN if hub.create_ref(ref, str(sha)) else Written.TAKEN


def renew(hub: ClaimsHub, read: ClaimRead, claim: Claim, now: dt.datetime) -> Written:
    """Renew the holder's own live claim to the claim's until"""
    if read.claim is None or not read.claim.live(now) or read.claim.holder != claim.holder:
        raise ReleaseError(f"{read.number.ref}: only its holder's own live claim is renewed")
    return _move(hub, read, claim)


def take_over(hub: ClaimsHub, read: ClaimRead, claim: Claim, now: dt.datetime) -> Written:
    """Take over a claim that holds nothing: lapsed, or unreadable"""
    if read.live(now):
        raise ReleaseError(f"{read.number.ref}: a live claim isn't taken over")
    return _move(hub, read, claim)


def release(hub: ClaimsHub, read: ClaimRead, holder: Holder, now: dt.datetime) -> Written:
    """Release the holder's own live claim: until becomes the time of the write, so it lapses at
    once; its ref stays until a sweep deletes it once its item is closed (S-102-18)"""
    if read.claim is None or not read.claim.live(now) or read.claim.holder != holder:
        raise ReleaseError(f"{read.number.ref}: only its holder's own live claim is released")
    return _move(hub, read, Claim(read.number, holder, Until.at(now)))


def _move(hub: ClaimsHub, read: ClaimRead, claim: Claim) -> Written:
    """_moved, as how the write ended"""
    return Written.TAKEN if _moved(hub, read, claim) is None else Written.WRITTEN


def _moved(hub: ClaimsHub, read: ClaimRead, claim: Claim) -> CommitSha | None:
    """Write a claim commit on the one read and move the ref to it with updateRefs from the tip
    read: the new tip, None when another writer holds the ref. GitHub's refusal is untyped, so a
    failed move reads the ref back: a tip that is neither is another writer's (None), the new
    commit is a move that landed, and anything else raises naming the ref"""
    if claim.number != read.number:
        raise ReleaseError(f"{read.number.ref}: a claim on {claim.number} isn't written there")
    ref = read.number.ref
    with _naming(ref):
        after = CommitSha(hub.create_commit(claim.message, [str(read.tip)]))
        try:
            hub.update_ref(ref, str(read.tip), str(after))
        except RefNotMoved as refused:
            tip = CommitSha(hub.ref_tip(ref))
            if tip == after:
                return after
            if tip == read.tip:
                raise ReleaseError(f"{ref} is still at {read.tip}: {refused}") from refused
            return None
        return after


class Outcome(StrEnum):
    """How `shipmill claim` ended (S-102-11, S-102-12)"""

    CLAIMED = "claimed"  # taken, taken over, or renewed
    RELEASED = "released"
    NOT_CLAIMED = "not claimed"  # a release with no live claim to release
    HELD = "held"  # another holder's live claim, so nothing more was written


@dataclass(frozen=True)
class Answer:
    """What `shipmill claim` says: its outcome on the number, and the claim it names: the one
    written, or, held, another holder's live claim (None when the writer that took the number
    meanwhile left a claim that can't be read)"""

    outcome: Outcome
    number: ClaimNumber
    claim: Claim | None = None

    @property
    def code(self) -> int:
        """Exit 1 when another holder holds the number, else 0"""
        return 1 if self.outcome is Outcome.HELD else 0

    def line(self) -> str:
        found = self.claim
        if self.outcome is Outcome.NOT_CLAIMED:
            return f"{self.number} not claimed"
        if found is None:
            if self.outcome is not Outcome.HELD:
                raise ReleaseError(f"{self.number}: a claim {self.outcome} names its claim")
            return f"{self.number} claimed by another holder meanwhile"
        if self.outcome is Outcome.HELD:
            return f"{self.number} claimed by {found.holder} until {found.until}"
        if self.outcome is Outcome.RELEASED:
            return f"released {self.number} as {found.holder}"
        return f"claimed {self.number} until {found.until} as {found.holder}"


def read_claim(hub: ClaimsHub, number: ClaimNumber) -> ClaimRead | None:
    """The number's claim ref as read, None when it has none"""
    return next((read for read in read_claims(hub) if read.number == number), None)


def claim(hub: ClaimsHub, wanted: Claim, now: dt.datetime) -> Answer:
    """`shipmill claim <N>` (S-102-11): take a free number, take over a lapsed or unreadable
    claim, renew the holder's own live claim; another holder's live claim writes nothing"""
    read = read_claim(hub, wanted.number)
    if read is None:
        written = take(hub, wanted)
    elif read.claim is not None and read.claim.live(now):
        if read.claim.holder != wanted.holder:
            return Answer(Outcome.HELD, wanted.number, read.claim)
        written = renew(hub, read, wanted, now)
    else:
        written = take_over(hub, read, wanted, now)
    if written is Written.WRITTEN:
        return Answer(Outcome.CLAIMED, wanted.number, wanted)
    beaten = _taken(hub, wanted.number, now)
    if beaten.claim is not None and beaten.claim.holder == wanted.holder:  # the holder's own renewal won
        return Answer(Outcome.CLAIMED, wanted.number, beaten.claim)
    return beaten


def release_claim(hub: ClaimsHub, number: ClaimNumber, holder: Holder, now: dt.datetime) -> Answer:
    """`shipmill claim <N> --release` (S-102-12): release the holder's own live claim; another
    holder's live claim writes nothing, and with no live claim there is nothing to release"""
    read = read_claim(hub, number)
    if read is None or read.claim is None or not read.claim.live(now):
        return Answer(Outcome.NOT_CLAIMED, number)
    if read.claim.holder != holder:
        return Answer(Outcome.HELD, number, read.claim)
    if release(hub, read, holder, now) is Written.WRITTEN:
        return Answer(Outcome.RELEASED, number, Claim(number, holder, Until.at(now)))
    return _taken(hub, number, now)


def _taken(hub: ClaimsHub, number: ClaimNumber, now: dt.datetime) -> Answer:
    """A write another writer beat: the claim it left, read back"""
    read = read_claim(hub, number)
    held = None if read is None or read.claim is None or not read.claim.live(now) else read.claim
    return Answer(Outcome.HELD, number, held)


def others(reads: Sequence[ClaimRead], own: Collection[Holder], now: dt.datetime) -> dict[int, Claim]:
    """The gate's walk (S-102-4): each live claim whose holder isn't one of own, by number; a
    lapsed or unreadable claim holds nothing (spec 102)"""
    return {
        r.number.value: r.claim
        for r in reads
        if r.claim is not None and r.claim.live(now) and r.claim.holder not in own
    }


def claim_each(
    hub: ClaimsHub, reads: Sequence[ClaimRead], numbers: Sequence[int], holder: Holder, until: Until, now: dt.datetime
) -> tuple[int, ...]:
    """The gate's launch (S-102-3, S-102-6, S-102-8): claim each number for holder until until,
    from the claims the walk read: take a number with no ref, take over a lapsed or unreadable
    claim with a commit parented on it; a live claim, or a write another writer beat, is no
    number of the launch's. The numbers claimed, in order"""
    found = {r.number.value: r for r in reads}
    won = []
    for n in numbers:
        wanted = Claim(ClaimNumber(n), holder, until)
        read = found.get(n)
        if read is None:
            written = take(hub, wanted)
        elif read.live(now):
            continue  # claimed since the walk read it as free, or the walk's own read is older
        else:
            written = take_over(hub, read, wanted, now)
        if written is Written.WRITTEN:
            won.append(n)
    return tuple(won)


def renew_each(
    hub: ClaimsHub, numbers: Collection[int], holder: Holder, until: Until, now: dt.datetime, within: dt.timedelta
) -> int:
    """S-102-9: renew each of holder's live claims on numbers whose until is less than within
    away, to until; one further out, lapsed, or another holder's is left. How many it renewed"""
    renewed = 0
    for read in read_claims(hub):
        found = read.claim
        if read.number.value not in numbers or found is None or found.holder != holder or not found.live(now):
            continue
        if found.until.value - now >= within:
            continue
        if renew(hub, read, Claim(read.number, holder, until), now) is Written.WRITTEN:
            renewed += 1
    return renewed


@dataclass(frozen=True)
class Released:
    """What release_held did: the claims as they stand after it, each released one at its new
    tip, and whether another writer moved one of them meanwhile, so the reads are stale"""

    reads: tuple[ClaimRead, ...]
    beaten: bool = False


def release_held(hub: ClaimsHub, reads: Sequence[ClaimRead], holder: Holder, now: dt.datetime) -> Released:
    """S-102-9, S-157-2: release each of holder's live claims among the reads, whatever its
    number, its until the time of the write; another holder's, a lapsed one, an unreadable one,
    or one another writer moved meanwhile is left. It reads nothing itself"""
    after: list[ClaimRead] = []
    beaten = False
    for read in reads:
        found = read.claim
        if found is None or found.holder != holder or not found.live(now):
            after.append(read)
            continue
        lapsed = Claim(read.number, holder, Until.at(now))
        tip = _moved(hub, read, lapsed)
        beaten = beaten or tip is None
        after.append(read if tip is None else ClaimRead(read.number, tip, lapsed))
    return Released(tuple(after), beaten)


DELETES_PER_CALL = 100  # the refs one updateRefs deletes (S-102-18)


@dataclass(frozen=True)
class Pruned:
    """What a sweep's delete of the lapsed claims of closed items did (S-102-18): the numbers
    deleted, those whose delete failed, and the first failure's line"""

    deleted: tuple[int, ...]
    failed: tuple[int, ...] = ()
    error: str | None = None

    def __post_init__(self) -> None:
        if not self.deleted and not self.failed:
            raise ReleaseError("a delete of lapsed claims names the claims it deleted or failed to")
        if (self.error is None) != (not self.failed):
            raise ReleaseError("a delete of lapsed claims has an error line when, and only when, one failed")

    def line(self) -> str:
        """`deleted <n> of <total> lapsed claims of closed items`, then `; not deleted: #N, ...:
        <error>` when a delete failed: sweep.json's claims"""
        total = len(self.deleted) + len(self.failed)
        said = f"deleted {len(self.deleted)} of {total} lapsed {'claim' if total == 1 else 'claims'} of closed items"
        if not self.failed:
            return said
        return f"{said}; not deleted: {', '.join(f'#{n}' for n in self.failed)}: {self.error}"


def closed_lapsed(reads: Sequence[ClaimRead], opened: Collection[int], now: dt.datetime) -> list[ClaimRead]:
    """S-102-18: each claim whose until has passed on a number opened doesn't name; a live
    claim, a lapsed one of an open item, and an unreadable one (no until) are none"""
    return [r for r in reads if r.claim is not None and not r.claim.live(now) and r.number.value not in opened]


def delete_lapsed(
    hub: ClaimsHub, reads: Sequence[ClaimRead], opened: Collection[int], now: dt.datetime
) -> Pruned | None:
    """S-102-18: delete the refs of closed_lapsed's claims at the tips read, DELETES_PER_CALL
    to an updateRefs; a refused batch is tried again one ref a call, and a ref whose delete is
    refused, its tip moved since the read or any other failure, is left and named, never
    raised. None when there is nothing to delete, with no call made"""
    gone = closed_lapsed(reads, opened, now)
    if not gone:
        return None
    deleted: list[int] = []
    failed: list[int] = []
    errors: list[str] = []
    for start in range(0, len(gone), DELETES_PER_CALL):
        batch = gone[start : start + DELETES_PER_CALL]
        if len(batch) > 1 and _deleted(hub, batch, []):  # a refused batch's error: its refs' own follow
            deleted += [r.number.value for r in batch]
            continue
        for read in batch:
            (deleted if _deleted(hub, [read], errors) else failed).append(read.number.value)
    return Pruned(tuple(deleted), tuple(failed), errors[0] if failed else None)


def _deleted(hub: ClaimsHub, reads: Sequence[ClaimRead], errors: list[str]) -> bool:
    """Whether one updateRefs deleted the reads' refs; a failure's first line goes to errors"""
    try:
        hub.delete_refs([RefTip(r.number.ref, str(r.tip)) for r in reads])
    except ReleaseError as error:  # RefNotMoved, or the call itself failing: the ref stays (S-102-18)
        told = str(error).splitlines()
        errors.append(told[0][:300] if told else type(error).__name__)
        return False
    return True


def listed(reads: Sequence[ClaimRead], now: dt.datetime) -> list[ClaimRead]:
    """`shipmill claim --list` (S-102-13): the live claims, oldest until first, then the
    unreadable ones by number; a lapsed claim holds nothing and is left out"""
    live = [r for r in reads if r.claim is not None and r.claim.live(now)]
    unreadable = sorted((r for r in reads if r.claim is None), key=lambda r: r.number.value)
    return [*sorted(live, key=_until_of), *unreadable]


def _until_of(read: ClaimRead) -> tuple[dt.datetime, int]:
    if read.claim is None:
        raise ReleaseError(f"{read.number.ref} is unreadable and has no until")
    return read.claim.until.value, read.number.value


def list_line(read: ClaimRead) -> str:
    """`#<N> <holder> until <time>`, or `#<N> unreadable`"""
    found = read.claim
    return f"{read.number} unreadable" if found is None else f"{read.number} {found.holder} until {found.until}"


def list_record(read: ClaimRead) -> dict[str, object]:
    """One claim of `shipmill claim --list --json`"""
    found = read.claim
    return {
        "number": read.number.value,
        "holder": None if found is None else str(found.holder),
        "until": None if found is None else str(found.until),
        "unreadable": found is None,
    }


@contextmanager
def _naming(ref: str) -> Iterator[None]:
    """A failed write or read raises naming the ref (S-102-2)"""
    try:
        yield
    except ReleaseError as error:
        if ref in str(error):
            raise
        raise ReleaseError(f"claim {ref}: {error}", error.fix) from error
