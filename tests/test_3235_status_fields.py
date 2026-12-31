"""#3235: `shipmill status --json` gives its verdict's holders, its items and its release line as fields, so a script
builds the summary from them with no regular expression and no further read (S-009-31 to S-009-33)"""

import json
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.commands import status
from shipmill.commands.status import Described, Issue, Pull, items_of, release_of, verdict
from shipmill.domain.gate.gate_records import TickRecord
from shipmill.domain.gate.status_items import StatusItem, WalkSeen
from shipmill.domain.gate.tick_items import ITEMS
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import MergeState
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.listing import Listing
from shipmill.domain.items.walk import ClauseHold, GateRecord, Walk, WalkReading
from shipmill.domain.reference import ItemRef
from shipmill.policy.agents import Login
from shipmill.store.gate_records import TICK, save_tick
from shipmill.store.kept_report import REPORT, load_report, save_report

from .test_3843_status_from_kept import GATED, HOUR, REPORT_READ, gate_here, listed, no_live, unlisted
from .test_s169_status import NOW, Reads, checkout, host, shipmill
from .test_status_picture import NOW as PICTURE_NOW
from .test_status_picture import REPO, facts


def item(found: status.Facts, number: int) -> StatusItem:
    (one,) = [i for i in items_of(found) if i.number == number]
    return one


def pull(number: int, **more: object) -> Pull:
    return replace(Pull(number, False, MergeState.CLEAN, "main", title=f"pull {number}"), **more)  # type: ignore[arg-type]


# -- who holds a reason ------------------------------------------------------------------------------------


# proves: S-009-31
def test_s009_31_each_reason_names_who_holds_it() -> None:
    rows = (
        made("BOT_FAILED", REPO, "failed", "rerun it"),  # a session is started on it
        made("BOT_PLAN_FAILED", REPO, "refused", "fix the config"),  # none is
        made("HOLD", "#20", "stop", "close #20"),
    )
    _, reasons, _ = verdict(facts(*rows))
    assert [(r.text.split()[0], r.holder) for r in reasons] == [
        ("BOT_FAILED", Holder.AGENT),
        ("BOT_PLAN_FAILED", Holder.MAINTAINER),
        ("HOLD", Holder.MAINTAINER),
    ]


# -- the items ---------------------------------------------------------------------------------------------


# proves: S-009-32
def test_s009_32_an_issue_has_its_title_state_holder_and_the_walks_reason() -> None:
    held = "self-found, held until the maintainer accepts it"
    found = facts(
        issues=[
            Issue(4, "NEW", title="four", holder=Holder.AGENT),
            Issue(5, "BLOCKED", note=held, title="five", holder=Holder.MAINTAINER),
            Issue(6, "NEEDS_PR", note="#9:merged(part)", title="six", holder=Holder.AGENT),
            Issue(3, "VERIFY_CLOSED", title="three", holder=Holder.AGENT),
        ]
    )
    assert items_of(found) == (
        StatusItem(6, Kind.ISSUE, "six", "NEEDS_PR", Holder.AGENT, "NEEDS_PR: a pull request that closes it"),
        StatusItem(5, Kind.ISSUE, "five", "BLOCKED", Holder.MAINTAINER, f"BLOCKED: {held}"),
        StatusItem(4, Kind.ISSUE, "four", "NEW", Holder.AGENT, "NEW: an open issue with no triage verdict"),
        StatusItem(
            3,
            Kind.ISSUE,
            "three",
            "VERIFY_CLOSED",
            Holder.AGENT,
            "VERIFY_CLOSED: a person's item closed, its `## Check` not run",
            open=False,
        ),
    )


# proves: S-009-32
def test_s009_32_an_item_is_held_by_who_holds_what_it_waits_on() -> None:
    waits = (ItemRef(REPO, 5),)
    found = facts(
        issues=[
            Issue(5, "NEEDS_DECISION", holder=Holder.MAINTAINER),
            Issue(6, "BLOCKED", note=f"{REPO}#5:open", holder=Holder.NOBODY, blocked_by=waits),
            Issue(7, "BLOCKED", note=f"{REPO}#99:open", holder=Holder.NOBODY, blocked_by=(ItemRef(REPO, 99),)),
        ]
    )
    assert item(found, 6).holder is Holder.MAINTAINER
    assert item(found, 7).holder is Holder.NOBODY


