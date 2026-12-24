"""An accepted opportunity names its goal, and one open plan per goal (spec 106, #1742):
ACCEPTED_INTO, GOAL_PROPOSAL_DUE, NEEDS_GOAL, PLAN_DUE for a request or an accepted opportunity
with or without an open plan, PLAN_REPLACED, and an opportunity filed as its own head"""

import datetime as dt
import re
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

from shipmill.domain.items import intake_rows

from . import items, plans
from .test_intake_plans import (
    BOT,
    GOALS,
    PLANS_NOW,
    Fake,
    carrier,
    comment,
    full_plan,
    issue,
    ist,
    open_plan,
    owner,
    plan_states,
)

__all__ = ["ist"]  # the module fixture

ROOT = Path(__file__).resolve().parents[1] / "skills" / "product-intake"
AFTER = dt.datetime(2026, 11, 28, tzinfo=dt.UTC)  # accepted after spec 106's build
BEFORE = dt.datetime(2026, 11, 20, tzinfo=dt.UTC)


def opp(number: int, *replies: str, serves: str = "") -> dict[str, Any]:
    """An opportunity labelled accepted, with the maintainer's replies, filed by the App, so its
    `item serves=` pair counts (D-62)"""
    goals = re.findall(r"G-\d+", serves)
    body = items.body(f"## Problem\n\nSlow.\n\n{serves}\n", serves=goals) if serves else "## Problem\n\nSlow.\n"
    replies_ = [owner(r, 10 + i) for i, r in enumerate(replies)]
    return issue(number, *replies_, body=body, labels=("opportunity", "planned"), author="shipmill-app", bot=True)


def classify(
    ist: ModuleType, issues: list[dict[str, Any]], reads: dict[int, Any], open_issues: Sequence[dict[str, Any]] = ()
) -> dict[int, tuple[str, str]]:
    goals = [
        ist.Goal("G-1", "a. Check: c. By: 2026-12-31", "goal"),
        ist.Goal("G-2", "Held: x. Threshold: t. Source: s", "measure"),
        ist.Goal("G-3", "b. Check: c. By: 2026-12-31. Met: 2026-11-01", "goal", "met"),
        ist.Goal("G-4", "People hear"),
    ]
    items = [intake_rows.Item(int(i["number"]), "opportunity", "t", 0, state="ACCEPTED") for i in issues]
    intake = ist.Intake("propose", [], [], {}, open_issues=list(open_issues), opportunity_issues=issues)
    found = ist.opportunity_goals(items, intake, goals, reads, "Triage:", BOT, frozenset())
    return {i.number: (i.state, i.note) for i in found}


# -- S-106-22, S-106-24 ---------------------------------------------------------------------


def test_s106_22_an_accepted_opportunity_reads_into_its_goal(ist: ModuleType) -> None:
    issues = [opp(40, "accept G-1"), opp(41, serves="Serves: G-1"), opp(42, "Accept g-1.")]
    reads = {n: ist.Accepted(AFTER, None) for n in (40, 41, 42)}
    assert classify(ist, issues, reads) == {
        40: ("ACCEPTED_INTO", "G-1"),
        41: ("ACCEPTED_INTO", "G-1"),
        42: ("ACCEPTED_INTO", "G-1"),
    }


def test_s106_24_a_new_goal_waits_on_its_proposal_and_no_goal_needs_one(ist: ModuleType) -> None:
    proposal = issue(60, labels=("goal-proposal",), author="shipmill-app", bot=True)
    issues = [opp(50, "accept new goal"), opp(51, "accept new goal"), opp(52)]
    issues += [opp(54, "accept G-3"), opp(55, "accept G-4"), opp(56, "accept G-9"), opp(57, serves="Serves: G-1, G-4")]
    reads = {int(i["number"]): ist.Accepted(AFTER, None) for i in issues} | {51: ist.Accepted(AFTER, 60)}
    found = classify(ist, issues, reads, [proposal])
    assert found[50] == ("GOAL_PROPOSAL_DUE", "open its goal proposal")
    assert found[51] == ("GOAL_PROPOSED", "goal proposal #60 waits on your answer")
    assert found[52][0] == found[57][0] == "NEEDS_GOAL" and found[52][1].startswith("names no goal")
    for number, goal in ((54, "G-3"), (55, "G-4"), (56, "G-9")):  # met, no kind, unlisted (a measure: #2324)
        assert found[number] == (
            "NEEDS_GOAL",
            f"{goal} is no goal still open: answer `accept G-<n>` or `accept new goal`",
        )
    assert "GOAL_PROPOSAL_DUE" in intake_rows.ACTION and "NEEDS_GOAL" not in intake_rows.ACTION


