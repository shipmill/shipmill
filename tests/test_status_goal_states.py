"""`shipmill status --item` on a goal, a plan issue, and a project head: its state, who holds
it, and what moves it, as one spec 094 condition (spec 106, S-106-25); without gh or the network"""

import datetime as dt
import json
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.item_links import ItemRead, OpenPull, Reach
from shipmill.item_status import Ref, explain, explain_goal, parse_item
from shipmill.model import GoalRef, Holder, ItemRef, Labels, Who
from shipmill.status import Facts, Issue, Row

from .test_status_item import NONE, Fake
from .test_status_picture import REPO, VERSION_JSON, facts, host, repo_with_release
from .test_status_plan_waits import BOT, INTAKE_STATE, intake_lines, load
from .test_watch_goal_states import first, head, opportunity, spec106_lines
from .test_watch_goal_states import plan as planned
from .test_watch_plans import WATCH_STATE


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load(WATCH_STATE, "watch_state_status_goal_states")


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return load(INTAKE_STATE, "intake_state_status_goal_states")


def status_rows(ws: ModuleType, text: str) -> list[Row]:
    """The watch's --item rows for these intake lines, as `shipmill status` parses them"""
    found = [*ws.plans_rows(text, REPO, BOT).rows, *ws.item_states(text, REPO, BOT)]
    return [Row(r.state, r.subject, r.detail, bool(r.json()["agent"]), r.fix) for r in found]


def read(ws: ModuleType, ist: ModuleType) -> Facts:
    issues = [
        Issue(60, "TRIAGED", verdict="plan"),
        Issue(61, "TRIAGED", verdict="plan"),
        Issue(62, "TRIAGED", verdict="plan"),
        Issue(53, "BLOCKED", note="project #53 held"),
        Issue(54, "BLOCKED", note="project #54 held"),
        Issue(80, "BLOCKED", note="project #53 held"),
        Issue(55, "TRIAGED"),
        Issue(51, "TRIAGED"),
        Issue(45, "TRIAGED"),
    ]
    return facts(*status_rows(ws, spec106_lines(ist)), issues=issues)


def conditions(found: Facts, number: int) -> list[tuple[str, Who, str]]:
    return [
        (c.reason, c.who, c.clears)
        for c in explain(found, Ref(str(number), number, None), lambda _: NONE, None).conditions
    ]


def goal_of(found: Facts, goal: str) -> tuple[str, list[tuple[str, Who, str]]]:
    why = explain_goal(found, GoalRef(goal, goal))
    return why.bucket, [(c.reason, c.who, c.clears) for c in why.conditions]


def test_s106_25_a_goal_names_its_state_holder_and_what_moves_it(ws: ModuleType, ist: ModuleType) -> None:
    found = read(ws, ist)
    assert goal_of(found, "G-2")[0] == "overdue"
    assert goal_of(found, "G-2")[1][0] == (
        "past its horizon 2026-11-01: waits on a session to ask you to extend, rewrite, or drop it",
        Who.AGENT,
        "a gate session opens its goal-review question, then you extend, rewrite, or drop the goal",
    )
    assert goal_of(found, "G-1") == (
        "written",
        [
            (
                "written: its plan #60 waits on your answer",
                Who.MAINTAINER,
                "answer plan #60; shipmill status --item 60 says what holds it",
            )
        ],
    )
    assert goal_of(found, "G-3") == (
        "planned",
        [("planned: its projects run (#51)", Who.AGENT, "its last project closing, when its check is read again")],
    )
    bucket, ((reason, who, _),) = goal_of(found, "G-4")
    assert (bucket, reason, who) == ("met", "met: the direction records it met", Who.EVENT)
    record = explain_goal(found, GoalRef("G-1", "G-1")).record()
    assert record["kind"] == "goal" and record["goal"] == "G-1" and record["bucket"] == "written"
    assert record["conditions"] == [
        {
            "reason": "written: its plan #60 waits on your answer",
            "who": "maintainer",
            "clears": "answer plan #60; shipmill status --item 60 says what holds it",
            "holder": "maintainer",
            "step_kind": "accept",  # S-117-3
        }
    ]
    with pytest.raises(ReleaseError, match="G-9 is no goal of kind goal"):
        explain_goal(found, GoalRef("G-9", "G-9"))
    # a goal proposal's issue reads as the proposal
    assert conditions(found, 45)[0][:2] == ("a goal proposal: waits on your answer", Who.MAINTAINER)


