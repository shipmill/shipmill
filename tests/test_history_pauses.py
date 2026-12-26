"""Spec 115 (S-115-9 to S-115-11): the host's pause journal, `host/pauses.jsonl`, and the
history that reads it"""

import datetime as dt
import json
import re
import threading
from pathlib import Path

import pytest

from shipmill import history
from shipmill.commands._history import chart
from shipmill.domain.gate import host_pauses
from shipmill.domain.gate.gate_records import End
from shipmill.domain.gate.host_pause import DISK_FLOOR, HostPause, Rate
from shipmill.errors import ReleaseError
from shipmill.github_budget import HOST, Bucket
from shipmill.host.git import Git
from shipmill.store import host_pauses as pause_store
from shipmill.store.host_pause import journal_pause

from .host_commands import main, refused
from .test_gate import checkout
from .test_gate_ends import INIT, OK
from .test_gate_outside_ends import DISK_FULL, GH_LIMIT, HostGate, folder
from .test_gate_pause import SESSION as LAUNCHED
from .test_gate_prune import GATE, REPO, repo
from .test_gate_walk import NOW
from .test_history import gate_state
from .test_history_chart import SVG, at, root, tick, titled
from .test_worktrees import Checkout

__all__ = ["checkout", "folder", "repo"]  # the fixtures, imported for the tests below

APP_HERE = Bucket.app(7, "romamo")  # an App bucket on the gate repo's owner (REPO is romamo/demo)
APP_ELSEWHERE = Bucket.app(7, "someone-else")


def line(minutes: float, event: str, cause: str = "github_limit", bucket: Bucket | None = HOST) -> history.PauseLine:
    return history.PauseLine(at(minutes), event, cause, bucket, f"{event} of {cause}")


def journalled(folder: Path) -> list[dict[str, object]]:
    return [json.loads(text) for text in (folder / history.PAUSES).read_text(encoding="utf-8").splitlines()]


def write(folder: Path, *lines: history.PauseLine) -> None:
    for found in lines:
        history.append(folder / history.PAUSES, found.record())


# -- S-115-9: the journal ------------------------------------------------------------------------


def test_s115_9_a_github_limit_pause_journals_its_start_and_its_lift(checkout: Git, folder: Path) -> None:
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    gate.ended(INIT, GH_LIMIT, OK)
    gate.tick(NOW + dt.timedelta(minutes=10))  # writes the pause, which holds
    gate.tick(NOW + dt.timedelta(minutes=20))  # still held: no second start
    gate.rate = Rate(True, None)
    gate.tick(NOW + dt.timedelta(minutes=30))  # lifts it
    gate.tick(NOW + dt.timedelta(minutes=40))  # lifted: nothing more
    assert journalled(folder) == [
        {
            "at": (NOW + dt.timedelta(minutes=1)).isoformat(),
            "event": "start",
            "cause": "github_limit",
            "bucket": "host",
            "reason": f"GitHub's rate limit stopped session {LAUNCHED}",
        },
        {
            "at": (NOW + dt.timedelta(minutes=30)).isoformat(),
            "event": "lift",
            "cause": "github_limit",
            "bucket": "host",
            "reason": "gh api rate_limit shows room on host",
        },
    ]


def test_s115_9_a_pause_that_starts_and_lifts_between_ticks_is_journalled(checkout: Git, folder: Path) -> None:
    """#2050: the pause starts at the session's end and lifts on the next tick, which journals no PAUSED"""
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    gate.ended(INIT, GH_LIMIT, OK)
    gate.rate = Rate(True, None)  # room again by the tick that reads the session's end
    decision = gate.tick(NOW + dt.timedelta(minutes=10))
    assert decision.action.value != "PAUSED"
    assert [(r["event"], r["at"]) for r in journalled(folder)] == [
        ("start", (NOW + dt.timedelta(minutes=1)).isoformat()),
        ("lift", (NOW + dt.timedelta(minutes=10)).isoformat()),
    ]


def test_s115_9_a_disk_pause_journals_its_start_and_its_lift_with_no_bucket(checkout: Git, folder: Path) -> None:
    gate = HostGate(checkout, folder)
    gate.tick(NOW)
    gate.ended(INIT, DISK_FULL, OK)
    gate.free = 100
    gate.tick(NOW + dt.timedelta(minutes=10))
    gate.free = DISK_FLOOR
    gate.tick(NOW + dt.timedelta(minutes=20))
    found = pause_store.load_pauses(folder / history.PAUSES)
    assert [(p.event, p.cause, p.bucket) for p in found] == [("start", "disk", None), ("lift", "disk", None)]
    assert found[0].reason == f"no space left on device stopped session {LAUNCHED}"
    assert found[1].reason == "the checkout's file system has 2.0 GiB free"
    for record in journalled(folder):  # the keys the spec names and nothing else: no token, no path
        assert set(record) == set(pause_store.PAUSE_KEYS)


