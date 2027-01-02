"""An item's text and people as the triage rules read them, lifted from `forge.item_facts` (spec 169,
slice 4), which imports each name back."""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill.domain import author as authors
from shipmill.domain.author import Association, Author, app_of
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import answers, command_marks, item_marks, readings
from shipmill.domain.items.item import (
    ItemFacts,
    Remark,
    opening,
)
from shipmill.domain.items.label import HUMAN, ROLE, LabelName, Labels
from shipmill.domain.items.state import relays_done
from shipmill.domain.marks import question_family, thread_marks
from shipmill.domain.marks import verdicts as verdict_marks
from shipmill.domain.marks.codec import AGENT_LINE, Malformed, Marker, parse
from shipmill.domain.reference import ItemRef

UTC = dt.UTC


# An agent's record (spec 050, D-62): `shipmill gh` adds this line to every body it writes, so
# a body carrying it on any line, stripped, is never a person's reply or veto
AGENT_MARKER = AGENT_LINE
GHOST = "ghost"  # the login GitHub gives a deleted account, and login() a null author


# A person's item (spec 017): its assignees do it, a hand-off comment tells them it is
# their turn, and a verified comment records that a session checked a close by hand
HUMAN_LABEL = HUMAN
# A role's item (spec 036): labelled role:<name>, a person's item exactly as a human one,
# which counts as role:maintainer. --role NAME=FILLER,... gives each role's fillers, already
# resolved: a role name, a GitHub user login, or a team as @<org>/<team-slug>
ROLE_PREFIX = ROLE
MAINTAINER = "maintainer"


def issue_labels(node: Mapping[str, Any]) -> Labels:
    """Spec 151: an issue's or pull request's labels as GitHub spells them, each compared by
    `LabelName`, case-blind, as GitHub compares a label's name"""
    return Labels.of(str(n["name"]) for n in node["labels"]["nodes"])


def loose_labels(nodes: object) -> Labels:
    """issue_labels read without failing: the label nodes' names that are non-empty strings,
    none from an answer of another shape"""
    if not isinstance(nodes, list):
        return Labels()
    return Labels.of(n["name"] for n in nodes if isinstance(n, dict) and isinstance(n.get("name"), str) and n["name"])


def label_roles(labels: Labels) -> list[str]:
    """item_roles over an item's labels (#2922)"""
    found: list[str] = []
    for label in labels:
        if label == LabelName(HUMAN_LABEL):
            role = MAINTAINER
        elif label.starts(ROLE_PREFIX):
            role = label.key[len(ROLE_PREFIX) :]
        else:
            continue
        if role not in found:
            found.append(role)
    return found


def maintainers_item(labels: Labels) -> bool:
    """D-153, spec 036: whether an item is the maintainer role's by its labels, as label_roles reads
    them: labelled role:maintainer, or human, which counts as it, case-blind (issue 3946)"""
    return MAINTAINER in label_roles(labels)


def own_body(node: Mapping[str, Any], bot_login: str | None) -> bool:
    """body_own over an item's node: a node read without its body's author by the marker alone"""
    unread = "authorAssociation" not in node and node.get("author") is None
    return body_own(str(node.get("body") or ""), None if unread else author_of(node), bot_login)


def body_own(body: str, author: Author | None, bot_login: str | None) -> bool:
    """D-62: whether an item's body is shipmill's own: it carries the agent marker, and where the
    --bot-login names the App, the App wrote it (``author``); a body read without its author (None)
    by the marker alone"""
    if author is None:
        return by_agent(body)
    return own_text(body, author, app_of(bot_login))


def unbound() -> Marker | None:
    """The reading of a body read without its createdAt or its comments: none binds (node_reading)"""
    return None


type Reading = Callable[[], Marker | None]  # a body's bound reading, read only where the rule needs it


def covers_part(pr: Mapping[str, Any], number: int, bot_login: str | None) -> bool:
    """part_covered over a pull request's node (own_body), its person's reading by
    readings.node_reading"""
    own = own_body(pr, bot_login)
    body = str(pr.get("body") or "")
    return part_covered(own, body, number, lambda: readings.node_reading(pr, item_marks.HOME, bot_login))


