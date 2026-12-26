"""Spec 100 (S-100-12 to S-100-16): a key gate's sessions that end on a refused key or on the
API's credit, the pause they write for the key file's credential, and what the tick, `shipmill
status`, and watch_state.py say of it. The key is a sentinel, and every output is scanned for any
8 characters of it past its first 13"""

import datetime as dt
import hashlib
import json
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.agents import Mode
from shipmill.domain.gate.credential import Credential, Token, key_rejected_fix
from shipmill.domain.gate.credential import CredentialKind as Kind
from shipmill.domain.gate.credential_pause import LOGIN
from shipmill.domain.gate.credential_pause import CredentialPause as Pause
from shipmill.domain.gate.gate_records import Action, End
from shipmill.host.claude import credential_id
from shipmill.host.git import Git, state_dir
from shipmill.status import Row, Verdict, report
from shipmill.store.credential_pauses import load_pause, pause_path, save_pause
from shipmill.store.gate_records import HANDED
from shipmill.store.launches import RECORD, load_launch
from shipmill.store.session_log import SessionLog

from .old_tick import Decision, tick_lines, tick_record
from .test_gate import checkout
from .test_gate_api_key import KEY, key_file, key_of, leaks
from .test_gate_ends import INIT, SAID, logged
from .test_gate_ends import SESSION as ENDS_SESSION
from .test_gate_headless import headless
from .test_gate_pause import LATER, REFUSED, SESSION, Gate, ended, token_at
from .test_gate_token import Launcher
from .test_gate_token import tick as token_tick
from .test_gate_walk import INCIDENT, NOW, Source, cfg
from .test_gate_walk import tick as walk_tick
from .test_status_picture import facts, gate, job
from .test_watch_gate_idle import host, ws

__all__ = ["checkout", "host", "ws"]  # the fixtures, imported for the tests below

# what Claude Code writes when the API refuses a key whose credit ran out: its result's text
CREDIT = (
    {"type": "system", "subtype": "init"},
    {"type": "result", "subtype": "success", "is_error": True, "result": "Credit balance is too low"},
)
OTHER_KEY = KEY[:-4] + "Wq2e"  # another key, so the file's content, and its credential, changes


def keyed(tmp_path: Path, text: str = KEY + "\n") -> Credential:
    return key_of(key_file(tmp_path, text))


def key_path(found: Credential) -> Path:
    assert found.token is not None
    return found.token.path


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "state" / "shipmill" / "claude"


# -- S-100-12: a refused key's fix names the key file and a Console API key


def test_s100_12_a_dead_key_sessions_fix_in_the_tick_names_the_key_file(checkout: Git, tmp_path: Path) -> None:
    found = keyed(tmp_path)
    source = Source({1: [INCIDENT]}, signature="sig")
    agents = cfg(Mode.HEADLESS)
    assert walk_tick(checkout, source, NOW, agents, credential=lambda: found).action is Action.LAUNCH
    ended(checkout, *REFUSED)
    decision = walk_tick(checkout, source, LATER, agents, credential=lambda: found)  # no pauses folder
    assert decision.action is Action.SESSION_DEAD and decision.dead is not None and decision.dead.auth
    fix = key_rejected_fix(key_path(found))
    lines_ = tick_lines(decision, None, (), (), False)
    record = tick_record(decision, None, (), (), False)
    assert lines_[0].endswith(f"; fix: {fix}") and "create a Console API key" in fix
    shown = "\n".join(lines_) + json.dumps(record)
    assert "claude setup-token" not in shown and "claude auth login" not in shown and leaks(shown) == set()


def test_s100_12_an_auth_pause_on_the_key_reads_the_keys_fix(checkout: Git, folder: Path, tmp_path: Path) -> None:
    found = keyed(tmp_path)
    paused = Gate(checkout, folder, found)
    paused.tick(NOW)
    ended(checkout, *REFUSED)
    decision = paused.tick(LATER)
    assert decision.action is Action.PAUSED
    fix = key_rejected_fix(key_path(found))
    assert decision.reason.endswith(f"no session starts until the key changes; fix: {fix}")
    assert "setup-token" not in decision.reason and "auth login" not in decision.reason


