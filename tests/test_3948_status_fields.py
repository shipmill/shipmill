"""#3948: `shipmill status --json` names the item of each step, when each question was asked and the last landed pull
request's title, so a script reads no number out of a text and asks GitHub nothing"""

import datetime as dt
import json
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.domain.gate.gate_records import InFlight, Landed
from shipmill.domain.gate.kept_report import Open
from shipmill.domain.gate.precheck import Prechecks
from shipmill.domain.gate.status_report import LastLanded
from shipmill.domain.gate.watch_chains import chain_cycle_rows
from shipmill.domain.gate.watch_facts import Issue as Incident
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.gate.watch_tiers import incident_rows
from shipmill.domain.items.item import MergeState
from shipmill.domain.items.listing import Listing
from shipmill.domain.reference import ItemRef
from shipmill.forge.change_check import check
from shipmill.ops.status_facts import still_open
from shipmill.ops.status_report import Facts, Issue, Pull, landed_of, report
from shipmill.store.precheck import LANDED_TITLES, TITLES_KEPT, keep_prechecks, load_prechecks, load_titles

from .chains_out import row as chain_row
from .status_said import steps
from .test_3843_status_from_kept import GATED, HOUR, no_live
from .test_3943_status_text import LATER, gate_records, gated
from .test_3967_status_answer import where
from .test_gate_walk import NOW as WALK_NOW
from .test_gate_walk import Gh, graphql_answer, runs
from .test_s158_triage_facts import T0
from .test_s169_status import NOW, checkout, shipmill
from .test_status_picture import REPO, facts


def about(found: Facts) -> list[int | None]:
    """The item each step of the maintainer's names, None for one about no item of the repo"""
    return [None if s.ref is None else s.ref.number for s in report(found).waits_on_you.items]


# -- the item of a step ------------------------------------------------------------------------------------


# proves: S-009-37
@pytest.mark.parametrize(
    ("row", "items"),
    [
        (made("HOLD", "#20", "stop, as #7 broke", "close #20"), [20]),  # not the number its title says
        (made("FIXED_DATE_NO_DATE", "#23", "it is in no milestone", "set it"), [23]),
        (made("UNTRUSTED", REPO, "#25 #24", "read them", named=(25, 24)), [24, 25]),
        (made("PROMOTION_DUE", "production", "v1 waits on #26", "approve it", named=(26,)), [26]),
        (made("POSTMORTEM_DUE", "#22", "down; closed 3 d ago", "write it"), [None]),  # about no open item
        (made("CHAIN_NO_GATE", "acme/other#27", "ready in acme/other", "set up a gate"), [None]),  # another repo's
    ],
)
def test_s009_34_a_rows_step_names_the_repos_own_item_it_is_about(row: WatchRow, items: list[int | None]) -> None:
    found = facts(row, issues=[Issue(n, "UNTRUSTED") for n in (24, 25) if row.state == "UNTRUSTED"])
    assert about(found) == items
    if items == [None]:  # then its title says what it is about
        ((_, title, _),) = steps(report(found))
        assert row.subject in title


# proves: S-009-37
def test_s009_34_an_incident_and_the_pull_requests_that_would_close_it_are_each_placed_once() -> None:
    opened = Incident(21, "down", "", NOW, "amy", ("incident",), (30, 31))
    (row,) = incident_rows([opened], "incident", NOW, REPO, lambda _: True, lambda _: None)  # #4033: amy's, trusted
    to_land = made("PRS_OPEN", REPO, "#30 #31", "land them", named=(30, 31))
    found = report(facts(row, to_land, pulls=[Pull(n, False, MergeState.CLEAN, "main") for n in (30, 31)]))
    assert where(found) == {21: "next triage", 30: "next land", 31: "next land"}
    ((what, fix),) = [(p.what, p.fix) for p in found.machinery.problems]
    assert "#21" in what and fix == f"land the hotfix pull request linked to it: {REPO}#30 or {REPO}#31"


