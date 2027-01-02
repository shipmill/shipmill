"""#3430: forge reads an item's node into typed forms, and domain's rules read those alone. `link`'s
item read (`relation.Relations.item`) judges an item's own body, its `item depends=` pair, what it
depends on and its waits-on comments from its facts (`item_text.facts_waits`, `facts_own_waits`),
and the pool review reads its record's decision notes from typed comments
(`triage_text.comment_notes`). Each reads exactly what the node forms read before (`app_texts`,
`own_waits`, `issue_waits`, `decision_notes`): the same trust of a waits-on comment (D-16, D-62,
D-223, D-245) and of a decision note, so `link`'s and `chains`' output and the pool review's
declines don't change (D-184)"""

import itertools
from dataclasses import dataclass, field
from typing import Any, cast

import pytest

from shipmill.domain.items import item_marks, item_text, readings
from shipmill.domain.items.pool_item import PoolComment
from shipmill.domain.items.pool_record import decline_of
from shipmill.domain.items.relations import Linkable, OwnWait
from shipmill.domain.items.triage_text import comment_notes, decision_notes
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts, pool_reads
from shipmill.forge.pool_reads import Meter, author, comment_node
from shipmill.forge.relation import Reach, Relations
from shipmill.forge.writer import Writer

from . import items, threads
from .pool_world import BOT as POOL_BOT
from .pool_world import REPO as POOL_REPO
from .pool_world import Hub, dup_forge, dup_id, run_review

REPO = "o/r"
PAIR = ("o", "r")
BOT = "shipmill-o[bot]"
REF = ItemRef(REPO, 7)


# -- link's item read ------------------------------------------------------------------------------


def comment(ident: int, body: str, *, by: str, bot: bool, association: str = "NONE") -> dict[str, Any]:
    return {
        "databaseId": ident,
        "body": body,
        "createdAt": f"2026-01-02T00:00:{ident % 60:02d}Z",
        "lastEditedAt": None,
        "author": {"__typename": "Bot" if bot else "User", "login": by},
        "authorAssociation": association,
    }


def wait(ident: int, item: str, *, by: str, bot: bool, association: str = "NONE", turn: bool = False) -> dict[str, Any]:
    """A signed waits-on comment on the item by ``by``"""
    text = threads.waits_on(item, None if turn else "it needs it", turn=turn, repo=REPO)
    return comment(ident, text, by=by, bot=bot, association=association)


SIGNED = "<!-- shipmill:agent -->"
ATTRIBUTED = "<!-- shipmill:agent via=x -->"  # by_agent reads it as the marker, the codec doesn't sign it


def attributed(ident: int, item: str) -> dict[str, Any]:
    """The App's waits-on pair under an agent marker that carries attributes"""
    text = threads.waits_on(item, "it needs it", repo=REPO).replace(SIGNED, ATTRIBUTED)
    return comment(ident, text, by="shipmill-o", bot=True)


COMMENTS = {
    "the App's wait": wait(101, "o/r#12", by="shipmill-o", bot=True),
    "the App's turn": wait(102, "o/r#12", by="shipmill-o", bot=True, turn=True),
    "an owner's wait": wait(103, "x/y#4", by="amy", bot=False, association="OWNER"),
    "an outsider's wait": wait(104, "o/r#15", by="eve", bot=False),
    "another Bot's wait": wait(105, "o/r#13", by="other", bot=True),
    "the App's attributed marker": attributed(106, "o/r#17"),
    "a person's plain comment": comment(107, "+1", by="bob", bot=False),
}
BODIES = {
    "a person's": ("Needs the parser.", "amy", False, "OWNER"),
    "a person's pasted pair": (items.body("Copied.", depends=("#20",)), "amy", False, "OWNER"),
    "the App's pair": (items.body("Builds it.", depends=("#21", "x/y#3", "#7")), "shipmill-o", True, "NONE"),
    "the App's attributed body": (
        items.body("Builds it.", depends=("#22",)).replace(SIGNED, ATTRIBUTED),
        "shipmill-o",
        True,
        "NONE",
    ),
}
LOGINS = (None, BOT, "max", item_text.ANY_APP)  # no login, the App's, a person's own account, an unknown App's
KINDS = ("Issue", "PullRequest")


