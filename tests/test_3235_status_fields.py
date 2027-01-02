"""#3235: `shipmill status` gives each open item its place, its title and its step, and the releases, as fields, so a
script builds the summary from them with no regular expression and no further read"""

import json
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.domain.gate.gate_records import TickRecord
from shipmill.domain.gate.status_report import Releases, TakenBy, Work, WorkKind
from shipmill.domain.gate.tick_items import ITEMS
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import MergeState
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.listing import Listing
from shipmill.domain.reference import ItemRef
from shipmill.ops.status_report import Issue, Pull, report
from shipmill.policy.agents import Login
from shipmill.store.gate_records import TICK, save_tick
from shipmill.store.kept_report import REPORT, load_report, save_report

from .status_said import lines, steps
from .test_3843_status_from_kept import GATED, HOUR, REPORT_READ, gate_here, listed, no_live, unlisted
from .test_3967_status_answer import where
from .test_s169_status import NOW, OPEN, VERSION, Reads, checkout, host, shipmill
from .test_status_picture import REPO, facts


def ref(number: int) -> ItemRef:
    return ItemRef(REPO, number)


def pull(number: int, **more: object) -> Pull:
    return replace(Pull(number, False, MergeState.CLEAN, "main", title=f"pull {number}"), **more)  # type: ignore[arg-type]


# -- the items ---------------------------------------------------------------------------------------------


# proves: S-009-37
def test_s009_32_an_issue_has_its_title_and_the_step_its_state_asks_for() -> None:
    held = "self-found, held until the maintainer accepts it"
    found = report(
        facts(
            issues=[
                Issue(4, "NEW", title="four", holder=Holder.AGENT),
                Issue(5, "BLOCKED", note=held, title="five", holder=Holder.MAINTAINER),
                Issue(6, "NEEDS_PR", note="#9:merged(part)", title="six", holder=Holder.AGENT),
                Issue(3, "VERIFY_CLOSED", title="three", holder=Holder.AGENT),
            ]
        )
    )
    assert steps(found) == [("accept", f"{REPO}#5", "shipmill decision note 5 --by <login> --accept")]
    assert [s.title for s in found.waits_on_you.items] == ["five"]
    assert {work.ref: work for work in found.next.items} == {
        ref(4): Work(ref(4), "four", WorkKind.TRIAGE, TakenBy.GATE),
        ref(6): Work(ref(6), "six", WorkKind.BUILD, TakenBy.GATE),
        ref(3): Work(ref(3), "three", WorkKind.VERIFY, TakenBy.GATE),  # a person's item closed, its `## Check` not run
    }


# proves: S-009-37
def test_s009_32_an_item_names_what_it_waits_on_and_the_step_on_that_one_frees_it() -> None:
    found = report(
        facts(
            issues=[
                Issue(5, "NEEDS_DECISION", holder=Holder.MAINTAINER),
                Issue(6, "BLOCKED", note=f"{REPO}#5:open", holder=Holder.NOBODY, blocked_by=(ref(5),)),
                Issue(7, "BLOCKED", note=f"{REPO}#99:open", holder=Holder.NOBODY, blocked_by=(ref(99),)),
            ]
        )
    )
    assert where(found) == {5: "you answer", 6: f"item {REPO}#5", 7: f"item {REPO}#99"}
    assert [(s.ref, s.frees) for s in found.waits_on_you.items] == [(ref(5), 1)]


# proves: S-009-37
def test_s009_32_a_pull_request_is_placed_by_the_row_that_names_it() -> None:
    parked = made(
        "PRS_PARKED",
        REPO,
        "as its fields say",
        people=((10, ("@amy",)), (16, ("@octocat",))),
        to_merge=(11,),
        waits=((12, ("other/lib#4",)),),
    )
    rows = (
        made("PRS_OPEN", REPO, "#8 #9", None, ((8, "a" * 40), (9, "b" * 40)), named=(8, 9)),
        parked,
        made("NEEDS_DECISION", REPO, "#13", "answer it", named=(13,)),
        made("AGENT_DRAFT_HELD", REPO, "#14 (question)", named=(14,)),
    )
    pulls = [pull(n) for n in (8, 10, 11, 12, 13, 14, 17)]
    pulls += [pull(9, merge=MergeState.DIRTY), pull(15, draft=True), pull(16, maintainer=True)]
    found = report(facts(*rows, pulls=pulls, maintainer=(Login("OctoCat"),)))
    assert where(found) == {
        8: "next land",
        9: "next land",
        10: "person @amy",
        11: "you merge",
        12: "upstream other/lib#4",
        13: "you answer",
        14: "item None",  # the App's draft, held by what it waits on
        15: "person None",  # a draft in no row of the watch
        16: "you merge",
    }
    assert found.unplaced.total == 1  # #17, in no row of the watch
    assert [w.title for w in found.next.items] == ["pull 8", "pull 9"]


