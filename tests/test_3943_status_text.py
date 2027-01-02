"""#3943: `shipmill status` says since when each question has waited, what runs now and what landed last, from the item
cache and the gate's records, and how old its oldest fact is; a default run asks GitHub no more"""

import datetime as dt
import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill import cli_command
from shipmill.commands import status
from shipmill.domain.gate.gate_records import InFlight, Landed, Running, TickRecord
from shipmill.domain.gate.launch import Launch, Launches, Process
from shipmill.domain.gate.status_report import LiveRun, RunKind
from shipmill.domain.gate.watch_row import AGENT_SESSION, GATE_HOLDER, WatchRow, made
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts
from shipmill.host.processes import start_time
from shipmill.ops.status_report import report
from shipmill.store.cache import Cache, NoReads
from shipmill.store.gate_records import TICK, save_tick
from shipmill.store.kept_report import save_report
from shipmill.store.launches import RECORD, save_launches

from .status_said import problems
from .test_3843_status_from_kept import GATED, OFF_HOST, REPORT_READ, no_live
from .test_s158_triage_facts import QUESTION, T0, issue, said
from .test_s169_status import NOW, REPO, URL, Reads, checkout, host, shipmill
from .test_status_picture import NOW as PICTURE_NOW
from .test_status_picture import facts, gate, job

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


def test_3943_the_text_says_since_when_each_question_waits_what_runs_and_what_landed(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    gate_records(gated(root))
    given, _ = no_live(tmp_path, now=lambda: LATER)
    lines = shipmill(given, "--repo", str(root), "status", "--text").out.splitlines()
    assert f"    answer: {URL}/issues/5 (waiting since {T0:%Y-%m-%d})" in lines
    assert f"    answer: {URL}/pull/13" in lines  # the cache keeps no facts of it: no date
    at = lines.index(f"  running: 1 (workflow runs not read; {cli_command()} status {REPO} --fresh reads them)")
    began = LATER - dt.timedelta(minutes=5 + 12)  # 12 minutes at the tick, 5 minutes ago
    assert lines[at + 1] == f"    gate session {SESSION[:8]}, since {began:%Y-%m-%d %H:%M}Z: {URL}/issues/42"
    landed = LATER - dt.timedelta(hours=20)
    seen = LATER - dt.timedelta(hours=1)  # #4028: the record it comes from
    assert f"  last landed: {URL}/pull/770 {landed:%Y-%m-%d %H:%M}Z, as recorded {seen:%Y-%m-%d %H:%M}Z" in lines
    assert lines[-1] == f"  oldest fact: {LATER - dt.timedelta(hours=3):%Y-%m-%d %H:%M}Z"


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
        assert (f"(waiting since {T0:%Y-%m-%d})" in ran.out) is records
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
        f"  running: no gate session (workflow runs not read; {cli_command()} status {REPO} --fresh reads them)"
        in lines
        and "  last landed: not recorded here" in lines
    )


def test_3943_with_no_gate_here_a_record_it_left_says_nothing_of_now_or_last(tmp_path: Path) -> None:
    """The records of a gate that is gone stay on disk: without its last tick no gate runs here, so none is read"""
    root = checkout(tmp_path / "repo", GATED)
    state = gated(root)
    gate_records(state)
    (state / TICK).unlink()
    ran = shipmill(host(tmp_path, Reads(), **OFF_HOST), "--repo", str(root), "status", "--text")
    lines = ran.out.splitlines()
    assert "  running: nothing" in lines and "  last landed: not recorded here" in lines
    assert lines[-1] == f"  oldest fact: {NOW:%Y-%m-%d %H:%M}Z"  # read live


def test_3943_the_last_landed_is_the_newest_record_that_holds_one(tmp_path: Path) -> None:
    landed = InFlight(landed=Landed(9, T0))
    newer = InFlight(landed=Landed(12, LATER))
    journal = tmp_path / "ticks.jsonl"
    journal.write_text(tick_line(T0, landed) + tick_line(LATER, newer) + "not json\n" + tick_line(LATER, None))
    gate = status.Gate(None, False, False, None, None, None, None, None)
    assert status.kept_flight(gate, tmp_path) == (newer, LATER)  # past the line it can't read and the tick with none
    ticked = replace(gate, tick=TickRecord(LATER, "QUIET", "nothing", None, None, in_flight=landed))
    assert status.kept_flight(ticked, tmp_path) == (landed, LATER)  # tick.json's is the newest tick's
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
        answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    finally:
        journal.chmod(0o600)
    assert answer["last_landed"] is None and answer["waits_on_you"]["total"] > 0
    said = "the gate's journal wasn't read, so no landed pull request is named"
    assert any(n["what"].startswith(said) for n in answer["machinery"]["notices"])


