"""Spec 160 part 2: a person's prose is read once (D-198), and its reading recorded on the item.

`shipmill readings record N --of ID --edited T key=value...` writes one `read` marker and its
visible line into the item's one readings comment, by the App: it replaces the line of the same
`of`, drops the lines of texts that are gone, checks every key through `marker_text.render`, and
returns a `Done` whose `touched` names the item, so the adapter settles its cache row (S-158-23).
`shipmill readings show N` prints each text owed a reading with its reading's keys or `unread`.

The operation reads the item's texts through a hub, as the other operations of spec 143 do, and
parses each with the codec; which texts are owed and which reading binds to each is the model's
rule (`model.owed`, `model.bound`)."""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill import marker_text, thread_marks
from shipmill.errors import ReleaseError
from shipmill.model import (
    AGENT_KIND,
    MARKS,
    READ_KIND,
    READ_VERSION,
    READINGS_KIND,
    TRUSTED,
    Association,
    Author,
    Commented,
    CommentEdited,
    CommentRef,
    GoalRef,
    Handed,
    ItemFacts,
    ItemRef,
    Kind,
    Marker,
    MarkKey,
    MarkValue,
    Remark,
    TextFacts,
    Triaged,
    bound,
    handed,
    owed,
    prose_rule,
    read_marks,
    unread,
)
from shipmill.operations import Code, Done, Refusal, collect, refuse

LIMIT = 65_536  # GitHub's longest comment body, in characters; a longer readings list continues
_BOUND = ("of", "edited", "v")  # the keys the command writes itself, from --of, --edited and the registry


@dataclass(frozen=True, slots=True)
class Text:
    """One body or comment of an item as the hub read it: its id (`body` for the item's own),
    its author, `createdAt`, `lastEditedAt`, and its text, which only the codec reads"""

    of: CommentRef
    author: Author
    at: dt.datetime
    edited: dt.datetime | None
    body: str


def _time(value: object, what: str) -> dt.datetime:
    if not isinstance(value, str):
        raise ReleaseError(f"{what} is no time GitHub gives: {value!r}")
    try:
        moment = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ReleaseError(f"{what} is no time GitHub gives: {value!r}") from None
    if moment.utcoffset() != dt.timedelta(0):
        raise ReleaseError(f"{what} is no time in UTC: {value!r}")
    return moment.astimezone(dt.UTC)


def text_of(node: Mapping[str, object], comment: object) -> Text:
    """One text from GitHub's GraphQL node of an issue, a pull request or a comment: the body's
    when comment is None, else the comment's by its databaseId. A field GitHub always gives
    and this one lacks is refused"""
    if comment is None:
        of = CommentRef(None)
    elif isinstance(comment, int) and not isinstance(comment, bool):
        of = CommentRef(comment)
    else:
        raise ReleaseError(f"a comment's databaseId is a number, got {comment!r}")
    author = node.get("author")
    login, bot = "ghost", False  # a deleted account's, as GitHub names it
    if author is not None:
        if not isinstance(author, Mapping) or not isinstance(author.get("login"), str):
            raise ReleaseError(f"{of}'s author is no GitHub actor: {author!r}")
        login, bot = str(author["login"]), author.get("__typename") == "Bot"
        if bot and not login.endswith("[bot]"):
            login += "[bot]"  # as REST and --bot-login spell a Bot
    try:
        association = Association(str(node.get("authorAssociation")))
    except ValueError:
        raise ReleaseError(
            f"{of}'s author association is none GitHub gives: {node.get('authorAssociation')!r}"
        ) from None
    body = node.get("body")
    if not isinstance(body, str):
        raise ReleaseError(f"{of} has no text GitHub gives: {body!r}")
    edited = node.get("lastEditedAt")
    return Text(
        of,
        Author(login, association, bot),
        _time(node.get("createdAt"), f"{of}'s createdAt"),
        None if edited is None else _time(edited, f"{of}'s lastEditedAt"),
        body,
    )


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


def writes(author: Author, app: str | None, person: str | None) -> bool:
    """D-16, D-198: whether author may write shipmill's own text on an item, so its readings and
    markers count: the App where it is set (the codec already holds that), and where it is not,
    the --bot-login shipmill writes as or an author D-16 trusts, never an outsider or another bot"""
    if app is not None:
        return True
    if person is not None and author.login.lower() == person.lower():
        return True
    return not author.bot and author.association in TRUSTED


