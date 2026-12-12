"""#2501: a tick whose change check found only updates on items whose hands still wait skips
the walk and decides QUIET, saying so; a change it can't map to waiting hands (an item not
handed, a closed Depends on target, a sweep, an ended session, another pre-check move) walks.
Each test runs the same gate twice, in two checkouts: once with only the waiting hand updated,
which skips, and once with the one difference, which walks"""

import datetime as dt
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shipmill.findings import Finding
from shipmill.gate import DECISIONS, RECORD, TICK, Action, Decision, load_tick, state_dir
from shipmill.gitrepo import Git
from shipmill.history import TICKS
from shipmill.walk import CURSOR, CURSOR_OVERLAP, Changes, Cursor, Head, Pull, Waited, WaitedItem

from .test_gate_parked_holds import pr
from .test_gate_precheck import Forge, at, fresh, sweep_due, tick
from .test_gate_walk import NOW, REPO, Source

SHA = "a" * 40
OPENED = Finding("PRS_OPEN", REPO, "#3", False, ((3, SHA),), "land")
TARGET = Waited(REPO, 40)  # the item #3's Depends on line names
SKIPPED = "walk skipped: #3 changed, each a hand still waiting"


@dataclass
class Linked(Source):
    """A state read whose change check lists pull request #3, which depends on #40, and the
    issues closed since the cursor"""

    closed: tuple[int, ...] = ()
    prs: list[dict[str, Any]] = field(default_factory=lambda: [pr(3, "Depends on #40")])

    def changes(self, since: dt.datetime | None) -> Changes:
        self.reads.append("changes")
        pulls = {3: Pull(Head(SHA, "SUCCESS"), NOW - dt.timedelta(hours=1))}
        closed = () if since is None else self.closed
        known = {"prs": list(self.prs)}
        return Changes(self.signature, self.updated, self.asked, self.tag, known, pulls=pulls, closed=closed)


Change = Callable[[Git, Linked, Forge], None]


def nothing(git: Git, source: Linked, forge: Forge) -> None:
    """The waiting hand's update alone"""


def ticked(tmp_path: Path, name: str, change: Change, launch: bool = False) -> tuple[Git, Linked, Decision]:
    """A first tick hands #3 to a session, which ends; 20 minutes later #3 is updated (the
    pre-check's issues read moves), change adds its one difference, and the gate ticks again.
    Without launch, gate.json goes with the session, so no ended last launch is left to read"""
    git = fresh(tmp_path, name)
    source = Linked({3: [OPENED]})
    source.items[TARGET] = WaitedItem(NOW - dt.timedelta(days=1), False)
    forge = Forge()
    assert tick(git, source, forge, NOW).action is Action.LAUNCH
    if not launch:
        (state_dir(git) / RECORD).unlink()
    source.reads.clear()
    forge.updated(at(19), 3)
    source.updated = (3,)
    change(git, source, forge)
    return git, source, tick(git, source, forge, at(20), clock=lambda: at(21))  # its line kept (S-113-5)


def walked(decision: Decision, source: Linked) -> bool:
    return any(r.startswith("tier ") for r in source.reads) and decision.walk is not None and decision.walk.change


def skips(tmp_path: Path) -> None:
    """The baseline: an update only on #3, whose hand waits, skips the walk"""
    _, source, decision = ticked(tmp_path, "waiting", nothing)
    assert decision.action is Action.QUIET and decision.reason.startswith(SKIPPED)
    assert not any(r.startswith("tier ") or r == "sweep" for r in source.reads)


def test_2501_an_update_only_on_waiting_hands_skips_the_walk_and_says_so(tmp_path: Path) -> None:
    git, source, decision = ticked(tmp_path, "waiting", nothing)
    assert decision.action is Action.QUIET
    assert decision.reason == f"{SKIPPED} (D-175)"  # no flight: the fake change check reads none
    assert source.reads == ["changes", f"waited items {TARGET.named}"]  # no tier, no sweep
    assert decision.walk is not None and decision.walk.tiers == () and decision.walk.skipped == (3,)
    assert decision.walk.precheck is not None and decision.walk.precheck.why == ("moved",)
    state = state_dir(git)
    cursor = Cursor.load(state / CURSOR)
    assert cursor is not None and cursor.at == at(20) - CURSOR_OVERLAP  # moved, as a walk moves it
    record = load_tick(state / TICK)
    assert record is not None and record.skipped == (3,)
    assert decision.history_error is None
    line = json.loads((state / TICKS).read_text(encoding="utf-8").splitlines()[-1])
    assert (line["action"], line["walk_skipped"]) == ("QUIET", [3])


def test_2501_a_closed_depends_on_target_still_walks(tmp_path: Path) -> None:
    def close(git: Git, source: Linked, forge: Forge) -> None:
        source.items[TARGET] = WaitedItem(at(18), True, at(18))
        source.closed = (40,)

    skips(tmp_path)
    _, source, decision = ticked(tmp_path, "closed", close)
    assert walked(decision, source) and decision.action is Action.LAUNCH  # spec 137: the wait cleared


def test_2501_a_sweep_due_still_walks(tmp_path: Path) -> None:
    skips(tmp_path)
    _, source, decision = ticked(tmp_path, "sweep", lambda git, source, forge: sweep_due(git))
    assert walked(decision, source) and "sweep" in source.reads


def test_2501_an_ended_session_still_walks(tmp_path: Path) -> None:
    """The last launch's session ended with no change check since: the walk after it reads every tier"""
    skips(tmp_path)
    _, source, decision = ticked(tmp_path, "ended", nothing, launch=True)
    assert walked(decision, source)
    assert decision.walk is not None and decision.walk.precheck is not None
    assert "session ended" in decision.walk.precheck.why


def test_2501_an_updated_item_that_isnt_handed_still_walks(tmp_path: Path) -> None:
    def another(git: Git, source: Linked, forge: Forge) -> None:
        source.updated = (3, 7)

    skips(tmp_path)
    _, source, decision = ticked(tmp_path, "unhanded", another)
    assert walked(decision, source)


def test_2501_an_updated_item_that_waited_on_a_decision_still_walks(tmp_path: Path) -> None:
    """needs-decision.json holds #3 and its update carries no needs-decision label: the answer
    that took it off, whose item's next row only a walk reads (G-22)"""

    def answered(git: Git, source: Linked, forge: Forge) -> None:
        waited = {"3": {"since": at(1).isoformat(), "notified": None}}
        (state_dir(git) / DECISIONS).write_text(json.dumps(waited), encoding="utf-8")

    skips(tmp_path)
    _, source, decision = ticked(tmp_path, "answered", answered)
    assert walked(decision, source)


def test_2501_another_pre_check_move_still_walks(tmp_path: Path) -> None:
    """A moved runs read names no item the tick can map to a hand"""

    def ran(git: Git, source: Linked, forge: Forge) -> None:
        forge.runs = [(12, "completed", "failure")]

    skips(tmp_path)
    _, source, decision = ticked(tmp_path, "runs", ran)
    assert walked(decision, source)