def part_covered(own: bool, body: str, number: int, reading: Reading) -> bool:
    """Whether a pull request covers part of the issue (#1678, spec 160 E1): shipmill's own body
    (``own``, body_own) by the `item part_of=` pair opening it, as `shipmill pr open --part-of`
    writes it; a person's by the `read part_of=` reading bound to it (``reading``). A `Part of #N`
    line counts for nothing in either. A timeline read gives a linked pull request's body without
    its comments, so a person's binds none there (unbound)"""
    if own:
        return item_marks.part_of(body) == number
    found = reading()
    named = None if found is None else found.values.get("part_of")
    return isinstance(named, ItemRef) and named.repo == item_marks.HOME and named.number == number


def spec_for(body: str) -> tuple[str | None, int] | None:
    """The issue a pull request's body is the spec for, its owner/repo (None for a plain #N) and
    number: shipmill's own body (D-62) by the `item spec_for=` pair that opens it, as spec open
    writes it; a person's `Spec for #N` line counts for nothing (spec 160). A person's spec pull
    request is one by its `read spec_for=` reading, which pr_gate.py reads from its thread; the
    timeline read gives a linked pull request's body without its comments, so none here"""
    return item_marks.spec_for(body) if item_marks.signed(body) else None


def timeline_pulls(issue: Mapping[str, Any]) -> list[tuple[dict[str, Any], bool, bool]]:
    """The pull requests of the repo an issue's timeline links, each node's with whether a
    cross-reference gave it (a ConnectedEvent's subject, linked by hand, is none) and whether
    GitHub says it will close the issue (willCloseTarget)"""
    found = []
    for node in issue["timelineItems"]["nodes"]:
        if "subject" in node:
            pr, cross = node["subject"] or {}, False
        elif "source" in node and not node.get("isCrossRepository"):
            pr, cross = node["source"] or {}, True
        else:
            continue
        if "number" in pr:
            found.append((pr, cross, bool(node.get("willCloseTarget"))))
    return found


def said(node: Mapping[str, Any]) -> command_marks.Said:
    """One comment node as the hold read takes it: its text, and the databaseId, author and times
    a reading binds to, where the read gave them"""
    created = node.get("createdAt")
    return command_marks.Said(
        str(node.get("body") or ""),
        author_of(node) if node.get("author") is not None or "authorAssociation" in node else None,
        comment_id(node),
        None if not created else timestamp(str(created)).astimezone(UTC),
        edited_at(node),
    )


def body_depends(node: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None) -> list[Ref]:
    """body_refs over an item's node, a person's reading by readings.node_reading: a node read
    without its comments binds no reading, and neither does a body whose author the model refuses
    (#2915: readable_facts, the issue gated by its text)"""

    def reading() -> Marker | None:
        whole_thread(node, repo)  # the readings comment may be among the comments the read left out
        try:
            return readings.node_reading(node, "/".join(repo), bot_login)
        except ShipmillError:
            return None

    return body_refs(own_body(node, bot_login), str(node.get("body") or ""), repo, reading)


def body_refs(own: bool, body: str, repo: tuple[str, str], reading: Reading) -> list[Ref]:
    """S-160-23: the items an item's body says it depends on beyond what the forge holds: shipmill's
    own body (``own``, body_own, D-62) by the `item depends=` pair that opens it, which `chains.py link`
    writes where the forge can't hold the blocked-by relation; a person's body by the
    `read depends=` reading bound to it (``reading``, read only for a person's body). A plain #N is
    one of repo's own, each once in order. A `Depends on` line counts for nothing, and a pair pasted
    into a person's body holds nothing: `item_marks.depends_named`, the rule an issue's facts read too"""
    named = item_marks.depends_named(own, lambda: item_marks.depends(body, "/".join(repo)), reading)
    return list(dict.fromkeys(ref_of(r) for r in named))


def whole_thread(item: Mapping[str, Any], repo: tuple[str, str]) -> None:
    """Spec 160 (#2960): an item whose read left older comments out (`pageInfo.hasPreviousPage`)
    is no input to a state reader: each read that asks for WINDOW_INFO completes the thread first
    (complete_thread), so this guard fails only a read that forgot to, never a long thread"""
    if dig(item, "comments", "pageInfo", "hasPreviousPage") is True:
        raise ShipmillError(
            f"{'/'.join(repo)}#{item.get('number')}: its read holds only its newest comments, and its"
            " state is read from its whole thread (its readings comment, its waits-on pairs);"
            " complete_thread pages them back first"
        )


