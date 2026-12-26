"""Spec 092 (#2244): the change check reads the items open pull requests depend on (S-160-23),
with the items idle hands wait on, so a pull request parked on another repo's item wakes when
that item changes (S-092-17, S-092-18)"""

import datetime as dt
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.gate_records import Hand, Handed, Head, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.walk_records import CURSOR_OVERLAP
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.gate import Action, held_items, state_dir, watch_state
from shipmill.host.git import Git
from shipmill.model import ItemRef, Kind
from shipmill.reconcile.state_read import StateRead
from shipmill.store.gate_records import save_handed

from .test_gate import checkout
from .test_gate_walk import LATER, NOW, REPO, Source, cfg, handed, tick
from .test_shipmill_link import no_comments
from .test_shipmill_link import pr as listed_pr
from .test_status_comment_readers import BOT
from .test_watch_gate_idle import ws

__all__ = ["checkout", "ws"]  # the fixtures, imported for the tests below

SHA = "a" * 40
HEAD = Head(SHA, "SUCCESS")
BEFORE = NOW - dt.timedelta(hours=25)  # a hand past retry_hours (24)
UPSTREAM = ItemRef("o/lib", 12)  # the component repo's item the parked pull request names
OWN = ItemRef(REPO, 40)  # an issue of the gate's own repo
PARKED = Finding("PRS_PARKED", REPO, "WAITS_ON #4 (o/lib#12)", False)
OPENED = Finding("PRS_OPEN", REPO, "#4", False, ((4, SHA),), "land")
CURSOR_AT = NOW - CURSOR_OVERLAP  # the first tick's cursor


def pr(number: int, depends: tuple[str, ...] = (), draft: bool = False, fork: bool = False) -> dict[str, Any]:
    """An open pull request as the change check's known.json lists it, with what it depends on"""
    return {**listed_pr(number, depends, draft), "isCrossRepository": fork}


@dataclass
class Bodies(Source):
    """A state read whose change check lists these open pull requests, with their bodies"""

    prs: list[dict[str, Any]] = field(default_factory=list)

    def changes(self, since: dt.datetime | None) -> Changes:
        self.reads.append("changes")
        pulls = {int(p["number"]): Pull(HEAD, BEFORE - dt.timedelta(hours=1)) for p in self.prs}
        return Changes(self.signature, self.updated, tag=self.tag, known={"prs": list(self.prs)}, pulls=pulls)


def known(*prs: dict[str, Any]) -> Changes:
    return Changes("sig", known={"prs": list(prs)}, pulls={int(p["number"]): Pull(HEAD, BEFORE) for p in prs})


def first(git: Git, source: Bodies) -> None:
    """A first tick, which walks (no cursor yet) and leaves the cursor at CURSOR_AT"""
    tick(git, source, NOW, cfg(sweep_hours=48))
    source.reads.clear()


# -- S-092-17: what the change check reads


def test_s092_17_the_change_check_reads_the_items_open_pull_requests_depends_on_lines_name() -> None:
    changes = known(
        pr(4, ("o/lib#12", f"{REPO}#40", "x/y#7")),
        pr(5, ("o/lib#12",)),  # named twice, read once
        pr(6, ("o/lib#13",), draft=True),
        pr(7, ("o/lib#14",), fork=True),  # an outsider's text (D-16)
        pr(10, (f"{REPO}#11", "ROMAMO/demo#4")),  # open pull requests the query lists
        pr(11, ("o_x/r#1",)),  # a name no GitHub repo can have
    )
    assert held_items(changes, REPO) == [ItemRef("o/lib", 12), ItemRef(REPO, 40), ItemRef("x/y", 7)]


def test_s092_17_a_source_reading_no_pull_requests_names_no_item() -> None:
    assert held_items(Changes("rows", forced=True), REPO) == []


def test_s092_17_no_such_query_without_waits_or_a_pull_request_naming_an_item(checkout: Git) -> None:
    source = Bodies({3: [PARKED]}, prs=[pr(4), pr(6, ("o/lib#13",), draft=True), pr(7, (f"{REPO}#6",))])
    first(checkout, source)
    assert tick(checkout, source, LATER, cfg(sweep_hours=48)).action is Action.QUIET
    assert source.reads == ["changes"]


