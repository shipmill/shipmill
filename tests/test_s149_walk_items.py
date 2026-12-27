"""Spec 149 (#2839): every open item's record carries its last activity, title and clause; goal
plans waiting on the maintainer are records; the listing and a walking tick carry `next`; every
tick writes `items` from its own reads; and the listing's text groups by the placed holder"""

import ast
import datetime as dt
import json
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from typing import Any

from shipmill import model
from shipmill.autonomy import Autonomy
from shipmill.domain.gate.gate_records import Action, End, Hand
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.listing import Verdicts
from shipmill.domain.gate.tick_items import NO_WALK, still_items, tick_items
from shipmill.domain.gate.walk_order import KINDS as TIERS
from shipmill.domain.gate.walk_order import PLAN_ROWS
from shipmill.domain.gate.walk_records import ListedMark, Snapshot
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.host.git import Git
from shipmill.item_list import Blocker, Listing
from shipmill.item_list import Listed as ListedItem
from shipmill.model import Holder, Kind, Labels, Reading, Walk
from shipmill.store.gate_snapshot import snapshot_of, snapshot_roles
from shipmill.store.walk_records import LISTED, save_listed
from shipmill.views.gate import lines

from .old_tick import tick_lines
from .test_gate_not_taken import FLAGS as TICK_FLAGS
from .test_gate_not_taken import LISTED_ISSUES, WAITING, keep, tick_json
from .test_gate_walk import LATER, NOW, REPO, Source, cfg, tick
from .test_gate_walk import checkout as checkout
from .test_s141_listing import AT, FIRST, SHA, by_number, issues, listed, pull, reading, walked
from .test_s149_reading_chain import blocked_behind_a_question
from .test_s149_reading_chain import item as facts
from .test_s149_record_chain import ASKED, BLOCKER, ISSUE, PULL, fixture, listing_of, records
from .test_status_plan_waits import BOT
from .test_watch_goal_states import plan, spec106_lines
from .test_watch_goal_states import ws as ws

SRC = Path(model.__file__).parent
LISTING = ("domain/gate/listing.py", "domain/gate/tick_items.py")
PLACED = ("holder", "own", "chain", "root", "clears")
PLAN = 60  # a goal plan waiting on the maintainer's accept
ANSWER_BY = "2026-12-01"
PLAN_ROWS_READ = [
    Finding("PLAN_OPEN", REPO, f"#{PLAN}", False, (), "answer the goal plan"),
    Finding("PLAN_STATE", REPO, f"#{PLAN} PLAN_OPEN answer_by={ANSWER_BY}", False),
]
AGENTS_PULL = 13  # an agent's pull request, handed, that S-149-9's issue waits on beside its blocker
HANDED_PULL = Finding("PRS_OPEN", REPO, f"#{AGENTS_PULL}", False, ((AGENTS_PULL, SHA),), None)


def snapshot(triage: dict[int, dict[str, Any]], flags: tuple[str, ...] = ()) -> Snapshot:
    return Snapshot(triage, flags, NOW.isoformat())