def test_s106_24_an_accept_naming_a_measure_is_its_plan_request(ist: ModuleType) -> None:
    """#2324 (D-152): `accept G-<n>` naming a standing measure counts as that measure's request,
    so it reads ACCEPTED_INTO the measure; a plain accept whose `Serves:` names a measure, and an
    accept naming a goal the direction no longer lists, still read NEEDS_GOAL"""
    issues = [opp(53, "accept G-2"), opp(58, "Accept g-2."), opp(59, serves="Serves: G-2"), opp(56, "accept G-9")]
    found = classify(ist, issues, {int(i["number"]): ist.Accepted(AFTER, None) for i in issues})
    assert found[53] == found[58] == ("ACCEPTED_INTO", "G-2")
    assert found[59] == ("NEEDS_GOAL", "G-2 is a measure no accept names: answer `accept G-<n>` or `accept new goal`")
    assert found[56] == ("NEEDS_GOAL", "G-9 is no goal still open: answer `accept G-<n>` or `accept new goal`")


def measure_rows(ist: ModuleType, fake: Fake, into: dict[str, Any] | None, room: int = 1) -> dict[str, tuple[str, str]]:
    """The plan rows of a goal (G-1) and a measure (G-2), with room under a WIP limit of 2"""
    intake = ist.fetch(
        "o/r",
        label="opportunity",
        accepted="planned",
        marker="Triage:",
        skip=set(intake_rows.SKIP_LABELS),
        categories=None,
        autonomy="propose",
        run=fake,
    )
    goals = [
        ist.Goal("G-1", "Ship. Check: c. By: 2026-12-31", "goal"),
        ist.Goal("G-2", "Held: a. Threshold: t. Source: s", "measure"),
    ]
    found = ist.fetch_plans(
        "o/r",
        intake,
        now=PLANS_NOW,
        goals=lambda: goals,
        marker="Triage:",
        bot_login=BOT,
        wip=2,
        room=lambda limit: room,
        run=fake,
        filing=lambda issue, kept: ("PLAN_FILED", ""),
        into=into,
    )
    return {r.goal: (r.state, r.note) for r in found if r.kind == "goal"}


def test_s106_22_a_measures_plan_takes_the_opportunity_its_accept_names(ist: ModuleType) -> None:
    """#2324: the measure's plan is due for the opportunity accepted into it, with or without an
    open plan and without room, as for a request; a measure nobody asked for still reads no plan
    (S-105-10)"""
    into = {"G-2": (53, dt.datetime(2026, 10, 2, tzinfo=dt.UTC))}
    assert measure_rows(ist, Fake(), into, room=0)["G-2"] == ("PLAN_DUE", "opportunity #53 accepted")
    plan = opened(open_plan(20, body=full_plan("G-2")), "2026-10-01T09:00:00Z")
    assert measure_rows(ist, Fake(plans=[plan]), into)["G-2"] == ("PLAN_DUE", "opportunity #53 accepted")
    assert "G-2" not in measure_rows(ist, Fake(), None)
    assert "G-2" not in measure_rows(ist, Fake(), {"G-1": (40, dt.datetime(2026, 10, 2, tzinfo=dt.UTC))})


def test_s106_24_an_accepted_opportunitys_measure_reaches_its_plan(ist: ModuleType) -> None:
    """#2324: the opportunity read ACCEPTED_INTO a measure becomes that measure's plan trigger"""
    issues = [opp(53, "accept G-2")]
    rows = ist.opportunity_goals(
        [intake_rows.Item(53, "opportunity", "t", 0, state="ACCEPTED")],
        ist.Intake("propose", [], [], {}, opportunity_issues=issues),
        [ist.Goal("G-2", "Held: a. Threshold: t. Source: s", "measure")],
        {53: ist.Accepted(AFTER, None)},
        "Triage:",
        BOT,
        frozenset(),
    )
    assert intake_rows.accepted_into(rows, {53: ist.Accepted(AFTER, None)}) == {"G-2": (53, AFTER)}


