"""Spec 149 (#2838): spec 141's `waiting` holder table is the model's alone, and the listing,
which `queue` prints and `status --item` reads, places every record through its chain with
`model.chain`, with or without a gate job or gate state on the host"""

import ast
import json
from pathlib import Path
from typing import Any

import pytest

from shipmill import model
from shipmill.findings import Finding
from shipmill.gate import state_dir, tick_record
from shipmill.gitrepo import Git
from shipmill.model import Holder, Item, ItemFacts, ItemRef, Kind, PullRow, waiting_holder
from shipmill.snapshot import SNAPSHOT
from shipmill.walk import Verdicts

from .test_gate_walk import NOW, REPO, Source, tick
from .test_gate_walk import checkout as checkout
from .test_s141_listing import FLAGS, listed, pull, reading, walked
from .test_s141_queue import Scratched, configured, ran_as
from .test_s141_status_item import Listing, run
from .test_status_picture import repo_with_release

SRC = Path(model.__file__).parent
ISSUE, BLOCKER, PULL = 4, 11, 9  # status --item's Fake has #4 and #9 open
# S-149-3's fixture: #4 blocked by #11, whose pull request #9 waits on the maintainer's answer
ASKED = Finding("NEEDS_DECISION", REPO, f"#{PULL}", False, (), "answer")
PLACED = ("holder", "own", "chain", "root", "clears")
# spec 141's `waiting` rows (S-141-4), as the model keeps them
ROWS = {
    "NEEDS_DECISION": Holder.MAINTAINER,
    "UNTRUSTED": Holder.MAINTAINER,
    "PRS_PARKED WITH_PERSON": Holder.PEOPLE,
    "PRS_PARKED TO_MERGE": Holder.MAINTAINER,
    "PRS_PARKED WAITS_ON": Holder.NOBODY,
    "LAND_QUEUED": Holder.NOBODY,
    "AGENT_DRAFT_HELD": Holder.NOBODY,
    "DRAFT": Holder.PEOPLE,
}


def fixture() -> dict[int, dict[str, Any]]:
    return {
        ISSUE: reading(ISSUE, "BLOCKED", f"waits on {REPO}#{BLOCKER}:open"),
        BLOCKER: reading(BLOCKER, "IN_PROGRESS", f"#{PULL}:open"),
    }


def records(found: dict[str, Any]) -> dict[int, dict[str, Any]]:
    items: list[dict[str, Any]] = json.loads(json.dumps(found["items"]))
    return {r["number"]: r for r in items}


def facts(number: int, kind: Kind) -> Item:
    return Item(ItemFacts(ItemRef(REPO, number), kind), Holder.NOBODY, None, None, "", "", None, ())


# -- S-149-2


def test_s149_2_the_model_holds_spec_141s_waiting_rows() -> None:
    assert dict(model.WAITING) == ROWS


@pytest.mark.parametrize(
    ("row", "keys", "holder"),
    [
        *((row, {}, held) for row, held in ROWS.items() if row != "DRAFT"),
        ("PRS_PARKED WITH_PERSON", {"maintainers": True}, Holder.MAINTAINER),  # D-153, D-178's park
        ("PRS_PARKED WAITS_ON", {"elsewhere": True}, Holder.ELSEWHERE),
        (None, {"draft": True}, Holder.PEOPLE),  # a person's draft, in no row
        (None, {}, Holder.NOBODY),  # in no row
    ],
)
def test_s149_2_waiting_holder_gives_each_case_of_s141_4_its_holder(
    row: str | None, keys: dict[str, bool], holder: Holder
) -> None:
    assert waiting_holder(facts(PULL, Kind.PULL), pull=PullRow(row, **keys)) is holder


def test_s149_2_a_waiting_issues_holder_is_its_states_held_by() -> None:
    assert waiting_holder(facts(ISSUE, Kind.ISSUE), held_by=Holder.POSTPONED) is Holder.POSTPONED
    with pytest.raises(ValueError, match="held_by"):
        waiting_holder(facts(ISSUE, Kind.ISSUE))
    with pytest.raises(ValueError, match="no waiting holder"):
        waiting_holder(facts(PULL, Kind.PULL), pull=PullRow("PRS_OPEN"))


