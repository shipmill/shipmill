"""S-173-16: the pre-check, moved out of the old gate, reads what 0.415.1 read, as often, and decides the
same; `script precheck`, `state watch` and the tick make those reads by one function.
`precheck_cases` says how the wheel's record was made"""

import datetime as dt
import inspect
import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from shipmill import agents
from shipmill.commands import gate, script_precheck, state_watch
from shipmill.commands.gate import Prechecker
from shipmill.commands.script_precheck import Outcome, Prechecked, kept_at
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_tokens import TICK_CACHE, ProductToken
from shipmill.domain.gate.precheck import KeptRead, kept_reads
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_state import DEAD_STREAK, Deaths
from shipmill.forge import tick_read
from shipmill.forge.app_api import Answer
from shipmill.forge.precheck import paths, read_all
from shipmill.host.git import Git, state_dir
from shipmill.policy import agents as policy_agents
from shipmill.reconcile.precheck import side_reason
from shipmill.store.launches import RECORD as LAUNCHES
from shipmill.store.launches import load_launches
from shipmill.store.precheck_side import GateSide
from shipmill.store.token_files import TokenFiles
from shipmill.views.script_precheck import VIEWS

from .precheck_cases import (
    NOW,
    RECORD,
    REPO,
    WORKFLOWS,
    Asked,
    Case,
    TokenCase,
    answered,
    cases,
    github,
    minted,
    ran,
    token_cases,
)
from .test_gate import checkout
from .test_gate_walk import INCIDENT, cfg, dead_launch
from .test_gate_walk import NOW as LAUNCHED
from .tick_parts import prechecked

__all__ = ["checkout"]  # the fixture, imported for the test below

RECORDED: dict[str, list[dict[str, Any]]] = json.loads(RECORD.read_text(encoding="utf-8"))
TICKS = {found["case"]: found for found in RECORDED["ticks"]}
TOKENS = {found["case"]: found for found in RECORDED["tokens"]}


def decided(asked: Asked) -> dict[str, Any]:
    """The tick's pre-check of this checkout, as `precheck_cases.main` runs the wheel's"""
    prechecker = Prechecker(asked.transport, lambda: WORKFLOWS, lambda: "main", lambda now: asked.queued)
    sessions = [Session("s1", f"shipmill gate {REPO}", "busy", "working")] if asked.working else []
    config = policy_agents.AgentsConfig(prompt="/t", prs=False, retry_hours=24)
    given = (asked.state, lambda: config, sessions, lambda pid: None, NOW, asked.forced)
    return answered(prechecked(prechecker, REPO, *given))


def test_s173_16_each_case_is_recorded_once() -> None:
    assert [case.name for case in cases()] == list(TICKS) and len(TICKS) == len(RECORDED["ticks"])
    assert [case.name for case in token_cases()] == list(TOKENS) and len(TOKENS) == len(RECORDED["tokens"])


@pytest.mark.parametrize("case", cases(), ids=lambda case: case.name)
def test_s173_16_the_tick_reads_and_decides_as_0_415_1_did(case: Case, tmp_path: Path) -> None:
    """The same paths with the same ETags, as many of them, and the same change check with the same reasons"""
    assert ran(case, tmp_path / "state", decided) == TICKS[case.name]


@pytest.mark.parametrize("case", token_cases(), ids=lambda case: case.name)
def test_s173_16_the_ticks_read_token_is_minted_as_0_415_1_minted_it(case: TokenCase, tmp_path: Path) -> None:
    kept = TokenFiles()

    def tick_token(*given: Any, **how: Any) -> ProductToken:
        state, repo, product, app_id, key, now, signer, api, write = given
        return tick_read.tick_token(state, repo, product, app_id, key, now, signer, api, kept, write, **how)

    app = SimpleNamespace(
        Answer=Answer,
        ProductToken=ProductToken,
        TICK_CACHE=TICK_CACHE,
        load_product_token=kept.load_product_token,
        save_product_token=kept.save_product_token,
    )
    reads = SimpleNamespace(tick_token=tick_token)
    assert minted(case, tmp_path, reads, app, agents, ShipmillError) == TOKENS[case.name]