# -- how old the last tick is, and an App's question with no App check --------------------------------------


def test_3943_a_session_runs_since_its_ticks_record_says_and_a_stale_gate_runs_nothing() -> None:
    """The clock is the facts' own: a tick 5 minutes old names its session and since when; past the bound the
    factory's gate check calls stale, the gate has not ticked since, so no session is said to run"""
    running = Running(SESSION, "#42", 12, 3)
    ticked = TickRecord(PICTURE_NOW - dt.timedelta(minutes=5), "RUNNING", "working", None, None, running)
    recent = gate(tick=ticked, job=job(last_run=PICTURE_NOW - dt.timedelta(minutes=5)))
    began = PICTURE_NOW - dt.timedelta(minutes=17)
    session = LiveRun(RunKind.SESSION, f"gate session {SESSION[:8]}", (ItemRef(REPO, 42),), began)
    assert report(facts(gate=recent, here=True)).running == (session,)
    old = PICTURE_NOW - dt.timedelta(hours=3)
    stale = gate(tick=replace(ticked, at=old), job=job(last_run=old))  # every 15 min, so stale after 30
    found = report(facts(gate=stale, here=True))
    assert found.running == () and "the gate last ran 3 h ago, every 15 min" in problems(found)
    off_a_mac = gate(tick=replace(ticked, at=old), launchd=False, job=None)  # no launchd job, so no bound
    (still,) = report(facts(gate=off_a_mac, here=True)).running
    assert still.since == old - dt.timedelta(minutes=12)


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
    answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    assert {s["ref"]: s["since"] for s in answer["waits_on_you"]["items"]}[f"{REPO}#5"] == T0.isoformat()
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


def running_now(tmp_path: Path, root: Path, *sessions: WatchRow) -> list[dict[str, object]]:
    given, reads = no_live(tmp_path, now=lambda: LATER)
    reads.sections = {"sessions": sessions}
    answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    assert [cmd[1:3] for cmd in reads.gh] == [["repo", "view"], ["issue", "list"]]  # G-15: no call more
    found: list[dict[str, object]] = answer["running"]
    return found


LAUNCHED = {  # the session of a launch 2 minutes ago, handed NEW #42
    "what": "session",
    "title": "gate session abcdef12",
    "refs": [f"{REPO}#42"],
    "since": (LATER - dt.timedelta(minutes=2)).isoformat(),
    "url": None,
}


def gate_session(doing: str, subject: str = "abcdef12") -> WatchRow:
    return made(AGENT_SESSION, subject, f"gate {doing}", who=GATE_HOLDER, doing=doing)


@pytest.mark.parametrize("action", ["LAUNCH", "SESSION_DEAD"])
def test_3943_a_headless_session_the_last_tick_launched_runs_now(tmp_path: Path, action: str) -> None:
    root = checkout(tmp_path / "repo", GATED)
    save_launches(last_tick(root, action) / RECORD, Launches(headless(own_start())))
    # `claude agents` lists the same session by its pid: named once
    assert running_now(tmp_path, root, gate_session("busy", str(os.getpid()))) == [LAUNCHED]


def test_3943_a_launched_session_whose_process_ended_does_not_run(tmp_path: Path) -> None:
    """The pid is another process's now, so its start time differs (D-17)"""
    root = checkout(tmp_path / "repo", GATED)
    ended = headless("Thu Jan  1 00:00:00 2015 UTC")
    save_launches(last_tick(root, "SESSION_DEAD") / RECORD, Launches(ended))
    assert running_now(tmp_path, root) == []


@pytest.mark.parametrize(("action", "doing"), [("LAUNCH", "busy/working"), ("WAITING", "idle/blocked")])
def test_3943_an_interactive_session_runs_now_by_the_hosts_session_list(
    tmp_path: Path, action: str, doing: str
) -> None:
    root = checkout(tmp_path / "repo", GATED)
    launched = Launch("f" * 16, "abcdef12", LATER - dt.timedelta(minutes=2), item="NEW #42")
    save_launches(last_tick(root, action) / RECORD, Launches(launched))
    assert running_now(tmp_path, root, gate_session(doing)) == [LAUNCHED]


def test_3943_a_finished_or_idle_session_does_not_run(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    last_tick(root, "QUIET")
    found = (gate_session("idle/done"), gate_session("failed", "12345678"), gate_session("idle", "87654321"))
    assert running_now(tmp_path, root, *found) == []
