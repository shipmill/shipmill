"""The watch's PLANS row and triage's reading of a plan (spec 028, #515), without gh or the network"""

import datetime as dt
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import walk as gate_walk
from shipmill.gate import Action, decide, parse_findings
from shipmill.state import triage as triage_state

from . import plans, verdicts
from .test_intake_plans import Fake, issue, plan

ROOT = Path(__file__).resolve().parents[1]
WATCH_STATE = ROOT / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
INTAKE_STATE = ROOT / "skills" / "product-intake" / "scripts" / "intake_state.py"
TRIAGE_STATE = ROOT / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
BOT = "shipmill-app[bot]"
NOW = dt.datetime(2026, 10, 20, 12, tzinfo=dt.UTC)


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load(WATCH_STATE, "watch_state_plans")


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    return load(INTAKE_STATE, "intake_state_watch")


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    return triage_state


def goal_row(goal: str, state: str, note: str = "no-work", number: int | None = None) -> str:
    row = {"goal": goal, "kind": "goal", "number": number, "state": state, "title": "t", "note": note, "author": None}
    return json.dumps(row, sort_keys=True)


def plan_row(number: int, state: str, author: str = BOT, note: str = "") -> str:
    row = {
        "goal": "G-1",
        "kind": "plan",
        "number": number,
        "state": state,
        "title": "t",
        "note": note,
        "author": author,
    }
    return json.dumps(row, sort_keys=True)


FEEDBACK = [
    json.dumps({"autonomy": "propose"}),
    json.dumps({"number": 4, "kind": "issue", "state": "NEW_FEEDBACK", "title": "x", "thumbs": 0, "members": []}),
]


def intake_lines(*rows: str) -> str:
    return "\n".join([*FEEDBACK, *rows]) + "\n"


def test_s028_13_the_plans_row_lists_each_action_state(ws: ModuleType) -> None:
    text = intake_lines(
        goal_row("G-1", "PLAN_DUE"),
        goal_row("G-3", "PLAN_DUE", "requested in #25", 25),
        plan_row(20, "PLAN_HOLD_MET", note="hold met: 2026-10-01; re-check due"),
        plan_row(21, "PLAN_ANSWERED", note="edit"),
        plan_row(22, "PLAN_ACCEPTED", note="not filed: W-2"),
        goal_row("G-2", "PLAN_WAITS", "no-work; waits for room"),
        plan_row(23, "PLAN_OPEN"),
        plan_row(24, "PLAN_FILED"),
        plan_row(26, "PLAN_DECLINED", note="not now"),
    )
    found = ws.plans_rows(text, "o/r", BOT)
    (row,) = found.rows
    assert (row.state, row.subject) == ("PLANS", "o/r")
    assert row.detail == "PLAN_DUE G-1 G-3; PLAN_ANSWERED #21; PLAN_ACCEPTED #22; PLAN_HOLD_MET #20"
    assert row.fix == "/shipmill:product-intake o/r"
    assert row.json()["agent"] is True and "PLANS" in ws.ACTION and "PLANS" in ws.AGENT
    assert found.untrusted == frozenset()


def test_s028_13_no_plan_action_gives_no_row(ws: ModuleType) -> None:
    text = intake_lines(goal_row("G-2", "PLAN_WAITS"), plan_row(23, "PLAN_OPEN"), plan_row(24, "PLAN_FILED"))
    assert ws.plans_rows(text, "o/r", BOT) == ws.Plans([], frozenset())
    assert ws.plans_rows(intake_lines(), "o/r", BOT) == ws.Plans([], frozenset())  # feedback alone


def test_s028_13_shipmill_gate_starts_a_session_for_plans(ws: ModuleType) -> None:
    (row,) = ws.plans_rows(intake_lines(goal_row("G-1", "PLAN_DUE")), "o/r", BOT).rows
    findings = parse_findings(json.dumps(row.json(), sort_keys=True))
    decision = decide(findings, [], None, NOW, dt.timedelta(hours=6))
    assert decision.action is Action.LAUNCH and [f.state for f in decision.work] == ["PLANS"]


