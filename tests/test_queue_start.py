"""Spec 130 (S-130-16, S-130-20): `shipmill queue` places a held candidate on its first clause's
holder with that clause's reason and clears, never on needs attention, from its own read of the
repo's facts; `--json` adds `clause` with `schema` 1. `status --summary` folds the same records"""

import dataclasses
import inspect

from shipmill import item_status
from shipmill import queue as queue_mod
from shipmill.model import Holder
from shipmill.queue import queue
from shipmill.start import Hold, HoldState, Kind, Start
from shipmill.status import Facts, Issue, Pull, Row
from shipmill.status_summary import split
from tests.test_item_status_start import QUESTIONS_REASON, WIP_REASON, configured, in_progress
from tests.test_queue_via_and_order import section
from tests.test_status_item import NONE

BUILD_ROW = Row("ISSUES", "acme/web", "NEEDS_PR #2", True)
IDLE = Row("GATE_IDLE", "ISSUES NEEDS_PR #2", "idle since 2026-10-06", False)


def record_of(found: Facts, number: int) -> dict[str, object]:
    record = queue(found, lambda _: NONE, None).record()
    assert record["schema"] == 1
    items = record["items"]
    assert isinstance(items, list)
    (item,) = [i for i in items if i["number"] == number]
    assert isinstance(item, dict)
    return item


def wip_held(*rows: Row, wip: int | None = 2) -> Facts:
    return configured(
        wip, issues=[Issue(2, "NEEDS_PR", start=Start("NEEDS_PR")), *in_progress()], rows=[BUILD_ROW, *rows]
    )


# proves: S-130-16, S-130-20
def test_s130_16_a_wip_held_candidate_sits_on_the_agent_with_its_reason_and_clause() -> None:
    item = record_of(wip_held(IDLE), 2)
    assert (item["holder"], item["why"], item["clears"], item["clause"]) == (
        "agent",
        WIP_REASON,
        "an in-progress pull request merging or closing",
        "wip",
    )
    text = queue(wip_held(IDLE), lambda _: NONE, None).text()
    assert f"    #2 issue: {WIP_REASON} (clears: an in-progress pull request merging or closing)" in section(
        text, "agent takes it"
    )
    assert section(text, "needs attention") == ["  needs attention: none"]


# proves: S-130-16
def test_s130_16_a_stack_and_the_questions_limit_are_the_maintainers() -> None:
    base = Hold(Kind.BLOCKER, "acme/web#4", HoldState.OPEN, pr=10)
    issues = [
        Issue(3, "BLOCKED", note="waits on acme/web#4:open", start=Start("NEEDS_PR", (base,))),
        Issue(4, "IN_PROGRESS", note="#10:open"),
    ]
    pulls = [Pull(10, False, "CLEAN", "main", asked=True, branch="feat/reader")]
    stack = record_of(configured(issues=issues, pulls=pulls), 3)
    assert (stack["holder"], stack["why"], stack["clause"], stack["via"]) == (
        "maintainer",
        "stacked on #10, which waits on your answer",
        "stack",
        None,
    )
    asked = [Issue(2, "NEEDS_PR", start=Start("NEEDS_PR")), Issue(7, "NEEDS_DECISION")]
    limited = record_of(
        configured(questions=1, issues=asked, rows=[BUILD_ROW, Row("NEEDS_DECISION", "acme/web", "#7", True)]), 2
    )
    assert (limited["holder"], limited["why"], limited["clause"]) == ("maintainer", QUESTIONS_REASON, "questions")


# proves: S-130-16
def test_s130_16_an_unheld_candidate_places_as_before_with_no_clause() -> None:
    item = record_of(wip_held(wip=3), 2)
    assert item["holder"] == "agent" and "clause" not in item
    assert item["why"] == "the gate takes it up on a coming tick, in its tier order"
    assert "clause" not in record_of(wip_held(IDLE, wip=None), 2)
    assert record_of(wip_held(IDLE, wip=None), 2)["holder"] == "attention"  # the gate's record, as before


# proves: S-130-16
def test_s130_16_queue_reads_no_held_json() -> None:
    # it evaluates the predicate from the repo's facts alone: no state directory, no held.json reader
    assert list(inspect.signature(queue).parameters) == ["facts", "read_detail", "window"]
    assert list(inspect.signature(queue_mod.held_first).parameters) == ["facts"]
    for module in (queue_mod, item_status):
        assert not hasattr(module, "StartHeld") and not hasattr(module, "HELD")


# proves: S-130-20
def test_s130_20_status_summary_puts_a_wip_held_item_on_the_agents_line_never_needs_attention() -> None:
    found = split(wip_held(IDLE), lambda _: NONE, None)
    assert 2 in found.issues[Holder.AGENT]
    assert 2 not in found.issues.get(Holder.ATTENTION, ())
    unkeyed = split(dataclasses.replace(wip_held(IDLE), gate=wip_held(IDLE, wip=None).gate), lambda _: NONE, None)
    assert 2 in unkeyed.issues[Holder.ATTENTION]
