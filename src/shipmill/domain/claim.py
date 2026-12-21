"""What a claim says (spec 102): its number, its holder and the end of its lease, the commit
message that carries them, and the lease's default and bounds.

A `domain` module (#3178, spec 166's C-8): it reads no GitHub, no cache and no clock, so `start`
and `agents` read a claim and its lease without importing `claims`, which writes the refs on
GitHub. The claim message is a git object, not GitHub text, so its grammar is here and not in
the marker codec, and the module is on the import test's RE_ALLOWED by name. `claim_lease.py`
and `claims` import every name back, so a claim is the same class read from any of them.
"""

import datetime as dt
import re
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError

PREFIX = "refs/shipmill/claims/"
_HOLDER = re.compile(r"^\S(?:[^\x00-\x1f\x7f]*\S)?$")  # one line, no edge whitespace
_UNTIL = re.compile(r"\A\d{4}-\d{2}-\d{2}T\d{2}:\d{2}Z\Z", re.ASCII)  # ASCII digits only
_UNTIL_FORMAT = "%Y-%m-%dT%H:%MZ"
_MESSAGE = re.compile(r"\Ashipmill claim #([1-9]\d*)\nholder: (.+)\nuntil: (\S+)\n?\Z", re.ASCII)
CLAIM_MINUTES = 60  # [agents] claim_minutes' default: a lease's length (S-102-15)
MINUTES_MIN, MINUTES_MAX = 15, 24 * 60  # claim_minutes' and `shipmill claim --minutes`' range


@dataclass(frozen=True)
class ClaimNumber:
    """The issue or pull request number a claim is on"""

    value: int

    def __post_init__(self) -> None:
        if isinstance(self.value, bool) or not isinstance(self.value, int) or self.value < 1:
            raise ShipmillError(f"a claim's number is a positive integer; got {self.value!r}")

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
            raise ShipmillError(f"a claim's holder is one line without edge whitespace; got {self.value!r}")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True)
class Until:
    """A lease's end, in UTC to the minute"""

    value: dt.datetime

    def __post_init__(self) -> None:
        moment = self.value
        if moment.utcoffset() != dt.timedelta(0) or moment.second or moment.microsecond:
            raise ShipmillError(f"a claim's until is a UTC time to the minute; got {moment.isoformat()}")

    @classmethod
    def at(cls, moment: dt.datetime) -> Until:
        """The minute the moment falls in; a naive moment is refused"""
        if moment.tzinfo is None:
            raise ShipmillError(f"a claim's until needs a time zone; got {moment.isoformat()}")
        return cls(moment.astimezone(dt.UTC).replace(second=0, microsecond=0))

    @classmethod
    def parse(cls, text: str) -> Until:
        if not _UNTIL.match(text):
            raise ShipmillError(f"a claim's until is YYYY-MM-DDTHH:MMZ; got {text!r}")
        try:
            moment = dt.datetime.strptime(text, _UNTIL_FORMAT)
        except ValueError as error:  # the shape fits, the date doesn't, as 2026-13-01
            raise ShipmillError(f"a claim's until is no date: {text!r}") from error
        return cls(moment.replace(tzinfo=dt.UTC))

    def __str__(self) -> str:
        return self.value.strftime(_UNTIL_FORMAT)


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
        except ShipmillError:
            return None  # an until that is no time: no claim, which holds nothing (spec 102)
        return cls(ClaimNumber(int(found[1])), Holder(found[2]), until)
