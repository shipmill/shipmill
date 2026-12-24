"""Spec 160 part 2: a person's prose is read once (D-198), and its reading recorded on the item.

`shipmill readings record N --of ID --edited T key=value...` writes one `read` marker and its
visible line into the item's one readings comment, by the App: it replaces the line of the same
`of`, drops the lines of texts that are gone, checks every key through `marker_text.render`, and
returns a `Done` whose `touched` names the item, so the adapter settles its cache row (S-158-23).
`shipmill readings show N` prints each text owed a reading with its reading's keys or `unread`.

The operation reads the item's texts through a hub, as the other operations of spec 143 do, and
parses each with the codec; which texts are owed and which reading binds to each is the model's
rule (`model.owed`, `model.bound`).

The readers are `domain.items.readings` (spec 169, slice 4a), and this module imports each back; it
keeps the two commands until phase 4.2."""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill import marker_text
from shipmill.domain.author import app_of as app_of
from shipmill.domain.items.readings import ISSUE_LIFT as ISSUE_LIFT
from shipmill.domain.items.readings import Text as Text
from shipmill.domain.items.readings import answers as answers
from shipmill.domain.items.readings import body_reading as body_reading
from shipmill.domain.items.readings import bound_each as bound_each
from shipmill.domain.items.readings import checked as checked
from shipmill.domain.items.readings import facts as facts
from shipmill.domain.items.readings import handed_of as handed_of
from shipmill.domain.items.readings import item_rule as item_rule
from shipmill.domain.items.readings import item_rule_of as item_rule_of
from shipmill.domain.items.readings import item_texts as item_texts
from shipmill.domain.items.readings import node_each as node_each
from shipmill.domain.items.readings import node_reading as node_reading
from shipmill.domain.items.readings import node_texts as node_texts
from shipmill.domain.items.readings import node_unread as node_unread
from shipmill.domain.items.readings import option as option
from shipmill.domain.items.readings import own_body as own_body
from shipmill.domain.items.readings import pair_lines as pair_lines
from shipmill.domain.items.readings import person_of as person_of
from shipmill.domain.items.readings import readings_comment as readings_comment
from shipmill.domain.items.readings import remark_readings as remark_readings
from shipmill.domain.items.readings import remark_text as remark_text
from shipmill.domain.items.readings import says as says
from shipmill.domain.items.readings import serves as serves
from shipmill.domain.items.readings import text_of as text_of
from shipmill.domain.items.readings import unread_after as unread_after
from shipmill.domain.items.readings import unread_each as unread_each
from shipmill.domain.items.readings import writes as writes
from shipmill.errors import ReleaseError
from shipmill.model import (
    AGENT_KIND,
    MARKS,
    READ_KIND,
    READ_VERSION,
    READINGS_KIND,
    Commented,
    CommentEdited,
    CommentRef,
    ItemRef,
    Marker,
    MarkKey,
    MarkValue,
    TextFacts,
    bound,
    handed,
    owed,
    read_marks,
)
from shipmill.operations import Code, Done, Refusal, collect, refuse

LIMIT = 65_536  # GitHub's longest comment body, in characters; a longer readings list continues
_BOUND = ("of", "edited", "v")  # the keys the command writes itself, from --of, --edited and the registry


class ReadingsHub(Protocol):
    @property
    def repo(self) -> str:
        """The item's repo, owner/name"""
        ...

    def viewer(self) -> str:
        """The login shipmill gh writes as"""
        ...

    def app(self) -> str | None:
        """The App's bot login, `<slug>[bot]`, where the repo sets the App; None where shipmill
        writes as a person"""
        ...

    def texts(self, number: int) -> Sequence[Text]:
        """The item's body, then its comments, oldest first"""
        ...

    def assignees(self, number: int) -> tuple[str, ...]:
        """The logins an issue is assigned to; none for a pull request"""
        ...

    def create(self, number: int, body: str) -> Commented:
        """Post a comment on the item through shipmill gh's path: the comment as GitHub's answer
        gives it, its URL among it (spec 158 section 11)"""
        ...

    def edit(self, number: int, comment: int, body: str) -> CommentEdited:
        """Rewrite a comment of item number through shipmill gh's path: the edit as GitHub's answer
        gives it, its URL among it"""
        ...


