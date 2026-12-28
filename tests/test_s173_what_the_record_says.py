"""Spec 173, slice 20: what the gate's record says. A handed time on another UTC day than the tick's
names its date, and tick.json keeps the item an idle hand waits on, so status prints the gate's own line
(S-173-31); no list of linked pull requests is named as what clears an issue, and the maintainer holds a
self-found one (S-173-32); the decision on a hand's end after a question is on record (S-173-33)"""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.gate_records import Hand, Handed, HandedPull, HandWhy, InFlight, TickRecord
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.listing import ListingReads, Verdicts, listing
from shipmill.domain.gate.start_record import Hold, Start
from shipmill.domain.gate.walked import Met
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items import item_rules
from shipmill.domain.items.clause import HoldState, Kind
from shipmill.domain.items.state import cleared_by
from shipmill.domain.items.triage_rows import printed_json
from shipmill.domain.items.walk import GateRecord, chain, derive
from shipmill.domain.reference import ItemRef
from shipmill.reconcile.walk import walk
from shipmill.store.gate_records import TICK, save_tick

from .test_gate_tick_report import gate_line, ticked
from .test_gate_walk import NOW, REPO
from .test_s141_listing import reading
from .test_s165_self_found_hold import IMPLEMENT, facts_of, filed, node, rules
from .test_s165_self_found_hold import NOW as FOUND_NOW
from .test_s173_walk import Unread, given
from .tick_parts import load_tick

ROOT = Path(__file__).parents[1]
DAY = dt.timedelta(days=1)
RETRY = dt.timedelta(hours=24)
LIB = ItemRef("other/lib", 5)


def flight(*handed: HandedPull) -> InFlight:
    return InFlight((), (), tuple(h.number for h in handed), None, result=None, handed=handed)


def quiet(found: InFlight, at: dt.datetime = NOW) -> TickRecord:
    return TickRecord(at, "QUIET", f"no change since x; {found.line(at)}", None, None, None, found)


# -- S-173-31: S-138-10 and S-138-11 in the record and in status


def test_s173_31_a_time_on_another_utc_day_names_its_date_and_one_on_the_ticks_day_does_not() -> None:
    midnight = NOW.replace(hour=0) + DAY
    assert HandedPull(1, midnight - dt.timedelta(minutes=1), HandWhy.RETRY).due(NOW) == "until 23:59 UTC"
    assert HandedPull(1, midnight, HandWhy.RETRY).due(NOW) == "until 2026-10-28 00:00 UTC"
    # the day is the UTC one, whatever zone either time is given in
    east = dt.timezone(dt.timedelta(hours=14))
    assert (
        HandedPull(1, (NOW + dt.timedelta(hours=1)).astimezone(east), HandWhy.RETRY).due(NOW.astimezone(east))
        == "until 13:00 UTC"
    )


def test_s173_31_an_idle_hands_day_is_named_in_the_quiet_line() -> None:
    hands = Handed({"PRS_OPEN #774": Hand(GateSession("s1"), NOW - DAY, idle=True)})
    found = InFlight((), (), (774,), None, result=None).holding(hands, frozenset(), NOW, RETRY, 7)
    assert ", handed: #774 until 2026-11-02 12:00 UTC;" in found.line(NOW)


def test_s173_31_status_prints_the_line_the_gate_printed_on_the_next_day_too(tmp_path: Path) -> None:
    """The date is told against the tick's own day, so a record read after midnight reads the same"""
    found = flight(
        HandedPull(772, None, HandWhy.IDLE, LIB),
        HandedPull(774, NOW + dt.timedelta(hours=1), HandWhy.RETRY),
        HandedPull(775, NOW + DAY, HandWhy.RETRY),
    )
    save_tick(tmp_path / TICK, quiet(found))
    kept = load_tick(tmp_path / TICK)
    assert kept is not None and kept.in_flight == found
    said = "handed: #774 until 13:00 UTC; #775 until 2026-10-28 12:00 UTC; #772 until other/lib#5 changes;"
    assert said in kept.reason
    assert said in found.line(NOW + DAY, NOW)
    assert said in gate_line(ticked(kept, f"QUIET: {kept.reason}", exit_code="0")).value


def test_s173_31_tick_json_keeps_what_an_idle_hand_waits_on_and_reads_an_entry_without_it(tmp_path: Path) -> None:
    path = tmp_path / TICK
    save_tick(path, quiet(flight(HandedPull(772, None, HandWhy.IDLE, LIB), HandedPull(774, None, HandWhy.RUNNING))))
    data = json.loads(path.read_text(encoding="utf-8"))
    assert [h["waits"] for h in data["in_flight"]["handed"]] == ["other/lib#5", None]
    del data["in_flight"]["handed"][0]["waits"]
    path.write_text(json.dumps(data), encoding="utf-8")
    kept = load_tick(path)
    assert kept is not None and kept.in_flight is not None
    assert kept.in_flight.handed[0] == HandedPull(772, None, HandWhy.IDLE)


