"""Spec 048: a QUIET tick says what is in flight, from the change check's one query and the
state directory alone (#818). The change check runs against the fake GraphQL and REST readers
of test_gate_walk, which record every call"""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import Flight, InFlight, Landed, LastResult, TickRecord
from shipmill.domain.gate.gate_session import GateSession, ItemLine
from shipmill.forge.change_check import check
from shipmill.store.gate_records import TICK, save_tick

from .test_gate_walk import (
    NOW,
    REPO,
    Gh,
    changed,
    graphql_answer,
    pull,
    runs,
)
from .tick_parts import load_tick

MERGED = "2026-10-27T09:00:00Z"  # 3 h before NOW
OLDER = "2026-10-26T09:00:00Z"
NONE_LINE = (
    "in flight: no open pull request; no landed pull request in the last 10 commits;"
    " no session has ended with a result yet"
)


def in_flight_answer() -> dict[str, Any]:
    pulls = [pull(771, rollup="PENDING"), pull(772), pull(773, rollup="EXPECTED"), pull(774, rollup="FAILURE")]
    return graphql_answer(pulls=pulls, landed=[(770, MERGED), (768, OLDER)])


# -- S-048-21: the change check's query


def test_s048_21_the_change_check_reads_the_last_10_commits_merged_pull_requests_in_one_query() -> None:
    gh = Gh([graphql_answer(landed=[(765, OLDER), (770, MERGED), (771, None)])], runs())
    found = check(REPO, NOW, "incident", (), gh.graphql, gh.read, NOW)
    assert len(gh.queries) == 1
    assert "history(first: 10)" in gh.queries[0] and "associatedPullRequests(first: 1)" in gh.queries[0]
    assert "mergedAt" in gh.queries[0]
    assert found.flight is not None and found.flight.landed == Landed(770, dt.datetime.fromisoformat(MERGED))


def test_s048_21_a_change_to_the_commits_alone_leaves_the_signature_as_it_was() -> None:
    before = changed(graphql_answer(pulls=[pull(3)]))
    after = changed(graphql_answer(pulls=[pull(3)], landed=[(770, MERGED), (768, OLDER)]))
    assert after.signature == before.signature
    # the signature the change check gave this answer before spec 048: a cursor written then still matches
    assert before.signature == "7a1b401959bd01be"


def test_s048_21_a_later_page_asks_for_no_history() -> None:
    from shipmill.forge.change_check import change_query

    assert "history" not in change_query(("pulls",), {"pulls": "c1"}, first=False)


@pytest.mark.parametrize(
    "commit",
    [{"associatedPullRequests": None}, {"associatedPullRequests": {"nodes": [{"number": 7, "mergedAt": "soon"}]}}],
)
def test_s048_21_an_unreadable_commit_fails_the_check(commit: dict[str, Any]) -> None:
    answer = graphql_answer()
    answer["data"]["repository"]["defaultBranchRef"]["target"]["history"]["nodes"] = [commit]
    with pytest.raises(ShipmillError, match="for a commit of the default branch"):
        changed(answer)
    del answer["data"]["repository"]["defaultBranchRef"]["target"]["history"]
    with pytest.raises(ShipmillError, match="no history for the default branch"):
        changed(answer)


# -- S-048-22: the QUIET lines


def test_s048_22_open_pull_requests_group_by_their_heads_rollup() -> None:
    none_yet = pull(775)
    none_yet["commits"]["nodes"][0]["commit"]["statusCheckRollup"] = None
    draft, fork = pull(776, rollup="FAILURE"), pull(777, rollup="FAILURE")
    draft["isDraft"], fork["isCrossRepository"] = True, True
    pulls = [*in_flight_answer()["data"]["repository"]["pulls"]["nodes"], pull(778, rollup="ERROR")]
    found = changed(graphql_answer(pulls=[*pulls, none_yet, draft, fork]))
    assert found.flight == Flight(
        (771, 773, 775), (772,), (774, 778), None, drafts=(776,), default_branch="main"
    )  # #914: a draft is open
    with pytest.raises(ShipmillError, match="check rollup 'NEW'"):
        changed(graphql_answer(pulls=[pull(9, rollup="NEW")]))


