"""#3871 (part 3), from #3820: the pauses the gates of one host share, the credentials' and the host's, are read,
decided on and written under an exclusive flock, so a gate that writes between another's read and its write is
never lost nor journalled twice; and the triage read's snapshot.json is written through the one state-file writer,
a temporary file of its own per write (D-259)"""

import datetime as dt
import fcntl
import json
import threading
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import HOST, Bucket
from shipmill.domain.gate.credential_pause import LOGIN, CredentialPause
from shipmill.domain.gate.gate_records import End
from shipmill.domain.gate.host_pause import DISK_FLOOR, HostPause, Rate, RateProbe
from shipmill.store import credential_pauses, host_pause, triage_snapshot
from shipmill.store.gate_records import write
from shipmill.store.host_pauses import PAUSES, load_pauses

NOW = dt.datetime(2026, 12, 31, 9, 0, tzinfo=dt.UTC)
MINUTE = dt.timedelta(minutes=1)
RETRY = dt.timedelta(hours=24)
CHECKOUT = Path("/made-up/checkout")


def journal(folder: Path) -> list[tuple[str, str]]:
    return [(line.event, line.reason) for line in load_pauses(folder / PAUSES)]


# -- the credentials' pauses


def test_a_limit_end_noted_while_another_gate_writes_an_auth_end_keeps_the_auth_pause(tmp_path: Path) -> None:
    """Gate A reads no pause for its limit end; gate B's auth end is written while A reads its session's reset.
    A writes nothing over it, as it wouldn't had it read B's first, and its next pass writes nothing either"""
    theirs = CredentialPause(End.AUTH, "theirs", NOW)

    def resets() -> dt.datetime:
        noted = credential_pauses.note_pause(tmp_path, LOGIN, "theirs", End.AUTH, lambda: None, lambda: NOW, False)
        assert noted == theirs
        return NOW + MINUTE

    mine = credential_pauses.note_pause(tmp_path, LOGIN, "mine", End.LIMIT, resets, lambda: NOW, False)
    assert mine is None
    assert credential_pauses.load_pause(tmp_path, LOGIN) == theirs
    again = credential_pauses.note_pause(tmp_path, LOGIN, "mine", End.LIMIT, lambda: NOW + MINUTE, lambda: NOW, False)
    assert again is None and credential_pauses.load_pause(tmp_path, LOGIN) == theirs


def test_a_limit_pause_that_lifts_while_another_gate_writes_an_auth_pause_leaves_the_auth_pause(
    tmp_path: Path,
) -> None:
    """Gate A finds its limit pause lifting (/usage shows room); gate B's auth end replaces it meanwhile. A's lift
    is of a pause no longer on record, so it writes nothing, and B's pause holds the next pass"""
    limit = CredentialPause(End.LIMIT, "s1", NOW, NOW + MINUTE)
    credential_pauses.save_pause(tmp_path, LOGIN, limit)
    theirs = CredentialPause(End.AUTH, "s2", NOW + MINUTE)

    def room(_: object) -> bool:
        credential_pauses.note_pause(tmp_path, LOGIN, "s2", End.AUTH, lambda: None, lambda: NOW + MINUTE, False)
        return True

    held = credential_pauses.held_pause(tmp_path, LOGIN, None, None, None, room, RETRY, NOW + 2 * MINUTE, False)
    assert held is None
    assert credential_pauses.load_pause(tmp_path, LOGIN) == theirs
    again = credential_pauses.held_pause(
        tmp_path, LOGIN, None, None, None, lambda _: False, RETRY, NOW + 3 * MINUTE, False
    )
    assert again is not None and "stopped session s2" in again


def test_a_credential_pause_waits_for_the_lock_another_gate_holds(tmp_path: Path) -> None:
    lock = tmp_path / credential_pauses.CREDENTIAL_LOCK
    theirs = CredentialPause(End.LIMIT, "theirs", NOW)
    with lock.open("a", encoding="utf-8") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        args = (tmp_path, LOGIN, "mine", End.LIMIT, lambda: None, lambda: NOW, False)
        noting = threading.Thread(target=credential_pauses.note_pause, args=args)
        noting.start()
        noting.join(0.3)
        assert noting.is_alive() and credential_pauses.load_pause(tmp_path, LOGIN) is None
        write(credential_pauses.pause_path(tmp_path, LOGIN), theirs.record())  # the other gate's, under its lock
        fcntl.flock(other, fcntl.LOCK_UN)
        noting.join(10)
    assert credential_pauses.load_pause(tmp_path, LOGIN) == theirs


# -- the host's pauses


def seams(folder: Path, rate: RateProbe | None = None, free: int = 0) -> host_pause.HostSeams:
    return host_pause.HostSeams(folder, rate or (lambda _: None), lambda _: free)


