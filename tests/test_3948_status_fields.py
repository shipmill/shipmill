"""#3948: `shipmill status --json` names the items of each reason, when each question was asked, each issue's parent
and the last landed pull request's title, so a script reads no number out of a text and asks GitHub nothing"""

import datetime as dt
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import status
from shipmill.commands.status import Issue, items_of, landed_of, verdict
from shipmill.domain.gate.gate_records import InFlight, Landed
from shipmill.domain.gate.kept_report import Open
from shipmill.domain.gate.precheck import Prechecks
from shipmill.domain.gate.status_items import StatusParent
from shipmill.domain.gate.watch_chains import chain_cycle_rows
from shipmill.domain.gate.watch_facts import Issue as Incident
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.gate.watch_tiers import incident_rows
from shipmill.domain.items.item import MergeState
from shipmill.domain.items.listing import Listing
from shipmill.domain.reference import ItemRef
from shipmill.forge.change_check import check
from shipmill.ops.status_facts import still_open
from shipmill.store.kept_report import save_report
from shipmill.store.precheck import LANDED_TITLES, TITLES_KEPT, keep_prechecks, load_prechecks, load_titles

from .chains_out import row as chain_row
from .test_3843_status_from_kept import GATED, HOUR, REPORT_READ, gate_here, listed, no_live
from .test_3943_status_text import LATER, gate_records, gated
from .test_gate_walk import NOW as WALK_NOW
from .test_gate_walk import Gh, graphql_answer, runs
from .test_s158_triage_facts import T0
from .test_s169_status import NOW, checkout, shipmill
from .test_status_picture import REPO, facts

OWN = re.compile(r"(?<![\w/.-])#(\d+)")  # the `#N` of the repo's own items in a reason's text


def reasons(*rows: WatchRow, **more: Any) -> dict[str, tuple[int, ...]]:
    _, found, _ = verdict(replace(facts(*rows), **more))
    return {r.text: r.items for r in found}


# -- the items of a reason ---------------------------------------------------------------------------------


# proves: S-009-34
@pytest.mark.parametrize(
    ("row", "items"),
    [
        (made("HOLD", "#20", "stop, as #7 broke", "close #20"), (20,)),  # not the number its title says
        (made("INCIDENT_OPEN", "#21", "down", "fix it"), (21,)),
        (made("POSTMORTEM_DUE", "#22", "down; closed 3 d ago", "write it"), (22,)),
        (made("FIXED_DATE_NO_DATE", "#23", "it is in no milestone", "set it"), (23,)),
        (made("UNTRUSTED", REPO, "#25 #24", "read them", named=(25, 24)), (25, 24)),
        (made("PROMOTION_DUE", "production", "v1 waits on #26", "approve it", named=(26,)), (26,)),
        (made("BOT_FAILED", REPO, "failed", "rerun it"), ()),  # about no item
        (made("CHAIN_NO_GATE", "acme/other#27", "ready in acme/other", "set up a gate"), ()),  # another repo's
        (made("CHAIN_NO_GATE", f"{REPO.upper()}#28", "ready here", "set up a gate"), (28,)),
    ],
)
def test_s009_34_a_rows_reason_names_the_repos_own_items_it_is_about(row: WatchRow, items: tuple[int, ...]) -> None:
    assert list(reasons(row).values())[0] == items


# proves: S-009-34
def test_s009_34_an_incidents_reason_names_the_pull_requests_that_would_close_it() -> None:
    opened = Incident(21, "down", "", NOW, "amy", ("incident",), (30, 31))
    (row,) = incident_rows([opened], "incident", NOW, REPO, lambda _: True)
    assert list(reasons(row).values()) == [(21, 30, 31)]


# proves: S-009-34
def test_s009_34_a_chain_cycles_reason_names_each_of_its_items_in_the_repo_once() -> None:
    loop = tuple(ItemRef.parse(r) for r in ("acme/other#3", f"{REPO}#4", f"{REPO.upper()}#5", "acme/other#3"))
    (row,) = chain_cycle_rows(REPO, [chain_row("acme/other#3", cycle=[str(ref) for ref in loop])], "shipmill")
    assert row.detail == " -> ".join(map(str, loop))
    assert list(reasons(row).values()) == [(4, 5)]
    # the kept row stays as it was when one of its items closed, as before it named them
    now_open = Open(NOW, Listing({}), {})
    assert still_open([row], NOW - HOUR, now_open, (), REPO) == [row]