def test_s106_24_the_skill_reads_a_measures_accept_as_its_request() -> None:
    """#2324: SKILL.md, plan.md, and docs/flow.md say an accept naming a measure is its plan request"""
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    plan = (ROOT / "references" / "plan.md").read_text(encoding="utf-8")
    flow = (ROOT.parents[1] / "docs" / "flow.md").read_text(encoding="utf-8")
    assert "or an opportunity you accept with `accept G-<n>` naming it" in flow
    assert "or a standing measure its `accept G-<n>` names" in flow
    into = next(line for line in skill.splitlines() if line.startswith("| ACCEPTED_INTO |"))
    needs = next(line for line in skill.splitlines() if line.startswith("| NEEDS_GOAL |"))
    assert "a standing measure its `accept G-<n>` names" in into
    assert "a measure no `accept G-<n>` names" in needs
    assert "an `accept G-<n>` naming it on an accepted opportunity counts as that request" in plan
    assert "an `accept G-<n>` naming it on an accepted opportunity counts as that request" in skill


def test_s106_24_an_opportunity_accepted_before_the_build_reads_as_before(ist: ModuleType) -> None:
    issues = [opp(40, "accept G-1"), opp(41)]
    reads = {40: ist.Accepted(BEFORE, None), 41: ist.Accepted(None, None)}
    assert classify(ist, issues, reads) == {40: ("ACCEPTED", ""), 41: ("ACCEPTED", "")}


def test_s106_22_only_a_trusted_accept_names_the_goal(ist: ModuleType) -> None:
    stranger = issue(40, comment("accept G-1", 10, association="NONE", author="x"), labels=("opportunity", "planned"))
    assert classify(ist, [stranger], {40: ist.Accepted(AFTER, None)})[40][0] == "NEEDS_GOAL"


