"""Spec 005's record: a headless gate records each item that waits on a needs-decision reply
in needs-decision.json, and sends no notification for it (D-161)"""

import datetime as dt
import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from shipmill.agents import AgentsConfig, Mode
from shipmill.app import AppCheck
from shipmill.autonomy import Hold
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.launch import Launch, Process
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.errors import ReleaseError
from shipmill.host.git import Git, state_dir
from shipmill.store.launches import save_launch
from shipmill.store.session_waits import DECISIONS, WAITING

from .old_tick import Decision, tick_lines, tick_record
from .test_app import APP_ID, REPO
from .test_gate import ISSUES, NO_PRUNE, NOW, FakeClaude, bg, on_hold
from .test_gate_headless import LOGIN, PID, SESSION, STARTED, app_check_for, headless, interactive, login, same
from .tick_cases import gate

HOUR = dt.timedelta(hours=1)


def waits(*items: int) -> Finding:
    """watch_state.py's NEEDS_DECISION row (S-005-9)"""
    return Finding("NEEDS_DECISION", REPO, " ".join(f"#{n}" for n in items), False)


@pytest.fixture
def checkout(tmp_path: Path) -> Git:
    root = tmp_path / "demo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    repo = Git(root)
    repo.run("remote", "add", "origin", "https://github.com/romamo/demo.git")
    return repo


def tick(
    git: Git,
    agents: AgentsConfig,
    rows: list[Finding],
    now: dt.datetime = NOW,
    dry_run: bool = False,
    claude: FakeClaude | None = None,
    hold: Callable[[], Hold] = Hold,
    app: AppCheck | None = None,
) -> Decision:
    decision, *_ = gate(
        git,
        REPO,
        lambda: agents,
        claude or FakeClaude(),
        lambda read: list(rows),
        now,
        hold,
        NO_PRUNE,
        dry_run=dry_run,
        login=login,
        started=same(STARTED),
        app=app,
        new_session=lambda: SESSION,
    )
    return decision


def record_of(git: Git) -> dict[str, object]:
    data: dict[str, object] = json.loads((state_dir(git) / DECISIONS).read_text(encoding="utf-8"))
    return data


def quiet() -> AgentsConfig:
    return AgentsConfig(prompt="/t", prs=False, retry_hours=24, mode=Mode.HEADLESS)


# S-005-12, as amended by D-161 (#2487): recorded, no notification


def test_s005_12_a_newly_waiting_item_is_recorded_and_prints_no_line(checkout: Git) -> None:
    decision = tick(checkout, quiet(), [waits(7, 3)])
    assert decision.action is Action.QUIET  # a waiting item is no work
    assert record_of(checkout) == {
        "3": {"since": NOW.isoformat(), "notified": None},
        "7": {"since": NOW.isoformat(), "notified": None},
    }
    assert tick_lines(decision, None, (), (), dry_run=False)[1:] == []  # D-161: no notification line


def test_s005_12_a_later_tick_keeps_since_and_counts_the_hours(checkout: Git) -> None:
    tick(checkout, quiet(), [waits(7)])
    later = tick(checkout, quiet(), [waits(7)], now=NOW + 2 * HOUR - dt.timedelta(minutes=1))
    assert [(a.item, a.waited_hours) for a in later.decisions] == [(7, 1)]
    assert record_of(checkout) == {"7": {"since": NOW.isoformat(), "notified": None}}


def test_s005_12_a_new_item_beside_a_recorded_one_gets_its_own_since(checkout: Git) -> None:
    tick(checkout, quiet(), [waits(7)])
    tick(checkout, quiet(), [waits(7, 9)], now=NOW + HOUR)
    assert record_of(checkout) == {
        "7": {"since": NOW.isoformat(), "notified": None},
        "9": {"since": (NOW + HOUR).isoformat(), "notified": None},
    }


def test_s005_12_a_launching_tick_records_too(checkout: Git) -> None:
    decision = tick(checkout, quiet(), [ISSUES, waits(7)])
    assert decision.action is Action.LAUNCH
    assert record_of(checkout) == {"7": {"since": NOW.isoformat(), "notified": None}}


