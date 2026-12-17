"""Spec 130 (#2655): watch_state.py's tier 6 read carries each candidate's start record, a
BLOCKED candidate in a row that is no action"""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.findings import parse_findings
from shipmill.walk import tier_of

from . import verdicts
from .test_spec_unsplit import native, origin, tier_6
from .test_triage_human import handoff, person, run_script
from .test_triage_state import MAINTAINER, comment, first_page, forward, open_issue, ref_node

WATCH = Path(__file__).resolve().parents[1] / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
IMPLEMENT = {**comment(verdicts.verdict("implement")), **MAINTAINER}
BLOCKER = {"kind": "blocker", "on": "o/r#9", "state": "open", "until": None, "vetoed": None, "pr": "#20"}
HELD = {"unheld": "UNBLOCKED", "holds": [BLOCKER]}
READY = {"unheld": "NEEDS_PR", "holds": []}


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    spec = importlib.util.spec_from_file_location("watch_state_start", WATCH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


def line(number: int, state: str, start: dict[str, Any] | None = None) -> str:
    row: dict[str, Any] = {"number": number, "state": state, "title": f"issue {number}", "note": ""}
    return json.dumps(row if start is None else {**row, "start": start})


TRIAGE = "\n".join(
    [line(7, "BLOCKED", HELD), line(8, "NEEDS_PR", READY), line(9, "IN_PROGRESS"), line(5, "BLOCKED"), line(6, "NEW")]
)


# proves: S-130-11
def test_s130_11_every_candidate_carries_its_record_and_a_blocked_one_is_a_row_of_no_action(ws: ModuleType) -> None:
    records = ws.start_records(TRIAGE)
    assert sorted(records) == [7, 8]  # only the candidates triage gave one
    rows = [ws.Row("ISSUES", "o/r", "NEW #6", "fix"), ws.Row("ISSUES", "o/r", "NEEDS_PR #8", "fix")]
    found = ws.with_start(rows, records, frozenset(), "o/r")
    assert [r.json() for r in found] == [
        {"state": "ISSUES", "subject": "o/r", "detail": "NEW #6", "agent": True, "fix": "fix"},
        {
            "state": "ISSUES",
            "subject": "o/r",
            "detail": "NEEDS_PR #8",
            "agent": True,
            "fix": "fix",
            "start": {"8": READY},
        },
        {
            "state": "ISSUES_OPEN",
            "subject": "o/r",
            "detail": "BLOCKED #7",
            "agent": False,
            "fix": None,
            "start": {"7": HELD},
        },
    ]
    held = found[-1]
    assert not held.action  # the watch exits 0 for it
    assert held.text() == "ISSUES_OPEN    o/r              BLOCKED #7"  # the text names no record
    # an untrusted plan, an upgrade or a direction issue is in no issue row
    assert ws.with_start(rows[:1], records, frozenset({7}), "o/r") == rows[:1]


# proves: S-130-11
def test_s130_11_the_gate_reads_the_held_row_as_no_item(ws: ModuleType) -> None:
    held = ws.with_start([], ws.start_records(TRIAGE), frozenset(), "o/r")
    (finding,) = parse_findings("\n".join(json.dumps(r.json(), sort_keys=True) for r in held))
    # no agent's row: the walk hands only an agent's (or a landing) row, and takes none of tier 6's others
    assert (finding.state, finding.agent, finding.kind, tier_of(finding)) == ("ISSUES_OPEN", False, "ISSUES_OPEN", 6)


# proves: S-130-11
@pytest.mark.parametrize(
    "start",
    [
        [],
        {"unheld": "BLOCKED", "holds": []},
        {"unheld": "NEEDS_PR"},
        {"unheld": "NEEDS_PR", "holds": [{**BLOCKER, "kind": "wip"}]},
        {"unheld": "NEEDS_PR", "holds": [{**BLOCKER, "state": "unknown"}]},
        {"unheld": "NEEDS_PR", "holds": [{**BLOCKER, "on": "#9"}]},
        {"unheld": "NEEDS_PR", "holds": [{**BLOCKER, "pr": "20"}]},
        {"unheld": "NEEDS_PR", "holds": [{k: v for k, v in BLOCKER.items() if k != "vetoed"}]},
    ],
)
def test_s130_11_a_malformed_record_is_refused(ws: ModuleType, start: Any) -> None:
    with pytest.raises(ws.Refused, match="#7 has start"):
        ws.start_records(line(7, "BLOCKED", start))


# proves: S-130-11
def test_s130_11_a_tier_6_read_carries_the_records_and_exits_0_on_a_blocked_candidate(tmp_path: Path) -> None:
    work, _ = origin(tmp_path, {"docs/specs/README.md": "status: approved\n"})
    blocked = native(open_issue(7, [IMPLEMENT]))
    blocked["blockedBy"] = forward([ref_node("o/r#9")])
    pull = {"number": 20, "state": "OPEN", "title": "Fix", "body": "Fixes #9", "isDraft": False}
    # GitHub's closing reference (spec 160: the keyword's text alone links nothing)
    working = native(
        open_issue(
            9, [IMPLEMENT], timeline=forward([{"willCloseTarget": True, "isCrossRepository": False, "source": pull}])
        )
    )
    code, rows, _ = tier_6(tmp_path, work, first_page([blocked, working]), {})
    assert code == 0  # BLOCKED and IN_PROGRESS: nothing the walk hands
    assert rows == [
        {
            "state": "ISSUES_OPEN",
            "subject": "o/r",
            "detail": "BLOCKED #7",
            "agent": False,
            "fix": None,
            "start": {"7": HELD},
        }
    ]


# proves: S-130-9
def test_s130_9_a_wip_read_takes_off_the_room_line_and_lists_the_in_progress_issues(ws: ModuleType) -> None:
    flying = json.dumps({"number": 9, "state": "IN_PROGRESS", "title": "t", "note": "", "in_flight": True})
    room = json.dumps({"wip": 2, "in_progress": 1, "room": 1, "ready": [8]})
    lines, found = ws.in_flight(f"{TRIAGE}\n{flying}\n{room}\n", 2)
    assert found == (9,) and lines == f"{TRIAGE}\n{flying}\n"
    assert ws.in_flight(TRIAGE, None) == (TRIAGE, None)  # without [agents] wip, as before
    for bad in (TRIAGE, f"{TRIAGE}\n{room.replace('2', '3', 1)}", f"{TRIAGE}\n{room}"):
        with pytest.raises(ws.Refused):
            ws.in_flight(bad, 2)


# proves: S-130-9
def test_s130_9_triage_marks_the_agents_issues_in_progress_under_wip_and_the_read_lists_them(
    ws: ModuleType, tmp_path: Path
) -> None:
    opened = forward([{"willCloseTarget": True, "source": {"number": 20, "state": "OPEN"}}])
    working = open_issue(9)
    working["timelineItems"] = opened
    waiting = person([handoff()])  # a person's item with an open pull request: never counted
    waiting["timelineItems"] = opened
    proc = run_script(tmp_path, first_page([working, waiting]), "--wip", "2")
    assert proc.returncode in (0, 1), proc.stderr
    rows = [json.loads(line) for line in proc.stdout.splitlines()]
    marked = {r["number"]: r.get("in_flight") for r in rows[:-1]}
    assert marked == {9: True, 7: None} and rows[-1]["in_progress"] == 1
    assert ws.in_flight(proc.stdout, 2)[1] == (9,)