def test_s028_13_the_sweeps_plans_row_carries_no_plan_due(ws: ModuleType) -> None:
    """Amended by D-165 (#2488): PLANS stays in tier 7 and the sweep, which runs intake without
    the goal triggers, so its row takes up the plans' replies and carries no goal's PLAN_DUE,
    which the weekly retro's full report hands"""
    assert "PLANS" in ws.TIERS[7] and ws.TIERS[7] == gate_walk.TIERS[7]
    assert "PLANS" in ws.SWEPT and "PLANS" in gate_walk.SWEPT
    swept = ws.intake_command("o/r", True, None, BOT, None, goals=ws.report_goals(False))
    assert "--no-goal-triggers" in swept and "--goals" not in swept
    # intake_state.py --no-goal-triggers prints no goal row (#1866): the plan issues' rows alone
    text = intake_lines(plan_row(21, "PLAN_ANSWERED", note="edit"), plan_row(22, "PLAN_ACCEPTED", note="W-2"))
    (row,) = ws.plans_rows(text, "o/r", BOT, trusted_only=True).rows
    assert row.detail == "PLAN_ANSWERED #21; PLAN_ACCEPTED #22" and "PLAN_DUE" not in row.detail
    (found,) = parse_findings(json.dumps(row.json(), sort_keys=True))
    assert gate_walk.tier_of(found) == 7


def test_s028_13_trusted_only_starts_none_for_a_plan_the_bot_login_did_not_open(ws: ModuleType) -> None:
    text = intake_lines(
        goal_row("G-1", "PLAN_DUE"),
        plan_row(20, "PLAN_ANSWERED", author="maintainer"),
        plan_row(21, "PLAN_ACCEPTED", author="Shipmill-App[bot]"),  # logins compare in any case
        plan_row(22, "PLAN_OPEN", author="drive-by"),
        plan_row(23, "PLAN_DECLINED", author="drive-by"),  # closed: in no row
    )
    found = ws.plans_rows(text, "o/r", BOT, trusted_only=True)
    (row,) = found.rows
    assert row.detail == "PLAN_DUE G-1; PLAN_ACCEPTED #21"
    assert found.untrusted == frozenset({20, 22})
    # without --trusted-only every plan is listed
    assert ws.plans_rows(text, "o/r", BOT).rows[0].detail == "PLAN_DUE G-1; PLAN_ANSWERED #20; PLAN_ACCEPTED #21"
    # with no --bot-login, no plan issue is the gate's own
    bare = ws.plans_rows(text, "o/r", None, trusted_only=True)
    assert bare.rows[0].detail == "PLAN_DUE G-1" and bare.untrusted == frozenset({20, 21, 22})


def test_s028_13_an_untrusted_plan_is_in_untrusted_and_nothing_else(ws: ModuleType) -> None:
    triage = "\n".join(
        json.dumps({"number": n, "state": s, "title": "t", "note": ""})
        for n, s in ((20, "NEW"), (22, "TRIAGED"), (30, "NEW"))
    )
    rows = ws.intake("o/r", 1, triage, [], lambda n: [], BOT, True, None, None, frozenset({20, 22}))
    shown = {r.state: r.detail for r in rows}
    assert shown == {"ISSUES": "NEW #30", "UNTRUSTED": "#20 #22"}
    assert all(r.json()["agent"] is False for r in rows if r.state == "UNTRUSTED")


def test_s028_13_issues_and_prs_open_are_unchanged_without_plans(ws: ModuleType) -> None:
    triage = json.dumps({"number": 30, "state": "NEW", "title": "t", "note": ""})
    pr = {
        "number": 3,
        "isDraft": False,
        "isCrossRepository": False,
        "labels": [],
        "headRefOid": "a" * 40,
        "depends": [],
    }
    rows = ws.intake("o/r", 1, triage, [pr], lambda n: [], BOT, True)
    assert [(r.state, r.detail) for r in rows] == [("ISSUES", "NEW #30"), ("PRS_OPEN", "#3")]
    assert rows[1].json()["heads"] == {"3": "a" * 40}  # #546's heads stay


