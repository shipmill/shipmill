"""Spec 166 build 11 (#3277): `views.View`, one view per result type, `views.GRAPH` holding the
graph's text trees as a declared exception (P-1, P-3), and `present/` the package `present.py`
became, generic: it imports only its own `Result` and `views.View` (P-2) and no `re` (P-6). The
still-open list `progress N --holds` writes is `domain.items.status_comment`'s (P-5)"""

import dataclasses
import datetime as dt
import importlib
import json
import pkgutil
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest

from shipmill import ops, present, views
from shipmill.commands.items_show import ItemsShown, MembersShown, shown
from shipmill.domain.items import graph_filter, status_comment
from shipmill.domain.items.graph import Action, Answer, Because, Take
from shipmill.domain.items.holder import Holder
from shipmill.domain.reference import ItemRef
from shipmill.ops import Code, Done
from shipmill.ops.result import Failure, refused
from shipmill.views import base
from shipmill.views import items_show as graph_view

from .test_s163_views import GRAPHS
from .test_s166_domain_concepts_two import GOLDEN, dropped, graph_json, met
from .test_v2_imports import SRC, imports, under

REPO = "acme/app"
V2_PACKAGES = ("domain", "ops", "policy", "forge", "store", "commands")


def result_types() -> set[type]:
    """Every result type v2 declares: `ops.Result`, `ops.Failure`, `ops.Done` and each subclass a
    v2 module declares"""
    for package in V2_PACKAGES:
        root = importlib.import_module(f"shipmill.{package}")
        for module in pkgutil.walk_packages(root.__path__, f"shipmill.{package}."):
            importlib.import_module(module.name)
    found: set[type] = set()
    pending: list[type] = [ops.Result, Failure, Done]
    while pending:
        kind = pending.pop()
        top, _, rest = kind.__module__.partition(".")
        # a slotted dataclass is made twice, and the first class stays a subclass until collected
        declared = getattr(sys.modules[kind.__module__], kind.__qualname__, None) is kind
        if declared and top == "shipmill" and rest.split(".")[0] in V2_PACKAGES:
            found.add(kind)
        pending += kind.__subclasses__()
    return found


def all_views() -> list[views.View[Any]]:
    """Every view `views/` declares: the base types' and each command module's `VIEWS`"""
    modules = [m.name for m in pkgutil.iter_modules(views.__path__) if m.name != "base"]
    declared = [importlib.import_module(f"shipmill.views.{name}").VIEWS for name in modules]
    return [*base.BASE, *(view for found in declared for view in found)]


def missing(types: Iterable[type]) -> list[type]:
    """The result types among types that have no view"""
    viewed = {view.model for view in all_views()}
    return [t for t in types if t not in viewed]


# -- S-166-1, the part of build 11: `present` is a package exporting what old code imported


def test_s166_1_the_packages_and_views_exist_and_no_flat_module_shadows_them() -> None:
    """S-166-1: `src/shipmill/` holds the packages `domain`, `ops`, `policy`, `forge`, `store`,
    `present`, `commands` and, since D-224 (1), `views`; no flat module of the name is left beside
    its package"""
    for package in ("domain", "ops", "policy", "forge", "store", "present", "commands", "views"):
        assert (SRC / package / "__init__.py").is_file(), package
        assert not (SRC / f"{package}.py").exists(), package
    assert Path(present.__file__) == SRC / "present" / "__init__.py"


