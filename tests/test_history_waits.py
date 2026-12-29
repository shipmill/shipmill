"""Spec 136 (#2582): `shipmill history --waits` reports each gate's waits from its LAUNCH ticks'
lines and the sessions running at once from sessions.jsonl, and `--until` ends the window"""

import datetime as dt
import json
import plistlib
import re
from pathlib import Path

import pytest

from shipmill.commands import history as command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import gate_history
from shipmill.domain.gate.gate_records import SessionEnd, TickLine
from shipmill.domain.gate.launchd_job import label
from shipmill.store.gate_records import SESSIONS_JOURNAL, TICKS, append

from .host_commands import main, refused
from .test_gate_prune import GATE, REPO, repo
from .test_history import gate_state, launch_line, own_state, quiet
from .test_worktrees import Checkout

__all__ = ["repo"]  # the fixture, imported for the tests below

NOW = dt.datetime(2026, 12, 1, 9, 15, tzinfo=dt.UTC)
MINUTE = dt.timedelta(minutes=1)
HOUR = dt.timedelta(hours=1)
FIRST = "aaaaaaaa-1111-2222-3333-444444444444"
SECOND = "bbbbbbbb-1111-2222-3333-444444444444"
SKILL = Path(__file__).resolve().parents[1] / "skills" / "github-ship-watch" / "SKILL.md"


def wait(session: str, subject: int | None, seconds: int, source: str, start: dt.datetime) -> dict[str, object]:
    ready = start - dt.timedelta(seconds=seconds)
    return {"session": session, "subject": subject, "ready": ready.isoformat(), "from": source, "seconds": seconds}


def launch(
    state: Path,
    session: str,
    at: dt.datetime,
    waits: list[dict[str, object]] | None = None,
    item: str = "ISSUES NEW romamo/demo",
    ended: dt.datetime | None = None,
) -> None:
    """A LAUNCH tick's line, with its waits when given"""
    line = launch_line(session, at, item) | {"ended": (ended or at).isoformat()}
    append(state / TICKS, line | ({} if waits is None else {"waits": waits}))


def quiet_tick(state: Path, at: dt.datetime, ended: dt.datetime | None = None) -> None:
    append(state / TICKS, quiet(at)[0].record() | {"ended": (ended or at).isoformat()})


def ended(state: Path, session: str, launched: dt.datetime, end: dt.datetime | None) -> None:
    seconds = None if end is None else int((end - launched).total_seconds())
    record = SessionEnd(session, "ISSUES NEW romamo/demo", launched, end, seconds, "success", 1.0)
    append(state / SESSIONS_JOURNAL, record.record())


def seed_waits(state: Path) -> None:
    """Three waits in the window, written out of time order, and one tick on each side of it"""
    later = NOW + 10 * MINUTE
    launch(state, SECOND, later, [wait(SECOND, None, 40, "seen", later)], item="RELEASE_LANE romamo/demo")
    launch(state, FIRST, NOW, [wait(FIRST, 12, 185, "updated", NOW), wait(FIRST, 13, 95, "due", NOW)])
    launch(state, "before", NOW - MINUTE, [wait("before", 7, 3000, "blocker", NOW - MINUTE)])
    launch(state, "after", NOW + HOUR, [wait("after", 8, 3000, "blocker", NOW + HOUR)])


def when(at: dt.datetime) -> str:
    return at.astimezone(dt.UTC).strftime("%m-%d %H:%M")  # S-138-9: --waits prints UTC


def waits_args(c: Checkout, *more: str) -> list[str]:
    since, until = NOW.isoformat(), (NOW + HOUR).isoformat()
    return ["--repo", str(c.root / GATE), "history", "--waits", "--since", since, "--until", until, *more]


def fleet_home(c: Checkout, tmp_path: Path) -> Path:
    home = tmp_path / "home"
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    job = {
        "Label": label(REPO),
        "ProgramArguments": ["uvx", "shipmill", "gate", REPO],
        "WorkingDirectory": str(c.root / GATE),
    }
    (agents / f"{label(REPO)}.plist").write_bytes(plistlib.dumps(job))
    return home


# -- S-136-8: the waits ------------------------------------------------------------------------


def test_s136_8_percentiles_are_nearest_rank() -> None:
    assert gate_history.nearest_rank([10, 20, 30], 50) == 20  # rank ceil(1.5) = 2
    assert gate_history.nearest_rank([10, 20, 30], 90) == 30  # rank ceil(2.7) = 3
    assert gate_history.nearest_rank(list(range(1, 11)), 50) == 5  # rank 5, not the mean of 5 and 6
    assert gate_history.nearest_rank(list(range(1, 11)), 90) == 9
    assert gate_history.nearest_rank([7], 90) == 7
    with pytest.raises(ValueError, match="needs a wait"):
        gate_history.nearest_rank([], 50)