@pytest.mark.parametrize(
    "line",
    [
        "not json",
        json.dumps({"kind": "goal", "goal": "Q-1", "state": "PLAN_DUE"}),
        json.dumps({"kind": "goal", "goal": "G-1", "state": "PLAN_SOMETHING"}),
        json.dumps({"kind": "plan", "number": "20", "state": "PLAN_OPEN", "author": BOT}),
        json.dumps({"kind": "plan", "number": True, "state": "PLAN_OPEN", "author": BOT}),
        json.dumps({"kind": "plan", "number": 20, "state": "PLAN_OPEN", "author": None}),
    ],
)
def test_a_malformed_plan_line_is_refused(ws: ModuleType, line: str) -> None:
    with pytest.raises(ws.Refused):
        ws.plans_rows(intake_lines(line), "o/r", BOT)


def completed(code: int, out: str = "", err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, out, err)


def test_s028_13_the_watch_runs_intake_state_in_the_checkout(ws: ModuleType, tmp_path: Path) -> None:
    asked: list[tuple[list[str], Path | None]] = []

    def execute(cmd: list[str], cwd: Path | None, env: dict[str, str] | None) -> subprocess.CompletedProcess[str]:
        asked.append((cmd, cwd))
        return completed(1, intake_lines(goal_row("G-1", "PLAN_DUE")))

    text = ws.intake_run("o/r", tmp_path, True, "shipmill==1.2.3", BOT, 3, execute)
    assert ws.plans_rows(text, "o/r").rows[0].detail == "PLAN_DUE G-1"
    ((cmd, cwd),) = asked
    assert cwd == tmp_path
    assert cmd[1:] == [
        str(ws.INTAKE_STATE),
        "o/r",
        "--plans",
        "--goals",  # S-106-26: each goal's state and the project heads, whose actions are PLANS'
        "--projects",
        "--json",
        "--tool",
        "shipmill==1.2.3",
        "--wip",
        "3",
        "--bot-login",
        BOT,
    ]
    ws.intake_run("o/r", tmp_path, True, "t", None, None, execute)
    assert "--wip" not in asked[-1][0] and "--bot-login" not in asked[-1][0]
    # without --tool (the watch's default since spec 031) intake_state.py runs the plugin's pin
    ws.intake_run("o/r", tmp_path, True, None, None, None, execute)
    assert asked[-1][0][1:] == [str(ws.INTAKE_STATE), "o/r", "--plans", "--goals", "--projects", "--json"]
    with pytest.raises(ws.Refused, match="exit 2: boom"):
        ws.intake_run("o/r", tmp_path, True, "t", execute=lambda cmd, cwd, env: completed(2, err="boom"))


def test_s028_18_the_watch_passes_the_role_flags_to_intake_state(ws: ModuleType, tmp_path: Path) -> None:
    asked: list[list[str]] = []

    def execute(cmd: list[str], cwd: Path | None, env: dict[str, str] | None) -> subprocess.CompletedProcess[str]:
        asked.append(cmd)
        return completed(0, intake_lines())

    ws.intake_run("o/r", tmp_path, True, None, BOT, None, execute, roles=["maintainer=alice", "dev=@o/devs"])
    assert asked[-1][1:] == [
        str(ws.INTAKE_STATE),
        "o/r",
        "--plans",
        "--goals",  # S-106-26: each goal's state and the project heads, whose actions are PLANS'
        "--projects",
        "--json",
        "--bot-login",
        BOT,
        "--role",
        "maintainer=alice",
        "--role",
        "dev=@o/devs",
    ]


def test_s028_13_the_plans_wait_under_agents_wip(ws: ModuleType) -> None:
    policy = Path(".github/shipmill.toml")
    assert ws.plan_wip(None, policy) is None
    assert ws.plan_wip({"prompt": '"x"'}, policy) is None
    assert ws.plan_wip(ws.agents_table("[agents]\nwip = 3\n", policy), policy) == 3
    for bad in ('"3"', "0", "-1", "2.5"):
        with pytest.raises(ws.Refused, match="wip"):
            ws.plan_wip({"wip": bad}, policy)


