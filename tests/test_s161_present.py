"""Spec 161, D-201, D-205: `items show N`'s answer, the output model (`views.py`) and the generic
renderer (`present.py`), and the read path's `list_age` (S-161-15)"""

import ast
import dataclasses
import datetime as dt
import json
from pathlib import Path

import pytest

from shipmill import present, views
from shipmill.errors import ReleaseError
from shipmill.item_cache import Cache
from shipmill.model import (
    CacheAge,
    GoalAnswer,
    Holder,
    ItemAnswer,
    ItemLine,
    ItemRef,
    KeptOpen,
    Kind,
    StartAnswer,
    Unread,
    Walk,
)
from shipmill.start import Clause, Held

from .test_s158_item_cache import DAY, LOCAL, MINUTE, REPO, T0, Clock, Forge, issue, ref

SRC = Path(__file__).resolve().parents[1] / "src" / "shipmill"
ANSWERS = (ItemAnswer, ItemLine, GoalAnswer)  # every type a View presents: an answer, or a line of one
# S-161 section 1: the answer's fields, in their order (D-205)
FIELDS = (
    "ref", "kind", "title", "open", "state", "holder", "needs", "due", "own", "chain", "root", "clears",
    "conditions", "children", "step", "start", "walk", "reason", "until", "session", "walk_error", "tier", "verdict",
    "verdict_error", "blocks", "unread", "unknown", "facts", "cache",
)  # fmt: skip


def item(number: int = 7, **fields: object) -> ItemAnswer:
    found: dict[str, object] = {
        "ref": ItemRef(REPO, number),
        "kind": Kind.ISSUE,
        "title": f"issue {number}",
        "open": True,
        "state": "BLOCKED",
        "holder": Holder.PEOPLE,
        "needs": "the reporter answers",
        "due": T0 + DAY,
        "own": Holder.AGENT,
        "chain": (3,),
        "root": 3,
        "clears": "the reporter answers",
        "conditions": (
            KeptOpen(ItemRef(REPO, 3), "WITH_PERSON", Holder.PEOPLE, "the reporter answers"),
            KeptOpen(ItemRef("acme/lib", 4), unread="HTTP 502"),
        ),
        "children": (ItemLine(ItemRef(REPO, 5), Kind.ISSUE, "a sub-issue", "IN_PROGRESS", Holder.AGENT, None),),
        "step": "run the migration",
        "start": StartAnswer(True, (Held(Clause.WIP, "2 issues in progress, limit 2", "one lands", "agent"),)),
        "walk": Walk.WAITING,
        "reason": "waits on #3",
        "until": None,
        "session": None,
        "walk_error": None,
        "tier": None,
        "verdict": None,
        "verdict_error": None,
        "blocks": (ItemRef(REPO, 9),),
        "unread": (Unread(ItemRef("acme/lib", 4), "HTTP 502"),),
        "unknown": (),
        "facts": {"ref": f"{REPO}#{number}"},
        "cache": CacheAge(T0, None, T0 - MINUTE, False),
    }
    return ItemAnswer(**(found | fields))  # type: ignore[arg-type]


# -- the answer (section 1) -------------------------------------------------------------------------


def test_s161_19_json_of_is_every_field_named_as_the_answer_names_it_none_added() -> None:
    assert views.fields_of(ItemAnswer) == FIELDS
    record = present.json_of(item())
    assert tuple(record) == FIELDS
    assert json.loads(json.dumps(record)) == record  # plain JSON throughout
    assert record["ref"] == f"{REPO}#7" and record["kind"] == "issue" and record["holder"] == "people"
    assert record["walk"] == "waiting" and record["due"] == (T0 + DAY).isoformat()
    assert record["chain"] == [3] and record["root"] == 3 and record["blocks"] == [f"{REPO}#9"]
    assert record["conditions"] == [
        {
            "ref": f"{REPO}#3",
            "state": "WITH_PERSON",
            "holder": "people",
            "clears": "the reporter answers",
            "unread": None,
        },
        {"ref": "acme/lib#4", "state": None, "holder": None, "clears": None, "unread": "HTTP 502"},
    ]
    assert record["start"] == {
        "candidate": True,
        "holds": [
            {"clause": "wip", "reason": "2 issues in progress, limit 2", "clears": "one lands", "holder": "agent"}
        ],
    }
    assert record["unread"] == [{"ref": "acme/lib#4", "why": "HTTP 502"}]
    assert record["cache"] == {
        "read_at": T0.isoformat(),
        "walked_at": None,
        "listed_at": (T0 - MINUTE).isoformat(),
        "fresh": False,
        "read_only": None,
        "rows": [],
        "counted_at": None,
    }