def test_a_host_pause_noted_while_another_gate_notes_its_own_is_written_and_journalled_once(tmp_path: Path) -> None:
    """Gate A reads no github_limit pause for its session's end; gate B's is written while A asks the rate probe.
    A writes nothing over B's, which holds, and journals no second start"""

    def rate(bucket: Bucket) -> Rate:
        assert host_pause.noted_host(seams(tmp_path), End.GITHUB_LIMIT, "s2", NOW, False, HOST) is not None
        return Rate(False, NOW + 30 * MINUTE)

    mine = host_pause.noted_host(seams(tmp_path, rate), End.GITHUB_LIMIT, "s1", NOW, False, HOST)
    assert mine is None
    found = host_pause.load_host_pause(tmp_path, End.GITHUB_LIMIT, HOST)
    assert found is not None and found.session == "s2" and found.holds
    assert [event for event, _ in journal(tmp_path)] == ["start"]
    assert host_pause.noted_host(seams(tmp_path), End.GITHUB_LIMIT, "s1", NOW, False, HOST) is None
    assert [event for event, _ in journal(tmp_path)] == ["start"]


def test_a_host_pause_lifted_by_two_gates_is_lifted_once_and_a_newer_one_is_kept(tmp_path: Path) -> None:
    """Gates A and B both find s1's disk pause lifting. B lifts it and s2's end pauses the host again while A reads
    the free space; A's lift is of a pause no longer on record: it neither writes s1's over s2's nor journals a
    second lift"""
    first = host_pause.noted_host(seams(tmp_path), End.DISK, "s1", NOW, False, HOST)
    assert first is not None

    def free(_: Path) -> int:
        host_pause.lift_host_pause(tmp_path, first, NOW + MINUTE, "gate B lifted it")
        assert host_pause.noted_host(seams(tmp_path), End.DISK, "s2", NOW + MINUTE, False, HOST) is not None
        return DISK_FLOOR

    racing = host_pause.HostSeams(tmp_path, lambda _: None, free)
    assert host_pause.held_or_lifted(racing, first, CHECKOUT, NOW + 2 * MINUTE, False) is None
    found = host_pause.load_host_pause(tmp_path, End.DISK)
    assert found is not None and found.session == "s2" and found.holds
    assert [event for event, _ in journal(tmp_path)] == ["start", "lift", "start"]
    assert ("lift", "gate B lifted it") in journal(tmp_path)


def test_a_tick_refusal_waits_for_the_lock_another_gate_holds_and_keeps_the_pause_it_wrote(tmp_path: Path) -> None:
    lock = tmp_path / host_pause.HOST_PAUSE_LOCK
    theirs = HostPause.by_tick("acme/gadgets", HOST, NOW)
    with lock.open("a", encoding="utf-8") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        refusing = threading.Thread(
            target=host_pause.noted_refusal, args=(seams(tmp_path), "acme/widgets", HOST, NOW + MINUTE, False)
        )
        refusing.start()
        refusing.join(0.3)
        assert refusing.is_alive() and host_pause.load_host_pause(tmp_path, End.GITHUB_LIMIT, HOST) is None
        write(host_pause.pause_path(tmp_path, End.GITHUB_LIMIT, HOST), theirs.record())  # under the other's lock
        fcntl.flock(other, fcntl.LOCK_UN)
        refusing.join(10)
    assert host_pause.load_host_pause(tmp_path, End.GITHUB_LIMIT, HOST) == theirs
    assert journal(tmp_path) == []  # the other gate's start is its own to journal


# -- the triage read's snapshot.json

WRITES = 500


def test_two_writers_of_the_snapshot_lose_no_write(tmp_path: Path) -> None:
    path = tmp_path / "snapshot.json"
    lost: list[BaseException] = []
    start = threading.Barrier(2)

    def writer(name: str) -> None:
        start.wait()
        for n in range(WRITES):
            try:
                triage_snapshot.replace(path, {"writer": name, "n": n})
            except ShipmillError as exc:
                lost.append(exc)

    threads = [threading.Thread(target=writer, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert lost == []
    assert json.loads(path.read_text(encoding="utf-8")) in ({"writer": w, "n": WRITES - 1} for w in "ab")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["snapshot.json"]


def test_a_snapshot_the_disk_refuses_is_a_shipmill_error_and_leaves_no_temporary_file(tmp_path: Path) -> None:
    path = tmp_path / "snapshot.json"
    path.mkdir()  # os.replace onto a folder fails
    with pytest.raises(ShipmillError, match=f"--patch can't write {path}"):
        triage_snapshot.replace(path, {"n": 1})
    assert sorted(p.name for p in tmp_path.iterdir()) == ["snapshot.json"]
    path.rmdir()
    triage_snapshot.replace(path, {"n": 2})  # the next pass writes it
    assert json.loads(path.read_text(encoding="utf-8")) == {"n": 2}
