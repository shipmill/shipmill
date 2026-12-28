"""Spec 160 part 3, its first pull request: each body and comment as the item cache keeps it, its
native facts in the `texts` table and its markers in the `marks` table, typed on read through
`model.MARKS`, and `items show` naming a marker a newer shipmill wrote"""

import datetime as dt
import json
import sqlite3
from pathlib import Path

from shipmill.domain import reference
from shipmill.domain.author import Association, Author
from shipmill.domain.items.source import Known
from shipmill.domain.marks import codec
from shipmill.domain.marks.codec import Marker
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts
from shipmill.ops import item_answer
from shipmill.store.codec import TABLES, encode
from shipmill.store.files import NAME

from . import test_s158_item_cache as cached
from . import test_s158_triage_rules as rules
from .cache_shape import fingerprint
from .test_s158_triage_facts import round_trip

REPO = ("acme", "widget")
T0 = dt.datetime(2026, 12, 15, 9, 0, tzinfo=dt.UTC)
APP = {"__typename": "Bot", "login": "shipmill-acme"}
OWNER = {"__typename": "User", "login": "roman"}


def pair(kind: str, **values: object) -> str:
    """A marker and its visible line, as the codec writes them"""
    return "\n".join(codec.render(Marker.of(kind, "acme/widget", **values)))


AGENT = pair("agent")


def node() -> dict[str, object]:
    """An open issue whose body is shipmill's (an `item` marker and a legacy line) and whose
    comments are a person's and shipmill's own, one with a marker of a kind and one with a key
    this registry doesn't know"""
    said = "\n".join(
        (
            "Triage: **implement**.",
            pair("verdict", word="implement", serves=["G-2"]),
            "A newer marker.",
            "<!-- shipmill:future-kind size=3 note=a%20b -->",
            "Waits on #12.",
            "<!-- shipmill:waits-on item=#12 since=2026-12-01 -->",
            AGENT,
        )
    )
    return {
        "number": 7,
        "title": "Plans page",
        "body": "\n".join(
            ("Builds it.", pair("item", builds="docs/specs/160-marker-grammar.md"), "<!-- shipmill:status -->", AGENT)
        ),
        "createdAt": "2026-12-01T09:00:00Z",
        "lastEditedAt": "2026-12-01T09:30:00Z",
        "updatedAt": "2026-12-03T10:00:00Z",
        "author": APP,
        "authorAssociation": "NONE",
        "labels": {"nodes": []},
        "assignees": {"nodes": []},
        "milestone": None,
        "comments": {
            "nodes": [
                {
                    "databaseId": 3141592653,
                    "body": "waits on #12 <!-- shipmill:waits-on item=#12 -->",
                    "createdAt": "2026-12-02T10:00:00Z",
                    "lastEditedAt": None,
                    "author": OWNER,
                    "authorAssociation": "OWNER",
                },
                {
                    "databaseId": 3141592700,
                    "body": said,
                    "createdAt": "2026-12-03T10:00:00Z",
                    "lastEditedAt": "2026-12-03T10:05:00Z",
                    "author": APP,
                    "authorAssociation": "NONE",
                },
            ]
        },
        "timelineItems": {"nodes": []},
        "blockedBy": {"nodes": []},
        "subIssues": {"nodes": []},
        "parent": None,
    }


def tables(folder: Path) -> dict[str, list[str]]:
    db = sqlite3.connect(folder / NAME)
    names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    found = {n: [c[1] for c in db.execute(f"PRAGMA table_info({n})")] for n in names}
    db.close()
    return found


