"""Spec 123: a tick, queue and status --summary read each open item's state from one list query
of labels, updatedAt and blocked-by relations; the labels are reconciled once per sweep"""

import datetime as dt
import json
import re
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill import item_list
from shipmill.cli import _parser, _status, main
from shipmill.errors import ReleaseError
from shipmill.findings import Finding
from shipmill.gate import Action, state_dir
from shipmill.gitrepo import Git
from shipmill.item_list import Blocker, Listed, Listing
from shipmill.item_status import Holder, Kind, Step
from shipmill.label_reconcile import LABELS, Record, Run, save, step
from shipmill.queue import LABELS_CLEARS, from_labels
from shipmill.status_summary import GateState, summarize_labels
from shipmill.status_summary import Holder as LineHolder
from shipmill.walk import (
    CURSOR_OVERLAP,
    HANDED,
    LISTED,
    Changes,
    End,
    Hand,
    Handed,
    Head,
    ListedMark,
    Pick,
    Pull,
    Swept,
    Waited,
    WaitedItem,
    due_items,
    load_listed,
    save_listed,
    walk,
)

from .test_gate import FakeClaude
from .test_gate_walk import INCIDENT, LATER, NEEDS_PR, NOW, SPEC_DUE, WAITING, Source, cfg, tick
from .test_gate_walk import checkout as checkout
from .test_state_labels_gate import Labels
from .test_status_picture import REPO as PICTURE_REPO
from .test_status_picture import host, repo_with_release
from .test_status_summary import NOW as SUMMARY_NOW
from .test_status_summary import SummaryFake, configured, run_summary

T0 = NOW - dt.timedelta(hours=2)  # listed.json's at in the walk tests
BEFORE = T0 - dt.timedelta(hours=1)
AFTER = T0 + dt.timedelta(minutes=30)
RETRY = dt.timedelta(hours=24)
REPO = "romamo/demo"


def item(
    number: int,
    *labels: str,
    updated: dt.datetime = BEFORE,
    pull: bool = False,
    blockers: tuple[Blocker, ...] = (),
) -> Listed:
    return Listed(number, pull, f"item {number}", updated, frozenset(labels), blockers)


def listing(*items: Listed) -> Listing:
    return Listing({i.number: i for i in items})


@dataclass
class Listed4(Source):
    """A state read that can list the open items, as WatchState does (spec 123)"""

    listed: Listing = field(default_factory=lambda: Listing({}))

    def listing(self) -> Listing:
        self.reads.append("list")
        return self.listed


# -- the list read


def node(
    number: int, updated: str = "2026-10-27T10:00:00Z", labels: tuple[str, ...] = (), **extra: Any
) -> dict[str, Any]:
    found: dict[str, Any] = {
        "number": number,
        "title": f"item {number}",
        "updatedAt": updated,
        "labels": {"nodes": [{"name": n} for n in labels]},
    }
    return found | extra


def blocked(*nodes: dict[str, Any]) -> dict[str, Any]:
    return {"blockedBy": {"nodes": list(nodes)}}


def blocker_node(number: int, state: str = "OPEN", closed: str | None = None, repo: str = REPO) -> dict[str, Any]:
    return {"number": number, "state": state, "closedAt": closed, "repository": {"nameWithOwner": repo}}


def page(
    issues: list[dict[str, Any]] | None, pulls: list[dict[str, Any]] | None, more: frozenset[str] = frozenset()
) -> dict[str, Any]:
    repo: dict[str, Any] = {}
    for name, nodes in (("issues", issues), ("pulls", pulls)):
        if nodes is not None:
            info = {"hasNextPage": name in more, "endCursor": f"c-{name}" if name in more else None}
            repo[name] = {"pageInfo": info, "nodes": nodes}
    return {"data": {"repository": repo}}


