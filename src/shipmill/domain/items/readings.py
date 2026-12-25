"""Spec 160 part 2: a person's prose is read once (D-198), and every reader takes what it says from
the reading recorded on the item, never from the prose.

An item's texts (`Text`, from GitHub's nodes by `text_of`) are parsed with the codec into the facts
the prose rule reads (`facts`); which texts are owed a reading and which reading binds to each is
`domain.items.state`'s rule (`owed`, `bound`). `shipmill readings record` and `show`, which write and
print the readings, are in `ops.readings`."""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain import author as author_rules
from shipmill.domain.author import Association, Author, app_of
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.item import ItemFacts, Remark, TextFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.state import Handed, Triaged, bound, prose_rule, read_marks, unread
from shipmill.domain.marks import codec, thread_marks
from shipmill.domain.marks.codec import (
    AGENT_KIND,
    READINGS_KIND,
    CommentRef,
    Marker,
)
from shipmill.domain.reference import GoalRef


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
        raise ShipmillError(f"{what} is no time GitHub gives: {value!r}")
    try:
        moment = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ShipmillError(f"{what} is no time GitHub gives: {value!r}") from None
    if moment.utcoffset() != dt.timedelta(0):
        raise ShipmillError(f"{what} is no time in UTC: {value!r}")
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
        raise ShipmillError(f"a comment's databaseId is a number, got {comment!r}")
    author = node.get("author")
    login, bot = "ghost", False  # a deleted account's, as GitHub names it
    if author is not None:
        if not isinstance(author, Mapping) or not isinstance(author.get("login"), str):
            raise ShipmillError(f"{of}'s author is no GitHub actor: {author!r}")
        login, bot = str(author["login"]), author.get("__typename") == "Bot"
        if bot and not login.endswith("[bot]"):
            login += "[bot]"  # as REST and --bot-login spell a Bot
    try:
        association = Association(str(node.get("authorAssociation")))
    except ValueError:
        raise ShipmillError(
            f"{of}'s author association is none GitHub gives: {node.get('authorAssociation')!r}"
        ) from None
    body = node.get("body")
    if not isinstance(body, str):
        raise ShipmillError(f"{of} has no text GitHub gives: {body!r}")
    edited = node.get("lastEditedAt")
    return Text(
        of,
        Author(login, association, bot),
        _time(node.get("createdAt"), f"{of}'s createdAt"),
        None if edited is None else _time(edited, f"{of}'s lastEditedAt"),
        body,
    )


def writes(author: Author, app: str | None, person: str | None) -> bool:
    """D-16, D-198: whether author may write shipmill's own text on an item, so its readings and
    markers count: the App where it is set (the codec already holds that), and where it is not,
    the --bot-login shipmill writes as or an author D-16 trusts, never an outsider or another bot"""
    if app is not None:
        return True
    if person is not None and author.login.lower() == person.lower():
        return True
    return not author.bot and author_rules.trusted(author.association, author.login)


