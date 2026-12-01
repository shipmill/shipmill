"""Claims on issues and pull requests, as refs on GitHub (spec 102)

A claim is `refs/shipmill/claims/<N>` pointing to a commit on the empty tree whose message
names its holder and the end of its lease. Every write is a compare-and-swap: a take creates
the ref, which GitHub refuses when it exists; a renewal, take-over, or release moves it with
GraphQL's `updateRefs` from the tip read, which GitHub refuses when the tip has moved. Either
refusal reads as taken, never as an error. Claims call no issue, comment, label, or pull
request endpoint, so a claim notifies nobody and leaves the issue's `updatedAt` alone.
"""

import datetime as dt
import re
from collections.abc import Iterator, Sequence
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
    once and no ref is deleted"""
    if read.claim is None or not read.claim.live(now) or read.claim.holder != holder:
        raise ReleaseError(f"{read.number.ref}: only its holder's own live claim is released")
    return _move(hub, read, Claim(read.number, holder, Until.at(now)))


def _move(hub: ClaimsHub, read: ClaimRead, claim: Claim) -> Written:
    """Write a claim commit on the one read and move the ref to it with updateRefs from the tip
    read. GitHub's refusal is untyped, so a failed move reads the ref back: a tip that is
    neither is another writer's (TAKEN), the new commit is a move that landed (WRITTEN), and
    anything else raises naming the ref"""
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
                return Written.WRITTEN
            if tip == read.tip:
                raise ReleaseError(f"{ref} is still at {read.tip}: {refused}") from refused
            return Written.TAKEN
        return Written.WRITTEN


@contextmanager
def _naming(ref: str) -> Iterator[None]:
    """A failed write or read raises naming the ref (S-102-2)"""
    try:
        yield
    except ReleaseError as error:
        if ref in str(error):
            raise
        raise ReleaseError(f"claim {ref}: {error}", error.fix) from error
