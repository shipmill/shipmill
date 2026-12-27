"""Spec 169's slice 11 (S-169-22): `history` and `states` run from `commands/` and load nothing of the
gate, and `history` says a session it only waits on once (#2861)"""

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill import commands
from shipmill.domain.gate.gate_history import Entry, run_lines, runs
from shipmill.domain.gate.gate_records import TickLine
from shipmill.store.gate_records import TICKS, append

from .host_commands import main, ran, refused
from .test_v2_imports import SRC, imports

NOW = dt.datetime(2026, 12, 14, 7, 32, tzinfo=dt.UTC)
MINUTE = dt.timedelta(minutes=1)
WORDS = ("history", "states")
LOADED = """
import sys
from shipmill.commands import history, states
from shipmill.views import history, states
print(*sorted(name for name in sys.modules if name.startswith("shipmill.")))
"""


def test_s169_22_history_and_states_run_from_commands_and_load_nothing_of_the_gate() -> None:
    """S-169-22: each is a file of `commands/`, imports neither `gate` nor what reads GitHub, and
    a process that ran them has loaded no gate, no old CLI and none of the gate's journal writer"""
    for word in WORDS:
        assert commands.MOVED[(word,)] == word
        targets = {found.target for found in imports(SRC, SRC / "commands" / f"{word}.py")}
        assert not [t for t in targets if t.startswith(("shipmill.commands.gate", "shipmill.forge", "shipmill.cli"))]
    done = subprocess.run([sys.executable, "-c", LOADED], capture_output=True, text=True, check=True)
    loaded = set(done.stdout.split())
    assert {"shipmill.commands.history", "shipmill.views.states"} <= loaded
    assert not loaded & {"shipmill.commands.gate", "shipmill.cli", "shipmill.history", "shipmill.host_pause"}


def test_s169_22_a_checkout_path_before_states_is_refused_as_no_repo_name() -> None:
    """`states` reads no checkout: its `--repo` is owner/name, wherever it stands"""
    assert "a repo is owner/name" in refused(["--repo", ".", "states"])


@pytest.mark.parametrize(
    "extra", [{"ok": False, "command": "states"}, {"ok": True, "command": "history"}, {"ok": True}]
)
def test_s169_22_an_add_file_of_another_answer_is_refused(tmp_path: Path, extra: dict[str, object]) -> None:
    """S-129-10: `ok` and `command` come together, as `states` prints them, or not at all, as a host
    on an older release prints"""
    added = tmp_path / "other.json"
    added.write_text(json.dumps(extra | {"sources": []}), encoding="utf-8")
    assert "is not the states command's --json output" in refused(["states", "--add", str(added)])


# -- #2861: one line for a session a run of ticks waits on ---------------------------------------


def running(minutes: int, session: str = "s1", grew: int = 0) -> dict[str, object]:
    at, ran_for = NOW + minutes * MINUTE, minutes
    return {
        "at": at.isoformat(),
        "ended": at.isoformat(),
        "action": "RUNNING",
        "reason": f"session {session} on PRS_OPEN, running {ran_for} min, log grew {grew} min ago",
        "session": None,
        "item": None,
        "findings": [],
        "running": {"session": session, "item": "PRS_OPEN", "minutes": ran_for, "log_grew": grew},
    }


def entry(record: dict[str, object]) -> Entry:
    at = dt.datetime.fromisoformat(str(record["at"]))
    return Entry(TickLine(at, at, str(record["action"]), str(record["reason"]), None, None, record), None)


def test_2861_consecutive_running_ticks_of_one_session_are_one_line_and_json_keeps_each(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path / "co")], check=True)
    ticks = tmp_path / "co" / ".git" / "shipmill" / TICKS
    launch = running(0) | {"action": "LAUNCH", "reason": "work", "session": "s1", "item": "PRS_OPEN", "running": None}
    for record in (launch, *(running(m) for m in (5, 10, 15, 20))):
        append(ticks, record)
    argv = ["--repo", str(tmp_path / "co"), "history", "--since", NOW.isoformat()]
    state = {"XDG_STATE_HOME": str(tmp_path / "state")}
    shown = ran(argv, environ=state, now=NOW + 60 * MINUTE)
    assert shown.out.splitlines() == [
        "07:32-07:32 LAUNCH PRS_OPEN: session s1, still running or not read yet",
        "07:37-07:52 RUNNING session s1 on PRS_OPEN, running 20 min, log grew 0 min ago",
    ]
    found = json.loads(ran([*argv, "--json"], environ=state, now=NOW + 60 * MINUTE).out)
    assert [tick["action"] for tick in found["ticks"]] == ["LAUNCH", *["RUNNING"] * 4]


def test_2861_a_run_ends_at_another_session_another_tick_and_where_the_log_stops_growing() -> None:
    quiet = running(20) | {"action": "QUIET", "reason": "no change", "running": None}
    found = [running(5), running(10), running(15, "s2"), quiet, running(25, "s2"), running(30, "s2", 5)]
    found += [running(35, "s2", 10), running(40, "s2")]
    kept = runs([entry(record) for record in found])
    assert [len(run) for run in kept] == [2, 1, 1, 1, 2, 1]
    assert run_lines(kept[4]) == ["08:02-08:07 RUNNING session s2 on PRS_OPEN, running 35 min, log grew 10 min ago"]


def test_2861_running_ticks_that_name_no_one_session_stay_a_line_each() -> None:
    """A gate at its cap names every live session in its reason, and `running` is null"""
    assert [len(run) for run in runs([entry(running(m) | {"running": None}) for m in (5, 10)])] == [1, 1]


def test_s169_22_a_fleet_with_no_gate_job_prints_nothing_to_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["history", "--fleet"], home=tmp_path, now=NOW) == 0
    assert capsys.readouterr().out == ""