@pytest.mark.parametrize(
    "last",
    [
        "SESSION_DEAD: session s0 ended 3 s after its launch, its log shows an authentication failure;"
        " its log's last line: '401'; starting another for 1 finding(s); fix: {fix}",
        "PAUSED: auth: a refused credential stopped session s0; no session starts until the key changes; fix: {fix}",
        "CLAUDE_AUTH: claude auth status says not logged in; fix: {fix}",
    ],
    ids=["dead", "paused", "preflight"],
)
def test_s100_12_shipmill_status_passes_the_keys_fix_on(last: str) -> None:
    fix = key_rejected_fix(Path("/u/keys/console-key"))
    line = last.format(fix=fix)
    found = report(facts(gate=gate(job=job(last=line))))
    assert found.verdict in (Verdict.WAITS, Verdict.STUCK)
    assert [r.fix for r in found.reasons if r.text == f"the gate: {line}"] == [fix]


def test_s100_12_watch_state_passes_the_keys_fix_on(ws: ModuleType, tmp_path: Path) -> None:
    fix = key_rejected_fix(Path("/u/keys/console-key"))
    line = f"SESSION_DEAD: session s0 ended 3 s after its launch; its log's last line: '401'; fix: {fix}"
    (row,) = ws.dead_rows("dev.shipmill.gate.x", line + "\n", "/u/gate.log")
    assert row.fix == fix
    path = key_file(tmp_path)
    save_pause(tmp_path, ws.credential_name(path, key=True), Pause(End.AUTH, "s0", NOW))
    (row,) = ws.paused_rows(tmp_path, path, 24, NOW, key=True)
    assert row.fix == key_rejected_fix(path) and "setup-token" not in row.fix


# -- S-100-13: the API's credit ends limit, pauses the key, and counts no attempt


def test_s100_13_a_credit_balance_too_low_ends_limit(tmp_path: Path) -> None:
    logged(tmp_path, *CREDIT)
    assert SessionLog.of(tmp_path, ENDS_SESSION).end(stopped=False) is End.LIMIT
    logged(tmp_path, INIT, "API Error: 400 Your credit balance is too low to access the Anthropic API")
    assert SessionLog.of(tmp_path, ENDS_SESSION).end(stopped=False) is End.LIMIT  # Claude Code's stderr
    quoted = {"type": "assistant", "message": {"content": [{"type": "text", "text": "credit balance is too low"}]}}
    logged(tmp_path, INIT, SAID, quoted, {"type": "result", "subtype": "success", "is_error": False})
    assert SessionLog.of(tmp_path, ENDS_SESSION).end(stopped=False) is End.OK  # a message that quotes it is no end


def test_s100_13_a_finished_session_whose_summary_quotes_the_credit_error_ends_ok(tmp_path: Path) -> None:
    """A session that finished (is_error false) and whose summary names the error, say one that
    built this very reading, ran out of no credit: it ends ok, not limit"""
    summary = "Read `credit balance is too low` as a limit end, as spec 100 asks"
    logged(tmp_path, INIT, SAID, {"type": "result", "subtype": "success", "is_error": False, "result": summary})
    assert SessionLog.of(tmp_path, ENDS_SESSION).end(stopped=False) is End.OK