def test_s106_25_a_written_goal_held_by_nobody_owes_no_plan() -> None:
    """#1905: a written goal with no plan due reads holder none, and no agent owes it a plan"""
    found = facts(Row("GOAL_STATE", REPO, "G-5 GOAL_WRITTEN holder=none", False))
    bucket, conds = goal_of(found, "G-5")
    assert (bucket, conds[0][:2]) == ("written", ("written: no plan is due", Who.EVENT))
    due = facts(Row("GOAL_STATE", REPO, "G-5 GOAL_WRITTEN holder=agent", False))
    assert goal_of(due, "G-5")[1][0][:2] == ("written: a plan is due", Who.AGENT)


def test_s106_25_a_plan_names_its_answer_date_overdue_past_it(ws: ModuleType, ist: ModuleType) -> None:
    found = read(ws, ist)
    assert conditions(found, 61)[0] == (
        "triaged as plan: answer due 2026-11-20, overdue",
        Who.MAINTAINER,
        "accept, change, decline, or hold the plan; while it is overdue no held project of the product starts",
    )
    assert conditions(found, 60)[0][:2] == (
        "triaged as plan: waits on the maintainer's answer to the plan, answer by 2026-12-01",
        Who.MAINTAINER,
    )
    assert conditions(found, 62)[0][:2] == (
        "triaged as plan: replaced by #63, waits on product intake to close it",
        Who.AGENT,
    )


def test_1925_a_plan_sent_back_waits_on_product_intake_to_revise_it(ws: ModuleType, ist: ModuleType) -> None:
    """#1925: a plan whose newest answer is an edit newer than its revision (intake reads it
    PLAN_ANSWERED, noted edit) is product intake's to revise, not the maintainer's to answer"""
    plan = [Issue(64, "TRIAGED", verdict="plan")]
    sent_back = intake_lines(planned(ist, 64, "PLAN_ANSWERED", "edit"))
    found = facts(*status_rows(ws, sent_back), issues=plan)
    assert conditions(found, 64) == [
        (
            "triaged as plan and sent back with an edit: waits on product intake to revise it",
            Who.AGENT,
            "a product intake pass revises the plan, then the plan waits on your answer again",
        )
    ]
    # once intake posts the revision, newer than the answer, the plan is open: the maintainer's again
    revised = intake_lines(planned(ist, 64, "PLAN_OPEN", "waits on your answer; answer by 2026-12-08", "2026-12-08"))
    found = facts(*status_rows(ws, revised), issues=plan)
    assert conditions(found, 64)[0][:2] == (
        "triaged as plan: waits on the maintainer's answer to the plan, answer by 2026-12-08",
        Who.MAINTAINER,
    )