def test_s149_2_walk_queue_and_item_status_hold_no_copy_of_the_table() -> None:
    rows = set(ROWS) - {"DRAFT"}
    for name in ("walk.py", "queue.py", "item_status.py"):
        path = SRC / name
        if not path.exists():  # S-141-7: queue keeps no module of its own
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Dict):
                keys = {k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
                assert len(keys & rows) < 2, (name, node.lineno, keys & rows)
            if isinstance(node, ast.Compare) and isinstance(node.left, ast.Constant):
                assert node.left.value not in {"PRS_PARKED TO_MERGE", "PRS_PARKED WITH_PERSON"}, (name, node.lineno)


# -- S-149-5


def listing_of(tmp_path: Path) -> dict[str, Any]:
    source = Source({4: [ASKED]}, pulls={PULL: pull()})
    found = listed(walked(tmp_path / "state", source), fixture())
    record: dict[str, Any] = json.loads(json.dumps(found.record()))
    return {"action": "QUIET", "reason": "dry run", **record}


def test_s149_5_status_item_json_carries_the_records_placing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    printed = listing_of(tmp_path)
    queued = records(printed)[ISSUE]
    assert (queued["holder"], queued["chain"], queued["root"]) == ("maintainer", [BLOCKER, PULL], f"#{PULL}")
    assert queued["clears"] == records(printed)[PULL]["reason"]
    root = repo_with_release(tmp_path / "repo")
    found = json.loads(run(root, capsys, str(ISSUE), Listing(printed), "--json"))
    assert {k: found[k] for k in PLACED} == {k: queued[k] for k in PLACED}


def test_s149_5_the_walk_line_names_the_root_when_the_holder_came_through_the_chain(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    printed = listing_of(tmp_path)
    root = repo_with_release(tmp_path / "repo")
    lines = run(root, capsys, str(ISSUE), Listing(printed)).splitlines()
    assert lines[1] == f"  walk:    waiting: BLOCKED: waits on {REPO}#{BLOCKER}:open (maintainer via #{PULL})"
    own = run(root, capsys, str(PULL), Listing(printed)).splitlines()
    assert own[1].startswith("  walk:    waiting: ") and own[1].endswith(" (maintainer)")  # its own: no via


def test_s149_5_an_unread_listing_prints_no_placing_keys(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = repo_with_release(tmp_path / "repo")
    found = json.loads(run(root, capsys, str(ISSUE), Listing(None, 2, "shipmill: no listing\n"), "--json"))
    assert not {"own", "chain", "root", "clears"} & set(found)
    assert found["holder"] is not None and found["walk"] is None  # its record's holder, as S-141-11 keeps it


# -- S-149-6


def test_s149_6_with_no_gate_job_queue_runs_the_listing_in_the_repo_checkout(checkout: Git, tmp_path: Path) -> None:
    configured(checkout)
    argv = ran_as(["--repo", str(checkout.root), "queue", "--json"], tmp_path / "home")
    assert argv == ["--repo", str(checkout.root), "gate", REPO, "--dry-run", "--walk", "--json"]


def test_s149_6_a_checkout_with_no_gate_state_walks_and_chains_every_record(checkout: Git, tmp_path: Path) -> None:
    assert not state_dir(checkout).exists()  # no gate ever ran here
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    snapshot = {"flags": list(FLAGS), "triage": {str(n): r for n, r in fixture().items()}, "read": NOW.isoformat()}
    (scratch / SNAPSHOT).write_text(json.dumps(snapshot), encoding="utf-8")
    source = Scratched({4: [ASKED]}, pulls={PULL: pull()}, folder=scratch)
    decision = tick(checkout, source, dry_run=True, walk_now=True, verdicts=lambda n, c, b: Verdicts({}))
    printed = json.loads(json.dumps(tick_record(decision, None, (), (), True)))
    found = records(printed)
    assert sorted(found) == sorted((ISSUE, BLOCKER, PULL))
    assert all(r["walk"] is not None for r in found.values())  # S-141-9
    issue = found[ISSUE]
    assert (issue["holder"], issue["chain"], issue["root"]) == ("maintainer", [BLOCKER, PULL], f"#{PULL}")
    assert issue["own"] != "maintainer"  # its holder came through the chain
    assert issue["clears"] == found[PULL]["reason"]
    assert (found[BLOCKER]["holder"], found[BLOCKER]["chain"]) == ("maintainer", [PULL])
    assert printed["split"]["maintainer"] == {"issues": [ISSUE, BLOCKER], "pulls": [PULL]}  # placed holders
    assert decision.listing is not None
    readings = decision.listing.readings
    assert {k: v.record() for k, v in decision.listing.placed.items()} == {
        k: v.record() for k, v in model.chain(readings, REPO).items()
    }
