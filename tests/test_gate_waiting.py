"""Spec 003: the gate records how long a session waits on you and stops it at
max_wait_minutes; D-161 (#2487) removed its desktop notification"""

import datetime as dt
import json
import re
import subprocess
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from shipmill.agents import AgentsConfig
from shipmill.autonomy import Hold
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.item_identity import fingerprint
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.session_waits import Waiting
from shipmill.errors import ReleaseError
from shipmill.host.git import Git, state_dir
from shipmill.store.launches import RECORD, save_launch
from shipmill.store.session_waits import WAITING

from .old_tick import Decision, tick_lines, tick_record
from .test_gate import ISSUES, NO_PRUNE, NOW, FakeClaude, bg, host, on_hold
from .tick_cases import gate

HOUR = dt.timedelta(hours=1)
REPO = "romamo/demo"
NOTIFIED = re.compile(r"notif(y|ied)\b")  # a line about a notification the gate no longer sends


@pytest.fixture
def checkout(tmp_path: Path) -> Git:
    root = tmp_path / "demo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    git = Git(root)
    git.run("remote", "add", "origin", f"https://github.com/{REPO}.git")
    return git


def cfg() -> AgentsConfig:
    """Never stops, so a test of the record can wait for hours"""
    return AgentsConfig(prompt="/t", prs=False, retry_hours=24, max_wait_minutes=0)


def tick(
    git: Git,
    sessions: Sequence[Session],
    now: dt.datetime = NOW,
    config: AgentsConfig | None = None,
    dry_run: bool = False,
) -> tuple[Decision, tuple[Waiting, ...]]:
    claude = FakeClaude(list(sessions))
    agents = config or cfg()
    decision, launched, waiting, _ = gate(
        git, REPO, lambda: agents, claude, lambda _: [], now, Hold, NO_PRUNE, dry_run=dry_run
    )
    assert (launched, claude.launched, claude.stopped) == (None, [], [])
    return decision, waiting


def record(git: Git) -> dict[str, dict[str, str | None]]:
    data: dict[str, dict[str, str | None]] = json.loads((state_dir(git) / WAITING).read_text(encoding="utf-8"))
    return data


def write_record(git: Git, text: str) -> Path:
    path = state_dir(git) / WAITING
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_s003_3_a_tick_with_no_blocked_session_reads_nothing_and_drops_the_record(checkout: Git) -> None:
    write_record(checkout, json.dumps({"old": {"since": NOW.isoformat(), "notified": None}}))

    def unread() -> AgentsConfig:
        raise AssertionError("the config should not be read")

    claude = FakeClaude([bg("a", "busy", "working"), bg("c", "idle", "done")])
    decision, launched, waiting, _ = gate(checkout, REPO, unread, claude, lambda _: [], NOW, Hold, NO_PRUNE)
    assert (decision.action, launched, waiting, claude.stopped) == (Action.RUNNING, None, (), [])
    assert not (state_dir(checkout) / WAITING).exists()

    reads = []

    def counted() -> AgentsConfig:
        reads.append(1)
        return cfg()

    claude = FakeClaude([bg("c", "idle", "done")])
    decision, _, waiting, _ = gate(
        checkout, REPO, counted, claude, lambda _: [ISSUES], NOW, Hold, NO_PRUNE, dry_run=True, login=host
    )
    assert (decision.action, waiting, len(reads)) == (Action.LAUNCH, (), 1)


def test_s003_4_2487_the_first_blocked_tick_records_the_wait_and_sends_no_notification(checkout: Git) -> None:
    decision, waiting = tick(checkout, [bg("b", "idle", "blocked")])
    assert decision.action is Action.WAITING
    assert record(checkout) == {"b": {"since": NOW.isoformat(), "notified": None}}
    lines = tick_lines(decision, None, waiting, (), dry_run=False)
    assert lines[1:] == ["  b waiting 0m"]
    assert not [line for line in lines if NOTIFIED.search(line)]