# proves: S-009-37
def test_s009_34_a_chain_cycles_step_names_each_of_its_items() -> None:
    loop = tuple(ItemRef.parse(r) for r in ("acme/other#3", f"{REPO}#4", f"{REPO.upper()}#5", "acme/other#3"))
    (row,) = chain_cycle_rows(REPO, [chain_row("acme/other#3", cycle=[str(ref) for ref in loop])], "shipmill")
    assert row.detail == " -> ".join(map(str, loop))
    ((kind, title, _),) = steps(report(facts(row)))
    assert kind == "do" and title.endswith(row.detail)
    # the kept row stays as it was when one of its items closed, as before it named them
    now_open = Open(NOW, Listing({}), {})
    assert still_open([row], NOW - HOUR, now_open, (), REPO) == [row]


# proves: S-009-37
def test_s009_34_a_waiting_item_a_goal_plan_and_a_pull_request_to_land_have_a_step_each() -> None:
    found = report(
        facts(
            made("NEEDS_DECISION", REPO, "#5 #6 #30", "answer", named=(5, 6, 30)),
            made("PLAN_OPEN", REPO, "#40 #41", "accept it", named=(40, 41)),
            made("PRS_OPEN", REPO, "#31", "land it", named=(31,)),
            issues=(Issue(5, "NEEDS_DECISION"), Issue(6, "NEEDS_DECISION")),
            pulls=[Pull(n, False, MergeState.CLEAN, "main") for n in (30, 31)],
            gate=replace(facts().gate, agents=None),  # no gate lands them, so they wait on the maintainer
        )
    )
    assert where(found) == {
        5: "you answer",
        6: "you answer",
        30: "you answer",
        31: "you merge",
        40: "you accept",
        41: "you accept",
    }


# -- an item's question ------------------------------------------------------------------------------------


# proves: S-009-37
def test_s009_35_a_step_says_when_its_question_was_asked() -> None:
    issues = (Issue(5, "NEEDS_DECISION"), Issue(6, "NEEDS_DECISION"), Issue(7, "UNTRUSTED"))
    found = report(facts(issues=issues, asked={5: T0, 7: T0}))
    since = {None if s.ref is None else s.ref.number: s.since for s in found.waits_on_you.items}
    assert since == {5: T0, 6: None, 7: None}  # #6's is not known, and #7 waits on no answer


# -- the last landed pull request --------------------------------------------------------------------------


# proves: S-009-36
def test_s009_36_the_change_checks_one_query_gives_the_landed_title_and_the_gate_keeps_it(tmp_path: Path) -> None:
    answer = graphql_answer(landed=[(770, "2026-10-27T09:00:00Z")])
    (commit,) = answer["data"]["repository"]["defaultBranchRef"]["target"]["history"]["nodes"]
    commit["associatedPullRequests"]["nodes"][0]["title"] = "Fix the thing"
    gh = Gh([answer], runs())
    changes = check(REPO, WALK_NOW, "incident", (), gh.graphql, gh.read, WALK_NOW)
    assert len(gh.queries) == 1 and "number title mergedAt" in gh.queries[0]
    assert changes.flight is not None
    kept = Prechecks((), WALK_NOW, (), InFlight.of(changes.flight, None), "main", False)
    keep_prechecks(tmp_path, True, kept)
    assert list(tmp_path.iterdir()) == []  # a dry run keeps nothing
    keep_prechecks(tmp_path, False, kept)
    assert load_titles(tmp_path) == {770: "Fix the thing"}
    # an older release reads precheck.json and tick.json strictly: neither has a key it doesn't know (D-164)
    flight = json.loads((tmp_path / "precheck.json").read_text(encoding="utf-8"))["flight"]
    assert set(flight["landed"]) == {"number", "at"}
    again = load_prechecks(tmp_path)
    assert again is not None and again.flight is not None and again.flight.landed is not None
    assert again.flight.landed.title is None
    keep_prechecks(tmp_path, False, again)  # a tick with no change check has no title to keep
    assert load_titles(tmp_path) == {770: "Fix the thing"}