def facts(texts: Sequence[Text], repo: str, app: str | None, person: str | None) -> tuple[TextFacts, ...]:
    """Each text as the prose rule reads it: parsed once by the codec, its markers and malformed
    lines kept, its text dropped. Where no App is set, a text with the agent marker by an author
    who may not write shipmill's own (`writes`) is a person's text, its markers none"""
    found: list[TextFacts] = []
    for text in texts:
        own = marker_text.own(text.body, text.author, app) and writes(text.author, app, person)
        parsed = marker_text.parse(text.body, text.author, text.at, repo, app=app) if own else []
        marks = tuple(one for one in parsed if isinstance(one, Marker))
        malformed = tuple(one for one in parsed if not isinstance(one, Marker))
        found.append(TextFacts(text.of, text.author, text.at, text.edited, own, marks, malformed))
    return tuple(found)


def app_of(bot_login: str | None) -> str | None:
    """The App's login where the --bot-login names one (`<slug>[bot]`, D-62); None where shipmill
    writes as a person, the maintainer's own account"""
    return bot_login if bot_login is not None and bot_login.lower().endswith("[bot]") else None


def person_of(bot_login: str | None) -> str | None:
    """The person shipmill writes as (D-16): the --bot-login where it names no App"""
    return None if app_of(bot_login) is not None else bot_login


def checked(text: TextFacts, app: str | None, person: str | None) -> TextFacts:
    """D-62: a text the read counted as shipmill's own stays so only where its author may write
    shipmill's own (`writes`): where the App is set, the App alone, so a person who pasted the
    agent line is a person whose text is owed a reading, its markers none"""
    if not text.own:
        return text
    mine = text.author.login.lower() == app.lower() if app is not None else writes(text.author, None, person)
    if mine:
        return text
    return TextFacts(text.of, text.author, text.at, text.edited)


def remark_text(remark: Remark, bot_login: str | None) -> TextFacts | None:
    """A comment of an item's facts as the prose rule reads it, D-62's App check applied; None for
    one read without its databaseId, which binds no reading"""
    if remark.id is None:
        return None
    own = TextFacts(
        CommentRef(remark.id),
        remark.author,
        remark.at,
        remark.edited,
        remark.agent,
        remark.marks if remark.agent else (),
        remark.malformed if remark.agent else (),
    )
    return checked(own, app_of(bot_login), person_of(bot_login))


def item_texts(facts: ItemFacts, bot_login: str | None) -> tuple[TextFacts, ...]:
    """S-160-13: an item's body and comments as the prose rule reads them (remark_text): its body
    first, where the read gave its createdAt, then its comments, oldest first"""
    app, person = app_of(bot_login), person_of(bot_login)
    body = () if facts.body is None else (checked(facts.body, app, person),)
    comments = (remark_text(remark, bot_login) for remark in facts.comments)
    return (*body, *(text for text in comments if text is not None))


# S-160-33 (D-199): the marker of shipmill's own that lifts an issue's LEGACY, its triage verdict;
# a pull request's is its review record, which pr_gate.py reads from its reviews
ISSUE_LIFT = "verdict"


def item_rule(facts: ItemFacts, bot_login: str | None) -> Triaged | None:
    """S-160-13, S-160-14, S-160-33: an item's reading by its texts alone (`model.prose_rule`):
    MARKER_MALFORMED, else UNREAD, else LEGACY until a newer verdict of shipmill's own, else None"""
    texts = item_texts(facts, bot_login)
    lift = ISSUE_LIFT if facts.kind is Kind.ISSUE else None
    return item_rule_of(texts, bot_login, handed_of(facts, bot_login), lift)


def item_rule_of(
    texts: Sequence[TextFacts],
    bot_login: str | None,
    handed: Handed | None = None,
    lift: str | None = ISSUE_LIFT,
    lifted: Sequence[dt.datetime] = (),
) -> Triaged | None:
    """item_rule over texts already read, owed as D-16 says for the --bot-login, and an issue's
    assignees' comments after its newest hand-off by ``handed`` (handed_of); a legacy text holds
    the item LEGACY until a newer text of shipmill's own carrying ``lift``, or a moment in
    ``lifted`` after it (S-160-33)"""
    return prose_rule(texts, person_of(bot_login), handed, lift, lifted)


def handed_of(facts: ItemFacts, bot_login: str | None) -> Handed | None:
    """Spec 160 section 1: an issue's assignees and its newest hand-off, as person_facts reads
    them (spec 017): the newest comment the `handoff` pair opens by the --bot-login or an author
    D-16 trusts; None for a pull request, an issue without an assignee or without a hand-off"""
    if facts.kind is not Kind.ISSUE or not facts.assignees:
        return None
    bot = None if bot_login is None else bot_login.lower()
    times = [
        r.at
        for r in facts.comments
        if (o := r.opening) is not None
        and o.kind == thread_marks.HANDOFF
        and (r.author.association in TRUSTED or r.author.login.lower() == bot)
    ]
    return Handed(facts.assignees, max(times)) if times else None