def test_s003_5_2487_a_wait_keeps_its_since_and_a_null_notified_however_long_it_waits(checkout: Git) -> None:
    blocked = [bg("b", "idle", "blocked")]
    for hours in (0, 5, 30):
        _, waiting = tick(checkout, blocked, NOW + hours * HOUR)
        assert [w.line(False) for w in waiting] == [f"b waiting {hours}h" if hours else "b waiting 0m"]
    assert record(checkout) == {"b": {"since": NOW.isoformat(), "notified": None}}


def test_2487_an_entry_a_gate_notified_before_d158_keeps_its_time(checkout: Git) -> None:
    """The file's shape is unchanged, so a record an older gate wrote reads as it was"""
    earlier = (NOW - HOUR).isoformat()
    write_record(checkout, json.dumps({"b": {"since": earlier, "notified": earlier}}))
    _, waiting = tick(checkout, [bg("b", "idle", "blocked")])
    assert record(checkout) == {"b": {"since": earlier, "notified": earlier}}
    assert [w.line(False) for w in waiting] == ["b waiting 1h"]


def test_s003_7_2487_notify_and_remind_hours_set_change_nothing(checkout: Git) -> None:
    """D-161: the deprecated keys load and are read by nothing"""
    agents = AgentsConfig(prompt="/t", prs=False, retry_hours=24, notify=True, remind_hours=1, max_wait_minutes=0)
    blocked = [bg("b", "idle", "blocked")]
    tick(checkout, blocked, config=agents)
    _, waiting = tick(checkout, blocked, NOW + 2 * HOUR, agents)
    assert record(checkout) == {"b": {"since": NOW.isoformat(), "notified": None}}
    assert [w.line(False) for w in waiting] == ["b waiting 2h"]


def test_s003_9_an_entry_is_dropped_once_its_session_is_no_longer_blocked(checkout: Git) -> None:
    tick(checkout, [bg("a", "idle", "blocked"), bg("b", "idle", "blocked")])
    later = NOW + HOUR
    tick(checkout, [bg("a", "idle", "blocked"), bg("b", "busy", "working")], later)
    assert set(record(checkout)) == {"a"}

    again = NOW + 2 * HOUR
    _, waiting = tick(checkout, [bg("a", "idle", "blocked"), bg("b", "idle", "blocked")], again)
    assert record(checkout)["b"] == {"since": again.isoformat(), "notified": None}
    assert [w.line(False) for w in waiting] == ["a waiting 2h", "b waiting 0m"]

    tick(checkout, [bg("a", "idle", "done")], again)
    assert not (state_dir(checkout) / WAITING).exists()


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"b": {"since": "2026-10-05T19:00:00+00:00"}}',
        '{"b": {"since": "2026-10-05T19:00:00+00:00", "notified": null, "extra": 1}}',
        '{"b": {"since": "yesterday", "notified": null}}',
        '{"b": {"since": "2026-10-05T19:00:00", "notified": null}}',
        '{"b": {"since": "2026-10-05T19:00:00+00:00", "notified": 5}}',
        '{"b": "2026-10-05T19:00:00+00:00"}',
    ],
)
def test_s003_9_a_malformed_record_fails_naming_its_path(checkout: Git, text: str) -> None:
    path = write_record(checkout, text)
    with pytest.raises(ReleaseError, match=f"{path} is malformed .*delete it"):
        tick(checkout, [bg("b", "idle", "blocked")])


def test_s003_14_a_dry_run_writes_no_record(checkout: Git) -> None:
    decision, waiting = tick(checkout, [bg("b", "idle", "blocked")], dry_run=True)
    assert decision.action is Action.WAITING
    assert not (state_dir(checkout) / WAITING).exists()
    lines = tick_lines(decision, None, waiting, (), dry_run=True)
    assert lines[1:] == ["  b waiting 0m"]
    assert tick_record(decision, None, waiting, (), dry_run=True)["waiting"] == [
        {
            "session": "b",
            "name": "shipmill romamo/demo b",
            "since": NOW.isoformat(),
            "waited_minutes": 0,
            "stopped": False,
        }
    ]

    path = write_record(checkout, json.dumps({"b": {"since": NOW.isoformat(), "notified": None}}))
    before = path.read_text(encoding="utf-8")
    tick(checkout, [], dry_run=True)
    tick(checkout, [bg("b", "idle", "blocked")], NOW + HOUR, dry_run=True)
    assert path.read_text(encoding="utf-8") == before