# proves: S-009-37
def test_s009_32_a_pull_request_no_session_lands_waits_on_the_maintainer() -> None:
    row = made("PRS_OPEN", REPO, "#8", None, ((8, "a" * 40),), named=(8,))
    found = facts(row, pulls=[pull(8)])
    assert where(report(found)) == {8: "next land"}
    assert where(report(replace(found, gate=replace(found.gate, agents=None)))) == {8: "you merge"}


# proves: S-009-37
def test_s009_32_a_hold_and_a_goal_plan_are_items_too() -> None:
    rows = (
        made("HOLD", "#20", "stop; opened by @amy 2 h ago", "close #20"),
        made("PLAN_OPEN", REPO, "#7 #8", "answer it", named=(7, 8)),
    )
    issues = [Issue(8, "TRIAGED", title="eight", holder=Holder.NOBODY, verdict="plan", proposal=True)]
    found = report(facts(*rows, issues=issues, titles={20: "stop", 7: "seven"}))
    assert steps(found) == [
        ("lift_hold", f"{REPO}#20", "close #20"),
        ("accept", f"{REPO}#7", "shipmill goal-plan answer 7 accept --by <login>"),
        ("accept", f"{REPO}#8", "shipmill goal-plan answer 8 accept --by <login>"),
    ]
    assert [s.title for s in found.waits_on_you.items] == ["stop", "seven", "eight"]


# proves: S-009-37
def test_s009_32_an_item_no_kept_read_placed_says_so_and_invents_no_state() -> None:
    found = report(facts(titles={30: "new"}, unplaced={30: Kind.ISSUE, 31: Kind.PULL}, pulls=[pull(31)]))
    assert (where(found), found.unplaced.total, found.complete) == ({}, 2, False)


# proves: S-009-37
def test_s009_32_an_item_a_newer_row_names_is_placed_by_it_though_triage_has_not_read_it() -> None:
    row = made("INCIDENT_OPEN", "#30", "production is down", "see it")
    found = report(facts(row, titles={30: "down"}, unplaced={30: Kind.ISSUE}))
    assert found.next.items == (Work(ref(30), "down", WorkKind.TRIAGE, TakenBy.GATE),) and found.unplaced.total == 0


# proves: S-009-37
@pytest.mark.parametrize(("state", "placed"), [("NEW", "you lift_hold"), ("NEEDS_DECISION", "you answer")])
def test_s009_32_an_issue_triage_reads_too_is_held_as_the_hold_says(state: str, placed: str) -> None:
    own = Holder.AGENT if state == "NEW" else Holder.MAINTAINER
    found = report(facts(made("HOLD", "#20", "stop", "close #20"), issues=[Issue(20, state, holder=own)]))
    assert where(found) == {20: placed}


# proves: S-009-37
@pytest.mark.parametrize("state", ["PRS_OPEN", "AGENT_DRAFT"])
def test_s009_32_a_newer_row_wins_over_a_kept_held_draft(state: str) -> None:
    held = made("AGENT_DRAFT_HELD", REPO, "#14 (question)", named=(14,))
    heads = ((14, "a" * 40),) if state == "PRS_OPEN" else ()
    now = made(state, REPO, "#14", "land it", heads, named=(14,))
    assert where(report(facts(held, now, pulls=[pull(14, draft=True)]))) == {14: "next land"}


def test_3235_a_kept_report_whose_wait_is_no_reference_keeps_nothing(tmp_path: Path) -> None:
    save_report(tmp_path, REPORT_READ)
    assert load_report(tmp_path) is not None
    data = json.loads((tmp_path / REPORT).read_text(encoding="utf-8"))
    (parked,) = [r for r in data["rows"] if r["state"] == "PRS_PARKED"]
    parked["waits"] = [[12, ["#4"]]]
    (tmp_path / REPORT).write_text(json.dumps(data), encoding="utf-8")
    assert load_report(tmp_path) is None


