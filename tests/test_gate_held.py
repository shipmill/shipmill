"""S-130-14 (#2658): a walk that held a candidate ends its decision line with `start held: #a
(<clause>), ...`, `gate --json` carries `held`, and the tick writes held.json, a cache that
decides no hand (D-87): kept by a walk that skipped tier 6, removed by one that read tier 6 and
held nothing, written by no dry run; a malformed file fails the tick naming its path"""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.autonomy import Autonomy
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.start_record import Start
from shipmill.domain.gate.walk_records import ListedMark, StartHeld
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.domain.items.clause import Clause, Kind
from shipmill.errors import ReleaseError
from shipmill.host.git import Git, state_dir
from shipmill.roles import resolve
from shipmill.store.walk_records import HELD, LISTED, load_held, save_listed

from .old_tick import tick_record
from .test_gate_not_taken import SUMMARY, WAITING, keep
from .test_gate_walk import LATER, NEEDS_PR, NOW, REPO, Source, cfg, tick
from .test_gate_walk import checkout as checkout
from .test_questions_limit import HELD as LIMIT
from .test_questions_limit import SAID
from .test_start import blocked_row, held
from .test_state_from_labels import T0, Listed4, item, listing

BLOCKED = blocked_row(
    (9, Start("UNBLOCKED", (held(Kind.SPEC, f"{REPO}#20"),))),
    (10, Start("UNBLOCKED", (held(Kind.SPEC, f"{REPO}#21"), held(Kind.BLOCKER, f"{REPO}#22")))),
)
ASKED = Finding("NEEDS_DECISION", REPO, "#8 #12", False, (), "answer")  # two wait on the maintainer's answer
LINE = "start held: #9 (spec), #10 (blocker, spec)"
RECORD = {"9": ["spec"], "10": ["blocker", "spec"]}
LABELLED = cfg(land=Autonomy.OBSERVE, state_labels=True)  # spec 123: the walk reads a list first


def stored(git: Git) -> dict[str, Any] | None:
    path = state_dir(git) / HELD
    if not path.is_file():
        return None
    found: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return found


# -- the line


def test_s130_14_the_line_ends_with_the_held_candidates_and_their_clauses(checkout: Git) -> None:
    decision = tick(checkout, Source({6: [BLOCKED]}))
    assert decision.action is Action.QUIET
    assert decision.reason == f"nothing needs an agent; read tiers 1-7; {LINE}"


def test_s130_14_start_held_comes_after_the_questions_text_and_before_waiting(checkout: Git) -> None:
    keep(checkout, WAITING, NOW + dt.timedelta(minutes=1))  # read by this tick's walk
    decision = tick(checkout, Source({4: [ASKED], 6: [NEEDS_PR, BLOCKED]}), agents=cfg(questions=2), roles=resolve)
    held_line = "start held: #7 (questions), #9 (spec, questions), #10 (blocker, spec, questions)"
    assert decision.reason == (
        f"nothing needs an agent; read tiers 1-7; {LIMIT} on #7: {SAID}; {held_line}; waiting: {SUMMARY}"
    )


def test_s130_14_a_walk_that_held_nothing_says_nothing_more(checkout: Git) -> None:
    decision = tick(checkout, Source({6: [NEEDS_PR]}))
    assert decision.action is Action.LAUNCH and decision.held is None
    assert decision.reason == f"ISSUES NEEDS_PR {REPO} needs an agent (tier 6); read tiers 1-6"


# -- --json


def test_s130_14_gate_json_carries_held_only_when_the_walk_held_a_candidate(checkout: Git) -> None:
    decision = tick(checkout, Source({6: [BLOCKED]}))
    record = json.loads(json.dumps(tick_record(decision, None, (), (), False)))
    assert record["held"] == RECORD and list(record["held"]) == ["9", "10"]  # in walk order
    free = tick(checkout, Source({6: []}), LATER, walk_now=True)
    assert "held" not in tick_record(free, None, (), (), False)


# -- held.json


def test_s130_14_a_walk_that_read_tier_6_and_held_a_candidate_writes_held_json(checkout: Git) -> None:
    tick(checkout, Source({6: [BLOCKED]}))
    found = stored(checkout)
    assert found == {"at": NOW.isoformat(), "held": RECORD}
    assert found is not None and list(found["held"]) == ["9", "10"]  # the walk's order, not sorted
    assert load_held(state_dir(checkout) / HELD) == (
        NOW,
        StartHeld(((9, (Clause.SPEC,)), (10, (Clause.BLOCKER, Clause.SPEC)))),
    )