def node(kind: str, body: str, by: str, bot: bool, association: str, comments: list[dict[str, Any]]) -> dict[str, Any]:
    """An item as `link`'s ITEM query gives it"""
    found: dict[str, Any] = {
        "__typename": kind,
        "id": "I_7",
        "state": "OPEN",
        "number": 7,
        "body": body,
        "createdAt": "2026-01-01T00:00:00Z",
        "lastEditedAt": None,
        "author": {"__typename": "Bot" if bot else "User", "login": by},
        "authorAssociation": association,
        "comments": {"nodes": comments},
    }
    return found | ({"labels": {"nodes": []}} if kind == "Issue" else {})


@dataclass
class Reads:
    """A writer whose every read answers the item; ``app`` whether the App writes here"""

    answer: dict[str, Any]
    repo: str = REPO
    app: bool = False
    asked: list[str] = field(default_factory=list)

    def host_graphql(self, query: str, variables: Any) -> dict[str, Any]:
        self.asked.append(query)
        return self.answer


def linkable(read: dict[str, Any], login: str | None) -> Linkable:
    answer = {"data": {"repository": {"nameWithOwner": REPO, "isPrivate": False, "issueOrPullRequest": read}}}
    return Relations(Reach(cast(Writer, Reads(answer))), login).item(REF)


def node_form(read: dict[str, Any], login: str | None) -> tuple[bool, tuple[ItemRef, ...], tuple[ItemRef, ...], Any]:
    """What `link`'s item read judged from the node before #3430: own, pair, depends and waits"""
    body = str(read["body"] or "")
    texts, kept = item_text.app_texts(read, login)
    own = readings.own_body(texts, kept)
    if read["__typename"] == "PullRequest":
        waits = item_text.own_waits(texts, PAIR, kept)
        depends = tuple(ItemRef(f"{o}/{n}", k) for o, n, k in item_facts.pull_depends(texts, PAIR, kept))
        pair: tuple[ItemRef, ...] = ()
    else:
        waits = item_text.issue_waits(read, PAIR, login)
        pair = item_marks.depends(body, REPO) if own else ()
        depends = tuple(dict.fromkeys((*pair, *item_text.held_items([w for _, w in waits]))))
    found = tuple(OwnWait(w.item, int(said["databaseId"]), w.holds) for said, w in waits)
    return own, pair, depends, found


def cases() -> list[tuple[str, str, str, tuple[str, ...], str | None]]:
    found = []
    for kind, body, login in itertools.product(KINDS, BODIES, LOGINS):
        for size in (1, 2):
            for names in itertools.combinations(COMMENTS, size):
                found.append((f"{kind}, {body} body, {', '.join(names)}, {login}", kind, body, names, login))
    return found


@pytest.mark.parametrize(("case", "kind", "body", "names", "login"), cases(), ids=[c[0] for c in cases()])
def test_3430_link_reads_an_item_from_its_facts_as_it_read_its_node(
    case: str, kind: str, body: str, names: tuple[str, ...], login: str | None
) -> None:
    text, by, bot, association = BODIES[body]
    read = node(kind, text, by, bot, association, [COMMENTS[n] for n in names])
    own, pair, depends, waits = node_form(read, login)
    found = linkable(read, login)
    assert (found.own, found.pair, found.depends, found.waits) == (own, pair, depends, waits), case


def test_3430_a_persons_issue_is_held_by_the_apps_waits_on_comment_alone() -> None:
    """A person's issue: the App's waits-on comment holds it, with that comment's id for unlink; an
    outsider's pasted pair holds nothing (D-16)"""
    comments = [COMMENTS["the App's wait"], COMMENTS["an outsider's wait"]]
    found = linkable(node("Issue", "Needs the parser.", "amy", False, "OWNER", comments), BOT)
    assert not found.own and found.pair == ()
    assert found.depends == (ItemRef(REPO, 12),)
    assert found.waits == (OwnWait(ItemRef(REPO, 12), 101, True),)


def test_3430_shipmills_own_issue_depends_on_its_pair_and_its_waits() -> None:
    """Shipmill's own issue: its `item depends=` pair as written and its waits (D-203, D-245); with the
    App's login, an owner's signed waits-on comment is a person's text and records nothing (D-62)"""
    text, by, bot, association = BODIES["the App's pair"]
    comments = [COMMENTS["an owner's wait"], COMMENTS["the App's wait"]]
    found = linkable(node("Issue", text, by, bot, association, comments), BOT)
    assert found.own and found.pair == (ItemRef(REPO, 21), ItemRef("x/y", 3), REF)
    assert found.depends == (ItemRef(REPO, 21), ItemRef("x/y", 3), REF, ItemRef(REPO, 12))
    assert found.waits == (OwnWait(ItemRef(REPO, 12), 101, True),)