def test_s048_22_the_line_reads_as_the_specs_example() -> None:
    result = LastResult(GateSession("5f"), ItemLine("PRS_OPEN #770"), NOW - dt.timedelta(hours=3))
    flight = InFlight((771, 773), (772,), (), Landed(770, NOW - dt.timedelta(hours=3)), result=result)
    assert flight.line(NOW) == (
        "in flight: 2 wait on CI (#771, #773), 1 waits to land (#772); last landed #770 3 h ago;"
        " last result: session 5f on PRS_OPEN #770, ended 3 h ago"
    )
    failing = InFlight((771,), (772, 773), (774,), None, result=None)
    assert failing.line(NOW).startswith(
        "in flight: 1 waits on CI (#771), 2 wait to land (#772, #773), 1 fails CI (#774);"
    )


def test_s048_22_each_part_has_its_wording_when_there_is_none() -> None:
    assert InFlight((), (), (), None, result=None).line(NOW) == NONE_LINE


# -- S-048-25: --json and tick.json


def test_s048_25_tick_json_round_trips_in_flight(tmp_path: Path) -> None:
    result = LastResult(GateSession("s1"), ItemLine("INCIDENT_OPEN #9"), NOW)
    flight = InFlight((771,), (), (774,), Landed(770, NOW), result=result)
    record = TickRecord(NOW, "QUIET", "no change since x; in flight: ...", None, None, None, flight)
    path = tmp_path / TICK
    save_tick(path, record)
    assert load_tick(path) == record
    data = json.loads(path.read_text(encoding="utf-8"))
    data["in_flight"]["ci"] = ["#771"]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ShipmillError, match=r"tick\.json is malformed \(in_flight\.ci must be a pull request number\)"):
        load_tick(path)


# -- #853: a person's pull request waits on that person, not to land


def held(number: int, *logins: str, label: str = "role:maintainer") -> dict[str, Any]:
    """An open pull request the maintainer holds for their own merge: labelled and assigned"""
    found: dict[str, Any] = pull(number)
    found["labels"]["nodes"] = [{"name": label}]
    found["assignees"]["nodes"] = [{"login": login} for login in logins]
    return found


def test_853_tick_json_round_trips_with_person_and_reads_one_written_before_it(tmp_path: Path) -> None:
    flight = InFlight((), (772,), (), None, result=None, with_person=((160, ("romamo",)),))
    record = TickRecord(NOW, "QUIET", "no change since x; in flight: ...", None, None, None, flight)
    path = tmp_path / TICK
    save_tick(path, record)
    assert load_tick(path) == record
    assert flight.line(NOW).startswith("in flight: 1 waits to land (#772), 1 waits on @romamo (#160);")
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["in_flight"]["with_person"]  # a tick.json a shipmill before #853 wrote
    path.write_text(json.dumps(data), encoding="utf-8")
    loaded = load_tick(path)
    assert loaded is not None and loaded.in_flight == InFlight((), (772,), (), None, result=None)
    data["in_flight"]["with_person"] = [{"number": 160, "assignees": ["not a login"]}]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ShipmillError, match=r"in_flight\.with_person\.assignees must be a list of logins"):
        load_tick(path)


# -- #914: a draft is open, so a quiet tick never reads "no open pull request" while one is


def app_draft(number: int) -> dict[str, Any]:
    found: dict[str, Any] = pull(number)
    found["isDraft"] = True
    found["author"] = {"__typename": "Bot", "login": "shipmill-app"}
    return found