@dataclass
class Pages:
    answers: list[dict[str, Any]]
    queries: list[str] = field(default_factory=list)

    def __call__(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        assert variables == {"owner": "romamo", "name": "demo"}
        self.queries.append(query)
        return self.answers.pop(0)


def test_s123_1_the_list_read_is_one_paged_query_of_issues_and_pulls_with_labels_and_blockers() -> None:
    first = page(
        [node(4, labels=("holder:agent",), **blocked(blocker_node(2, "CLOSED", "2026-10-27T09:00:00Z")))],
        [node(3, labels=("holder:maintainer",))],
        more=frozenset({"issues"}),
    )
    second = page([node(5, **blocked())], None)
    pages = Pages([first, second])
    found = item_list.read(REPO, pages)
    assert sorted(found.items) == [3, 4, 5]
    assert len(pages.queries) == 2
    for wanted in (
        "issues(states: OPEN, first: 100)",
        "pullRequests(states: OPEN, first: 100)",
        "updatedAt",
        "labels(first: 50)",
        "blockedBy(first: 20)",
        "closedAt",
        "nameWithOwner",
    ):
        assert wanted in pages.queries[0]
    # the next page asks only for the connection that has more, from its cursor
    assert 'issues(states: OPEN, first: 100, after: "c-issues")' in pages.queries[1]
    assert "pullRequests" not in pages.queries[1]
    four = found.items[4]
    assert four.blockers == (Blocker(REPO, 2, True, dt.datetime(2026, 10, 27, 9, 0, tzinfo=dt.UTC)),)
    assert found.items[3].pull and not four.pull and four.title == "item 4"
    assert four.updated == dt.datetime(2026, 10, 27, 10, 0, tzinfo=dt.UTC)


@pytest.mark.parametrize(
    "bad",
    [
        node(4, updated="yesterday", **blocked()),
        node(4, updated="2026-10-27T10:00:00", **blocked()),
        {**node(4, **blocked()), "number": True},
        {**node(4, **blocked()), "labels": {"nodes": [{"name": 1}]}},
        node(4),  # an issue without its blockedBy
        node(4, **blocked(blocker_node(2, "MERGED"))),
        node(4, **blocked(blocker_node(2, "CLOSED"))),  # closed with no closedAt
        node(4, **blocked(blocker_node(2, repo="demo"))),
    ],
)
def test_s123_1_a_page_of_another_shape_is_refused(bad: dict[str, Any]) -> None:
    with pytest.raises(ReleaseError, match="the open items' list can't be read"):
        item_list.read(REPO, Pages([page([bad], [])]))


def test_s123_1_an_answer_with_no_repository_or_no_page_info_is_refused() -> None:
    with pytest.raises(ReleaseError, match="no repository"):
        item_list.read(REPO, Pages([{"data": None}]))
    with pytest.raises(ReleaseError, match="nodes and pageInfo"):
        item_list.read(REPO, Pages([{"data": {"repository": {"issues": {"nodes": []}, "pulls": {"nodes": []}}}}]))


def test_s123_2_an_items_state_is_its_one_label_of_each_group() -> None:
    one = item(4, "holder:agent", "step:build", "zone:scope", "bug")
    assert (one.holder, one.step, one.zone) == ("agent", "build", "scope")
    none = item(5, "bug")
    assert (none.holder, none.step, none.zone) == (None, None, None)
    several = item(6, "holder:agent", "holder:maintainer", "step:build", "step:land")
    assert (several.holder, several.step) == (None, None)
    closed = Blocker(REPO, 2, True, T0)
    opened = Blocker("other/repo", 9, False, None)
    waiting = item(7, blockers=(closed, opened))
    assert waiting.waits_on == (opened,) and opened.named == "other/repo#9"
    assert waiting.freed(T0) and not waiting.freed(AFTER)


# -- the walk


def walked(source: Listed4, pick: Pick | None, handed: Handed | None = None, questions: int | None = None) -> Any:
    hands = Handed() if handed is None else handed
    return walk(source, Changes("sig"), Swept(NOW, (), None), hands, NOW, RETRY, True, questions=questions, pick=pick)


def mark_of(source: Listed4, at: dt.datetime | None = T0) -> ListedMark | None:
    """listed.json as the last list read left it, every item open then still open"""
    return None if at is None else ListedMark(at, frozenset(source.listed.items))


def pick_of(source: Listed4, at: dt.datetime | None = T0, **keys: Any) -> Pick:
    return Pick(source.listing, mark_of(source, at), **keys)


def test_s123_3_with_no_item_due_the_walk_reads_neither_tier_4_nor_6() -> None:
    source = Listed4({4: [NEEDS_PR], 6: [NEEDS_PR]}, listed=listing(item(7, "holder:agent")))
    found = walked(source, pick_of(source))
    assert source.reads == ["tier 1", "tier 2", "tier 3", "list"]
    assert found.tiers == (1, 2, 3, 5, 7) and found.item is None


def test_s123_3_the_walk_still_hands_an_item_of_a_later_tier() -> None:
    source = Listed4({}, listed=listing(item(7, "holder:agent")))
    swept = Swept(NOW, (SPEC_DUE,), None)  # D-156: PLANS is no gate row, SPEC_DUE a tier 7 one
    found = walk(source, Changes("sig"), swept, Handed(), NOW, RETRY, True, pick=pick_of(source))
    assert found.item == SPEC_DUE and found.tier == 7
    assert "tier 4" not in source.reads and "tier 6" not in source.reads


def test_s123_3_the_list_is_read_once_and_only_by_a_walk_that_reaches_tier_4() -> None:
    source = Listed4({1: [INCIDENT]}, listed=listing(item(7)))
    found = walked(source, pick_of(source))
    assert found.item == INCIDENT and "list" not in source.reads
    source = Listed4({}, listed=listing(item(7, updated=AFTER)))
    walked(source, pick_of(source))
    assert source.reads.count("list") == 1 and "tier 4" in source.reads and "tier 6" in source.reads


@pytest.mark.parametrize(
    ("why", "pick", "items", "hands"),
    [
        ("no listed.json", {"at": None}, [item(7)], {}),
        ("always", {"always": True}, [item(7)], {}),
        ("written on since", {}, [item(7, updated=T0)], {}),
        ("a new pull request", {}, [item(3, pull=True, updated=AFTER)], {}),
        ("a blocker closed since", {}, [item(7, blockers=(Blocker(REPO, 2, True, AFTER),))], {}),
        ("a hand past retry", {}, [item(7)], {"ISSUES NEEDS_PR #7": Hand("s", NOW - RETRY - dt.timedelta(minutes=1))}),
        (
            "an error end past its hold",
            {},
            [item(7)],
            {"VETOED #7": Hand("s", T0, ended=End.ERROR, errors=1, until=AFTER)},
        ),
        ("an idle hand due", {}, [item(7)], {"ISSUES NEEDS_PR #7": Hand("s", NOW - dt.timedelta(days=4), idle=True)}),
        (
            "an idle hand on an unread item",
            {},
            [item(7)],
            {"ISSUES DECIDED #7": Hand("s", T0, idle=True, waits=Waited(REPO, 99))},
        ),
        (
            "an idle hand on an updated item",
            {},
            [item(7)],
            {"ISSUES DECIDED #7": Hand("s", T0, idle=True, waits=Waited(REPO, 98))},
        ),
    ],
)
def test_s123_4_an_item_is_due(why: str, pick: dict[str, Any], items: list[Listed], hands: dict[str, Hand]) -> None:
    source = Listed4({}, listed=listing(*items))
    chosen = Pick(source.listing, mark_of(source, pick.get("at", T0)), always=pick.get("always", False))
    waited = {Waited(REPO, 98): WaitedItem(AFTER, False)}
    assert due_items(source.listed, chosen, Handed(hands), NOW, RETRY, 3, waited) == (items[0].number,), why
    swept = Swept(NOW, (), None)
    read = walk(
        source, Changes("sig"), swept, Handed(hands), NOW, RETRY, True, idle_days=3, waited_read=waited, pick=chosen
    )
    assert "tier 4" in source.reads and "tier 6" in source.reads and 4 in read.tiers and 6 in read.tiers


@pytest.mark.parametrize(
    ("why", "items", "hands", "written"),
    [
        ("written on before", [item(7, updated=T0 - dt.timedelta(seconds=1))], {}, {}),
        ("the reconcile's own write", [item(7, updated=AFTER)], {}, {7: AFTER}),
        (
            "a blocker closed before",
            [item(7, blockers=(Blocker(REPO, 2, True, BEFORE), Blocker(REPO, 3, False, None)))],
            {},
            {},
        ),
        ("a hand within retry", [item(7)], {"ISSUES NEEDS_PR #7": Hand("s", NOW - dt.timedelta(hours=1))}, {}),
        (
            "an idle hand not due",
            [item(7)],
            {"ISSUES NEEDS_PR #7": Hand("s", NOW - dt.timedelta(days=1), idle=True)},
            {},
        ),
        ("a tier 3 hand", [item(7)], {"PRS_OPEN #7": Hand("s", NOW - RETRY * 2)}, {}),
        ("a closed item's hand", [item(7)], {"ISSUES NEEDS_PR #8": Hand("s", NOW - RETRY * 2)}, {}),
    ],
)
def test_s123_4_an_item_is_not_due(
    why: str, items: list[Listed], hands: dict[str, Hand], written: dict[int, dt.datetime]
) -> None:
    source = Listed4({}, listed=listing(*items))
    found = due_items(source.listed, Pick(source.listing, mark_of(source), written), Handed(hands), NOW, RETRY, 3, {})
    assert found == (), why


def test_s123_4_an_item_closed_since_the_last_read_is_due() -> None:
    source = Listed4({}, listed=listing(item(7)))
    closed = Pick(source.listing, ListedMark(T0, frozenset({7, 8})))  # #8 was open then
    assert due_items(source.listed, closed, Handed(), NOW, RETRY, 3, {}) == (8,)
    walked(source, closed)
    assert "tier 4" in source.reads and "tier 6" in source.reads


def test_s123_4_a_hand_by_fingerprint_past_retry_makes_the_walk_read_both_tiers() -> None:
    source = Listed4({}, listed=listing(item(7)))
    walked(source, pick_of(source), Handed({"f" * 16: Hand("s", NOW - RETRY * 2)}))
    assert "tier 4" in source.reads and "tier 6" in source.reads
    within = Listed4({}, listed=listing(item(7)))
    walked(within, pick_of(within), Handed({"f" * 16: Hand("s", NOW - dt.timedelta(hours=1))}))
    assert "tier 6" not in within.reads


def test_s123_5_a_skip_keeps_the_hands_of_open_items_and_their_idle_marks() -> None:
    idle = Hand("s", NOW - dt.timedelta(days=1), idle=True)
    hands = Handed({"ISSUES NEEDS_PR #7": idle, "ISSUES NEW #8": Hand("s", NOW - dt.timedelta(hours=1), idle=True)})
    source = Listed4({}, listed=listing(item(7)))  # #8 is no longer open
    found = walked(source, pick_of(source), hands)
    assert found.kept == frozenset({"ISSUES NEEDS_PR #7"})
    assert set(found.handed.hands) == {"ISSUES NEEDS_PR #7"}  # #8's idle hand went with its item
    assert found.handed.hands["ISSUES NEEDS_PR #7"].idle
    assert found.listed == frozenset({7})


def test_s123_5_a_skip_keeps_a_tier_6_hand_by_fingerprint(checkout: Git) -> None:
    spec = Finding("ISSUES", "docs/specs/1-x.md", "SPEC_UNSPLIT S-001 x (docs/specs/1-x.md)", True, (), "triage")
    source = Listed4({6: [spec]}, listed=listing(item(7)))
    claude = FakeClaude()
    first = tick(checkout, source, agents=cfg(state_labels=True), claude=claude)
    assert first.action is Action.LAUNCH and first.work == (spec,)
    handed = json.loads((state_dir(checkout) / HANDED).read_text(encoding="utf-8"))
    (state_dir(checkout) / "gate.json").unlink()  # the session ended
    save_listed(state_dir(checkout) / LISTED, ListedMark(T0, frozenset({7})))
    source.reads.clear()
    source.signature = "moved"
    tick(checkout, source, LATER, agents=cfg(state_labels=True), claude=claude)
    assert "tier 6" not in source.reads
    assert json.loads((state_dir(checkout) / HANDED).read_text(encoding="utf-8")).keys() == handed.keys()


def test_s123_5_at_the_questions_limit_a_skip_counts_the_labelled_items_and_holds_no_build_row() -> None:
    source = Listed4({6: [NEEDS_PR]}, listed=listing(item(8, "needs-decision"), item(9, "needs-decision"), item(7)))
    found = walked(source, pick_of(source), questions=2)
    assert found.questions is not None and found.questions.waiting == (8, 9) and found.questions.held == ()
    below = Listed4({}, listed=listing(item(8, "needs-decision")))
    assert walked(below, pick_of(below), questions=2).questions is None


def test_s123_5_a_tick_that_skips_keeps_its_hands_in_handed_json(checkout: Git) -> None:
    source = Listed4({6: [NEEDS_PR]}, listed=listing(item(7, "holder:agent")))
    claude = FakeClaude()
    first = tick(checkout, source, agents=cfg(state_labels=True), claude=claude)  # no listed.json: reads
    assert first.action is Action.LAUNCH and first.work == (NEEDS_PR,)
    (state_dir(checkout) / "gate.json").unlink()  # the session ended
    save_listed(state_dir(checkout) / LISTED, ListedMark(T0, frozenset({7})))  # a walk since handed none
    source.reads.clear()
    source.signature = "moved"  # a change the walk reads tiers 1 to 3 for, and no item written on
    later = tick(checkout, source, LATER, agents=cfg(state_labels=True), claude=claude)
    assert "tier 6" not in source.reads and "list" in source.reads
    assert later.action is not Action.LAUNCH
    found = json.loads((state_dir(checkout) / HANDED).read_text(encoding="utf-8"))
    assert "ISSUES NEEDS_PR #7" in found  # kept, though the walk read no tier 6 row of it


# -- listed.json


def test_s123_6_a_tick_that_read_both_tiers_writes_listed_json(checkout: Git) -> None:
    source = Listed4({1: []}, listed=listing(item(7)))
    tick(checkout, source, agents=cfg(state_labels=True))
    assert load_listed(state_dir(checkout) / LISTED) == ListedMark(NOW - CURSOR_OVERLAP, frozenset({7}))


def test_s123_6_a_walk_that_hands_from_tier_6_deletes_it_and_the_next_hands_the_rest(checkout: Git) -> None:
    path = state_dir(checkout) / LISTED
    save_listed(path, ListedMark(T0, frozenset({7, 8})))
    new = Finding("ISSUES", REPO, "NEW #8", True, (), "triage")
    source = Listed4({6: [new, NEEDS_PR]}, listed=listing(item(7), item(8, updated=AFTER)))
    claude = FakeClaude()
    first = tick(checkout, source, agents=cfg(state_labels=True), claude=claude)
    assert first.action is Action.LAUNCH and first.work == (new,)
    assert not path.exists()  # #7 is left unhanded, so the next walk reads tier 6 again
    (state_dir(checkout) / "gate.json").unlink()  # the session ended
    source.reads.clear()
    source.signature = "moved"
    later = tick(checkout, source, LATER, agents=cfg(state_labels=True), claude=claude)
    assert "tier 6" in source.reads and later.action is Action.LAUNCH and later.work == (NEEDS_PR,)


def test_s123_6_a_skip_a_stop_before_tier_6_and_a_dry_run_leave_it(checkout: Git) -> None:
    path = state_dir(checkout) / LISTED
    tick(checkout, Listed4({}, listed=listing(item(7))), agents=cfg(state_labels=True), dry_run=True)
    assert not path.exists()
    stopped = Listed4({}, listed=listing(item(4), item(7)))
    stopped.tiers[1] = [INCIDENT]
    save_listed(path, ListedMark(T0, frozenset({4, 7})))
    tick(checkout, stopped, agents=cfg(state_labels=True))  # hands tier 1's incident: no list read
    assert "list" not in stopped.reads and load_listed(path) == ListedMark(T0, frozenset({4, 7}))
    (state_dir(checkout) / "gate.json").unlink()
    tier4 = Listed4({4: [WAITING], 6: []}, listed=listing(item(4), item(7, updated=NOW)), signature="moved")
    tier4.tiers[4] = [Finding("ISSUES", REPO, "DECIDED #4", True, (), "triage")]
    handed = tick(checkout, tier4, LATER, agents=cfg(state_labels=True))  # hands tier 4's DECIDED #4: tier 6 unread
    assert handed.action is Action.LAUNCH and "tier 6" not in tier4.reads
    assert not path.exists()  # it handed an item of tier 4
    (state_dir(checkout) / "gate.json").unlink()
    save_listed(path, ListedMark(T0, frozenset({7})))
    skipped = Listed4({}, listed=listing(item(7, updated=BEFORE)), signature="moved")
    tick(checkout, skipped, LATER + dt.timedelta(minutes=5), agents=cfg(state_labels=True))
    assert "tier 6" not in skipped.reads and load_listed(path) == ListedMark(T0, frozenset({7}))


def test_s123_6_a_malformed_listed_json_fails_naming_its_path(tmp_path: Path) -> None:
    path = tmp_path / LISTED
    assert load_listed(path) is None
    for text in (
        "{",
        "[]",
        '{"at": "2026-10-27T10:00:00Z"}',
        '{"at": "2026-10-27T10:00:00", "open": []}',
        '{"at": "2026-10-27T10:00:00Z", "open": [true]}',
        '{"at": "2026-10-27T10:00:00Z", "open": [0]}',
        '{"at": "2026-10-27T10:00:00Z", "open": [], "more": 1}',
    ):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ReleaseError, match=re.escape(str(path))):
            load_listed(path)


