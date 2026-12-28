"""Spec 127, #2431: the scripts and the walk read triage_state.py's STATES instead of hand-kept
copies: ACTION and ORDER, watch_state.py's TRIAGE_ACTION, DECIDED_STATES and BY_PULL_REQUEST,
and walk.py's tier 4 and tier 6 ISSUES kinds, in place order"""

import ast
import dataclasses
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import walk_order
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.domain.items import item_rules, triage_rows
from shipmill.state import triage as triage_state

from . import watch_out
from .given import some

ROOT = Path(__file__).resolve().parents[1]
TRIAGE = ROOT / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
WATCH = ROOT / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
FIX = "/shipmill:github-issue-triage o/r"
# walk.py's tier 6 ISSUES kinds as main kept them by hand before spec 127 (at 6c0df490)
HAND_TIER_6 = (
    "MARKER_MALFORMED",  # spec 160: first in tier 6, ahead of every state the agent acts on
    "UNREAD",
    "LEGACY",  # D-199: right after UNREAD, a legacy text triage reads afresh
    "NEW",
    "UNBLOCKED",
    "SPEC_UNSPLIT",
    "NEEDS_PR",
    "SUSPECT_CLOSE",
    "VERIFY_CLOSED",
    "DONE_NOT_CLOSED",
    "OFF_MILESTONE",
    "VERIFY_DUE",
    "CHECK_FAILED",
    "STALE_HANDOFF",
    "ASSIGN_DUE",
    "HANDOFF_DUE",
    "NO_ASSIGNEE",
    "HOLD_UNLINKED",
    "CYCLE",
    "SPEC_REFUSED",
    "RELAY_REFUSED",
    "REVISIT",
)
PLACED = ("PARKED_DUE", "DECLINE_RECHECK", "OPPORTUNITY_CLOSED")  # the three states UNPLACED read before


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    return triage_state


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


# -- S-127-3: the scripts' sets are read from STATES ----------------------------------------


def test_s127_3_action_and_order_are_read_from_states() -> None:
    assert {r.name for r in item_rules.STATES if r.tier is not None} == triage_rows.ACTION
    assert [r.name for r in item_rules.STATES] == triage_rows.ORDER


def test_s127_3_the_watch_reads_its_triage_sets_from_states(ws: ModuleType) -> None:
    rows = item_rules.STATES
    assert ws.TRIAGE_ACTION == triage_rows.ACTION == {r.name for r in rows if r.tier is not None}
    assert ws.DECIDED_STATES == {r.name for r in rows if r.tier == 4 and r.row == "ISSUES"} == {"DECIDED"}
    assert {r.name for r in rows if r.tier is not None and r.row != "ISSUES"} == ws.BY_PULL_REQUEST
    assert {"VETOED", "AGENT_DRAFT"} == ws.BY_PULL_REQUEST  # as main kept it by hand


def state_lists(path: Path, names: set[str]) -> list[tuple[int, list[str]]]:
    """Each literal set, list or tuple in a script whose every item is a triage state's name,
    as a string or a constant of that name, by line"""
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Set | ast.List | ast.Tuple) or len(node.elts) < 2:
            continue
        items = [
            e.value if isinstance(e, ast.Constant) else e.id if isinstance(e, ast.Name) else None for e in node.elts
        ]
        if all(i in names for i in items):
            found.append((node.lineno, [str(i) for i in items]))
    return found


@pytest.mark.parametrize(
    ("path", "derived"),
    [(TRIAGE, ("ACTION", "ORDER")), (WATCH, ("TRIAGE_ACTION", "DECIDED_STATES", "BY_PULL_REQUEST"))],
    ids=["triage_state", "watch_state"],
)
def test_s127_3_neither_script_holds_another_literal_list_of_triage_state_names(
    path: Path, derived: tuple[str, ...]
) -> None:
    """The hand-kept copies named 26 and 36 states; what is left are the rules' own few states
    (IN_FLIGHT, CLOSABLE, DIRECTION_REVISITED and the like), none a copy of a column of the table"""
    names = set(item_rules.STATE_ROWS)
    copies = [(line, items) for line, items in state_lists(path, names) if len(items) > 4]
    assert copies == []
    for name in derived:
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
                assert not isinstance(node.value, ast.Set | ast.List | ast.Tuple), f"{path.name}'s {name} is a literal"


# -- S-127-4, S-127-5: walk.py's tier 4 and tier 6 kinds ------------------------------------


def issues(kinds: tuple[str, ...]) -> list[str]:
    return [k.removeprefix("ISSUES ") for k in kinds if k.startswith("ISSUES ")]


