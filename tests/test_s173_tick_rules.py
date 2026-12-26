"""Spec 173, slice 16: S-173-22, what `reconcile` may do itself, and the tick's rules that no other test failed
without: a clause's own repo, a walk that read every tier, the land window's queue and a live session's hand"""

import ast
import datetime as dt
import json
from pathlib import Path

import pytest

from shipmill.config import CONFIG_PATH
from shipmill.domain.gate.gate_records import Hand, Handed
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.listing import clause_of
from shipmill.domain.gate.start import Held
from shipmill.domain.gate.tick_items import unreached_by
from shipmill.domain.gate.walk_order import PLAN_TIER
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.walked import Walked
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.holder import Holder
from shipmill.domain.reference import ItemRef
from shipmill.gate import GateSide, Launches, known_queued
from shipmill.store.gate_records import HANDED, save_handed
from shipmill.store.tick_reads import KNOWN

from . import source_tree
from .conftest import POLICY
from .test_gate import checkout
from .test_gate_live_launches import MINUTE, NEWEST, OTHER, launch, running
from .test_gate_live_pauses import agents
from .test_gate_walk import NOW, REPO
from .test_land_window import MONDAY, WINDOW
from .test_s149_reading_chain import item

__all__ = ["checkout"]  # the fixture, imported for the test below

RECONCILE = source_tree.python_files(source_tree.SRC / "reconcile")
STARTS = frozenset({"subprocess", "os", "signal", "shutil", "socket", "urllib", "multiprocessing"})
WRITES = frozenset({"open", "write_text", "write_bytes", "unlink", "mkdir", "rename", "replace_file", "touch", "rmdir"})


# -- S-173-22


def test_s173_22_reconcile_imports_nothing_that_starts_a_process_or_reaches_the_network() -> None:
    found = []
    for path in RECONCILE:
        for node in source_tree.nodes(path):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            names += [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            found += [(path.name, name) for name in names if name.partition(".")[0] in STARTS]
    assert found == []


def test_s173_22_reconcile_writes_no_file_itself() -> None:
    """A state file is saved through a port, which a dry run's gives that saves nothing"""
    found = [
        (path.name, node.lineno)
        for path in RECONCILE
        for node in source_tree.nodes(path)
        if isinstance(node, ast.Call)
        and (node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")) in WRITES
    ]
    assert found == []


# -- the rules


@pytest.mark.parametrize(("repo", "on"), [("romamo/demo", 7), ("Romamo/Demo", 7), ("other/demo", None)])
def test_a_clause_is_held_through_an_item_of_its_own_repo_alone(repo: str, on: int | None) -> None:
    held = Held(Clause.BLOCKER, "blocked", "it closes", Holder.NOBODY, ItemRef(repo, 7))
    assert clause_of(held, "romamo/demo").on == on


@pytest.mark.parametrize("read_all", [True, False])
def test_a_walk_that_read_every_tier_passed_no_item(read_all: bool) -> None:
    """Above max_sessions 1 a walk with room left hands an item and still reads on to its last tier"""
    rows = tuple(WatchRow("ISSUES", REPO, f"NEW #{n}", True) for n in (12, 14))
    tiers = tuple(range(1, PLAN_TIER + 1)) if read_all else (1, 2, 3, 4, 5, 6)
    found = Walked(rows[0], 6, None, None, tiers, rows, Swept(NOW, (), None), cut=(12,))
    assert unreached_by(found)(item(14)) == (None if read_all else "not reached: the tick handed #12")


@pytest.mark.parametrize(
    ("label", "hours", "due"),
    [("rollout:queued", 0, True), ("rollout:queued", 12, False), ("other", 0, False)],
    ids=["queued and open", "queued and closed", "none queued"],
)
def test_a_pull_request_queued_for_an_open_land_window_is_a_reason_to_walk(
    label: str, hours: int, due: bool, tmp_path: Path
) -> None:
    config, state = tmp_path / CONFIG_PATH, tmp_path / "state"
    for folder in (config.parent, state):
        folder.mkdir(parents=True)
    config.write_text(POLICY + WINDOW, encoding="utf-8")
    pulls = [{"number": 5, "isDraft": False, "labels": [{"name": label}]}]
    (state / KNOWN).write_text(json.dumps({"prs": pulls}), encoding="utf-8")

    assert known_queued(tmp_path, state)(MONDAY + dt.timedelta(hours=hours)) is due


@pytest.mark.parametrize("alive", [True, False])
def test_a_hand_whose_session_still_runs_is_not_due_for_a_retry(alive: bool, tmp_path: Path) -> None:
    hand = Hand(GateSession(str(OTHER)), NOW - dt.timedelta(hours=25))  # past agents()'s 24 retry_hours
    save_handed(tmp_path / HANDED, Handed({"ISSUES #900": hand}))
    launches = Launches(launch(NEWEST, "NEW #842"), (launch(OTHER, "NEW #900"),))
    started = running(NEWEST, OTHER) if alive else running(NEWEST)

    side = GateSide(tmp_path, lambda: agents(3), launches, (), NOW + MINUTE, lambda now: False, REPO, started)

    assert side.retry_due() is not alive