def test_s106_25_a_held_project_names_what_it_waits_for(ws: ModuleType, ist: ModuleType) -> None:
    held = Issue(53, "BLOCKED", note="project #53 held")
    # a plan of the product overdue holds every start
    found = read(ws, ist)
    assert conditions(found, 53) == [
        ("held: plan #61 overdue", Who.MAINTAINER, "answer plan #61, then its turn to start")
    ]
    # no plan overdue, every slot taken
    full = intake_lines(head(ist, 53, "PROJECT_HELD", "labelled held")).replace(
        '{"autonomy": "propose"}', first(ist, active=2, limit=2)
    )
    found = facts(*status_rows(ws, full), issues=[held])
    ((reason, who, _),) = conditions(found, 53)
    assert (reason, who) == ("held: a free slot: 2 of 2 active", Who.EVENT)
    assert explain(found, Ref("53", 53, None), lambda _: NONE, None).conditions[0].holder is Holder.POSTPONED
    # room, and the maintainer's held label
    room = intake_lines(head(ist, 53, "PROJECT_HELD", "labelled held")).replace(
        '{"autonomy": "propose"}', first(ist, active=1, limit=2)
    )
    found = facts(*status_rows(ws, room), issues=[held])
    assert conditions(found, 53)[0][:2] == ("held: held by the maintainer", Who.MAINTAINER)
    # a part of a held project waits for its head
    found = read(ws, ist)
    assert conditions(found, 80)[0][:2] == ("its project #53 is held", Who.EVENT)


def test_s106_25_an_open_head_names_its_state(ws: ModuleType, ist: ModuleType) -> None:
    found = read(ws, ist)
    assert conditions(found, 55)[0] == (
        "closing: its work is done, and check #72 waits to be run",
        Who.PERSON,
        "someone other than the builder runs check #72 and closes it",
    )
    assert conditions(found, 51)[0][:2] == (
        "no change for 14 days: waits on a session to ask you to continue, hold, or stop it",
        Who.AGENT,
    )
    active = intake_lines(head(ist, 56, "PROJECT_FOCUS", "1 of 3 parts open", check=73))
    found = facts(*status_rows(ws, active), issues=[Issue(56, "TRIAGED")])
    assert conditions(found, 56)[0][:2] == ("a project in focus: your steps on it come first", Who.MAINTAINER)


def test_s106_25_a_head_whose_check_closed_waits_on_a_session(ws: ModuleType, ist: ModuleType) -> None:
    checked = intake_lines(head(ist, 57, "PROJECT_CLOSING", "check #74 closed; the head is open", check=74))
    found = facts(*status_rows(ws, checked), issues=[Issue(57, "TRIAGED")])
    assert conditions(found, 57)[0] == (
        "closing: check #74 ran and is closed, and the head waits on a session to close it",
        Who.AGENT,
        "triage reads the head UNBLOCKED and a gate session closes it with a comment listing its children,"
        " check #74 among them, or you close it",
    )


def test_2009_an_accepted_opportunity_reads_the_goal_its_accept_names(ws: ModuleType, ist: ModuleType) -> None:
    """#2009: right after `opportunity accept <n> new` (the relay `accept new goal`, then
    `planned`), intake reads it GOAL_PROPOSAL_DUE and `accept G-<n>` ACCEPTED_INTO; `status
    --item` says so, not that it waits on the maintainer to accept or decline it"""
    lines = intake_lines(
        opportunity(ist, 1882, "GOAL_PROPOSAL_DUE", "open its goal proposal"),
        opportunity(ist, 42, "ACCEPTED_INTO", "G-1"),
        opportunity(ist, 43, "GOAL_PROPOSED", "goal proposal #60 waits on your answer"),
        opportunity(ist, 44, "NEEDS_GOAL", "names no goal: answer `accept G-<n>` or `accept new goal`"),
    )
    triaged = [Issue(n, "TRIAGED", verdict="opportunity", proposal=True) for n in (1882, 42, 43, 44, 45)]
    found = facts(*status_rows(ws, lines), issues=triaged)
    assert conditions(found, 1882) == [
        (
            "triaged as opportunity and accepted for a new goal: waits on a session to open its goal proposal",
            Who.AGENT,
            "a gate session opens a goal-proposal issue with it as its sub-issue",
        )
    ]
    assert conditions(found, 42) == [
        (
            "triaged as opportunity and accepted into G-1: waits on G-1's next plan to take it",
            Who.AGENT,
            "a product intake pass proposes G-1's plan with it",
        )
    ]
    assert conditions(found, 43) == [
        (
            "triaged as opportunity and accepted for a new goal: its goal proposal #60 waits on your answer",
            Who.MAINTAINER,
            "answer goal proposal #60; shipmill status --item 60 says what holds it",
        )
    ]
    assert conditions(found, 44) == [
        (
            "triaged as opportunity and accepted into no open goal: waits on a session to ask which goal it serves",
            Who.AGENT,
            "a gate session asks you once; you answer `accept G-<n>` or `accept new goal`",
        )
    ]
    unaccepted = ("triaged as opportunity: waits on the maintainer to accept or decline it", Who.MAINTAINER)
    assert conditions(found, 45)[0][:2] == unaccepted  # not accepted: as before
    assert explain(found, Ref("1882", 1882, None), lambda _: NONE, None).bucket == "parked"