def own_waits(
    item: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None, trusted_only: bool = False
) -> list[tuple[Mapping[str, Any], command_marks.WaitMark]]:
    """S-160-23: each comment of shipmill's own (D-62) on an item that a `waits-on` pair opens,
    oldest first, with its pair; with trusted_only, a trusted author's alone (D-16, #2478),
    filtered before the newest is taken, so an outsider's pasted pair can't displace the wait. On
    a pull request the newest is its wait (pull_depends), and `chains.py unlink` deletes them all
    to take it up; on an issue each one without `turn` holds its item (item_depends), and unlink
    deletes those naming the item it takes off"""
    whole_thread(item, repo)
    # the pair first: a comment that opens with none is no wait, whoever wrote it, so an author the
    # model refuses on it (#2915) leaves the issue read by its text
    nodes = [
        n
        for n in item["comments"]["nodes"]
        if command_marks.waits_on(str(n.get("body") or ""), "/".join(repo)) is not None
    ]
    return [(nodes[i], wait) for i, wait in said_own_waits([said(n) for n in nodes], repo, bot_login, trusted_only)]


def said_who(comment: command_marks.Said) -> tuple[str, str]:
    """A comment's author's login and association as by_trusted reads them from its node: one read
    without its author is ghost's, with no association"""
    if comment.author is None:
        return GHOST, "NONE"
    return comment.author.login, comment.author.association.value


def said_trusted(comment: command_marks.Said, bot_login: str | None) -> bool:
    """by_trusted over a comment as Said (D-16)"""
    return trusted(*said_who(comment), bot_login)


def said_own_waits(
    comments: Sequence[command_marks.Said], repo: tuple[str, str], bot_login: str | None, trusted_only: bool = False
) -> list[tuple[int, command_marks.WaitMark]]:
    """own_waits over an item's comments as Said, each wait with its comment's index: a comment of
    shipmill's own (D-62) a `waits-on` pair opens, with trusted_only a trusted author's alone (D-16)"""
    app = app_of(bot_login)
    found: list[tuple[int, command_marks.WaitMark]] = []
    for i, comment in enumerate(comments):
        wait = command_marks.waits_on(comment.body, "/".join(repo))
        if wait is None or not comment.own(app):
            continue
        if not trusted_only or said_trusted(comment, bot_login):
            found.append((i, wait))
    return found


# D-62 where the App is set but the reader doesn't know its login (doctor, or `chains.py link`
# without --bot-login): a login no account has, so no text matches it by login; app_texts reads it
ANY_APP = "(the App)[bot]"


def _by_bot(node: Mapping[str, Any]) -> bool:
    author = node.get("author")
    return isinstance(author, Mapping) and author.get("__typename") == "Bot"


def app_texts(node: Mapping[str, Any], bot_login: str | None) -> tuple[Mapping[str, Any], str | None]:
    """D-62, failing closed: with bot_login ANY_APP, the node with a Bot's texts alone, its other
    comments dropped and a body a Bot didn't write emptied, read then as without an App (the agent
    marker alone), so a person's pasted pair or waits-on comment holds nothing, since no person
    writes as a Bot; any other bot_login, the node and the login as they are"""
    if bot_login != ANY_APP:
        return node, bot_login
    found = dict(node)
    comments = node.get("comments")
    if isinstance(comments, Mapping):
        found["comments"] = {
            **comments,
            "nodes": [c for c in comments.get("nodes") or [] if app_keeps(_by_bot(c), bot_login)],
        }
    if not app_keeps(_by_bot(node), bot_login):
        found["body"] = ""
    return found, None


def app_keeps(bot: bool, bot_login: str | None) -> bool:
    """app_texts' rule for one text, ``bot`` whether a Bot wrote it: with bot_login ANY_APP a Bot's
    text alone is kept, with any other every text"""
    return bot_login != ANY_APP or bot


def said_bot(comment: command_marks.Said) -> bool:
    """_by_bot over a comment as Said: GitHub gave its author as a Bot"""
    return comment.author is not None and comment.author.bot


def issue_waits(
    issue: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None
) -> list[tuple[Mapping[str, Any], command_marks.WaitMark]]:
    """said_issue_waits over an issue's node, each wait with its comment node; only the comments
    app_texts keeps that a `waits-on` pair opens are read (own_waits)"""
    texts, _ = app_texts(issue, bot_login)
    whole_thread(texts, repo)
    nodes = [
        n
        for n in texts["comments"]["nodes"]
        if command_marks.waits_on(str(n.get("body") or ""), "/".join(repo)) is not None
    ]
    return [(nodes[i], wait) for i, wait in said_issue_waits([said(n) for n in nodes], repo, bot_login)]