def node_texts(node: Mapping[str, object], repo: str, bot_login: str | None) -> tuple[TextFacts, ...]:
    """S-160-13: an item's body and comments from GitHub's GraphQL node of it (`body`,
    `createdAt`, `lastEditedAt`, its author and `comments { nodes }` with each one's
    databaseId), each parsed once by the codec (`facts`); a body read without its createdAt and a
    comment without its databaseId bind no reading and are left out"""
    texts: list[Text] = []
    if isinstance(node.get("body"), str) and node.get("createdAt"):
        texts.append(text_of(node, None))
    comments = node.get("comments")
    nodes = comments.get("nodes") if isinstance(comments, Mapping) else None
    if not isinstance(nodes, list):
        raise ReleaseError(f"an item's comments are {{nodes}}, got {comments!r}")
    for comment in nodes:
        if not isinstance(comment, Mapping):
            raise ReleaseError(f"a comment is no GitHub node: {comment!r}")
        if comment.get("databaseId") is not None:
            texts.append(text_of(comment, comment["databaseId"]))
    return facts(texts, repo, app_of(bot_login), person_of(bot_login))


def bound_each(
    texts: Sequence[Text | None], repo: str, app: str | None, person: str | None
) -> tuple[Marker | None, ...]:
    """Spec 160 section 3: the reading bound to each text, by its place (`model.bound`), from the
    readings comments among them that may be shipmill's own (`facts`); None for a text the read
    gave without its id (None here), shipmill's own text, and a person's no reading covers, so
    its prose counts for nothing"""
    read = facts([text for text in texts if text is not None], repo, app, person)
    marks = read_marks(read)
    found = {text.of: bound(text, marks, person) for text in read if not text.own} if marks else {}
    return tuple(None if text is None else found.get(text.of) for text in texts)


def node_each(nodes: Sequence[Mapping[str, object]], repo: str, bot_login: str | None) -> tuple[Marker | None, ...]:
    """bound_each over GitHub's GraphQL comment nodes, D-16's trust read for the --bot-login: a
    node read without its databaseId binds no reading"""
    texts = [text_of(node, node["databaseId"]) if node.get("databaseId") is not None else None for node in nodes]
    return bound_each(texts, repo, app_of(bot_login), person_of(bot_login))


def remark_readings(remarks: Sequence[Remark], bot_login: str | None) -> dict[int, Marker]:
    """Spec 160 section 3: the reading bound to each comment of an item's facts, by its
    databaseId (remark_text, D-62's App check applied); a comment with none is left out"""
    texts = [text for text in (remark_text(remark, bot_login) for remark in remarks) if text is not None]
    marks = read_marks(texts)
    person = person_of(bot_login)
    found: dict[int, Marker] = {}
    for text in texts:
        reading = None if text.own or text.of.id is None else bound(text, marks, person)
        if reading is not None and text.of.id is not None:
            found[text.of.id] = reading
    return found


def unread_each(
    texts: Sequence[Text | None], repo: str, app: str | None, person: str | None
) -> tuple[bool | None, ...]:
    """Spec 160 sections 1 and 3: whether each text is owed a reading (`model.owed`, D-16) that
    none of the readings comments among them binds (`model.unread`), by its place, as bound_each
    reads them; None for a text the read gave without its id, which its caller decides. A
    readings comment the read missed binds nothing, so the text reads unread: it fails closed"""
    read = facts([text for text in texts if text is not None], repo, app, person)
    owing = {text.of for text in unread(read, person)}
    return tuple(None if text is None else text.of in owing for text in texts)


def node_unread(nodes: Sequence[Mapping[str, object]], repo: str, bot_login: str | None) -> tuple[bool | None, ...]:
    """unread_each over GitHub's GraphQL comment nodes, D-16's trust read for the --bot-login;
    None for a node read without its databaseId"""
    texts = [text_of(node, node["databaseId"]) if node.get("databaseId") is not None else None for node in nodes]
    return unread_each(texts, repo, app_of(bot_login), person_of(bot_login))