# -- one read


def test_s173_16_state_watch_and_the_tick_call_the_commands_read() -> None:
    assert (
        vars(gate)["read_precheck"] is script_precheck.read and vars(state_watch)["prechecked"] is script_precheck.read
    )
    assert "read_precheck(" in inspect.getsource(Prechecker.read)
    assert "prechecked(" in inspect.getsource(state_watch.fresh_snapshot)


def test_s173_16_the_command_answers_what_to_keep_and_reads_it_back(tmp_path: Path) -> None:
    asked = paths(REPO, "main", WORKFLOWS)
    first = script_precheck.read(asked, (), github({}))
    assert first.moved == tuple(asked) and first.not_modified == 0
    said = Prechecked("script precheck", Outcome.MOVED, first.reads, first.moved, len(first.reads), 0)
    file = tmp_path / "kept.json"
    kept = [r.record() for r in first.reads]
    for data in (
        kept,
        {"ok": True, "reads": kept, "moved": list(said.moved)},
    ):
        file.write_text(json.dumps(data), encoding="utf-8")
        again = script_precheck.read(asked, kept_at(file), github({}))
        assert (again.reads, again.moved, again.not_modified) == (first.reads, (), 6)


def test_s173_16_the_command_exits_1_when_something_moved() -> None:
    (view,) = VIEWS
    assert view.exits is not None and view.exits.codes == {Outcome.UNCHANGED: 0, Outcome.MOVED: 1}


@pytest.mark.parametrize("text", ["{", "{}", "[1]", '[{"path": "p", "etag": null}]'])
def test_s173_16_a_kept_file_of_another_shape_is_refused_naming_it(text: str, tmp_path: Path) -> None:
    file = tmp_path / "kept.json"
    file.write_text(text, encoding="utf-8")
    with pytest.raises(ShipmillError, match=f"--kept {re.escape(str(file))}"):
        kept_at(file)
    with pytest.raises(ShipmillError, match="--kept"):
        kept_at(tmp_path / "gone.json")


@pytest.mark.parametrize("field", ["path", "etag", "digest"])
def test_s173_16_a_kept_read_holds_text(field: str) -> None:
    entry: dict[str, object] = {"path": "p", "etag": '"e"', "digest": "d"}
    assert kept_reads([entry]) == (KeptRead("p", '"e"', "d"),)
    with pytest.raises(ValueError, match=f"reads.{field} must be a string"):
        kept_reads([{**entry, field: 1}])


def test_s173_16_reads_come_back_in_their_order_however_many_run_at_once() -> None:
    asked = paths(REPO, "main", WORKFLOWS)
    assert [r.kept.path for r in read_all(asked, (), github({}), at_once=len(asked))] == asked


# -- the gate's side


def test_s173_16_the_gates_side_reads_no_config_without_a_cursor(tmp_path: Path) -> None:
    def config() -> policy_agents.AgentsConfig:
        raise AssertionError("the config is read only once cursor.json is found (S-103-5)")

    side = GateSide(tmp_path, config, None, (), NOW, lambda now: False, REPO, lambda pid: None)
    assert side_reason(side, NOW) == "no cursor.json"


@pytest.mark.parametrize(("deaths", "due"), [(DEAD_STREAK - 1, True), (DEAD_STREAK, False)])
def test_s173_16_a_dead_sessions_hand_is_a_reason_until_its_streak_is_capped(
    checkout: Git, deaths: int, due: bool
) -> None:
    """The last session's own death counts too; its end, an error, is no cause outside it (CAUSED)"""
    dead_launch(checkout, INCIDENT, Deaths(deaths - 1, LAUNCHED - dt.timedelta(minutes=30)))
    state, now = state_dir(checkout), LAUNCHED + dt.timedelta(minutes=5)
    side = GateSide(state, cfg, load_launches(state / LAUNCHES), (), now, lambda now: False, REPO, lambda pid: None)
    assert side.session_dead() is due