# -- without the key


def test_s123_7_without_the_key_or_from_a_source_with_no_list_the_walk_reads_the_tiers(checkout: Git) -> None:
    source = Listed4({}, listed=listing(item(7)))
    tick(checkout, source, agents=cfg())
    assert "list" not in source.reads and "tier 4" in source.reads and "tier 6" in source.reads
    assert not (state_dir(checkout) / LISTED).exists()
    plain = Source({})  # a source with no list read
    walk(plain, Changes("sig"), Swept(NOW, (), None), Handed(), NOW, RETRY, True)
    assert "tier 4" in plain.reads and "tier 6" in plain.reads


# -- the reconcile, once per sweep


def recorded(git: Git) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((state_dir(git) / LABELS).read_text(encoding="utf-8"))
    return found


def test_s123_8_a_sweep_tick_sets_every_open_items_labels_and_records_what_it_corrected(checkout: Git) -> None:
    labels = Labels(stamps={3: AFTER, 12: AFTER}, wrote=(3, 12))
    decision = tick(
        checkout, Listed4({1: [INCIDENT]}), agents=cfg(state_labels=True), labels=labels
    )  # a first tick sweeps
    assert decision.walk is not None and decision.walk.sweep
    assert labels.asked == 1 and labels.read == [(3, 12)]
    assert decision.labels == Run((3, 12), 2)
    assert recorded(checkout) == {
        "at": NOW.isoformat(),
        "changed": 2,
        "error": None,
        "written": {"3": AFTER.isoformat(), "12": AFTER.isoformat()},
    }