def test_s100_13_a_key_sessions_credit_end_pauses_the_key_and_counts_no_attempt(
    checkout: Git, folder: Path, tmp_path: Path
) -> None:
    found = keyed(tmp_path)
    paused = Gate(checkout, folder, found)

    def unprobed(token: Token | None) -> bool | None:
        raise AssertionError("/usage names no plan window for a key: no probe runs")

    paused.usage = unprobed
    assert paused.tick(NOW).action is Action.LAUNCH
    ended(checkout, *CREDIT)
    decision = paused.tick(LATER)
    assert decision.action is Action.PAUSED and decision.dead is not None and decision.dead.end is End.LIMIT
    pause = load_pause(folder, credential_id(found.token))
    assert pause is not None and (pause.cause, pause.session, pause.resets_at) == (End.LIMIT, SESSION, None)
    lifts = (pause.at + dt.timedelta(hours=paused.agents.retry_hours)).isoformat(timespec="minutes")
    assert decision.reason == (
        f"limit: a usage limit or the API credit stopped session {SESSION}; no session starts until {lifts}"
    )
    # once retry_hours passed, the item is handed again at once: the credit end was no attempt
    again = paused.tick(NOW + dt.timedelta(hours=paused.agents.retry_hours, minutes=5))
    assert again.action is Action.SESSION_DEAD and again.work == (INCIDENT,)
    launched = load_launch(state_dir(checkout) / RECORD)
    assert launched is not None and launched.deaths is None


# -- S-100-14: the key's own pause


def test_s100_14_a_key_gates_pause_is_named_by_the_key_files_hash(checkout: Git, folder: Path, tmp_path: Path) -> None:
    found = keyed(tmp_path)
    named = hashlib.sha256((KEY + "\n").encode()).hexdigest()[:16]
    assert credential_id(found.token) == named
    paused = Gate(checkout, folder, found)
    paused.tick(NOW)
    ended(checkout, *REFUSED)
    paused.tick(LATER)
    assert pause_path(folder, named).is_file() and [p.name for p in folder.iterdir()] == [f"{named}.json"]
    text = pause_path(folder, named).read_text()
    assert leaks(text) == set() and "sk-ant" not in text


def fresh(git: Git) -> None:
    """No launch or hand recorded, so the next tick that isn't paused launches"""
    (state_dir(git) / RECORD).unlink()
    (state_dir(git) / HANDED).unlink()


def test_s100_14_a_login_or_token_pause_never_holds_a_key_gate_and_the_reverse(
    checkout: Git, folder: Path, tmp_path: Path
) -> None:
    token = token_at(tmp_path / "claude-token")
    save_pause(folder, LOGIN, Pause(End.AUTH, "login-session", NOW))
    save_pause(folder, credential_id(token.token), Pause(End.LIMIT, "token-session", NOW, NOW + dt.timedelta(hours=2)))
    found = keyed(tmp_path)
    assert Gate(checkout, folder, found).tick(NOW).action is Action.LAUNCH
    fresh(checkout)
    for name in [p.name for p in folder.iterdir()]:
        (folder / name).unlink()
    save_pause(folder, credential_id(found.token), Pause(End.AUTH, "key-session", NOW))
    assert Gate(checkout, folder, token).tick(LATER, "second").action is Action.LAUNCH
    fresh(checkout)
    assert Gate(checkout, folder).tick(LATER, "third").action is Action.LAUNCH  # nor the login
    fresh(checkout)
    assert Gate(checkout, folder, found).tick(LATER, "fourth").action is Action.PAUSED  # it holds the key gate alone


def test_s100_14_an_auth_pause_on_the_key_lifts_once_the_key_file_changes(
    checkout: Git, folder: Path, tmp_path: Path
) -> None:
    found = keyed(tmp_path)
    paused = Gate(checkout, folder, found)
    paused.tick(NOW)
    ended(checkout, *REFUSED)
    decision = paused.tick(LATER)
    assert decision.action is Action.PAUSED and "until the key changes" in decision.reason
    assert paused.tick(LATER + dt.timedelta(days=30)).action is Action.PAUSED  # no clock lifts it
    paused.credential = keyed(tmp_path, OTHER_KEY + "\n")
    decision = paused.tick(LATER + dt.timedelta(days=30, minutes=10))
    assert decision.action is Action.SESSION_DEAD and decision.work == (INCIDENT,)
    launched = load_launch(state_dir(checkout) / RECORD)
    assert launched is not None and launched.credential == credential_id(paused.credential.token)