def test_s127_4_walk_builds_tiers_4_and_6_from_the_table_in_place_order() -> None:
    for tier in (4, 6):
        rows = sorted(
            (r for r in item_rules.STATES if r.tier == tier and r.row == "ISSUES"), key=lambda r: some(r.place)
        )
        assert [s for s in issues(walk_order.KINDS[tier]) if s != "SPEC_UNSPLIT"] == [r.name for r in rows]
    assert walk_order.KINDS[4] == ("VETOED", "ISSUES DECIDED")


def test_s127_4_the_states_tier_6_named_keep_their_order() -> None:
    assert [s for s in issues(walk_order.KINDS[6]) if s not in PLACED] == list(HAND_TIER_6)


def test_s127_4_no_triage_states_kind_reads_unplaced() -> None:
    for r in item_rules.STATES:
        if r.tier is None:
            continue
        kind = f"ISSUES {r.name}" if r.row == "ISSUES" else r.row
        assert kind in walk_order.KINDS[r.tier], f"{r.name}'s kind {kind} is in no tier: UNPLACED"
        found = (
            Finding("ISSUES", "o/r", f"{r.name} #3", True)
            if r.row == "ISSUES"
            else Finding(some(r.row), "#3", "", True)
        )
        assert walk_order.tier_of(found) == r.tier


@pytest.mark.parametrize(
    ("broken", "match"),
    [
        (lambda rows: [dataclasses.replace(rows[0], place=rows[1].place), *rows[1:]], "places"),
        (lambda rows: [dataclasses.replace(rows[0], place=None), *rows[1:]], "places"),
        (lambda rows: [r for r in rows if r.name != "UNBLOCKED"], "no UNBLOCKED"),
    ],
)
def test_s127_4_a_table_the_walk_cant_place_is_refused(broken: Any, match: str) -> None:
    tier_6 = [r for r in item_rules.STATES if r.tier == 6 and r.row == "ISSUES"]
    others = [r for r in item_rules.STATES if r not in tier_6]
    with pytest.raises(ShipmillError, match=match):
        walk_order.tiers_from([*broken(tier_6), *others])


def test_s127_5_the_three_states_are_handed_at_their_places() -> None:
    kinds = issues(walk_order.KINDS[6])
    assert kinds.index("DECLINE_RECHECK") == kinds.index("VERIFY_CLOSED") + 1
    assert kinds.index("OPPORTUNITY_CLOSED") == kinds.index("DONE_NOT_CLOSED") + 1
    assert kinds.index("PARKED_DUE") == kinds.index("REVISIT") + 1 == len(kinds) - 1


def test_s127_5_a_walk_hands_them_in_that_order_not_last_by_number() -> None:
    def row(state: str, number: int) -> Finding:
        return Finding("ISSUES", "o/r", f"{state} #{number}", True)

    found = [
        row("PARKED_DUE", 1),
        row("REVISIT", 2),
        row("OPPORTUNITY_CLOSED", 3),
        row("OFF_MILESTONE", 4),
        row("DONE_NOT_CLOSED", 5),
        row("DECLINE_RECHECK", 6),
        row("VERIFY_CLOSED", 7),
    ]
    assert [f.detail.split()[0] for f in walk_order.order(found)] == [
        "VERIFY_CLOSED",
        "DECLINE_RECHECK",
        "DONE_NOT_CLOSED",
        "OPPORTUNITY_CLOSED",
        "OFF_MILESTONE",
        "REVISIT",
        "PARKED_DUE",
    ]


# -- S-127-6: watch_state.py's TIERS and its --tier 4 and --tier 6 reads --------------------


def test_s127_6_the_watchs_tiers_name_only_watch_rows(ws: ModuleType) -> None:
    """A triage state in TIERS is one the watch prints a row of its own for: the table's row
    column (VETOED, AGENT_DRAFT) or NEEDS_DECISION, the issues and pull requests waiting on a
    question; no tier names the triage states ISSUES hands"""
    named = {s for states in ws.TIERS.values() for s in states}
    rows = {r.row for r in item_rules.STATES if r.row is not None}
    assert named & set(item_rules.STATE_ROWS) <= rows | {"NEEDS_DECISION"}
    assert not named & {r.name for r in item_rules.STATES if r.row == "ISSUES"}