@pytest.mark.parametrize("why", ["no sweep", "dry run", "no key"])
def test_s123_8_a_tick_that_doesnt_sweep_a_dry_run_and_one_without_the_key_reconcile_nothing(
    checkout: Git, why: str
) -> None:
    source = Listed4({1: [INCIDENT]})
    if why == "no sweep":
        tick(checkout, source, agents=cfg(state_labels=True))
        (state_dir(checkout) / "gate.json").unlink()
        source.signature = "moved"
    labels = Labels()
    flags: dict[str, Any] = {"dry_run": True} if why == "dry run" else {}
    when = LATER if why == "no sweep" else NOW
    decision = tick(checkout, source, when, agents=cfg(state_labels=why != "no key"), labels=labels, **flags)
    assert labels.asked == 0 and labels.read == []
    assert decision.labels is None and not (state_dir(checkout) / LABELS).exists()


def test_s123_8_a_failed_reconcile_records_its_error_with_no_written_entries(tmp_path: Path) -> None:
    path = tmp_path / LABELS
    save(path, Record(T0, 1, None, {7: AFTER}))
    found = step(
        path, True, Labels(fail="gh api for the open items' labels failed (exit 75)\nmore"), lambda: True, NOW, False
    )
    error = "gh api for the open items' labels failed (exit 75)"
    assert found == Run((), 0, error)
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "at": NOW.isoformat(),
        "changed": 0,
        "error": error,
        "written": {},
    }
    off = Labels()
    assert step(path, True, off, lambda: False, NOW, False) is None and off.asked == 0


