"""#3818, step 1: `state watch` hands its rows over as `WatchRow` itself, each carrying what its detail
says as fields (the items it lists, and on PRS_PARKED the people, the pull requests to merge and the waits),
so `status` reads the fields and never the detail. What every command prints stays as it was: a row prints
as its `json()` line, and a snapshot row as the gate wrote it"""

import json

import pytest

from shipmill.commands.state_watch import Watched, snapshot_watch_row
from shipmill.domain.gate.watch_landing import Placed, pull_rows, shared_rows
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.gate.watch_snapshot import printed, snapshot_row
from shipmill.present.render import json_of

REPO = "o/r"


def placed(**given: object) -> Placed:
    empty: dict[str, object] = {
        "ready": (),
        "answers": {},
        "queued": (),
        "parked": (),
        "to_merge": (),
        "waits": (),
        "drafts": (),
        "held": (),
        "waiting": (),
        "vetoed": (),
        "untrusted": (),
    }
    return Placed(**{**empty, **given})  # type: ignore[arg-type]


def test_3818_the_pull_request_rows_carry_what_their_detail_says() -> None:
    found = placed(
        ready=((12, "a" * 40), (3, "b" * 40)),
        parked=((20, ["@ann", "@bo-b"]), (4, ["@a"])),
        to_merge=(21, 9),
        waits=((22, ["x/y#5", "o/r#7"]),),
    )
    opened, parked = pull_rows(REPO, found, "act", None)
    assert (opened.state, opened.detail, opened.named) == ("PRS_OPEN", "#12 #3", (12, 3))
    assert parked.detail == "WITH_PERSON #4 (@a) #20 (@ann @bo-b); TO_MERGE #9 #21; WAITS_ON #22 (x/y#5 o/r#7)"
    assert parked.people == ((4, ("@a",)), (20, ("@ann", "@bo-b")))
    assert (parked.to_merge, parked.waits) == ((9, 21), ((22, ("x/y#5", "o/r#7")),))


def test_3818_the_shared_rows_name_their_items() -> None:
    asked, outsiders = shared_rows(REPO, (), (9, 4, 9), (7,))
    assert (asked.state, asked.detail, asked.named) == ("NEEDS_DECISION", "#4 #9", (4, 9))
    assert (outsiders.state, outsiders.detail, outsiders.named) == ("UNTRUSTED", "#7", (7,))


def test_3818_the_fields_join_no_comparison_and_only_prs_parked_has_people() -> None:
    assert made("PRS_OPEN", REPO, "#3", "land it", named=(3,)) == WatchRow("PRS_OPEN", REPO, "#3", False, fix="land it")
    with pytest.raises(ValueError, match="only a PRS_PARKED row"):
        made("PRS_OPEN", REPO, "#3", "land it", to_merge=(3,))


def test_3818_a_watched_row_prints_as_its_json_line() -> None:
    rows = (
        made("PRS_OPEN", REPO, "#3", "land it", ((3, "a" * 40),), named=(3,)),
        made("PRS_PARKED", REPO, "TO_MERGE #9", to_merge=(9,)),
        made("ISSUES", REPO, "NEW #1", "triage it", impact=()),
    )
    answer = json_of(Watched("state watch", REPO, False, rows, ()))
    assert json.dumps(answer["rows"]) == json.dumps([r.json() for r in rows])


def test_3818_a_snapshot_row_prints_as_the_gate_wrote_it_or_is_refused() -> None:
    row = made("PRS_OPEN", REPO, "#3", "land it", ((3, "a" * 40),), named=(3,))
    held = json.loads(json.dumps(printed(row), sort_keys=True))  # the gate writes its keys sorted
    read = snapshot_watch_row(snapshot_row(held))
    assert list(read.items()) == list(held.items()) and (read.json(), read.heads) == (row.json(), row.heads)
    with pytest.raises(ValueError, match="prints otherwise"):
        snapshot_watch_row(snapshot_row({**held, "expedite": False}))  # a line no row prints: read afresh instead
