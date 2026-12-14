"""Spec 130 (S-130-15, S-130-20): `status --item N` evaluates the start predicate for a candidate
from its own read and prints one condition per clause that holds it, with its holder and what
clears it; `--json` carries `start`"""

import dataclasses
import datetime as dt
import json
import subprocess
from pathlib import Path

import pytest

from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.item_status import Explanation, Ref, explain, start_facts
from shipmill.model import Holder, Who
from shipmill.start import Hold, HoldState, Kind, OpenPull, Room, Start, gather
from shipmill.status import Facts, Issue, Pull, Row, parse_issues
from tests.test_status_item import NONE, Fake
from tests.test_status_picture import AGENTS, NOW, REPO, facts, gate, host, repo_with_release

WIP_REASON = "waits for room under wip: 2 of your agents' issues are in progress (#5 #6) at the limit of 2"
QUESTIONS_REASON = "the questions limit holds build work: 1 item(s) wait on your answer, the limit is 1"


def configured(wip: int | None = None, questions: int | None = None, **changes: object) -> Facts:
    agents = dataclasses.replace(AGENTS, wip=wip, questions=questions)
    return facts(gate=gate(agents=agents), **changes)


def explained(found: Facts, number: int) -> Explanation:
    return explain(found, Ref(str(number), number, None), lambda _: NONE, None)


def in_progress() -> list[Issue]:
    """#5 and #6, the agents' issues triage_state.py --wip counts in progress"""
    return [
        Issue(5, "IN_PROGRESS", note="#15:open", flight=True),
        Issue(6, "AGENT_DRAFT", note="#16:draft", flight=True),
    ]


# proves: S-130-15
def test_s130_15_one_condition_per_holding_clause_with_its_holder_and_clears() -> None:
    issues = [Issue(2, "NEEDS_PR", start=Start("NEEDS_PR")), *in_progress(), Issue(7, "NEEDS_DECISION")]
    asked = Row("NEEDS_DECISION", REPO, "#7", True)
    found = configured(2, 1, issues=issues, rows=[Row("ISSUES", REPO, "NEEDS_PR #2", True), asked])
    why = explained(found, 2)
    held = [(c.reason, c.who, c.holder, c.clears) for c in why.conditions]
    assert held == [
        (WIP_REASON, Who.AGENT, Holder.AGENT, "an in-progress pull request merging or closing"),
        (QUESTIONS_REASON, Who.MAINTAINER, Holder.MAINTAINER, "1 answer(s)"),
    ]
    assert why.start is not None and why.start.record() == {
        "candidate": True,
        "holds": [
            {
                "clause": "wip",
                "reason": WIP_REASON,
                "clears": "an in-progress pull request merging or closing",
                "holder": "agent",
            },
            {"clause": "questions", "reason": QUESTIONS_REASON, "clears": "1 answer(s)", "holder": "maintainer"},
        ],
    }
    text = why.text()
    assert f"  why:  {WIP_REASON}\n        clears: an agent (an in-progress pull request merging or closing)\n" in text
    assert "the gate takes it up" not in text  # S-130-12: the gate hands no held candidate


# proves: S-130-15
def test_s130_15_an_issue_that_is_no_candidate_reads_candidate_false_and_an_unheld_one_no_holds() -> None:
    issues = [Issue(4, "TRIAGED", verdict="opportunity", proposal=True), Issue(2, "NEEDS_PR", start=Start("NEEDS_PR"))]
    found = configured(issues=issues, rows=[Row("ISSUES", REPO, "NEEDS_PR #2", True)])
    assert explained(found, 4).start is not None
    assert explained(found, 4).start.record() == {"candidate": False}  # type: ignore[union-attr]
    unheld = explained(found, 2)
    assert unheld.start is not None and unheld.start.record() == {"candidate": True, "holds": []}
    assert [c.reason for c in unheld.conditions] == ["the gate takes it up on a coming tick, in its tier order"]


