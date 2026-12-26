"""Spec 173, slice 16: S-173-22, what `reconcile` may do itself, and the tick's rules that no other test failed
without: a clause's own repo, a walk that read every tier, the land window's queue and a live session's hand"""

import ast
import datetime as dt
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from shipmill.config import CONFIG_PATH
from shipmill.domain.gate.gate_records import Hand, Handed
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.listing import clause_of
from shipmill.domain.gate.session_waits import Waiting
from shipmill.domain.gate.start import Held
from shipmill.domain.gate.tick_items import unreached_by
from shipmill.domain.gate.walk_order import PLAN_TIER
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.walked import Walked
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.clause import Clause
from shipmill.domain.items.holder import Holder
from shipmill.domain.reference import ItemRef
from shipmill.errors import ReleaseError
from shipmill.gate import RECORD, Action, Decision, GateSide, Launches, known_queued, save_launches, state_dir
from shipmill.gate import gate as whole_gate
from shipmill.host.git import Git
from shipmill.policy.agents import AgentsConfig
from shipmill.policy.autonomy import Hold
from shipmill.reconcile.tick import tick
from shipmill.reconcile.tick_ports import Given
from shipmill.store.gate_records import HANDED, save_handed
from shipmill.store.tick_reads import KNOWN
from shipmill.store.walk_records import HELD

from . import source_tree, tick_v2
from .claims_hub import FakeHub
from .conftest import POLICY
from .old_cases import holds
from .test_gate import NO_PRUNE, FakeClaude, checkout, host
from .test_gate_live_launches import MINUTE, NEWEST, OTHER, launch, logged, running
from .test_gate_live_pauses import WORKING, agents
from .test_gate_walk import NOW, REPO, Source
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


@holds("test_gate_walk::test_s056_11_an")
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


# -- R-3


def test_the_settings_are_read_once_before_the_refresh_and_once_after_it(checkout: Git) -> None:
    """Several steps ask for them on each side; the refresh between may move the config"""
    save_launches(state_dir(checkout) / RECORD, Launches(launch(NEWEST, "NEW #842"), (launch(OTHER, "NEW #900"),)))
    for session in (NEWEST, OTHER):
        logged(checkout, session, *WORKING, at=NOW - MINUTE)
    seen: list[str] = []

    def settings() -> AgentsConfig:
        seen.append("settings")
        return agents(3)

    @dataclass(frozen=True, slots=True)
    class Moved(tick_v2.Checkout):
        def refresh(self) -> None:
            seen.append("refresh")

    def decide(*args: Any, **kwargs: Any) -> tuple[Decision, None, tuple[Waiting, ...]]:
        call = tick_v2.Call(*args, **kwargs)
        found = tick(replace(tick_v2.ports(call), settings=settings, checkout=Moved(call)), Given(call.repo, call.now))
        return tick_v2.as_old(found.decision), None, found.waiting

    decision, *_ = whole_gate(
        *(checkout, REPO, lambda: agents(3), FakeClaude(), lambda _: Source(), NOW, Hold, NO_PRUNE),
        login=host,
        started=running(NEWEST, OTHER),
        claims=FakeHub,
        decide=decide,
    )

    assert decision.reason.count("session ") == 2 and decision.action is Action.QUIET
    assert seen == ["settings", "refresh", "settings"]


def test_a_malformed_held_json_fails_the_tick_before_the_refresh(checkout: Git) -> None:
    """S-130-14: it fails before the tick changes anything, the checkout included"""
    state = state_dir(checkout)
    state.mkdir(parents=True, exist_ok=True)
    (state / HELD).write_text("{", encoding="utf-8")
    seen: list[str] = []

    @dataclass(frozen=True, slots=True)
    class Moved(tick_v2.Checkout):
        def refresh(self) -> None:
            seen.append("refresh")

    def decide(*args: Any, **kwargs: Any) -> tuple[Decision, None, tuple[Waiting, ...]]:
        call = tick_v2.Call(*args, **kwargs)
        found = tick(replace(tick_v2.ports(call), checkout=Moved(call)), Given(call.repo, call.now))
        return tick_v2.as_old(found.decision), None, found.waiting

    with pytest.raises(ReleaseError, match="held.json"):
        whole_gate(
            *(checkout, REPO, lambda: agents(3), FakeClaude(), lambda _: Source(), NOW, Hold, NO_PRUNE),
            login=host,
            decide=decide,
        )

    assert seen == []
