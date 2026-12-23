"""Spec 138 (#2634): `shipmill history --follow` prints the history, then each tick and session end
the journals gain, each once, until SIGINT or SIGTERM; `history` and `--waits` print UTC"""

import datetime as dt
import json
import re
import signal
from collections.abc import Callable
from pathlib import Path

import pytest

from shipmill import history
from shipmill.commands import history as command

from .host_commands import main, refused
from .test_gate_prune import GATE, REPO, repo
from .test_history import gate_state, launch_line, own_state, quiet
from .test_history_waits import fleet_home, seed_waits, waits_args
from .test_worktrees import Checkout

__all__ = ["repo"]  # the fixture, imported for the tests below

NOW = dt.datetime(2026, 12, 1, 9, 15, tzinfo=dt.UTC)
MINUTE = dt.timedelta(minutes=1)
SESSION = "abcdef01-2345-4678-9abc-def012345678"
Step = Callable[[], None]


def quiet_at(state: Path, at: dt.datetime) -> None:
    history.append(state / history.TICKS, quiet(at)[0].record() | {"ended": at.isoformat(), "session": None})


def session_end(session: str = SESSION, launched: dt.datetime = NOW + 5 * MINUTE) -> history.SessionEnd:
    ended = launched + 22 * MINUTE
    return history.SessionEnd(
        session, "ISSUES NEW romamo/demo", launched, ended, 1320, "success", 15.7, "ok", False, "Landed #2522", (2522,)
    )


def paced(*steps: Step) -> tuple[command.Pace, list[float]]:
    """A pace whose sleep runs the next step at once instead of waiting, and once the steps are
    done calls the SIGTERM handler --follow installed, as the signal would"""
    stop = command.Stop()
    left = list(steps)
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        if left:
            left.pop(0)()
            return
        handler = signal.getsignal(signal.SIGTERM)
        assert callable(handler)
        handler(signal.SIGTERM, None)

    return command.Pace(sleep, stop), slept


def follow_args(c: Checkout, *more: str) -> list[str]:
    return ["--repo", str(c.root / GATE), "history", "--follow", "--since", NOW.isoformat(), *more]


# -- S-138-7: --follow ----------------------------------------------------------------------------