@pytest.mark.parametrize("case", ["held", "waiting", "running"])
def test_s005_12_a_tick_that_reads_no_state_doesnt_touch_the_file(checkout: Git, case: str) -> None:
    path = state_dir(checkout) / DECISIONS
    path.parent.mkdir(parents=True)
    path.write_text("not json", encoding="utf-8")  # never read: it would exit 2
    claude = FakeClaude([bg("b", "waiting", "blocked")] if case == "waiting" else [])
    if case == "running":
        save_launch(state_dir(checkout) / "gate.json", Launch("f", str(SESSION), NOW, Process(PID, STARTED)))
    agents = AgentsConfig(prompt="/t", prs=False, retry_hours=24, mode=Mode.HEADLESS)
    decision = tick(checkout, agents, [waits(7)], claude=claude, hold=on_hold if case == "held" else Hold)
    expected = {"held": Action.HELD, "waiting": Action.WAITING, "running": Action.RUNNING}[case]
    assert decision.action is expected
    assert path.read_text(encoding="utf-8") == "not json"
    assert decision.decisions == () and tick_record(decision, None, (), (), False)["decisions"] == []


def test_s005_12_interactive_mode_doesnt_write_the_file(checkout: Git) -> None:
    decision = tick(checkout, interactive(), [waits(7)])
    assert decision.action is Action.QUIET
    assert decision.decisions == ()
    assert not (state_dir(checkout) / DECISIONS).exists()


# S-005-13


def test_s005_13_an_item_that_no_longer_waits_is_dropped(checkout: Git) -> None:
    tick(checkout, quiet(), [waits(3, 7)])
    tick(checkout, quiet(), [waits(7)], now=NOW + HOUR)
    assert record_of(checkout) == {"7": {"since": NOW.isoformat(), "notified": None}}


def test_s005_13_the_file_goes_once_nothing_waits(checkout: Git) -> None:
    tick(checkout, quiet(), [waits(7)])
    decision = tick(checkout, quiet(), [], now=NOW + HOUR)
    assert not (state_dir(checkout) / DECISIONS).exists()
    assert tick_record(decision, None, (), (), False)["decisions"] == []


def test_2487_a_needs_decision_entry_notified_before_d158_keeps_its_time(checkout: Git) -> None:
    path = state_dir(checkout) / DECISIONS
    path.parent.mkdir(parents=True)
    earlier = {"7": {"since": NOW.isoformat(), "notified": NOW.isoformat()}}
    path.write_text(json.dumps(earlier), encoding="utf-8")  # the file's shape is unchanged
    tick(checkout, quiet(), [waits(7)], now=NOW + HOUR)
    assert record_of(checkout) == earlier


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"7": {"since": "2026-10-04T12:00:00+00:00"}}',
        '{"7": {"since": "2026-10-04T12:00:00", "notified": null}}',
        '{"7": {"since": 1, "notified": null}}',
        '{"7": "waiting"}',
        '{"x7": {"since": "2026-10-04T12:00:00+00:00", "notified": null}}',
        '{"07": {"since": "2026-10-04T12:00:00+00:00", "notified": null}}',
        '{"-7": {"since": "2026-10-04T12:00:00+00:00", "notified": null}}',
    ],
)
def test_s005_13_a_malformed_file_exits_2_naming_its_path(checkout: Git, text: str) -> None:
    path = state_dir(checkout) / DECISIONS
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    claude = FakeClaude()
    with pytest.raises(ReleaseError, match="is malformed") as caught:
        tick(checkout, quiet(), [ISSUES, waits(7)], claude=claude)
    assert str(path) in str(caught.value)
    assert claude.started == []  # the tick launches nothing


def test_s005_13_a_dry_run_writes_nothing_and_prints_no_line(checkout: Git) -> None:
    decision = tick(checkout, quiet(), [waits(7)], dry_run=True)
    assert not (state_dir(checkout) / DECISIONS).exists()
    assert tick_lines(decision, None, (), (), dry_run=True)[1:] == []
    assert [(a.item, a.waited_hours) for a in decision.decisions] == [(7, 0)]