# proves: S-130-15
def test_s130_15_a_stack_on_a_base_waiting_on_an_answer_is_the_maintainers_and_a_forks_base_a_blocker() -> None:
    base = Hold(Kind.BLOCKER, f"{REPO}#4", HoldState.OPEN, pr=10)
    issues = [
        Issue(3, "BLOCKED", note=f"waits on {REPO}#4:open", start=Start("NEEDS_PR", (base,))),
        Issue(4, "IN_PROGRESS", note="#10:open"),
    ]
    asked = Pull(10, False, "CLEAN", "main", asked=True, branch="feat/reader")
    why = explained(configured(issues=issues, pulls=[asked]), 3)
    assert [(c.reason, c.holder, c.clears) for c in why.conditions] == [
        ("stacked on #10, which waits on your answer", Holder.MAINTAINER, "the answer on #10")
    ]
    fork = dataclasses.replace(asked, fork=True)
    held = explained(configured(issues=issues, pulls=[fork]), 3)
    assert [(c.reason, c.holder) for c in held.conditions] == [(f"waits on {REPO}#4", Holder.NOBODY)]
    assert held.start is not None and held.start.holds[0].holder == f"{REPO}#4"


# proves: S-130-15
def test_s130_15_another_repos_blocker_is_elsewhere_and_an_open_veto_window_nobodys() -> None:
    until = NOW + dt.timedelta(hours=3)
    holds = (
        Hold(Kind.BLOCKER, "acme/api#8", HoldState.OPEN),
        Hold(Kind.VETO, f"{REPO}#40", HoldState.MERGED, until=until),
    )
    issues = [Issue(3, "BLOCKED", note="waits on acme/api#8:open", start=Start("NEEDS_PR", holds))]
    why = explained(configured(issues=issues), 3)
    assert [(c.holder, c.clears) for c in why.conditions] == [
        (Holder.ELSEWHERE, "acme/api#8 closing"),
        (Holder.NOBODY, "2026-10-07T15:00:00Z passing with no veto"),
    ]


# proves: S-130-15
def test_s130_15_status_counts_the_waiting_items_and_the_room_as_the_walk_does() -> None:
    """The walk counts the NEEDS_DECISION rows' numbers and the agents' issues in flight: an
    asked pull request whose question was answered (#10, in no row) no longer counts"""
    issues = [*in_progress(), Issue(7, "NEEDS_DECISION")]
    pulls = [
        Pull(10, False, "CLEAN", "main", asked=True, branch="feat/a"),
        Pull(11, False, "CLEAN", "main", branch="b", fork=True),
    ]
    found = configured(2, 2, issues=issues, pulls=pulls, rows=[Row("NEEDS_DECISION", REPO, "#7", True)])
    expected = gather(
        REPO,
        [OpenPull(10, "feat/a", False, True), OpenPull(11, "b", True, False)],
        [7],
        questions=2,
        waiting=[7],
        wip=Room(2, (5, 6)),
    )
    assert start_facts(found) == expected
    assert expected.opened == frozenset({10}) and expected.asked is None  # 1 waits, the limit is 2
    assert expected.wip is not None and expected.wip.in_progress == (5, 6) and expected.wip.full