def test_s092_17_one_read_for_both_the_waits_and_the_depends_on_items(checkout: Git) -> None:
    waits = ItemRef("o/r", 5)
    idle = {"PRS_OPEN #3": Hand(GateSession("s0"), BEFORE, HEAD, idle=True, waits=waits)}
    save_handed(state_dir(checkout) / "handed.json", Handed(idle))
    prs = [pr(3), pr(4, ("o/lib#12",))]
    source = Bodies({3: [Finding("PRS_OPEN", REPO, "#3", False, ((3, SHA),), "land"), PARKED]}, prs=prs)
    source.named[3] = waits
    source.items |= {waits: WaitedItem(BEFORE, False), UPSTREAM: WaitedItem(BEFORE, False)}
    first(checkout, source)
    assert tick(checkout, source, LATER, cfg(sweep_hours=48)).action is Action.QUIET
    assert source.reads == ["changes", "waited items o/lib#12 o/r#5"]


def test_s092_17_the_gate_reads_100_items_in_one_query_and_101_in_two(checkout: Git) -> None:
    calls: list[list[str]] = []

    def gh(cmd: list[str], workspace: Path) -> str:
        calls.append(cmd)
        return json.dumps({"data": {}})

    read = watch_state(REPO, checkout.root, StateRead(), state_dir(checkout), NOW, gh)
    items = [ItemRef("o/r", n) for n in range(1, 61)] + [ItemRef("o/lib", n) for n in range(1, 41)]
    read.waited_items(items)
    assert len(calls) == 1
    read.waited_items([*items, ItemRef("o/lib", 41)])
    assert len(calls) == 3


# -- S-092-18: an item updated after the cursor wakes the parked pull request


@pytest.mark.parametrize("item", [UPSTREAM, OWN], ids=["another-repo", "own-issue-closed-by-hand"])
def test_s092_18_an_item_updated_after_the_cursor_walks_and_reads_tier_3(checkout: Git, item: ItemRef) -> None:
    named = "o/lib#12" if item == UPSTREAM else f"{REPO}#40"
    parked = Finding("PRS_PARKED", REPO, f"WAITS_ON #4 ({item})", False)
    source = Bodies({3: [parked]}, prs=[pr(4, (named,))])
    source.items[item] = WaitedItem(CURSOR_AT - dt.timedelta(hours=1), False)
    first(checkout, source)
    source.items[item] = WaitedItem(CURSOR_AT + dt.timedelta(minutes=5), True)  # closed since the cursor
    source.tiers[3] = [OPENED]  # tier 3 reads its only hold closed
    decision = tick(checkout, source, LATER, cfg(sweep_hours=48))
    assert decision.action is Action.LAUNCH
    assert source.reads[:2] == ["changes", f"waited items {item}"] and "tier 3" in source.reads
    assert "PRS_OPEN #4" in handed(checkout)


@pytest.mark.parametrize(
    "answer",
    [WaitedItem(CURSOR_AT - dt.timedelta(minutes=1), True), None],
    ids=["not-updated-since-the-cursor", "answered-null"],
)
def test_s092_18_an_item_not_updated_since_the_cursor_or_answered_null_reads_quiet(
    checkout: Git, answer: WaitedItem | None
) -> None:
    source = Bodies({3: [PARKED]}, prs=[pr(4, ("o/lib#12",))])
    if answer is not None:
        source.items[UPSTREAM] = answer
    first(checkout, source)
    assert tick(checkout, source, LATER, cfg(sweep_hours=48)).action is Action.QUIET
    assert source.reads == ["changes", "waited items o/lib#12"]


def test_s092_18_tier_3_reads_a_pull_request_whose_only_hold_closed_as_prs_open(ws: ModuleType) -> None:
    def states(closed: str) -> Any:
        def read(refs: set[Any]) -> Mapping[Any, str]:
            return dict.fromkeys(refs, closed)

        return read

    prs = [listed_pr(4, ("o/lib#12",))]
    rows = {r.state: r.detail for r in ws.intake(REPO, 0, "", prs, no_comments, BOT, hold_states=states("OPEN"))}
    assert rows == {"PRS_PARKED": "WAITS_ON #4 (o/lib#12)"}
    rows = {r.state: r.detail for r in ws.intake(REPO, 0, "", prs, no_comments, BOT, hold_states=states("CLOSED"))}
    assert rows == {"PRS_OPEN": "#4"}


# -- S-092-19, S-092-20: an open issue whose linked issue closed after the cursor wakes (#2457)