def test_s138_7_follow_prints_the_history_then_each_new_tick_and_session_end_once(
    repo: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    state = gate_state(repo)
    quiet_at(state, NOW)
    history.append(state / history.SESSIONS_JOURNAL, session_end("earlier", NOW - 60 * MINUTE).record())
    ticks, ends = state / history.TICKS, state / history.SESSIONS_JOURNAL
    whole = json.dumps(session_end().record()) + "\n"

    def launch() -> None:  # a LAUNCH tick, and its session's end only half written
        history.append(ticks, launch_line(SESSION, NOW + 5 * MINUTE))
        with ends.open("a", encoding="utf-8") as handle:
            handle.write(whole[:40])

    def finish() -> None:
        with ends.open("a", encoding="utf-8") as handle:
            handle.write(whole[40:])

    def retain() -> None:  # the retention step rewrites ticks.jsonl without the QUIET tick
        assert history.prune_journal(ticks, "at", NOW + dt.timedelta(days=30, minutes=1)) == 1

    before = sorted(p.name for p in state.iterdir())
    pace, slept = paced(launch, finish, retain, lambda: quiet_at(state, NOW + 20 * MINUTE), lambda: None)
    handlers = signal.getsignal(signal.SIGINT), signal.getsignal(signal.SIGTERM)
    assert main(follow_args(repo), now=NOW + MINUTE, environ=own_state(repo.root), pace=pace) == 0
    assert capsys.readouterr().out.splitlines() == [
        "09:15-09:15 QUIET no change",
        f"09:20-09:20 LAUNCH ISSUES NEW romamo/demo: session {SESSION}, still running or not read yet",
        "09:42 session abcdef01 ended after 22 min, ok, $15.70: Landed #2522",
        "09:35-09:35 QUIET no change",
    ]
    assert set(slept) == {command.POLL}  # one look a second
    assert (signal.getsignal(signal.SIGINT), signal.getsignal(signal.SIGTERM)) == handlers  # put back
    assert sorted(p.name for p in state.iterdir()) == before  # it wrote nothing of its own


def test_s138_7_follow_waits_for_a_journal_that_does_not_exist_yet(
    repo: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    state = gate_state(repo)
    pace, _ = paced(lambda: None, lambda: quiet_at(state, NOW + MINUTE))
    assert main(follow_args(repo), now=NOW + MINUTE, environ=own_state(repo.root), pace=pace) == 0
    assert capsys.readouterr().out.splitlines() == ["no tick recorded in that time", "09:16-09:16 QUIET no change"]


def test_s138_7_sigint_stops_it_with_exit_0(repo: Checkout, capsys: pytest.CaptureFixture[str]) -> None:
    def interrupt() -> None:
        handler = signal.getsignal(signal.SIGINT)
        assert callable(handler)
        handler(signal.SIGINT, None)

    pace, slept = paced(interrupt, lambda: pytest.fail("it looked again after SIGINT"))
    assert main(follow_args(repo), now=NOW + MINUTE, environ=own_state(repo.root), pace=pace) == 0
    assert slept == [command.POLL]
    assert capsys.readouterr().out == "no tick recorded in that time\n"


def test_s138_7_json_prints_one_object_per_line(repo: Checkout, capsys: pytest.CaptureFixture[str]) -> None:
    state = gate_state(repo)
    quiet_at(state, NOW)

    def launch() -> None:
        history.append(state / history.TICKS, launch_line(SESSION, NOW + 5 * MINUTE))
        history.append(state / history.SESSIONS_JOURNAL, session_end().record())

    pace, _ = paced(launch)
    assert main(follow_args(repo, "--json"), now=NOW + MINUTE, environ=own_state(repo.root), pace=pace) == 0
    found = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [list(o) for o in found] == [["ok", "command", "repo", key] for key in ("tick", "tick", "session_end")]
    assert found[0]["tick"]["at"] == NOW.isoformat()
    assert found[1]["tick"]["session"] == SESSION and found[1]["tick"]["session_end"]["summary"] == "Landed #2522"
    assert found[2]["session_end"] == session_end().record() | {"unpushed": None}


def test_s138_7_fleet_starts_each_line_with_its_repo(
    repo: Checkout, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state = gate_state(repo)
    quiet_at(state, NOW)
    home = fleet_home(repo, tmp_path)
    args = ["history", "--follow", "--fleet", "--since", NOW.isoformat()]
    pace, _ = paced(lambda: history.append(state / history.SESSIONS_JOURNAL, session_end().record()))
    assert main(args, home=home, now=NOW + MINUTE, environ=own_state(repo.root), pace=pace) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"{REPO} 09:15-09:15 QUIET no change",
        f"{REPO} 09:42 session abcdef01 ended after 22 min, ok, $15.70: Landed #2522",
    ]
    pace, _ = paced(lambda: quiet_at(state, NOW + MINUTE))
    assert main([*args, "--json"], home=home, now=NOW + MINUTE, environ=own_state(repo.root), pace=pace) == 0
    found = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [(o["repo"], o["tick"]["at"]) for o in found] == [
        (REPO, NOW.isoformat()),
        (REPO, (NOW + MINUTE).isoformat()),
    ]


def test_s138_7_fleet_with_no_gate_job_fails_instead_of_following_nothing(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / "Library" / "LaunchAgents").mkdir(parents=True)
    pace, slept = paced(lambda: pytest.fail("it followed no journal"))
    assert re.search(
        "--fleet found no gate job on this host to follow",
        refused(["history", "--follow", "--fleet"], home=home, now=NOW, environ=own_state(tmp_path), pace=pace),
    )
    assert slept == []


def test_s138_7_a_malformed_line_while_following_fails_naming_it(repo: Checkout) -> None:
    state = gate_state(repo)
    quiet_at(state, NOW)

    def garble() -> None:
        with (state / history.TICKS).open("a", encoding="utf-8") as handle:
            handle.write("not json\n")

    pace, _ = paced(garble)
    assert re.search(
        "line 2 is malformed", refused(follow_args(repo), now=NOW + MINUTE, environ=own_state(repo.root), pace=pace)
    )


# -- S-138-8: --follow takes no --chart, --waits or --until ---------------------------------------


@pytest.mark.parametrize(
    ("more", "flag"), [(["--chart", "x.svg"], "--chart"), (["--waits"], "--waits"), (["--until", "1h"], "--until")]
)
def test_s138_8_follow_refuses_chart_waits_and_until_naming_both(
    repo: Checkout, tmp_path: Path, more: list[str], flag: str
) -> None:
    pace, slept = paced()
    args = [part if part != "x.svg" else str(tmp_path / "x.svg") for part in more]
    assert re.search(
        f"--follow .* {flag}:",
        refused(follow_args(repo, *args), now=NOW + MINUTE, environ=own_state(repo.root), pace=pace),
    )
    assert slept == [] and not (tmp_path / "x.svg").exists()


# -- S-138-9: one time zone -----------------------------------------------------------------------


def test_s138_9_history_prints_utc_and_json_keeps_the_offset(
    repo: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    east = dt.timezone(dt.timedelta(hours=2))
    at = NOW.astimezone(east)  # 11:15 at +02:00, 09:15 UTC
    state = gate_state(repo)
    history.append(state / history.TICKS, launch_line(SESSION, at))
    history.append(state / history.SESSIONS_JOURNAL, session_end(launched=at).record())
    gate = ["--repo", str(repo.root / GATE), "history", "--since", NOW.isoformat()]
    assert main(gate, now=NOW + 30 * MINUTE, environ=own_state(repo.root)) == 0
    [printed] = capsys.readouterr().out.splitlines()
    assert printed.startswith("09:15-09:15 LAUNCH ") and ", ended 09:37 after 22 min" in printed
    assert main([*gate, "--json"], now=NOW + 30 * MINUTE, environ=own_state(repo.root)) == 0
    [tick] = json.loads(capsys.readouterr().out)["ticks"]
    assert tick["at"] == "2026-12-01T11:15:00+02:00" and tick["session_end"]["ended"] == "2026-12-01T11:37:00+02:00"
    pause = history.PauseLine(at, "start", "disk", None, "the disk is full")
    assert pause.line() == "09:15 PAUSE start disk: the disk is full"


def test_s138_9_waits_prints_utc(repo: Checkout, capsys: pytest.CaptureFixture[str]) -> None:
    seed_waits(gate_state(repo))
    assert main(waits_args(repo), environ=own_state(repo.root)) == 0
    _, first, *_ = capsys.readouterr().out.splitlines()
    assert first == "  12-01 09:15 #12 waited 3 min 5 s (updated), session aaaaaaaa"


def test_s138_9_since_reads_today_and_a_date_as_utc_midnight_and_the_chart_as_local() -> None:
    midnight = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
    late = dt.datetime(2026, 12, 1, 23, 30, tzinfo=dt.timezone(dt.timedelta(hours=-5)))  # 04:30 UTC on the 2nd
    assert command.since_of("today", NOW) == midnight
    assert command.since_of("today", late) == midnight + dt.timedelta(days=1)
    assert command.since_of("2026-12-01", late, "--until") == midnight
    here = NOW.astimezone()
    local = here.replace(hour=0, minute=0, second=0, microsecond=0)
    assert command.since_of("today", NOW, local=True) == local
    assert command.since_of("2026-12-01", NOW, local=True) == dt.datetime(2026, 12, 1, tzinfo=here.tzinfo)


def test_s138_9_the_chart_keeps_the_local_midnight(repo: Checkout, tmp_path: Path) -> None:
    quiet_at(gate_state(repo), NOW)
    chart = tmp_path / "load.svg"
    args = ["--repo", str(repo.root / GATE), "history", "--chart", str(chart), "--since", "2026-12-01"]
    assert main(args, now=NOW + dt.timedelta(days=1), environ=own_state(repo.root)) == 0
    assert "shipmill history 12-01 00:00-" in chart.read_text(encoding="utf-8")  # the host's own midnight