@pytest.mark.parametrize("waits", ["#5", "other/lib", 5, ""])
def test_s173_31_a_malformed_waits_fails_the_read(tmp_path: Path, waits: object) -> None:
    path = tmp_path / TICK
    save_tick(path, quiet(flight(HandedPull(772, None, HandWhy.IDLE, LIB))))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["in_flight"]["handed"][0]["waits"] = waits
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ShipmillError, match=r"in_flight\.handed\.waits must be <owner/repo>#<N> or null"):
        load_tick(path)


# -- S-173-32: what clears a waiting issue


class Rows(Unread):
    """A source whose tier 6 prints the rows given"""

    def __init__(self, *rows: WatchRow) -> None:
        super().__init__()
        self.rows = list(rows)

    def tier(self, number: int, changes: Changes) -> list[WatchRow]:
        return self.rows if number == 6 else super().tier(number, changes)


def record(read: dict[str, Any], *rows: WatchRow) -> dict[str, Any]:
    """The one issue's record in the listing of a walk that met rows, its triage reading read"""
    trace: dict[int, Met] = {}
    found = walk(given(Rows(*rows)), trace)
    reads = ListingReads("/checkout", {read["number"]: read}, None, {}, Verdicts({}))
    made = listing(REPO, found, found, trace, Changes("sig"), reads, True, RETRY, 0)
    (item,) = json.loads(json.dumps(made.record()["items"]))
    return dict(item)


LISTS = [
    ("NEEDS_PR", "#3104:merged(part)", "a pull request that closes it"),
    ("NEEDS_PR", "", "a pull request that closes it"),
    ("IN_PROGRESS", "#7:merged(part) #9:open", "#9 merging"),
    ("AGENT_DRAFT", "#9:draft", "#9, the App's draft, landing"),
    ("AGENT_DRAFT_HELD", "#8:draft #9:draft(needs-decision)", "the answer on #9, the App's draft"),
    ("DONE_NOT_CLOSED", "#9:merged", "the issue closing: a merged pull request fixes it"),
    ("TRIAGED", "#9:closed #10:reverted", ""),  # nothing clears it: its state alone is said
]


@pytest.mark.parametrize(("state", "note", "clears"), LISTS)
def test_s173_32_a_list_of_linked_pull_requests_is_never_what_clears_an_issue(
    state: str, note: str, clears: str
) -> None:
    """In the walk's listing, and in the reading items show gives from the facts: one rule for both"""
    assert cleared_by(state, note) == clears
    found = record(reading(12, state, note))
    assert found["walk"] == "waiting"
    assert found["reason"] == found["clears"] == (f"{state}: {clears}" if clears else state)
    assert found["note"] == note  # the listing keeps the list as the state's note


def test_s173_32_a_note_that_says_what_the_issue_waits_on_is_still_what_clears_it() -> None:
    note = "children 1/2 closed o/r#5:open(child) | #9:merged(part)"
    assert cleared_by("BLOCKED", note) == note
    found = record(reading(12, "BLOCKED", note))
    assert found["clears"] == f"BLOCKED: {note}"


# -- S-173-32: a self-found issue is the maintainer's

SELF_FOUND = item_rules.SELF_FOUND_NOTE


def test_s173_32_the_walk_names_the_maintainer_for_a_candidate_the_found_clause_holds() -> None:
    held = Start("NEEDS_PR", (Hold(Kind.FOUND, f"{REPO}#12", HoldState.OPEN),))
    row = WatchRow("ISSUES_OPEN", REPO, "BLOCKED #12", False, start=((12, held),))
    found = record(reading(12, "BLOCKED", SELF_FOUND), row)
    assert (found["walk"], found["clause"]) == ("held", "found")
    assert (found["own"], found["holder"], found["chain"]) == ("maintainer", "maintainer", [])


def test_s173_32_state_triage_names_the_maintainer_for_a_self_found_issue() -> None:
    row = {"number": 12, "state": "BLOCKED", "title": "t", "note": SELF_FOUND}
    assert printed_json(row, None, False)["holder"] == "maintainer"
    # something else blocks it first: it is held through that, as the walk's first clause says
    assert printed_json({**row, "note": f"o/r#9:open; {SELF_FOUND}"}, None, False)["holder"] == "nobody"


def test_s173_32_the_reading_from_the_facts_names_the_maintainer_too() -> None:
    known = facts_of(node(filed(), IMPLEMENT))
    (found,), _ = derive(list(known.values()), GateRecord(), FOUND_NOW, rules())
    assert (found.item.state, found.own.value) == ("BLOCKED", "maintainer")
    assert chain([found], "o/r")[7].holder.value == "maintainer"


# -- S-173-33: the decision and the page


def test_s173_33_the_page_names_both_cases_and_the_decision() -> None:
    page = " ".join((ROOT / "docs" / "gate-walk.md").read_text(encoding="utf-8").split())
    assert "now labelled `needs-decision` and was updated since its hand" in page
    assert "`needs-decision` came off it at or after its hand" in page
    log = (ROOT / "docs" / "decisions.md").read_text(encoding="utf-8")
    (rule,) = [entry for entry in log.split("\n## ") if "is handed again once its question" in entry.partition("\n")[0]]
    assert f"({rule.partition(':')[0]})" in page
