"""Spec 161, D-201: the answers, the output model (`views.py`) and the generic renderer
(`present.py`), and the read path's `list_age` (S-161-15)"""

import ast
import dataclasses
import datetime as dt
import json
from pathlib import Path

import pytest

from shipmill import present, views
from shipmill.item_cache import Cache
from shipmill.model import (
    CacheAge,
    Holder,
    ItemAnswer,
    ItemRef,
    Kind,
    ListingAnswer,
    ListingView,
    SummaryAnswer,
    Unread,
    Walk,
)

from .test_s158_item_cache import DAY, LOCAL, MINUTE, REPO, T0, Clock, Forge, issue, ref

SRC = Path(__file__).resolve().parents[1] / "src" / "shipmill"
ANSWERS = (ItemAnswer, ListingAnswer, SummaryAnswer)
# S-161 section 2: every key `status --item --json` printed for an open item under schema 2 before
# spec 161 (Explanation.record, its links, Item.placing less WALK_DROPS, the listing's keys,
# checkout, walk_error, zone, start)
SCHEMA_2 = (
    "schema", "repo", "number", "kind", "url", "bucket", "conditions", "step", "blocks", "blocks_error",
    "closes", "warnings", "pulls", "blocks_unread", "holder", "accept", "step_kind", "waits_on", "parent",
    "answer_by", "walk", "reason", "until", "session", "verdict", "verdict_error", "own", "chain", "root",
    "clears", "checkout", "walk_error", "zone", "start",
)  # fmt: skip
ADDED = ("ref", "title", "open", "state", "needs", "due", "tier", "unread", "unknown", "facts", "compare", "cache")


def item(number: int = 7, **fields: object) -> ItemAnswer:
    at = ItemRef(REPO, number)
    found: dict[str, object] = {
        "ref": at,
        "repo": REPO,
        "number": number,
        "kind": Kind.ISSUE,
        "title": f"issue {number}",
        "open": True,
        "bucket": "waiting",
        "state": "WITH_PERSON",
        "holder": Holder.PEOPLE,
        "needs": "the reporter answers",
        "due": T0 + DAY,
        "url": f"https://github.com/{REPO}/issues/{number}",
        "own": Holder.PEOPLE,
        "root": f"#{number}",
        "clears": "the reporter answers",
        "waits_on": (ItemRef(REPO, 3),),
        "walk": Walk.WAITING,
        "unread": (Unread(ItemRef("acme/lib", 4), "HTTP 502"),),
        "cache": CacheAge(T0, None, T0 - MINUTE, False),
    }
    return ItemAnswer(**(found | fields))  # type: ignore[arg-type]


# -- the answers (section 1) ------------------------------------------------------------------------


def test_s161_19_an_item_answer_carries_every_schema_2_key_and_the_added_ones() -> None:
    named = views.fields_of(ItemAnswer)
    assert set(SCHEMA_2) <= set(named)
    assert set(named) == set(SCHEMA_2) | set(ADDED)
    assert item().schema == 2


def test_s161_19_json_of_is_every_field_named_as_the_answer_names_it_none_added() -> None:
    for answer in (
        item(),
        ListingAnswer(REPO, ListingView.HOLDER, (item(7), item(8)), "/srv/w", None, CacheAge(None, None, T0, True)),
        SummaryAnswer(REPO, {"tick": None}, {"issues": 2, "pulls": 1}, {"agent": []}, "2 issues\n"),
    ):
        found = present.json_of(answer)
        assert list(found) == list(views.fields_of(type(answer)))
        assert json.loads(json.dumps(found)) == found  # plain JSON throughout
    record = present.json_of(item())
    assert record["schema"] == 2 and record["ref"] == f"{REPO}#7" and record["repo"] == REPO
    assert record["kind"] == "issue" and record["holder"] == "people" and record["walk"] == "waiting"
    assert record["waits_on"] == [f"{REPO}#3"] and record["due"] == (T0 + DAY).isoformat()
    assert record["unread"] == [{"ref": "acme/lib#4", "why": "HTTP 502"}]
    assert record["cache"] == {
        "read_at": T0.isoformat(),
        "walked_at": None,
        "listed_at": (T0 - MINUTE).isoformat(),
        "fresh": False,
        "read_only": None,
    }
    assert record["start"] == {"candidate": False} and record["compare"] is None


