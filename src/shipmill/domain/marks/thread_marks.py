"""The thread kinds a session writes on an item, as every reader reads them (#2960, spec 160
part 3d): the `handoff`, `still-waits`, `verified`, `close-confirmed`, `check` and
`veto-handled` kinds of `codec.MARKS`, read through `codec.opening` and written through
`codec.render`.

A session writes each from the skills' templates (comments.md, needs-decision.md), its comment
opening with the pair `shipmill marker render <kind> key=value...` prints (D1); the permission
notice's close writes `verified` too, as the App, through `pair`:

- `handoff check=yes? step=<text>? waits=<refs>?`: an item handed to its person, the step it
  hands over (shown by `status --item`) and the items the step waits on, which `status --item`
  warns about when one waits on the item (D8)
- `still-waits`, `verified`, `close-confirmed`: a step that still waits on its person, a check
  that held, a close shipmill confirmed
- `check state=failed|waiting|after after=<time>? who=<login>?`: a parent's check failed, waits
  on a person, or can't run before a time; state=after needs `after`, and `who` goes with
  state=waiting alone (D7), so a check-after with no readable time is malformed, never read
- `veto-handled zone=<name>`: a veto taken up, in the zone of the decision it reverses (D6),
  which the retro counts vetoes by

Each kind counts only as the first of a comment's opening pairs, in a text carrying the agent
marker (D-62): a pair a comment quotes further down says nothing, and a person's hand-typed line
is a person's prose that counts for nothing (D18). Whether a trusted author or the App wrote the
comment stays each reader's own check. A legacy spelling is unread (D-199).
"""

import datetime as dt
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import LOGIN
from shipmill.domain.marks import codec
from shipmill.domain.marks.codec import Marker, Token
from shipmill.domain.reference import ItemRef

HANDOFF = "handoff"
STILL_WAITS = "still-waits"
VERIFIED = "verified"
CLOSE_CONFIRMED = "close-confirmed"
CHECK = "check"
VETO_HANDLED = "veto-handled"
KINDS = (HANDOFF, STILL_WAITS, VERIFIED, CLOSE_CONFIRMED, CHECK, VETO_HANDLED)
# Only a hand-off holds an item ref (`waits`), so it is read and written against the item's repo;
# the codec asks the others for one all the same, and the writers and the readers give it this one
REPO = "shipmill/shipmill"


def pair(kind: str, repo: str = REPO, /, **keys: object) -> str:
    """The visible line and the marker line of a thread kind, as a writer puts them at the top of
    its comment: `codec.render` over `Marker.of`, refusing what the registry refuses"""
    if kind not in KINDS:
        raise ShipmillError(f"{kind!r} is no thread kind; one of {', '.join(KINDS)}")
    visible, line = codec.render(Marker.of(kind, repo, **keys))
    return f"{visible}\n{line}"


def opening(body: str, repo: str = REPO) -> Marker | None:
    """The thread marker a comment is: the first of its opening pairs, well-formed and of a thread
    kind; None for a person's text, a comment no pair opens, a malformed first pair or another
    kind's"""
    found = codec.opening(body, repo)
    first = found[0] if found else None
    return of(first if isinstance(first, Marker) else None)


def of(marker: Marker | None) -> Marker | None:
    """The thread marker a comment's opening marker is (`item.Remark.opening`), or None for none
    or another kind's"""
    return marker if marker is not None and marker.kind in KINDS else None


def kind(body: str) -> str | None:
    """The thread kind a comment's opening pair names, or None"""
    found = opening(body)
    return None if found is None else found.kind


def opens(body: str, name: str) -> bool:
    """Whether a comment opens with a well-formed pair of the thread kind name"""
    if name not in KINDS:
        raise ShipmillError(f"{name!r} is no thread kind; one of {', '.join(KINDS)}")
    return kind(body) == name


def _token(marker: Marker, key: str) -> str | None:
    value = marker.values.get(key)
    if value is None:
        return None
    if not isinstance(value, Token):
        raise ShipmillError(f"{marker.kind}'s key {key} holds no token: {value!r}")
    return value.text


# -- handoff ---------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HandOffMark:
    """What a hand-off's pair says: the step it hands over (None when it names none), the items
    that step waits on, and whether it carries a check that must hold once it's done"""

    step: str | None = None
    waits: tuple[ItemRef, ...] = ()
    check: bool = False

    def __post_init__(self) -> None:
        if self.step is not None and (not self.step or "\n" in self.step):
            raise ShipmillError(f"a hand-off's step is one line of text, got {self.step!r}")
        if not isinstance(self.waits, tuple) or not all(isinstance(r, ItemRef) for r in self.waits):
            raise ShipmillError(f"a hand-off waits on items, got {self.waits!r}")
        if not isinstance(self.check, bool):
            raise ShipmillError(f"whether a hand-off carries a check is true or false, got {self.check!r}")


