"""#2659: triage_state.py's lines carry the start predicate's record, the in-flight mark and the
wip line, as `shipmill status` parses them. Spec 130's `status --item N` conditions and
`--json` `start` (S-130-15, S-130-20) went with the command (#3048, D-205)"""

import json

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.item_status import parse_issues
from shipmill.domain.gate.start_record import Hold, Start
from shipmill.domain.items.clause import HoldState, Kind
from tests.test_status_picture import REPO


def test_2659_triage_state_lines_give_the_start_record_in_flight_and_the_wip_line() -> None:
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
    with pytest.raises(ShipmillError, match="in_flight"):
        parse_issues(json.dumps({"number": 5, "state": "IN_PROGRESS", "note": "", "in_flight": "yes"}) + "\n")
    with pytest.raises(ShipmillError, match="unheld"):
        parse_issues(
            json.dumps({"number": 3, "state": "BLOCKED", "note": "", "start": {"unheld": "NEW", "holds": []}}) + "\n"
        )