def test_s005_13_a_dry_run_leaves_a_file_with_nothing_waiting(checkout: Git) -> None:
    tick(checkout, quiet(), [waits(7)])
    tick(checkout, quiet(), [], now=NOW + HOUR, dry_run=True)
    assert record_of(checkout) == {"7": {"since": NOW.isoformat(), "notified": None}}


def test_s005_13_a_watch_row_that_lists_anything_but_numbers_exits_2(checkout: Git) -> None:
    row = Finding("NEEDS_DECISION", REPO, "#7 title", False)
    with pytest.raises(ReleaseError, match="NEEDS_DECISION row lists 'title', not #N"):
        tick(checkout, quiet(), [row])


# S-005-14


def test_s005_14_with_app_id_an_item_is_recorded_and_prints_no_line(checkout: Git, tmp_path: Path) -> None:
    decision = tick(checkout, headless(APP_ID), [waits(7)], app=app_check_for(tmp_path))
    assert decision.action is Action.QUIET
    assert [(a.item, a.waited_hours) for a in decision.decisions] == [(7, 0)]
    assert tick_lines(decision, None, (), (), dry_run=False) == ["QUIET: nothing needs an agent; read tiers 1-7"]


@pytest.mark.parametrize("dry_run", [False, True])
def test_s005_14_a_headless_launch_without_app_id_warns_github_wont_notify(checkout: Git, dry_run: bool) -> None:
    decision = tick(checkout, quiet(), [ISSUES], dry_run=dry_run)
    assert decision.action is Action.LAUNCH
    lines = tick_lines(decision, None, (), (), dry_run=dry_run)
    assert lines[1] == f"  no app_id: needs-decision comments post as {LOGIN}, so GitHub won't notify you"


def test_s005_14_an_interactive_launch_prints_no_such_warning(checkout: Git) -> None:
    decision = tick(checkout, interactive(), [ISSUES])
    assert decision.action is Action.LAUNCH and decision.asks_as is None
    assert not any("no app_id" in line for line in tick_lines(decision, "s1", (), (), dry_run=False))


# S-005-15


def test_s005_15_json_reports_mode_and_each_waiting_item(checkout: Git) -> None:
    tick(checkout, quiet(), [waits(3)])
    later = NOW + 5 * HOUR + dt.timedelta(minutes=59)  # whole hours: 5
    decision = tick(checkout, quiet(), [waits(3, 7)], now=later)
    record = json.loads(json.dumps(tick_record(decision, None, (), (), dry_run=False)))
    assert record["mode"] == "headless"
    assert record["decisions"] == [
        {"item": 3, "since": NOW.isoformat(), "waited_hours": 5},
        {"item": 7, "since": later.isoformat(), "waited_hours": 0},
    ]


def test_s005_15_json_reports_an_empty_list_when_nothing_waits(checkout: Git) -> None:
    decision = tick(checkout, quiet(), [ISSUES])
    record = tick_record(decision, None, (), (), dry_run=False)
    assert (record["mode"], record["decisions"]) == ("headless", [])


def test_s005_15_interactive_json_reports_its_mode(checkout: Git) -> None:
    decision = tick(checkout, interactive(), [waits(7)])
    record = tick_record(decision, None, (), (), dry_run=False)
    assert (record["mode"], record["decisions"]) == ("interactive", [])


def test_s005_15_a_tick_that_reads_no_config_reports_no_mode(checkout: Git) -> None:
    decision = tick(checkout, quiet(), [waits(7)], hold=on_hold)
    assert decision.action is Action.HELD
    assert tick_record(decision, None, (), (), dry_run=False)["mode"] is None


def test_s005_15_the_session_waiting_step_keeps_its_file_and_output(checkout: Git) -> None:
    claude = FakeClaude([bg("b", "waiting", "blocked")])
    decision, _, waiting, _ = gate(
        checkout, REPO, quiet, claude, lambda read: [waits(7)], NOW, Hold, NO_PRUNE, login=login
    )
    assert decision.action is Action.WAITING
    assert [w.session for w in waiting] == ["b"]
    assert (state_dir(checkout) / WAITING).is_file() and not (state_dir(checkout) / DECISIONS).exists()