def handoff_pair(mark: HandOffMark, repo: str) -> str:
    """The pair a hand-off opens with, against the item's repo"""
    keys: dict[str, object] = {}
    if mark.check:
        keys["check"] = True
    if mark.step is not None:
        keys["step"] = mark.step
    if mark.waits:
        keys["waits"] = mark.waits
    return pair(HANDOFF, repo, **keys)


def handoff(body: str, repo: str) -> HandOffMark | None:
    """The hand-off a comment is, its refs read against the item's repo; None for no hand-off"""
    return handoff_of(opening(body, repo))


def handoff_of(found: Marker | None) -> HandOffMark | None:
    """The hand-off a comment's opening marker says; None for no hand-off"""
    if found is None or found.kind != HANDOFF:
        return None
    waits = found.values.get("waits", ())
    refs = waits if isinstance(waits, tuple) else (waits,)
    items = tuple(r for r in refs if isinstance(r, ItemRef))
    if len(items) != len(refs):
        raise ShipmillError(f"{HANDOFF}'s key waits holds no items: {waits!r}")
    return HandOffMark(_token(found, "step"), items, "check" in found.values)


# -- check -----------------------------------------------------------------------------------------


class CheckKind(StrEnum):
    """A check pair's state (spec 042, spec 133): `check state=<kind>`"""

    FAILED = "failed"
    WAITING = "waiting"
    AFTER = "after"


@dataclass(frozen=True, slots=True)
class CheckMark:
    """What a check pair says: its state, a check-after's time, which it always names (D7), and
    the login a check-waiting names (None when it names none: its author waits, #740)"""

    kind: CheckKind
    after: dt.datetime | None = None
    who: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, CheckKind):
            raise ShipmillError(f"{self.kind!r} is no check marker's kind")
        if (self.after is not None) != (self.kind is CheckKind.AFTER):
            raise ShipmillError("a check-after names a time, and no other check does")
        if self.after is not None and (not isinstance(self.after, dt.datetime) or self.after.utcoffset() is None):
            raise ShipmillError(f"a check-after's time is a time with a zone, got {self.after!r}")
        if self.who is not None and (
            self.kind is not CheckKind.WAITING or not isinstance(self.who, str) or LOGIN.fullmatch(self.who) is None
        ):
            raise ShipmillError(f"only a check-waiting names a GitHub login, got {self.who!r}")


def check_pair(mark: CheckMark) -> str:
    """The pair a check comment opens with: its state, a check-after's time, a check-waiting's
    login when it names one"""
    keys: dict[str, object] = {"state": mark.kind.value}
    if mark.after is not None:
        keys["after"] = mark.after
    if mark.who is not None:
        keys["who"] = mark.who
    return pair(CHECK, **keys)


def check(body: str) -> CheckMark | None:
    """The check a comment's pair says: its state, a check-after's time and a check-waiting's
    login (None when it names none: its author waits, #740); None for no check pair. The
    registry's rules hold for every pair parsed, so a check-after always names its time (D7);
    they leave `after` free beside another state, which says nothing there and is not read"""
    return check_of(opening(body))


def check_of(found: Marker | None) -> CheckMark | None:
    """The check a comment's opening marker says, as `check` reads it; None for no check pair"""
    if found is None or found.kind != CHECK:
        return None
    named = _token(found, "state")
    if named is None:
        raise ShipmillError(f"{CHECK} names no state")  # the registry requires it, so parse has it
    state = CheckKind(named)
    after = found.values.get("after") if state is CheckKind.AFTER else None
    if after is not None and not isinstance(after, dt.datetime):
        raise ShipmillError(f"{CHECK}'s key after holds no time: {after!r}")
    return CheckMark(state, after, _token(found, "who"))


# -- veto-handled ----------------------------------------------------------------------------------


def veto_handled_pair(zone: str) -> str:
    """The pair a veto's take-up opens with, naming the zone of the decision it reverses (D6)"""
    return pair(VETO_HANDLED, zone=zone)


def veto_handled(body: str) -> str | None:
    """The zone a veto-handled comment names; None for no veto-handled pair"""
    return veto_handled_of(opening(body))


def veto_handled_of(found: Marker | None) -> str | None:
    """The zone a comment's opening veto-handled marker names; None for no veto-handled pair"""
    return None if found is None or found.kind != VETO_HANDLED else _token(found, "zone")