def test_s136_8_waits_prints_the_summary_then_each_wait_in_time_order(
    repo: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_waits(gate_state(repo))
    assert main(waits_args(repo), environ=own_state(repo.root)) == 0
    head, *lines = capsys.readouterr().out.splitlines()
    assert head.startswith(
        "3 waits, p50 1 min 35 s, p90 3 min 5 s, max 3 min 5 s (updated 1, due 1, seen 1); sessions at once: peak "
    )
    assert lines == [
        f"  {when(NOW)} #12 waited 3 min 5 s (updated), session aaaaaaaa",
        f"  {when(NOW)} #13 waited 1 min 35 s (due), session aaaaaaaa",
        f"  {when(NOW + 10 * MINUTE)} RELEASE_LANE romamo/demo waited 0 min 40 s (seen), session bbbbbbbb",
    ]


def test_s136_8_with_no_wait_it_says_so_and_the_sessions_part_follows(
    repo: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    state = gate_state(repo)
    quiet_tick(state, NOW, NOW + MINUTE)
    launch(state, FIRST, NOW + 2 * MINUTE)  # a line written before spec 136: no waits
    quiet_tick(state, NOW + HOUR)  # the newest tick, at --until: its end ends the unended session
    assert main(waits_args(repo), environ=own_state(repo.root)) == 0
    assert capsys.readouterr().out == (
        "no wait recorded in that window; sessions at once: peak 1, 1 for 0 h 58 min, 0 for 0 h 2 min\n"
    )


# -- S-136-9: the sessions at once -------------------------------------------------------------


def test_s136_9_each_session_runs_launched_to_ended_an_unended_one_to_the_newest_tick() -> None:
    """a runs 1 to 31 min, b (unended) from its tick's end, 11 min, to the newest tick's end,
    50.5 min; c's ended is null, so it counts in none"""
    ticks_at = [(FIRST, 0), (SECOND, 10), ("c", 40)]
    lines = [TickLine(NOW + n * MINUTE, NOW + (n + 1) * MINUTE, "LAUNCH", "work", s, None, {}) for s, n in ticks_at]
    lines.append(TickLine(NOW + 50 * MINUTE, NOW + 50.5 * MINUTE, "QUIET", "no change", None, None, {}))
    ends = {
        FIRST: SessionEnd(FIRST, None, NOW + MINUTE, NOW + 31 * MINUTE, 1800, "success", None),
        "c": SessionEnd("c", None, NOW + 41 * MINUTE, None, None, None, None),
    }
    report = gate_history.waits_report(lines, ends, NOW, NOW + HOUR)
    assert report.at_once == gate_history.AtOnce(2, (630, 1770, 1200))
    assert report.at_once.text() == "sessions at once: peak 2, 2 for 0 h 20 min, 1 for 0 h 29 min, 0 for 0 h 10 min"


def test_s136_9_the_time_at_each_count_is_clipped_to_the_window_and_the_journalled_span() -> None:
    """Before the first tick and a gap over an hour between ticks read no data, so count in none"""
    lines = [
        TickLine(NOW, NOW + MINUTE, "LAUNCH", "work", FIRST, None, {}),
        TickLine(NOW + 3 * HOUR, NOW + 3 * HOUR + MINUTE, "QUIET", "no change", None, None, {}),
    ]
    ends = {FIRST: SessionEnd(FIRST, None, NOW + 30 * MINUTE, NOW + 3.5 * HOUR, None, None, None)}
    report = gate_history.waits_report(lines, ends, NOW - HOUR, NOW + 4 * HOUR)
    assert report.at_once == gate_history.AtOnce(1, (60 + 1800, 1800))


def test_s136_9_the_cli_prints_the_sessions_at_once_from_sessions_jsonl(
    repo: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    state = gate_state(repo)
    launch(state, FIRST, NOW, ended=NOW + MINUTE)
    launch(state, SECOND, NOW + 10 * MINUTE, ended=NOW + 11 * MINUTE)
    ended(state, FIRST, NOW + MINUTE, NOW + 31 * MINUTE)
    ended(state, SECOND, NOW + 11 * MINUTE, None)  # it left no log: not counted
    quiet_tick(state, NOW + 50 * MINUTE)
    assert main(waits_args(repo), environ=own_state(repo.root)) == 0
    assert capsys.readouterr().out.endswith("sessions at once: peak 1, 1 for 0 h 30 min, 0 for 0 h 30 min\n")


# -- S-136-10: --until -------------------------------------------------------------------------


def test_s136_10_until_takes_the_forms_of_since_naming_itself() -> None:
    assert command.since_of("2h", NOW, "--until") == NOW - 2 * HOUR
    assert command.since_of(NOW.isoformat(), NOW, "--until") == NOW
    with pytest.raises(ShipmillError, match="--until 'tomorrow' is not a time"):
        command.since_of("tomorrow", NOW, "--until")


def test_s136_10_until_limits_the_tick_lines_and_defaults_to_now(
    repo: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    state = gate_state(repo)
    quiet_tick(state, NOW, NOW + MINUTE)
    launch(state, FIRST, NOW + 5 * MINUTE)
    since = ["--repo", str(repo.root / GATE), "history", "--since", NOW.isoformat()]
    until = (NOW + 5 * MINUTE).isoformat()  # a tick at --until is after it
    assert main([*since, "--until", until], environ=own_state(repo.root)) == 0
    [only] = capsys.readouterr().out.splitlines()
    assert only.endswith("QUIET no change")
    assert main(since, now=NOW + 2 * MINUTE, environ=own_state(repo.root)) == 0
    assert len(capsys.readouterr().out.splitlines()) == 1
    assert main(since, now=NOW + 6 * MINUTE, environ=own_state(repo.root)) == 0
    assert len(capsys.readouterr().out.splitlines()) == 2


def test_s136_10_until_bounds_the_waits_too(repo: Checkout, capsys: pytest.CaptureFixture[str]) -> None:
    seed_waits(gate_state(repo))
    args = ["--repo", str(repo.root / GATE), "history", "--waits", "--since", NOW.isoformat()]
    assert main([*args, "--until", (NOW + 10 * MINUTE).isoformat()], environ=own_state(repo.root)) == 0
    assert capsys.readouterr().out.startswith("2 waits, ")


@pytest.mark.parametrize("offset", [dt.timedelta(), -MINUTE])
def test_s136_10_an_until_not_after_since_is_refused_naming_both(repo: Checkout, offset: dt.timedelta) -> None:
    since, until = NOW.isoformat(), (NOW + offset).isoformat()
    args = ["--repo", str(repo.root / GATE), "history", "--since", since, "--until", until]
    assert re.search(
        re.escape(f"--until {until} is not after --since {since}"), refused(args, environ=own_state(repo.root))
    )


@pytest.mark.parametrize("flags", [["--until", "1h"], ["--waits"]])
def test_s136_10_until_or_waits_with_chart_is_refused(repo: Checkout, tmp_path: Path, flags: list[str]) -> None:
    chart = tmp_path / "x.svg"
    assert re.search(
        f"--chart draws up to now and takes no {flags[0]}",
        refused(
            ["--repo", str(repo.root / GATE), "history", "--chart", str(chart), *flags],
            now=NOW,
            environ=own_state(repo.root),
        ),
    )
    assert not chart.exists()


# -- S-136-11: --json and --fleet --------------------------------------------------------------


def test_s136_11_json_is_one_object_of_the_named_keys(repo: Checkout, capsys: pytest.CaptureFixture[str]) -> None:
    seed_waits(gate_state(repo))
    assert main(waits_args(repo, "--json"), environ=own_state(repo.root)) == 0
    found = json.loads(capsys.readouterr().out)
    assert set(found) == {"ok", "command", "since", "until", "waits", "summary", "at_once"}
    assert found["since"] == NOW.isoformat() and found["until"] == (NOW + HOUR).isoformat()
    assert [w["subject"] for w in found["waits"]] == [12, 13, None]
    assert found["waits"][0] == wait(FIRST, 12, 185, "updated", NOW) | {"at": NOW.isoformat()}
    assert found["summary"] == {
        "count": 3,
        "p50": 95,
        "p90": 185,
        "max": 185,
        "from": {"updated": 1, "blocker": 0, "session_end": 0, "due": 1, "seen": 1},
    }
    assert set(found["at_once"]) == {"peak", "seconds"}
    assert list(found["at_once"]["seconds"]) == [str(n) for n in range(found["at_once"]["peak"] + 1)]


def test_s136_11_json_with_no_wait_has_null_percentiles(repo: Checkout, capsys: pytest.CaptureFixture[str]) -> None:
    quiet_tick(gate_state(repo), NOW, NOW + MINUTE)
    assert main(waits_args(repo, "--json"), environ=own_state(repo.root)) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["waits"] == [] and found["summary"]["p50"] is None and found["summary"]["p90"] is None
    assert found["at_once"] == {"peak": 0, "seconds": {"0": 3600}}


def test_s136_11_fleet_reads_every_gate_job_one_entry_each(
    repo: Checkout, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_waits(gate_state(repo))
    home = fleet_home(repo, tmp_path)
    window = ["history", "--waits", "--fleet", "--since", NOW.isoformat(), "--until", (NOW + HOUR).isoformat()]
    assert main(window, home=home, environ=own_state(repo.root)) == 0
    head, *lines = capsys.readouterr().out.splitlines()
    assert head.startswith(f"{REPO}: 3 waits, ") and len(lines) == 3
    assert main([*window, "--json"], home=home, environ=own_state(repo.root)) == 0
    found = json.loads(capsys.readouterr().out)
    assert set(found) == {"ok", "command", "since", "until", "repos"}
    [entry] = found["repos"]
    assert entry["repo"] == REPO and set(entry) == {"repo", "waits", "summary", "at_once"}
    assert entry["summary"]["count"] == 3


# -- S-136-12: ship-watch names the flags ------------------------------------------------------


def test_s136_12_ship_watch_names_waits_until_and_what_g1s_check_reads() -> None:
    skill = SKILL.read_text(encoding="utf-8")
    assert "shipmill history --waits" in skill and "`--until`" in skill
    assert "The p90 wait and the peak of sessions at once are the numbers G-1's plan check reads" in skill
