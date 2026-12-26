"""Spec 103, Part 3, the gate's side: a walk's tier 6 read passes `--patch <snapshot.json>`, the
session's snapshot keeps tier 6's readings, and tick.json records a patch drift (S-103-21)"""

import datetime as dt
import json
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.commands import state_watch
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.gate_records import Action, TickRecord
from shipmill.domain.gate.watch_row import GateRead
from shipmill.errors import ReleaseError
from shipmill.host.git import Git, state_dir
from shipmill.reconcile.state_read import StateRead, drifted, watch_words
from shipmill.store.gate_snapshot import SNAPSHOT, save_snapshot

from . import watch_out
from .old_tick import load_tick, record_tick, watch_state
from .test_gate import checkout
from .test_gate_precheck import Forge, tick
from .test_gate_snapshot import OBSERVING, source
from .test_gate_walk import NOW, REPO, Source

__all__ = ["checkout"]  # the fixture, imported for the tests below

ROOT = Path(__file__).resolve().parents[1]
WATCH = ROOT / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
DRIFT = "tier 6 patch drift: #13 TRIAGED != NEEDS_PR"
READINGS = {"triage": {}, "inputs": "abc", "reconciled": NOW.isoformat(), "read": NOW.isoformat()}


@dataclass
class Runs:
    """watch_state.py's read as the gate makes it in process: each one's words logged, tier 6
    answering a drift line"""

    commands: list[list[str]] = field(default_factory=list)

    def __call__(self, words: list[str], env: Mapping[str, str] | None, known: Mapping[str, object]) -> GateRead:
        self.commands.append(words)
        return GateRead([], f"{DRIFT}\nnote: something else\n" if "--patch" in words else "")


def test_s103_21_a_walks_tier_6_read_is_patched_and_keeps_its_drift(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = Runs()
    state = watch_state(REPO, tmp_path, StateRead(), tmp_path / "state", NOW, reader=runs)
    changes = Changes("sig", known={"default_branch": "main"})
    state.tier(3, changes)
    state.tier(6, changes)
    state.tier(6, changes)  # spec 061's read again before a hand-off: every open issue
    third, sixth, again = runs.commands
    assert "--patch" not in third and "--patch" not in again
    at = sixth.index("--patch")
    assert sixth[at + 1] == str((tmp_path / "state").absolute() / SNAPSHOT)
    assert sixth[sixth.index("--tier") + 1] == "6"
    assert state.drift == [13]
    assert capsys.readouterr().err == f"{DRIFT}\n"  # the drift line, on the tick's own stderr


def test_s103_21_drift_lines_name_their_issues(capsys: pytest.CaptureFixture[str]) -> None:
    assert drifted(f"{DRIFT}\ntier 6 patch drift: #7 none != NEW\nother\n") == [13, 7]
    assert drifted("tier 6 patch drift: #x A != B\n") == []
    capsys.readouterr()


def test_s103_17_the_tier_6_command_carries_the_patch() -> None:
    cmd = watch_words(REPO, Path("/w"), StateRead(), tier=6, patch=Path("/s/snapshot.json"))
    assert cmd[cmd.index("--patch") + 1] == "/s/snapshot.json"
    assert "--patch" not in watch_words(REPO, Path("/w"), StateRead(), tier=6)


@dataclass
class Drifting(Source):
    """A state read whose tier 6 read found the patching wrong for some issues"""

    drift: list[int] = field(default_factory=list)


def test_s103_21_tick_json_records_the_patch_drift(checkout: Git) -> None:
    found = source()
    drifting = Drifting(tiers=found.tiers, swept=found.swept, drift=[13, 7])
    decision = tick(checkout, drifting, Forge(), NOW, agents=OBSERVING)
    assert decision.action is Action.LAUNCH
    path = state_dir(checkout) / "tick.json"
    assert json.loads(path.read_text(encoding="utf-8"))["patch_drift"] == [13, 7]
    record = load_tick(path)
    assert record is not None and record.patch_drift == (13, 7)


def test_s103_21_a_tick_without_drift_writes_no_key(checkout: Git) -> None:
    tick(checkout, source(), Forge(), NOW, agents=OBSERVING)
    path = state_dir(checkout) / "tick.json"
    assert "patch_drift" not in json.loads(path.read_text(encoding="utf-8"))
    record = load_tick(path)
    assert record is not None and record.patch_drift == ()


@pytest.mark.parametrize("drift", [[], ["13"], [0], "13"])
def test_s103_21_a_malformed_patch_drift_is_refused(tmp_path: Path, drift: object) -> None:
    path = tmp_path / "tick.json"
    record = record_tick(path, None, NOW, "QUIET", "quiet", None, False, None)
    assert record == TickRecord(NOW, "QUIET", "quiet", None, None)
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**data, "patch_drift": drift}), encoding="utf-8")
    with pytest.raises(ReleaseError, match="patch_drift"):
        load_tick(path)