def test_s100_14_gate_paused_reads_until_the_key_changes(ws: ModuleType, tmp_path: Path) -> None:
    path = key_file(tmp_path)
    named = ws.credential_name(path, key=True)
    assert named == credential_id(key_of(path).token)
    assert ws.credential_name(tmp_path / "gone", key=True) is None  # a key file has no default: no login
    assert ws.key_file(["shipmill", "--anthropic-api-key", str(path), "gate", "o/r"]) == path
    assert ws.key_file(["shipmill", "gate", "o/r"]) is None
    save_pause(tmp_path, named, Pause(End.AUTH, "s0", NOW))
    (row,) = ws.paused_rows(tmp_path, path, 24, NOW, key=True)
    assert (row.state, row.subject) == ("GATE_PAUSED", "auth")
    assert row.detail == "until the key changes: its key was refused for session s0"
    save_pause(tmp_path, named, Pause(End.LIMIT, "s1", NOW))
    (row,) = ws.paused_rows(tmp_path, path, 24, NOW, key=True)
    assert row.detail == "until 2026-10-28 12:00 UTC: a usage limit or the API credit stopped session s1"
    # a token gate's watch never reads the key's pause, nor a key gate's the login's
    assert ws.paused_rows(tmp_path, tmp_path / "none", 24, NOW) == []
    save_pause(tmp_path, "login", Pause(End.AUTH, "s2", NOW))
    path.write_text(OTHER_KEY + "\n", encoding="utf-8")
    assert ws.paused_rows(tmp_path, path, 24, NOW, key=True) == []


def test_s100_14_status_names_the_keys_pause_as_waiting_on_you() -> None:
    fix = key_rejected_fix(Path("/u/keys/console-key"))
    paused = Row("GATE_PAUSED", "auth", "until the key changes: its key was refused for session s0", False, fix=fix)
    text = "\n".join(report(facts(paused)).lines)
    assert "GATE_PAUSED auth until the key changes" in text and fix in text


# -- S-100-15: no tick writes any part of the key


def test_s100_15_a_sentinel_key_tick_writes_no_part_of_the_key_anywhere(
    checkout: Git, folder: Path, tmp_path: Path
) -> None:
    found = keyed(tmp_path)
    paused = Gate(checkout, folder, found)
    shown: list[str] = []

    def ticked(at: dt.datetime) -> Decision:
        decision = paused.tick(at)
        shown.extend(tick_lines(decision, None, (), (), False))
        shown.append(json.dumps(tick_record(decision, None, (), (), False)))
        return decision

    assert ticked(NOW).action is Action.LAUNCH
    ended(checkout, *REFUSED)
    assert ticked(LATER).action is Action.PAUSED
    paused.credential = keyed(tmp_path, OTHER_KEY + "\n")  # a new key, so the next session can end limit
    ticked(LATER + dt.timedelta(minutes=10))
    ended(checkout, *CREDIT)
    assert ticked(LATER + dt.timedelta(minutes=20)).action is Action.PAUSED
    written = [p for root in (state_dir(checkout), folder) for p in root.rglob("*") if p.is_file()]
    names = {p.name for p in written}
    assert {"gate.json", "handed.json"} <= names and any(p.parent == folder for p in written)
    texts = [p.read_text(encoding="utf-8", errors="replace") for p in written]
    for secret in (KEY, OTHER_KEY):
        assert leaks("\n".join(shown + texts), secret) == set()


# -- S-100-16: a LAUNCH line names the key file's kind


def test_s100_16_a_launch_with_a_key_file_says_as_api_key_file(checkout: Git, tmp_path: Path) -> None:
    found = keyed(tmp_path)
    decision, _, lines_, record = token_tick(checkout, headless(), Launcher().claude(), found)
    assert decision.action is Action.LAUNCH and decision.credential is Kind.API_KEY
    assert " as API key file" in lines_[0] and " as token file" not in lines_[0]
    assert str(key_path(found)) not in lines_[0] and leaks("\n".join(lines_) + json.dumps(record)) == set()
