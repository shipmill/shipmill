"""#3992, spec 009 (S-009-46 to S-009-51): whether the repository is healthy, beside what to do: how a pull request to
merge stands, the goals each step serves, the default branch's checks, what a run left out, and why nobody takes a
piece of work"""

import dataclasses
import datetime as dt
import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from shipmill.commands import status
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import status_schema
from shipmill.domain.gate.status_report import (
    CommitChecks,
    DefaultBranch,
    Gap,
    GapPart,
    OpenWork,
    PullHealth,
    Report,
    Section,
    StatusVerdict,
    TakenBy,
    Work,
    WorkKind,
)
from shipmill.domain.items.item import ItemFacts, MergeState, PullFacts, Rollup
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.listing import Listed, Listing, RecordedWaits
from shipmill.domain.items.pull_plan import goals_served
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.items.verdict import BaseHead
from shipmill.host.disk import mounts
from shipmill.ops.status_facts import pull_of
from shipmill.ops.status_report import GOAL_BY_HAND, GoalSeen, Issue, Row, report
from shipmill.policy.agents import Login
from shipmill.store.cache import Cache, NoReads
from shipmill.store.codec import encode, listing_of, listing_record
from tests.status_said import lines
from tests.test_3843_status_from_kept import GATED, HOUR, directed, gate_here, no_live
from tests.test_3967_status_answer import pull, ref
from tests.test_s158_item_cache import decoded
from tests.test_s169_status import OPEN, VERSION, Reads, checkout, host, shipmill
from tests.test_status_picture import NOW, REPO, facts, gate, job

SHA = "a" * 40
OPENED = NOW - dt.timedelta(days=3)
PARKED = Row("PRS_PARKED", REPO, "WITH_PERSON #8 (@amy)", False, people=((8, ("@amy",)),))
BODY = "Why.\n\n## Plan\n\n- Serves: {}\n- Files: a\n- Order: b\n- Proof: c\n"


def request(number: int, **changes: object) -> Listed:
    found = Listed(
        number, Kind.PULL, "t", NOW, Labels(), head=SHA, rollup=Rollup.SUCCESS, opened=OPENED, conflicts=False
    )
    return dataclasses.replace(found, **changes)  # type: ignore[arg-type]


def merging(**changes: object) -> Report:
    given: dict[str, object] = {"pulls": [pull(8, maintainer=True)], "maintainer": (Login("amy"),)}
    return report(facts(PARKED, **given | changes))


# -- a pull request to merge (S-009-46) --------------------------------------------------------


@pytest.mark.parametrize(
    ("rollup", "conflicts", "checks"),
    [
        (Rollup.SUCCESS, False, CommitChecks.GREEN),
        (Rollup.FAILURE, True, CommitChecks.RED),
        (Rollup.ERROR, None, CommitChecks.RED),
        (Rollup.PENDING, False, CommitChecks.RUNNING),
        (Rollup.EXPECTED, False, CommitChecks.RUNNING),
        (None, False, CommitChecks.NONE),
    ],
)
def test_s009_46_a_merge_step_says_its_checks_its_conflicts_and_since_when_it_waits(
    rollup: Rollup | None, conflicts: bool | None, checks: CommitChecks
) -> None:
    (step,) = merging(requests={8: request(8, rollup=rollup, conflicts=conflicts)}).waits_on_you.items
    assert (step.pull_request, step.since) == (PullHealth(checks, conflicts), OPENED)


def test_s009_46_a_pull_request_the_list_doesnt_have_is_unread_never_green() -> None:
    (step,) = merging().waits_on_you.items
    assert (step.pull_request, step.since) == (PullHealth(CommitChecks.UNREAD, None), None)


def test_s009_46_a_question_on_a_pull_request_keeps_its_own_time_and_an_issue_has_no_health() -> None:
    row = Row("NEEDS_DECISION", REPO, "#8 #5", False, named=(8, 5))
    found = facts(row, issues=[Issue(5, "NEEDS_DECISION")], pulls=[pull(8)], requests={8: request(8)}, asked={8: NOW})
    steps = {s.ref: s for s in report(found).waits_on_you.items}
    assert (steps[ref(8)].since, steps[ref(8)].pull_request) == (NOW, PullHealth(CommitChecks.GREEN, False))
    assert steps[ref(5)].pull_request is None