def said_issue_waits(
    comments: Sequence[command_marks.Said], repo: tuple[str, str], bot_login: str | None
) -> list[tuple[int, command_marks.WaitMark]]:
    """S-160-23, D-62, D-16: the waits-on comments that record an issue's waits, each with its index,
    oldest first, as every reader and `chains.py link` count them: shipmill's own (said_own_waits:
    the App's where bot_login names it; ANY_APP a Bot's, app_keeps; with no login the agent marker)
    and by a trusted author (said_trusted: the --bot-login, or an OWNER, MEMBER or COLLABORATOR) or,
    read with no login, a Bot, since no person writes as one; so an outsider's pasted pair records
    nothing, and where a login is given it alone, not any Bot, is the App (records_wait)"""
    app = app_of(None if bot_login == ANY_APP else bot_login)
    found: list[tuple[int, command_marks.WaitMark]] = []
    for i, comment in enumerate(comments):
        wait = command_marks.waits_on(comment.body, "/".join(repo))
        if wait is not None and records_wait(comment.author, comment.own(app), bot_login):
            found.append((i, wait))
    return found


def records_wait(author: Author | None, own: bool, bot_login: str | None) -> bool:
    """#3430: the one rule for whether a waits-on comment records an issue's wait, which an issue's
    text (said_issue_waits) and its facts (depends_facts) both read, ``author`` None for one read
    without its author (ghost's, with no association) and ``own`` whether it is shipmill's own
    (D-62, read with the App's login; with ANY_APP or no login the agent marker alone): shipmill's
    own by a trusted author (D-16: the --bot-login, or an OWNER, MEMBER or COLLABORATOR) or, read
    with no login, a Bot, since no person writes as one; with ANY_APP a Bot's alone (app_keeps)"""
    bot = author is not None and author.bot
    if not own or not app_keeps(bot, bot_login):
        return False
    login = None if bot_login == ANY_APP else bot_login
    who = (GHOST, "NONE") if author is None else (author.login, author.association.value)
    return trusted(*who, login) or (login is None and bot)


def item_depends(issue: Mapping[str, Any], repo: tuple[str, str], bot_login: str | None) -> list[Ref]:
    """depends_of over an issue's node: its body's items (body_depends over the texts app_texts
    keeps, a person's reading by readings.node_reading) and its waits (issue_waits). The node
    carries its body's author, createdAt and lastEditedAt and its comments (PULL_DEPENDS)"""
    texts, login = app_texts(issue, bot_login)
    body = body_depends(texts, repo, login)
    waits = [wait for _, wait in issue_waits(issue, repo, bot_login)]
    return depends_of(int(issue["number"]), body, waits, repo)


def said_depends(
    number: int,
    body: str,
    author: Author | None,
    comments: Sequence[command_marks.Said],
    repo: tuple[str, str],
    bot_login: str | None,
) -> list[Ref]:
    """item_depends over an issue's texts as read, its body read without its createdAt, so a
    person's body binds no reading (unbound): the body, its author (None where the read didn't give
    it) and its comments as Said, oldest first"""
    kept = body if app_keeps(author is not None and author.bot, bot_login) else ""
    login = None if bot_login == ANY_APP else bot_login
    found = body_refs(body_own(kept, author, login), kept, repo, unbound)
    return depends_of(number, found, [wait for _, wait in said_issue_waits(comments, repo, bot_login)], repo)


def depends_facts(facts: ItemFacts, bot_login: str | None) -> list[ItemRef]:
    """item_depends over an issue's facts (S-160-23, #3388, #3430), by the rules its text is read
    by: its body's record (`item_marks.depends_of`, over `item_marks.depends_named`), and each item
    its waits-on comments that record a wait (records_wait, its remark's `agent` as shipmill's own)
    hold it on (held_items): the comment alone is the wait. The issue itself none"""
    found = [*item_marks.depends_of(facts, bot_login), *held_items([w for _, w in facts_waits(facts, bot_login)])]
    return list(dict.fromkeys(r for r in found if r != facts.ref))


