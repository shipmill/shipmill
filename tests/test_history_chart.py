"""Spec 115: `shipmill history --chart FILE`, a gate's load as one SVG from spec 113's journals"""

import datetime as dt
import os
import plistlib
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zoneinfo
from collections.abc import Mapping
from pathlib import Path

import pytest

from shipmill import history
from shipmill import history_chart as chart
from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.launchd import gate_repos, label

from .test_gate_prune import GATE, REPO, repo
from .test_history import gate_state, own_state
from .test_worktrees import Checkout

__all__ = ["repo"]  # the fixture, imported for the tests below

SVG = "{http://www.w3.org/2000/svg}"
EET = dt.timezone(dt.timedelta(hours=2), "EET")
T0 = dt.datetime(2026, 12, 2, 0, 0, tzinfo=dt.UTC)  # 02:00 in EET


def at(minutes: float) -> dt.datetime:
    return T0 + dt.timedelta(minutes=minutes)


def tick(
    start: float,
    end: float,
    action: str = "QUIET",
    reason: str = "no change",
    session: str | None = None,
    item: str | None = None,
    tier: int | None = None,
    numbers: tuple[int, ...] = (),
) -> history.TickLine:
    record: dict[str, object] = {"tier": tier}
    return history.TickLine(at(start), at(end), action, reason, session, item, record, numbers)


def ended(session: str, start: float, end: float | None, cost: float | None = 1.5) -> history.SessionEnd:
    stop = None if end is None else at(end)
    seconds = None if end is None else int((end - start) * 60)
    return history.SessionEnd(session, "ISSUES NEW o/r", at(start), stop, seconds, "success", cost)


def window(minutes: float, since: float = 0) -> chart.Window:
    return chart.Window(at(since), at(since + minutes), EET)


def gate(ticks: list[history.TickLine], ends: Mapping[str, history.SessionEnd] | None = None) -> chart.Gate:
    return chart.Gate("o/r", ticks, ends or {}, True)


def root(text: str) -> ET.Element:
    return ET.fromstring(text)


def rects(svg: str) -> list[ET.Element]:
    return list(root(svg).iter(f"{SVG}rect"))


def titled(svg: str) -> list[tuple[str, str]]:
    """Each rect that carries a tooltip: its class and its title"""
    found = []
    for r in rects(svg):
        title = r.find(f"{SVG}title")
        if title is not None and title.text is not None:
            found.append((r.get("class", ""), title.text))
    return found


def a_morning() -> chart.Gate:
    """Ticks every 15 minutes over 2 hours: a long read before a launch, a running tick, an error,
    a pause, and a session that ended"""
    ticks = [
        tick(0, 1),
        tick(
            15,
            35,
            "LAUNCH",
            "ISSUES NEW o/r needs an agent (tier 6); read tiers 1-6",
            "s1",
            "ISSUES NEW o/r",
            6,
            (12, 14),
        ),
        tick(45, 46, "RUNNING", "session s1 is working"),
        tick(60, 62, "ERROR", "gh: 502"),
        tick(75, 76, "PAUSED", "github_limit until 03:30"),
        tick(90, 91),
    ]
    return gate(ticks, {"s1": ended("s1", 15, 55, 2.25)})


# -- S-115-1: the file ---------------------------------------------------------------------------