# -- the goals (S-009-47) ----------------------------------------------------------------------


def test_s009_47_a_goals_open_work_counts_the_pull_request_whose_plan_names_it() -> None:
    plans = Row("PLANS", REPO, "PLAN_DUE G-1", True)
    given = facts(
        PARKED,
        plans,
        pulls=[pull(8, maintainer=True)],
        maintainer=(Login("amy"),),
        requests={8: request(8)},
        serves={8: ("G-1",)},
        goals=(GoalSeen("G-1", "held"),),
    )
    found = report(given)
    assert found.goals[0].open_work == OpenWork(1, (ref(8),))
    (step,), (work,) = found.waits_on_you.items, found.next.items
    assert step.serves == work.serves == ("G-1",)  # the merge and the plan are about one goal
    assert any("opened 2026-10-04, checks green, no conflicts, serves G-1" in line for line in lines(given))


def test_s009_47_an_issue_folded_into_its_pull_request_counts_once_as_that_one() -> None:
    issues = [Issue(5, "IN_PROGRESS", "#8:open"), Issue(6, "NEW")]
    found = report(
        facts(
            OPEN,
            issues=issues,
            pulls=[pull(8)],
            serves={5: ("G-1",), 6: ("G-1",), 8: ("G-2",)},
            goals=(GoalSeen("G-1", "one"), GoalSeen("G-2", "two")),
        )
    )
    assert [g.open_work for g in found.goals] == [OpenWork(2, (ref(8), ref(6))), OpenWork(1, (ref(8),))]
    assert {w.ref: w.serves for w in found.next.items} == {ref(8): ("G-2", "G-1"), ref(6): ("G-1",)}


def test_s009_47_goals_no_read_says_are_null_and_none_named_are_empty() -> None:
    issues = [Issue(5, "NEW"), Issue(6, "NEW")]
    assert [w.serves for w in report(facts(issues=issues, serves={5: ()})).next.items] == [(), None]
    assert [w.serves for w in report(facts(issues=issues)).next.items] == [None, None]


@pytest.mark.parametrize(
    ("serves", "said"),
    [
        ({8: ()}, None),  # its issue's goals are unread, so nobody can say that it serves none
        ({5: ()}, None),
        ({5: (), 8: ()}, ()),
        ({8: ("G-1",)}, ("G-1",)),
        ({5: ("G-1",)}, ("G-1",)),
    ],
)
def test_s009_47_a_pull_request_half_read_never_says_it_serves_no_goal(
    serves: dict[int, tuple[str, ...]], said: tuple[str, ...] | None
) -> None:
    found = facts(OPEN, issues=[Issue(5, "IN_PROGRESS", "#8:open")], pulls=[pull(8)], serves=serves)
    assert [w.serves for w in report(found).next.items] == [said]


@pytest.mark.parametrize(
    ("row_read", "full", "changed", "said"),
    [
        (NOW, NOW - HOUR, NOW - HOUR, ("G-1",)),
        (NOW - 2 * HOUR, NOW - HOUR, NOW - 3 * HOUR, ("G-1",)),  # unchanged since both
        (NOW - 2 * HOUR, NOW, NOW - HOUR, ("G-2",)),  # the row is from before the change
        (NOW - 2 * HOUR, NOW - HOUR, NOW, None),  # a comment after both may have come with an edit
    ],
)
def test_s009_47_goals_read_before_a_pull_request_changed_are_never_said(
    row_read: dt.datetime, full: dt.datetime, changed: dt.datetime, said: tuple[str, ...] | None
) -> None:
    row = PullFacts(SHA, "main", False, MergeState.CLEAN, serves=("G-1",))
    before = dataclasses.replace(pull(8), serves=("G-2",))
    assert pull_of(request(8, updated=changed), (row_read, row), before, full).serves == said


