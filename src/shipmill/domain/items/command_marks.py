"""The kinds a command alone writes on an item, as every reader reads them (#2960, spec 160 part
3d): the `status`, `waits-on` and `reverted` kinds of `codec.MARKS`, read through
`codec.opening` and written through `codec.render`.

- `status`: the item's one status comment, which `shipmill progress` and `shipmill gh ...
  --status` create and edit (spec 090); a session's progress, which holds nothing
- `waits-on item=<ref> turn=yes?`: `shipmill wait` holds the item on another (spec 147), or,
  with `--turn`, leaves a pull request behind the one ahead of it in the merge order, which is no
  hold (D9); its visible line reads "Waits on #N." or "Waits its turn on #N."
- `reverted pull=<ref> by=<ref>`: `shipmill revert open` reopened the issue a merged pull request
  closed, as that pull request is reverted by another (spec 079)

Each kind counts only as the first of a comment's opening pairs, in a text carrying the agent
marker (D-62): a pair a comment quotes further down says nothing. Whether the App or a trusted
author wrote the comment stays each reader's own check. A legacy spelling is unread (D-199).

Holds (S-160-23) come from the `waits-on` pair without `turn` and from the `read holds=` reading
bound to a person's text, never from prose: `holds` gives both for one item's comments.
"""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain.author import Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.item import Remark, TextFacts
from shipmill.domain.items.state import bound, read_marks
from shipmill.domain.marks import codec
from shipmill.domain.marks.codec import CommentRef, Marker
from shipmill.domain.reference import ItemRef

STATUS = "status"
WAITS_ON = "waits-on"
REVERTED = "reverted"
KINDS = (STATUS, WAITS_ON, REVERTED)


def pair(kind: str, repo: str, /, **keys: object) -> str:
    """The visible line and the marker line of a command kind, as its command puts them at the
    top of its comment: `codec.render` over `Marker.of`, refusing what the registry refuses"""
    if kind not in KINDS:
        raise ShipmillError(f"{kind!r} is no command kind; one of {', '.join(KINDS)}")
    visible, line = codec.render(Marker.of(kind, repo, **keys))
    return f"{visible}\n{line}"


# The status pair names no item, so any repo spells it alike
STATUS_PAIR = pair(STATUS, "shipmill/shipmill")
STATUS_LINE = STATUS_PAIR.splitlines()[1]  # its marker line, which a status text may not hold


def opening(body: str, repo: str) -> Marker | None:
    """The command marker a comment is: the first of its opening pairs, well-formed and of a
    command kind; None for a person's text, a comment no pair opens, a malformed first pair or
    another kind's"""
    found = codec.opening(body, repo)
    first = found[0] if found else None
    return first if isinstance(first, Marker) and first.kind in KINDS else None


def is_status(body: str) -> bool:
    """Whether a comment opens with the status pair"""
    found = opening(body, "shipmill/shipmill")
    return found is not None and found.kind == STATUS


# -- waits-on --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WaitMark:
    """What a waits-on pair says: the item waited on, and whether the wait is only a turn behind
    it in the merge order, which holds nothing (D9)"""

    item: ItemRef
    turn: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.item, ItemRef):
            raise ShipmillError(f"a wait names an item, got {self.item!r}")
        if not isinstance(self.turn, bool):
            raise ShipmillError(f"whether a wait is a turn is true or false, got {self.turn!r}")

    @property
    def holds(self) -> bool:
        """Whether the wait holds the item: every wait but a turn's"""
        return not self.turn


def wait_pair(mark: WaitMark, repo: str) -> str:
    """The pair a hold comment opens with, against the subject's repo"""
    keys: dict[str, object] = {"item": mark.item}
    if mark.turn:
        keys["turn"] = True
    return pair(WAITS_ON, repo, **keys)


def waits_on(body: str, repo: str) -> WaitMark | None:
    """The wait a comment's opening pair says, its item read against the subject's repo; None
    for no waits-on pair"""
    return wait_of(opening(body, repo))


def wait_of(found: Marker | None) -> WaitMark | None:
    """The wait a comment's opening marker says (`item.Remark.opening`); None for no waits-on
    pair"""
    if found is None or found.kind != WAITS_ON:
        return None
    item = found.values.get("item")
    if not isinstance(item, ItemRef):
        raise ShipmillError(f"{WAITS_ON}'s key item holds no item: {item!r}")  # the registry requires it
    return WaitMark(item, "turn" in found.values)


# -- reverted --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RevertMark:
    """Spec 079: what a `reverted` pair says: the merged pull request it reverted and its revert,
    both of the comment's own repo. Whether it counts is the reader's rule, by its author (the
    --bot-login's alone)"""

    pr: int
    revert: int

    def __post_init__(self) -> None:
        for number in (self.pr, self.revert):
            if not isinstance(number, int) or isinstance(number, bool) or number < 1:
                raise ShipmillError(f"a revert names pull requests by their numbers, got {number!r}")


# A reverted pair names both pull requests as `#N` of the comment's own repo, so it is written and
# read against a repo no item is of: a pair naming an `owner/name#N` names no pull request here
_HERE = "-/-"


