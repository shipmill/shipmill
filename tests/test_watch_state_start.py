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

from .test_spec_unsplit import native, origin, tier_6
from .test_triage_state import MAINTAINER, comment, first_page, forward, open_issue, ref_node

WATCH = Path(__file__).resolve().parents[1] / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
IMPLEMENT = {**comment("Triage: implement"), **MAINTAINER}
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
    working = native(open_issue(9, [IMPLEMENT], timeline=forward([{"isCrossRepository": False, "source": pull}])))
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