def test_s161_19_an_answer_refuses_what_no_reading_gives() -> None:
    with pytest.raises(ValueError, match="closed item"):
        item(open=False)
    with pytest.raises(ValueError, match="only a pull request"):
        item(verdict={"verdict": "MERGE"})
    with pytest.raises(ValueError, match="walk reading or why"):
        item(walk=None)
    with pytest.raises(ValueError, match="its holder, or one unread"):
        KeptOpen(ItemRef(REPO, 3))
    with pytest.raises(ValueError, match="only a candidate"):
        StartAnswer(False, (Held(Clause.WIP, "r", "c", "agent"),))
    assert item(walk=None, reason=None, walk_error="no tick recorded").walk_error == "no tick recorded"


def test_s161_answers_are_frozen_dataclasses_of_the_model() -> None:
    for answer in ANSWERS:
        assert dataclasses.is_dataclass(answer) and answer.__module__ == "shipmill.model"
    with pytest.raises(dataclasses.FrozenInstanceError):
        item().holder = Holder.AGENT  # type: ignore[misc]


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
    with pytest.raises(ValueError, match="twice"):
        views.View(ItemAnswer, text=("ref", "ref"))


# lists of an answer's fields outside views.py: part 3 (#3048) deleted the last ones (cli.py's WALK_KEYS and
# PLACING_KEYS, items_show.py's COMPARED) with the dropped commands
RETIRING: set[tuple[str, str]] = set()


def field_lists(tree: ast.AST) -> list[tuple[str, set[str]]]:
    """Each tuple or list of three or more string constants bound to a name"""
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
    assert found == RETIRING  # none is left


# -- the renderer (section 2) -----------------------------------------------------------------------


def test_s161_21_item_text_is_one_labelled_line_per_view_field_in_order() -> None:
    assert views.ITEM.text == ("ref", "kind", "title", "state", "holder", "needs", "due", "cache")
    answer = item()
    assert present.text_of(answer, views.ITEM) == (
        f"ref: {REPO}#7\n"
        "kind: issue\n"
        "title: issue 7\n"
        "state: BLOCKED\n"
        "holder: people\n"
        "needs: the reporter answers\n"
        f"due: {(T0 + DAY).isoformat()}\n"
        f'cache: {{"read_at": "{T0.isoformat()}", "walked_at": null, "listed_at": "{(T0 - MINUTE).isoformat()}", '
        '"fresh": false, "read_only": null, "rows": [], "counted_at": null}\n'
    )
    verbose = present.text_of(answer, views.ITEM, verbose=True).splitlines()
    labels = [line.split(":", 1)[0] for line in verbose if not line.startswith("  ")]  # a line field's entries indent
    assert tuple(labels) == FIELDS


def test_s161_21_each_line_holds_its_fields_json_value_alone() -> None:
    answer = item(due=None)
    record = present.json_of(answer)
    for line in present.text_of(answer, views.ITEM, verbose=True).splitlines():
        if line.startswith("  ") or line.endswith(":"):
            continue  # a field of lines: test_s161_31_a_field_of_lines_prints_one_line_per_entry
        name, said = line.split(": ", 1)
        assert said == present.shown(record[name])
    assert present.shown(None) == "none" and present.shown([]) == "none"
    assert present.shown([f"{REPO}#3", f"{REPO}#5"]) == f"{REPO}#3, {REPO}#5"
    with pytest.raises(TypeError, match="can't print"):
        present.text_of(CacheAge(T0, None, None, False), views.ITEM)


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
    assert imported <= {"dataclasses", "json", "re", "collections.abc", "enum", "shipmill.views"}
    named = set().union(*(views.fields_of(a) for a in ANSWERS))
    said = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    said -= set(present.Format)  # a format's own name is no field it reads
    attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not (said & named) and not (attrs & named - {"text"})  # the View's own field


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
        with pytest.raises(ReleaseError, match="list_age is 0 or more"):
            cache.read([ref(1)], max_age=DAY, list_age=-MINUTE)
    finally:
        cache.close()


def test_s161_31_a_field_of_lines_prints_one_line_per_entry() -> None:
    """S-161-31, section 8: a field that holds lines prints its name, then one indented line per
    entry with `views.LINE`'s fields in order; JSON prints each line's fields; none prints none"""
    two = (
        ItemLine(ItemRef(REPO, 5), Kind.ISSUE, "a sub-issue", "IN_PROGRESS", Holder.AGENT, None),
        ItemLine(ItemRef(REPO, 6), Kind.ISSUE, "another", "NEEDS_DECISION", Holder.MAINTAINER, "your answer"),
    )
    assert views.LINE.text == ("ref", "state", "holder", "clears", "title")
    text = present.text_of(item(children=two), views.ITEM, verbose=True)
    assert (
        "children:\n"
        f"  {REPO}#5 IN_PROGRESS agent none a sub-issue\n"
        f"  {REPO}#6 NEEDS_DECISION maintainer your answer another\n"
    ) in text
    assert "children: none\n" in present.text_of(item(children=()), views.ITEM, verbose=True)
    assert present.json_of(item(children=two[:1]))["children"] == [
        {
            "ref": f"{REPO}#5",
            "kind": "issue",
            "title": "a sub-issue",
            "state": "IN_PROGRESS",
            "holder": "agent",
            "clears": None,
        }
    ]