def test_s115_9_lines_older_than_30_days_are_dropped(folder: Path) -> None:
    old = history.PauseLine(NOW - dt.timedelta(days=31), "start", "disk", None, "an old one")
    kept = history.PauseLine(NOW - dt.timedelta(days=29), "lift", "disk", None, "a recent one")
    write(folder, old, kept)
    journal_pause(folder, HostPause(End.DISK, "s1", NOW), "start", NOW, "no space left on device stopped session s1")
    assert [p.reason for p in pause_store.load_pauses(folder / history.PAUSES)] == [
        "a recent one",
        "no space left on device stopped session s1",
    ]


def test_s115_9_gates_writing_at_once_lose_no_line(folder: Path) -> None:
    """Several gates on one host: each write appends one whole line under the journal's lock,
    and a prune that rewrites the file never drops another gate's line"""
    write(folder, history.PauseLine(NOW - dt.timedelta(days=40), "start", "disk", None, "old"))
    pause = HostPause(End.GITHUB_LIMIT, "s1", NOW, bucket=HOST)

    def gate(n: int) -> None:
        for k in range(25):
            when = NOW + dt.timedelta(seconds=n * 100 + k)
            journal_pause(folder, pause, "start" if k % 2 == 0 else "lift", when, f"gate {n} write {k}")

    threads = [threading.Thread(target=gate, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    found = pause_store.load_pauses(folder / history.PAUSES)
    assert sorted(p.reason for p in found) == sorted(f"gate {n} write {k}" for n in range(8) for k in range(25))


@pytest.mark.parametrize(
    "bad",
    [
        "not json",
        json.dumps({"at": NOW.isoformat(), "event": "start", "cause": "disk", "bucket": None}),  # no reason
        json.dumps({"at": NOW.isoformat(), "event": "paused", "cause": "disk", "bucket": None, "reason": "x"}),
        json.dumps({"at": NOW.isoformat(), "event": "start", "cause": "disk", "bucket": "host", "reason": "x"}),
        json.dumps({"at": NOW.isoformat(), "event": "start", "cause": "github_limit", "bucket": "nope", "reason": "x"}),
        json.dumps({"at": "2026-12-02T03:00:00", "event": "lift", "cause": "disk", "bucket": None, "reason": "x"}),
    ],
)
def test_s115_9_a_malformed_line_fails_naming_it(folder: Path, bad: str) -> None:
    write(folder, line(0, "start"))
    with (folder / history.PAUSES).open("a", encoding="utf-8") as handle:
        handle.write(bad + "\n")
    with pytest.raises(ReleaseError, match=r"pauses\.jsonl line 2 is malformed"):
        pause_store.load_pauses(folder / history.PAUSES)


# -- S-115-10: the chart reads it ----------------------------------------------------------------


def test_s115_10_a_pause_holds_a_gate_by_cause_bucket_and_owner() -> None:
    assert line(0, "start", "disk", None).holds("romamo")
    assert line(0, "start", "disk", None).holds(None)
    assert line(0, "start", bucket=HOST).holds("romamo")
    assert line(0, "start", bucket=APP_HERE).holds("romamo") and line(0, "start", bucket=APP_HERE).holds("Romamo")
    assert not line(0, "start", bucket=APP_ELSEWHERE).holds("romamo")
    assert not line(0, "start", bucket=APP_HERE).holds(None)


def test_s115_10_a_journalled_pause_is_a_mark_on_the_pause_lane_an_unlifted_one_to_now() -> None:
    spans = host_pauses.pause_spans([line(10, "start"), line(20, "lift"), line(50, "start", "disk", None)])
    gate = chart.Gate("o/r", [tick(0, 1), tick(40, 41)], {}, True, spans)
    found = [m for m in chart.marks(gate, chart.Window(at(0), at(60), None)) if m.lane is chart.Lane.PAUSE]
    assert [(m.start, m.end, m.state) for m in found] == [
        (at(10), at(20), chart.State.PAUSED),
        (at(50), at(60), chart.State.PAUSED),  # no lift: to now
    ]
    assert "github_limit on host" in found[0].title and "lifted: lift of github_limit" in found[0].title
    assert "disk, still holding" in found[1].title


def test_s115_10_a_pause_over_a_paused_tick_counts_once_in_the_paused_share() -> None:
    # a PAUSED tick from 30 to the next tick at 45, and a journalled pause from 20 to 40
    ticks = [tick(0, 1), tick(30, 31, "PAUSED", "github_limit"), tick(45, 46)]
    spans = host_pauses.pause_spans([line(20, "start"), line(40, "lift")])
    window = chart.Window(at(0), at(100), None)
    found = chart.totals(chart.Gate("o/r", ticks, {}, True, spans), window)
    assert found.shares["paused"] == 25  # 20 to 45, not 15 + 20
    assert sum(found.shares.values()) == 100
    without = chart.totals(chart.Gate("o/r", ticks, {}, True), window)
    assert without.shares["paused"] == 15


def test_s115_10_a_pause_counts_in_the_fleet_rows_and_the_heatmap_totals() -> None:
    spans = host_pauses.pause_spans([line(10, "start"), line(40, "lift")])
    gate = chart.Gate("o/r", [tick(0, 1)], {}, True, spans)
    assert chart.totals(gate, chart.Window(at(0), at(100), None)).shares["paused"] == 30
    heatmap = chart.Window(at(0), at(3 * 24 * 60), None)
    pieces = chart.segments(chart.marks(gate, heatmap), heatmap)
    paused = sum((p.end - p.start for p in pieces if p.state is chart.State.PAUSED), dt.timedelta())
    assert paused == dt.timedelta(minutes=30)
    svg = chart.svg([gate], chart.Window(at(0), at(100), None), fleet=True)
    assert any(c == "paused" for c, _ in titled(svg))


def _journal_for(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    state = tmp_path / "xdg"
    return state / "shipmill" / "host", {"XDG_STATE_HOME": str(state)}


def test_s115_10_history_chart_draws_the_pauses_that_hold_the_gate_and_not_another_owners(
    repo: Checkout, tmp_path: Path
) -> None:
    gate_root = repo.root / GATE
    repo.git(gate_root).run("remote", "set-url", "origin", f"https://github.com/{REPO}.git")
    history.append(
        gate_state(repo) / history.TICKS,
        {"at": at(0).isoformat(), "ended": at(1).isoformat(), "action": "QUIET", "reason": "no change"}
        | {"session": None, "item": None, "tier": None, "findings": []},
    )
    host, environ = _journal_for(tmp_path)
    write(
        host,
        line(5, "start", bucket=APP_HERE),
        line(10, "start", bucket=APP_ELSEWHERE),
        line(15, "lift", bucket=APP_HERE),
        line(20, "lift", bucket=APP_ELSEWHERE),
        line(25, "start", "disk", None),
        line(35, "lift", "disk", None),
    )
    out = tmp_path / "load.svg"
    args = ["--repo", str(gate_root), "history", "--chart", str(out), "--since", at(0).isoformat()]
    assert main(args, now=at(60), environ=environ) == 0
    text = out.read_text(encoding="utf-8")
    paused = [t for c, t in titled(text) if c == "paused"]
    assert len(paused) == 2
    assert any(f"github_limit on {APP_HERE}" in t for t in paused) and any("paused: disk" in t for t in paused)
    assert not any(str(APP_ELSEWHERE) in t for t in paused)
    totals = [t.text for t in root(text).iter(f"{SVG}text") if t.text and t.text.startswith(f"{gate_root.name}: ")]
    assert len(totals) == 1 and "paused 33%" in totals[0]  # 5-15 and 25-35 of 60 minutes


# -- S-115-11: the text view and --json ----------------------------------------------------------


def _with_a_pause(repo: Checkout, tmp_path: Path) -> dict[str, str]:
    for minutes in (0, 30):
        history.append(
            gate_state(repo) / history.TICKS,
            {"at": at(minutes).isoformat(), "ended": at(minutes + 1).isoformat(), "action": "QUIET"}
            | {"reason": "no change", "session": None, "item": None, "tier": None, "findings": []},
        )
    host, environ = _journal_for(tmp_path)
    write(host, line(10, "start", "disk", None), line(40, "lift", "disk", None), line(-10, "start"))
    return environ


def test_s115_11_the_text_view_prints_each_pause_line_in_time_order(
    repo: Checkout, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    environ = _with_a_pause(repo, tmp_path)
    args = ["--repo", str(repo.root / GATE), "history", "--since", at(0).isoformat()]
    assert main(args, now=at(60), environ=environ) == 0
    lines = capsys.readouterr().out.splitlines()
    t = history.utc
    assert lines == [
        f"{t(at(0))}-{t(at(1))} QUIET no change",
        f"{t(at(10))} PAUSE start disk: start of disk",
        f"{t(at(30))}-{t(at(31))} QUIET no change",
        f"{t(at(40))} PAUSE lift disk: lift of disk",
    ]  # the host pause from before --since is left out


def test_s115_11_json_carries_the_pauses(repo: Checkout, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    environ = _with_a_pause(repo, tmp_path)
    args = ["--repo", str(repo.root / GATE), "history", "--json", "--since", at(0).isoformat()]
    assert main(args, now=at(60), environ=environ) == 0
    found = json.loads(capsys.readouterr().out)
    assert len(found["ticks"]) == 2
    assert found["pauses"] == [
        {"at": at(10).isoformat(), "event": "start", "cause": "disk", "bucket": None, "reason": "start of disk"},
        {"at": at(40).isoformat(), "event": "lift", "cause": "disk", "bucket": None, "reason": "lift of disk"},
    ]


def test_s115_11_a_malformed_journal_fails_the_history(repo: Checkout, tmp_path: Path) -> None:
    host, environ = _journal_for(tmp_path)
    host.mkdir(parents=True)
    (host / history.PAUSES).write_text("{}\n", encoding="utf-8")
    assert re.search(
        "line 1 is malformed", refused(["--repo", str(repo.root / GATE), "history"], now=at(60), environ=environ)
    )