def test_s160_19_a_texts_markers_are_their_facts_and_rows(tmp_path: Path) -> None:
    facts = item_facts.issue_facts(node(), REPO)
    person, own = facts.comments
    assert (person.id, person.agent, person.marks, person.malformed) == (3141592653, False, (), ())
    assert own.id == 3141592700 and own.edited == dt.datetime(2026, 12, 3, 10, 5, tzinfo=dt.UTC)
    assert [m.kind for m in own.marks] == ["verdict", "future-kind", "waits-on", "agent"]
    assert own.marks[0].values["serves"] == (reference.GoalRef.parse("G-2"),)
    body = facts.body
    assert body is not None and body.own and body.of == codec.CommentRef(None)
    assert [m.kind for m in body.marks] == ["item", "agent"]
    assert [(bad.line, bad.why) for bad in body.malformed] == [(4, "no visible line above the marker")]
    encoded = encode(facts, T0)
    assert [t[1:3] for t in encoded.texts] == [(0, "body"), (1, "3141592653"), (2, "3141592700")]
    kinds = [(m[1], m[2], m[3]) for m in encoded.marks]
    assert kinds == [
        (0, 3, "item"),
        (0, 6, "agent"),
        (0, 4, "malformed"),
        (2, 3, "verdict"),
        (2, 5, "future-kind"),
        (2, 7, "waits-on"),
        (2, 9, "agent"),
    ]
    stored = json.dumps([encoded.row, encoded.texts, encoded.marks])
    for text in ("Builds it", "Triage:", "A newer marker", "waits on #12 <!--"):
        assert text not in stored  # the cache still holds no text (D-197)
    assert cached.decoded(encoded) == Known(facts, T0)
    folder = tmp_path / "shipmill"
    assert round_trip(folder, facts) == facts
    columns = tables(folder)
    assert columns["texts"] == [
        "item",
        "seq",
        "text",
        "login",
        "association",
        "bot",
        "at",
        "edited",
        "shipmill",
        "asks",
    ]
    assert columns["marks"] == ["item", "seq", "line", "kind", "keys", "author", "at", "head"]


def test_s160_19_the_s149_3_fixture_and_a_fixture_repos_open_items_round_trip(tmp_path: Path) -> None:
    now = dt.datetime.now(dt.UTC)
    reads = {"S-149-3": rules.s149_3()}
    reads |= {name: rules.held_facts(g, now, None) for name, g in rules.GROUPS.items()}
    reads["markers"] = [item_facts.issue_facts(node(), REPO)]
    for i, (name, read) in enumerate(reads.items()):
        assert [round_trip(tmp_path / str(i), f) for f in read] == read, name
        assert all(cached.decoded(encode(f, T0)) == Known(f, T0) for f in read), name


def test_s160_20_a_kind_the_writers_registry_lacked_decodes_in_one_that_has_it() -> None:
    facts = item_facts.issue_facts(node(), REPO)
    encoded = encode(facts, T0)
    future = next(m for m in encoded.marks if m[3] == "future-kind")
    assert json.loads(str(future[4])) == {"size": "3", "note": "a%20b"}  # as its line spelled them
    # the row a reader whose registry lacked `waits-on` wrote: its keys as the line spelled them
    older = [
        (*m[:3], "waits-on", json.dumps({"item": "#12", "since": "2026-12-01"}), *m[5:]) if m is future else m
        for m in encoded.marks
    ]
    known = cached.decoded(encode(facts, T0).__class__(encoded.row, encoded.links, encoded.texts, older))
    mark = known.facts.comments[1].marks[1]
    assert (mark.kind, dict(mark.values), mark.unknown) == (
        "waits-on",
        {"item": ItemRef("acme/widget", 12)},
        ("since",),
    )
    unknown = facts.comments[1].marks[1]
    assert not unknown.known and unknown.raw == {"size": "3", "note": "a%20b"}
    assert codec.spelled(unknown) == {"size": "3", "note": "a%20b"}


def test_s160_20_the_cache_schema_reads_no_kind_of_the_registry() -> None:
    """A kind added to model.MARKS changes no column and no fingerprint line: the schema test
    pins the records' fields, and a marker's kinds and keys are values in its rows"""
    shape = fingerprint()
    assert "Marker.raw: collections.abc.Mapping[str, str]" in shape
    assert not any("MarkKind" in line or "MARKS" in line for line in shape)
    assert all("MARKS" not in statement for statement in TABLES)


def test_s160_2_items_show_names_a_marker_a_newer_shipmill_wrote() -> None:
    facts = item_facts.issue_facts(node(), REPO)
    assert item_answer.unknown(facts) == (
        "comment 3141592700 line 5: unknown marker kind future-kind",
        "comment 3141592700 line 7: Waits on #12. (unknown keys: since)",
    )


def test_s160_2_an_unknown_kind_is_no_malformed_line_and_a_persons_comment_holds_none() -> None:
    app = Author("shipmill-acme[bot]", Association.NONE, bot=True)
    owner = Author("roman", Association.OWNER)
    text = "Hi\n<!-- shipmill:future-kind -->\n" + AGENT
    found = codec.parse(text, app, T0, "acme/widget", app=app.login)
    assert [(type(m).__name__, getattr(m, "known", None)) for m in found] == [("Marker", False), ("Marker", True)]
    assert codec.parse(text, owner, T0, "acme/widget", app=app.login) == ()