def test_3430_a_pull_requests_newest_own_wait_is_its_depends_record() -> None:
    """A pull request: each waits-on comment of shipmill's own is a wait, whoever wrote it, and the
    newest one that holds is what it depends on; a newer turn holds nothing"""
    comments = [COMMENTS["the App's wait"], COMMENTS["the App's turn"]]
    found = linkable(node("PullRequest", "Fixes it.", "amy", False, "OWNER", comments), BOT)
    assert found.depends == ()
    assert found.waits == (OwnWait(ItemRef(REPO, 12), 101, True), OwnWait(ItemRef(REPO, 12), 102, False))
    found = linkable(node("PullRequest", "Fixes it.", "amy", False, "OWNER", comments[:1]), BOT)
    assert found.depends == (ItemRef(REPO, 12),)


# -- the pool review's decision notes --------------------------------------------------------------


def note(ident: int, choice: str, until: str | None, *, by: str, bot: bool, association: str) -> dict[str, Any]:
    keys = {"by": "romamo", "choice": choice} | ({} if until is None else {"until": until})
    body = marked(f"{question_family.pair(question_family.NOTE_KIND, **keys)}\n\nRecorded by Claude Code.")
    return comment(ident, body, by=by, bot=bot, association=association)


NOTES = {
    "the App's": note(201, f"decline {dup_id()}: they differ", None, by="app", bot=True, association="NONE"),
    "an owner's": note(202, f"decline {dup_id()}: they differ", None, by="amy", bot=False, association="OWNER"),
    "a member's edited by an outsider": note(
        203, f"decline {dup_id()}: they differ", None, by="ben", bot=False, association="MEMBER"
    )
    | {"editor": {"login": "mallory", "__typename": "User"}},
    "an outsider's": note(204, f"decline {dup_id()}: they differ", None, by="eve", bot=False, association="NONE"),
    "an outsider's unsigned": comment(205, f"decline {dup_id()}: they differ", by="eve", bot=False),
    "a contributor's": note(
        206, f"decline {dup_id()}: they differ", None, by="cat", bot=False, association="CONTRIBUTOR"
    ),
}


def old_declines(comments: list[dict[str, Any]], bot: str) -> dict[Any, Any]:
    """The declines the record read before #3430, through comment nodes and decision_notes"""
    nodes = [
        comment_node(
            PoolComment(
                author(c.get("author")),
                str(c.get("authorAssociation") or "NONE"),
                str(c.get("body") or ""),
                str(c.get("createdAt")),
            )
        )
        for c in comments
    ]
    found: dict[Any, Any] = {}
    for each in decision_notes({"comments": {"nodes": nodes}}, bot):
        declined = decline_of(each["choice"], each["until"])
        if declined is not None:
            found[declined[0]] = declined[1]
    return found


@pytest.mark.parametrize("name", list(NOTES))
def test_3430_the_records_declines_read_as_the_node_form_read_them(name: str) -> None:
    forge = dup_forge()
    run_review(forge, Hub(forge))
    forge.record_comments.append(NOTES[name])
    record = pool_reads.read_record(POOL_REPO, Meter(forge.graphql))
    assert record.declines == old_declines(forge.record_comments, POOL_BOT)


@pytest.mark.parametrize(
    ("name", "counts"),
    [("the App's", True), ("an owner's", True), ("an outsider's", False), ("an outsider's unsigned", False)],
)
def test_3430_a_trusted_persons_decline_counts_and_an_outsiders_does_not(name: str, counts: bool) -> None:
    """D-16, D-184: an outsider's decision note declines nothing"""
    forge = dup_forge()
    run_review(forge, Hub(forge))
    forge.record_comments.append(NOTES[name])
    declines = pool_reads.read_record(POOL_REPO, Meter(forge.graphql)).declines
    assert (dup_id() in {d.value for d in declines}) is counts


def test_3430_comment_notes_is_decision_notes_over_typed_comments() -> None:
    """The typed form reads each comment's note and trust as the node form does"""
    comments = [
        PoolComment(author(c["author"]), c["authorAssociation"], c["body"], c["createdAt"]) for c in NOTES.values()
    ]
    nodes = [comment_node(c) for c in comments]
    for bot in (POOL_BOT, None, "amy"):
        typed = [(n.by, n.choice, n.until) for n in comment_notes(comments, bot)]
        node_notes = decision_notes({"comments": {"nodes": nodes}}, bot)
        assert typed == [(n["by"], n["choice"], n["until"]) for n in node_notes], bot