def test_914_known_names_each_pull_requests_author_as_gh_pr_list_does() -> None:
    """watch_state.py tells the App's draft from a person's by its author: --known holds it as
    gh pr list prints it, an App's login as app/<slug>"""
    found = changed(graphql_answer(pulls=[app_draft(912), pull(3)]))
    prs = json.loads(json.dumps(found.known))["prs"]
    assert {p["number"]: p["author"] for p in prs} == {
        3: {"login": "amy", "is_bot": False},
        912: {"login": "app/shipmill-app", "is_bot": True},
    }
    gh = Gh([graphql_answer()], runs())
    check(REPO, NOW, "incident", (), gh.graphql, gh.read, NOW)
    assert "author { __typename login }" in gh.queries[0]


def test_914_an_enterprise_managed_users_pull_request_never_fails_the_change_check() -> None:
    """Every open pull request's author is read now: an Enterprise Managed User's login, with
    its _shortcode, is a login, so its pull request never makes every tick an ERROR"""
    emu = pull(5)
    emu["author"] = {"__typename": "User", "login": "octocat_acme"}
    found = changed(graphql_answer(pulls=[emu]))
    assert json.loads(json.dumps(found.known))["prs"][0]["author"] == {"login": "octocat_acme", "is_bot": False}
    for odd in ("app/shipmill-app", "", "-amy", "amy_"):
        emu["author"] = {"__typename": "User", "login": odd}
        with pytest.raises(ShipmillError, match="#5's author as something other than a login"):
            changed(graphql_answer(pulls=[emu]))


def test_914_tick_json_round_trips_drafts_and_reads_one_written_before_it(tmp_path: Path) -> None:
    flight = InFlight((), (), (), None, result=None, with_person=(), drafts=(912,))
    record = TickRecord(NOW, "QUIET", "no change since x; in flight: ...", None, None, None, flight)
    path = tmp_path / TICK
    save_tick(path, record)
    assert load_tick(path) == record
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["in_flight"]["drafts"]  # a tick.json a shipmill before #914 wrote
    path.write_text(json.dumps(data), encoding="utf-8")
    loaded = load_tick(path)
    assert loaded is not None and loaded.in_flight == InFlight((), (), (), None, result=None)
    data["in_flight"]["drafts"] = ["#912"]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ShipmillError, match=r"in_flight\.drafts must be a pull request number"):
        load_tick(path)


# -- #2131: a pull request held by a decision or by a conflict neither waits to land nor on CI


def asking(number: int, rollup: str = "SUCCESS", mergeable: str = "MERGEABLE") -> dict[str, Any]:
    """An open pull request labelled needs-decision"""
    found: dict[str, Any] = pull(number, rollup=rollup, mergeable=mergeable)
    found["labels"]["nodes"] = [{"name": "needs-decision"}]
    return found


def conflicting(number: int) -> dict[str, Any]:
    """An open pull request that conflicts with the default branch: GitHub runs no checks on
    its head, so its rollup is null"""
    found: dict[str, Any] = pull(number, mergeable="CONFLICTING")
    found["commits"]["nodes"][0]["commit"]["statusCheckRollup"] = None
    return found


def test_2131_a_needs_decision_pull_request_with_green_checks_waits_on_a_decision_not_to_land() -> None:
    found = changed(graphql_answer(pulls=[asking(1991), asking(1992, rollup="FAILURE"), pull(772)]))
    assert found.flight is not None
    assert (found.flight.decision, found.flight.landing, found.flight.failing) == ((1991, 1992), (772,), ())


def test_2131_a_pull_request_that_conflicts_with_main_and_has_no_checks_conflicts_not_waits_on_ci() -> None:
    found = changed(graphql_answer(pulls=[conflicting(2035), pull(771, rollup="PENDING")]))
    assert found.flight is not None
    assert (found.flight.conflicting, found.flight.ci) == ((2035,), (771,))
    assert found.flight.default_branch == "main"