def test_s106_25_an_unreadable_state_row_is_refused(ws: ModuleType, ist: ModuleType) -> None:
    for state in ("GOAL_STATE", "PLAN_STATE", "PROJECT_STATE"):
        bad = facts(Row(state, REPO, "#1 SOMETHING", False, None), issues=[Issue(1, "TRIAGED", verdict="plan")])
        with pytest.raises(ReleaseError, match=f"{state} row is unreadable"):
            conditions(bad, 1) if state != "GOAL_STATE" else explain_goal(bad, GoalRef("G-1", "G-1"))


def test_2009_an_unreadable_opportunity_state_row_is_refused() -> None:
    bad = facts(Row("OPPORTUNITY_STATE", REPO, "#1 ACCEPTED_INTO goal=SECRET", False, None))
    triaged = Issue(1, "TRIAGED", verdict="opportunity", proposal=True)
    with pytest.raises(ReleaseError, match="OPPORTUNITY_STATE row is unreadable"):
        conditions(facts(*bad.rows, issues=[triaged]), 1)


def test_s106_25_item_takes_a_goal_id() -> None:
    assert parse_item("G-3", REPO) == GoalRef("G-3", "G-3")
    assert parse_item("12", REPO) == Ref("12", 12, None)
    with pytest.raises(ReleaseError, match="a goal id"):
        parse_item("goal 3", REPO)


class GoalFake(Fake):
    """The picture's reads, with the watch's --item G-2 rows: G-2's state and its PLANS action"""

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[1].endswith("watch_state.py") and "--item" in cmd:
            self.seen.append(cmd)
            rows: list[dict[str, object]] = [
                {"state": "GOAL_STATE", "subject": REPO, "detail": "G-2 GOAL_OVERDUE holder=agent by=2026-11-01"},
                {"state": "PLANS", "subject": REPO, "detail": "GOAL_OVERDUE G-2", "agent": True, "fix": "x"},
            ]
            lines = [{"agent": False, "fix": None, **r} for r in rows] + [VERSION_JSON]
            text = "".join(json.dumps(r) + "\n" for r in lines)
            return subprocess.CompletedProcess(cmd, 0, text, "")
        return super().__call__(cmd)


def test_s106_25_status_item_explains_a_goal(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo_with_release(tmp_path / "repo")
    fake = GoalFake()
    assert main(["--repo", str(root), "status", "--item", "G-2"], state=fake, login=host) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"{REPO} G-2 (https://github.com/{REPO}/blob/HEAD/docs/product.md): overdue\n")
    assert "  why:  past its horizon 2026-11-01: waits on a session to ask you to extend, rewrite, or drop it\n" in out
    (watch,) = [c for c in fake.seen if c[1].endswith("watch_state.py")]
    assert watch[watch.index("--item") + 1] == "G-2"
    assert not any(c[1].endswith("triage_state.py") for c in fake.seen)  # a goal is no issue: none read
    assert main(["--repo", str(root), "status", "--item", "G-2", "--json"], state=GoalFake(), login=host) == 0
    record = json.loads(capsys.readouterr().out)
    assert (record["kind"], record["goal"], record["bucket"]) == ("goal", "G-2", "overdue")
    assert record["conditions"][0]["who"] == "agent"
    with pytest.raises(ReleaseError, match="G-7 is no goal of kind goal"):
        main(["--repo", str(root), "status", "--item", "G-7"], state=GoalFake(), login=host)