def test_s130_14_a_walk_that_skipped_tier_6_keeps_held_json(checkout: Git) -> None:
    source = Listed4({6: [BLOCKED]}, listed=listing(item(9), item(10)))
    tick(checkout, source, agents=LABELLED)  # no listed.json: the walk reads tier 6
    written = stored(checkout)
    assert written == {"at": NOW.isoformat(), "held": RECORD}
    save_listed(state_dir(checkout) / LISTED, ListedMark(T0, frozenset({9, 10})))  # a walk since handed none
    source.reads.clear()
    source.tiers[6] = []
    source.signature = "moved"  # a change, and no item written on since listed.json
    decision = tick(checkout, source, LATER, agents=LABELLED)
    assert "list" in source.reads and "tier 6" not in source.reads
    assert decision.held is None and "start held" not in decision.reason
    assert stored(checkout) == written


def test_s130_14_a_walk_that_read_tier_6_and_held_nothing_removes_held_json(checkout: Git) -> None:
    source = Source({6: [BLOCKED]})
    tick(checkout, source)
    assert stored(checkout) is not None
    source.tiers[6] = []
    source.signature = "moved"
    decision = tick(checkout, source, LATER)
    assert decision.action is Action.QUIET and 6 in (decision.walk.tiers if decision.walk else ())
    assert stored(checkout) is None


def test_s130_14_a_tick_with_no_change_keeps_held_json(checkout: Git) -> None:
    source = Source({6: [BLOCKED]}, signature="same")
    tick(checkout, source)
    source.reads.clear()
    decision = tick(checkout, source, LATER)
    assert source.reads == ["changes"] and "start held" not in decision.reason
    assert stored(checkout) == {"at": NOW.isoformat(), "held": RECORD}


def test_s130_14_a_dry_run_writes_and_removes_no_held_json(checkout: Git) -> None:
    decision = tick(checkout, Source({6: [BLOCKED]}), dry_run=True)
    assert decision.held is not None and decision.reason.endswith(LINE)
    assert stored(checkout) is None
    tick(checkout, Source({6: [BLOCKED]}))
    tick(checkout, Source({6: []}, signature="moved"), LATER, dry_run=True)  # read tier 6, held nothing
    assert stored(checkout) == {"at": NOW.isoformat(), "held": RECORD}


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        "[]",
        json.dumps({"held": RECORD}),
        json.dumps({"at": NOW.isoformat(), "held": RECORD, "more": 1}),
        json.dumps({"at": "yesterday", "held": RECORD}),
        json.dumps({"at": "2026-10-27T12:00:00", "held": RECORD}),  # no time zone
        json.dumps({"at": NOW.isoformat(), "held": []}),
        json.dumps({"at": NOW.isoformat(), "held": {}}),
        json.dumps({"at": NOW.isoformat(), "held": {"#9": ["spec"]}}),
        json.dumps({"at": NOW.isoformat(), "held": {"09": ["spec"]}}),
        json.dumps({"at": NOW.isoformat(), "held": {"0": ["spec"]}}),
        json.dumps({"at": NOW.isoformat(), "held": {"9": ["because"]}}),
        json.dumps({"at": NOW.isoformat(), "held": {"9": []}}),
        json.dumps({"at": NOW.isoformat(), "held": {"9": "spec"}}),
        json.dumps({"at": NOW.isoformat(), "held": {"9": ["spec", "spec"]}}),
        json.dumps({"at": NOW.isoformat(), "held": {"9": ["spec", "blocker"]}}),  # out of clause order
    ],
)
def test_s130_14_a_malformed_held_json_fails_the_tick_naming_its_path(checkout: Git, text: str) -> None:
    path = state_dir(checkout) / HELD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ReleaseError, match="held.json is malformed"):
        tick(checkout, Source({6: [BLOCKED]}))
    assert path.read_text(encoding="utf-8") == text  # left for the maintainer to delete


def test_s130_14_a_dry_run_reads_a_malformed_held_json_and_fails_too(checkout: Git) -> None:
    path = state_dir(checkout) / HELD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ReleaseError, match="held.json is malformed"):
        tick(checkout, Source({6: [BLOCKED]}), dry_run=True)


def test_s130_14_a_malformed_held_json_fails_a_tick_with_no_change_too(checkout: Git) -> None:
    source = Source({6: [BLOCKED]}, signature="same")
    tick(checkout, source)
    path = state_dir(checkout) / HELD
    path.write_text('{"at": 1}', encoding="utf-8")
    with pytest.raises(ReleaseError, match=str(path)):
        tick(checkout, source, LATER)


def test_s130_14_no_held_json_is_none(tmp_path: Path) -> None:
    assert load_held(tmp_path / HELD) is None


def test_s130_14_held_names_each_candidate_once_with_clauses_in_their_order() -> None:
    with pytest.raises(ValueError, match="each candidate once"):
        StartHeld(((9, (Clause.SPEC,)), (9, (Clause.WIP,))))
    with pytest.raises(ValueError, match="in clause order"):
        StartHeld(((9, (Clause.WIP, Clause.SPEC)),))
    assert StartHeld.of(()) is None
    assert StartHeld(((9, (Clause.SPEC,)),)).line() == "start held: #9 (spec)"
