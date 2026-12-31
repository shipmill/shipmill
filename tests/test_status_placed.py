"""#1824: every state watch_state.py can print has a deliberate place in `shipmill status`'s answer, `PLACES`
(S-009-13), so a new state can't slip in as an unknown one. The states are read from watch_state.py's source, its
`Row(...)` calls, without running it"""

import ast
from pathlib import Path

import pytest

from shipmill.ops.status_report import PLACES, Place, Row, report

from .status_said import notices
from .test_status_picture import facts

# `state watch`'s command (S-169-30)
WATCH = Path(__file__).resolve().parents[1] / "src" / "shipmill" / "commands" / "state_watch.py"
# the row's own module, which holds the states the watch imports back (S-169-28)
ROW = WATCH.parents[1] / "domain" / "gate" / "watch_row.py"
# the rules lifted out of the watch (S-169-29, S-169-30), which build a row with `made`
RULES = sorted(path for path in ROW.parent.glob("watch_*.py") if path != ROW)
# the Row calls whose state is neither a string nor a module constant naming one, by their
# source, each with the states it can carry, as literals or the module constants holding them
VARIABLE = {
    "item['state']": ("MILESTONE_STATES",),  # milestone_rows: `shipmill milestones --json`'s rows
    "row.state": ("ISSUES",),  # asked_issues: an ISSUES row less the relayed numbers
}


def strings(node: ast.expr) -> tuple[str, ...] | None:
    """A string, or a tuple of strings, as the source writes it; None for anything else"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return (node.value,)
    if isinstance(node, ast.Tuple) and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts):
        return tuple(str(e.value) for e in node.elts if isinstance(e, ast.Constant))
    return None


def constants(tree: ast.Module) -> dict[str, tuple[str, ...]]:
    """The module's top-level names bound to a string or a tuple of strings"""
    found: dict[str, tuple[str, ...]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            value = strings(node.value)
            if value is not None:
                found[node.targets[0].id] = value
    return found


def resolved(name: str, known: dict[str, tuple[str, ...]]) -> tuple[str, ...]:
    """A VARIABLE entry's state: a module constant's strings, or the literal state itself"""
    return known.get(name, (name,))


def emitted() -> frozenset[str]:
    """Every state a Row(...) call in watch_state.py can print; a call whose state this can't
    read, and VARIABLE doesn't name, fails"""
    trees = [ast.parse(path.read_text(encoding="utf-8")) for path in (WATCH, *RULES)]
    known = constants(ast.parse(ROW.read_text(encoding="utf-8")))
    for tree in trees:
        known |= constants(tree)
    found: set[str] = set()
    variable: set[str] = set()
    for node in (node for tree in trees for node in ast.walk(tree)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("Row", "made")):
            continue
        arg = node.args[0] if node.args else next(k.value for k in node.keywords if k.arg == "state")
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            found.add(arg.value)
        elif isinstance(arg, ast.Name) and len(known.get(arg.id, ())) == 1:
            found.add(known[arg.id][0])
        else:
            source = ast.unparse(arg)
            assert source in VARIABLE, f"watch_state.py:{node.lineno} Row({source}, ...): name its states in VARIABLE"
            variable.add(source)
            found.update(s for name in VARIABLE[source] for s in resolved(name, known))
    assert variable == set(VARIABLE), f"VARIABLE names calls watch_state.py no longer has: {set(VARIABLE) - variable}"
    return frozenset(found)


def test_1824_every_watch_state_has_a_place_and_no_other_does() -> None:
    states = emitted()
    assert not sorted(states - PLACES.keys()), "give each its place in PLACES"
    assert not sorted(PLACES.keys() - states)


def test_1824_the_collector_reads_every_kind_of_call() -> None:
    states = emitted()
    assert {"PLANS", "BOT_OK"} <= states  # a literal
    assert {"VETOED", "BASE_RED", "DEPLOYMENTS_FORBIDDEN", "PLAN_FILED"} <= states  # a module constant
    assert {"MILESTONE_WAITING", "MILESTONE_MISSING", "PLAN_STATE"} <= states  # a variable
    assert {"WORK_BRANCH_STALE", "HOLD", "GATE_IDLE", "RUNS_ACTIVE"} <= states  # a call over several lines


SHOWN = (Place.PROBLEM, Place.YOURS, Place.NEXT, Place.NOTICE)


def test_1824_a_row_the_answer_shows_has_its_words_and_one_it_never_shows_has_none() -> None:
    wordless = [state for state, (place, words) in PLACES.items() if place in SHOWN and words is None]
    assert wordless == ["ISSUES"]  # its issues are triage's rows
    assert not [state for state, (place, words) in PLACES.items() if place not in SHOWN and words is not None]


@pytest.mark.parametrize("state", sorted(state for state, (place, _) in PLACES.items() if place is Place.NOTICE))
def test_1824_a_row_worth_knowing_is_a_notice_with_its_fix(state: str) -> None:
    assert f"{PLACES[state][1]}: x y" in notices(report(facts(Row(state, "x", "y", False, fix="the fix"))))


def test_1824_a_state_this_release_does_not_know_is_a_notice() -> None:
    assert "the watch reports NEW_STATE: x y" in notices(report(facts(Row("NEW_STATE", "x", "y", False))))


@pytest.mark.parametrize("state", ["AGENT_DRAFT_HELD", "PLAN_STATE"])  # PLAN_HELD: no read prints it (#3086)
def test_1824_a_row_another_part_reads_is_no_notice(state: str) -> None:
    assert not [said for said in notices(report(facts(Row(state, "x", "y", False)))) if "x y" in said]