def reverted_pair(mark: RevertMark) -> str:
    """The pair `shipmill revert open`'s comment opens with: the merged pull request and its
    revert, both of the comment's own repo"""
    return pair(REVERTED, _HERE, pull=ItemRef(_HERE, mark.pr), by=ItemRef(_HERE, mark.revert))


def reverted(body: str) -> RevertMark | None:
    """The revert a comment's opening pair records, both pull requests of its own repo; None for
    no reverted pair, or one naming another repo's pull request"""
    return reverted_of(opening(body, _HERE), _HERE)


def reverted_of(found: Marker | None, repo: str) -> RevertMark | None:
    """The revert a comment's opening marker records, its refs read against ``repo`` (the item's,
    as `item.Remark.marks` hold them); None for no reverted pair, or one naming a pull request
    of another repo"""
    if found is None or found.kind != REVERTED:
        return None
    pull, by = found.values.get("pull"), found.values.get("by")
    if not isinstance(pull, ItemRef) or not isinstance(by, ItemRef):
        raise ShipmillError(f"{REVERTED} names no pull requests: {pull!r}, {by!r}")
    if pull.repo.lower() != repo.lower() or by.repo.lower() != repo.lower():
        return None
    return RevertMark(pull.number, by.number)


# -- holds (S-160-23) ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Said:
    """One comment of an item as the hold read takes it: its text and its native facts, the
    databaseId, author and times a reading binds to (None where the read didn't give them)"""

    body: str
    author: Author | None = None
    id: int | None = None
    at: dt.datetime | None = None
    edited: dt.datetime | None = None

    def own(self, app: str | None) -> bool:
        """D-62: whether the comment is shipmill's own: it carries the agent marker, and where the
        App is set (``app``, its login), the App wrote it"""
        if not codec.signed(self.body):
            return False
        return app is None or (self.author is not None and self.author.login.lower() == app.lower())

    def facts(self, repo: str, app: str | None = None) -> TextFacts | None:
        """The comment as the prose rule reads it; None without the facts a reading binds to"""
        if self.author is None or self.id is None or self.at is None:
            return None
        own = self.own(app)
        parsed = codec.parse(self.body, self.author, self.at, repo, app=app) if own else ()
        marks = tuple(m for m in parsed if isinstance(m, Marker))
        return TextFacts(CommentRef(self.id), self.author, self.at, self.edited, own, marks)


def holds(said: Sequence[Said], repo: str, app: str | None = None) -> Mapping[int, tuple[ItemRef, ...]]:
    """S-160-23: the items each comment holds the item on, by its index: a waits-on pair without
    `turn` that opens a comment of shipmill's own, and the `holds` of the `read` marker bound to a
    person's comment (`state.bound`, from the item's readings comment). No prose holds anything:
    a person's hold sentence holds once a reading says so. Whose comment counts is the reader's
    rule (D-16); where the App is set (``app``), a comment by anyone else is a person's, its pairs
    none (D-62), so a pasted waits-on or readings pair holds nothing"""
    texts = [s.facts(repo, app) for s in said]
    marks = read_marks([t for t in texts if t is not None])
    found: dict[int, tuple[ItemRef, ...]] = {}
    for index, (one, text) in enumerate(zip(said, texts, strict=True)):
        refs: list[ItemRef] = []
        wait = waits_on(one.body, repo) if one.own(app) else None
        if wait is not None and wait.holds:
            refs.append(wait.item)
        if text is not None and not text.own:
            reading = bound(text, marks)
            named = () if reading is None else reading.values.get("holds", ())
            refs.extend(r for r in (named if isinstance(named, tuple) else (named,)) if isinstance(r, ItemRef))
        if refs:
            found[index] = tuple(dict.fromkeys(refs))
    return found


def remark_holds(remarks: Sequence[Remark]) -> Mapping[int, tuple[ItemRef, ...]]:
    """`holds` over an item's facts, reading no text (S-160-18): a waits-on marker without `turn`
    opening a comment of shipmill's own (`item.Remark.opening`), and the `holds` of the `read`
    marker bound to a person's comment, each comment's facts as the read gave them (its own flag
    already D-62's App check). A comment read without its databaseId binds no reading"""
    texts = [
        None if r.id is None else TextFacts(CommentRef(r.id), r.author, r.at, r.edited, r.agent, r.marks)
        for r in remarks
    ]
    marks = read_marks([t for t in texts if t is not None])
    found: dict[int, tuple[ItemRef, ...]] = {}
    for index, (remark, text) in enumerate(zip(remarks, texts, strict=True)):
        refs: list[ItemRef] = []
        wait = wait_of(remark.opening) if remark.agent else None
        if wait is not None and wait.holds:
            refs.append(wait.item)
        if text is not None and not text.own:
            reading = bound(text, marks)
            named = () if reading is None else reading.values.get("holds", ())
            refs.extend(r for r in (named if isinstance(named, tuple) else (named,)) if isinstance(r, ItemRef))
        if refs:
            found[index] = tuple(dict.fromkeys(refs))
    return found
