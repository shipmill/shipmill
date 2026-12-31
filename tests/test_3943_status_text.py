"""#3943: `shipmill status`'s text says how long each question has waited, what runs now and what landed last,
from the item cache and the gate's records, and puts the `facts` line last; a default run asks GitHub no more"""

import datetime as dt
import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.commands import status
from shipmill.domain.gate.gate_records import InFlight, Landed, Running, TickRecord
from shipmill.domain.gate.launch import Launch, Launches, Process
from shipmill.domain.gate.watch_row import AGENT_SESSION, GATE_HOLDER, WatchRow, made
from shipmill.forge import item_facts
from shipmill.host.processes import start_time
from shipmill.store.cache import Cache, NoReads
from shipmill.store.gate_records import TICK, save_tick
from shipmill.store.kept_report import save_report
from shipmill.store.launches import RECORD, save_launches

from .test_3843_status_from_kept import GATED, OFF_HOST, REPORT_READ, no_live
from .test_s158_triage_facts import QUESTION, T0, issue, said
from .test_s169_status import URL, Reads, checkout, host, shipmill

LATER = T0 + dt.timedelta(hours=21)  # the question was asked at T0
SESSION = "abcdef1234567890"


def tick_line(at: dt.datetime, flight: InFlight | None) -> str:
    """One ticks.jsonl line as a QUIET tick writes it (S-113-1)"""
    record = TickRecord(at, "QUIET", "nothing", None, None, in_flight=flight).record()
    return json.dumps(record | {"ended": at.isoformat()}) + "\n"


def gate_records(state: Path) -> None:
    """A gate whose last tick waits on its running session, an earlier QUIET tick that saw #770 land, and the
    item cache's facts of #5, whose question shipmill asked at T0"""
    running = Running(SESSION, "#42", 12, 3)
    save_tick(state / TICK, TickRecord(LATER - dt.timedelta(minutes=5), "RUNNING", "working", None, None, running))
    flight = InFlight(landed=Landed(770, LATER - dt.timedelta(hours=20)))
    (state / "ticks.jsonl").write_text(tick_line(LATER - dt.timedelta(hours=1), flight), encoding="utf-8")
    # asked as the host's person, shipmill's own by its agent marker, since this repo's gate has no App
    question = issue(said(QUESTION, "amy", "OWNER", 0), number=5, labels=("needs-decision",))
    facts = item_facts.issue_facts(question, ("acme", "web"), None)
    cache = Cache(state, NoReads(), lambda: LATER, listed_mounts="")
    try:
        assert cache.write(facts, LATER - dt.timedelta(hours=2))
    finally:
        cache.close()


def gated(root: Path) -> Path:
    state = root / ".git" / "shipmill"
    save_tick(state / TICK, TickRecord(LATER, "QUIET", "nothing", None, None))
    save_report(state, replace(REPORT_READ, at=LATER - dt.timedelta(hours=3)))
    return state