# proves: S-009-32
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
    found = facts(*rows, pulls=pulls, maintainer=(Login("OctoCat"),))
    assert {i.number: (i.state, i.holder, i.why) for i in items_of(found)} == {
        8: ("PRS_OPEN", Holder.AGENT, "PRS_OPEN: to land"),
        9: ("PRS_OPEN", Holder.AGENT, "PRS_OPEN: to land, conflicts with main"),
        10: ("PRS_PARKED WITH_PERSON", Holder.PEOPLE, "PRS_PARKED WITH_PERSON: waits on @amy"),
        11: (
            "PRS_PARKED TO_MERGE",
            Holder.MAINTAINER,
            "PRS_PARKED TO_MERGE: labelled shipmill-ready, waits on you to merge",
        ),
        12: ("PRS_PARKED WAITS_ON", Holder.ELSEWHERE, "PRS_PARKED WAITS_ON: waits on other/lib#4"),
        13: ("NEEDS_DECISION", Holder.MAINTAINER, "NEEDS_DECISION: waits on your decision"),
        14: ("AGENT_DRAFT_HELD", Holder.NOBODY, "AGENT_DRAFT_HELD: the App's draft, held by what it waits on"),
        15: ("DRAFT", Holder.PEOPLE, "DRAFT: a draft in no row of the watch"),
        16: ("PRS_PARKED WITH_PERSON", Holder.MAINTAINER, "PRS_PARKED WITH_PERSON: waits on @octocat"),
        17: (None, Holder.NOBODY, "in no row of the watch"),
    }
    assert item(found, 8).title == "pull 8" and item(found, 8).kind is Kind.PULL


# proves: S-009-32
def test_s009_32_a_pull_request_no_session_lands_waits_on_the_maintainer() -> None:
    row = made("PRS_OPEN", REPO, "#8", None, ((8, "a" * 40),), named=(8,))
    found = facts(row, pulls=[pull(8)])
    alone = replace(found, gate=replace(found.gate, agents=None))
    assert item(alone, 8).holder is Holder.MAINTAINER


# proves: S-009-32
def test_s009_32_a_hold_and_a_goal_plan_are_items_too() -> None:
    rows = (
        made("HOLD", "#20", "stop; opened by @amy 2 h ago", "close #20"),
        made("PLAN_OPEN", REPO, "#7 #8", "answer it", named=(7, 8)),
    )
    issues = [Issue(8, "TRIAGED", title="eight", holder=Holder.NOBODY, verdict="plan", proposal=True)]
    found = facts(*rows, issues=issues, titles={20: "stop", 7: "seven"})
    plan = "PLAN_OPEN: waits on your accept"
    assert items_of(found) == (
        StatusItem(20, Kind.ISSUE, "stop", "HOLD", Holder.MAINTAINER, "HOLD #20: stop; opened by @amy 2 h ago"),
        StatusItem(8, Kind.ISSUE, "eight", "TRIAGED", Holder.MAINTAINER, plan),
        StatusItem(7, Kind.ISSUE, "seven", "PLAN_OPEN", Holder.MAINTAINER, plan),
    )


# proves: S-009-32
def test_s009_32_an_item_no_kept_read_placed_says_so_and_invents_no_state() -> None:
    found = facts(titles={30: "new"}, unplaced={30: Kind.ISSUE, 31: Kind.PULL}, pulls=[pull(31)])
    why = "open, and no kept read has placed it yet"
    assert items_of(found) == (
        StatusItem(31, Kind.PULL, None, None, None, why),
        StatusItem(30, Kind.ISSUE, "new", None, None, why),
    )


