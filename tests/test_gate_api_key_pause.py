"""Spec 100 (S-100-12 to S-100-16): a key gate's sessions that end on a refused key or on the
API's credit, the pause they write for the key file's credential, and what the tick, `shipmill
status`, and watch_state.py say of it. The key is a sentinel, and every output is scanned for any
8 characters of it past its first 13"""

from pathlib import Path
from types import ModuleType

import pytest

from shipmill.domain.gate.credential import key_rejected_fix
from shipmill.domain.gate.credential_pause import CredentialPause as Pause
from shipmill.domain.gate.gate_records import End
from shipmill.domain.gate.status_report import StatusVerdict
from shipmill.host.claude import credential_id
from shipmill.ops.status_report import Row, report
from shipmill.store.credential_pauses import save_pause
from shipmill.store.session_log import SessionLog

from .status_said import steps
from .test_gate_api_key import KEY, key_file, key_of
from .test_gate_ends import INIT, SAID, logged
from .test_gate_ends import SESSION as ENDS_SESSION
from .test_gate_walk import NOW
from .test_status_picture import facts, gate, job
from .test_watch_gate_idle import ws

__all__ = ["ws"]  # the fixtures, imported for the tests below

# what Claude Code writes when the API refuses a key whose credit ran out: its result's text
CREDIT = (
    {"type": "system", "subtype": "init"},
    {"type": "result", "subtype": "success", "is_error": True, "result": "Credit balance is too low"},
)
OTHER_KEY = KEY[:-4] + "Wq2e"  # another key, so the file's content, and its credential, changes


# -- S-100-12: a refused key's fix names the key file and a Console API key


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
    assert found.verdict in (StatusVerdict.WAITS_ON_YOU, StatusVerdict.STUCK)
    said = [(p.what, p.fix) for p in found.machinery.problems] + [(what, step) for _, what, step in steps(found)]
    assert said == [(f"the gate: {last.removesuffix('; fix: {fix}')}", fix)]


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


# -- S-100-14: the key's own pause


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


def test_s100_14_status_names_the_keys_pause_with_its_fix() -> None:
    fix = key_rejected_fix(Path("/u/keys/console-key"))
    paused = Row("GATE_PAUSED", "auth", "until the key changes: its key was refused for session s0", False, fix=fix)
    (notice,) = report(facts(paused)).machinery.notices
    assert "auth until the key changes: its key was refused for session s0" in notice.what
    assert notice.fix == fix
