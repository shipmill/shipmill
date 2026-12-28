"""S-094-18 (#3760, D-245): what an open issue waits on is one rule, which `items show`, the gate's
listing and the tick's items all use: the not-closed targets of its blocked-by relations and marks, its
open sub-issues, and what its state note adds. A held project blocked by a postponed issue, and a parent
whose only waits are open sub-issues, read the same waits_on, holder and chain in `items show` and in the
gate's listing, though neither one's note names them"""

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.listing import ListingReads, Verdicts, listing
from shipmill.domain.gate.tick_items import still_items
from shipmill.domain.gate.walk_records import Snapshot
from shipmill.domain.gate.walked import Walked
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.state import PullRow, Triaged
from shipmill.domain.items.walk import GateRecord, chain, derive
from shipmill.domain.reference import ItemRef
from shipmill.ops import item_answer
from tests.in_process import gh_answering, triage_run
from tests.test_triage_state import VERDICT, first_page, forward, open_issue, ref_node

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the triage read reads its checkout's settings (#3489)

REPO = "acme/web"
NOW = dt.datetime(2026, 12, 28, 12, 0, tzinfo=dt.UTC)
HEAD, PART, ASKED, LATER, GONE = 2553, 2279, 2277, 2232, 2000  # #3760's issues, and a closed blocker
LIB = ItemRef("other/lib", 5)  # an open blocker of another repo
HELD = f"project #{HEAD} held"  # held_rule's note, which names no blocker


def ref(number: int) -> ItemRef:
    return ItemRef(REPO, number)


# each open issue's state, its note and its row's holder, as the triage rule reads #3760's
STATES = {
    HEAD: Triaged("BLOCKED", HELD, Holder.NOBODY),
    PART: Triaged("BLOCKED", HELD, Holder.NOBODY),
    ASKED: Triaged("NEEDS_DECISION", "", Holder.MAINTAINER),
    LATER: Triaged("POSTPONED", "", Holder.POSTPONED),
}


class Rules:
    """The triage rule's readings above, by number, as `items show` derives them"""

    @property
    def retry(self) -> dt.timedelta:
        return dt.timedelta(hours=24)

    def triaged(self, known: Any, now: dt.datetime) -> dict[ItemRef, Triaged]:
        other = Triaged("TRIAGED", "", Holder.NOBODY)  # another repo's blocker
        return {r: STATES[f.number] if r.repo == REPO else other for r, f in known.items() if f.open}

    def pull(self, facts: ItemFacts, known: Any, now: dt.datetime) -> PullRow:
        return PullRow(None)


def facts() -> tuple[ItemFacts, ...]:
    """The item cache's facts: #2279 blocked by the postponed #2232, a closed issue and another repo's,
    a sub-issue of the held project #2553, whose other sub-issue #2277 waits on the maintainer"""
    blockers = (ref(LATER), ref(GONE), LIB)
    return (
        ItemFacts(ref(HEAD), Kind.ISSUE, children=(ref(ASKED), ref(PART))),
        ItemFacts(ref(PART), Kind.ISSUE, waits_on=blockers, blocked_by=blockers, parent=ref(HEAD)),
        ItemFacts(ref(ASKED), Kind.ISSUE, parent=ref(HEAD)),
        ItemFacts(ref(LATER), Kind.ISSUE),
        ItemFacts(ref(GONE), Kind.ISSUE, open=False, closed_at="2026-12-01T00:00:00Z"),
        ItemFacts(LIB, Kind.ISSUE),
    )


def rows() -> dict[int, dict[str, Any]]:
    """The triage read's lines of the same issues: what it read of their relations, the closed ones
    left out"""

    def row(number: int, **more: Any) -> dict[str, Any]:
        state = STATES[number]
        return {"number": number, "state": state.state, "title": f"issue {number}", "note": state.note} | more

    return {
        HEAD: row(HEAD, sub_issues=[str(ref(ASKED)), str(ref(PART))]),
        PART: row(PART, parent=str(ref(HEAD)), blocked_by=[str(ref(LATER)), str(LIB)]),
        ASKED: row(ASKED, parent=str(ref(HEAD))),
        LATER: row(LATER),
    }


def shown() -> dict[int, tuple[list[str], str, list[int]]]:
    """`items show`'s waits_on, holder and chain of each open issue of the repo"""
    readings, _ = derive(facts(), GateRecord(), NOW, Rules())
    home = [r for r in item_answer.linked(readings) if r.item.facts.ref.repo == REPO]
    placed = chain(home, REPO)
    return {
        r.number: ([str(w) for w in r.item.facts.waits_on], placed[r.number].holder.value, list(placed[r.number].chain))
        for r in home
    }


@dataclass(frozen=True)
class Sweep:
    at: dt.datetime
    rows: tuple[WatchRow, ...] = ()


def listed() -> dict[int, tuple[list[str], str, list[int]]]:
    """The gate's listing's waits_on, holder and chain of each open issue, from the triage read's lines"""
    walked = Walked(None, None, None, None, (), (), Sweep(NOW))
    reads = ListingReads("/checkout", rows(), None, {}, Verdicts({}))
    found = listing(REPO, walked, walked, {}, Changes("signature"), reads, True, dt.timedelta(hours=24), 0)
    records = json.loads(json.dumps(found.record()["items"]))
    return {r["number"]: (r["waits_on"], r["holder"], r["chain"]) for r in records}


def ticked() -> dict[int, tuple[list[str], str, list[int]]]:
    """The tick's items of a tick that didn't walk, from snapshot.json's lines"""
    found = still_items(REPO, Snapshot(rows(), (), None), None)
    assert found is not None
    return {
        r.number: (
            [str(w) for w in r.item.facts.waits_on],
            found.placed[r.number].holder.value,
            list(found.placed[r.number].chain),
        )
        for r in found.readings
    }


WANT = {
    # a held project's part blocked by a postponed issue: the postponed issue holds it
    PART: ([str(ref(LATER)), str(LIB)], "postponed", [LATER]),
    # a parent with open sub-issues and no relation: its sub-issue waiting on the maintainer holds it
    HEAD: ([str(ref(ASKED)), str(ref(PART))], "maintainer", [ASKED]),
    ASKED: ([], "maintainer", []),
    LATER: ([], "postponed", []),
}


def test_s094_18_items_show_and_the_gates_listing_read_one_wait_rule() -> None:
    assert shown() == WANT
    assert listed() == WANT
    assert ticked() == WANT


def test_s094_18_the_triage_read_prints_the_not_closed_relations_and_open_sub_issues(tmp_path: Path) -> None:
    blocked = open_issue(7, [VERDICT])
    closed = {**ref_node("o/r#8"), "state": "CLOSED", "closedAt": "2026-12-01T00:00:00Z"}
    blocked["blockedBy"] = forward([ref_node("o/r#9"), closed, ref_node("Other/Lib#5")])
    blocked["subIssues"] = forward([ref_node("o/r#10"), {**closed, "number": 11}])
    plain = open_issue(12, [VERDICT])
    page = json.dumps({"data": {"repository": first_page([blocked, plain])}})
    proc = triage_run(tmp_path, gh_answering(lambda args: page), "o/r", "--json")
    lines = {r["number"]: r for r in map(json.loads, proc.stdout.splitlines()) if "number" in r}
    assert lines[7]["blocked_by"] == ["o/r#9", "Other/Lib#5"], proc.stderr  # as read, the closed #8 left out
    assert lines[7]["sub_issues"] == ["o/r#10"]
    assert not {"blocked_by", "depends", "sub_issues"} & set(lines[12])  # each only where the issue has one
