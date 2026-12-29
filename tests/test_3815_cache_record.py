"""#3815: the item cache only saves reads, so a damaged or locked one costs the merge gate and the triage read
nothing but the write: `store.cache.record` says why it wrote nothing, and which rows it left to grow stale"""

import io
import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

import pytest

from shipmill.commands.script_pr__gate import record_pull
from shipmill.host.origin_head import state_folder
from shipmill.store import cache as store_cache
from shipmill.store.files import NAME

from . import test_s158_triage_facts as triage
from .test_s158_item_cache import T0, issue, ref
from .test_s158_writers import READ_AT, checkout, row_of, thread
from .test_s166_store import LOCAL


@contextmanager
def damaged(folder: Path) -> Iterator[None]:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / NAME).write_bytes(b"not a database " * 400)
    yield


@contextmanager
def locked(folder: Path) -> Iterator[None]:
    """Another process's write, held for as long as the block runs, so for longer than the cache waits"""
    assert store_cache.record(folder, [], T0, login=None, mounts=LOCAL) is None  # the file is made
    holder = sqlite3.connect(folder / NAME, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    try:
        yield
    finally:
        holder.execute("ROLLBACK")
        holder.close()


BROKEN = [pytest.param(damaged, "is damaged", id="damaged"), pytest.param(locked, "is locked", id="locked")]
Break = Callable[[Path], AbstractContextManager[None]]


def test_3815_record_returns_why_a_damaged_cache_took_nothing(tmp_path: Path) -> None:
    with damaged(tmp_path):
        why = store_cache.record(tmp_path, [issue(1)], T0, login=None, mounts=LOCAL)
    assert why is not None and f"{NAME} is damaged" in why and "may be stale" not in why


def test_3815_a_row_a_locked_cache_could_not_drop_is_named_as_stale(tmp_path: Path) -> None:
    assert store_cache.record(tmp_path, [issue(1)], T0, login=None, mounts=LOCAL) is None
    with locked(tmp_path):
        why = store_cache.record(tmp_path, [issue(2)], T0, [ref(1), ref(3)], login=None, mounts=LOCAL)
    assert why is not None and f"{NAME} is locked" in why
    assert why.endswith(f"; not dropped, so a row an earlier read left may be stale: {ref(1)}, {ref(3)}")
    assert row_of(tmp_path, ref(1)) is not None and row_of(tmp_path, ref(2)) is None
    assert store_cache.record(tmp_path, [], T0, [ref(1)], login=None, mounts=LOCAL) is None
    assert row_of(tmp_path, ref(1)) is None  # the next read that can write drops it


@pytest.mark.parametrize(("broken", "why"), BROKEN)
def test_3815_the_merge_gates_write_is_a_note_on_a_cache_it_cant_write(tmp_path: Path, broken: Break, why: str) -> None:
    clone, err = checkout(tmp_path), io.StringIO()
    folder = state_folder(clone)
    assert folder is not None
    with broken(folder):
        record_pull(thread(), str(clone), READ_AT, err)
    assert err.getvalue().startswith("item cache: not written: ") and why in err.getvalue()
    assert err.getvalue().count("\n") == 1


@pytest.mark.parametrize(("broken", "why"), BROKEN)
def test_3815_the_triage_read_answers_with_a_cache_it_cant_write(tmp_path: Path, broken: Break, why: str) -> None:
    """The whole command, over an issue whose facts are refused, so its earlier row is to be dropped, and another"""
    top = triage.checkout(tmp_path / "clone")
    folder = state_folder(top)
    assert folder is not None
    nodes = [triage.REFUSED, {**triage.NODES["asked"], "number": 2}]
    flags = ("--bot-login", triage.BOT, "--trusted-only", "--role", "maintainer=amy")
    with broken(folder):
        proc = triage.run_in_checkout(top, nodes, *flags)
    assert proc.returncode in (0, 1), proc.stderr
    printed = {line["number"]: line["state"] for line in map(json.loads, proc.stdout.splitlines())}
    assert printed == {1: "UNTRUSTED", 2: "NEEDS_DECISION"}, proc.stderr
    [note] = [line for line in proc.stderr.splitlines() if "item cache" in line]
    assert "item cache: not written: " in note and why in note and note.endswith("may be stale: o/r#1")