def test_s003_15_json_lists_each_blocked_session(checkout: Git) -> None:
    tick(checkout, [bg("a", "idle", "blocked")])
    sessions = [bg("a", "idle", "blocked"), bg("b", "idle", "blocked"), bg("c", "busy", "working")]
    later = NOW + 2 * HOUR + 59 * dt.timedelta(minutes=1)
    decision, waiting = tick(checkout, sessions, later)
    data = json.loads(json.dumps(tick_record(decision, None, waiting, (), dry_run=False)))
    assert data["action"] == "WAITING"
    assert data["waiting"] == [
        {
            "session": "a",
            "name": "shipmill romamo/demo a",
            "since": NOW.isoformat(),
            "waited_minutes": 2 * 60 + 59,
            "stopped": False,
        },
        {
            "session": "b",
            "name": "shipmill romamo/demo b",
            "since": later.isoformat(),
            "waited_minutes": 0,
            "stopped": False,
        },
    ]
    quiet, _ = tick(checkout, [])
    assert tick_record(quiet, None, (), (), dry_run=False)["waiting"] == []


def test_a_held_tick_still_records_the_wait(checkout: Git) -> None:
    """D-15: a hold stops the gate starting sessions, not the waiting step"""
    claude = FakeClaude([bg("b", "idle", "blocked")])
    decision, _, waiting, _ = gate(checkout, REPO, cfg, claude, lambda _: [ISSUES], NOW, on_hold, NO_PRUNE)
    assert decision.action is Action.HELD
    assert record(checkout) == {"b": {"since": NOW.isoformat(), "notified": None}}
    assert tick_lines(decision, None, waiting, (), dry_run=False)[1] == "  b waiting 0m"


def limited(max_wait_minutes: int) -> AgentsConfig:
    return AgentsConfig(prompt="/t", prs=False, retry_hours=24, max_wait_minutes=max_wait_minutes)


def waited(git: Git, **hours: int) -> None:
    """Record each named session as blocked since that many hours before NOW"""
    entries = {}
    for session, h in hours.items():
        since = (NOW - h * HOUR).isoformat()
        entries[session] = {"since": since, "notified": None}
    write_record(git, json.dumps(entries))


@dataclass
class StuckClaude(FakeClaude):
    """`claude stop` fails, as ClaudeCli raises it"""

    def stop(self, session: str) -> None:
        raise ReleaseError(f"claude stop {session} failed: no such session")


def test_s003_10_a_session_past_max_wait_minutes_is_stopped_and_the_tick_goes_on(checkout: Git) -> None:
    waited(checkout, b=5)
    claude = FakeClaude([bg("b", "idle", "blocked"), bg("d", "idle", "done")])
    agents = limited(5 * 60)
    # gate() takes no GitHub writer: its only GitHub call is the hold read
    decision, launched, waiting, _ = gate(
        checkout, REPO, lambda: agents, claude, lambda _: [ISSUES], NOW, Hold, NO_PRUNE, login=host
    )
    assert claude.stopped == ["b", "d"]  # b by the limit, then d as a finished session before the launch
    assert (decision.action, launched) == (Action.LAUNCH, "s1")
    assert record(checkout) == {}
    lines = tick_lines(decision, launched, waiting, (), dry_run=False)
    assert lines[1] == "  stopped b after 5h waiting: shipmill romamo/demo b"
    assert not [line for line in lines if NOTIFIED.search(line)]
    assert tick_record(decision, launched, waiting, (), dry_run=False)["waiting"] == [
        {
            "session": "b",
            "name": "shipmill romamo/demo b",
            "since": (NOW - 5 * HOUR).isoformat(),
            "waited_minutes": 5 * 60,
            "stopped": True,
        }
    ]