# -- the releases ------------------------------------------------------------------------------------------

FAILED = made("BOT_FAILED", "release.yml", "failure: https://x/runs/1", "rerun it", run="https://x/runs/1")
NO_BOT = WatchRow("BOT_NONE", REPO, "", False)


@pytest.mark.parametrize(
    ("rows", "released", "state", "problems", "said"),
    [
        ((), True, Releases.OK, [], "ok"),
        ((), False, Releases.UNREAD, [], "unread"),
        ((NO_BOT,), True, Releases.NONE, [], "no release policy"),
        ((FAILED,), False, Releases.PROBLEM, ["https://x/runs/1"], "a problem, below"),
    ],
)
def test_s009_33_the_release_is_a_field_and_the_releases_line_says_the_same(
    rows: tuple[WatchRow, ...], released: bool, state: Releases, problems: list[str], said: str
) -> None:
    found = facts(*rows, released=released)
    done = report(found)
    assert done.releases is state
    assert [p.what.rsplit(" ", 1)[1] for p in done.machinery.problems] == problems  # each names its run
    assert f"  releases: {said}" in lines(found)


# -- the command -------------------------------------------------------------------------------------------


# proves: S-009-28, S-009-37
def test_s009_32_the_kept_facts_give_every_item_with_no_read_more(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    save_report(gate_here(root), replace(REPORT_READ, at=NOW - HOUR))
    given, reads = no_live(tmp_path, listing=lambda *_: Listing({n: listed(n) for n in (4, 5, 40)}))
    answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    assert [cmd[1:3] for cmd in reads.gh] == [["repo", "view"], ["issue", "list"]]  # as before #3235
    (asks,) = [s for s in answer["waits_on_you"]["items"] if s["ref"] is not None]
    assert (asks["ref"], asks["title"], asks["action"]) == (f"{REPO}#5", "title 5", "answer")
    kinds = {w["ref"]: (w["kind"], w["taken_by"]) for w in answer["next"]["items"] if w["ref"] is not None}
    assert kinds == {f"{REPO}#4": ("triage", "gate"), f"{REPO}#3": ("verify", "gate")}
    assert (answer["unplaced"]["total"], answer["complete"]) == (1, False)  # #40, which no kept read has placed
    assert answer["releases"] == "problem"
    assert [p["what"].rsplit(" ", 1)[1] for p in answer["machinery"]["problems"]] == ["https://x/runs/1"]


def test_3235_a_tick_whose_items_cant_be_read_leaves_the_items_answered(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    save_report(state, replace(REPORT_READ, at=NOW - HOUR))
    broken = {"number": 4, "kind": "issue", "state": "NEW", "walk": "flew"}
    save_tick(state / TICK, TickRecord(NOW, "QUIET", "nothing", None, None, items={ITEMS: [broken]}))
    given, _ = no_live(tmp_path)
    answer = shipmill(given, "--repo", str(root), "status", "--json", "--limit", "all").answer
    assert {w["ref"]: w["kind"] for w in answer["next"]["items"]}[f"{REPO}#4"] == "triage"


def test_3235_a_live_read_takes_a_pull_requests_title_from_its_one_list_and_keeps_none(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    reads = Reads((OPEN, VERSION))
    given = host(tmp_path, reads, listing=unlisted, mounts=lambda: "")
    raw = {
        "number": 8,
        "title": "land me",
        "isDraft": False,
        "mergeStateStatus": "CLEAN",
        "baseRefName": "main",
        "labels": [],
        "headRefName": "fix/a",
        "isCrossRepository": False,
    }

    def gh(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        done = reads.answer(cmd)
        return subprocess.CompletedProcess(cmd, 0, json.dumps([raw]), "") if cmd[1] == "pr" else done

    answer = shipmill(replace(given, gh=gh), "--repo", str(root), "status", "--fresh", "--json").answer
    assert (answer["unplaced"]["total"], answer["waits_on_you"]["by_action"]) == (0, {"do": 1})  # the gate has no App
    assert [(i["ref"], i["title"], i["kind"]) for i in answer["next"]["items"]] == [(f"{REPO}#8", "land me", "land")]
    assert sum(cmd[1:3] == ["pr", "list"] for cmd in reads.gh) == 1
    kept = json.loads((state / REPORT).read_text(encoding="utf-8"))
    assert "title" not in kept["pulls"][0]  # another release's status still reads the file