# #2101: a started project's check issue notes the project's progress (triage_state.py's Started)
UNBUILT = "project #646: check waits on its work (no part filed, 0 PR merged)"
UNBUILT_WAITS = (
    "an active project with no part filed and no pull request linked: nothing is being built yet",
    Who.AGENT,
    "triage takes it up as any issue (the spec gate first, for a feature), then its parts, or pull requests"
    " opening with the `item part_of=#646` pair (`pr open --part-of`), build it",
)


def test_2101_an_active_project_with_no_part_or_pull_request_names_what_is_next(
    ws: ModuleType, ist: ModuleType
) -> None:
    """#2101: an active head with no part filed and no pull request linked is not being built:
    it names its next step, not "its parts are being built"; its own triage line follows"""
    lines = intake_lines(head(ist, 646, "PROJECT_ACTIVE", "no part filed", check=656))
    issues = [Issue(646, "TRIAGED", verdict="feature"), Issue(656, "BLOCKED", note=UNBUILT)]
    found = facts(*status_rows(ws, lines), issues=issues)
    assert conditions(found, 646) == [
        UNBUILT_WAITS,
        (
            "triaged as feature: waits on its spec",
            Who.AGENT,
            "the spec gate opens its spec, which the maintainer approves",
        ),
    ]
    building = "an active project: its parts are being built"
    for progress in ("1 of 2 parts open", "no part filed, a PR open"):  # its work runs: as before
        notes = [issues[0], Issue(656, "BLOCKED", note=f"project #646: check waits on its work ({progress})")]
        assert conditions(facts(*status_rows(ws, lines), issues=notes), 646)[0][0] == building
    assert conditions(facts(*status_rows(ws, lines), issues=issues[:1]), 646)[0][0] == building  # no check read


def test_2101_an_answered_plan_waits_on_product_intake_not_on_the_maintainer(ws: ModuleType, ist: ModuleType) -> None:
    """#2101: a plan holding a relayed decline (D-68) that intake hasn't taken up yet is listed
    in the PLANS row's PLAN_ANSWERED part, and waits on a product intake pass, with the time of
    the gate's next PLANS hand when its backoff names it"""
    plan = [Issue(190, "TRIAGED", verdict="plan")]
    declined = status_rows(ws, intake_lines(planned(ist, 190, "PLAN_ANSWERED", "decline")))
    answered = "triaged as plan and answered: waits on product intake to take up the answer"
    clears = "a product intake pass does what the answer says: closes, revises, or asks about the plan"
    assert conditions(facts(*declined, issues=plan), 190) == [(answered, Who.AGENT, clears)]
    retry = Row("GATE_RETRY", f"PLANS {REPO}", "after 2026-12-04 09:43 UTC: 2 error ends in a row", False)
    assert conditions(facts(*declined, retry, issues=plan), 190) == [
        (answered, Who.AGENT, f"{clears}, on the gate's next PLANS hand after 2026-12-04 09:43 UTC")
    ]
    held = explain(facts(*declined, issues=plan), Ref("190", 190, None), lambda _: NONE, None).conditions
    assert [c.holder for c in held] == [Holder.AGENT]