def landed(number: int, title: str) -> Prechecks:
    return Prechecks((), NOW, (), InFlight(landed=Landed(number, NOW, title)), "main", False)


# proves: S-009-36
def test_s009_36_the_gate_keeps_the_newest_titles_and_replaces_a_file_it_cant_read(tmp_path: Path) -> None:
    (tmp_path / LANDED_TITLES).write_text('{"of": "another form"}\n', encoding="utf-8")
    for n in range(1, TITLES_KEPT + 3):
        keep_prechecks(tmp_path, False, landed(n, f"pull {n}"))
    keep_prechecks(tmp_path, False, landed(4, "pull 4, renamed"))
    assert list(load_titles(tmp_path)) == [3, *range(5, TITLES_KEPT + 3), 4]
    assert load_titles(tmp_path)[4] == "pull 4, renamed"


# proves: S-009-36
@pytest.mark.parametrize("fault", ["a folder", "unreadable"])
def test_s009_36_a_title_file_the_gate_cant_use_never_fails_a_tick_or_status(tmp_path: Path, fault: str) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gated(root)
    gate_records(state)
    path = state / LANDED_TITLES
    if fault == "a folder":
        path.mkdir()
    else:
        path.write_text("[]\n", encoding="utf-8")
        path.chmod(0)
    given, _ = no_live(tmp_path, now=lambda: LATER)
    assert shipmill(given, "--repo", str(root), "status", "--json").answer["last_landed"]["title"] is None
    keep_prechecks(state, False, landed(770, "Fix the thing"))
    assert load_prechecks(state) is not None  # what the tick needs is kept


# proves: S-009-36
def test_s009_36_without_a_landing_or_a_kept_title_the_field_says_so() -> None:
    assert landed_of(facts()) is None
    found = landed_of(replace(facts(), flight=InFlight(landed=Landed(9, T0)), landed_titles={8: "another"}))
    assert found == LastLanded(ItemRef(REPO, 9), None, T0)


# -- the whole answer --------------------------------------------------------------------------------------


# proves: S-009-28, S-009-36, S-009-37
def test_s009_36_a_default_run_gives_the_fields_with_no_read_more_and_the_text_as_it_was(tmp_path: Path) -> None:
    """G-15: the same GitHub calls, and the same text, with the new records as without them"""
    texts, calls = [], []
    for name, titled in (("bare", False), ("titled", True)):
        root = checkout(tmp_path / name, GATED)
        state = gated(root)
        gate_records(state)
        if titled:
            keep_prechecks(state, False, landed(770, "Fix the thing"))
        given, reads = no_live(tmp_path, now=lambda: LATER)
        texts.append(shipmill(given, "--repo", str(root), "status", "--text").out.replace(str(root), ""))
        answer = shipmill(given, "--repo", str(root), "status", "--json").answer
        calls.append([cmd[1:3] for cmd in reads.gh])
        title = "Fix the thing" if titled else None
        assert answer["last_landed"] == {
            "ref": f"{REPO}#770",
            "title": title,
            "at": (LATER - dt.timedelta(hours=20)).isoformat(),
            "recorded_at": (LATER - dt.timedelta(hours=1)).isoformat(),
        }
    assert texts[0] == texts[1] and "Fix the thing" not in texts[1]
    assert calls[0] == calls[1] == [["repo", "view"], ["issue", "list"]] * 2
    asked = {i["ref"]: i["since"] for i in answer["waits_on_you"]["items"] if i["action"] == "answer"}
    assert asked == {f"{REPO}#5": T0.isoformat(), f"{REPO}#13": None}


def test_3948_landed_titles_that_cant_be_read_are_a_note_and_status_still_answers(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gated(root)
    gate_records(state)
    (state / LANDED_TITLES).write_text("not json\n", encoding="utf-8")
    given, _ = no_live(tmp_path, now=lambda: LATER)
    answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    assert answer["last_landed"]["title"] is None
    assert any(n["what"].startswith("the landed titles weren't read") for n in answer["machinery"]["notices"])
