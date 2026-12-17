"""S-160-25 (#2960, spec 160 part 3c-5): on a plan fixture shaped like #2947's report (a plan body
under its revisions, no answer, past its answer date), `model.derive` gives the PLAN_OPEN and
PLAN_OVERDUE rows `intake.plan_state` gives the same plans, with the same answer dates, from the
`plan`, `plan-revised` and `plan-recheck` markers and the `read answer=` readings the item cache
holds, and `items show --compare` reports `same` for each. The two readers read one rule,
`plan_rule`: each turns a plan's comments into `plan_rule.Said`, intake from their text, derive from
their markers. A held plan is the follow-up (`plan_rule.open_plan`): derive leaves the triage read's
reading"""

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from shipmill import items_show, model, plan_rule, question_family, readings
from shipmill.agent_marker import marked
from shipmill.item_cache import Cache
from shipmill.model import GateRecord, Holder, Marker, Walk, WalkReading
from shipmill.state import intake, triage

from . import plans, verdicts
from .test_s158_item_cache import LOCAL, REPO, Clock, Forge, ref
from .test_s158_pull_rows import NOW, RETRY, GitHub, no_process

BOT = "shipmill-app[bot]"
MAINTAINERS = frozenset({"amy"})
DAY = dt.timedelta(days=1)


def at(day: str, hour: int = 10) -> str:
    return f"2026-{day}T{hour:02d}:00:00Z"


def node(body: str, when: str, *, author: str = BOT, association: str = "NONE", cid: int) -> dict[str, Any]:
    """A comment as the GitHub read gives it"""
    return {
        "body": body,
        "createdAt": when,
        "lastEditedAt": None,
        "databaseId": cid,
        "author": {"__typename": "Bot" if author.endswith("[bot]") else "User", "login": author.removesuffix("[bot]")},
        "authorAssociation": association,
    }