def test_s003_17_by_default_a_session_is_stopped_after_15_minutes(checkout: Git) -> None:
    agents = AgentsConfig(prompt="/t", prs=False, retry_hours=24)
    blocked = [bg("b", "idle", "blocked")]
    for minutes in (0, 14):
        claude = FakeClaude(list(blocked))
        later = NOW + dt.timedelta(minutes=minutes)
        decision, _, waiting, _ = gate(checkout, REPO, lambda: agents, claude, lambda _: [], later, Hold, NO_PRUNE)
        assert (decision.action, claude.stopped, waiting[0].stopped) == (Action.WAITING, [], False)
    assert tick_lines(decision, None, waiting, (), dry_run=False)[1] == "  b waiting 14m"
    claude = FakeClaude(list(blocked))
    later = NOW + dt.timedelta(minutes=15)
    decision, _, waiting, _ = gate(checkout, REPO, lambda: agents, claude, lambda _: [], later, Hold, NO_PRUNE)
    assert claude.stopped == ["b"] and waiting[0].stopped
    assert tick_lines(decision, None, waiting, (), dry_run=False)[1:] == [
        "  stopped b after 15m waiting: shipmill romamo/demo b"
    ]


def test_s003_10_after_a_stop_unchanged_findings_still_wait_for_retry_hours(checkout: Git) -> None:
    waited(checkout, b=6)
    save_launch(state_dir(checkout) / RECORD, Launch(fingerprint([ISSUES]), "b", NOW - 6 * HOUR))
    claude = FakeClaude([bg("b", "idle", "blocked")])
    agents = limited(5 * 60)
    decision, launched, waiting, _ = gate(
        checkout, REPO, lambda: agents, claude, lambda _: [ISSUES], NOW, Hold, NO_PRUNE, login=host
    )
    assert (decision.action, launched, claude.stopped, claude.launched) == (Action.UNCHANGED, None, ["b"], [])
    assert waiting[0].stopped


def test_s003_10_another_blocked_session_still_holds_the_repo(checkout: Git) -> None:
    waited(checkout, b=5, c=1)
    claude = FakeClaude([bg("b", "idle", "blocked"), bg("c", "idle", "blocked")])
    agents = limited(5 * 60)
    decision, launched, waiting, _ = gate(
        checkout, REPO, lambda: agents, claude, lambda _: [ISSUES], NOW, Hold, NO_PRUNE
    )
    assert (decision.action, launched, claude.stopped) == (Action.WAITING, None, ["b"])
    assert "claude attach c" in decision.reason
    assert set(record(checkout)) == {"c"}
    assert [w.line(False) for w in waiting] == ["stopped b after 5h waiting: shipmill romamo/demo b", "c waiting 1h"]


def test_s003_11_max_wait_minutes_0_never_stops(checkout: Git) -> None:
    waited(checkout, b=10_000)
    decision, waiting = tick(checkout, [bg("b", "idle", "blocked")], config=limited(0))
    assert decision.action is Action.WAITING
    assert (waiting[0].stopped, waiting[0].waited_minutes) == (False, 10_000 * 60)
    assert set(record(checkout)) == {"b"}


def test_s003_12_a_held_tick_still_stops_and_no_longer_names_the_stopped_session(checkout: Git) -> None:
    waited(checkout, b=5)
    claude = FakeClaude([bg("b", "idle", "blocked"), bg("c", "idle", "blocked")])
    agents = limited(5 * 60)
    decision, launched, waiting, _ = gate(
        checkout, REPO, lambda: agents, claude, lambda _: [ISSUES], NOW, on_hold, NO_PRUNE
    )
    assert (decision.action, launched, claude.stopped, claude.launched) == (Action.HELD, None, ["b"], [])
    assert "claude stop c" in decision.reason and "claude stop b" not in decision.reason
    assert [w.stopped for w in waiting] == [True, False]
    assert set(record(checkout)) == {"c"}


