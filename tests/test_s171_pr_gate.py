"""`script pr-gate` on the v2 core (spec 171, slice 8): it judges as release 0.411.0 did, reads the
verdicts that release kept and writes ones it can read, and its readers take its JSON, not its lines.
tests/fixtures/pr_gate/ holds what that release printed and kept for the scenarios used here"""

import json
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

import pytest

from shipmill import UVX
from shipmill.commands.gate import listing_verdicts
from shipmill.commands.script_pr__gate import NAME, Exit, PrGate, PullVerdict
from shipmill.domain.gate.listing import GateVerdict
from shipmill.domain.items.verdict import VerdictKey
from shipmill.store import verdict_row

from . import test_pr_gate as pg
from .test_app import REPO
from .test_pr_gate_json import SCENARIOS, Run, gate_on, person
from .test_s159_verdict_store import Kept, conflicting, issue, keyed, run
from .test_s159_verdict_store import person as keyed_person

FIXTURES = Path(__file__).parent / "fixtures" / "pr_gate"
RELEASE = "0.411.0"
VERDICTS: dict[str, Any] = json.loads((FIXTURES / f"verdicts-{RELEASE}.json").read_text(encoding="utf-8"))
KEPT: dict[str, dict[str, Any]] = json.loads((FIXTURES / f"kept-{RELEASE}.json").read_text(encoding="utf-8"))

JUDGED: dict[str, Callable[[Path], Run]] = {
    **{code.value: made for code, made in SCENARIOS.items()},
    "READY": lambda t: gate_on(t, None, {7: person()}),
}


def test_s171_18_the_recording_reaches_every_verdicts_exit_code() -> None:
    assert set(VERDICTS) == set(JUDGED)
    assert {found["exit"] for found in VERDICTS.values()} == {0, 1, 3, 4, 5, 6, 7, 8, 9, 10}


@pytest.mark.parametrize("name", sorted(VERDICTS))
def test_s171_18_the_moved_gate_judges_as_the_last_release_did(tmp_path: Path, name: str) -> None:
    recorded = VERDICTS[name]
    gate = JUDGED[name](tmp_path)
    prose, coded = gate(), gate("--json")
    printed = json.loads(coded.stdout.replace(UVX, "<cli>"))
    assert (printed["exit"], printed["prs"]) == (recorded["exit"], recorded["prs"])
    assert prose.returncode == coded.returncode == recorded["exit"]
    lines = [line for pull in recorded["prs"] for line in pull["lines"]]
    assert prose.stdout.replace(UVX, "<cli>").splitlines() == lines


# -- a kept verdict --------------------------------------------------------------------------------


def windowed(tmp_path: Path) -> Path:
    """A checkout with a land window that is closed and whose last held merge is known"""
    work = pg.checkout(tmp_path, {".github/shipmill.toml": pg.WINDOW_CONFIG})
    pg.window_as(tmp_path, {**pg.CLOSED, "last_held_merge": "2026-11-13T17:40:00+02:00"})
    return work


# each verdict the release kept, by its name in the recording: the same run on the moved gate
KEEPS: dict[str, Callable[[Path, Kept], object]] = {
    "ready": lambda t, s: run(t, None, {7: keyed_person()}, store=s),
    "blocked": lambda t, s: run(t, None, {7: conflicting()}, store=s),
    "closing an issue": lambda t, s: run(t, windowed(t), {7: pg.held()}, store=s, issues={7: issue()}),
    "running and red base": lambda t, s: run(
        t,
        None,
        {7: keyed_person()},
        store=s,
        threads={7: keyed(base_rollup="FAILURE")},
        base_runs=[pg.base_run("failure")],
    ),
    "a tool": lambda t, s: run(
        t, None, {7: keyed_person()}, "--agent", "--tool", f"Shipmill @ {version('shipmill')}", store=s
    ),
}


@pytest.mark.parametrize("name", sorted(KEPT))
def test_s171_19_a_kept_verdict_is_the_last_releases_byte_for_byte(tmp_path: Path, name: str) -> None:
    """The same row for the same inputs, so either gate finds the other's under its own key. Two parts
    can't match a recording: the running version, put in the release's place, and the policy commit,
    which each test's new checkout makes"""
    store = Kept()
    KEEPS[name](tmp_path, store)
    [(pull, key, verdict)] = store.puts
    recorded = KEPT[name]
    released = verdict_row.key_of(recorded["key"].replace(RELEASE, version("shipmill")))
    assert (key.policy is None) == (released.policy is None)
    policy = key.policy
    mine = {k: v for k, v in verdict_row.encode(pull, key, verdict).items() if k != "judged_at"}
    theirs = {**recorded, "key": verdict_row.key_json(with_policy(released, policy))}
    assert mine == theirs


def with_policy(key: VerdictKey, policy: str | None) -> VerdictKey:
    return VerdictKey(**{**{name: getattr(key, name) for name in key.__dataclass_fields__}, "policy": policy})


# -- its readers -----------------------------------------------------------------------------------

MISLEADING = "#7 REFUSED state=OPEN mergeable=MERGEABLE base=main head=none checks=0 green=0 pending=0 failed=9"


def test_s171_20_the_ticks_listing_reads_the_verdict_not_the_lines(tmp_path: Path) -> None:
    pull = PullVerdict(7, "READY", 0, "OPEN", "MERGEABLE", "main", pg.HEAD_SHA, (), (MISLEADING,))
    read = listing_verdicts(REPO, lambda: None, lambda asked, place: PrGate(NAME, Exit.READY, (pull,)))
    assert read([7], tmp_path, None).read == {7: GateVerdict("READY", pg.HEAD_SHA, (MISLEADING,))}