@dataclass(frozen=True, slots=True)
class RecordRequest:
    number: int
    of: str
    edited: str
    keys: tuple[str, ...] = ()
    dry_run: bool = False


@dataclass(frozen=True, slots=True)
class Owed:
    """S-160-16: one text owed a reading, and the reading bound to it, None while unread"""

    text: TextFacts
    reading: Marker | None

    def as_dict(self) -> dict[str, object]:
        keys = None
        if self.reading is not None:
            keys = {name: _said(self.reading, name) for name in self.reading.values if name not in _BOUND}
        return {
            "of": str(self.text.of),
            "author": self.text.author.login,
            "edited": _stamp(self.text.stamp),
            "state": "unread" if self.reading is None else "read",
            "reading": keys,
        }

    @property
    def line(self) -> str:
        if self.reading is None:
            return f"{self.text.named}: unread"
        return f"{self.text.named}: {self.reading.shown}"


def _stamp(at: dt.datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def _said(marker: Marker, name: str) -> str | list[str]:
    """A key's value as the marker line spells it, a list as a list"""
    key = _key(name)
    value = marker.values[name]
    if isinstance(value, tuple):
        return [_one(key, one, marker.repo) for one in value]
    return _one(key, value, marker.repo)


def _one(key: MarkKey, value: MarkValue, repo: str) -> str:
    if isinstance(value, ItemRef):
        return value.shown(repo)
    if isinstance(value, tuple):
        raise ReleaseError(f"key {key.name} holds one value, got {value!r}")
    return key.text(value)


def _key(name: str) -> MarkKey:
    found = MARKS[READ_KIND].key(name)
    if found is None:
        raise ReleaseError(f"kind {READ_KIND} has no key {name}")
    return found


def _logins(hub: ReadingsHub) -> tuple[str | None, str | None]:
    """The App's login where the App is set, and the --bot-login of D-16, the person shipmill
    writes as where it is not"""
    app = hub.app()
    return app, None if app is not None else hub.viewer()


def show(number: int, hub: ReadingsHub) -> tuple[Owed, ...]:
    """S-160-16: each text of the item owed a reading, an issue's assignee's after its newest
    hand-off too (`model.handed`), with the reading bound to it or none"""
    app, person = _logins(hub)
    texts = facts(hub.texts(number), hub.repo, app, person)
    marks = read_marks(texts)
    given = handed(texts, hub.assignees(number))
    return tuple(Owed(text, bound(text, marks, person)) for text in texts if owed(text, person, given))


def _reading(request: RecordRequest, repo: str) -> Marker:
    """The `read` marker the request records, every key checked against the registry; a key it
    doesn't allow for `read`, a key given twice or a malformed key=value is BAD_ARGUMENTS"""
    values: dict[str, object] = {}
    problems: list[str] = []
    for pair in request.keys:
        name, equals, value = pair.partition("=")
        if not equals or not name or not value:
            problems.append(f"{pair!r} is no key=value")
        elif name in _BOUND:
            problems.append(f"{name} is written from --of, --edited and the registry, never as a key")
        elif name in values:
            problems.append(f"key {name} is given twice")
        else:
            key = MARKS[READ_KIND].key(name)
            if key is None:
                problems.append(f"{name} is no key the registry allows for {READ_KIND}")
            else:
                values[name] = value.split(",") if key.many else value
    if problems:
        raise refuse(Code.BAD_ARGUMENTS, "shipmill readings record is refused: " + "; ".join(problems), rule="S-160-10")
    try:
        marker = Marker.of(READ_KIND, repo, of=request.of, edited=request.edited, v=READ_VERSION, **values)
        marker_text.render(marker)
    except ReleaseError as error:
        raise refuse(Code.BAD_ARGUMENTS, f"shipmill readings record is refused: {error}", rule="S-160-10") from None
    return marker


def bodies(marks: Sequence[Marker], repo: str, limit: int = LIMIT) -> tuple[str, ...]:
    """S-160-10: the readings comments that hold marks, in order: each opens with the `readings`
    pair and closes with the agent pair, and one past limit continues in the next"""
    head = pair_lines(Marker.of(READINGS_KIND, repo))
    tail = pair_lines(Marker.of(AGENT_KIND, repo))
    room = limit - len("\n".join(head + tail)) - 1
    out: list[list[str]] = [[]]
    for mark in marks:
        pair = pair_lines(mark)
        size = len("\n".join(pair)) + 1
        if size > room:
            raise ReleaseError(f"a reading of {mark.values['of']} is longer than a comment can hold")
        if out[-1] and len("\n".join(out[-1])) + 1 + size > room:
            out.append([])
        out[-1].extend(pair)
    return tuple("\n".join(head + lines + tail) + "\n" for lines in out)


def _readings_comments(texts: Sequence[TextFacts]) -> list[int]:
    """The ids of the readings comments shipmill wrote, oldest first"""
    return [
        text.of.id
        for text in texts
        if text.own and text.of.id is not None and any(m.kind == READINGS_KIND for m in text.marks)
    ]


def record(request: RecordRequest, hub: ReadingsHub, say: Callable[[str], None]) -> Done:
    """S-160-10, S-160-15: write the reading into the item's readings comments, replacing the
    reading of the same text and dropping those of texts that are gone; with --dry-run, print
    the comments it would write. A refusal raises `Refused` before any write"""
    repo = hub.repo
    marker = _reading(request, repo)
    app, person = _logins(hub)
    raw = hub.texts(request.number)
    texts = facts(raw, repo, app, person)
    by_of = {text.of: text for text in texts}
    of = marker.values["of"]
    text = by_of.get(of) if isinstance(of, CommentRef) else None
    refusals: list[Refusal | None] = []
    if text is None:
        refusals.append(Refusal(Code.BAD_ARGUMENTS, f"{repo}#{request.number} has no text {of}", rule="S-160-10"))
    elif text.own:
        refusals.append(
            Refusal(
                Code.BAD_ARGUMENTS,
                f"{of} of {repo}#{request.number} is shipmill's own text, which holds markers and no prose",
                rule="S-160-10",
            )
        )
    elif marker.values["edited"] != text.stamp:
        refusals.append(
            Refusal(
                Code.TEXT_EDITED,
                f"{of} of {repo}#{request.number} was edited at {_stamp(text.stamp)}, not {request.edited}: "
                "read it again and record that reading",
                f"shipmill readings show {request.number}",
            )
        )
    collect(*refusals)
    kept = [m for m in read_marks(texts) if m.values["of"] in by_of and m.values["of"] != of]
    dropped = sum(1 for m in read_marks(texts) if m.values["of"] not in by_of)
    replaced = any(m.values["of"] == of for m in read_marks(texts))
    written = bodies([*kept, marker], repo)
    if request.dry_run:
        for body in written:
            say(body)
        extra = (("of", str(of)), ("replaced", replaced), ("dropped", dropped))
        return Done(None, True, False, written, extra, touched=())
    old = {t.of.id: t for t in raw if t.of.id is not None}
    ids = _readings_comments(texts)
    url = ""
    wrote: list[Commented | CommentEdited] = []
    for index, body in enumerate(written):
        if index >= len(ids):
            wrote.append(hub.create(request.number, body))
            url = wrote[-1].url
        elif old[ids[index]].body != body:
            wrote.append(hub.edit(request.number, ids[index], body))
            url = wrote[-1].url
        else:  # the same reading recorded again: the comment already says it
            url = f"https://github.com/{repo}/issues/{request.number}#issuecomment-{ids[index]}"
    empty = bodies([], repo)[0]
    for spare in ids[len(written) :]:  # a list that shrank leaves its later comments empty
        if old[spare].body != empty:
            wrote.append(hub.edit(request.number, spare, empty))
    say(url)
    extra = (("of", str(of)), ("replaced", replaced), ("dropped", dropped))
    return Done(url, False, False, extra=extra, touched=(ItemRef(repo, request.number),), wrote=tuple(wrote))


def as_json(owed: Sequence[Owed]) -> list[Mapping[str, object]]:
    return [one.as_dict() for one in owed]