def test_s028_13_a_plan_row_names_its_opener(ist: ModuleType) -> None:
    by_bot, by_hand = plan(20, "G-1"), plan(21, "G-2", author="maintainer", bot=False, association="OWNER")
    intake = ist.fetch(
        "o/r",
        label="opportunity",
        accepted="planned",
        marker="Triage:",
        skip=set(ist.SKIP_LABELS),
        categories=None,
        autonomy="propose",
        run=Fake(plans=[by_bot, by_hand]),
    )
    found = ist.fetch_plans(
        "o/r",
        intake,
        goals=lambda: [ist.Goal("G-1", "a"), ist.Goal("G-2", "b"), ist.Goal("G-3", "c")],
        marker="Triage:",
        bot_login=BOT,
        wip=None,
        room=lambda limit: 1,
        run=Fake(plans=[by_bot, by_hand]),
        filing=lambda issue, body: ("PLAN_FILED", ""),
    )
    # #3067, S-160-6: where the App is set, the maintainer's plan pair is prose, so #21 is no plan
    assert {r.number: r.author for r in found if r.kind == "plan"} == {20: BOT}
    assert {r.author for r in found if r.kind == "goal"} == {None}


def test_s028_14_intake_never_reads_a_goal_plan_issue_as_feedback(ist: ModuleType) -> None:
    request = issue(25, title="Plan G-1", labels=("goal-plan",), association="OWNER")
    open_plan = plan(20, "G-1")
    other = issue(26, title="Dark mode")
    intake = ist.fetch(
        "o/r",
        label="opportunity",
        accepted="planned",
        marker="Triage:",
        skip=ist.skip_labels([]),
        categories=None,
        autonomy="propose",
        run=Fake([request, open_plan, other], plans=[open_plan]),
    )
    assert [i.number for i in intake.feedback] == [26]
    assert "goal-plan" in ist.SKIP_LABELS


def triage_item(*comments: str, labels: tuple[str, ...] = ("goal-plan",)) -> dict[str, Any]:
    return {
        "number": 20,
        "body": f"{plans.opener()}\n## Goal\n",
        "labels": {"nodes": [{"name": n} for n in labels]},
        "comments": {
            "nodes": [{"createdAt": f"2026-10-0{i + 1}T10:00:00Z", "body": b} for i, b in enumerate(comments)]
        },
        "timelineItems": {"nodes": []},
    }


def test_s028_14_triage_reads_a_plan_with_intakes_comment_as_triaged(ts: ModuleType) -> None:
    def state(item: dict[str, Any]) -> str:
        found: str = ts.classify_open(item, "Triage:", "postponed", {}, None, ("o", "r"))[0]
        return found

    assert state(triage_item()) == "NEW"
    plan_said = verdicts.verdict("plan", ". A plan for G-1, waiting for the maintainer's answer.")
    assert state(triage_item(plan_said)) == "TRIAGED"
    # whatever the rest says: the maintainer's answer moves a plan, never an implement verdict
    assert state(triage_item(verdicts.verdict("plan", ". Accepted items implement G-1 once filed."))) == "TRIAGED"
    # a newer verdict of triage's own still counts
    newer = triage_item(verdicts.verdict("plan", ". x"), verdicts.verdict("implement", ". y"))
    assert state(newer) == "NEEDS_PR"
    # spec 160: off a goal-plan issue a plan verdict is TRIAGED's, and its prose never makes it an implement
    assert state(triage_item(verdicts.verdict("plan", ". We implement it."), labels=())) == "TRIAGED"


# -- a finished plan's outcome is an action of the PLANS row (spec 097, #1712)


def test_s097_9_the_plans_row_lists_plan_done_as_an_action(ws: ModuleType) -> None:
    text = intake_lines(
        plan_row(22, "PLAN_ACCEPTED", note="not filed: W-2"),
        plan_row(27, "PLAN_DONE", note="work closed: W-1 #212 completed"),
        plan_row(28, "PLAN_DONE", note="closed without an outcome"),
        plan_row(24, "PLAN_FILED"),
    )
    (row,) = ws.plans_rows(text, "o/r", BOT).rows
    assert row.detail == "PLAN_ACCEPTED #22; PLAN_DONE #27 #28"
    assert row.fix == "/shipmill:product-intake o/r" and row.json()["agent"] is True
    # never the maintainer's to answer: no PLAN_OPEN row lists it
    assert ws.plans_waiting(text, "o/r", BOT) == []


