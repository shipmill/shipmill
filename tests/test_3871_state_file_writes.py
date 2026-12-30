"""#3871 (part 1), from #3820: one way to write a state file. Each write moves a temporary file of its own into
place, so two writers of one file (the credential and host pauses the gates of a host share) never rename each
other's file away; a write that fails raises `ShipmillError` naming the file, leaves no temporary file behind
and the old file as it was"""

import json
import threading
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.store.gate_records import HANDED, write
from shipmill.store.walk_records import CURSOR, LISTED, restored

WRITES = 2000  # each writer's; #3820 measured 1,567 lost of 3,000 with one temporary name per file


def test_two_writers_of_one_file_lose_no_write_and_leave_a_whole_file(tmp_path: Path) -> None:
    path = tmp_path / "pauses.json"
    lost: list[BaseException] = []
    start = threading.Barrier(2)

    def writer(name: str) -> None:
        start.wait()
        for n in range(WRITES):
            try:
                write(path, {"writer": name, "n": n})
            except ShipmillError as exc:
                lost.append(exc)

    threads = [threading.Thread(target=writer, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert lost == []
    assert json.loads(path.read_text(encoding="utf-8")) in ({"writer": w, "n": WRITES - 1} for w in "ab")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["pauses.json"]


def refused(source: Path, target: Path) -> None:
    raise OSError(28, "No space left on device")


def test_a_write_whose_move_fails_is_a_shipmill_error_and_leaves_the_old_file_alone(tmp_path: Path) -> None:
    path = tmp_path / "pauses.json"
    write(path, {"kept": True})
    before = path.read_bytes()
    with pytest.raises(ShipmillError, match="pauses.json can't be written") as raised:
        write(path, {"kept": False}, move=refused)
    assert raised.value.fix is not None and str(tmp_path) in raised.value.fix
    assert path.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["pauses.json"]


def test_a_written_file_keeps_the_mode_a_plain_write_gives(tmp_path: Path) -> None:
    """The file is created as before, its mode what the umask leaves, not the 0600 of mkstemp"""
    plain = tmp_path / "plain.json"
    plain.write_text("{}\n", encoding="utf-8")
    write(tmp_path / "pauses.json", {})
    assert (tmp_path / "pauses.json").stat().st_mode == plain.stat().st_mode


def test_restored_writes_its_files_through_the_one_write(tmp_path: Path) -> None:
    """Through a temporary file and a move, as every state file: a folder that refuses the temporary file is a
    shipmill error naming the file, and the file stays as it was, where it was rewritten in place before"""
    (tmp_path / CURSOR).write_bytes(b"{}\n")
    tmp_path.chmod(0o500)
    try:
        with pytest.raises(ShipmillError, match=f"{CURSOR} can't be written"):
            restored(tmp_path, {CURSOR: b'{"at": 1}\n'})
    finally:
        tmp_path.chmod(0o755)
    assert (tmp_path / CURSOR).read_bytes() == b"{}\n"
    restored(tmp_path, {CURSOR: b'{"at": 1}\n', HANDED: b"{}\n"})
    assert (tmp_path / CURSOR).read_bytes() == b'{"at": 1}\n' and (tmp_path / HANDED).read_bytes() == b"{}\n"
    assert not (tmp_path / LISTED).exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([CURSOR, HANDED])