def test_s166_1_present_exports_what_old_code_imported_from_present_py() -> None:
    """S-166-1: the package exports each generic name the old tree imported from `present.py`
    before 4.0 (`cli.py`: `chosen`, `render`, `plain`; `Format`, `json_of`, `shown`, `escaped`
    and `key_of` beside them), as `present.py` defined them; the names spec 166 section 9 takes
    out of `present` are each at their new place: the filters in `domain.items.graph_filter` (P-4), the
    graph's text in `views` (P-3), the still-open list in `domain.items.status_comment` (P-5)"""
    for name in ("Format", "chosen", "render", "plain", "json_of", "key_of", "shown", "escaped", "Result"):
        assert getattr(present, name).__module__.startswith("shipmill.present"), name
    for name in ("view_tree", "view_take", "view_waits", "view_waited_by", "view_members", "kept", "named_edge"):
        assert callable(getattr(graph_filter, name)), name
        assert not hasattr(present, name), name
    for name in ("graph_text", "take_lines", "tree_line", "taken", "status"):
        assert not hasattr(present, name), name
    assert callable(graph_view.take_lines) and callable(graph_view.graph_lines)
    for name in ("STILL_OPEN", "still_open", "with_holds"):
        assert hasattr(status_comment, name) and not hasattr(present, name), name


# -- S-166-30: one view per result type (P-1)


def test_s166_30_every_result_type_has_one_view() -> None:
    """S-166-30: `views.View` exists, every result type v2 declares has exactly
    one view, and no view names a type that is no result type"""
    types = result_types()
    assert {ops.Result, Failure, Done, ItemsShown, MembersShown} <= types
    assert missing(types) == []
    models = [view.model for view in all_views()]
    assert set(models) == types and len(models) == len(types)
    assert views.View.of(ops.Result("x")) is views.RESULT
    assert views.View.of(ItemsShown.of(GRAPHS[0]())) is graph_view.GRAPH
    assert views.View.of(MembersShown.of(GRAPHS[0]())) is graph_view.MEMBERS
    assert graph_view.GRAPH.model is ItemsShown and graph_view.GRAPH.exception is graph_view.shown_lines


def test_s166_30_a_result_type_with_no_view_fails() -> None:
    """S-166-30: a result type declared with no view is found missing, and the renderer refuses
    its text naming it"""

    @dataclasses.dataclass(frozen=True, slots=True)
    class Unviewed(ops.Result):
        found: int = 0

    assert missing([*result_types(), Unviewed]) == [Unviewed]
    with pytest.raises(TypeError, match="a Unviewed has no view"):
        present.render(Unviewed("x"), present.Format.TEXT)
    with pytest.raises(TypeError, match="none of its fields"):
        views.View(Unviewed, text=("command", "lost"))
    with pytest.raises(TypeError, match="each field its text shows once"):
        views.View(Unviewed, text=())


def test_s166_30_views_declares_no_graph_filter_names() -> None:
    """S-166-30 (P-1): the graph's view declares and imports none of `items show --view`'s filter
    names; they are `domain.items.graph_filter.ItemGraphFilter`'s"""
    assert not hasattr(graph_view, "GraphView") and not hasattr(graph_view, "ItemGraphFilter")
    path = SRC / "views" / "items_show.py"
    text = path.read_text(encoding="utf-8")
    assert "ItemGraphFilter(" not in text and "StrEnum" not in text
    taken = {name for imp in imports(SRC, path) for name in imp.names}
    assert not taken & {"ItemGraphFilter", "view_tree", "view_take", "view_waits", "view_waited_by", "view_members"}


# -- S-166-31: present is generic (P-2, P-3, P-6)


def test_s166_31_present_imports_no_domain_type_and_no_re() -> None:
    """S-166-31 (P-2, P-6): no module of `present` imports `re`, a `domain` or `ops` type or an
    old module; from `views` it takes `View` alone"""
    files = sorted((SRC / "present").glob("*.py"))
    assert files
    found = [imp for path in files for imp in imports(SRC, path)]
    assert not [imp for imp in found if under(imp.target, ("re", "shipmill.domain", "shipmill.ops", "shipmill.model"))]
    shipmill = {imp.target for imp in found if under(imp.target, ("shipmill",))}
    assert shipmill <= {"shipmill.present.render", "shipmill.present.result", "shipmill.views"}
    assert {name for imp in found if imp.target == "shipmill.views" for name in imp.names} == {"View"}