def test_s123_8_the_written_entries_leave_the_reconciles_own_write_out_of_being_due(checkout: Git) -> None:
    source = Listed4({}, listed=listing(item(7, updated=BEFORE)))
    tick(checkout, source, agents=cfg(state_labels=True))  # a first tick: it sweeps and reads both tiers
    written = NOW + dt.timedelta(minutes=1)  # the sweep's reconcile wrote on #7 after the walk's start
    save(state_dir(checkout) / LABELS, Record(NOW, 1, None, {7: written}))
    source.listed, source.signature = listing(item(7, updated=written)), "moved"
    source.reads.clear()
    tick(checkout, source, LATER, agents=cfg(state_labels=True))
    assert "list" in source.reads and "tier 6" not in source.reads
    save(state_dir(checkout) / LABELS, Record(NOW, 1, None, {}))  # without its entry the write is a change
    source.reads.clear()
    source.signature = "moved again"
    tick(checkout, source, LATER + dt.timedelta(minutes=15), agents=cfg(state_labels=True))
    assert "tier 6" in source.reads


@pytest.mark.parametrize("pull", [False, True])
def test_2349_the_reconciles_own_write_leaves_an_idle_hand_idle_and_another_write_wakes_it(pull: bool) -> None:
    handed_at = NOW - RETRY - dt.timedelta(hours=1)  # past retry, so only its being idle keeps it
    head = Head("a" * 40, "SUCCESS")
    hands = Handed({"ISSUES NEEDS_PR #7": Hand("s", handed_at, idle=True, head=head if pull else None)})
    relabelled = handed_at + dt.timedelta(hours=2)  # the reconcile changed #7's labels since the hand

    def walked_with(written: dict[int, dt.datetime]) -> Any:
        source = Listed4({6: [NEEDS_PR]}, listed=listing(item(7, updated=relabelled, pull=pull)))
        if pull:
            source.pulls = {7: Pull(head, relabelled)}
        else:
            source.issued = {7: relabelled}
        pick = pick_of(source, written=written, always=True)  # a sweep tick reads tier 6
        return walk(source, source.changes(None), Swept(NOW, (), None), hands, NOW, RETRY, True, idle_days=3, pick=pick)

    own = walked_with({7: relabelled})
    assert own.item is None, "the reconcile's own write is no change on the subject"
    assert own.handed.hands["ISSUES NEEDS_PR #7"].idle
    other = walked_with({7: relabelled - dt.timedelta(minutes=5)})  # someone wrote after the reconcile
    assert other.item == NEEDS_PR, "a write by anyone else wakes it"