def test_s103_17_the_sessions_snapshot_keeps_tier_6s_readings_read_with_its_flags(tmp_path: Path) -> None:
    path = tmp_path / SNAPSHOT
    path.write_text(json.dumps({"flags": ["--trusted-only"], **READINGS}), encoding="utf-8")
    save_snapshot(path, NOW, ["--trusted-only"], (), (6,), (), ())
    found = json.loads(path.read_text(encoding="utf-8"))
    assert {k: found[k] for k in READINGS} == READINGS
    assert found["at"] == NOW.isoformat() and found["tiers"] == [6]
    save_snapshot(path, NOW, [], (), (6,), (), ())  # other flags: the readings go (D-16)
    assert not set(READINGS) & set(json.loads(path.read_text(encoding="utf-8")))


def test_s103_17_a_snapshot_over_an_unreadable_file_starts_over(tmp_path: Path) -> None:
    path = tmp_path / SNAPSHOT
    path.write_text("{not json", encoding="utf-8")
    save_snapshot(path, NOW, [], (), (6,), (), ())
    assert set(json.loads(path.read_text(encoding="utf-8"))) == {"at", "flags", "precheck", "tiers", "rows"}


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


def test_s103_17_watch_state_passes_the_patch_to_triage(ws: ModuleType) -> None:
    w = watch_out.watch(trusted_only=True)
    assert ws.triage_asked(w, patch=Path("/s/snapshot.json")).patch == Path("/s/snapshot.json")
    assert ws.triage_asked(w).patch is None
    assert state_watch.drift_notes(("note: x", DRIFT)) == [DRIFT]  # it goes on to the notes, the rest doesn't


def test_s103_17_a_session_snapshot_beside_tier_6s_readings_still_reads(ws: ModuleType) -> None:
    taken = dt.datetime(2026, 10, 27, 12, 0, tzinfo=dt.UTC)
    read = {"path": "repos/o/r/git/ref/heads/main", "etag": 'W/"a"', "digest": "d"}
    data = {"at": taken.isoformat(), "flags": [], "precheck": [read], "tiers": [6], "rows": [], **READINGS}
    at, moment, flags, kept, tiers, rows = ws.snapshot_of(data)
    assert (moment, flags, tiers, rows) == (taken, [], (6,), [])
    with pytest.raises(ValueError, match="expected exactly"):
        ws.snapshot_of({**data, "other": 1})


@pytest.mark.parametrize("flags", [["--patch", "/s"], ["--tier", "4", "--patch", "/s"]])
def test_s103_17_watch_state_takes_patch_with_tier_6_alone(flags: list[str]) -> None:
    proc = watch_out.watched(
        subprocess.run([sys.executable, str(WATCH), "o/r", *flags], capture_output=True, text=True, check=False)
    )
    assert proc.returncode == 2 and "--patch goes with --tier 6" in proc.stderr