def unread_after(facts: ItemFacts, at: int, bot_login: str | None) -> bool:
    """Spec 160 sections 1 and 3: whether a comment of an item's facts after the one at index
    ``at`` is owed a reading none binds (`model.unread` over item_texts, D-62's App check applied,
    so a trusted person who pasted the agent line is owed one too, and an issue's assignee's after
    its newest hand-off, trusted or not, by handed_of); any other outsider's is owed nothing"""
    texts = item_texts(facts, bot_login)
    owing = {text.of for text in unread(texts, person_of(bot_login), handed_of(facts, bot_login))}
    return any(r.id is not None and CommentRef(r.id) in owing for r in facts.comments[at + 1 :])


def says(reading: Marker | None, key: str) -> bool:
    """Whether a reading records a yes key: `veto=yes` (spec 030's veto), `done=yes` (spec 017's
    done report); False for no reading"""
    return reading is not None and reading.values.get(key) is True


def answers(reading: Marker | None) -> bool:
    """S-055-8, spec 160 section 3: whether a reading records a person's direct answer to a
    needs-decision question, `question=<comment>` with its `option=`, or `own=yes`"""
    return reading is not None and ("question" in reading.values or reading.values.get("own") is True)


def option(reading: Marker | None) -> str | None:
    """Spec 160 section 4: the answer a reading records as the retro counts it, as a relay's
    reads (retro.relayed_answer): its option's number, or "" for the person's own answer or
    none; None when it records no answer"""
    if reading is None or not answers(reading):
        return None
    taken = reading.values.get("option")
    return "" if reading.values.get("own") is True or not isinstance(taken, int) else str(taken)


def own_body(node: Mapping[str, object], bot_login: str | None) -> bool:
    """D-62: whether the body of GitHub's GraphQL node of an item is shipmill's own: it carries
    the agent marker, and where the --bot-login names the App, the App wrote it"""
    body = node.get("body")
    if not isinstance(body, str) or not marker_text.signed(body):
        return False
    app = app_of(bot_login)
    if app is None:
        return True
    author = node.get("author")
    login = author.get("login") if isinstance(author, Mapping) else None
    if not isinstance(login, str):
        return False
    if isinstance(author, Mapping) and author.get("__typename") == "Bot" and not login.endswith("[bot]"):
        login += "[bot]"  # as REST and --bot-login spell a Bot
    return login.lower() == app.lower()


def serves(reading: Marker | None) -> tuple[GoalRef, ...]:
    """The goals a reading's `serves=` names, in order; none without a reading or the key"""
    found = () if reading is None else reading.values.get("serves", ())
    return tuple(goal for goal in found if isinstance(goal, GoalRef)) if isinstance(found, tuple) else ()


def body_reading(texts: Sequence[TextFacts]) -> Marker | None:
    """S-160-10, S-160-12: the reading bound to an item's body among its texts read as the prose
    rule reads them (`model.bound`): what a person's body says that a reader acts on, such as
    `check=yes`, `serves=`, `spec_for=` or `repairs=`. None where the body is shipmill's own (its
    `item` pair says it), was not read, or has no reading bound to it, so its prose counts for
    nothing (D-198)"""
    body = next((text for text in texts if text.of.id is None), None)
    if body is None or body.own:
        return None
    return bound(body, read_marks(texts))


def node_reading(node: Mapping[str, object], repo: str, bot_login: str | None) -> Marker | None:
    """body_reading from GitHub's GraphQL node of an item (node_texts); None for a node read
    without its body's createdAt or without its comments, where the readings comment lives, so
    such a read binds no reading"""
    if not node.get("createdAt") or not isinstance(node.get("comments"), Mapping):
        return None
    return body_reading(node_texts(node, repo, bot_login))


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


def _pair(marker: Marker) -> list[str]:
    visible, line = marker_text.render(marker)
    return [visible, line]


def readings_comment(body: str) -> bool:
    """Whether a comment's body opens as a readings comment `bodies` writes, by the `readings`
    pair on its second line; who wrote it is the read's to judge (`facts`), so a fetch can tell
    how far back an item's readings lie before it knows the --bot-login"""
    lines = body.splitlines()
    head = _pair(Marker.of(READINGS_KIND, "o/r"))[1]  # the pair names no repo: any one spells it
    return len(lines) > 1 and lines[1].strip() == head


def bodies(marks: Sequence[Marker], repo: str, limit: int = LIMIT) -> tuple[str, ...]:
    """S-160-10: the readings comments that hold marks, in order: each opens with the `readings`
    pair and closes with the agent pair, and one past limit continues in the next"""
    head = _pair(Marker.of(READINGS_KIND, repo))
    tail = _pair(Marker.of(AGENT_KIND, repo))
    room = limit - len("\n".join(head + tail)) - 1
    out: list[list[str]] = [[]]
    for mark in marks:
        pair = _pair(mark)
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
