"""Spec 149 (#2838): spec 141's `waiting` holder table is the model's alone, and the listing,
which `gate --dry-run --walk` prints, places every record through its chain with `model.chain`,
with or without a gate job or gate state on the host (`queue` and `status --item`, which printed
and read it, were dropped in #3048, see D-205)"""

import ast
import json
from pathlib import Path
from typing import Any

import pytest

import shipmill
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.domain.items import state
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import Item, ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.state import PullRow, waiting_holder
from shipmill.domain.reference import ItemRef

from .test_gate_walk import REPO, Source
from .test_gate_walk import checkout as checkout
from .test_s141_listing import listed, pull, reading, walked

SRC = Path(shipmill.__file__).parent
ISSUE, BLOCKER, PULL = 4, 11, 9
# S-149-3's fixture: #4 blocked by #11, whose pull request #9 waits on the maintainer's answer
ASKED = Finding("NEEDS_DECISION", REPO, f"#{PULL}", False, (), "answer")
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
        ISSUE: reading(ISSUE, "BLOCKED", f"waits on {REPO}#{BLOCKER}:open", blocked_by=[f"{REPO}#{BLOCKER}"]),
        BLOCKER: reading(BLOCKER, "IN_PROGRESS", f"#{PULL}:open"),
    }


def records(found: dict[str, Any]) -> dict[int, dict[str, Any]]:
    items: list[dict[str, Any]] = json.loads(json.dumps(found["items"]))
    return {r["number"]: r for r in items}


def facts(number: int, kind: Kind) -> Item:
    return Item(ItemFacts(ItemRef(REPO, number), kind), Holder.NOBODY, None, None, "", "", None, ())


# -- S-149-2


def test_s149_2_the_model_holds_spec_141s_waiting_rows() -> None:
    assert dict(state.WAITING) == ROWS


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


def test_s149_2_the_walk_and_item_status_hold_no_copy_of_the_table() -> None:
    rows = set(ROWS) - {"DRAFT"}
    for name in (
        "domain/gate/listing.py",
        "domain/gate/tick_items.py",
        "reconcile/walk.py",
        "domain/gate/item_status.py",
    ):
        path = SRC / name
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


def test_s149_5_the_listings_records_carry_their_placing(tmp_path: Path) -> None:
    printed = listing_of(tmp_path)
    queued = records(printed)[ISSUE]
    assert (queued["holder"], queued["chain"], queued["root"]) == ("maintainer", [BLOCKER, PULL], f"#{PULL}")
    assert queued["clears"] == records(printed)[PULL]["reason"]
    assert queued["own"] != "maintainer"  # its holder came through the chain
