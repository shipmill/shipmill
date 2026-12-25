"""#2266: an opportunity the maintainer answered "keep it open until <condition>" carries a
`Kept open until: <condition>` line in its newest trusted triage comment; triage_state.py notes
the condition on its TRIAGED line until its body is edited after that comment (product intake's
Evidence update). What `status --item` and `queue` read of it went with them (#3048, D-205)"""

import json
from pathlib import Path
from typing import Any

import pytest

from . import verdicts
from .test_opportunity_closed import request, run, said
from .test_triage_patch import Forge, backlog, comment, same_as_full
from .test_triage_patch import issue as patch_issue

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

CONDITION = "a team that plans with OpenSpec asks"
PROPOSED = verdicts.verdict("opportunity", ". 3 requests ask for this outcome; it waits for the maintainer's call.")
KEPT = f"{verdicts.kept_open(CONDITION)}\n\n<!-- shipmill:agent -->"
HANDED = verdicts.verdict("opportunity", ". A new capability: it goes to product intake.")
LATER = "2026-11-04T09:00:00Z"  # after the KEPT comment, which `said` dates 2026-11-03


def opportunity(number: int, *bodies: str | dict[str, Any], edited: str | None = None) -> dict[str, Any]:
    """An open opportunity issue, its body last edited at ``edited`` (None: never)"""
    found = request(number, *bodies, labels=("opportunity",))
    found["lastEditedAt"] = edited
    return found


def script_lines(tmp_path: Path, asked: list[str] | None = None) -> tuple[dict[int, dict[str, Any]], str, list[str]]:
    issues = [
        opportunity(21, PROPOSED, KEPT),  # kept, its body never edited
        opportunity(22, PROPOSED, KEPT, edited=LATER),  # a request grouped in after the line
        opportunity(23, PROPOSED, said(KEPT, by="NONE", at=LATER)),  # D-16: an outsider's line
        opportunity(24, KEPT, said(PROPOSED, at=LATER)),  # a later verdict without the line ends it
        opportunity(25, PROPOSED, KEPT, edited="2026-11-02T09:00:00Z"),  # edited before the line
        request(26, KEPT),  # a request handed to intake, no opportunity issue: no hold of its own
    ]
    proc, queries = run(tmp_path, issues, {}, asked=asked)
    assert proc.returncode == 0, proc.stderr
    rows = {int(r["number"]): r for r in map(json.loads, proc.stdout.splitlines())}
    return rows, proc.stdout, queries


def test_2266_triage_state_notes_the_condition_of_a_kept_opportunity(tmp_path: Path) -> None:
    asked: list[str] = []
    rows, _, queries = script_lines(tmp_path, asked)
    assert {n: (r["state"], r.get("verdict"), r["note"]) for n, r in rows.items()} == {
        21: ("TRIAGED", "opportunity", f"kept open until: {CONDITION}"),
        22: ("TRIAGED", "opportunity", ""),
        23: ("TRIAGED", "opportunity", ""),
        24: ("TRIAGED", "opportunity", ""),
        25: ("TRIAGED", "opportunity", f"kept open until: {CONDITION}"),
        26: ("TRIAGED", "opportunity", ""),
    }
    # the body's lastEditedAt comes in the open issues' own read, no read per issue
    assert len(queries) == 1 and "lastEditedAt" in queries[0]
    # D-223: #23's line is an outsider's by association, so its author's permission is read, once
    # in the run, and `read` keeps the line from counting
    assert asked == ["ana"]


def test_2266_a_patched_read_notes_a_kept_opportunity_as_a_full_read_does(tmp_path: Path) -> None:
    """The gate's --patch read (spec 103) keeps each reading by number; an opportunity issue,
    kept or not, reads there as in a full read"""
    data = backlog()
    for number, comments in ((16, [comment(KEPT)]), (17, [comment(PROPOSED)])):
        data["issues"][str(number)] = patch_issue(number, "## Evidence\n\n- none yet\n", comments)
        data["issues"][str(number)]["labels"] = {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": "opportunity"}]}
        data["issues"][str(number)]["lastEditedAt"] = None
    forge = Forge(tmp_path, data)
    patched = forge.run()
    assert "Traceback" not in patched.stderr, patched.stderr
    notes = {r["number"]: r["note"] for r in map(json.loads, patched.stdout.splitlines())}
    assert (notes[16], notes[17]) == (f"kept open until: {CONDITION}", "")
    assert forge.stored()["triage"]["16"]["note"] == f"kept open until: {CONDITION}"
    same_as_full(forge, patched)


def test_2266_a_comment_written_on_the_web_notes_the_condition_without_its_carriage_return(tmp_path: Path) -> None:
    """A comment written in GitHub's web editor ends its lines with CRLF"""
    issues = [opportunity(21, PROPOSED, KEPT.replace("\n", "\r\n"))]
    proc, _ = run(tmp_path, issues, {})
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["note"] == f"kept open until: {CONDITION}"