# proves: S-130-15
def test_s130_15_triage_state_lines_give_the_start_record_in_flight_and_the_wip_line() -> None:
    hold = {"kind": "blocker", "on": f"{REPO}#4", "state": "open", "until": None, "vetoed": None, "pr": "#10"}
    lines = [
        {"number": 3, "state": "BLOCKED", "title": "t", "note": "", "start": {"unheld": "NEEDS_PR", "holds": [hold]}},
        {"number": 5, "state": "IN_PROGRESS", "title": "t", "note": "#15:open", "in_flight": True},
        {"in_progress": 1, "ready": [], "room": 0, "wip": 1},
    ]
    found = parse_issues("".join(json.dumps(line) + "\n" for line in lines))
    assert [(i.number, i.start, i.flight) for i in found] == [
        (3, Start("NEEDS_PR", (Hold(Kind.BLOCKER, f"{REPO}#4", HoldState.OPEN, pr=10),)), False),
        (5, None, True),
    ]
    with pytest.raises(ReleaseError, match="in_flight"):
        parse_issues(json.dumps({"number": 5, "state": "IN_PROGRESS", "note": "", "in_flight": "yes"}) + "\n")
    with pytest.raises(ReleaseError, match="unheld"):
        parse_issues(
            json.dumps({"number": 3, "state": "BLOCKED", "note": "", "start": {"unheld": "NEW", "holds": []}}) + "\n"
        )


class WipFake(Fake):
    """Fake's picture, with #2 a candidate that reads NEEDS_PR and #5 the one agents' issue in
    progress, so a wip of 1 holds #2"""

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[1].endswith("triage_state.py"):
            self.seen.append(cmd)
            lines = [
                {
                    "number": 2,
                    "state": "NEEDS_PR",
                    "title": "t",
                    "note": "",
                    "start": {"unheld": "NEEDS_PR", "holds": []},
                },
                {"number": 5, "state": "IN_PROGRESS", "title": "t", "note": "#9:open", "in_flight": True},
                {"in_progress": 1, "ready": [2], "room": 0, "wip": 1},
            ]
            return subprocess.CompletedProcess(cmd, 0, "".join(json.dumps(line) + "\n" for line in lines), "")
        if cmd[:2] == ["gh", "api"] and cmd[2].endswith("/issues/2"):
            self.seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "open\n", "")
        return super().__call__(cmd)


def with_wip(root: Path) -> Path:
    (root / ".github").mkdir()
    (root / ".github" / "shipmill.toml").write_text(
        '[agents]\nprompt = "/shipmill:github-issue-triage {repo}"\nmode = "headless"\nwip = 1\n', encoding="utf-8"
    )
    return root


# proves: S-130-15, S-130-20
def test_s130_15_status_item_json_carries_start_and_reads_triage_state_with_wip(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = with_wip(repo_with_release(tmp_path / "repo"))
    fake = WipFake()
    assert main(["--repo", str(root), "status", "--item", "2", "--json"], state=fake, login=host) == 0
    found = json.loads(capsys.readouterr().out)
    reason = "waits for room under wip: 1 of your agents' issues are in progress (#5) at the limit of 1"
    assert found["start"] == {
        "candidate": True,
        "holds": [
            {
                "clause": "wip",
                "reason": reason,
                "clears": "an in-progress pull request merging or closing",
                "holder": "agent",
            }
        ],
    }
    assert found["holder"] == "agent" and "why" not in found  # S-130-20: on the agent's line; S-141-11
    (triage,) = [c for c in fake.seen if c[1].endswith("triage_state.py")]
    assert triage[triage.index("--wip") + 1] == "1"


# proves: S-130-20
def test_s130_20_a_wip_held_item_never_reads_gate_idle_and_names_what_frees_it() -> None:
    idle = Row("GATE_IDLE", "ISSUES NEEDS_PR #2", "idle since 2026-10-06", False)
    issues = [Issue(2, "NEEDS_PR", start=Start("NEEDS_PR")), *in_progress()]
    why = explained(configured(2, issues=issues, rows=[Row("ISSUES", REPO, "NEEDS_PR #2", True), idle]), 2)
    assert [c.reason for c in why.conditions] == [WIP_REASON]
    assert all(not c.held and c.holder is Holder.AGENT for c in why.conditions)
    # without the key, the same idle row reads as before: the gate's record holds it
    unkeyed = explained(configured(issues=issues, rows=[Row("ISSUES", REPO, "NEEDS_PR #2", True), idle]), 2)
    assert any(c.held for c in unkeyed.conditions)