def plan_issue(number: int, created: str, *comments: dict[str, Any], goal: str = "G-1") -> dict[str, Any]:
    """#2947's plan issue: the App's plan body under the goal-plan label, product intake's plan
    verdict, then comments"""
    verdict = node(marked(verdicts.plan(goal, ". The plan waits on your accept.")), created, cid=number * 100)
    return {
        "number": number,
        "title": f"Plan for {goal}",
        "url": f"https://github.com/{REPO}/issues/{number}",
        "state": "OPEN",
        "stateReason": None,
        "createdAt": created,
        "updatedAt": "2026-12-15T09:00:00Z",
        "lastEditedAt": None,
        "closedAt": None,
        "body": plans.body(goal, work=("W-1 feature: A release cut", "W-2 fix: The tag")),
        "author": {"__typename": "Bot", "login": BOT.removesuffix("[bot]")},
        "authorAssociation": "NONE",
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": "goal-plan"}]},
        "timelineItems": {"nodes": []},
        "comments": {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": [verdict, *comments]},
    }


def relay(when: str, cid: int, **keys: object) -> dict[str, Any]:
    """The App's relay of amy's answer, given in a session"""
    return node(
        marked(f"{question_family.relay_pair(REPO, by='amy', **keys)}\n\nRelayed by Claude Code."), when, cid=cid
    )


def read(when: str, cid: int, of: dict[str, Any], **keys: object) -> dict[str, Any]:
    """The App's readings comment reading a person's reply once (spec 160 section 3)"""
    reading = Marker.of("read", REPO, of=str(of["databaseId"]), edited=of["createdAt"], v=1, **keys)
    (body,) = readings.bodies([reading], REPO)
    return node(body, when, cid=cid)


# -- the fixture: #2947's plans, at NOW (2026-12-15 09:04 UTC)

AMY_WAIT = node("Give me until the 22nd.", at("12-10"), author="amy", association="OWNER", cid=1021)
OPEN = plan_issue(101, at("12-12"), goal="G-1")  # within its answer date, 2026-12-19
REVISED = plan_issue(  # revised twice, then amy's reply sets the date: 2026-12-22
    102,
    at("11-25"),
    node(plans.revised(2), at("12-03"), cid=1022),
    node(plans.revised(3), at("12-09"), cid=1023),
    AMY_WAIT,
    read(at("12-10", 11), 1024, AMY_WAIT, answer_by="2026-12-22"),
    goal="G-2",
)
RECHECKED = plan_issue(  # held until 2026-12-01, re-checked after: 2026-12-19
    103,
    at("11-20"),
    relay(at("11-21"), 1031, answer="hold", until="2026-12-01"),
    node(plans.recheck(), at("12-12"), cid=1032),
    goal="G-3",
)
# revised once, due 2026-12-08, no answer
OVERDUE = plan_issue(104, at("11-20"), node(plans.revised(2), at("12-01"), cid=1041), goal="G-4")
# each plans its own goal: of a goal's open plans, all but the newest read PLAN_REPLACED (S-106-10)
FIXTURE = {101: OPEN, 102: REVISED, 103: RECHECKED, 104: OVERDUE}
EXPECTED = {
    101: ("PLAN_OPEN", "2026-12-19"),
    102: ("PLAN_OPEN", "2026-12-22"),
    103: ("PLAN_OPEN", "2026-12-19"),
    104: ("PLAN_OVERDUE", "2026-12-08"),
}

# out of scope: held until a date still ahead, and held until an item
HELD = plan_issue(105, at("12-01"), relay(at("12-02"), 1051, answer="hold", until="2027-01-10"), goal="G-5")
HELD_ON = plan_issue(106, at("12-01"), relay(at("12-02"), 1061, answer="hold", item="#7"), goal="G-6")


def rules() -> triage.TriageRules:
    """The production rules as `status --item` sets the triage read up for the App"""
    return triage.rules_of(["--role", "maintainer=amy", "--bot-login", BOT], Path("."), RETRY, GitHub(), no_process)


def intake_row(issue: dict[str, Any]) -> intake.PlanRow:
    """The plan's row as the intake read gives it: plan_state, then dated (plan_rows_read)"""
    holds = intake.gh_holds(REPO, lambda query, variables: pytest.fail("a date hold reads no GitHub"), NOW)
    row = intake.plan_state(
        issue,
        marker="Triage:",
        bot_login=BOT,
        filing=lambda issue, kept: pytest.fail("no plan here is accepted"),
        maintainers=MAINTAINERS,
        holds=holds,
    )
    assert row is not None
    return intake.dated(row, issue, NOW, BOT, "Triage:", MAINTAINERS)


def facts_of(issue: dict[str, Any]) -> model.ItemFacts:
    owner, _, name = REPO.partition("/")
    return triage.issue_facts(issue, (owner, name))


def derived(*issues: dict[str, Any]) -> dict[int, model.Triaged]:
    _, found = model.derive(tuple(facts_of(i) for i in issues), GateRecord(), NOW, rules())
    return {r.number: t for r, t in found.items()}


@pytest.mark.parametrize("number", sorted(FIXTURE))
def test_s160_25_derive_gives_intakes_plan_row_and_answer_date(number: int) -> None:
    row = intake_row(FIXTURE[number])
    found = derived(FIXTURE[number])[number]
    assert (row.state, row.answer_by) == EXPECTED[number]
    assert (found.state, found.answer_by) == (row.state, row.answer_by)
    assert (found.row, found.held_by, found.tier) == (model.PLAN_ROW, Holder.MAINTAINER, None)
    assert found.note == f"waits on your accept, answer by {row.answer_by}"


def test_s160_25_derive_reads_every_plan_of_the_fixture_at_once() -> None:
    found = derived(*FIXTURE.values())
    assert {n: (t.state, t.answer_by) for n, t in found.items()} == EXPECTED


def test_s160_25_the_walk_words_a_plans_reason_as_derive_gives_its_note() -> None:
    plan = plan_rule.Open("PLAN_OVERDUE", dt.date(2026, 12, 8))
    assert f"{model.PLAN_ROW}: {plan.note}" == "PLAN_OPEN: waits on your accept, answer by 2026-12-08"


def status_item(number: int, row: intake.PlanRow) -> dict[str, object]:
    """What `status --item N --json` gives a plan the walk reads on its PLAN_OPEN row (S-149-8):
    the maintainer holds it, nothing chains, and it clears by the walk's reason"""
    return {
        "holder": "maintainer",
        "own": "maintainer",
        "chain": [],
        "root": f"#{number}",
        "clears": f"{model.PLAN_ROW}: {model.plan_waits(row.answer_by)}",
        "walk": "waiting",
    }


def ticked(number: int, row: intake.PlanRow) -> GateRecord:
    """The gate's last tick, which walked the plan waiting on the maintainer"""
    reason = f"{model.PLAN_ROW}: {model.plan_waits(row.answer_by)}"
    return GateRecord(NOW, {ref(number): WalkReading(Walk.WAITING, reason, Holder.MAINTAINER)})


@pytest.mark.parametrize("number", sorted(FIXTURE))
def test_s160_25_items_show_compare_reports_same(tmp_path: Path, number: int) -> None:
    forge = Forge()
    forge.put(facts_of(FIXTURE[number]))
    row = intake_row(FIXTURE[number])
    cache = Cache(tmp_path / "shipmill", forge, Clock(), listed_mounts=LOCAL)
    try:
        shown = items_show.show(cache, ref(number), ticked(number, row), rules(), NOW, DAY).record()["item"]
    finally:
        cache.close()
    assert isinstance(shown, dict)
    assert (shown["state"], shown["row"]) == (row.state, model.PLAN_ROW)
    assert items_show.compared(shown, status_item(number, row)) == ["compare: same"]


@pytest.mark.parametrize(("issue", "state"), [(HELD, "PLAN_HELD"), (HELD_ON, "PLAN_HELD")])
def test_s160_25_a_held_plan_is_the_follow_up_derive_leaves_the_triage_reading(
    issue: dict[str, Any], state: str
) -> None:
    holds = intake.gh_holds(
        REPO, lambda query, variables: {"data": {"repository": {"issueOrPullRequest": {"state": "OPEN"}}}}, NOW
    )
    row = intake.plan_state(
        issue, marker="Triage:", bot_login=BOT, filing=lambda i, k: ("", ""), maintainers=MAINTAINERS, holds=holds
    )
    assert row is not None and row.state == state
    number = int(issue["number"])
    facts = facts_of(issue)
    assert plan_rule.open_plan(facts, {}, bot_login=BOT, maintainers=MAINTAINERS, trusted_only=False, now=NOW) is None
    found = derived(issue)[number]
    assert (found.state, found.row, found.answer_by) == ("TRIAGED", None, None)


def test_s160_25_a_plan_whose_goal_the_direction_dropped_reads_as_intake_reads_it() -> None:
    """Neither reader reads the direction for an open plan's row since PLAN_MALFORMED's retirement
    (3c-4), so a plan of a dropped goal reads its open row in both; the direction's goals in
    derive's context are the follow-up's, should intake read them again"""
    dropped = plan_issue(107, at("12-12"), goal="G-9")
    row = intake_row(dropped)
    found = derived(dropped)[107]
    assert (found.state, found.answer_by) == (row.state, row.answer_by) == ("PLAN_OPEN", "2026-12-19")


def test_s160_25_a_reply_no_reading_covers_leaves_the_triage_reading() -> None:
    """Neither reader reads amy's prose (part 3e): intake reads her unread reply as no answer, and
    derive, holding no text, leaves the triage reading as it was, so the triage read hands it as
    UNREAD until a reading covers it (S-160-13)"""
    reply = node("decline: not now", at("12-13"), author="amy", association="OWNER", cid=1081)
    plan = plan_issue(108, at("12-12"), reply)
    assert intake_row(plan).state == "PLAN_OPEN"
    assert derived(plan)[108].state == "UNREAD"


def test_s160_25_a_newer_open_plan_of_the_goal_replaces_it_among_the_facts() -> None:
    older, newer = plan_issue(109, at("12-10")), plan_issue(110, at("12-12"))
    found = derived(older, newer)
    assert found[109].state == "TRIAGED" and found[110].state == "PLAN_OPEN"


def test_s160_25_an_accept_then_an_edit_reopens_the_plan_dated_from_the_edit() -> None:
    plan = plan_issue(111, at("12-01"), relay(at("12-02"), 1111, answer="accept"))
    plan["lastEditedAt"] = at("12-12")
    row = intake_row(plan)
    found = derived(plan)[111]
    assert (row.state, row.answer_by) == (found.state, found.answer_by) == ("PLAN_OPEN", "2026-12-19")