def test_2101_a_grouped_request_reads_its_opportunitys_real_state(ws: ModuleType, ist: ModuleType) -> None:
    """#2101: a request grouped into an opportunity reads that opportunity's state from the
    facts already read: accepted (the spec gate, its goal, or its project), declined, or still
    unanswered; an event either way, so it counts once, through the opportunity (#1643)"""
    request = Issue(636, "TRIAGED", verdict="opportunity", grouped=(646,))
    status = "shipmill status --item 646 says what holds it"

    def grouped(*rows: Row, opportunity: Issue) -> list[tuple[str, Who, str]]:
        return conditions(facts(*rows, issues=[request, opportunity]), 636)

    asked = Issue(646, "TRIAGED", verdict="opportunity", proposal=True)
    assert grouped(opportunity=asked) == [
        (
            "triaged as opportunity: grouped into #646, which waits on the maintainer's answer",
            Who.EVENT,
            f"#646 accepted or declined; {status}",
        )
    ]
    spec_due = Row("SPEC_DUE", REPO, "ACCEPTED #646", True)
    assert grouped(spec_due, opportunity=asked) == [
        (
            "triaged as opportunity: grouped into #646, which was accepted: waits on triage's spec gate to give it a"
            " feature verdict",
            Who.EVENT,
            f"#646 moving on; {status}",
        )
    ]
    into = status_rows(ws, intake_lines(opportunity(ist, 646, "ACCEPTED_INTO", "G-1")))
    assert grouped(*into, opportunity=asked)[0][0] == (
        "triaged as opportunity: grouped into #646, which was accepted into G-1: waits on G-1's next plan to take it"
    )
    project = status_rows(ws, intake_lines(head(ist, 646, "PROJECT_ACTIVE", "no part filed", check=656)))
    unbuilt = conditions(facts(*project, issues=[request, asked, Issue(656, "BLOCKED", note=UNBUILT)]), 636)
    assert unbuilt == [
        (
            f"triaged as opportunity: grouped into #646, which is a project: {UNBUILT_WAITS[0]}",
            Who.EVENT,
            f"#646 moving on; {status}",
        )
    ]
    declined = Issue(646, "TRIAGED", verdict="won't fix")
    assert grouped(opportunity=declined) == [
        (
            "triaged as opportunity: grouped into #646, which was declined and waits to be closed",
            Who.EVENT,
            f"#646 closed; {status}",
        )
    ]
    handed = Issue(646, "TRIAGED", verdict="feature")  # past its answer: triage reads it as any issue
    assert (
        grouped(opportunity=handed)[0][0] == "triaged as opportunity: grouped into #646, which moves on as its own item"
    )
    held = explain(facts(spec_due, issues=[request, asked]), Ref("636", 636, None), lambda _: NONE, None)
    assert [c.holder for c in held.conditions] == [Holder.NOBODY]  # counted once, through #646


def item_read(ws: ModuleType, lines: str, triage: str, number: int) -> list[Row]:
    """The rows `watch_state.py --item <number>` prints of this intake read and triage line, as
    its main keeps them (item_row, with the item's grouped opportunities), parsed as status does"""
    now = dt.datetime(2026, 12, 3, 15, 30, tzinfo=dt.UTC)
    report = [*ws.feedback_rows(lines, REPO, now, BOT).rows, *ws.plans_rows(lines, REPO, BOT).rows]
    report += ws.item_states(lines, REPO, BOT)
    report.append(ws.Row("GATE_RETRY", f"PLANS {REPO}", "after 2026-12-04 09:43 UTC: 2 error ends in a row"))
    grouped = ws.item_grouped(triage, number)
    kept = [r for r in report if ws.item_row(r, number, grouped)]
    return [Row(r.state, r.subject, r.detail, bool(r.json()["agent"]), r.fix) for r in kept]