# -- queue and status --summary


LISTED_ITEMS = listing(
    item(4, "holder:agent", "step:build", blockers=(Blocker(REPO, 2, True, T0), Blocker(REPO, 3, False, None))),
    item(5, "holder:maintainer", "step:decide", "zone:scope", "needs-decision"),
    item(6, "bug"),
    item(9, "holder:agent", "step:land", pull=True),
    item(10, "holder:someone"),
)


def test_s123_9_queue_places_each_item_on_its_labels_holder_and_lists_the_unlabelled_apart() -> None:
    found = from_labels(REPO, LISTED_ITEMS)
    assert (found.issues, found.pulls) == (4, 1)
    by = {i.number: i for i in found.items}
    assert set(by) == {4, 5, 9} and found.unlabelled == (6, 10)
    assert (by[4].holder, by[4].step, by[4].kind, by[4].waits_on) == (
        Holder.AGENT,
        Step.BUILD,
        Kind.ISSUE,
        (f"{REPO}#3",),
    )
    assert by[5].why == "labelled holder:maintainer step:decide zone:scope" and by[5].clears == LABELS_CLEARS
    assert by[9].kind is Kind.PULL and by[9].conditions == ()
    record = found.record()
    assert record["schema"] == 1 and record["read"] == "labels" and record["unlabelled"] == [6, 10]
    text = found.text()
    assert "  not labelled yet: #6, #10 (shipmill labels places them)" in text.splitlines()
    assert f"#4 issue: labelled holder:agent step:build (clears: {LABELS_CLEARS})" in text


