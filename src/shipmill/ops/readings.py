"""`readings record` and `readings show`: what a person's text says, read once and recorded in the
item's readings comment (D-198)"""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import zip_longest
from typing import Protocol

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import readings
from shipmill.domain.items.hub import Comments
from shipmill.domain.items.item import TextFacts
from shipmill.domain.items.state import bound, owed, read_marks
from shipmill.domain.items.texts import ItemTexts, TextReads
from shipmill.domain.marks import codec
from shipmill.domain.marks.codec import MARKS, READ_KIND, READ_VERSION, CommentRef, Marker
from shipmill.domain.reference import ItemRef
from shipmill.ops.done import Done
from shipmill.ops.effect import Writes
from shipmill.ops.refusal import Code, Refusal, collect, refuse

RULE = "S-160-10"
REFUSED = "shipmill readings record is refused"
BOUND = ("of", "edited", "v")
"""The keys that say which text a reading is of; the operation writes them itself"""


class ReadingsHub(TextReads, Comments, Protocol):
    """What the two commands reach GitHub through"""


@dataclass(frozen=True, slots=True)
class TextReading:
    """What one text says: `of` is a comment's id or `body`, `edited` the time the reader saw"""

    number: int
    of: str
    edited: str
    keys: tuple[str, ...] = ()
    dry_run: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class Kept:
    """What `record` did: the comment that holds the reading, None on a dry run; whether it took an
    earlier reading's place; how many readings of texts that are gone it dropped; whether nothing was
    left to write; on a dry run the comments it would leave"""

    item: ItemRef
    comment: str | None
    replaced: bool
    dropped: int
    already: bool
    lines: tuple[str, ...]
    done: Done


def marker(given: TextReading, repo: str) -> Marker:
    """The `read` marker given asks for, refused with every key the registry doesn't allow"""
    values: dict[str, object] = {}
    problems: list[str] = []
    for pair in given.keys:
        name, _, value = pair.partition("=")
        key = MARKS[READ_KIND].key(name)
        if not name or not value:
            problems.append(f"{pair!r} is no key=value")
        elif name in BOUND:
            problems.append(f"{name} is written from --of, --edited and the registry, never as a key")
        elif name in values:
            problems.append(f"key {name} is given twice")
        elif key is None:
            problems.append(f"{name} is no key the registry allows for {READ_KIND}")
        else:
            values[name] = value.split(",") if key.many else value
    if problems:
        raise refuse(Code.BAD_ARGUMENTS, f"{REFUSED}: {'; '.join(problems)}", rule=RULE)
    try:
        found = Marker.of(READ_KIND, repo, of=given.of, edited=given.edited, v=READ_VERSION, **values)
        codec.render(found)
    except ShipmillError as error:
        raise refuse(Code.BAD_ARGUMENTS, f"{REFUSED}: {error}", rule=RULE) from None
    return found


def record(hub: ReadingsHub, given: TextReading) -> Kept:
    """Write the reading in place of the text's earlier one, and drop those of texts that are gone.
    Run again, it makes the writes that are left, or none"""
    new = marker(given, hub.repo)
    item = hub.texts(given.number)
    facts = item.facts
    collect(_unreadable(given, new, facts, item.ref))
    texts, of = {text.of for text in facts}, _of(new)
    found = {_of(mark): mark for mark in read_marks(facts)}  # one per text, a half-done run's twice
    kept = {key: mark for key, mark in found.items() if key in texts}
    if of not in kept or _spelled([kept[of]]) != _spelled([new]):
        kept.pop(of, None)
        kept[of] = new
    held = [text for text in facts if readings.holds_readings(text)]
    pages = readings.pages(tuple(kept.values()), hub.repo)
    pages += ((),) * (len(held) - len(pages))  # a list that shrank leaves its later comments empty
    changed = [
        (old, readings.comment_of(page, hub.repo))
        for old, page in zip_longest(held, pages)
        if old is None or old.malformed or _spelled(read_marks([old])) != _spelled(page)
    ]
    for _, body in changed:
        hub.vet(body)
    at = next(n for n, page in enumerate(pages) if any(_of(mark) == of for mark in page))
    url = f"https://github.com/{hub.repo}/issues/{given.number}#issuecomment-{held[at].of}" if at < len(held) else None
    with Writes() as writes:
        for old, body in () if given.dry_run else changed:
            if old is not None and old.of.id is not None:
                writes.made(hub.edit_comment(item.ref, old.of.id, body))
            else:
                url = writes.made(hub.comment(item.ref, body)).url
    return Kept(
        item=item.ref,
        comment=None if given.dry_run else url,
        replaced=of in found,
        dropped=len(found) - len(found.keys() & texts),
        already=not changed,
        lines=tuple(body for _, body in changed) if given.dry_run else (),
        done=writes.done,
    )


def _unreadable(given: TextReading, new: Marker, facts: Sequence[TextFacts], ref: ItemRef) -> Refusal | None:
    """The refusal of a text no reading can bind to: none there, shipmill's own, or edited since"""
    of = _of(new)
    text = next((one for one in facts if one.of == of), None)
    if text is None:
        return Refusal(Code.BAD_ARGUMENTS, f"{ref} has no text {of}", rule=RULE)
    if text.own:
        said = f"{of} of {ref} is shipmill's own text, which holds markers and no prose"
        return Refusal(Code.BAD_ARGUMENTS, said, rule=RULE)
    if new.values["edited"] != text.stamp:
        when = f"was edited at {stamped(text.stamp)}, not {given.edited}"
        said = f"{of} of {ref} {when}: read it again and record that reading"
        return Refusal(Code.TEXT_EDITED, said, f"{cli_command()} readings show {given.number}")
    return None


def _of(mark: Marker) -> CommentRef:
    of = mark.values["of"]
    assert isinstance(of, CommentRef)  # the registry's type of a `read` marker's `of`
    return of


def _spelled(marks: Sequence[Marker]) -> list[list[str]]:
    return [readings.pair_lines(mark) for mark in marks]


@dataclass(frozen=True, slots=True)
class Owed:
    """A text owed a reading, and the reading bound to it, None while it is unread"""

    text: TextFacts
    reading: Marker | None


def owing(item: ItemTexts) -> tuple[Owed, ...]:
    """Each text of the item owed a reading, an assignee's after the newest hand-off among them"""
    facts, given = item.facts, item.handed
    marks = read_marks(facts)
    return tuple(Owed(text, bound(text, marks, item.person)) for text in facts if owed(text, item.person, given))


def said(reading: Marker) -> Mapping[str, str | list[str]]:
    """What a reading says, each key as `record` takes it"""
    return {name: _value(reading, name) for name in reading.values if name not in BOUND}


def _value(reading: Marker, name: str) -> str | list[str]:
    key, value = MARKS[READ_KIND].key(name), reading.values[name]
    assert key is not None  # a marker holds the registry's keys alone
    texts = [
        one.shown(reading.repo) if isinstance(one, ItemRef) else key.text(one)
        for one in (value if isinstance(value, tuple) else (value,))
    ]
    return texts if isinstance(value, tuple) else texts[0]


def stamped(at: dt.datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")
