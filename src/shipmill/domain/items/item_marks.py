"""What the body of an item shipmill files says, as every reader reads it (#2960, spec 160 part
3c): the `item` marker of `codec.MARKS`, read through `codec.opening` and written through
`codec.render`.

An item pair counts only as the pair that opens a body carrying the agent marker (D-62), as a
verdict does (`verdicts.read`): the opening pair says what the body is, so a pair a body quotes
further down counts for nothing, and a body whose first opening pair is malformed or of another
kind holds none. The lines a writer puts under the pair (`Builds part of spec S-NNN, ...`,
`Spec for #N`, `Serves: G-n`, an `## Evidence` section, a `## Check` section, `Repairs: <url>`,
`Part of #N`) are for people; no reader reads them on shipmill's own body.

A body without the agent marker is a person's prose: its `## Check`, `Serves:`, `Spec for` and
`Repairs:` lines stay their readers' own until part 3e reads them once as readings (`signed`
tells the two apart, as `codec.opening` does).

The writers: `domain.gate.spec_split`'s `task_graph` (builds), `ops.spec_open` (spec_for),
`ops/revert_open.py` (repairs), `ops/project_check.py` (check), `pr_open` (part_of, its `--part-of`),
and every other item body a session files with the pair `shipmill marker render item ...` prints
(the skills' templates: opportunity bodies, check issues, a repair pull request, a pull request
building part of an issue by hand). `spec_for` is written by `shipmill spec open`, and by
`shipmill spec adopt` into a body from before the pair, alone: `marker render` and `shipmill gh`
refuse it by hand (SPEC_FOR_BY_OPERATION).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import readings
from shipmill.domain.items.item import ItemFacts, TextFacts
from shipmill.domain.items.plan_section import unfenced
from shipmill.domain.marks import codec
from shipmill.domain.marks.codec import Marker, Token
from shipmill.domain.reference import GoalRef, ItemRef

KIND = "item"
# A ref read against HOME was written as a plain #N: GitHub gives no owner a lone hyphen, so no
# owner/name#N reads into it. spec_for's readers tell a plain #N from owner/repo#N by it
HOME = "-/-"


@dataclass(frozen=True, slots=True)
class Filed:
    """What an item marker says: the spec file a build issue builds part of, the feature issue a
    spec pull request is for, the goals the item serves, the items an opportunity groups, whether
    the body has a check of its result, the failed run's URL a pull request repairs, and the issue
    the item builds part of (E1: a pull request's, which no sub-issue relation holds)"""

    builds: str | None = None
    spec_for: ItemRef | None = None
    serves: tuple[GoalRef, ...] = ()
    evidence: tuple[ItemRef, ...] = ()
    check: bool = False
    repairs: str | None = None
    part_of: ItemRef | None = None
    depends: tuple[ItemRef, ...] = ()  # S-160-23: what shipmill's own issue waits on that no relation holds


def _many(marker: Marker, key: str) -> tuple[object, ...]:
    value = marker.values.get(key, ())
    return value if isinstance(value, tuple) else (value,)


def _token(marker: Marker, key: str) -> str | None:
    found = marker.values.get(key)
    if found is None:
        return None
    if not isinstance(found, Token):
        raise ShipmillError(f"an item's key {key} holds no token: {found!r}")
    return found.text


def _ref(marker: Marker, key: str) -> ItemRef | None:
    found = marker.values.get(key)
    if found is not None and not isinstance(found, ItemRef):
        raise ShipmillError(f"an item's key {key} holds no item: {found!r}")
    return found


def of(marker: Marker) -> Filed:
    """The item an item marker says"""
    if marker.kind != KIND:
        raise ShipmillError(f"a {marker.kind} marker is no item marker")
    serves, evidence, depends = _many(marker, "serves"), _many(marker, "evidence"), _many(marker, "depends")
    if not all(isinstance(one, GoalRef) for one in serves):
        raise ShipmillError(f"an item's key serves holds no goals: {serves!r}")
    if not all(isinstance(one, ItemRef) for one in (*evidence, *depends)):
        raise ShipmillError(f"an item's keys evidence and depends hold items alone: {evidence!r}, {depends!r}")
    return Filed(
        _token(marker, "builds"),
        _ref(marker, "spec_for"),
        tuple(dict.fromkeys(one for one in serves if isinstance(one, GoalRef))),
        tuple(dict.fromkeys(one for one in evidence if isinstance(one, ItemRef))),
        marker.values.get("check") is True,
        _token(marker, "repairs"),
        _ref(marker, "part_of"),
        tuple(dict.fromkeys(one for one in depends if isinstance(one, ItemRef))),
    )


def read(body: str, repo: str) -> Filed | None:
    """The item of the pair that opens body when it is a well-formed item marker, its refs read
    as items of repo (the item's own); None otherwise, a malformed first pair included, so a
    well-formed pair after it never counts in its place"""
    found = codec.opening(body, repo)
    first = found[0] if found else None
    if not isinstance(first, Marker) or first.kind != KIND:
        return None
    return of(first)


def of_text(text: TextFacts | None) -> Filed | None:
    """The item of a body's facts, as `read` reads its text: the item marker of the pair that
    opens it (its spot's head), so the item cache reads it back from its marks rows"""
    if text is None:
        return None
    found = next((m for m in text.marks if m.kind == KIND and m.spot is not None and m.spot.head), None)
    return None if found is None else of(found)


# S-160-18: what an item's body says, read from its facts (`item.ItemFacts.body`) and no text:
# shipmill's own body by the item pair that opens it, a person's by the reading bound to it


def own_item(facts: ItemFacts) -> Filed | None:
    """The item pair that opens shipmill's own body (D-62, as its facts hold it); None for a
    person's body, an unread one, or one no item pair opens"""
    return of_text(facts.body) if facts.body is not None and facts.body.own else None


def body_reading(facts: ItemFacts, bot_login: str | None) -> Marker | None:
    """The reading bound to a person's body (`readings.body_reading` over the item's texts); None
    for shipmill's own body or an unread one"""
    if facts.body is None or facts.body.own:
        return None
    return readings.body_reading(readings.item_texts(facts, bot_login))


def check_of(facts: ItemFacts, bot_login: str | None) -> bool:
    """Whether an item's body says how its result is checked (spec 042): shipmill's own by its
    `item check=yes` pair, a person's by the `read check=yes` reading bound to it"""
    if facts.body is not None and facts.body.own:
        found = own_item(facts)
        return found is not None and found.check
    reading = body_reading(facts, bot_login)
    return reading is not None and reading.values.get("check") is True


def goal_of(facts: ItemFacts, bot_login: str | None) -> GoalRef | None:
    """The goal an item serves first: its own body's `item serves=` pair, or the `read serves=`
    reading bound to a person's body"""
    if facts.body is not None and facts.body.own:
        found = own_item(facts)
        return found.serves[0] if found is not None and found.serves else None
    goals = readings.serves(body_reading(facts, bot_login))
    return goals[0] if goals else None


def goals_of(facts: ItemFacts, bot_login: str | None) -> tuple[GoalRef, ...]:
    """Every goal an item's body says it serves, in order, each once: its own body's `item serves=`
    pair, or the `read serves=` reading bound to a person's body (goal_of reads the first)"""
    if facts.body is not None and facts.body.own:
        found = own_item(facts)
        return tuple(dict.fromkeys(found.serves)) if found is not None else ()
    return tuple(dict.fromkeys(readings.serves(body_reading(facts, bot_login))))


def depends_of(facts: ItemFacts, bot_login: str | None) -> list[ItemRef]:
    """What an item's body records it depends on beyond its relations (S-160-23): its own body's
    `item depends=` pair, or the `read depends=` reading bound to a person's body, each once in
    order (depends_named)"""

    def pair() -> tuple[ItemRef, ...]:
        found = own_item(facts)
        return () if found is None else found.depends

    own = facts.body is not None and facts.body.own
    return list(dict.fromkeys(depends_named(own, pair, lambda: body_reading(facts, bot_login))))


def depends_named(
    own: bool, pair: Callable[[], Sequence[ItemRef]], reading: Callable[[], Marker | None]
) -> tuple[ItemRef, ...]:
    """S-160-23, #3430: the one rule for what an item's body records it depends on, which its facts
    (depends_of) and its text (`item_text.body_refs`) both read: shipmill's own body (``own``, D-62)
    by the `item depends=` pair that opens it (``pair``), a person's by the `read depends=` reading
    bound to it (``reading``, read only for a person's body). Each as named, in order; the caller
    keeps each once. A `Depends on` line counts for nothing, and a pair pasted into a person's body
    holds nothing"""
    if own:
        return tuple(pair())
    found = reading()
    named = () if found is None else found.values.get("depends", ())
    return tuple(r for r in (named if isinstance(named, tuple) else ()) if isinstance(r, ItemRef))


def builds_of(facts: ItemFacts) -> str | None:
    """The spec file a build issue builds part of: its own body's `item builds=` pair (spec 067)"""
    found = own_item(facts)
    return None if found is None else found.builds


def evidence_of(facts: ItemFacts) -> tuple[ItemRef, ...]:
    """The items an opportunity's own body's `item evidence=` pair names, the item itself none"""
    found = own_item(facts)
    return () if found is None else tuple(r for r in found.evidence if r != facts.ref)


def signed(body: str) -> bool:
    """Whether body is shipmill's own by D-62's agent marker, as `read` tells it: its item lines
    count from its pair alone; a body without it is a person's prose"""
    return codec.signed(body)


def spec_for(body: str) -> tuple[str | None, int] | None:
    """The feature issue the item pair that opens body is for, as pr_gate.py's spec_refs names
    one: its owner/repo (None for a plain #N) and number; None for no spec_for"""
    found = read(body, HOME)
    ref = None if found is None else found.spec_for
    if ref is None:
        return None
    return (None if ref.repo == HOME else ref.repo), ref.number


def part_of(body: str) -> int | None:
    """The issue of the item's own repo the item pair that opens body names as the one it builds
    part of (E1, spec 160), its number; None for no part_of, or one naming another repo's issue"""
    found = read(body, HOME)
    ref = None if found is None else found.part_of
    return None if ref is None or ref.repo != HOME else ref.number


def pair(repo: str, **keys: object) -> str:
    """The visible line and the marker line of an item, its refs written as items of repo:
    `codec.render` over `Marker.of`"""
    visible, line = codec.render(Marker.of(KIND, repo, **keys))
    return f"{visible}\n{line}"


# -- S-160-23: what shipmill's own issue waits on that no relation holds ---------------------------


def depends(body: str, repo: str) -> tuple[ItemRef, ...]:
    """The items the item pair that opens shipmill's own body names as `depends=`, read against
    repo (the item's own), each once in order: what `chains.py link` recorded where the forge
    can't hold a blocked-by relation. A body without the agent marker holds none (D-62); whether
    the App wrote it is the caller's check"""
    found = read(body, repo)
    return () if found is None else found.depends


def with_depends(body: str, repo: str, refs: tuple[ItemRef, ...]) -> str | None:
    """body with the item pair that opens it naming refs as `depends=` (`_with_key`)"""
    return _with_key(body, repo, "depends", refs)


def with_spec_for(body: str, repo: str, issue: int) -> str | None:
    """body with the item pair that opens it naming issue, one of repo's own, as `spec_for=`
    (`_with_key`): what `spec adopt` writes into a spec pull request opened before the pair"""
    return _with_key(body, repo, "spec_for", ItemRef(repo, issue))


def takes_spec_for(body: str) -> bool:
    """Whether `with_spec_for` can write the pair into body, which the merge gate asks before it
    offers `spec adopt` (#3875): no pair, or an item pair, opens it"""
    return with_spec_for(body, HOME, 1) is not None


def _with_key(body: str, repo: str, key: str, value: ItemRef | tuple[ItemRef, ...]) -> str | None:
    """body with the item pair that opens it naming value under key, and its other lines byte
    for byte: the pair's other keys kept, its two lines rendered again; a new pair put above the
    body when no pair opens it; the pair dropped when value is empty and it holds no other key.
    None when a pair of another kind, or a malformed one, opens the body: an item pair counts only
    as the first, so key has no place there"""
    lines = body.split("\n")  # each line keeps its own "\r", so a body of mixed line ends stays as it is
    opening = codec.opening_lines(body)
    if opening:
        head = min(opening) - 1  # the first pair's marker line, counted from 0
        found = codec.opening(body, repo)
        first = found[0] if found else None
        if not isinstance(first, Marker) or first.kind != KIND:
            return None
        values = {k: v for k, v in first.values.items() if k != key}
        if value:
            values[key] = value
        if not values:  # the pair goes, with the blank line under it
            rest = lines[head + 1 :]
            return "\n".join([*lines[: head - 1], *(rest[1:] if rest and not rest[0].strip() else rest)])
        visible, line = codec.render(Marker.of(KIND, repo, **values))
        ends = [_carriage(lines[head - 1]), _carriage(lines[head])]
        return "\n".join([*lines[: head - 1], visible + ends[0], line + ends[1], *lines[head + 1 :]])
    if not value:
        return body
    visible, line = codec.render(Marker.of(KIND, repo, **{key: value}))
    newline = "\r\n" if lines[0].endswith("\r") else "\n"
    return newline.join([visible, line, "", body]) if body else newline.join([visible, line])


CHECK_HEADING = "## Check"
"""The heading of an item's check section (spec 042), matched as a whole line: `## Check in code` is none"""


def has_check_heading(body: str) -> bool:
    """Whether a line of body outside a code fence is the `## Check` heading, past its line end and
    trailing spaces: a heading a fence quotes is an example, not the body's check"""
    return any(line.rstrip() == CHECK_HEADING for line in unfenced(body))


def check_first(body: str) -> str:
    """#3262: body with an item pair holding `check=yes` first among the pairs that open it, when a
    line of it is the `## Check` heading, so the one pair a reader reads says the item has a check
    (D-62): a new `item check=yes` pair above the body when no item pair opens it, the first item pair
    moved above the opening pairs over it, `check=yes` added to it keeping its other keys. Every other
    line stays byte for byte, and each line added ends as the line it goes above. A body without the
    heading, one whose item pair already holds the key, and one whose opening item pair holds a key
    this registry doesn't know, which the write check refuses, are returned as they are. Whether body
    is shipmill's own is the caller's check"""
    if not has_check_heading(body):
        return body
    lines = body.splitlines(keepends=True)
    opens = sorted(codec.opening_lines(body))  # each pair's marker line, counted from 1
    markers = {line: m for line, _, m in codec.written(body, HOME) if isinstance(m, Marker) and m.kind == KIND}
    items = [n for n in opens if n in markers]
    top = min(opens) - 2 if opens else 0  # where the first opening pair's visible line stands, from 0
    if not items:
        visible, line = codec.render(Marker.of(KIND, HOME, check=True))
        end = _ending(lines[top])
        gap = "" if opens else end  # a blank line between the pair and prose, none above another pair
        return "".join([*lines[:top], visible + end, line + end + gap, *lines[top:]])
    at = items[0]
    found = markers[at]
    if found.unknown:
        return body
    holds = found.values.get("check") is True
    if holds and at - 2 == top:
        return body
    above, under = lines[at - 2 : at]
    end = _ending(above)
    if holds:
        pair = [above, under.rstrip("\r\n") + _ending(under, end)]
    else:
        visible, line = codec.render(Marker.of(KIND, HOME, **{**found.values, "check": True}))
        pair = [visible + end, line + _ending(under, end)]
    rest = [*lines[: at - 2], *lines[at:]]
    return "".join([*rest[:top], *pair, *rest[top:]])


def _ending(line: str, otherwise: str = "\n") -> str:
    """A line's own line end; otherwise for the last line of a text that ends with none"""
    return line[len(line.rstrip("\r\n")) :] or otherwise


def _carriage(line: str) -> str:
    """A line's "\r" when it ends a CRLF line, so the line rendered in its place ends as it did"""
    return "\r" if line.endswith("\r") else ""