# proves: S-009-32
def test_s009_32_an_item_a_newer_row_names_is_placed_by_it_though_triage_has_not_read_it() -> None:
    row = made("INCIDENT_OPEN", "#30", "production is down", "see it")
    found = facts(row, titles={30: "down"}, unplaced={30: Kind.ISSUE})
    assert (item(found, 30).state, item(found, 30).holder) == ("INCIDENT_OPEN", Holder.AGENT)


# proves: S-009-32
@pytest.mark.parametrize(
    ("state", "holder", "why"),
    [
        ("NEW", Holder.MAINTAINER, "HOLD #20: stop"),
        ("NEEDS_DECISION", Holder.MAINTAINER, "NEEDS_DECISION: the needs-decision label"),
    ],
)
def test_s009_32_an_issue_triage_reads_too_is_held_as_the_verdicts_reason_says(
    state: str, holder: Holder, why: str
) -> None:
    own = Holder.AGENT if state == "NEW" else Holder.MAINTAINER
    found = item(facts(made("HOLD", "#20", "stop", "close #20"), issues=[Issue(20, state, holder=own)]), 20)
    assert (found.state, found.holder, found.why) == (state, holder, why)


# proves: S-009-32
@pytest.mark.parametrize("state", ["PRS_OPEN", "AGENT_DRAFT"])
def test_s009_32_a_newer_row_wins_over_a_kept_held_draft(state: str) -> None:
    held = made("AGENT_DRAFT_HELD", REPO, "#14 (question)", named=(14,))
    heads = ((14, "a" * 40),) if state == "PRS_OPEN" else ()
    now = made(state, REPO, "#14", "land it", heads, named=(14,))
    found = item(facts(held, now, pulls=[pull(14, draft=True)]), 14)
    assert (found.state, found.holder) == (state, Holder.AGENT)


def test_3235_a_kept_report_whose_wait_is_no_reference_keeps_nothing(tmp_path: Path) -> None:
    save_report(tmp_path, REPORT_READ)
    assert load_report(tmp_path) is not None
    data = json.loads((tmp_path / REPORT).read_text(encoding="utf-8"))
    (parked,) = [r for r in data["rows"] if r["state"] == "PRS_PARKED"]
    parked["waits"] = [[12, ["#4"]]]
    (tmp_path / REPORT).write_text(json.dumps(data), encoding="utf-8")
    assert load_report(tmp_path) is None


def walk_of(reading: WalkReading, state: str) -> WalkSeen:
    return WalkSeen(GateRecord(PICTURE_NOW, {ItemRef(REPO, 4): reading}), {4: state})


HANDED = WalkReading(Walk.HANDED, "handed to session s", Holder.AGENT, PICTURE_NOW + HOUR, "s")
CLAUSED = WalkReading(Walk.HELD, "wip: 3 in progress", Holder.NOBODY, clause=ClauseHold(Clause.WIP))


# proves: S-009-32
@pytest.mark.parametrize(
    ("reading", "read_in", "why", "holder"),
    [
        (HANDED, "NEEDS_PR", "handed to session s", Holder.AGENT),
        (CLAUSED, "NEEDS_PR", "wip: 3 in progress", Holder.NOBODY),
        # the issue has left the state the walk read it in, or the walk's reading has lapsed since
        (CLAUSED, "NEW", "NEEDS_PR: a pull request that closes it", Holder.AGENT),
        (replace(HANDED, until=PICTURE_NOW), "NEEDS_PR", "NEEDS_PR: a pull request that closes it", Holder.AGENT),
    ],
)
def test_s009_32_what_the_gates_walk_did_with_an_item_is_its_reason_while_it_holds(
    reading: WalkReading, read_in: str, why: str, holder: Holder
) -> None:
    issues = [Issue(4, "NEEDS_PR", holder=Holder.AGENT)]
    found = item(facts(issues=issues, walked=walk_of(reading, read_in)), 4)
    assert (found.why, found.holder, found.state) == (why, holder, "NEEDS_PR")


# -- the release line --------------------------------------------------------------------------------------

FAILED = made("BOT_FAILED", "release.yml", "failure", "rerun it", run="https://x/runs/1")
NO_BOT = WatchRow("BOT_NONE", REPO, "", False)