def test_s106_22_accepted_reads_the_label_time_and_parent(ist: ModuleType) -> None:
    nodes = [
        {
            "number": 40,
            "parent": {"number": 60},
            "timelineItems": {
                "nodes": [
                    {"createdAt": "2026-11-20T10:00:00Z", "label": {"name": "planned"}},
                    {"createdAt": "2026-11-28T10:00:00Z", "label": {"name": "planned"}},
                    {"createdAt": "2026-11-29T10:00:00Z", "label": {"name": "other"}},
                ]
            },
        }
    ]

    def run(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        assert "states: OPEN" in query and variables["label"] == "planned"
        return {"data": {"repository": {"issues": {"pageInfo": {"hasNextPage": False}, "nodes": nodes}}}}

    assert ist.accepted_reads("o/r", "planned", run) == {
        40: ist.Accepted(dt.datetime(2026, 11, 28, 10, tzinfo=dt.UTC), 60)
    }


class LabelWindows:
    """A GraphQL runner that answers each issue's label events as GitHub windows them: the
    newest `last: N`, older ones only by `before: $cursor`, with the window's pageInfo"""

    def __init__(self, events: dict[int, list[str]]) -> None:
        self.events = {
            number: [
                {"createdAt": f"2026-11-28T{i // 60:02d}:{i % 60:02d}:00Z", "label": {"name": name}}
                for i, name in enumerate(names)
            ]
            for number, names in events.items()
        }
        self.asked: list[str] = []

    def window(self, query: str, number: int, before: int) -> dict[str, Any]:
        last = int(query.split("timelineItems(itemTypes: [LABELED_EVENT], last: ", 1)[1].split(")", 1)[0].split(",")[0])
        start = max(0, before - last)
        info = {"hasPreviousPage": start > 0, "startCursor": str(start)}
        return {"pageInfo": info, "nodes": self.events[number][start:before]}

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        self.asked.append(query)
        if "before: $cursor" in query:
            number = int(variables["number"])
            items = self.window(query, number, int(variables["cursor"]))
            return {"data": {"repository": {"issue": {"timelineItems": items}}}}
        nodes = [
            {"number": n, "parent": None, "timelineItems": self.window(query, n, len(e))}
            for n, e in self.events.items()
        ]
        return {"data": {"repository": {"issues": {"pageInfo": {"hasNextPage": False}, "nodes": nodes}}}}


def test_2554_the_accept_label_older_than_the_window_still_names_its_goal(ist: ModuleType) -> None:
    """#2554: state labels add label events after the accept, so `planned` falls out of the
    newest 10; it still reads its time, and an accept naming a goal no longer open reads
    NEEDS_GOAL, not a plain ACCEPTED handed to the spec gate"""
    churn = ["holder:agent", "step:triage", "zone:intake"] * 4  # 12 label events after the accept
    run = LabelWindows({2168: ["opportunity", "planned", *churn]})
    reads = ist.accepted_reads("o/r", "planned", run)
    assert reads[2168].at == dt.datetime(2026, 11, 28, 0, 1, tzinfo=dt.UTC)
    assert len(run.asked) == 1  # inside the window: no call more
    assert classify(ist, [opp(2168, "accept G-9")], reads)[2168] == (
        "NEEDS_GOAL",
        "G-9 is no goal still open: answer `accept G-<n>` or `accept new goal`",
    )


def test_2554_an_accept_older_than_any_window_pages_its_issue_back(ist: ModuleType) -> None:
    """#2554: past GraphQL's widest window, only the issue that has no accept event in it pages
    its label events back; an issue with no accept event at all reads None"""
    churn = ["holder:agent", "step:triage", "zone:intake"] * 80
    run = LabelWindows({40: ["planned", *churn], 41: ["opportunity", *churn], 42: [*churn, "planned"]})
    reads = ist.accepted_reads("o/r", "planned", run)
    assert reads[40].at == dt.datetime(2026, 11, 28, 0, 0, tzinfo=dt.UTC)
    assert reads[41].at is None
    assert reads[42].at == dt.datetime(2026, 11, 28, 4, 0, tzinfo=dt.UTC)
    assert classify(ist, [opp(40, "accept G-9")], reads)[40][0] == "NEEDS_GOAL"


# -- S-106-10 -------------------------------------------------------------------------------


def goal_rows(ist: ModuleType, fake: Fake, into: dict[str, Any] | None = None) -> dict[str, tuple[str, str]]:
    intake = ist.fetch(
        "o/r",
        label="opportunity",
        accepted="planned",
        marker="Triage:",
        skip=set(intake_rows.SKIP_LABELS),
        categories=None,
        autonomy="propose",
        run=fake,
    )
    found = ist.fetch_plans(
        "o/r",
        intake,
        now=PLANS_NOW,
        goals=lambda: [ist.Goal(i, t) for i, t in GOALS],
        marker="Triage:",
        bot_login=BOT,
        wip=None,
        room=lambda limit: 1,
        run=fake,
        filing=lambda issue, kept: ("PLAN_FILED", ""),
        into=into,
    )
    return {r.goal: (r.state, r.note) for r in found if r.kind == "goal"}


def opened(plan: dict[str, Any], at: str) -> dict[str, Any]:
    return {**plan, "createdAt": at}


def test_s106_10_a_request_or_an_accepted_opportunity_reads_due_with_an_open_plan(ist: ModuleType) -> None:
    plan = opened(open_plan(20), "2026-10-01T09:00:00Z")
    request = opened(issue(25, title="Plan G-1", labels=("goal-plan",), association="OWNER"), "2026-10-02T09:00:00Z")
    assert goal_rows(ist, Fake([request], plans=[plan]))["G-1"] == ("PLAN_DUE", "requested in #25")
    older = opened(request, "2026-09-30T09:00:00Z")  # a plan opened since the request answers it
    assert "G-1" not in goal_rows(ist, Fake([older], plans=[plan]))
    into = {"G-1": (40, dt.datetime(2026, 10, 2, tzinfo=dt.UTC))}
    assert goal_rows(ist, Fake(plans=[plan]), into)["G-1"] == ("PLAN_DUE", "opportunity #40 accepted")
    stale = {"G-1": (40, dt.datetime(2026, 9, 30, tzinfo=dt.UTC))}  # the open plan came after the accept
    assert "G-1" not in goal_rows(ist, Fake(plans=[plan]), stale)
    assert goal_rows(ist, Fake(), into)["G-1"] == ("PLAN_DUE", "opportunity #40 accepted")  # with no plan too


def test_s106_10_the_older_open_plan_reads_replaced_by_the_newer(ist: ModuleType) -> None:
    old, new = opened(open_plan(20), "2026-10-01T09:00:00Z"), opened(open_plan(21), "2026-10-02T09:00:00Z")
    found = plan_states(ist, Fake(plans=[new, old]))
    assert found[20] == ("PLAN_REPLACED", "by #21") and found[21][0] == "PLAN_OPEN"
    assert "PLAN_REPLACED" in ist.PLAN_ACTION


def test_s106_10_a_replaced_plan_is_no_decline(ist: ModuleType) -> None:
    marker = comment(plans.replaced(21, "Replaced by #21."), 12, author="shipmill-app", bot=True)
    replaced = open_plan(20, marker, state="CLOSED", reason="NOT_PLANNED")
    assert 20 not in plan_states(ist, Fake(plans=[replaced]))  # neither declined nor answered
    assert goal_rows(ist, Fake(plans=[replaced]))["G-1"] == ("PLAN_DUE", "no-work")  # its no-work trigger reads on
    by_anyone = comment(plans.replaced(21), 12, association="OWNER", author="maintainer")
    declined = open_plan(20, by_anyone, state="CLOSED", reason="NOT_PLANNED")
    assert plan_states(ist, Fake(plans=[declined]))[20][0] == "PLAN_DECLINED"


# -- S-106-23 -------------------------------------------------------------------------------


def test_s106_23_a_plan_item_naming_an_accepted_opportunity_files_no_issue(ist: ModuleType) -> None:
    body = full_plan().replace("- W-2 feature: A release cut", "- W-2 feature: #401 the opportunity's outcome")
    accepted = open_plan(20, owner("accept", 10), body=body)
    carriers = [carrier(302, "W-3")]
    unlabelled = {401: {"opportunity", "planned"}}
    fake = Fake(plans=[accepted], carriers=carriers, parents={401: ("o/r", 20)})
    states = plan_states(ist, fake, filing=ist.gh_filing("o/r", BOT, fake, unlabelled))
    assert states[20] == ("PLAN_ACCEPTED", "not labelled project: #401")  # not `not filed: W-2`
    labelled = {401: {"opportunity", "planned", "project"}}
    fake = Fake(plans=[accepted], carriers=carriers, parents={401: ("o/r", 20)})
    assert plan_states(ist, fake, filing=ist.gh_filing("o/r", BOT, fake, labelled))[20] == ("PLAN_FILED", "filed: #302")
    assert not any("filedItems" in q for q in fake.asked)  # G-15: the opportunity's item is never looked for
    unlinked = Fake(plans=[accepted], carriers=carriers, parents={401: None})
    note = plan_states(ist, unlinked, filing=ist.gh_filing("o/r", BOT, unlinked, labelled))[20][1]
    assert "not linked: #401" in note
    # a feature item naming any other issue is filed as before
    plain = Fake(plans=[accepted], carriers=carriers, parents={401: ("o/r", 20)})
    assert plan_states(ist, plain, filing=ist.gh_filing("o/r", BOT, plain, {}))[20] == (
        "PLAN_ACCEPTED",
        "not filed: W-2",
    )


def test_s106_22_a_plan_since_the_accept_answers_it_open_or_closed(ist: ModuleType) -> None:
    """the goal's plan opened after the accept takes the opportunity; declined, it isn't proposed again"""
    into = {"G-1": (40, dt.datetime(2026, 10, 2, tzinfo=dt.UTC))}
    declined = opened(open_plan(20, state="CLOSED", reason="NOT_PLANNED"), "2026-10-03T09:00:00Z")
    assert "G-1" not in goal_rows(ist, Fake(plans=[declined]), into)


def test_s106_23_a_closed_opportunity_still_carries_its_item(ist: ModuleType) -> None:
    body = full_plan().replace("- W-2 feature: A release cut", "- W-2 feature: #401 the opportunity's outcome")
    accepted = open_plan(20, owner("accept", 10), body=body)
    closed = {401: ("CLOSED", "COMPLETED")}
    fake = Fake(plans=[accepted], carriers=[carrier(302, "W-3")], parents={401: ("o/r", 20)}, states=closed)
    done = plan_states(ist, fake, filing=ist.gh_filing("o/r", BOT, fake, {401: {"opportunity", "project"}}))[20]
    assert done[0] in ("PLAN_FILED", "PLAN_DONE") and "not filed" not in done[1]


def test_s106_24_a_goal_naming_opportunity_line_carries_its_opener(ist: ModuleType) -> None:
    """D-16: the watch trusts an accepted opportunity by its opener before a session starts
    for it, so each state that names a goal prints author and association, as ACCEPTED does"""
    for state in ("ACCEPTED_INTO", "GOAL_PROPOSAL_DUE", "GOAL_PROPOSED", "NEEDS_GOAL"):
        item = intake_rows.Item(12, "opportunity", "t", 0, state=state, author="drive-by", association="NONE")
        line = intake_rows.json_row(item)
        assert (line["author"], line["association"], line["handed"]) == ("drive-by", "NONE", None), state