def facts_waits(facts: ItemFacts, bot_login: str | None) -> list[tuple[Remark, command_marks.WaitMark]]:
    """issue_waits over an issue's facts (#3430): each comment that records a wait (records_wait,
    its remark's `agent` as shipmill's own), oldest first, with its pair. Its remarks are read with
    the App's login (app_of; with ANY_APP none, so the agent marker alone tells shipmill's own)"""
    found: list[tuple[Remark, command_marks.WaitMark]] = []
    for r in facts.comments:
        if records_wait(r.author, r.agent, bot_login) and (wait := command_marks.wait_of(r.opening)) is not None:
            found.append((r, wait))
    return found


def facts_own_waits(facts: ItemFacts, bot_login: str | None) -> list[tuple[Remark, command_marks.WaitMark]]:
    """own_waits over an item's facts (#3430), as a pull request's wait is read: each comment of
    shipmill's own (D-62: its remark's `agent`; with ANY_APP a Bot's alone, app_keeps) a `waits-on`
    pair opens, oldest first, with its pair, whoever wrote it. Its remarks are read as facts_waits'"""
    found: list[tuple[Remark, command_marks.WaitMark]] = []
    for r in facts.comments:
        if r.agent and app_keeps(r.author.bot, bot_login) and (wait := command_marks.wait_of(r.opening)) is not None:
            found.append((r, wait))
    return found


def depends_of(
    number: int, body: Sequence[Ref], waits: Sequence[command_marks.WaitMark], repo: tuple[str, str]
) -> list[Ref]:
    """S-160-23: the items an issue depends on beyond what its blocked-by relations hold, where the
    forge refused one or the issue waits on a pull request: the `item depends=` pair that opens
    shipmill's own body (D-62, read with bot_login; ANY_APP a Bot's body, app_keeps), or a
    person's reading's `depends=` (body_refs), and each item whose newest `waits-on` pair among
    the comments that record a wait (said_issue_waits) holds it (held_items), as `chains.py link`
    posts one per item through `shipmill wait` on a person's issue. A `Depends on #N` line, an
    outsider's pasted pair, and, with the App set, a pair pasted into a person's body count for
    nothing. A plain #N is one of repo's own, each item once in order, the issue ``number`` itself
    none"""
    found = [*body, *(ref_of(item) for item in held_items(waits))]
    own = fold((*repo, number))
    return list(dict.fromkeys(r for r in found if fold(r) != own))


def held_items(waits: Sequence[command_marks.WaitMark]) -> list[ItemRef]:
    """S-160-23: the items an issue's waits-on pairs (oldest first) hold it on: each item's newest
    pair, where it has no `turn`, as pull_depends judges a pull request's one wait; in the order each
    item was first named"""
    newest: dict[tuple[str, str, int], command_marks.WaitMark] = {}
    for wait in waits:
        newest[fold(ref_of(wait.item))] = wait  # a later pair on the item replaces an earlier one
    order = list(dict.fromkeys(fold(ref_of(w.item)) for w in waits))
    return [newest[key].item for key in order if newest[key].holds]


def dig(value: Any, *keys: str) -> Any:
    """``value[k1][k2]...``, or None where a step isn't a dict holding the key"""
    for key in keys:
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    return value


Ref = tuple[str, str, int]


def ref_of(ref: ItemRef) -> Ref:
    """An item reference as the triage read spells one, (owner, name, number)"""
    owner, name = ref.repo.split("/")
    return owner, name, ref.number


def fold(ref: Ref) -> Ref:
    """GitHub owner and repo names ignore case: O/R#3 and o/r#3 are one issue"""
    return (ref[0].lower(), ref[1].lower(), ref[2])


def timestamp(text: str) -> dt.datetime:
    """A GitHub ISO 8601 time; tagger dates carry an offset, comment dates a "Z", which
    fromisoformat rejects before Python 3.11; one without a timezone or not ISO 8601 raises a
    ShipmillError (the triage read's own timestamp turns it into its exit 2)"""
    try:
        moment = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        raise ShipmillError(f"gh returned a time without a timezone or not ISO 8601: {text!r}")
    return moment


def login(author: dict[str, Any] | None) -> str:
    """An author's login as REST and --bot-login spell it: a Bot's with "[bot]", a deleted
    account's as ghost"""
    if not author:
        return GHOST
    name = str(author.get("login") or GHOST)
    if author.get("__typename") == "Bot" and not name.endswith("[bot]"):
        name += "[bot]"
    return name