# proves: S-009-34
def test_s009_34_a_waiting_item_a_goal_plan_and_a_pull_request_to_land_are_their_reasons_items() -> None:
    pulls = tuple(status.Pull(n, False, MergeState.CLEAN, "main") for n in (30, 31))
    found = reasons(
        made("NEEDS_DECISION", REPO, "#5 #6 #30", "answer", named=(5, 6, 30)),
        made("PLAN_OPEN", REPO, "#40 #41", "accept it", named=(40, 41)),
        made("PRS_OPEN", REPO, "#31", "land it", named=(31,)),
        issues=(Issue(5, "NEEDS_DECISION"), Issue(6, "NEEDS_DECISION")),
        pulls=pulls,
        gate=replace(facts().gate, agents=None),  # no gate lands them, so they wait on the maintainer
    )
    assert {items for items in found.values() if items} == {(6, 5), (30,), (40,), (41,), (31,)}
    for text, items in found.items():  # what a script took out of the text before
        assert {int(n) for n in OWN.findall(text)} == set(items), text


# -- an item's question and its parent ---------------------------------------------------------------------


# proves: S-009-35
def test_s009_35_an_item_says_when_its_question_was_asked_and_what_it_is_part_of() -> None:
    here, away = ItemRef(REPO, 9), ItemRef("acme/other", 9)
    found = replace(
        facts(),
        issues=(
            Issue(5, "NEEDS_DECISION", parent=here),
            Issue(6, "NEW", parent=away),
            Issue(7, "NEW", parent=ItemRef(REPO, 90)),
            Issue(9, "NEW", title="the parent"),
        ),
        asked={5: T0},
    )
    items = {i.number: i for i in items_of(found)}
    assert {n: i.asked_at for n, i in items.items()} == {5: T0, 6: None, 7: None, 9: None}
    assert {n: i.parent for n, i in items.items()} == {
        5: StatusParent(REPO, 9, "the parent"),
        6: StatusParent("acme/other", 9, None),  # its number is one of this repo's too: never that one's title
        7: StatusParent(REPO, 90, None),  # one the open items' list doesn't give
        9: None,
    }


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
    assert shipmill(given, "--repo", str(root), "status", "--json").answer["landed"]["title"] is None
    keep_prechecks(state, False, landed(770, "Fix the thing"))
    assert load_prechecks(state) is not None  # what the tick needs is kept


# proves: S-009-36
def test_s009_36_without_a_landing_or_a_kept_title_the_field_says_so() -> None:
    assert landed_of(facts()) is None
    found = landed_of(replace(facts(), flight=InFlight(landed=Landed(9, T0)), landed_titles={8: "another"}))
    assert found == status.LastLanded(9, T0, None)


# -- the whole answer --------------------------------------------------------------------------------------


# proves: S-009-34, S-009-35, S-009-36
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
        assert answer["landed"] == {
            "number": 770,
            "at": (LATER - dt.timedelta(hours=20)).isoformat(),
            "title": title,
        }
    assert texts[0] == texts[1] and "Fix the thing" not in texts[1]
    assert calls[0] == calls[1] == [["repo", "view"], ["issue", "list"]] * 2
    items = {i["number"]: i for i in answer["items"]}
    assert items[5]["asked_at"] == T0.isoformat() and items[13]["asked_at"] is None
    asks = next(r for r in answer["reasons"] if r["text"].startswith("issue #5 "))
    assert asks["items"] == [5]


def test_3948_landed_titles_that_cant_be_read_are_a_note_and_status_still_answers(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gated(root)
    gate_records(state)
    (state / LANDED_TITLES).write_text("not json\n", encoding="utf-8")
    given, _ = no_live(tmp_path, now=lambda: LATER)
    answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    assert answer["landed"]["title"] is None
    assert any(n.startswith("the landed titles weren't read") for n in answer["notes"])


# proves: S-009-35
def test_s009_35_the_kept_triage_read_gives_the_parent(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    first, *rest = REPORT_READ.issues
    issues = (replace(first, parent=f"acme/web#{rest[0].number}"), *rest)
    save_report(state, replace(REPORT_READ, at=NOW - HOUR, issues=issues))
    given, _ = no_live(tmp_path, listing=lambda *_: Listing({i.number: listed(i.number) for i in issues}))
    answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    found = {i["number"]: i["parent"] for i in answer["items"]}
    title = listed(rest[0].number).title
    assert found[first.number] == {"repo": "acme/web", "number": rest[0].number, "title": title}