def items_of(found: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {r["number"]: r for r in json.loads(json.dumps(found["items"]))}


# -- S-149-7


def test_s149_7_each_record_carries_since_and_title(tmp_path: Path) -> None:
    unread = {k: v for k, v in reading(30, "POSTPONED").items() if k != "updated"}
    found = by_number(
        listed(walked(tmp_path, Source({6: [FIRST]}, pulls={3: pull()})), issues(reading(7, "NEW"), unread))
    )
    assert (found[7]["since"], found[7]["title"]) == (NOW.isoformat(), "issue 7")  # its triage_state.py reading's
    assert found[3]["since"] == (NOW - dt.timedelta(days=3)).isoformat()  # the change check's updatedAt
    assert found[3]["title"] is None  # no read the listing makes gives a pull request's title
    assert found[30]["since"] is None  # neither read gives one


def test_s149_7_a_held_candidates_record_carries_its_clause_and_its_own(tmp_path: Path) -> None:
    build = Finding("ISSUES", REPO, "NEEDS_PR #12 #14", True, (), "triage")
    read = Listing(
        {
            12: ListedItem(12, Kind.ISSUE, "t", NOW, Labels(), (Blocker(REPO, 40, False, None),)),
            14: ListedItem(14, Kind.ISSUE, "t", NOW, Labels()),
            40: ListedItem(40, Kind.ISSUE, "t", NOW, Labels()),
        }
    )
    triage = issues(reading(12, "NEEDS_PR"), reading(14, "NEEDS_PR"), reading(40, "NEEDS_DECISION"))
    found = listed(walked(tmp_path, Source({6: [build]}), listing=lambda: read), triage)
    items = by_number(found)
    held = items[12]
    assert (held["walk"], held["clause"]) == ("held", "blocker")
    # a blocker clause gives no holder of its own: own is the waiting one, and the chain places it
    facts_own = next(r for r in found.readings if r.number == 12).item
    assert held["own"] == model.waiting_holder(facts_own, held_by=Holder(held["own"])).value
    assert (held["holder"], held["chain"], held["root"]) == ("maintainer", [40], "#40")
    assert all(r["clause"] is None for n, r in items.items() if n != 12)


def test_s149_7_a_direct_clause_gives_the_reading_its_own_holder(tmp_path: Path) -> None:
    source = Source({4: [ASKED], 6: [Finding("ISSUES", REPO, "NEEDS_PR #12", True, (), "triage")]})
    found = by_number(listed(walked(tmp_path, source, questions=1), {12: reading(12, "NEEDS_PR")}))
    assert (found[12]["clause"], found[12]["own"], found[12]["chain"]) == ("questions", "maintainer", [])


# -- S-149-8


def test_s149_8_the_tier_7_read_prints_the_plans_waiting_on_the_maintainer(ws: ModuleType) -> None:
    rows = ws.plans_open(spec106_lines(), "o/r", BOT)
    assert [(r.state, r.detail) for r in rows] == [
        ("PLAN_OPEN", "#60 #61 #63"),  # #62 reads PLAN_REPLACED: no plan record
        ("PLAN_STATE", "#60 PLAN_OPEN answer_by=2026-12-01; #61 PLAN_OVERDUE answer_by=2026-11-20;"
         " #63 PLAN_OPEN answer_by=2026-12-03"),
    ]  # fmt: skip
    assert not any(r.action or r.json()["agent"] for r in rows)
    assert ws.plans_open(spec106_lines() + plan(70, "PLAN_ACCEPTED", "") + "\n", "o/r", BOT) == rows
    assert set(ws.SWEPT_PLANS) == PLAN_ROWS
    assert not PLAN_ROWS & {kind for kinds in TIERS.values() for kind in kinds}  # rows no tier hands


def test_s149_8_a_plan_is_a_record_on_the_maintainer_in_the_listing(tmp_path: Path) -> None:
    source = Source({}, swept=list(PLAN_ROWS_READ))
    found = listed(walked(tmp_path, source, sweep_now=True), {})
    plan_record = by_number(found)[PLAN]
    assert (plan_record["kind"], plan_record["row"], plan_record["tier"]) == ("issue", "PLAN_OPEN", None)
    assert (plan_record["own"], plan_record["holder"], plan_record["answer_by"]) == (
        "maintainer",
        "maintainer",
        ANSWER_BY,
    )
    assert plan_record["walk"] == "waiting"
    assert found.split()["maintainer"]["issues"] == [PLAN]


def test_s149_8_a_plan_reaches_a_ticks_items_only_when_its_read_reached_tier_7(tmp_path: Path) -> None:
    quiet = walked(tmp_path / "all", Source({}, swept=list(PLAN_ROWS_READ)), sweep_now=True)
    assert quiet.decision.walk is not None and 7 in quiet.decision.walk.tiers and quiet.walked is not None
    reached = items_of(items(quiet).record())
    assert (reached[PLAN]["row"], reached[PLAN]["own"], reached[PLAN]["answer_by"]) == (
        "PLAN_OPEN",
        "maintainer",
        ANSWER_BY,
    )
    assert reached[PLAN]["read_at"] == NOW.isoformat()  # the tick's time for its tier 7 read
    handing = Source({3: [HANDED_PULL]}, swept=list(PLAN_ROWS_READ), pulls={AGENTS_PULL: pull()})
    stopped = walked(tmp_path / "stopped", handing, sweep_now=True)
    assert stopped.decision.walk is not None and 7 not in stopped.decision.walk.tiers
    assert PLAN not in items_of(items(stopped).record())


def test_s149_8_a_plan_another_row_names_first_still_reads_its_plan_row(tmp_path: Path) -> None:
    asked = Finding("NEEDS_DECISION", REPO, f"#{PLAN}", False, (), "answer")
    source = Source({4: [asked]}, swept=list(PLAN_ROWS_READ))
    plan_record = by_number(listed(walked(tmp_path, source, sweep_now=True), {}))[PLAN]  # no reading of #60
    assert (plan_record["row"], plan_record["own"], plan_record["holder"]) == ("PLAN_OPEN", "maintainer", "maintainer")


def items(ticked: Any, triage: dict[int, dict[str, Any]] | None = None) -> Any:
    own = ticked.walked
    assert own is not None
    read = snapshot(triage or {})
    given = (read, snapshot_roles(read), own.pull_waits)
    return tick_items(REPO, own.decided, own.trace, own.changes, *given, own.lands, own.retry, 0, NOW)


# -- S-149-9


def test_s149_9_next_frees_what_moves_behind_the_maintainers_root() -> None:
    readings = blocked_behind_a_question(
        Reading(facts(10, waits_on=(f"acme/widget#{11}",)), own=Holder.POSTPONED, walk=Walk.WAITING, reason="BLOCKED")
    )
    placed = model.chain(readings, "acme/widget")
    found = model.next_of(readings, placed, ())
    assert found.record() == {"takes": [], "frees": [{"root": "#12", "frees": ["#11", "#10"]}]}
    assert found.lines() == ["  next: takes nothing", "  after #12 moves, #11 and #10 move"]


def test_s149_9_the_listing_carries_next_and_prints_it_after_the_decision(tmp_path: Path, checkout: Git) -> None:
    printed = listing_of(tmp_path)
    assert printed["next"] == {"takes": [], "frees": [{"root": f"#{PULL}", "frees": [f"#{BLOCKER}", f"#{ISSUE}"]}]}
    source = Source({3: [HANDED_PULL]}, pulls={AGENTS_PULL: pull()})
    decision = tick(checkout, source, dry_run=True, walk_now=True, verdicts=lambda n, c, b: Verdicts({}))
    assert decision.listing is not None and decision.listing.next.takes == (AGENTS_PULL,)
    lines = tick_lines(decision, None, (), (), True, "holder")
    at = lines.index(f"  next: takes #{AGENTS_PULL}")
    assert lines[:at] == tick_lines(
        replace(decision, listing=None), None, (), (), True, "holder"
    )  # the decision's lines
    assert lines[at + 1].startswith(f"{REPO}: ")  # then the listing


def test_s149_9_the_text_names_what_an_answer_frees(tmp_path: Path) -> None:
    source = Source({4: [ASKED]}, pulls={PULL: pull()})
    found = listed(walked(tmp_path, source), fixture())
    assert f"  after #{PULL} moves, #{BLOCKER} and #{ISSUE} move" in lines(found, "holder")


def two_blockers(with_root: bool) -> tuple[Source, dict[int, dict[str, Any]]]:
    """S-149-3's fixture, the issue waiting on an agent's handed pull request too; with_root False
    closes the maintainer's root, the pull request waiting on the answer"""
    blocked = reading(ISSUE, "BLOCKED")
    blocked["note"] = f"waits on {REPO}#{BLOCKER}:open, {REPO}#{AGENTS_PULL}:open"
    triage = {ISSUE: blocked, BLOCKER: reading(BLOCKER, "IN_PROGRESS", f"#{PULL}:open")}
    pulls = {AGENTS_PULL: pull()} | ({PULL: pull()} if with_root else {})
    return Source({3: [HANDED_PULL], 4: [ASKED] if with_root else []}, pulls=pulls), triage


def test_s149_9_an_issue_with_a_second_blocker_moves_to_the_agent_once_the_root_moves(tmp_path: Path) -> None:
    hands = {f"PRS_OPEN #{AGENTS_PULL}": Hand(GateSession("s1"), AT, ended=End.OK)}
    source, triage = two_blockers(with_root=True)
    found = listed(walked(tmp_path / "before", source, hands), triage)
    assert by_number(found)[AGENTS_PULL]["walk"] == "handed"
    assert found.next.record()["frees"] == [{"root": f"#{PULL}", "frees": [f"#{BLOCKER}", f"#{ISSUE}"]}]
    source, triage = two_blockers(with_root=False)
    after = by_number(listed(walked(tmp_path / "after", source, hands), triage))[ISSUE]
    assert (after["holder"], after["root"], after["chain"]) == ("agent", f"#{AGENTS_PULL}", [AGENTS_PULL])


# -- S-149-10


def test_s149_10_a_walking_tick_writes_items_and_next_beside_not_taken(checkout: Git) -> None:
    from shipmill.roles import resolve

    keep(checkout, WAITING, NOW)
    ran: list[object] = []
    source = Source({3: [HANDED_PULL]}, pulls={AGENTS_PULL: pull()})
    tick(checkout, source, agents=cfg(land=Autonomy.OBSERVE), roles=resolve, verdicts=lambda *a: ran.append(a))
    data = tick_json(checkout)
    assert data["not_taken"]["issues"] == LISTED_ISSUES  # as #2486 writes it
    found = items_of(data)
    assert sorted(found) == sorted([AGENTS_PULL, *(int(n) for n in WAITING)])
    assert all(set(r) >= {"read_at", *PLACED} and not {"verdict", "verdict_error"} & set(r) for r in found.values())
    assert found[AGENTS_PULL]["read_at"] == NOW.isoformat() and found[12]["read_at"] == NOW.isoformat()
    assert all(r["walk"] != "due" for r in found.values())
    assert data["next"] == {"takes": [], "frees": []}  # observe: the tick hands nothing, and no answer frees one
    assert ran == []  # no pr_gate.py run for a tick's items


def test_s149_10_an_item_past_the_one_the_tick_hands_is_not_reached(tmp_path: Path) -> None:
    source = Source({3: [HANDED_PULL], 6: [FIRST]}, pulls={AGENTS_PULL: pull()})
    ticked = walked(tmp_path, source)
    reads = list(source.reads)
    found = items_of(items(ticked, {7: reading(7, "NEW"), 30: reading(30, "POSTPONED")}).record())
    assert source.reads == reads  # the items make no read
    assert (found[AGENTS_PULL]["walk"], found[7]["walk"]) == ("hand", None)
    assert found[7]["reason"] == f"not reached: the tick handed #{AGENTS_PULL}"
    assert (found[30]["walk"], found[30]["reason"]) == ("waiting", "POSTPONED")  # a state no tier hands


def test_s149_10_a_tier_the_list_read_skipped_says_so(tmp_path: Path) -> None:
    save_listed(tmp_path / LISTED, ListedMark(NOW, frozenset({21})))  # read since: nothing is due
    source = Source({4: [], 6: []})
    ticked = walked(tmp_path, source, listing=lambda: Listing({}))
    assert ticked.decision.walk is not None and 4 not in ticked.decision.walk.tiers
    found = items_of(items(ticked, {21: reading(21, "DECIDED")}).record())
    assert (found[21]["walk"], found[21]["reason"]) == (None, "tier 4 skipped by the list read")


def test_s149_10_a_tick_that_didnt_walk_writes_the_issues_of_the_snapshot_alone(checkout: Git) -> None:
    from shipmill.roles import resolve

    source = Source({3: [HANDED_PULL]}, pulls={AGENTS_PULL: pull()})
    agents = cfg(land=Autonomy.OBSERVE)
    tick(checkout, source, agents=agents, roles=resolve)
    keep(checkout, WAITING, LATER)
    quiet = tick(checkout, source, LATER, agents=agents, roles=resolve)
    assert quiet.action is Action.QUIET and quiet.walk is not None and quiet.walk.tiers == ()
    data = tick_json(checkout)
    found = items_of(data)
    assert sorted(found) == sorted(int(n) for n in WAITING)  # the issues alone
    assert all((r["walk"], r["reason"]) == (None, NO_WALK) for r in found.values())
    assert found[12]["own"] == "maintainer" and "next" not in data
    assert data["not_taken"]["issues"] == LISTED_ISSUES


# -- S-149-4


def test_s149_4_the_listing_and_a_walking_tick_place_every_item_both_walked_alike(checkout: Git) -> None:
    triage = {str(n): r for n, r in fixture().items()} | {"7": reading(7, "NEW")}
    keep(checkout, triage, NOW, list(TICK_FLAGS))
    source = Source({4: [ASKED], 6: [FIRST]}, pulls={PULL: pull()})
    dry = tick(checkout, source, dry_run=True, walk_now=True, verdicts=lambda n, c, b: Verdicts({}))
    assert dry.listing is not None
    listing = items_of(dry.listing.record())
    tick(checkout, source)
    ticked = items_of(tick_json(checkout))
    both = [n for n in listing if n in ticked and listing[n]["walk"] is not None and ticked[n]["walk"] is not None]
    assert sorted(both) == sorted([ISSUE, 7, PULL, BLOCKER])
    for n in both:
        assert {k: ticked[n][k] for k in PLACED} == {k: listing[n][k] for k in PLACED}, n


def test_s149_4_no_module_places_a_holder_through_links_but_model_chain() -> None:
    for name in (*LISTING, "commands/gate.py", "domain/gate/item_status.py"):
        tree = ast.parse((SRC / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                called = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
                assert called not in {"placed", "carrier"}, (name, node.lineno)
            if isinstance(node, ast.ImportFrom) and node.module in ("shipmill.model", "shipmill.domain.items.holder"):
                assert not {a.name for a in node.names} & {"placed", "carrier"}, (name, node.lineno)
    walk_calls = {
        node.func.id
        for name in LISTING
        for node in ast.walk(ast.parse((SRC / name).read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert {"chain", "next_of"} <= walk_calls


# -- S-149-11


def test_s149_11_the_holder_view_puts_the_blocked_issue_under_its_placed_holder(tmp_path: Path) -> None:
    source = Source({4: [ASKED]}, pulls={PULL: pull()})
    found = listed(walked(tmp_path, source), fixture())
    text = lines(found, "holder")
    you = text.index("  waits on you")
    following = text[you + 1 :]
    mine = following[: next(i for i, line in enumerate(following) if not line.startswith("    "))]
    line = next(entry for entry in mine if entry.startswith(f"    #{ISSUE} issue"))
    assert line.endswith(f" via #{PULL}")
    tiered = next(entry for entry in lines(found, "tier") if entry.startswith(f"    #{ISSUE} issue"))
    assert tiered.endswith(f" via #{PULL}")
    own = next(entry for entry in text if entry.startswith(f"    #{PULL} pull"))
    assert " via " not in own  # its holder is its own
    assert records(listing_of(tmp_path / "again"))[ISSUE]["holder"] == "maintainer"


def test_s149_10_a_pull_request_in_the_tier_the_tick_handed_in_was_reached(tmp_path: Path) -> None:
    other = 14  # open, in no row: tier 3 was read whole before the tick handed in it
    source = Source({3: [HANDED_PULL]}, pulls={AGENTS_PULL: pull(), other: pull()})
    found = items_of(items(walked(tmp_path, source)).record())
    assert found[other]["reason"] != f"not reached: the tick handed #{AGENTS_PULL}"


def test_s149_10_a_walk_with_room_left_reached_every_tier(tmp_path: Path) -> None:
    source = Source({3: [HANDED_PULL], 6: []}, pulls={AGENTS_PULL: pull()})
    triage = {7: reading(7, "NEW")}
    one = items_of(items(walked(tmp_path / "one", source), triage).record())
    assert one[7]["reason"] == f"not reached: the tick handed #{AGENTS_PULL}"
    roomy = walked(tmp_path / "roomy", source, room=2)
    assert roomy.decision.walk is not None and 7 in roomy.decision.walk.tiers
    assert not items_of(items(roomy, triage).record())[7]["reason"].startswith("not reached")


def test_s149_10_a_snapshot_reading_this_release_cant_parse_leaves_the_items_unread(tmp_path: Path) -> None:
    path = tmp_path / "snapshot.json"
    unread = {k: v for k, v in reading(7, "NEW").items() if k != "note"}
    path.write_text(json.dumps({"flags": [], "triage": {"7": unread}, "read": NOW.isoformat()}), encoding="utf-8")
    assert snapshot_of(path) is None and still_items(REPO, None, None) is None
    path.write_text(json.dumps({"flags": [], "triage": {"7": reading(7, "NEW")}, "read": NOW.isoformat()}), "utf-8")
    assert snapshot_of(path) is not None


def test_s149_10_a_quiet_tick_over_an_unreadable_snapshot_still_writes_not_taken(checkout: Git) -> None:
    from shipmill.roles import resolve

    source = Source({3: [HANDED_PULL]}, pulls={AGENTS_PULL: pull()})
    agents = cfg(land=Autonomy.OBSERVE)
    tick(checkout, source, agents=agents, roles=resolve)
    broken = {n: {k: v for k, v in r.items() if k != "note"} for n, r in WAITING.items()}
    keep(checkout, broken, LATER)
    quiet = tick(checkout, source, LATER, agents=agents, roles=resolve)
    assert quiet.action is Action.QUIET
    data = tick_json(checkout)
    assert "items" not in data and "next" not in data