def same_login(a: str, b: str) -> bool:
    return a.lower() == b.lower()  # GitHub logins ignore case


def by_agent(body: str) -> bool:
    """Whether a body carries the agent marker (spec 050): any line, stripped, is
    <!-- shipmill:agent --> or the marker with attributes after a space"""
    return any(AGENT_MARKER.fullmatch(line.strip()) for line in body.splitlines())


def trusted(author: str, association: str, bot_login: str | None) -> bool:
    """D-16: an OWNER, MEMBER, or COLLABORATOR, or the sessions' own bot; D-223: or a person with
    write access whose association reads NONE or CONTRIBUTOR to the token that read it"""
    if bot_login is not None and same_login(author, bot_login):
        return True
    return authors.trusted(association, author)


def first_line(body: str) -> str:
    """A body's first line, past the `item` pair that opens a filed item's body: the line a reader
    of a text spec 160 has not moved yet finds there"""
    if item_marks.read(body, item_marks.HOME) is not None:
        body = "\n".join(body.lstrip().split("\n", 2)[2:])
    return body.split("\n", 1)[0].strip()


def by_trusted(comment: dict[str, Any], bot_login: str | None) -> bool:
    """A comment by an OWNER, MEMBER, or COLLABORATOR, or by the --bot-login (D-16): the
    only authors whose hand-off or verified marker counts"""
    return trusted(login(comment.get("author")), str(comment.get("authorAssociation") or "NONE"), bot_login)


def triage_comments(comments: Sequence[dict[str, Any]], bot_login: str | None) -> list[tuple[int, dict[str, Any]]]:
    """An item's triage comments, oldest first, each with its index among ``comments``: those a
    verdict pair opens (spec 160), by a trusted author alone (D-16). Every rule that reads a
    verdict from comments' text reads it here, so anyone else's counts for nothing in all of them"""
    return [
        (i, c)
        for i, c in enumerate(comments)
        if counts_verdict(c["body"], login(c.get("author")), str(c.get("authorAssociation") or "NONE"), bot_login)
    ]


def counts_verdict(body: str, author: str, association: str, bot_login: str | None) -> bool:
    """Whether a comment is a triage comment that counts: a verdict pair opens it (spec 160) and a
    trusted author wrote it (D-16), ``author`` its login as login() spells it"""
    return verdict_marks.is_verdict(body) and trusted(author, association, bot_login)


def said_verdict(comments: Sequence[command_marks.Said], bot_login: str | None) -> str | None:
    """trusted_verdict over an item's comments as Said (counts_verdict, one read without its author
    ghost's with no association): the newest triage comment's body; None without one"""
    found = [c.body for c in comments if counts_verdict(c.body, *said_who(c), bot_login)]
    return found[-1] if found else None


def triage_remarks(remarks: Sequence[Remark], bot_login: str | None) -> list[tuple[int, Remark, verdict_marks.Verdict]]:
    """triage_comments over an item's remarks, reading no text: each with its index and its verdict"""
    return [
        (i, r, verdict)
        for i, r in enumerate(remarks)
        if (verdict := verdict_marks.of(r.opening)) is not None
        and trusted(r.author.login, r.author.association.value, bot_login)
    ]


def opening_kind(remark: Remark) -> str | None:
    """The kind of the marker whose pair opens a comment, which says what the comment is; None
    for a person's comment, a plain one, or one whose opening pair is malformed"""
    found = remark.opening
    return None if found is None else found.kind


def opens_as(remark: Remark, kind: str) -> bool:
    """Whether a comment's opening pair is a well-formed marker of kind"""
    return opening_kind(remark) == kind


def author_of(node: Mapping[str, Any]) -> Author:
    """Spec 158: who wrote a node, its login as login() spells it, its association, and whether
    GitHub gave it as a Bot; an association GitHub doesn't give is refused"""
    association = str(node.get("authorAssociation") or "NONE")
    author = node.get("author") or {}
    return author_named(login(author), association, author.get("__typename") == "Bot")


def author_named(login: str, association: str, bot: bool = False) -> Author:
    """Spec 158: an author from its login as login() spells it, its association as GitHub gives it,
    and whether GitHub gave it as a Bot; an association GitHub doesn't give is refused"""
    try:
        return Author(login, Association(association), bot)
    except ValueError as error:
        raise ShipmillError(f"an author association GitHub doesn't give: {association!r}") from error