def test_s123_10_status_summary_folds_the_holder_labels_and_prints_the_unlabelled() -> None:
    summary = summarize_labels(REPO, LISTED_ITEMS, GateState(False))
    assert summary.split.issues[LineHolder.AGENT] == (4,) and summary.split.pulls[LineHolder.AGENT] == (9,)
    assert summary.split.issues[LineHolder.MAINTAINER] == (5,) and summary.split.unlabelled == ((6, 10), ())
    record = json.loads(json.dumps(summary.record(NOW)))
    assert record["split"]["unlabelled"] == {"issues": [6, 10], "pulls": []}
    assert record["totals"] == {"issues": 4, "pulls": 1}
    lines = summary.text(NOW).splitlines()
    assert lines[-1].split() == ["not", "labelled", "2", "issues"]


# -- the commands


class ListFake(SummaryFake):
    """SummaryFake's reads, plus the open items' list: issue #4 an agent holds, #5 unlabelled,
    and pull request #9 the maintainer holds"""

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["gh", "api", "graphql"] and "issues(states: OPEN" in cmd[4]:
            self.seen.append(cmd)
            issues = [node(4, labels=("holder:agent", "step:build"), **blocked()), node(5, **blocked())]
            answer = page(issues, [node(9, labels=("holder:maintainer", "step:land"))])
            return subprocess.CompletedProcess(cmd, 0, json.dumps(answer), "")
        return super().__call__(cmd)


