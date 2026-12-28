"""S-130-14 (#2658): a walk that held a candidate ends its decision line with `start held: #a
(<clause>), ...`, `gate --json` carries `held`, and the tick writes held.json, a cache that
decides no hand (D-87): kept by a walk that skipped tier 6, removed by one that read tier 6 and
held nothing, written by no dry run; a malformed file fails the tick naming its path"""

from pathlib import Path

import pytest

from shipmill.domain.gate.walk_records import StartHeld
from shipmill.domain.items.clause import Clause
from shipmill.store.walk_records import HELD, load_held

from .test_gate_walk import checkout as checkout

# -- held.json


def test_s130_14_no_held_json_is_none(tmp_path: Path) -> None:
    assert load_held(tmp_path / HELD) is None


def test_s130_14_held_names_each_candidate_once_with_clauses_in_their_order() -> None:
    with pytest.raises(ValueError, match="each candidate once"):
        StartHeld(((9, (Clause.SPEC,)), (9, (Clause.WIP,))))
    with pytest.raises(ValueError, match="in clause order"):
        StartHeld(((9, (Clause.WIP, Clause.SPEC)),))
    assert StartHeld.of(()) is None
    assert StartHeld(((9, (Clause.SPEC,)),)).line() == "start held: #9 (spec)"