def facts(texts: Sequence[Text], repo: str, app: str | None, person: str | None) -> tuple[TextFacts, ...]:
    """Each text as the prose rule reads it: parsed once by the codec, its markers and malformed
    lines kept, its text dropped. Where no App is set, a text with the agent marker by an author
    who may not write shipmill's own (`writes`) is a person's text, its markers none"""
    found: list[TextFacts] = []
    for text in texts:
        own = codec.own(text.body, text.author, app) and writes(text.author, app, person)
        parsed = codec.parse(text.body, text.author, text.at, repo, app=app) if own else []
        marks = tuple(one for one in parsed if isinstance(one, Marker))
        malformed = tuple(one for one in parsed if not isinstance(one, Marker))
        found.append(TextFacts(text.of, text.author, text.at, text.edited, own, marks, malformed))
    return tuple(found)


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
    """S-160-13, S-160-14, S-160-33: an item's reading by its texts alone (`state.prose_rule`):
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
        and (r.author.login.lower() == bot or author_rules.trusted(r.author.association, r.author.login, r.author.bot))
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
        raise ShipmillError(f"an item's comments are {{nodes}}, got {comments!r}")
    for comment in nodes:
        if not isinstance(comment, Mapping):
            raise ShipmillError(f"a comment is no GitHub node: {comment!r}")
        if comment.get("databaseId") is not None:
            texts.append(text_of(comment, comment["databaseId"]))
    return facts(texts, repo, app_of(bot_login), person_of(bot_login))


def bound_each(
    texts: Sequence[Text | None], repo: str, app: str | None, person: str | None
) -> tuple[Marker | None, ...]:
    """Spec 160 section 3: the reading bound to each text, by its place (`state.bound`), from the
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
    """Spec 160 sections 1 and 3: whether each text is owed a reading (`state.owed`, D-16) that
    none of the readings comments among them binds (`state.unread`), by its place, as bound_each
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
    ``at`` is owed a reading none binds (`state.unread` over item_texts, D-62's App check applied,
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
    reads (thread_answers.relayed_answer): its option's number, or "" for the person's own answer or
    none; None when it records no answer"""
    if reading is None or not answers(reading):
        return None
    taken = reading.values.get("option")
    return "" if reading.values.get("own") is True or not isinstance(taken, int) else str(taken)


def own_body(node: Mapping[str, object], bot_login: str | None) -> bool:
    """D-62: whether the body of GitHub's GraphQL node of an item is shipmill's own: it carries
    the agent marker, and where the --bot-login names the App, the App wrote it"""
    body = node.get("body")
    if not isinstance(body, str) or not codec.signed(body):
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
    rule reads them (`state.bound`): what a person's body says that a reader acts on, such as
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


def pair_lines(marker: Marker) -> list[str]:
    visible, line = codec.render(marker)
    return [visible, line]


def readings_comment(body: str) -> bool:
    """Whether a comment's body opens as a readings comment `bodies` writes, by the `readings`
    pair on its second line; who wrote it is the read's to judge (`facts`), so a fetch can tell
    how far back an item's readings lie before it knows the --bot-login"""
    lines = body.splitlines()
    head = pair_lines(Marker.of(READINGS_KIND, "o/r"))[1]  # the pair names no repo: any one spells it
    return len(lines) > 1 and lines[1].strip() == head


LIMIT = 65_536  # GitHub's longest comment, in characters


def pages(marks: Sequence[Marker], repo: str, limit: int = LIMIT) -> tuple[tuple[Marker, ...], ...]:
    """S-160-10: the readings each readings comment holds, in order: a list past limit goes on in
    the next comment. One comment, empty, for no reading"""
    room = limit - len(comment_of((), repo))
    found: list[list[Marker]] = [[]]
    left = room
    for mark in marks:
        size = sum(len(line) + 1 for line in pair_lines(mark))
        if size > room:
            raise ShipmillError(f"a reading of {mark.values['of']} is longer than a comment can hold")
        if size > left:
            found.append([])
            left = room
        found[-1].append(mark)
        left -= size
    return tuple(tuple(page) for page in found)


def comment_of(marks: Sequence[Marker], repo: str) -> str:
    """A readings comment: the `readings` pair, each reading's, then the agent pair"""
    pairs = (Marker.of(READINGS_KIND, repo), *marks, Marker.of(AGENT_KIND, repo))
    return "".join(f"{line}\n" for mark in pairs for line in pair_lines(mark))


def bodies(marks: Sequence[Marker], repo: str, limit: int = LIMIT) -> tuple[str, ...]:
    """The readings comments that hold marks, in order"""
    return tuple(comment_of(page, repo) for page in pages(marks, repo, limit))


def holds_readings(text: TextFacts) -> bool:
    """Whether a text is a readings comment that counts: shipmill's own, with the `readings` marker"""
    return text.own and text.of.id is not None and any(mark.kind == READINGS_KIND for mark in text.marks)