def test_s009_47_with_no_cache_a_pull_request_counts_and_the_issues_goals_are_named_unread(tmp_path: Path) -> None:
    root = directed(tmp_path)
    item = {"number": 8, "title": "t", "body": BODY.format("G-1"), "isDraft": False, "labels": []}
    item |= {"mergeStateStatus": "CLEAN", "baseRefName": "main"}
    issue = TriageRow(4, "NEW", "t", "", 2, 1, "agent", "triage")
    given = host(tmp_path, Reads((OPEN, VERSION), issues=(issue,), pulls=json.dumps([item])))
    found = shipmill(given, "--repo", str(root), "status", "--json", "--fresh").answer
    assert found["goals"][0]["open_work"] == {"total": 1, "refs": [f"{REPO}#8"], "unread": 1}
    assert found["skipped"] == [
        {
            "part": "item_goals",
            "sections": ["waits_on_you", "next", "goals"],
            "count": 1,
            "what": "the goals of 1 open item",
        }
    ]


@pytest.mark.parametrize(
    ("line", "fork", "goals"),
    [
        ("G-1", False, ("G-1",)),
        ("G-2, quality bar (Q-4), G-1, G-2", False, ("G-2", "G-1")),
        ("quality bar", False, ()),
        ("G-1", True, ()),  # D-16: anybody can write a fork's
    ],
)
def test_s009_47_a_plan_names_its_goals_and_a_forks_none(line: str, fork: bool, goals: tuple[str, ...]) -> None:
    assert goals_served(BODY.format(line), fork) == goals
    assert goals_served("Serves: G-1, in words alone", fork) == ()


def test_s009_47_a_live_read_takes_a_pull_requests_goals_from_its_body(tmp_path: Path) -> None:
    def item(number: int, fork: bool) -> dict[str, object]:
        found = {"number": number, "title": "t", "body": BODY.format("G-1"), "isDraft": False, "labels": []}
        return found | {"mergeStateStatus": "CLEAN", "baseRefName": "main", "isCrossRepository": fork}

    root = checkout(tmp_path / "repo")
    given = host(tmp_path, Reads((OPEN, VERSION), pulls=json.dumps([item(8, False), item(9, True)])))
    steps = shipmill(given, "--repo", str(root), "status", "--json").answer["waits_on_you"]["items"]
    assert {s["ref"]: s["serves"] for s in steps if s["ref"]} == {f"{REPO}#8": ["G-1"]}


