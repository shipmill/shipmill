"""S-173-37: what the old gate's whole-tick tests held of the files a tick reads back (a credential's
pause, a session's log, verify.json, the snapshot, gate.json's live launches), straight on `store` and on
the ports of `commands.gate` that read them"""

import datetime as dt
import json
import os
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from shipmill.commands.gate import Verify
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.credential_pause import CredentialPause
from shipmill.domain.gate.gate_records import End, LastResult
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.host_pause import HostPause
from shipmill.domain.gate.launch import Launch, Launches, Process
from shipmill.domain.gate.preflight_pause import Preflight
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.verified import Planned, Result, Verified, VerifyEntry
from shipmill.store import credential_pauses as pauses
from shipmill.store.gate_records import write
from shipmill.store.gate_snapshot import kept_links
from shipmill.store.host_pause import HostSeams, load_host_pause, noted_host
from shipmill.store.preflight_pauses import load_preflight, noted_refused, preflight_path
from shipmill.store.session_log import ended_with_result
from shipmill.store.verified import load_verified, save_verified

NOW = dt.datetime(2026, 12, 28, 9, 0, tzinfo=dt.UTC)
MINUTE, HOUR = dt.timedelta(minutes=1), dt.timedelta(hours=1)
RESETS = NOW + 3 * HOUR
KEY = "0123456789abcdef"
RESULT: dict[str, object] = {"type": "result", "subtype": "success", "is_error": False, "result": "done"}


def limit(status: str, at: dt.datetime) -> dict[str, object]:
    return {"type": "rate_limit_event", "rate_limit_info": {"status": status, "resetsAt": int(at.timestamp())}}


def logged(state: Path, session: str, events: Sequence[dict[str, object]], at: dt.datetime) -> None:
    """The session's stream-json log, last written at"""
    path = state / "sessions" / f"{session}.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
    os.utime(path, (at.timestamp(), at.timestamp()))


def gate_tick(state: Path) -> Any:
    """As much of a `Tick` as the port of the check reads"""
    return SimpleNamespace(state=state, now=NOW)


def launched(session: str, credential: str | None = KEY, pid: int | None = 41) -> Launch:
    process = None if pid is None else Process(pid, "Mon Dec 28 08:00:00 2026")
    return Launch("f1", session, NOW - HOUR, process, item="NEW #7", credential=credential)


# -- a session's end writes its credential's pause


# proves: S-089-5, S-116-13
def test_s173_37_a_limit_end_pauses_the_credential_its_launch_ran_with(tmp_path: Path) -> None:
    state, folder = tmp_path / "state", tmp_path / "claude"
    logged(state, "s1", [limit("allowed", RESETS + HOUR), limit("rejected", RESETS)], NOW - MINUTE)
    launch = launched("s1")
    expected = CredentialPause(End.LIMIT, "s1", NOW - MINUTE, RESETS)
    assert pauses.noted_end(folder, state, launch, End.LIMIT, True) == expected
    assert not folder.exists()  # a dry run writes nothing
    assert pauses.noted_end(folder, state, launch, End.LIMIT, False) == expected
    assert [path.name for path in folder.iterdir() if path.suffix != ".lock"] == [f"{KEY}.json"]  # #3871's flock
    assert pauses.load_pause(folder, KEY) == expected
    assert pauses.noted_end(folder, state, launch, End.LIMIT, False) is None  # once per session


# proves: S-089-5, S-116-13
def test_s173_37_an_auth_end_pauses_without_a_reset_and_no_other_end_does(tmp_path: Path) -> None:
    state, folder = tmp_path / "state", tmp_path / "claude"
    logged(state, "s1", [limit("rejected", RESETS)], NOW - MINUTE)
    for end in [None, *(e for e in End if e not in (End.LIMIT, End.AUTH))]:
        assert pauses.noted_end(folder, state, launched("s1"), end, False) is None
    assert pauses.noted_end(folder, state, launched("s1", credential=None), End.AUTH, False) is None
    assert pauses.noted_end(folder, state, None, End.AUTH, False) is None
    assert not folder.exists()
    found = pauses.noted_end(folder, state, launched("s1"), End.AUTH, False)
    assert found == CredentialPause(End.AUTH, "s1", NOW - MINUTE)


def test_2493_an_auth_end_that_is_claudes_403_pauses_no_credential(tmp_path: Path) -> None:
    """No new token lifts it, so the credential's pause would never end; it pauses the host instead"""
    state, folder = tmp_path / "state", tmp_path / "claude"
    logged(state, "s1", [{**RESULT, "is_error": True, "api_error_status": 403}], NOW - MINUTE)
    assert pauses.noted_end(folder, state, launched("s1"), End.AUTH, False) is None and not folder.exists()