def remark(comment: Mapping[str, Any], repo: tuple[str, str], app: str | None = None) -> Remark:
    """Spec 158, S-160-18: one comment as this read gives it: its native facts, whether it is
    shipmill's own and its markers, as the codec parses them, never its text. D-62: where the App
    is set (``app``, its login), a comment carrying the agent marker by anyone else is a person's,
    its pairs none, so a person who pastes the agent line counts for nothing as shipmill"""
    body = str(comment.get("body") or "")
    author = author_of(comment)
    at = timestamp(str(comment.get("createdAt"))).astimezone(UTC)
    marks, malformed = text_marks(body, author, at, repo, app)
    return Remark(
        author,
        at,
        own_text(body, author, app),  # #2915: the marker on a line of its own, by the App where set (D-62)
        comment_id(comment),
        edited_at(comment),
        marks,
        malformed,
        text_asks(body, author, app, marks),
    )


def text_asks(body: str, author: Author, app: str | None, marks: Sequence[Marker]) -> tuple[str, ...]:
    """S-160-18, S-171-46: a hash of each `Asked for:` line of a needs-decision question of
    shipmill's own, by a trusted author (D-16) or the App (``app``); none for any other text"""
    found = opening(marks)
    if found is None or found.kind != question_family.QUESTION_KIND:
        return ()
    if app is None and not authors.trusted(author.association.value, author.login, author.bot):
        return ()
    return answers.ask_hashes(body) if own_text(body, author, app) else ()


def own_text(body: str, author: Author, app: str | None) -> bool:
    """D-62: whether a text is shipmill's own: it carries the agent marker on a line of its own,
    and where the App is set (``app``, its login), the App wrote it"""
    return by_agent(body) and (app is None or author.login.lower() == app.lower())


def text_marks(
    body: str, author: Author, at: dt.datetime, repo: tuple[str, str], app: str | None = None
) -> tuple[tuple[Marker, ...], tuple[Malformed, ...]]:
    """Spec 160 part 3: a text's markers and malformed lines, as the codec parses them (S-160-6:
    a text without the agent marker holds none; D-62: where the App is set, ``app``, a text by
    anyone else holds none either)"""
    found = parse(body, author, at, "/".join(repo), app=app)
    return (
        tuple(m for m in found if isinstance(m, Marker)),
        tuple(m for m in found if isinstance(m, Malformed)),
    )


def comment_id(node: Mapping[str, Any]) -> int | None:
    """A comment's databaseId; None where the read didn't ask for it"""
    found = node.get("databaseId")
    if found is None:
        return None
    if type(found) is not int or found < 1:
        raise ShipmillError(f"a comment's databaseId is a whole number from 1, got {found!r}")
    return found


def refused_id(node: Mapping[str, Any]) -> bool:
    """#3108: whether a comment's databaseId is one the model refuses (comment_id)"""
    try:
        comment_id(node)
    except ShipmillError:
        return True
    return False


def without_refused_ids(node: dict[str, Any]) -> dict[str, Any]:
    """#3108: a closed issue or a merged pull request with each refused databaseId of its comments
    left out, as one the read didn't ask for: no reading binds to such a comment, so a person's
    after a decision still holds the item as an unread one (unread_after_decided)"""
    comments = node.get("comments")
    if not isinstance(comments, dict) or not any(refused_id(c) for c in comments["nodes"]):
        return node
    nodes = [{**c, "databaseId": None} if refused_id(c) else c for c in comments["nodes"]]
    return {**node, "comments": {**comments, "nodes": nodes}}


def edited_at(node: Mapping[str, Any]) -> dt.datetime | None:
    """A text's lastEditedAt in UTC; None when never edited or not read"""
    found = node.get("lastEditedAt")
    return None if not found else timestamp(str(found)).astimezone(UTC)


def labels_assignee_note(labels: Labels) -> str:
    """no_assignee_note over an item's labels (#2922)"""
    if HUMAN_LABEL in labels:
        return "labelled human, no assignee"
    shown = " ".join(label.key for label in labels.prefixed(ROLE_PREFIX))
    return f"labelled {shown}, no assignee"