# proves: S-009-33
@pytest.mark.parametrize(
    ("rows", "released", "state", "problems", "said"),
    [
        ((), True, "ok", [], "release ok"),
        ((), False, "unread", [], "release not read yet"),
        ((NO_BOT,), True, "no_workflow", [], "no release workflow"),
        ((FAILED,), False, "problem", [("BOT_FAILED", "https://x/runs/1")], "BOT_FAILED https://x/runs/1"),
    ],
)
def test_s009_33_the_release_is_fields_and_the_repo_line_says_the_same(
    rows: tuple[WatchRow, ...], released: bool, state: str, problems: list[tuple[str, str]], said: str
) -> None:
    found = facts(*rows, released=released, version=Described("v0.6.1", 4))
    release = release_of(found)
    assert (release.version, release.commits_since, release.state.value) == ("v0.6.1", 4, state)
    assert [(p.state, p.on) for p in release.problems] == problems
    assert status.repo_line(found).endswith(f" at v0.6.1 +4, {said}")


# proves: S-009-33
def test_s009_33_before_the_first_release_the_version_is_null() -> None:
    release = release_of(facts(version=Described(None, 12)))
    assert (release.version, release.commits_since) == (None, 12)


# -- the command -------------------------------------------------------------------------------------------


# proves: S-009-31, S-009-32, S-009-33
def test_s009_32_the_kept_facts_and_the_tick_give_every_item_with_no_read_more(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    save_report(state, replace(REPORT_READ, at=NOW - HOUR))
    record = {
        "number": 4,
        "kind": "issue",
        "state": "NEW",
        "walk": "hand",
        "reason": "would hand: tier 6 ISSUES NEW",
        "own": "agent",
        "until": None,
        "session": None,
    }
    save_tick(state / TICK, TickRecord(NOW, "QUIET", "nothing", None, None, items={ITEMS: [record]}))
    given, reads = no_live(tmp_path, listing=lambda *_: Listing({n: listed(n) for n in (4, 5, 40)}))
    answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    assert [cmd[1:3] for cmd in reads.gh] == [["repo", "view"], ["issue", "list"]]  # as before #3235
    items = {i["number"]: i for i in answer["items"]}
    assert items[4]["why"] == "would hand: tier 6 ISSUES NEW" and items[4]["holder"] == "agent"
    assert (items[5]["state"], items[5]["why"]) == ("NEEDS_DECISION", "NEEDS_DECISION: the needs-decision label")
    assert (items[40]["state"], items[40]["holder"]) == (None, None)
    assert answer["release"] == {
        "version": "v1.0.0",
        "commits_since": 0,
        "state": "problem",
        "problems": [{"state": "BOT_FAILED", "on": "https://x/runs/1"}],
    }
    assert {r["holder"] for r in answer["reasons"]} == {"agent", "maintainer"}


def test_3235_a_tick_whose_items_cant_be_read_is_a_note_and_the_items_still_answer(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    save_report(state, replace(REPORT_READ, at=NOW - HOUR))
    broken = {"number": 4, "kind": "issue", "state": "NEW", "walk": "flew"}
    save_tick(state / TICK, TickRecord(NOW, "QUIET", "nothing", None, None, items={ITEMS: [broken]}))
    given, _ = no_live(tmp_path)
    answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    assert any(n.startswith("the gate's last walk wasn't read") for n in answer["notes"])
    assert {i["number"]: i["why"] for i in answer["items"]}[4] == "NEW: an open issue with no triage verdict"


def test_3235_a_live_read_takes_a_pull_requests_title_from_its_one_list_and_keeps_none(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    reads = Reads()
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
    assert [(i["number"], i["title"]) for i in answer["items"]] == [(8, "land me")]
    assert sum(cmd[1:3] == ["pr", "list"] for cmd in reads.gh) == 1
    kept = json.loads((state / REPORT).read_text(encoding="utf-8"))
    assert "title" not in kept["pulls"][0]  # another release's status still reads the file