def test_2493_a_probe_refused_again_keeps_the_pause_with_no_probe_until_the_next_ask(tmp_path: Path) -> None:
    ago = NOW - HOUR
    first = noted_refused(tmp_path, KEY, "s1", ago - MINUTE, ago, "octo/demo", ago, False)
    assert first is not None
    probed = replace(first, probe="octo/demo", checked=NOW - 2 * MINUTE)
    write(preflight_path(tmp_path, Preflight.REFUSED, KEY), probed.record())
    again = noted_refused(tmp_path, KEY, "s2", NOW - 2 * MINUTE, NOW - MINUTE, "octo/demo", NOW, False)
    assert again == replace(first, at=NOW - MINUTE, session="s2", checked=NOW, probe=None)
    assert load_preflight(tmp_path, Preflight.REFUSED, KEY) == again and again.holds


@pytest.mark.parametrize("credential", ["../../escaped", "LOGIN", "0123", "g" * 16, "", 5])
def test_s173_37_a_launchs_credential_is_a_pauses_name(credential: object) -> None:
    with pytest.raises(ValueError, match="credential must be login or 16 hex digits"):
        Launch("f1", "s1", NOW, credential=credential)  # type: ignore[arg-type]


# proves: S-095-3
@pytest.mark.parametrize("cause", [End.GITHUB_LIMIT, End.DISK])
def test_s173_37_a_dry_run_names_the_hosts_pause_and_writes_none(tmp_path: Path, cause: End) -> None:
    bucket = Bucket.of_gate(None, "octo/demo")
    seams = HostSeams(tmp_path / "host", lambda _: None, lambda _: 0)
    named = bucket if cause is End.GITHUB_LIMIT else None
    expected = HostPause(cause, "s1", NOW, None, bucket=named)
    assert noted_host(seams, cause, "s1", NOW, True, bucket) == expected
    assert not seams.folder.exists()
    assert noted_host(seams, cause, "s1", NOW, False, bucket) == expected
    assert load_host_pause(seams.folder, cause, named) == expected


# -- the last session's result


# proves: S-048-24
def test_s173_37_a_headless_result_is_read_from_its_log_at_its_last_write(tmp_path: Path) -> None:
    launch = launched("s1")
    assert ended_with_result(launch, tmp_path, (), NOW) is None  # no log
    logged(tmp_path, "s1", [{**RESULT, "is_error": True}], NOW - MINUTE)
    assert ended_with_result(launch, tmp_path, (), NOW) is None
    logged(tmp_path, "s1", [RESULT], NOW - MINUTE)
    found = ended_with_result(launch, tmp_path, (), NOW)
    assert found is not None and found.record() == {
        "session": "s1",
        "item": "NEW #7",
        "at": (NOW - MINUTE).isoformat(),
    }


# proves: S-048-24
def test_s173_37_an_interactive_result_is_the_tick_that_saw_it_listed_done(tmp_path: Path) -> None:
    def seen(*sessions: Session) -> LastResult | None:
        return ended_with_result(launched("s1", pid=None), tmp_path, sessions, NOW)

    found = seen(Session("s0", "n", None, "failed"), Session("s1", "n", None, "done"))
    assert found is not None and (found.session, found.item, found.at) == (GateSession("s1"), "NEW #7", NOW)
    for state in ("failed", "working", "blocked"):
        assert seen(Session("s1", "n", None, state)) is None
    assert seen(Session("s1", "n", "busy", "done")) is None and seen() is None
    assert ended_with_result(None, tmp_path, (), NOW) is None


# -- verify.json


# proves: S-064-6, S-064-7
def test_2487_a_check_is_kept_as_run_and_carries_no_notification_forward(tmp_path: Path) -> None:
    entries = (VerifyEntry("uv run pytest", Result.NOT_FOUND, "exit 127"),)
    asked: list[tuple[str, ...]] = []

    def planner(commands: tuple[str, ...]) -> Planned:
        asked.append(commands)
        return Planned("f2", lambda: list(entries))

    verify = Verify(gate_tick(tmp_path), planner)
    assert verify.prior() is None
    save_verified(verify.path, Verified("f1", NOW - HOUR, entries, notified="f1"))
    made = verify.plan(("uv run pytest",)).run()
    assert verify.prior() == Verified("f1", NOW - HOUR, entries, notified="f1")  # run writes nothing
    made.save()
    assert asked == [("uv run pytest",)] and made.line() == "1 of 1 commands fail: uv run pytest (not found)"
    assert load_verified(tmp_path / "verify.json") == Verified("f2", NOW, entries, None)


# -- the snapshot's links


# proves: S-092-20
@pytest.mark.parametrize(
    "text",
    [
        None,
        "{",
        "[]",
        "{}",
        '{"triage": []}',
        '{"triage": {"7": {"links": "40"}}}',
        '{"triage": {"7": {"links": [true]}}}',
    ],
)
def test_s173_37_a_snapshot_without_readable_links_links_nothing(tmp_path: Path, text: str | None) -> None:
    path = tmp_path / "snapshot.json"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    assert kept_links(path) == frozenset()
    path.write_text('{"triage": {"7": {"links": [40, 41]}, "8": {"links": [41]}}}', encoding="utf-8")
    assert kept_links(path) == {40, 41}


# -- gate.json at a cap above one


def test_s173_37_a_live_launch_named_twice_is_refused() -> None:
    with pytest.raises(ValueError, match="a session must appear once"):
        Launches(launched("s1"), (launched("s1"),))