@dataclass(frozen=True)
class Parent:
    """#2922: what the triage read gives of an issue's sub-issue parent beside its reference: its
    state, when it closed, and its milestone's title, the parent's own facts, which the person
    readings take as context (parent_read), as holds_facts takes its relations' states"""

    state: str | None
    closed_at: str | None
    milestone: str | None


@dataclass(frozen=True)
class Person:
    """#2922: what classify_open reads of a person's item (spec 017, spec 036) and of a build
    issue's milestone (spec 022): its roles (item_roles), its assignees (a person's item's), NO_ASSIGNEE's note, the
    OFF_MILESTONE note (off_milestone), STALE_HANDOFF's for a closed parent (stale_handoff), and
    its comments' trusted hand-offs (each with its index and time), done reports (index and
    author, done_report) and counted still-waits comments' times (still_waits). person_text reads
    them from an issue's text, person_facts from its facts; tests/test_s158_triage_person.py
    holds the two equal"""

    roles: tuple[str, ...]
    people: tuple[str, ...]
    unassigned: str
    missed: str | None
    stale: str | None
    handoffs: tuple[tuple[int, dt.datetime], ...]
    done: tuple[tuple[int, str], ...]
    still: tuple[dt.datetime, ...]

    def waits_after(self, since: dt.datetime) -> bool:
        """still_waits: a counted still-waits comment created after ``since``"""
        return any(at > since for at in self.still)


def person_facts(facts: ItemFacts, bot_login: str | None, parent: Parent | None) -> Person:
    """#2922, S-158-6: Person from an issue's facts, reading no text; ``parent``, its parent's
    state, close and milestone as the read gave them (parent_read), is None exactly when the
    facts name no parent"""
    if (parent is None) != (facts.parent is None):
        given = "none" if parent is None else f"a parent ({parent.state or 'no state'})"
        named = "none" if facts.parent is None else str(facts.parent)
        raise ShipmillError(
            f"{facts.ref}: its parent's read and its facts' parent disagree: "
            f"the read gives {given}, the facts name {named}"
        )
    roles = label_roles(facts.labels)
    people = facts.assignees if roles else ()
    still = tuple(
        r.at
        for r in facts.comments
        if opens_as(r, thread_marks.STILL_WAITS) and trusted(r.author.login, r.author.association.value, bot_login)
    )
    missed = stale = None
    if facts.parent is not None and parent is not None:
        if facts.parent.repo.lower() == facts.ref.repo.lower() and parent.milestone not in (None, facts.milestone):
            where = f"milestone {facts.milestone}" if facts.milestone is not None else "no milestone"
            missed = f"parent #{facts.parent.number} is in milestone {parent.milestone}, this is in {where}"
        closed = parent.closed_at
        waits = closed is not None and any(at > timestamp(closed) for at in still)
        if parent.state == "CLOSED" and roles and not waits:
            stale = f"parent {facts.parent} closed"

    def counts(r: Remark) -> bool:
        return trusted(r.author.login, r.author.association.value, bot_login)

    read = readings.remark_readings(facts.comments, bot_login)

    def done(r: Remark) -> str | None:
        """done_report over a remark: the login of who reported it done, by its reading's done=yes or
        the App's relayed `done` pair (#3876); None for no done report"""
        relayed = thread_marks.done_of(r.opening)
        if relayed is not None:
            return relayed if relays_done(r.author, bot_login) else None
        said = r.id is not None and readings.says(read.get(r.id), "done")
        return r.author.login if said and (any(same_login(r.author.login, p) for p in people) or counts(r)) else None

    return Person(
        tuple(roles),
        people,
        labels_assignee_note(facts.labels) if roles else "",
        missed,
        stale,
        tuple((i, r.at) for i, r in enumerate(facts.comments) if opens_as(r, thread_marks.HANDOFF) and counts(r)),
        tuple((i, by) for i, r in enumerate(facts.comments) if (by := done(r)) is not None),
        still,
    )


def extracted(
    ref: ItemRef, body: str, author: Author, at: dt.datetime, app: str | None
) -> tuple[bool, tuple[Marker, ...], tuple[Malformed, ...], tuple[str, ...]]:
    """A text as every read keeps it: whether it is shipmill's own, its markers and malformed lines, and the
    asks its question names, app the App's login where one is set"""
    owner, name = ref.repo.split("/")
    marks, malformed = text_marks(body, author, at, (owner, name), app)
    return own_text(body, author, app), marks, malformed, text_asks(body, author, app, marks)