def test_s115_1_history_chart_writes_one_svg_with_no_script_or_reference(
    repo: Checkout, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state = gate_state(repo)
    for t in a_morning().ticks:
        history.append(
            state / history.TICKS,
            {"at": t.at.isoformat(), "ended": t.ended.isoformat(), "action": t.action, "reason": t.reason}
            | {"session": t.session, "item": t.item, "tier": None, "findings": []},
        )
    history.append(state / history.SESSIONS_JOURNAL, ended("s1", 15, 55).record())
    out = tmp_path / "load.svg"
    args = ["--repo", str(repo.root / GATE), "history", "--chart", str(out), "--since", T0.isoformat()]
    assert main(args, now=at(120), environ=own_state(repo.root)) == 0
    assert capsys.readouterr().out == f"wrote {out}\n"
    text = out.read_text(encoding="utf-8")
    svg = root(text)
    assert svg.tag == f"{SVG}svg"
    assert "<script" not in text and "href" not in text and "@import" not in text
    assert re.findall(r"https?://[^\"]+", text) == ["http://www.w3.org/2000/svg"]  # the namespace, no fetch


def test_s115_1_journal_text_is_escaped_and_a_control_character_kept_out_of_the_xml() -> None:
    bad = '<script>alert(1)</script> & " ]]> \x1b[31m'
    ticks = [tick(0, 5, "LAUNCH", bad, "s1", bad), tick(10, 11, "ERROR", bad)]
    said = '<script>alert(1)</script> & " ]]> �[31m'
    for minutes, fleet in ((120, False), (120, True), (3 * 24 * 60, True)):
        text = chart.svg([chart.Gate(bad, ticks, {"s1": ended("s1", 5, 9)})], window(minutes), fleet=fleet)
        names = [t.text for t in root(text).iter(f"{SVG}text")]  # parses: ESC is no XML 1.0 character
        assert "<script" not in text and "\x1b" not in text
        assert any(n is not None and n.startswith(said) for n in names)  # the gate's name, on its totals
        if not fleet:
            assert any(said in t for _, t in titled(text))


def test_s115_1_chart_and_json_together_are_refused(repo: Checkout, tmp_path: Path) -> None:
    args = ["--repo", str(repo.root / GATE), "history", "--chart", str(tmp_path / "x.svg"), "--json"]
    with pytest.raises(ReleaseError, match="--chart writes an SVG and --json prints JSON"):
        main(args, now=at(120), environ=own_state(repo.root))
    assert not (tmp_path / "x.svg").exists()


# -- S-115-2: view A's lanes ---------------------------------------------------------------------


def test_s115_2_view_a_draws_reads_sessions_and_pauses_on_their_lanes() -> None:
    found = {(m.lane, m.start, m.end, m.state, m.thin) for m in chart.marks(a_morning(), window(120))}
    read, session, pause = chart.Lane.READ, chart.Lane.SESSION, chart.Lane.PAUSE
    assert (read, at(15), at(35), chart.State.READING, False) in found  # the long read before the launch
    assert (read, at(45), at(46), chart.State.READING, True) in found  # a RUNNING tick: a thin mark
    assert (session, at(35), at(55), chart.State.SESSION, False) in found  # from the launch tick's end
    assert (pause, at(75), at(90), chart.State.PAUSED, False) in found  # up to the next tick's start


def test_s115_2_an_unended_session_runs_to_the_newest_tick_and_one_with_no_log_is_a_mark() -> None:
    ticks = [tick(0, 5, "LAUNCH", "work", "s1", "ISSUES NEW o/r"), tick(30, 31, "RUNNING", "s1 runs")]
    [running] = [m for m in chart.marks(gate(ticks), window(60)) if m.lane is chart.Lane.SESSION]
    assert (running.start, running.end) == (at(5), at(31))
    assert "still running" in running.title
    [unknown] = [
        m for m in chart.marks(gate(ticks, {"s1": ended("s1", 0, None)}), window(60)) if m.lane is chart.Lane.SESSION
    ]
    assert unknown.start == unknown.end == at(5) and "left no log" in unknown.title


def test_s115_2_marks_outside_the_window_are_left_out_and_the_rest_clipped() -> None:
    ticks = [tick(0, 10), tick(50, 70)]
    found = chart.marks(gate(ticks), window(30, since=20))
    assert [(m.start, m.end) for m in found] == [(at(50), at(50))]  # the tick starting as it ends
    clipped = chart.marks(gate([tick(15, 40)]), window(10, since=20))
    assert [(m.start, m.end) for m in clipped] == [(at(20), at(30))]


# -- S-115-3: the tooltips -----------------------------------------------------------------------


def test_s115_3_every_mark_carries_a_title_with_its_times_and_outcome() -> None:
    svg = chart.svg([a_morning()], window(120), fleet=False)
    tips = titled(svg)
    marks = [r for r in rects(svg) if r.get("class") in {s.value for s in chart.State if s is not chart.State.IDLE}]
    drawn = [r for r in marks if r.find(f"{SVG}title") is not None]
    assert len(drawn) == len(chart.marks(a_morning(), window(120)))  # every mark has one; legend swatches none
    tips_text = [t for _, t in tips]
    assert any(t.startswith("12-02 02:15-02:35 LAUNCH tier 6: ISSUES NEW o/r") for t in tips_text)
    assert "12-02 02:35-02:55 session s1 on ISSUES NEW o/r #12 #14: success, 40 min, $2.25" in tips_text
    assert any(t.startswith("12-02 03:00-03:02 ERROR: gh: 502") for t in tips_text)


# -- S-115-4: colour is state --------------------------------------------------------------------


def test_s115_4_a_marks_fill_is_its_state_never_its_item_kind() -> None:
    plans = [tick(0, 1, "LAUNCH", "w", "s1", "PLANS o/r"), tick(10, 11, "LAUNCH", "w", "s2", "PRS_OPEN o/r")]
    ends = {"s1": ended("s1", 1, 5), "s2": ended("s2", 11, 20)}
    svg = chart.svg([gate(plans, ends)], window(30), fleet=False)
    classes = {c for c, t in titled(svg) if " session " in t}
    assert classes == {"session"}  # a plan's session and a pull request's read the same
    errors = [tick(0, 1, "ERROR", "boom"), tick(5, 6, "SESSION_DEAD", "dead")]
    assert {m.state for m in chart.marks(gate(errors), window(10))} == {chart.State.ERROR}


def test_s115_4_light_and_dark_palettes_and_a_legend_of_five_states() -> None:
    svg = chart.svg([a_morning()], window(120), fleet=False)
    style = root(svg).find(f"{SVG}style")
    assert style is not None and style.text is not None
    assert "@media (prefers-color-scheme: dark)" in style.text
    light, dark = style.text.split("@media (prefers-color-scheme: dark)")
    for state in ("reading", "session", "error", "paused"):
        assert f".{state}{{fill:" in light and f".{state}{{fill:" in dark
    texts = [t.text for t in root(svg).iter(f"{SVG}text")]
    for name in ("tick read", "session", "error", "paused", "idle"):
        assert name in texts


# -- S-115-5: the axis ---------------------------------------------------------------------------


def test_s115_5_the_axis_is_local_named_and_steps_by_the_span() -> None:
    w = window(6 * 60)
    assert w.zone_name() == "times in EET, UTC+02:00"
    assert [x.strftime("%H:%M") for x in chart.labels(w)] == [
        "02:00",
        "03:00",
        "04:00",
        "05:00",
        "06:00",
        "07:00",
        "08:00",
    ]
    assert chart.step(dt.timedelta(hours=12)) == dt.timedelta(hours=1)
    assert chart.step(dt.timedelta(hours=13)) == dt.timedelta(hours=3)
    assert chart.step(dt.timedelta(days=1)) == dt.timedelta(hours=3)
    assert chart.step(dt.timedelta(hours=25)) == dt.timedelta(hours=6)
    assert [x.hour for x in chart.labels(window(20 * 60))] == [3, 6, 9, 12, 15, 18, 21]
    texts = [t.text for t in root(chart.svg([a_morning()], w, fleet=False)).iter(f"{SVG}text")]
    assert "times in EET, UTC+02:00" in texts and "02:00" in texts


# -- S-115-6: the totals -------------------------------------------------------------------------


def test_s115_6_shares_sum_to_100_counting_an_overlap_once_by_precedence() -> None:
    # 0-10 reading, 10-20 a session, 15-25 an error over it, 25-40 paused, the rest idle
    ticks = [
        tick(0, 10, "LAUNCH", "w", "s1", "ISSUES NEW o/r"),
        tick(15, 25, "ERROR", "boom"),
        tick(25, 26, "PAUSED", "limit"),
        tick(40, 40),
    ]
    found = chart.totals(gate(ticks, {"s1": ended("s1", 0, 20, 0.5)}), window(100))
    assert found.shares == {"reading": 10, "session": 5, "error": 10, "paused": 15, "idle": 60}
    assert sum(found.shares.values()) == 100
    assert (found.sessions, found.cost_usd) == (1, 0.5)
    line = found.line("o/r", window(100))
    assert line == "o/r: reading 10%, session 5%, paused 15%, errors 10%, idle 60%; 1 session, $0.50"


def test_s116_8_a_tick_that_launched_several_draws_and_counts_each_session_once() -> None:
    # #2361: a LAUNCH tick above max_sessions 1 names every session it started in its launches key
    both = (history.Launched("s1", "ISSUES NEW o/r", at(0)), history.Launched("s2", "PRS_OPEN o/r", at(0)))
    several = history.TickLine(at(0), at(5), "LAUNCH", "w", "s1", "ISSUES NEW o/r", {}, (), both)
    again = history.TickLine(at(20), at(21), "LAUNCH", "w", "s2", "PRS_OPEN o/r", {}, (), both[1:])
    ends = {"s1": ended("s1", 5, 30, 1.25), "s2": ended("s2", 5, 40, 0.5)}
    w = window(60)
    sessions = [m for m in chart.marks(gate([several], ends), w) if m.lane is chart.Lane.SESSION]
    spans = [(m.start, m.end, m.label) for m in sessions]
    assert spans == [(at(5), at(30), "ISSUES NEW o/r"), (at(5), at(40), "PRS_OPEN o/r")]
    assert "session s2 on PRS_OPEN o/r: success, 35 min, $0.50" in sessions[1].title
    found = chart.totals(gate([several, again], ends), w)
    assert (found.sessions, found.cost_usd) == (2, 1.75)  # s2, named by two ticks, counts once
    old = chart.totals(gate([tick(0, 5, "LAUNCH", "w", "s1", "ISSUES NEW o/r")], ends), w)
    assert (old.sessions, old.cost_usd) == (1, 1.25)  # a line without launches reads as before


def test_s116_8_each_session_bar_a_tick_started_shows_above_the_longer_ones() -> None:
    # #2361: the sessions one tick started share their start, so a longer bar drawn last hid a shorter one whole
    both = (history.Launched("s1", "ISSUES NEW o/r", at(0)), history.Launched("s2", "PRS_OPEN o/r", at(0)))
    several = history.TickLine(at(0), at(5), "LAUNCH", "w", "s1", "ISSUES NEW o/r", {}, (), both)
    ends = {"s1": ended("s1", 5, 30, 1.25), "s2": ended("s2", 5, 40, 0.5)}
    drawn = [t for c, t in titled(chart.svg([gate([several], ends)], window(60), False)) if c == "session"]
    assert [t.split(" session ")[1].split(" on ")[0] for t in drawn] == ["s2", "s1"]  # the shorter on top


def test_s115_6_percents_round_to_a_whole_100() -> None:
    assert chart.percents({"a": 1, "b": 1, "c": 1}) == {"a": 34, "b": 33, "c": 33}
    assert chart.percents({"a": 0, "b": 0}) == {"a": 0, "b": 0}


# -- S-115-7: the fleet --------------------------------------------------------------------------


def test_s115_7_fleet_draws_a_row_per_gate_and_a_stopped_one_reads_stopped(
    repo: Checkout, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state = gate_state(repo)
    history.append(
        state / history.TICKS,
        {"at": at(0).isoformat(), "ended": at(10).isoformat(), "action": "QUIET", "reason": "no change"}
        | {"session": None, "item": None, "tier": None, "findings": []},
    )
    home = tmp_path / "home"
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    other = "o/other"
    for name in (REPO, other):
        job = {
            "Label": label(name),
            "ProgramArguments": ["uvx", "shipmill", "gate", name],
            "WorkingDirectory": str(repo.root / GATE),
        }
        (agents / f"{label(name)}.plist").write_bytes(plistlib.dumps(job))
    out = tmp_path / "fleet.svg"
    args = ["history", "--fleet", "--chart", str(out), "--since", T0.isoformat()]
    assert main(args, home=home, now=at(60), environ=own_state(repo.root), job_loaded=lambda r: r != other) == 0
    assert capsys.readouterr().out == f"wrote {out}\n"
    text = out.read_text(encoding="utf-8")
    names = [t.text for t in root(text).iter(f"{SVG}text")]
    rows = [n for n in names if n in (REPO, other)]
    assert rows == list(gate_repos(home))  # plist order
    totals = [n for n in names if n is not None and n.startswith(f"{other}: ")]
    assert totals == [
        f"{other}: reading 17%, session 0%, paused 0%, errors 0%, idle 0%, stopped 83%; 0 sessions, "
        f"$0.00; stopped since {at(10).astimezone().strftime('%H:%M')}"
    ]
    stopped = [t for c, t in titled(text) if c == "stopped"]
    assert len(stopped) == 1 and stopped[0].endswith(" stopped")
    local = chart.Window(at(0), at(60), None)
    read = f"{local.range(at(0), at(10))} tick read"
    assert [c for c, t in titled(text) if t == read] == ["reading", "reading"]  # each row's merged read
    shares = [n for n in names if n is not None and n.startswith("reading ")]
    assert shares == [
        "reading 17%, session 0%, paused 0%, errors 0%" + (", stopped 83%" if name == other else "")
        for name in gate_repos(home)
    ]  # each row's shares at its end, in words (S-115-14)


def test_s115_7_a_loaded_gate_has_no_stopped_time() -> None:
    found = chart.totals(gate([tick(0, 10)]), window(60))
    assert found.stopped is None and "stopped" not in found.shares and found.shares["idle"] == 83


# -- S-115-8: the heatmap ------------------------------------------------------------------------


def test_s115_8_over_two_days_a_cell_per_hour_filled_by_its_busy_share() -> None:
    # 02:00-02:30 EET busy half the hour; an error tick at 04:10 EET; a quiet tick between, so
    # no gap reads no data (S-115-12)
    ticks = [tick(0, 30), tick(75, 75.5), tick(130, 131, "ERROR", "boom")]
    w = window(3 * 24 * 60)
    rows = chart.cells(gate(ticks), w)
    assert len(rows) == 4  # 12-02 to 12-05 in EET, the last partly
    first = rows[0]
    assert len(first) == 24
    assert first[0].outside and first[1].outside  # 00:00 and 01:00 EET are before the window
    assert first[2].busy == pytest.approx(0.5) and chart.heat(first[2].busy) == 3
    assert first[4].errors == 1 and first[4].busy == pytest.approx(1 / 60)
    assert chart.heat(0) == 0 and chart.heat(0.01) == 1 and chart.heat(1) == chart.HEAT_STEPS
    svg = chart.svg([gate(ticks)], w, fleet=False)
    errored = [t for c, t in titled(svg) if c == "errored"]
    assert errored == ["12-02 04:00-05:00 busy 2%, 1 error tick"]
    assert all(c.startswith("heat") or c == "errored" for c, _ in titled(svg))  # no lanes in view C


def test_s115_5_a_window_across_a_change_of_the_clock_keeps_each_times_offset() -> None:
    """Helsinki leaves summer time at 04:00 EEST on 2026-10-25, 01:00 UTC"""
    helsinki = zoneinfo.ZoneInfo("Europe/Helsinki")
    since = dt.datetime(2026, 10, 24, 12, 0, tzinfo=dt.UTC)
    w = chart.Window(since, since + dt.timedelta(hours=60), helsinki)
    assert w.zone_name() == "times in EEST, UTC+03:00, then EET, UTC+02:00"
    assert w.local(dt.datetime(2026, 10, 24, 22, 0, tzinfo=dt.UTC)) == "01:00"  # still summer time
    assert w.local(dt.datetime(2026, 10, 25, 22, 0, tzinfo=dt.UTC)) == "00:00"  # winter time
    rows = chart.cells(gate([tick(0, 1)]), w)
    assert [len(r) for r in rows] == [24, 25, 24, 24]  # the 25th falls back an hour
    assert rows[1][0].start == dt.datetime(2026, 10, 24, 21, 0, tzinfo=dt.UTC)  # its local midnight


def test_s115_5_the_cli_charts_in_the_hosts_zone_at_each_instant(repo: Checkout, tmp_path: Path) -> None:
    """With no zone given, the window reads the host's zone at each instant, as `astimezone()`
    does, not the offset in force now for the whole window. The CLI runs with TZ set to Helsinki,
    so the test proves it on a host in any zone: from a `--since` in the other season, the axis
    names both offsets"""
    helsinki = zoneinfo.ZoneInfo("Europe/Helsinki")
    now = dt.datetime.now(dt.UTC)
    since = next(
        s
        for k in range(1, 13)
        if (s := now - dt.timedelta(days=30 * k)).astimezone(helsinki).tzname() != now.astimezone(helsinki).tzname()
    )
    out = tmp_path / "load.svg"
    run = subprocess.run(
        [sys.executable, "-m", "shipmill", "--repo", str(repo.root / GATE), "history", "--chart", str(out)]
        + ["--since", since.isoformat()],
        env=os.environ | own_state(repo.root) | {"TZ": "Europe/Helsinki"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stderr
    texts = [t.text for t in root(out.read_text(encoding="utf-8")).iter(f"{SVG}text")]
    [axis] = [t for t in texts if t is not None and t.startswith("times in ")]
    seasons = [when.astimezone(helsinki) for when in (since, now)]
    named = [f"{x.tzname()}, UTC{x.strftime('%z')[:3]}:{x.strftime('%z')[3:]}" for x in seasons]
    assert axis == f"times in {named[0]}, then {named[1]}"  # both seasons' offsets, in order


def test_s115_5_an_hour_the_clock_repeats_is_labelled_once_and_one_it_skips_moves_on() -> None:
    """Helsinki repeats 03:00 on 2026-10-25 and skips it on 2026-03-29; at a 3-hour step the
    axis labels the repeated hour once and the hour after the skip in its place"""
    helsinki = zoneinfo.ZoneInfo("Europe/Helsinki")
    back = chart.Window(
        dt.datetime(2026, 10, 24, 21, 0, tzinfo=dt.UTC), dt.datetime(2026, 10, 25, 21, 0, tzinfo=dt.UTC), helsinki
    )
    assert [x.strftime("%H:%M") for x in chart.labels(back)] == [
        "00:00",
        "03:00",
        "06:00",
        "09:00",
        "12:00",
        "15:00",
        "18:00",
        "21:00",
    ]
    forward = chart.Window(
        dt.datetime(2026, 3, 28, 22, 0, tzinfo=dt.UTC), dt.datetime(2026, 3, 29, 22, 0, tzinfo=dt.UTC), helsinki
    )
    assert [x.strftime("%H:%M") for x in chart.labels(forward)] == [
        "00:00",
        "04:00",
        "06:00",
        "09:00",
        "12:00",
        "15:00",
        "18:00",
        "21:00",
        "00:00",
    ]


def test_s115_5_after_a_half_hour_change_of_the_clock_the_labels_stay_on_whole_hours() -> None:
    """Lord Howe Island moves its clock by 30 minutes; after the change the axis still labels
    whole local hours, not the half hours an hour's step in UTC lands on"""
    lord_howe = zoneinfo.ZoneInfo("Australia/Lord_Howe")
    since = dt.datetime(2026, 10, 3, 10, 0, tzinfo=dt.UTC)  # 21:00 on 10-03, before 02:00 jumps to 02:30
    w = chart.Window(since, since + dt.timedelta(hours=12), lord_howe)
    assert [x.strftime("%H:%M") for x in chart.labels(w)] == [
        "21:00",
        "22:00",
        "23:00",
        "00:00",
        "01:00",
        "03:00",
        "04:00",
        "05:00",
        "06:00",
        "07:00",
        "08:00",
        "09:00",
    ]
    back = chart.Window(since.replace(month=4, day=4), since.replace(month=4, day=5, hour=22), lord_howe)
    assert {x.minute for x in chart.labels(back)} == {0}  # 02:00 falls back to 01:30 on 04-05