BLOCKED_39 = {
    "number": 39,
    "state": "BLOCKED",
    "note": f"{REPO}#40:open",
    "links": [40],
    "updated": "2026-10-27T10:00:00Z",
}
UNBLOCKED = Finding("ISSUES", REPO, "UNBLOCKED #39", True, (), "triage")


@dataclass
class Closing(Bodies):
    """A state read whose change check lists these issues of the repo closed, or touched while
    closed, since the cursor"""

    closed: tuple[int, ...] = ()

    def changes(self, since: dt.datetime | None) -> Changes:
        self.reads.append("changes")
        return Changes(self.signature, self.updated, self.asked, self.tag, closed=self.closed)


def kept(git: Git, readings: Mapping[str, object] | None) -> None:
    """snapshot.json with tier 6's kept readings by number, as triage_state.py --patch writes them"""
    data: dict[str, object] = {"at": NOW.isoformat(), "flags": [], "rows": []}
    if readings is not None:
        data["triage"] = dict(readings)
    (state_dir(git) / "snapshot.json").write_text(json.dumps(data), encoding="utf-8")


def test_s092_19_an_issue_closed_after_the_cursor_that_a_kept_reading_links_walks_tier_6(checkout: Git) -> None:
    source = Closing({6: []})
    first(checkout, source)
    kept(checkout, {"39": BLOCKED_39})
    source.closed, source.tiers[6] = (40,), [UNBLOCKED]  # romamo/ydtb#40 closed at 07:40Z
    decision = tick(checkout, source, LATER, cfg(sweep_hours=48))
    assert decision.action is Action.LAUNCH
    assert "tier 6" in source.reads
    assert "ISSUES UNBLOCKED #39" in handed(checkout)


@pytest.mark.parametrize(
    ("closed", "readings"),
    [
        ((41,), {"39": BLOCKED_39}),  # no kept reading links #41
        ((), {"39": BLOCKED_39}),  # #40 closed before the cursor: the change check lists none
        ((40,), None),  # a snapshot without tier 6's readings
        ((40,), {"39": {**BLOCKED_39, "links": "40"}}),  # a malformed reading: a cache, read as none (N-2)
    ],
    ids=["unlinked", "closed-before-the-cursor", "no-readings", "malformed"],
)
def test_s092_20_a_closed_issue_no_kept_reading_links_reads_quiet(
    checkout: Git, closed: tuple[int, ...], readings: Mapping[str, object] | None
) -> None:
    source = Closing({6: []})
    first(checkout, source)
    kept(checkout, readings)
    source.closed, source.tiers[6] = closed, [UNBLOCKED]
    assert tick(checkout, source, LATER, cfg(sweep_hours=48)).action is Action.QUIET
    assert source.reads == ["changes"]


def test_s092_20_no_snapshot_reads_quiet(checkout: Git) -> None:
    source = Closing({6: []})
    first(checkout, source)
    (state_dir(checkout) / "snapshot.json").unlink(missing_ok=True)
    source.closed = (40,)
    assert tick(checkout, source, LATER, cfg(sweep_hours=48)).action is Action.QUIET


def test_s092_19_with_state_labels_the_wake_reads_tier_6_though_no_listed_item_is_due(checkout: Git) -> None:
    # review of #2457: spec 123's list read names no item due when #39's hold is a Depends on
    # line alone (no native blocked-by), and the walk would skip tier 6 and lose the wake
    from shipmill.domain.gate.walk_records import ListedMark
    from shipmill.item_list import Listed, Listing
    from shipmill.model import Labels
    from shipmill.store.walk_records import LISTED, save_listed

    @dataclass
    class Listing39(Closing):
        def listing(self) -> Listing:
            self.reads.append("list")
            return Listing({39: Listed(39, Kind.ISSUE, "parked", CURSOR_AT - dt.timedelta(hours=1), Labels())})

    source = Listing39({6: []})
    tick(checkout, source, NOW, cfg(sweep_hours=48, state_labels=True))
    source.reads.clear()
    kept(checkout, {"39": BLOCKED_39})
    save_listed(state_dir(checkout) / LISTED, ListedMark(CURSOR_AT, frozenset({39})))  # #39 listed, unchanged since
    source.closed, source.tiers[6] = (40,), [UNBLOCKED]
    decision = tick(checkout, source, LATER, cfg(sweep_hours=48, state_labels=True))
    assert "tier 6" in source.reads
    assert decision.action is Action.LAUNCH