def test_s009_47_goals_a_full_read_found_are_kept_until_the_pull_request_changes(tmp_path: Path) -> None:
    root = directed(tmp_path)
    state = gate_here(root)
    item = {"number": 8, "title": "t", "body": BODY.format("G-1"), "isDraft": False, "labels": []}
    item |= {"mergeStateStatus": "CLEAN", "baseRefName": "main"}
    reads = Reads((OPEN, VERSION), pulls=json.dumps([item]))
    shipmill(host(tmp_path, reads), "--repo", str(root), "status", "--fresh")
    report_ = json.loads((state / "report.json").read_text(encoding="utf-8"))
    assert report_["serves"] == {"8": ["G-1"]} and "serves" not in report_["pulls"][0]  # another release reads it

    def kept(updated: dt.datetime) -> list[str]:
        def listed(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
            return Listing({8: request(8, updated=updated)}, BaseHead("main", SHA, None))

        given, _ = no_live(tmp_path, now=lambda: NOW + HOUR, listing=listed)
        for path in state.glob("items-v*"):
            path.unlink()
        skipped = shipmill(given, "--repo", str(root), "status", "--json").answer["skipped"]
        return [gap["part"] for gap in skipped]

    assert kept(NOW - HOUR) == ["workflow_runs"]
    assert kept(NOW + HOUR) == ["workflow_runs", "item_goals"]


# -- the default branch (S-009-48) -------------------------------------------------------------


@pytest.mark.parametrize(
    ("base", "said"),
    [
        (BaseHead("trunk", SHA, Rollup.SUCCESS), DefaultBranch("trunk", CommitChecks.GREEN)),
        (BaseHead("main", SHA, Rollup.FAILURE), DefaultBranch("main", CommitChecks.RED)),
        (BaseHead("main", SHA, None), DefaultBranch("main", CommitChecks.NONE)),
        (None, DefaultBranch("main", CommitChecks.UNREAD)),
    ],
)
def test_s009_48_the_default_branch_says_its_checks_or_that_nobody_read_them(
    base: BaseHead | None, said: DefaultBranch
) -> None:
    assert report(facts(base=base)).default_branch == said


# -- what a run leaves out (S-009-49), and its reads (S-009-51) ----------------------------------


def listing(rollup: Rollup | None = Rollup.SUCCESS) -> Listing:
    issue = Listed(4, Kind.ISSUE, "t", NOW, Labels())
    return Listing({4: issue, 8: request(8)}, BaseHead("main", SHA, rollup))


def test_s009_49_a_kept_answer_names_the_runs_it_skipped_and_stays_complete(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    shipmill(host(tmp_path, Reads((VERSION,))), "--repo", str(root), "status", "--fresh")
    cache = Cache(state, NoReads(), listed_mounts=mounts())
    assert cache.keep(REPO, Listing({}, BaseHead("main", SHA, Rollup.SUCCESS)), NOW, None)
    cache.close()
    given, reads = no_live(tmp_path, now=lambda: NOW + HOUR)  # its list read fails, so none is made
    for argv in ((), ("--section", "running")):
        kept = shipmill(given, "--repo", str(root), "status", "--json", *argv).answer
        assert (kept["running"], [gap["part"] for gap in kept["skipped"]], kept["unread"]) == (
            [],
            ["workflow_runs"],
            [],
        )
        assert kept["complete"] is True
    assert all("graphql" not in cmd for cmd in reads.gh)  # S-009-51
    branch = shipmill(given, "--repo", str(root), "status", "--json", "--section", "default_branch").answer
    assert (branch["default_branch"], branch["skipped"]) == ({"name": "main", "ci": "green"}, [])


def test_s009_49_what_is_skipped_changes_no_verdict_and_a_fresh_read_skips_nothing(tmp_path: Path) -> None:
    found = report(facts(skipped=(Gap.of(GapPart.WORKFLOW_RUNS),)))
    assert (found.verdict, found.complete) == (StatusVerdict.IDLE, True)
    root = checkout(tmp_path / "repo", GATED)
    gate_here(root)
    fresh = shipmill(host(tmp_path, Reads((OPEN, VERSION))), "--repo", str(root), "status", "--json", "--fresh").answer
    assert (fresh["skipped"], fresh["default_branch"]["ci"]) == ([], "green")


def test_s009_48_a_kept_answer_never_shows_older_checks_than_the_last_fresh_read(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    cache = Cache(state, NoReads(), listed_mounts=mounts())
    assert cache.keep(REPO, Listing({}, BaseHead("main", SHA, Rollup.SUCCESS)), NOW - 48 * HOUR, None)
    cache.close()

    def red(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
        return Listing({}, BaseHead("main", SHA, Rollup.FAILURE))

    def broken(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
        raise ShipmillError("GitHub is down")

    later, _ = no_live(tmp_path, now=lambda: NOW + HOUR)

    def kept_after(read: object) -> tuple[object, object, object]:
        shipmill(host(tmp_path, Reads((VERSION,)), listing=read), "--repo", str(root), "status", "--fresh")
        whole = shipmill(later, "--repo", str(root), "status", "--json").answer
        part = shipmill(later, "--repo", str(root), "status", "--json", "--section", "default_branch").answer
        assert part["default_branch"] == whole["default_branch"]
        return whole["default_branch"]["ci"], whole["oldest_fact_at"], part["oldest_fact_at"]

    old, new = (f"{at:%Y-%m-%dT%H:%M:%S}+00:00" for at in (NOW - 48 * HOUR, NOW))
    assert kept_after(broken) == ("green", old, old)  # the old list still, and the answer says how old
    assert kept_after(red) == ("red", new, new)


def test_s009_51_the_open_items_are_listed_once_for_all_of_it_and_a_failed_list_is_unread(tmp_path: Path) -> None:
    root, listed = checkout(tmp_path / "repo"), []

    def once(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
        listed.append(repo)
        return listing(Rollup.FAILURE)

    def broken(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
        raise ShipmillError("GitHub is down")

    def ran(read: object) -> dict[str, object]:
        given = host(tmp_path, Reads((VERSION,)), listing=read)
        return shipmill(given, "--repo", str(root), "status", "--json").answer

    assert ran(once)["default_branch"] == {"name": "main", "ci": "red"} and listed == [REPO]
    failed = ran(broken)
    assert failed["default_branch"] == {"name": "main", "ci": "unread"}
    assert (failed["complete"], [gap["part"] for gap in failed["unread"]]) == (False, ["open_items"])  # type: ignore[attr-defined]


def test_s009_51_the_schema_says_the_security_alerts_are_not_read() -> None:
    assert "security alerts" in str(status_schema.whole()["description"])


def test_s009_51_the_cache_keeps_what_the_answer_says_of_a_pull_request() -> None:
    kept = listing_of(listing_record(listing()))
    assert kept == listing() and kept.items[8].opened == OPENED and kept.items[8].conflicts is False
    found = PullFacts(SHA, "main", False, MergeState.CLEAN, serves=("G-1",))
    facts_ = ItemFacts(ref(8), Kind.PULL, pull=found)
    assert decoded(encode(facts_, NOW)).facts == facts_
    with pytest.raises(ShipmillError, match="goals"):
        PullFacts(SHA, "main", False, MergeState.CLEAN, serves=("quality bar",))


# -- why nobody takes it (S-009-50) --------------------------------------------------------------


def whys(*rows: Row, **changes: object) -> list[tuple[TakenBy, str | None]]:
    return [(w.taken_by, w.why) for w in report(facts(*rows, **{"issues": [Issue(5, "NEW")]} | changes)).next.items]


def test_s009_50_work_nobody_takes_says_why_and_other_work_says_nothing() -> None:
    nobody = TakenBy.NOBODY
    assert whys() == [(TakenBy.GATE, None)]
    assert whys(gate=gate(agents=None)) == [(nobody, "no gate takes work here: .github/shipmill.toml has no [agents]")]
    assert whys(Row("HOLD", "#3", "freeze", False, fix="close it")) == [(nobody, "the gate is on hold: #3")]
    assert whys(gate=gate(job=job(loaded=False))) == [(nobody, "the gate's job on this host is not loaded")]
    idle = Row("GATE_IDLE", "ISSUES NEW #5", "idle since yesterday", False)
    assert whys(idle) == [(nobody, "the gate stopped handing it out until it changes")]
    goal, retro = (
        Row("PLANS", REPO, "PLAN_DUE G-1", True),
        Row("DIRECTION_DUE", REPO, "G-1 met for 4 weeks; G-6 stalled for 3 weeks", True),
    )
    assert whys(goal, issues=[]) == [(nobody, "no gate takes a goal's plan or review, so a person starts it")]
    assert whys(retro, issues=[]) == [(nobody, "the weekly retro does it, which no gate runs")]
    assert [w.serves for w in report(facts(retro)).next.items] == [("G-1", "G-6")]


@pytest.mark.parametrize(("by", "why"), [(TakenBy.NOBODY, None), (TakenBy.GATE, "a reason")])
def test_s009_50_a_reason_goes_with_nobody_alone(by: TakenBy, why: str | None) -> None:
    with pytest.raises(ValueError, match="exactly when nobody takes it"):
        Work(ref(5), "t", WorkKind.BUILD, by, why)


def test_s009_49_the_parts_a_section_needs() -> None:
    goals, listed = Gap.of(GapPart.GOALS_REPORT), Gap.of(GapPart.OPEN_ITEMS)
    assert status.Needs(Section.DEFAULT_BRANCH).gaps((goals, listed)) == (listed,)


def test_s009_50_a_kept_goal_found_overdue_since_says_why_nobody_takes_its_review_and_the_goal_it_serves() -> None:
    """Beside #3993: the review a passed date asks for has the same why and goal a listed one has"""
    rows = (Row("GOALS", REPO, "G-1 no measure, written", False), Row("PLANS", REPO, "PLAN_DUE G-1", True))
    seen = (GoalSeen("G-1", "a repository runs the loop", "2026-10-06"),)
    (work,) = report(facts(*rows, goals=seen, goals_read=NOW - dt.timedelta(days=2))).next.items
    assert (work.title, work.taken_by) == ("G-1 is past its date: review it", TakenBy.NOBODY)
    assert (work.why, work.serves) == (GOAL_BY_HAND, ("G-1",))