def test_2101_an_item_read_of_a_grouped_request_keeps_its_opportunitys_rows(ws: ModuleType, ist: ModuleType) -> None:
    """#2101: `status --item <request>` reads the watch's --item rows, which keep only the rows
    naming the item; for a request grouped into opportunities they keep those opportunities'
    SPEC_DUE row and OPPORTUNITY_STATE parts too, and its intake read reads the plans for them"""
    lines = intake_lines(
        opportunity(ist, 646, "ACCEPTED", "hand it to triage's spec gate"),
        opportunity(ist, 647, "ACCEPTED_INTO", "G-1"),
        opportunity(ist, 648, "ACCEPTED", "hand it to triage's spec gate"),
    )
    asked = [Issue(n, "TRIAGED", verdict="opportunity", proposal=True) for n in (646, 647, 648)]
    accepted = "triaged as opportunity: grouped into #646, which was accepted: waits on triage's spec gate"
    for number, into, reads in (
        (636, 646, accepted),
        (637, 647, "triaged as opportunity: grouped into #647, which was accepted into G-1"),
    ):
        triage = json.dumps({"number": number, "state": "TRIAGED", "verdict": "opportunity", "grouped": [into]})
        rows = item_read(ws, lines, triage, number)
        assert {r.state for r in rows} >= {"SPEC_DUE" if into == 646 else "OPPORTUNITY_STATE"}
        request = Issue(number, "TRIAGED", verdict="opportunity", grouped=(into,))
        assert conditions(facts(*rows, issues=[request, *asked]), number)[0][0].startswith(reads)
    alone = json.dumps({"number": 636, "state": "TRIAGED", "verdict": "opportunity"})
    assert ws.item_grouped(alone, 636) == frozenset() and ws.item_grouped(alone, 9) == frozenset()
    assert not any(r.state in ("SPEC_DUE", "OPPORTUNITY_STATE") for r in item_read(ws, lines, alone, 636))
    # the intake read of a request no plan row names reads the heads alone, and the plans once it is grouped
    grouped = json.dumps({"number": 636, "state": "TRIAGED", "verdict": "opportunity", "grouped": [646]})
    assert ws.intake_again(636, True, grouped) and not ws.intake_again(636, False, grouped)
    assert not ws.intake_again(636, True, alone) and not ws.intake_again("G-1", True, grouped)
    # the gate's PLANS hand in backoff survives an --item read, and names this repo's plans alone
    plan = [Issue(190, "TRIAGED", verdict="plan")]
    answered = intake_lines(planned(ist, 190, "PLAN_ANSWERED", "decline"))
    rows = item_read(ws, answered, json.dumps({"number": 190, "state": "TRIAGED", "verdict": "plan"}), 190)
    assert conditions(facts(*rows, issues=plan), 190)[0][2].endswith(
        ", on the gate's next PLANS hand after 2026-12-04 09:43 UTC"
    )
    other = [Row("GATE_RETRY", "PLANS o/other", "after 2026-12-04 09:43 UTC: 2 error ends in a row", False), *rows[:-1]]
    assert "on the gate's next PLANS hand" not in conditions(facts(*other, issues=plan), 190)[0][2]


def test_2101_an_opportunity_triage_reads_otherwise_names_its_state() -> None:
    """#2101: a grouped request whose opportunity triage reads in another state (a question
    waiting, or not yet triaged) names that state, not that it moved on"""
    request = Issue(636, "TRIAGED", verdict="opportunity", grouped=(646,))
    for state in ("NEEDS_DECISION", "NEW"):
        found = facts(issues=[request, Issue(646, state)])
        assert conditions(found, 636)[0][0] == f"triaged as opportunity: grouped into #646, which triage reads {state}"


def landing(number: int, draft: bool = False, repo: str = REPO, checks: tuple[tuple[str, str], ...] = ()) -> OpenPull:
    """An open pull request that closes the item, as the item's own read gives it"""
    return OpenPull(ItemRef(repo, number), f"Pull request {number}", draft, "CLEAN", "main", Labels(), (), checks)


def read_with(found: Facts, number: int, *pulls: OpenPull) -> list[tuple[str, Who, str]]:
    """The item's conditions as `status --item` reads them, with its closing pull requests"""
    reach = Reach(ItemRead(None, (), pulls), {})
    return [
        (c.reason, c.who, c.clears)
        for c in explain(found, Ref(str(number), number, None), lambda _: NONE, None, reach).conditions
    ]