def test_s161_19_an_answer_refuses_what_no_reading_gives() -> None:
    with pytest.raises(ValueError, match="repo and number"):
        item(number=7, repo="acme/lib")
    with pytest.raises(ValueError, match="closed item"):
        item(open=False)
    with pytest.raises(ValueError, match="only a pull request"):
        item(verdict={"verdict": "MERGE"})
    with pytest.raises(ValueError, match="once"):
        ListingAnswer(REPO, ListingView.TIER, (item(7), item(7)))
    with pytest.raises(ValueError, match="owner/name"):
        SummaryAnswer("widget", {}, {}, {}, "")


# -- the output model (section 2) -------------------------------------------------------------------


def test_s161_20_every_views_text_names_fields_of_its_answer_type() -> None:
    declared = [v for v in vars(views).values() if isinstance(v, views.View)]
    assert set(declared) == set(views.VIEWS)
    for view in views.VIEWS:
        assert view.answer in ANSWERS
        assert set(view.text) <= set(views.fields_of(view.answer))
    assert {v.answer for v in views.VIEWS} == set(ANSWERS)
    with pytest.raises(ValueError, match="no field nope"):
        views.View(ItemAnswer, text=("ref", "nope"))
    with pytest.raises(ValueError, match="groups by"):
        views.View(ListingAnswer, text=("repo",), items="items", each=views.ITEM, group="nope")


# lists of an answer's fields outside views.py that part 3 (#3048) deletes with the old paths
RETIRING = {("cli.py", "WALK_KEYS"), ("cli.py", "PLACING_KEYS"), ("items_show.py", "COMPARED")}


def field_lists(tree: ast.AST) -> list[tuple[str, set[str]]]:
    """Each module-level tuple or list of three or more string constants, by the name bound to it"""
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)) or not isinstance(node.value, (ast.Tuple, ast.List)):
            continue
        texts = [e.value for e in node.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        if len(texts) < 3 or len(texts) != len(node.value.elts):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if isinstance(target, ast.Name):
                found.append((target.id, set(texts)))
    return found


def test_s161_20_no_module_but_views_declares_a_list_of_an_answers_fields() -> None:
    answers = [set(views.fields_of(a)) for a in ANSWERS]
    found = set()
    for path in sorted(SRC.rglob("*.py")):
        if path.name == "views.py":
            continue
        for name, texts in field_lists(ast.parse(path.read_text(encoding="utf-8"))):
            if any(texts <= named for named in answers):
                found.add((path.name, name))
    assert found == RETIRING  # each retiring list still there until part 3 deletes it, and no other


# -- the renderer (section 2) -----------------------------------------------------------------------


def test_s161_21_item_text_is_one_labelled_line_per_view_field_in_order() -> None:
    assert views.ITEM.text == ("ref", "kind", "title", "state", "holder", "needs", "due")
    answer = item()
    assert present.text_of(answer, views.ITEM) == (
        f"ref: {REPO}#7\n"
        "kind: issue\n"
        "title: issue 7\n"
        "state: WITH_PERSON\n"
        "holder: people\n"
        "needs: the reporter answers\n"
        f"due: {(T0 + DAY).isoformat()}\n"
    )
    labels = [line.split(": ", 1)[0] for line in present.text_of(answer, views.ITEM, verbose=True).splitlines()]
    assert labels == list(views.fields_of(ItemAnswer))


def test_s161_21_each_line_holds_its_fields_json_value_alone() -> None:
    answer = item(due=None, waits_on=(ItemRef(REPO, 3), ItemRef(REPO, 5)))
    record = present.json_of(answer)
    for line in present.text_of(answer, views.ITEM, verbose=True).splitlines():
        name, said = line.split(": ", 1)
        assert said == present.shown(record[name])
    assert present.shown(None) == "none" and present.shown([]) == "none"
    assert present.shown([f"{REPO}#3", f"{REPO}#5"]) == f"{REPO}#3, {REPO}#5"


def test_s161_21_a_listing_prints_its_items_by_item_grouped_under_their_holder() -> None:
    listing = ListingAnswer(
        REPO, ListingView.HOLDER, (item(7), item(8, holder=Holder.AGENT, own=Holder.AGENT), item(9))
    )
    said = present.text_of(listing, views.LISTING).splitlines()
    assert said[:2] == [f"repo: {REPO}", "view: holder"]
    assert said[2] == "holder: people" and said[3] == f"  - ref: {REPO}#7" and said[4] == "    kind: issue"
    groups = [line for line in said if line.startswith("holder: ")]
    assert groups == ["holder: people", "holder: agent"]  # each holder once, in the listing's order
    assert [line for line in said if line.lstrip().startswith("- ref: ")] == [
        f"  - ref: {REPO}#7",
        f"  - ref: {REPO}#9",
        f"  - ref: {REPO}#8",
    ]
    with pytest.raises(TypeError, match="can't print"):
        present.text_of(item(), views.LISTING)


def test_s161_21_a_summary_prints_by_its_view() -> None:
    summary = SummaryAnswer(REPO, {"tick": None}, {"issues": 2, "pulls": 1}, {"agent": []}, "2 issues\n")
    assert present.text_of(summary, views.SUMMARY).splitlines() == [
        f"repo: {REPO}",
        'totals: {"issues": 2, "pulls": 1}',
        'gate: {"tick": null}',
        'split: {"agent": []}',
    ]


def test_s161_22_json_off_a_terminal_text_on_one_and_the_flags_force_their_format() -> None:
    assert present.chosen(as_json=False, as_text=False, tty=False) is present.Format.JSON
    assert present.chosen(as_json=False, as_text=False, tty=True) is present.Format.TEXT
    assert present.chosen(as_json=True, as_text=False, tty=True) is present.Format.JSON
    assert present.chosen(as_json=False, as_text=True, tty=False) is present.Format.TEXT
    with pytest.raises(ValueError, match="together"):
        present.chosen(as_json=True, as_text=True, tty=False)
    answer = item()
    assert json.loads(present.render(answer, views.ITEM, present.Format.JSON)) == present.json_of(answer)
    assert present.render(answer, views.ITEM, present.Format.TEXT) == present.text_of(answer, views.ITEM)


def test_s161_16_present_imports_nothing_that_reads_and_names_no_field() -> None:
    tree = ast.parse((SRC / "present.py").read_text(encoding="utf-8"))
    imported = {
        *(a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names),
        *(n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)),
    }
    assert imported <= {"dataclasses", "json", "collections.abc", "enum", "shipmill.views"}
    named = set().union(*(views.fields_of(a) for a in ANSWERS))
    said = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    said -= set(present.Format)  # a format's own name, `text`, is no field it reads
    attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not (said & named) and not (attrs & named - {"items", "text"})  # the View's own fields