def labelled(root: Path) -> Path:
    config = root / ".github" / "shipmill.toml"
    config.write_text(config.read_text(encoding="utf-8").replace("[agents]\n", "[agents]\nstate_labels = true\n"))
    return root


def state_reads(fake: SummaryFake) -> list[str]:
    return [Path(c[1]).name for c in fake.seen if len(c) > 1 and c[1].endswith(".py")]


def test_s123_9_queue_reads_the_list_and_not_the_repos_facts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = labelled(configured(repo_with_release(tmp_path / "repo")))
    fake = ListFake()
    code = main(["--repo", str(root), "queue", "--json"], state=fake, login=host)
    found = json.loads(capsys.readouterr().out)
    assert code == 0 and state_reads(fake) == []  # no watch_state.py, no triage_state.py
    assert found["schema"] == 1 and found["read"] == "labels" and found["unlabelled"] == [5]
    assert found["split"]["agent"] == {"issues": [4], "pulls": []}
    assert found["split"]["maintainer"] == {"issues": [], "pulls": [9]}
    assert [i["step_kind"] for i in found["items"]] == ["build", "land"]


def test_s123_9_queue_from_the_labels_keeps_the_questions_limit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = labelled(configured(repo_with_release(tmp_path / "repo")))
    config = root / ".github" / "shipmill.toml"
    config.write_text(config.read_text(encoding="utf-8").replace("[agents]\n", "[agents]\nquestions = 1\n"))
    code = main(["--repo", str(root), "queue", "--json"], state=ListFake(), login=host)
    found = json.loads(capsys.readouterr().out)
    assert code == 0 and found["read"] == "labels"
    assert found["questions"] == {"limit": 1, "waiting": 0, "free": 0}  # S-120-10, counted from the labels
    labels = from_labels(REPO, LISTED_ITEMS, 1)
    assert labels.questions is not None and labels.questions.waiting == 1  # #5 carries needs-decision
    assert "  questions: 1 waits on your answer" in labels.text()


def test_s123_9_queue_full_reads_the_facts_and_says_so(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = labelled(configured(repo_with_release(tmp_path / "repo")))
    fake = ListFake()
    code = main(["--repo", str(root), "queue", "--full", "--json"], state=fake, login=host)
    found = json.loads(capsys.readouterr().out)
    assert code == 0 and "watch_state.py" in state_reads(fake) and found["read"] == "full"
    assert "unlabelled" not in found
    plain = configured(repo_with_release(tmp_path / "plain"))  # without the key: as before, no read key
    main(["--repo", str(plain), "queue", "--json"], state=ListFake(), login=host)
    assert "read" not in json.loads(capsys.readouterr().out)


def test_s123_10_status_summary_reads_the_list_and_not_watch_state(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = labelled(configured(repo_with_release(tmp_path / "repo")))
    code, out, fake = run_summary(root, capsys, fake=ListFake(), now=SUMMARY_NOW)
    assert code == 0 and state_reads(fake) == []
    lines = out.splitlines()
    assert lines[0] == f"{PICTURE_REPO}: 2 open issues, 1 pull request"
    assert lines[-1].split() == ["not", "labelled", "1", "issue"]
    assert "last landed #8" in out  # the default branch's last landed pull request is read beside it
    code, out, fake = run_summary(root, capsys, "--full", fake=ListFake(), now=SUMMARY_NOW)
    assert code == 0 and "watch_state.py" in state_reads(fake) and "not labelled" not in out


def test_s123_10_full_goes_with_summary(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = labelled(configured(repo_with_release(tmp_path / "repo")))
    with pytest.raises(ReleaseError, match="--full goes with --summary"):
        _status(root, _parser().parse_args(["--repo", str(root), "status", "--full"]), ListFake(), None, None, host)  # type: ignore[arg-type]


def test_s123_11_install_md_says_what_state_labels_switches() -> None:
    text = (Path(__file__).parent.parent / "docs" / "install.md").read_text(encoding="utf-8")
    section = text[text.index("With `state_labels = true`") :]
    for said in ("listed.json", "tiers 4 and 6", "sweep_hours", "$CR queue", "$CR status --summary", "--full"):
        assert said in section, said