def test_s003_13_a_failed_stop_raises_launches_nothing_and_keeps_the_entry(checkout: Git) -> None:
    waited(checkout, a=1, b=5)
    before = record(checkout)
    claude = StuckClaude([bg("a", "idle", "blocked"), bg("b", "idle", "blocked")])
    agents = limited(9 * 60)
    later = NOW + 4 * HOUR
    with pytest.raises(ReleaseError, match="claude stop b failed"):  # cli.run() exits 2 on a ReleaseError
        gate(checkout, REPO, lambda: agents, claude, lambda _: [ISSUES], later, Hold, NO_PRUNE)
    assert claude.launched == []
    assert record(checkout) == before


def test_s003_14_a_dry_run_would_stop_and_stops_nothing(checkout: Git) -> None:
    waited(checkout, b=5)
    path = state_dir(checkout) / WAITING
    before = path.read_text(encoding="utf-8")
    claude = FakeClaude([bg("b", "idle", "blocked")])
    agents = limited(5 * 60)
    decision, launched, waiting, _ = gate(
        checkout, REPO, lambda: agents, claude, lambda _: [ISSUES], NOW, Hold, NO_PRUNE, dry_run=True, login=host
    )
    assert (decision.action, launched, claude.stopped, claude.launched) == (Action.LAUNCH, None, [], [])
    assert path.read_text(encoding="utf-8") == before
    lines = tick_lines(decision, None, waiting, (), dry_run=True)
    assert lines[1] == "  would stop b after 5h waiting: shipmill romamo/demo b"
    assert waiting[0].stopped


def agents_block(doc: str) -> dict[str, object]:
    block = doc.split("[agents]\n", 1)[1].split("```", 1)[0]
    keys: dict[str, object] = tomllib.loads(f"[agents]\n{block}")["agents"]
    return keys


def test_s003_16_the_docs_document_the_wait_key_and_the_record() -> None:
    root = Path(__file__).resolve().parents[1]
    skill = (root / "skills" / "shipmill-setup" / "SKILL.md").read_text(encoding="utf-8")
    gate_section = skill.split("\n## The gate\n", 1)[1].split("\n## ", 1)[0]
    modes = (root / "docs" / "design" / "agent-modes.md").read_text(encoding="utf-8")
    install = (root / "docs" / "install.md").read_text(encoding="utf-8")
    for doc in (gate_section, modes, install):
        keys = agents_block(doc)
        assert keys["max_wait_minutes"] == 15
        assert "notify" not in keys and "remind_hours" not in keys  # D-161
    hand_over = gate_section.split("**Hand over.**", 1)[1]
    assert "max_wait_minutes" in hand_over and "remind_hours" not in hand_over
    assert "waiting.json" in modes
    for shown in ("no question", "no time it blocked", "no issue"):
        assert shown in modes
    watch = (root / "skills" / "github-ship-watch" / "SKILL.md").read_text(encoding="utf-8")
    gate_py = (root / "src" / "shipmill" / "reconcile" / "tick.py").read_text(encoding="utf-8")
    for text in (skill, modes, watch, gate_py):
        cited = set(re.findall(r"\bD-\d+\b", text))
        assert "D-11" not in cited and "D-13" not in cited and "D-15" in cited


def test_2487_setup_writes_none_of_the_three_wait_keys_into_a_headless_section() -> None:
    """The setup skill's [agents] block marks max_wait_minutes interactive only, and its
    instructions leave all three keys out of a headless section"""
    root = Path(__file__).resolve().parents[1]
    skill = (root / "skills" / "shipmill-setup" / "SKILL.md").read_text(encoding="utf-8")
    gate_section = skill.split("\n## The gate\n", 1)[1].split("\n## ", 1)[0]
    block = gate_section.split("[agents]\n", 1)[1].split("```", 1)[0]
    wait_line = next(line for line in block.splitlines() if line.strip().startswith("max_wait_minutes"))
    assert "interactive only" in wait_line
    prose = " ".join(gate_section.split())
    assert "A headless section writes none of `max_wait_minutes`, `notify`, and `remind_hours`" in prose, (
        "setup must say a headless [agents] section gets none of the three keys"
    )
