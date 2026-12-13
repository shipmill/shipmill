"""#2266: an opportunity the maintainer answered "keep it open until <condition>" carries a
`Kept open until: <condition>` line in its newest trusted triage comment; triage_state.py notes
the condition on its TRIAGED line, and `status --item` and `queue` read it held on that condition,
off the maintainer's lists, until its body is edited after that comment (product intake's Evidence
update), which brings it back to the maintainer's accept or decline"""

import json
from pathlib import Path
from typing import Any

from shipmill import queue as queue_mod
from shipmill.item_status import Ref, explain
from shipmill.model import Holder, Who
from shipmill.status import Facts, Issue, parse_issues
from shipmill.status_summary import split

from .test_opportunity_closed import request, run, said
from .test_status_item import NONE
from .test_status_picture import facts
from .test_triage_patch import Forge, backlog, comment, same_as_full
from .test_triage_patch import issue as patch_issue

CONDITION = "a team that plans with OpenSpec asks"
PROPOSED = "Triage: **opportunity**. 3 requests ask for this outcome; it waits for the maintainer's call."
KEPT = (
    "Triage: **opportunity**. The maintainer keeps it open, neither accepted nor declined.\n\n"
    f"Kept open until: {CONDITION}\n\n<!-- shipmill:agent -->"
)
HANDED = "Triage: **opportunity**. A new capability: it goes to product intake."
LATER = "2026-11-04T09:00:00Z"  # after the KEPT comment, which `said` dates 2026-11-03
HELD = f"triaged as opportunity: waits until {CONDITION}"
UNACCEPTED = "triaged as opportunity: waits on the maintainer to accept or decline it"


def opportunity(number: int, *bodies: str | dict[str, Any], edited: str | None = None) -> dict[str, Any]:
    """An open opportunity issue, its body last edited at ``edited`` (None: never)"""
    found = request(number, *bodies, labels=("opportunity",))
    found["lastEditedAt"] = edited
    return found


def script_lines(tmp_path: Path) -> tuple[dict[int, dict[str, Any]], str, list[str]]:
    issues = [
        opportunity(21, PROPOSED, KEPT),  # kept, its body never edited
        opportunity(22, PROPOSED, KEPT, edited=LATER),  # a request grouped in after the line
        opportunity(23, PROPOSED, said(KEPT, by="NONE", at=LATER)),  # D-16: an outsider's line
        opportunity(24, KEPT, said(PROPOSED, at=LATER)),  # a later verdict without the line ends it
        opportunity(25, PROPOSED, KEPT, edited="2026-11-02T09:00:00Z"),  # edited before the line
        request(26, KEPT),  # a request handed to intake, no opportunity issue: no hold of its own
    ]
    proc, queries = run(tmp_path, issues, {})
    assert proc.returncode == 0, proc.stderr
    rows = {int(r["number"]): r for r in map(json.loads, proc.stdout.splitlines())}
    return rows, proc.stdout, queries


def test_2266_triage_state_notes_the_condition_of_a_kept_opportunity(tmp_path: Path) -> None:
    rows, _, queries = script_lines(tmp_path)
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


def placing(found: Facts, number: int) -> dict[str, object]:
    return queue_mod.items(found, lambda _: NONE, None, [number])[number].placing()


def test_2266_a_kept_opportunity_waits_on_its_condition_not_on_the_maintainer(tmp_path: Path) -> None:
    _, text, _ = script_lines(tmp_path)
    found = facts(issues=parse_issues(text))

    def whos(number: int) -> list[tuple[str, Who]]:
        return [
            (c.reason, c.who) for c in explain(found, Ref(str(number), number, None), lambda _: NONE, None).conditions
        ]

    assert whos(21) == whos(25) == [(HELD, Who.EVENT)]
    for n in (22, 23, 24):
        assert whos(n) == [(UNACCEPTED, Who.MAINTAINER)]
    held = placing(found, 21)
    assert (held["holder"], held["accept"], held["why"], held["step_kind"]) == (Holder.NOBODY.value, None, HELD, None)
    back = placing(found, 22)
    assert (back["holder"], back["accept"], back["why"]) == (Holder.MAINTAINER.value, "opportunity", UNACCEPTED)
    # the summary's waits-on-you list (queue's split) leaves the kept ones out
    assert split(found, lambda _: NONE, None).issues[Holder.MAINTAINER] == (22, 23, 24)


def test_2266_a_request_grouped_into_a_kept_opportunity_reads_its_condition() -> None:
    kept = Issue(21, "TRIAGED", f"kept open until: {CONDITION}", verdict="opportunity", proposal=True)
    found = facts(issues=parse_issues(issue_line(kept)) + [Issue(6, "TRIAGED", verdict="opportunity", grouped=(21,))])
    reasons = [c.reason for c in explain(found, Ref("6", 6, None), lambda _: NONE, None).conditions]
    assert reasons == [f"triaged as opportunity: grouped into #21, which waits until {CONDITION}"]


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


def issue_line(issue: Issue) -> str:
    """triage_state.py's --json line of a TRIAGED opportunity issue"""
    line = {"number": issue.number, "state": issue.state, "title": "t", "note": issue.note}
    return json.dumps({**line, "verdict": issue.verdict, "proposal": True}) + "\n"