def test_s161_plain_refuses_a_value_with_no_json_form() -> None:
    with pytest.raises(TypeError, match="no JSON form"):
        present.plain(object())
    assert present.plain(dt.date(2026, 12, 17)) == "2026-12-17"
    assert present.plain(ItemRef(REPO, 3)) == f"{REPO}#3"  # spelled as text by its own __str__


# -- the read path (section 4) ----------------------------------------------------------------------


def test_s161_15_list_age_bounds_the_list_read_and_defaults_to_max_age(tmp_path: Path) -> None:
    forge, clock = Forge(), Clock()
    forge.put(issue(1))
    cache = Cache(tmp_path / "shipmill", forge, clock, listed_mounts=LOCAL)
    try:
        cache.read([ref(1)], max_age=DAY)
        assert forge.list_reads == [REPO]
        clock.at = T0 + MINUTE
        cache.read([ref(1)], max_age=DAY)  # list_age defaults to max_age: listed within a day
        assert forge.list_reads == [REPO]
        cache.read([ref(1)], max_age=DAY, list_age=dt.timedelta(0))  # 0: the list read runs first
        assert forge.list_reads == [REPO, REPO]
        assert forge.item_reads == [ref(1)]  # the row the list read kept is served
        clock.at = T0 + 30 * MINUTE
        cache.read([ref(1)], max_age=DAY, list_age=dt.timedelta(hours=1))
        assert forge.list_reads == [REPO, REPO]
        with pytest.raises(Exception, match="list_age is 0 or more"):
            cache.read([ref(1)], max_age=DAY, list_age=-MINUTE)
    finally:
        cache.close()


def test_s161_answers_are_frozen_dataclasses_of_the_model() -> None:
    for answer in ANSWERS:
        assert dataclasses.is_dataclass(answer) and answer.__module__ == "shipmill.model"
    with pytest.raises(dataclasses.FrozenInstanceError):
        item().holder = Holder.AGENT  # type: ignore[misc]