def every_state() -> str:
    """triage_state.py's --json lines for one open issue per state, numbered by ORDER as main
    kept it (UNFILLED's and MALFORMED_DEPENDS' numbers left empty since #2960), and a DECIDED read
    from a relay"""
    order = [
        *("SUSPECT_CLOSE", "VERIFY_CLOSED", "DONE_NOT_CLOSED", "DECIDED", "RELAY_REFUSED", "VETOED"),
        *("OFF_MILESTONE", "VERIFY_DUE", "CHECK_FAILED", "ASSIGN_DUE", "HANDOFF_DUE", "STALE_HANDOFF"),
        *("NO_ASSIGNEE", "UNBLOCKED", None, None, "HOLD_UNLINKED", "CYCLE"),
        *("SPEC_REFUSED", "REVISIT", "PARKED_DUE", "DECLINE_RECHECK", "OPPORTUNITY_CLOSED", "NEW"),
        *("NEEDS_PR", "AGENT_DRAFT", "IN_PROGRESS", "AGENT_DRAFT_HELD", "WITH_PERSON", "BLOCKED"),
        *("TRIAGED", "POSTPONED", "UPSTREAM_UNOWNED", "UPSTREAM", "NEEDS_DECISION", "UNTRUSTED"),
        *("MARKER_MALFORMED", "UNREAD", "LEGACY"),  # spec 160's, numbered after main's 36
    ]
    named = [(n, s) for n, s in enumerate(order, start=1) if s is not None]
    assert sorted(s for _, s in named) == sorted(item_rules.STATE_ROWS)
    lines: list[dict[str, Any]] = [{"number": n, "state": s, "note": ""} for n, s in named]
    lines[[s for _, s in named].index("WITH_PERSON")]["assignees"] = ["ana"]
    lines.append({"number": 90, "state": "DECIDED", "note": "answered by @ana, relayed"})
    return "\n".join(json.dumps(line) for line in lines)


def unread(number: int) -> list[Any]:
    raise AssertionError(f"#{number}'s comments were read")


def test_s127_6_tier_4_and_tier_6_print_the_same_rows_as_before(ws: ModuleType) -> None:
    """The rows watch_state.py's --tier 4 and --tier 6 reads make of the same triage lines,
    as main printed them before spec 127 (at 6c0df490)"""
    triage = every_state()
    rows = ws.intake("o/r", 1, triage, [], unread)
    four = [r for r in ws.asked_issues(ws.split_issues(rows, decided=True), triage) if r.state in ws.TIERS[4]]
    six = [r for r in ws.split_issues(rows, decided=False) if r.state == "ISSUES"] + ws.relayed_rows(rows, triage)
    assert [(r.state, r.subject, r.detail, r.fix) for r in four] == [
        ("ISSUES", "o/r", "DECIDED #4", FIX),
        ("VETOED", "o/r", "#6", f"take up each veto (needs-decision.md): {FIX}"),
        ("NEEDS_DECISION", "o/r", "#35", "answer the needs-decision question on o/r #35"),
    ]
    stale = "close it or say why it still waits on the maintainer: " + FIX
    assert [(r.state, r.subject, r.detail, r.fix) for r in six] == [
        *(("ISSUES", "o/r", d, FIX) for d in ("ASSIGN_DUE #10", "CHECK_FAILED #9", "CYCLE #18", "DECLINE_RECHECK #22")),
        *(("ISSUES", "o/r", d, FIX) for d in ("DONE_NOT_CLOSED #3", "HANDOFF_DUE #11", "HOLD_UNLINKED #17")),
        *(("ISSUES", "o/r", d, FIX) for d in ("LEGACY #39", "MARKER_MALFORMED #37", "NEEDS_PR #25")),
        *(("ISSUES", "o/r", d, FIX) for d in ("NEW #24", "NO_ASSIGNEE #13")),
        *(("ISSUES", "o/r", d, FIX) for d in ("OFF_MILESTONE #7", "OPPORTUNITY_CLOSED #23", "PARKED_DUE #21")),
        *(("ISSUES", "o/r", d, FIX) for d in ("RELAY_REFUSED #5", "REVISIT #20", "SPEC_REFUSED #19")),
        *(("ISSUES", "o/r", d, FIX) for d in ("SUSPECT_CLOSE #1", "UNBLOCKED #14", "UNREAD #38")),
        *(("ISSUES", "o/r", d, FIX) for d in ("VERIFY_CLOSED #2", "VERIFY_DUE #8")),
        ("ISSUES", "o/r", "STALE_HANDOFF #12", stale),
        ("ISSUES", "o/r", "DECIDED #90", FIX),
    ]
    issues_open = next(r for r in rows if r.state == "ISSUES_OPEN")
    assert issues_open.detail == (
        "AGENT_DRAFT #26; AGENT_DRAFT_HELD #28; BLOCKED #30; IN_PROGRESS #27; POSTPONED #32; TRIAGED #31;"
        " UPSTREAM #34; UPSTREAM_UNOWNED #33; WITH_PERSON #29 (@ana)"
    )
