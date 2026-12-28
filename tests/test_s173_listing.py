"""Spec 173 slice 15 (#3630), S-173-20: the listing of `gate --dry-run --walk` equals the last release's in both
views and in JSON, and a tick's items equal its too, for each case of `tests/fixtures/gate_listing/write.py`, whose
answers the published wheel wrote. Its verdicts come from `script pr-gate`'s `read`, in this process"""

import ast
import inspect
import json
from typing import Any

import pytest

from shipmill.commands import gate
from shipmill.domain.gate import claim, gate_records, item_identity, listing, tick_items, walk_records, walked
from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.listing import LISTING_VIEWS
from shipmill.domain.gate.start import Held
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.walk import Walk
from shipmill.domain.reference import ItemRef
from shipmill.policy.role_table import parsed
from shipmill.store.gate_snapshot import role_values
from shipmill.views import gate as view

from . import source_tree
from .fixtures.gate_listing import write as fixture

EXPECTED: dict[str, dict[str, Any]] = json.loads(fixture.EXPECTED.read_text(encoding="utf-8"))
ROLES = parsed(role_values(list(fixture.FLAGS)))


class Names:
    """v2's homes of what the last release's `walk` module declared"""

    Walked, Met = walked.Walked, walked.Met
    Changes, Pull = Changes, Pull
    Snapshot, Questions = walk_records.Snapshot, walk_records.Questions
    Verdicts, GateVerdict = listing.Verdicts, listing.GateVerdict
    cut = staticmethod(item_identity.cut)
    listing = staticmethod(listing.listing)


class Model:
    ItemRef, Walk = ItemRef, Walk


def held(clause: str, reason: str, clears: str, on: int | str | None) -> Held:
    """A hold as v2 types it: nobody's by itself where it names an item of the repo"""
    if isinstance(on, int):
        return Held(Clause(clause), reason, clears, Holder.NOBODY, ItemRef(fixture.REPO, on))
    return Held(Clause(clause), reason, clears, Holder(on or "maintainer"))


def items(found: Any, trace: Any, changes: Any, snapshot: Any, waits: Any, lands: bool, idle: int) -> Any:
    given = (found, trace, changes, snapshot, None if snapshot is None else ROLES, waits, lands)
    return tick_items.tick_items(fixture.REPO, *given, fixture.RETRY, idle, fixture.NOW)


V2 = fixture.Types(
    walk=Names,
    row=WatchRow,
    records=gate_records,
    claim=claim,
    model=Model,
    session=GateSession,
    held=held,
    swept=lambda at: Swept(at, (), None),
    reads=lambda waits, verdicts: listing.ListingReads("/checkout", fixture.TRIAGE, ROLES, waits, verdicts),
    lines=view.lines,
    items=items,
    still=lambda snapshot: tick_items.still_items(fixture.REPO, snapshot, None if snapshot is None else ROLES),
)


# proves: S-149-6
@pytest.mark.parametrize("case", [*fixture.cases(), "still"])
def test_s173_20_the_listing_and_a_ticks_items_equal_the_last_releases(case: str) -> None:
    assert EXPECTED.keys() == {*fixture.cases(), "still"}
    found = fixture.answers(V2)[case]
    assert found.keys() == EXPECTED[case].keys()
    for part, value in EXPECTED[case].items():
        assert found[part] == value, part


def test_s173_20_the_cases_reach_every_walk_status_and_both_views() -> None:
    walks = {i["walk"] for name in fixture.cases() for i in EXPECTED[name]["json"]["items"]}
    assert walks == {w.value for w in Walk}
    assert {i["walk"] for i in EXPECTED["read"]["tick"]["items"]} >= {None, "held", "hand"}
    read, refused = (EXPECTED[name]["json"]["items"] for name in ("read", "refused"))
    assert {i["verdict"]["verdict"] for i in read if i["verdict"]} == {"BLOCKED", "READY"}
    assert {i["verdict_error"] for i in refused if i["kind"] == "pull"} == {
        "pr_gate.py exited 2: gh failed for #3: rate limited"
    }
    assert all(EXPECTED[name][v] for name in fixture.cases() for v in LISTING_VIEWS)


def test_s173_20_the_verdicts_are_pr_gates_own_read_and_no_module_starts_it_in_a_child() -> None:
    judge = inspect.signature(gate.listing_verdicts).parameters["judge"]
    assert judge.default is None  # script_pr__gate.read, imported when a listing asks
    source = inspect.getsource(gate.listing_verdicts)
    assert "from shipmill.commands.script_pr__gate import Asked, Place, read" in source
    started = [
        (p.name, node.lineno)
        for p in source_tree.files()
        for node in ast.walk(ast.parse(source_tree.source(p)))
        if isinstance(node, ast.Call)
        and (node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")) == "child"
        and any(isinstance(a, ast.Constant) and a.value == "pr-gate" for a in node.args)
    ]
    assert started == []