def test_s166_31_any_result_renders_as_json_and_one_labelled_line_per_view_field() -> None:
    """S-166-31: JSON is every field of the result; text is one `<field>: <value>` line per field
    the result's view names, in its order, from that field's value alone"""
    failure = refused("link", ops.refuse(Code.BAD_ARGUMENTS, "no such item", "name an open issue"))
    for result, text in (
        (ops.Result("items show"), "command: items show\n"),
        (Done(touched=(ItemRef(REPO, 3), ItemRef(REPO, 5))), f"touched: {REPO}#3, {REPO}#5\nwrote: none\n"),
        (
            failure,
            "command: link\nrefusals: " + json.dumps(present.plain(failure.refusals), separators=(", ", ": ")) + "\n",
        ),
    ):
        assert present.render(result, present.Format.TEXT) == text
        record = present.json_of(result)
        assert present.render(result, present.Format.JSON) == json.dumps(record) + "\n"
        assert list(record) == [f.name for f in dataclasses.fields(result)]
        assert [line.split(":")[0] for line in text.splitlines()] == list(views.View.of(result).text)


def test_s166_31_a_text_exception_prints_its_lines_escaped() -> None:
    """S-166-31 (P-3): the graph's view declares a text exception; `present` prints its lines,
    each escaped on a line of its own, and knows no field of the graph"""
    for make in GRAPHS:
        graph = make()
        assert present.render(ItemsShown.of(graph), present.Format.TEXT) == present.printed(
            graph_view.graph_lines(graph)
        )
    assert present.printed(["a\nb", "‮c"]) == "a\\nb\n\\u202ec\n"


OLD_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f؜​-‏ -‮⁦-⁩﻿]")
OLD_SHORT = {"\n": "\\n", "\r": "\\r", "\t": "\\t"}


def test_s166_31_escaping_by_a_table_equals_the_old_regex() -> None:
    """S-166-31 (P-6): `escaped`, now a `str.translate` table, escapes every character of the
    basic plane as `present.py`'s `CONTROL` regex did"""
    every = "".join(chr(code) for code in range(0x10000) if not 0xD800 <= code <= 0xDFFF)
    old = OLD_CONTROL.sub(lambda m: OLD_SHORT.get(m.group(), f"\\u{ord(m.group()):04x}"), every)
    assert present.escaped(every) == old
    assert present.escaped("title\x1b[31m\U0001f600") == "title\\u001b[31m\U0001f600"


# -- S-166-32: items show's output is as before (P-3, P-4, D-213, D-214)


def test_s166_32_items_show_prints_each_view_as_before_4_0() -> None:
    """S-166-32: `items show`'s JSON and text for each `--view`, on the same graphs, equal the
    output captured before 4.0 (the golden file build 4 wrote), now that the trees are the graph
    view's and `present` is generic"""
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    found = {}
    for make in (*GRAPHS, met, dropped):
        whole = make()
        for name in graph_filter.ItemGraphFilter:
            picked = shown(whole, name)
            found[f"{make.__name__} {name.value} json"] = graph_json(picked)
            found[f"{make.__name__} {name.value} text"] = present.render(picked, present.Format.TEXT)
    assert found == golden


def test_s166_32_claim_build_prints_a_take_as_before() -> None:
    """S-166-32's take lines, which `claim N --build` prints (S-161-37): the take's line and one
    line per `because`, each escaped, as `present.take_lines` printed them"""
    when = dt.datetime(2026, 12, 22, 9, tzinfo=dt.UTC)
    because = (
        Because("blocker", ItemRef(REPO, 3), "waits on\n#3", "#3 closing", Holder.AGENT),
        Because("hold", None, "the hold", "x", Holder.MAINTAINER),
    )
    take = Take(Answer.NO, Action.BUILD, when, because)
    assert present.printed(graph_view.take_lines(take, ItemRef(REPO, 7))) == (
        f"take: no build when={when.isoformat()}\n"
        "  blocker #3: waits on\\n#3; clears #3 closing; who agent\n"
        "  hold: the hold; clears x; who maintainer\n"
    )