def test_3943_the_text_says_how_long_each_question_waited_what_runs_and_what_landed(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    gate_records(gated(root))
    given, _ = no_live(tmp_path, now=lambda: LATER)
    lines = shipmill(given, "--repo", str(root), "status", "--text").out.splitlines()
    assert f"  needs decision #5 {URL}/issues/5, asked 21 h ago" in lines
    assert f"                 #13 {URL}/pull/13" in lines  # the cache keeps no facts of it: no age
    pulls = "open pull requests #13 #12 #11 #10 #9 and 1 more"
    now = f"  now            session {SESSION[:8]} on #42, 17 min; {pulls}; as of 5 min ago"
    at = lines.index(now)
    assert lines[at - 1].startswith("  pull requests  ")  # after the work lines
    assert lines[at + 1] == f"  last           #770 {URL}/pull/770 landed 20 h ago"
    assert lines[at + 2].startswith("  autonomy       ")  # then the settings, the factory, and the facts
    assert lines[-1].startswith("  facts          goals, plans, stalled chains and the rest 3 h ago; read now: ")


def test_3943_a_default_run_asks_github_no_more_than_without_the_records(tmp_path: Path) -> None:
    """G-15: the ages, the session and the last landed come from this host's files alone"""
    asked_gh = []
    for name, records in (("bare", False), ("recorded", True)):
        root = checkout(tmp_path / name, GATED)
        state = gated(root)
        if records:
            gate_records(state)
        given, reads = no_live(tmp_path, now=lambda: LATER)
        ran = shipmill(given, "--repo", str(root), "status", "--text")
        assert ("asked 21 h ago" in ran.out) is records
        asked_gh.append(reads.gh)
    bare, recorded = asked_gh
    # the default branch's name, which this config doesn't give, and the issues of its pending upgrades
    assert [cmd[1:3] for cmd in recorded] == [cmd[1:3] for cmd in bare] == [["repo", "view"], ["issue", "list"]]


def test_3943_with_nothing_running_and_no_landing_recorded_the_lines_say_so(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    gated(root)
    given, _ = no_live(tmp_path, now=lambda: LATER)
    lines = shipmill(given, "--repo", str(root), "status", "--text").out.splitlines()
    assert (
        "  now            nothing running; open pull requests #13 #12 #11 #10 #9 and 1 more; as of 0 min ago" in lines
    )
    assert "  last           no landed pull request recorded yet" in lines


def test_3943_with_no_gate_here_now_and_last_are_not_recorded_here(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    lines = shipmill(host(tmp_path, Reads(), **OFF_HOST), "--repo", str(root), "status", "--text").out.splitlines()
    assert "  now            not recorded here: no gate of this repo runs on this host" in lines
    assert "  last           not recorded here: no gate of this repo runs on this host" in lines
    assert lines[-1] == "  facts          read live: no gate of this repo keeps a record on this host"


def test_3943_the_last_landed_is_the_newest_record_that_holds_one(tmp_path: Path) -> None:
    landed = InFlight(landed=Landed(9, T0))
    newer = InFlight(landed=Landed(12, LATER))
    journal = tmp_path / "ticks.jsonl"
    journal.write_text(tick_line(T0, landed) + tick_line(LATER, newer) + "not json\n" + tick_line(LATER, None))
    gate = status.Gate(None, False, False, None, None, None, None, None)
    assert status.kept_flight(gate, tmp_path) == newer  # past the line it can't read and the tick with none
    ticked = replace(gate, tick=TickRecord(LATER, "QUIET", "nothing", None, None, in_flight=landed))
    assert status.kept_flight(ticked, tmp_path) == landed  # tick.json's is the newest tick's
    assert status.kept_flight(gate, tmp_path / "none") is None


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file whatever its mode")
def test_3943_a_journal_that_cant_be_read_is_a_note_not_the_reports_end(tmp_path: Path) -> None:
    """D-55: a part of the gate's records that can't be read is said, and the rest of the report still answers"""
    root = checkout(tmp_path / "repo", GATED)
    journal = gated(root) / "ticks.jsonl"
    journal.write_text(tick_line(LATER, InFlight(landed=Landed(9, T0))), encoding="utf-8")
    journal.chmod(0)
    try:
        given, _ = no_live(tmp_path, now=lambda: LATER)
        ran = shipmill(given, "--repo", str(root), "status", "--text")
    finally:
        journal.chmod(0o600)
    assert "  last           no landed pull request recorded yet" in ran.out.splitlines(), ran.out
    assert "the gate's journal wasn't read, so no landed pull request is named" in ran.out


# -- how old the `now` line's record is, and an App's question with no App check ---------------------------


def now_of(found: status.Facts) -> str:
    (line,) = [line for line in status.report(found).lines if line.startswith("  now ")]
    return line.removeprefix("  now").strip()


def test_3943_the_now_line_says_how_old_its_record_is_and_a_stale_gate_runs_nothing() -> None:
    """The clock is the facts' own: a tick 5 minutes old names its session and its age; past the bound the factory's
    gate check calls stale, the gate has not ticked since, so no session is said to run"""
    from .test_status_picture import NOW, facts, gate, job

    running = Running(SESSION, "#42", 12, 3)
    ticked = TickRecord(NOW - dt.timedelta(minutes=5), "RUNNING", "working", None, None, running)
    recent = gate(tick=ticked, job=job(last_run=NOW - dt.timedelta(minutes=5)))
    assert now_of(facts(gate=recent, here=True)) == (
        f"session {SESSION[:8]} on #42, 17 min; no open pull request; as of 5 min ago"
    )
    old = NOW - dt.timedelta(hours=3)
    stale = gate(tick=replace(ticked, at=old), job=job(last_run=old))  # every 15 min, so stale after 30
    shown = now_of(facts(gate=stale, here=True))
    assert shown == "the gate has not ticked for 3 h, so nothing is known to run; no open pull request"
    assert SESSION[:8] not in shown
    off_a_mac = gate(tick=replace(ticked, at=old), launchd=False, job=None)  # no launchd job, so no bound
    assert now_of(facts(gate=off_a_mac, here=True)).endswith("; as of 3 h ago")


def test_3943_an_apps_question_has_its_age_from_the_bot_slug_the_gate_keeps(tmp_path: Path) -> None:
    """The App check failed, so it gave no login: the slug the gate's bot-id cache keeps for [agents] app_id names
    the bot, with no GitHub call"""
    from shipmill.domain.errors import ShipmillError
    from shipmill.domain.gate.app_identity import Identity
    from shipmill.domain.gate.app_tokens import BOT_IDS

    from .test_s158_triage_facts import BOT, asked

    root = checkout(tmp_path / "repo", GATED.replace('prompt = "/t"', 'prompt = "/t"\napp_id = 7'))
    state = gated(root)
    (state / BOT_IDS).write_text(json.dumps({"7": {"slug": BOT.removesuffix("[bot]"), "bot_id": 99}}))
    question = issue(asked(0), number=5, labels=("needs-decision",))
    cache = Cache(state, NoReads(), lambda: LATER, listed_mounts="")
    try:
        assert cache.write(item_facts.issue_facts(question, ("acme", "web"), BOT), LATER)
    finally:
        cache.close()
    key = tmp_path / "home" / ".config" / "shipmill" / "app-7.pem"
    key.parent.mkdir(parents=True)
    key.write_text("key")

    def apps(repo: str, at: Path | None, home: Path) -> tuple[object, object]:
        def check(app_id: int, path: Path) -> Identity:
            raise ShipmillError("GitHub is down")

        def login(app_id: int, path: Path) -> str | None:
            raise AssertionError("no login read on a default run")

        return check, login

    given, reads = no_live(tmp_path, now=lambda: LATER, apps=apps)
    ran = shipmill(given, "--repo", str(root), "status", "--text")
    assert f"  needs decision #5 {URL}/issues/5, asked 21 h ago" in ran.out.splitlines(), ran.out
    assert [cmd[1:3] for cmd in reads.gh] == [["repo", "view"], ["issue", "list"]]


# -- a session the gate's last tick does not name -----------------------------------------------------------


def last_tick(root: Path, action: str) -> Path:
    """A gate whose last tick, 2 minutes ago, did action and names no session, as a launching tick writes it"""
    state = gated(root)
    save_tick(state / TICK, TickRecord(LATER - dt.timedelta(minutes=2), action, "NEW #42 needs an agent", None, None))
    return state


def headless(started: str) -> Launch:
    """A headless launch 2 minutes ago, whose process is this test's own, begun at started"""
    session = "abcdef12-0000-4000-8000-000000000000"
    process = Process(os.getpid(), started)
    return Launch("f" * 16, session, LATER - dt.timedelta(minutes=2), process, item="NEW #42")


def own_start() -> str:
    found = start_time(os.getpid())
    assert found is not None
    return found


def now_line(tmp_path: Path, root: Path, *sessions: WatchRow) -> str:
    given, reads = no_live(tmp_path, now=lambda: LATER)
    reads.sections = {"sessions": sessions}
    ran = shipmill(given, "--repo", str(root), "status", "--text")
    assert [cmd[1:3] for cmd in reads.gh] == [["repo", "view"], ["issue", "list"]]  # G-15: no call more
    (line,) = [line for line in ran.out.splitlines() if line.startswith("  now ")]
    return line.removeprefix("  now").strip()


def gate_session(doing: str, subject: str = "abcdef12") -> WatchRow:
    return made(AGENT_SESSION, subject, f"gate {doing}", who=GATE_HOLDER, doing=doing)


@pytest.mark.parametrize("action", ["LAUNCH", "SESSION_DEAD"])
def test_3943_a_headless_session_the_last_tick_launched_runs_now(tmp_path: Path, action: str) -> None:
    root = checkout(tmp_path / "repo", GATED)
    save_launches(last_tick(root, action) / RECORD, Launches(headless(own_start())))
    # `claude agents` lists the same session by its pid: named once
    shown = now_line(tmp_path, root, gate_session("busy", str(os.getpid())))
    assert shown.startswith("session abcdef12 on NEW #42, 2 min; open pull requests ")
    assert shown.endswith("; as of 2 min ago")


def test_3943_a_launched_session_whose_process_ended_does_not_run(tmp_path: Path) -> None:
    """The pid is another process's now, so its start time differs (D-17)"""
    root = checkout(tmp_path / "repo", GATED)
    ended = headless("Thu Jan  1 00:00:00 2015 UTC")
    save_launches(last_tick(root, "SESSION_DEAD") / RECORD, Launches(ended))
    assert now_line(tmp_path, root).startswith("nothing running; ")


@pytest.mark.parametrize(("action", "doing"), [("LAUNCH", "busy/working"), ("WAITING", "idle/blocked")])
def test_3943_an_interactive_session_runs_now_by_the_hosts_session_list(
    tmp_path: Path, action: str, doing: str
) -> None:
    root = checkout(tmp_path / "repo", GATED)
    launched = Launch("f" * 16, "abcdef12", LATER - dt.timedelta(minutes=2), item="NEW #42")
    save_launches(last_tick(root, action) / RECORD, Launches(launched))
    shown = now_line(tmp_path, root, gate_session(doing))
    assert shown.startswith("session abcdef12 on NEW #42, 2 min; open pull requests ")


def test_3943_a_finished_or_idle_session_does_not_run(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    last_tick(root, "QUIET")
    found = (gate_session("idle/done"), gate_session("failed", "12345678"), gate_session("idle", "87654321"))
    assert now_line(tmp_path, root, *found).startswith("nothing running; ")
