"""S-173-9: how a headless session ended, its denials and its sandbox refusals, read from its log as
the last release read them. `fixtures/session_logs/ends.json` holds each log beside the answers of
0.415.1's published wheel; the rest covers what one recorded log can't"""

import datetime as dt
import json
import os
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.credential import AUTH_FIX, CredentialKind, key_rejected_fix, rejected_fix
from shipmill.domain.gate.gate_records import End, Running, SandboxRefused
from shipmill.domain.gate.launch import Launch, Process
from shipmill.domain.gate.session_command import gh_writes
from shipmill.domain.gate.session_log import input_command, last_line
from shipmill.domain.gate.session_state import Dead, Deaths, Working, listed_dead, no_github_fix
from shipmill.store.session_log import LOG_TAIL, SessionLog, ended_dead, hand_end

RECORDED = json.loads((Path(__file__).parent / "fixtures" / "session_logs" / "ends.json").read_text(encoding="utf-8"))
SESSION = "22222222-2222-4222-8222-222222222222"
AT = dt.datetime(2026, 12, 25, 9, 0, tzinfo=dt.UTC)
OK = {"type": "result", "subtype": "success", "is_error": False, "result": "Done"}
SAID = {"type": "assistant", "message": {"content": [{"type": "text", "text": "y" * (LOG_TAIL // 2)}]}}


def logged(state: Path, lines: list[Any]) -> SessionLog:
    """A session's log of these lines: an event as its JSON, a text as written, and `pad` as many
    times its line, which pushes what comes before it out of the tail"""
    log = SessionLog.of(state, SESSION)
    log.path.parent.mkdir(parents=True, exist_ok=True)
    text: list[str] = []
    for line in lines:
        if isinstance(line, dict) and "pad" in line:
            text += [json.dumps(line["line"])] * line["pad"]
        else:
            text.append(line if isinstance(line, str) else json.dumps(line))
    log.path.write_text("".join(f"{line}\n" for line in text), encoding="utf-8")
    return log


def answered(log: SessionLog, read: Any) -> object:
    """What read answers, a refusal as the fixture holds one: its fix is always reading the log"""
    try:
        return read()
    except ShipmillError as exc:
        assert exc.fix == f"tail -n 20 {log.path}"
        return {"error": str(exc).replace(str(log.path), "<log>")}


# proves: S-173-9, S-095-1
@pytest.mark.parametrize("row", RECORDED["logs"], ids=lambda row: row["name"])
def test_s173_9_each_recorded_log_reads_as_the_last_release_read_it(tmp_path: Path, row: dict[str, Any]) -> None:
    log = logged(tmp_path, row["lines"])
    end = answered(log, lambda: log.end(stopped=False))
    assert end == row["end"]
    assert answered(log, lambda: log.end(stopped=True)) == row["stopped"]
    assert answered(log, lambda: [[d.tool, d.command] for d in log.denials()]) == row["denials"]
    assert answered(log, lambda: list(log.touched(RECORDED["repo"]))) == row["touched"]
    refused = log.refused()
    assert (None if refused is None else refused.record()) == row["refused"]
    if row["last_line"] is not None and not isinstance(row["last_line"], dict):
        assert log.last_line() == row["last_line"]  # 0.415.1 showed it for a session that ended dead alone


def test_s173_9_the_recorded_logs_hold_every_end_and_each_kind_of_answer() -> None:
    ends = Counter(row["end"] for row in RECORDED["logs"] if isinstance(row["end"], str))
    assert set(ends) == {end.value for end in End}
    for key in ("denials", "touched", "refused"):
        assert any(row[key] and "error" not in row[key] for row in RECORDED["logs"]), key
    assert any(isinstance(row["end"], dict) for row in RECORDED["logs"])


def test_s173_9_a_session_with_no_log_ended_error_and_says_nothing(tmp_path: Path) -> None:
    log = SessionLog.of(tmp_path, SESSION)
    assert log.path == tmp_path / "sessions" / f"{SESSION}.log"
    assert log.end(stopped=False) is End.ERROR
    assert (log.last_line(), log.denials(), log.refused()) == ("", [], None)
    assert not log.account_refused() and not log.ended_with_result()
    assert log.written(AT) == AT


@pytest.mark.parametrize("session", ["5c1e9a7b", "s1", "0B9E6A52-3C1F-4D8E-9A7B-2F5C8D1E4A60"])
def test_s173_9_a_log_is_found_by_any_id_the_gate_recorded(tmp_path: Path, session: str) -> None:
    """An id that is no lowercase UUID, as an interactive session's: 0.415.1 reads `ok` and `error` here too"""
    log = SessionLog.of(tmp_path, session)
    assert log.end(stopped=False) is End.ERROR
    log.path.parent.mkdir()
    log.path.write_text(json.dumps(OK) + "\n", encoding="utf-8")
    assert log.path.name == f"{session}.log"
    assert log.end(stopped=False) is End.OK


def test_s173_9_a_log_is_written_when_its_file_last_changed(tmp_path: Path) -> None:
    log = logged(tmp_path, [OK])
    later = AT + dt.timedelta(minutes=7)
    os.utime(log.path, (later.timestamp(), later.timestamp()))
    assert log.written(AT) == later


@pytest.mark.parametrize(("lines", "ended"), [([OK], True), ([OK, {**OK, "is_error": True}], False), (["text"], False)])
def test_s173_9_a_result_is_the_last_one_of_a_stream_json_log(tmp_path: Path, lines: list[Any], ended: bool) -> None:
    assert logged(tmp_path, lines).ended_with_result() is ended


def test_s173_9_a_long_log_is_read_from_its_tail(tmp_path: Path) -> None:
    assert logged(tmp_path, [SAID, SAID, OK]).end(stopped=False) is End.OK
    cut = logged(tmp_path, [OK, SAID, SAID])
    assert cut.end(stopped=False) is End.ERROR  # its result is out of the tail
    assert cut.last_line() == "y" * 199 + "…"


def test_s173_9_only_claudes_own_403_reads_as_a_refused_account(tmp_path: Path) -> None:
    text = "API Error: 403 the organization has disabled Claude"
    failed = {"type": "result", "is_error": True, "result": text}
    assert logged(tmp_path, [failed]).account_refused()
    assert logged(tmp_path, [{**OK, "api_error_status": 401}]).account_refused() is False
    block = {"type": "tool_result", "tool_use_id": "t", "is_error": True, "content": text}
    assert logged(tmp_path, [{"type": "user", "message": {"content": [block]}}, OK]).account_refused() is False


@pytest.mark.parametrize(("command", "end"), [("git push origin HEAD", End.NETWORK), ("git commit -m x", End.ERROR)])
def test_s173_9_a_local_git_calls_output_is_never_the_networks(tmp_path: Path, command: str, end: End) -> None:
    """#2668 (D-183): a commit's hooks run the project's commands, so a network failure they print is its own"""
    text = "fatal: unable to access 'https://github.com/o/r/': Could not resolve host: github.com"
    call = {"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": command}}
    result = {"type": "tool_result", "tool_use_id": "t", "is_error": True, "content": text}
    events = [
        {"type": "assistant", "message": {"content": [call]}},
        {"type": "user", "message": {"content": [result]}},
    ]
    assert logged(tmp_path, events).end(stopped=False) is end


def test_s173_9_a_malformed_event_changes_no_refusal_of_the_sandbox(tmp_path: Path) -> None:
    text = "<sandbox_violations>\ndeny network-outbound example.com:443 (user denied)\n</sandbox_violations>"
    call = {"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": "curl -s https://example.com -o a"}}
    result = {"type": "tool_result", "tool_use_id": "t", "is_error": True, "content": text}
    events = [
        {"type": "result"},  # no is_error, which fails the read of its end
        {"type": "assistant", "message": {"content": [call]}},
        {"type": "user", "message": {"content": [result]}},
    ]
    log = logged(tmp_path, events)
    with pytest.raises(ShipmillError, match="is malformed"):
        log.end(stopped=False)
    found = log.refused()
    assert isinstance(found, SandboxRefused)
    assert (found.count, found.command, found.target) == (1, "curl -s https://example.com -o …", "example.com")


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ({"command": "rm -rf tmp"}, "rm -rf tmp"),
        ({"command": "cat > a <<'EOF'\nTOKEN=secret\nEOF"}, "cat > a <<'EOF'"),
        ({"command": "x" * 200}, "x" * 119 + "…"),
        ({"url": "https://example.com"}, "https://example.com"),
        ("not an input", ""),
    ],
)
def test_s095_7_a_denied_command_shows_its_first_line_alone_cut_at_120(given: object, shown: str) -> None:
    assert input_command(given) == shown


@pytest.mark.parametrize(
    ("text", "shown"), [("a\n\n  b\x07c \n \n", "b c"), ("", ""), ("z" * 201, "z" * 199 + "…"), ("z" * 200, "z" * 200)]
)
def test_a_last_line_is_the_last_with_text_cleaned_and_cut(text: str, shown: str) -> None:
    assert last_line(text) == shown


def test_s138_3_each_write_of_a_command_is_named_a_create_with_no_number() -> None:
    command = "shipmill gh issue edit 3 && uvx shipmill==1.0 gh pr create -t 'a; b' ; shipmill gh pr view 4"
    assert [w.number for w in gh_writes(command, "o/r")] == [3, None]


# -- a session that ended dead, and one whose log fell silent


def launched(stopped: dt.datetime | None = None, deaths: Deaths | None = None) -> Launch:
    return Launch("f", SESSION, AT, Process(4242, "Fri Dec 25 09:00:00 2026"), deaths, "ISSUES NEW #12", stopped)


def test_s173_9_a_dead_session_shows_its_end_its_run_and_its_logs_last_line(tmp_path: Path) -> None:
    log = logged(tmp_path, ["API Error: 529 Overloaded"])
    os.utime(log.path, (AT.timestamp() + 90, AT.timestamp() + 90))
    earlier = AT - dt.timedelta(hours=1)
    dead = ended_dead(launched(deaths=Deaths(2, earlier)), tmp_path)
    assert dead == Dead(
        SESSION, log.path, 90, False, "API Error: 529 Overloaded", Deaths(3, earlier), end=End.ERROR, refused=False
    )
    assert dead.fix == f"tail -n 20 {log.path}"
    assert dead.summary() == (
        f"session {SESSION} ended 90 s after its launch, 3 in a row since 2026-12-25T08:00+00:00;"
        " its log's last line: 'API Error: 529 Overloaded'"
    )


def test_s173_9_an_ok_end_and_an_interactive_launch_are_no_dead_headless_session(tmp_path: Path) -> None:
    logged(tmp_path, [OK])
    assert ended_dead(launched(), tmp_path) is None
    assert ended_dead(None, tmp_path) is None
    assert ended_dead(Launch("f", "5c1e9a7b", AT), tmp_path) is None
    stopped = ended_dead(launched(stopped=AT), tmp_path)
    assert stopped is not None and stopped.end is End.ERROR


def test_s173_9_a_hand_reads_its_own_sessions_end_and_an_interactive_one_has_none(tmp_path: Path) -> None:
    logged(tmp_path, [OK])
    other = Launch("f", "33333333-3333-4333-8333-333333333333", AT, Process(1, None), stopped=AT)
    assert hand_end(tmp_path, other, SESSION) is End.OK  # only the last launch's own stop counts
    assert hand_end(tmp_path, launched(stopped=AT), SESSION) is End.ERROR
    assert hand_end(tmp_path, None, SESSION) is End.OK
    assert hand_end(tmp_path, Launch("f", "5c1e9a7b", AT), "5c1e9a7b") is None


def test_s173_9_a_dead_sessions_fix_is_what_failed_it(tmp_path: Path) -> None:
    log, key = tmp_path / "s.log", tmp_path / "key"
    dead = Dead(SESSION, log, 5, True, "", Deaths(1, AT), end=End.AUTH)
    assert dead.fix == AUTH_FIX
    assert replace(dead, token=key).fix == rejected_fix(key)
    assert replace(dead, token=key, credential=CredentialKind.API_KEY).fix == key_rejected_fix(key)
    refused = replace(dead, refused=True)
    assert refused.fix == f"tail -n 20 {log}" and "refused its account (403)" in refused.summary()
    unreached = replace(dead, auth=False, end=End.NO_GITHUB)
    assert unreached.fix == no_github_fix(log) and "never reached GitHub" in unreached.summary()
    assert unreached.summary().endswith("; its log is empty")


# proves: S-048-24
@pytest.mark.parametrize(
    ("state", "after", "seconds", "dead"),
    [("failed", 9000, None, True), ("done", 60, 60, True), ("done", 61, None, False), (None, 5, 5, True)],
)
def test_s173_9_an_interactive_session_is_dead_failed_or_done_within_a_minute(
    state: str | None, after: int, seconds: int | None, dead: bool
) -> None:
    found = listed_dead("5c1e9a7b", AT, state, Deaths(1, AT), AT + dt.timedelta(seconds=after))
    assert (found is not None) is dead
    if found is not None:
        assert (found.seconds, found.log, found.fix) == (seconds, None, "claude logs 5c1e9a7b")


@pytest.mark.parametrize(("grew", "limit", "stalled"), [(30, 30, True), (29, 30, False), (900, 0, False)])
def test_s173_9_a_session_is_stalled_once_its_log_is_silent_for_the_limit(grew: int, limit: int, stalled: bool) -> None:
    working = Working(Running(SESSION, "ISSUES NEW #12", 45, grew), "ISSUES NEW #12", Path("/s/x.log"))
    assert working.stalled(limit) is stalled
    said = f"its log silent for {grew} min" if stalled else f"log grew {grew} min ago: tail -f /s/x.log"
    assert working.reason(limit) == f"session {SESSION} on ISSUES NEW #12, running 45 min, {said}"