def test_2309_a_held_head_with_a_ready_closing_pull_request_reads_the_pull_request(
    ws: ModuleType, ist: ModuleType
) -> None:
    """#2309: a held head (PROJECT_HELD) whose ready pull request that closes it is open reads
    that pull request and what holds it, not the free slot; a draft, a `Part of` pull request
    (no closing reference, so not in the read), or none keeps the hold's wording"""
    held = Issue(53, "BLOCKED", note="project #53 held")
    full = intake_lines(head(ist, 53, "PROJECT_HELD", "labelled held")).replace(
        '{"autonomy": "propose"}', first(ist, active=3, limit=3)
    )
    found = facts(*status_rows(ws, full), issues=[held])
    slot = [
        (
            "held: a free slot: 3 of 3 active",
            Who.EVENT,
            "an active project of the product closing, then its turn to start",
        )
    ]
    ci = (("ci", "IN_PROGRESS"),)
    assert read_with(found, 53, landing(2302, checks=ci)) == [
        ("its pull request #2302 is open", Who.EVENT, "#2302 merging; shipmill status --item 2302 says what holds it"),
        ("#2302: check ci is pending", Who.EVENT, "its run finishing"),
    ]
    reach = Reach(ItemRead(None, (), (landing(2302, checks=ci),)), {})
    why = explain(found, Ref("53", 53, None), lambda _: NONE, None, reach)
    assert all(c.holder is not Holder.POSTPONED for c in why.conditions)
    assert all(set(c.record()) == {"reason", "who", "clears", "holder", "step_kind"} for c in why.conditions)
    # another repo's closing pull request moves it too, read as an issue's open pull request
    assert read_with(found, 53, landing(7, repo="acme/rest"))[0][0] == "its pull request acme/rest#7 is open"
    # only a draft, or no closing pull request (a `Part of` one isn't among them): the hold reads
    assert read_with(found, 53, landing(2302, draft=True)) == slot
    assert read_with(found, 53) == slot
    assert conditions(found, 53) == slot  # queue and the summary read no item: the hold, as before
    # a draft beside a ready one: the ready one holds it
    assert read_with(found, 53, landing(2301, draft=True), landing(2302))[0][0] == "its pull request #2302 is open"
    # the overdue plan and the held label keep their wording with no ready closing pull request
    overdue = read(ws, ist)
    assert read_with(overdue, 53, landing(2302, draft=True))[0][:2] == ("held: plan #61 overdue", Who.MAINTAINER)
    assert read_with(overdue, 53, landing(2302))[0][0] == "its pull request #2302 is open"
    room = intake_lines(head(ist, 53, "PROJECT_HELD", "labelled held")).replace(
        '{"autonomy": "propose"}', first(ist, active=1, limit=3)
    )
    labelled = facts(*status_rows(ws, room), issues=[held])
    assert read_with(labelled, 53)[0][:2] == ("held: held by the maintainer", Who.MAINTAINER)
    assert read_with(labelled, 53, landing(2302))[0][0] == "its pull request #2302 is open"


def test_2309_a_held_head_waiting_on_another_repos_closing_pull_request_is_held_elsewhere(
    ws: ModuleType, ist: ModuleType
) -> None:
    """S-094-4: a held head whose ready closing pull request is another repo's waits on that
    repo's item, so its holder is elsewhere, as a BLOCKED note's wait on another repo's item is;
    one of this repo keeps its who's holder"""
    held = Issue(53, "BLOCKED", note="project #53 held")
    full = intake_lines(head(ist, 53, "PROJECT_HELD", "labelled held")).replace(
        '{"autonomy": "propose"}', first(ist, active=3, limit=3)
    )
    found = facts(*status_rows(ws, full), issues=[held])

    def holders(pull: OpenPull) -> list[Holder]:
        reach = Reach(ItemRead(None, (), (pull,)), {})
        return [c.holder for c in explain(found, Ref("53", 53, None), lambda _: NONE, None, reach).conditions]

    assert holders(landing(7, repo="acme/rest")) == [Holder.ELSEWHERE]
    assert holders(landing(2302)) == [Holder.NOBODY]