def test_s097_9_shipmill_gate_starts_a_session_for_plan_done(ws: ModuleType) -> None:
    (row,) = ws.plans_rows(intake_lines(plan_row(27, "PLAN_DONE")), "o/r", BOT).rows
    findings = parse_findings(json.dumps(row.json(), sort_keys=True))
    decision = decide(findings, [], None, NOW, dt.timedelta(hours=6))
    assert decision.action is Action.LAUNCH and [f.state for f in decision.work] == ["PLANS"]
    assert [f.detail for f in decision.work] == ["PLAN_DONE #27"]


def test_s097_9_intakes_plan_done_row_reads_as_a_plan_line(ws: ModuleType, ist: ModuleType) -> None:
    """intake_state.py's own PLAN_DONE --json line, as the watch reads it"""
    row = ist.PlanRow("G-1", "PLAN_DONE", "Plan for G-1", "closed without an outcome", 27, "plan", BOT, "NONE")
    line = json.dumps(ist.plan_json(row), sort_keys=True)
    assert ws.plan_line(line)["state"] == "PLAN_DONE"
    assert ws.plans_rows(intake_lines(line), "o/r", BOT).rows[0].detail == "PLAN_DONE #27"
    assert set(ws.PLAN_ACTION) == ist.PLAN_ACTION  # the watch's actions are intake's


# -- a partial accept and an unclear accept (spec 096, #1709)


def intake_plan(ist: ModuleType, number: int, state: str, note: str, **kw: Any) -> str:
    """intake_state.py's own --json line for a plan issue, as the watch reads it"""
    row = ist.PlanRow("G-1", state, "Plan for G-1", note, number, "plan", BOT, "NONE", **kw)
    return json.dumps(ist.plan_json(row), sort_keys=True)


def test_s096_13_the_plans_row_lists_a_partial_and_an_unclear_accept_and_no_filed_or_asked_plan(
    ws: ModuleType, ist: ModuleType
) -> None:
    text = intake_lines(
        intake_plan(ist, 30, "PLAN_ACCEPTED", "not filed: W-3; dropped: W-2", kept=("W-1", "W-3"), dropped=("W-2",)),
        intake_plan(ist, 31, "PLAN_ANSWERED", "unclear accept: W-9 is not in the plan"),
        intake_plan(ist, 32, "PLAN_FILED", "dropped: W-2", kept=("W-1", "W-3"), dropped=("W-2",)),
        intake_plan(ist, 33, "PLAN_OPEN", "unclear accept asked"),  # intake_state.py's note, as it prints it
    )
    (row,) = ws.plans_rows(text, "o/r", BOT).rows
    assert row.detail == "PLAN_ANSWERED #31; PLAN_ACCEPTED #30"
    assert row.fix == "/shipmill:product-intake o/r" and row.json()["agent"] is True
    # the asked plan's question is NEEDS_DECISION's: no PLAN_OPEN row waits on it as a plan
    assert ws.plans_waiting(text, "o/r", BOT) == []
    waiting = intake_lines(
        intake_plan(ist, 34, "PLAN_OPEN", ""), intake_plan(ist, 33, "PLAN_OPEN", ws.UNCLEAR_ACCEPT_ASKED)
    )
    assert [r.detail for r in ws.plans_waiting(waiting, "o/r", BOT)] == ["#34"]
    # the note the watch skips is the one intake_state.py prints
    moved = ROOT / "src" / "shipmill" / "domain" / "items" / "plan_rows.py"  # intake_state.py's rule (spec 169)
    assert f'"PLAN_OPEN", title, "{ws.UNCLEAR_ACCEPT_ASKED}"' in moved.read_text(encoding="utf-8")


def test_s096_13_shipmill_gate_starts_a_session_for_a_partial_accept(ws: ModuleType, ist: ModuleType) -> None:
    line = intake_plan(ist, 30, "PLAN_ACCEPTED", "not filed: W-1; dropped: W-2", kept=("W-1",), dropped=("W-2",))
    (row,) = ws.plans_rows(intake_lines(line), "o/r", BOT).rows
    decision = decide(parse_findings(json.dumps(row.json(), sort_keys=True)), [], None, NOW, dt.timedelta(hours=6))
    assert decision.action is Action.LAUNCH and [f.detail for f in decision.work] == ["PLAN_ACCEPTED #30"]
