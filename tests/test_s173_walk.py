"""Spec 173 slice 14 (#3629), S-173-19: the walk runs from `reconcile` with its inputs and trace typed,
over one table of the tiers. That it hands the same item of the same tier for each case is what the golden
records of `tests/golden/gate/` prove, which `tests/tick_cases.py`'s `walk` compares every call with"""

import ast
import dataclasses
import datetime as dt
import typing
from typing import Any

import pytest

from shipmill.domain.gate import walk_order, watch_tiers
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.gate_records import Handed
from shipmill.domain.gate.walked import Met, Walked
from shipmill.domain.gate.watch_row import ISSUES, NEEDS_DECISION, WatchRow
from shipmill.reconcile.walk import WalkInput, walk

from . import source_tree

NOW = dt.datetime(2026, 12, 25, 9, 0, tzinfo=dt.UTC)


@dataclasses.dataclass(frozen=True)
class Last:
    """The last sweep, as the walk reads it"""

    at: dt.datetime = NOW
    rows: tuple[WatchRow, ...] = ()


class Unread:
    """A source whose every tier is empty, noting the tiers read"""

    def __init__(self) -> None:
        self.read: list[int] = []

    def tier(self, number: int, changes: Changes) -> list[WatchRow]:
        self.read.append(number)
        return []


def given(source: Any, **more: Any) -> WalkInput:
    changes: Any = dataclasses.make_dataclass("NoChanges", [("pulls", dict)])({})
    return WalkInput(source, changes, Last(), Handed(), NOW, dt.timedelta(hours=6), True, **more)


def holds_any(hint: object) -> bool:
    return hint is Any or any(holds_any(a) for a in typing.get_args(hint) if not isinstance(a, list))


def test_s173_19_the_walks_inputs_and_trace_are_typed() -> None:
    hints = typing.get_type_hints(walk)
    assert hints == {"given": WalkInput, "trace": dict[int, Met] | None, "return": Walked}
    for made in (WalkInput, Met, Walked):
        loose = [name for name, hint in typing.get_type_hints(made).items() if holds_any(hint)]
        assert loose == [], made.__name__


def test_s173_19_the_walk_reads_only_the_five_tiers_and_takes_the_rest_from_the_sweep() -> None:
    source = Unread()
    found = walk(given(source))
    assert source.read == [1, 2, 3, 4, 6]
    assert found.tiers == (1, 2, 3, 4, 5, 6, 7)
    assert found.item is None


def test_s173_19_a_walk_with_no_room_is_refused() -> None:
    with pytest.raises(ValueError, match="room must be at least 1"):
        given(Unread(), room=0)


@pytest.mark.parametrize("name", ["TIERS", "SWEPT"])
def test_s173_19_one_module_holds_the_tiers_and_the_swept_rows(name: str) -> None:
    def assigns(node: ast.AST) -> bool:
        targets = node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
        return isinstance(node, ast.Assign | ast.AnnAssign) and any(getattr(t, "id", None) == name for t in targets)

    holders = [
        str(p.relative_to(source_tree.SRC)) for p in source_tree.files() if any(map(assigns, source_tree.nodes(p)))
    ]
    assert holders == ["domain/gate/watch_tiers.py"]


def test_s173_19_the_walk_takes_each_tiers_rows_in_the_watchs_order_less_the_ones_it_only_reports() -> None:
    for tier, states in watch_tiers.TIERS.items():
        kinds = [k.split(" ")[0] for k in walk_order.KINDS[tier]]
        assert list(dict.fromkeys(kinds)) == [s for s in states if s not in walk_order.REPORTED]
    assert NEEDS_DECISION in walk_order.REPORTED
    assert ISSUES not in walk_order.REPORTED
