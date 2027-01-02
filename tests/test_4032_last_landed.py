"""#4032 (S-009-65): `last_landed` comes from the newer of the gate's two records of it, a tick's in-flight record,
which only a QUIET tick writes, and precheck.json's flight, which each change check keeps, `checked` its time"""

import datetime as dt
from pathlib import Path

from shipmill.domain.gate.gate_records import InFlight, Landed, TickRecord
from shipmill.domain.gate.precheck import Prechecks
from shipmill.store.gate_records import TICK, save_tick
from shipmill.store.precheck import keep_prechecks

from .test_3843_status_from_kept import GATED, no_live
from .test_3943_status_text import LATER, gate_records, gated, tick_line
from .test_s169_status import REPO, checkout, shipmill

HOUR = dt.timedelta(hours=1)


def busy_gate(tmp_path: Path, checked: dt.datetime) -> Path:
    """A QUIET tick that recorded #770's landing, then a LAUNCH tick whose change check, at checked, read #771's"""
    root = checkout(tmp_path / "repo", GATED)
    state = gated(root)
    gate_records(state)
    quiet = InFlight(landed=Landed(770, LATER - 20 * HOUR))
    (state / "ticks.jsonl").write_text(tick_line(LATER - 3 * HOUR, quiet), encoding="utf-8")
    save_tick(state / TICK, TickRecord(LATER - dt.timedelta(minutes=5), "LAUNCH", "handed #42", None, None))
    flight = InFlight(landed=Landed(771, LATER - 2 * HOUR, "The newer one"))
    keep_prechecks(state, False, Prechecks((), checked, (), flight, "main", False))
    return root


# proves: S-009-65
def test_s009_65_a_change_check_newer_than_the_last_quiet_tick_gives_the_last_landed(tmp_path: Path) -> None:
    checked = LATER - dt.timedelta(minutes=10)
    root = busy_gate(tmp_path, checked)
    given, _ = no_live(tmp_path, now=lambda: LATER)
    answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    assert answer["last_landed"] == {
        "ref": f"{REPO}#771",
        "title": "The newer one",
        "at": (LATER - 2 * HOUR).isoformat(),
        "recorded_at": checked.isoformat(),
    }


# proves: S-009-65
def test_s009_65_an_older_change_check_leaves_the_ticks_record(tmp_path: Path) -> None:
    root = busy_gate(tmp_path, LATER - 4 * HOUR)
    given, _ = no_live(tmp_path, now=lambda: LATER)
    landed = shipmill(given, "--repo", str(root), "status", "--json").answer["last_landed"]
    assert (landed["ref"], landed["recorded_at"]) == (f"{REPO}#770", (LATER - 3 * HOUR).isoformat())