def test_2131_a_pull_request_both_asking_and_conflicting_counts_once_as_a_decision() -> None:
    found = changed(graphql_answer(pulls=[asking(2040, mergeable="CONFLICTING")]))
    assert found.flight is not None
    assert (found.flight.decision, found.flight.conflicting, found.flight.landing) == ((2040,), (), ())


def test_2131_a_draft_and_a_persons_pull_request_keep_their_groups_ahead_of_decision_and_conflict() -> None:
    draft = asking(2041, mergeable="CONFLICTING")
    draft["isDraft"] = True
    person = held(2042, "romamo")
    person["mergeable"] = "CONFLICTING"
    found = changed(graphql_answer(pulls=[draft, person]))
    assert found.flight is not None
    assert (found.flight.drafts, found.flight.with_person) == ((2041,), ((2042, ("romamo",)),))
    assert (found.flight.decision, found.flight.conflicting) == ((), ())


def test_2131_an_unknown_mergeable_state_is_not_a_conflict() -> None:
    found = changed(
        graphql_answer(pulls=[pull(772, mergeable="UNKNOWN"), pull(771, rollup="PENDING", mergeable="UNKNOWN")])
    )
    assert found.flight is not None
    assert (found.flight.landing, found.flight.ci, found.flight.conflicting) == ((772,), (771,), ())


def test_2131_a_missing_or_unexpected_mergeable_state_fails_the_change_check() -> None:
    with pytest.raises(ShipmillError, match="mergeable state 'MAYBE' for #5"):
        changed(graphql_answer(pulls=[pull(5, mergeable="MAYBE")]))
    missing = pull(5)
    del missing["mergeable"]
    with pytest.raises(ShipmillError, match="mergeable state None for #5"):
        changed(graphql_answer(pulls=[missing]))


def test_2131_the_change_check_reads_mergeable_in_its_one_query_and_leaves_it_out_of_the_signature() -> None:
    gh = Gh([graphql_answer(pulls=[pull(3)])], runs())
    check(REPO, NOW, "incident", (), gh.graphql, gh.read, NOW)
    assert len(gh.queries) == 1 and " mergeable " in gh.queries[0]
    before = changed(graphql_answer(pulls=[pull(3)]))
    assert changed(graphql_answer(pulls=[pull(3, mergeable="CONFLICTING")])).signature == before.signature


def test_2131_the_default_branchs_own_name_is_the_one_a_conflict_names() -> None:
    answer = graphql_answer(pulls=[conflicting(2035)])
    answer["data"]["repository"]["defaultBranchRef"]["name"] = "trunk"
    found = changed(answer)
    assert found.flight is not None and found.flight.default_branch == "trunk"
    assert InFlight.of(found.flight, None).line(NOW).startswith("in flight: 1 conflicts with trunk (#2035);")


def test_2131_tick_json_round_trips_decision_and_conflicting_and_reads_one_written_before_it(tmp_path: Path) -> None:
    flight = InFlight((), (772,), (), None, result=None, decision=(1991,), conflicting=(2035,), default_branch="main")
    record = TickRecord(NOW, "QUIET", "no change since x; in flight: ...", None, None, None, flight)
    path = tmp_path / TICK
    save_tick(path, record)
    assert load_tick(path) == record
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in ("decision", "conflicting", "default_branch"):
        del data["in_flight"][key]  # a tick.json a shipmill before #2131 wrote
    path.write_text(json.dumps(data), encoding="utf-8")
    loaded = load_tick(path)
    assert loaded is not None and loaded.in_flight == InFlight((), (772,), (), None, result=None)
    data["in_flight"]["conflicting"] = [2035]  # a conflict with no branch to name
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ShipmillError, match=r"in_flight\.conflicting needs default_branch"):
        load_tick(path)
    del data["in_flight"]["conflicting"]
    data["in_flight"]["decision"] = ["#1991"]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ShipmillError, match=r"in_flight\.decision must be a pull request number"):
        load_tick(path)
