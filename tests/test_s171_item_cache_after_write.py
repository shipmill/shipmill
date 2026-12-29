"""Spec 171 slice 1a, S-171-45 (#3510): the item cache after a write. A read begun before a write
and ended after it never serves the row as it was before it, in this process or another's; an older
list never replaces a newer one; a locked or damaged cache is a shipmill error"""

import datetime as dt
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

import pytest

from shipmill.domain import ShipmillError
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.source import AS_IS, Known, Unread
from shipmill.domain.reference import ItemRef
from shipmill.store.cache import MARK_KEPT, Cache, read_listing, verdict_store
from shipmill.store.files import NAME

from .test_s158_item_cache import DAY, MINUTE, REPO, T0, Clock, Forge, cache_in, issue, pull, ref
from .test_s166_store import LOCAL


class Slow(Forge):
    """A GitHub whose item read answers with the facts as it began, after `during` ran"""

    def __init__(self) -> None:
        super().__init__()
        self.during: list[Callable[[], None]] = []

    def items(self, refs: Sequence[ItemRef]) -> dict[ItemRef, ItemFacts | Unread]:
        found = super().items(refs)
        if self.during:
            self.during.pop(0)()
        return found


@pytest.fixture
def slow() -> Slow:
    return Slow()


@pytest.fixture
def two(tmp_path: Path, slow: Slow) -> Iterator[tuple[Cache, Cache, Clock]]:
    """A reader's cache and a writer's, as two processes open one file, on one clock"""
    clock = Clock()
    reader, writer = cache_in(tmp_path / "s", slow, clock), cache_in(tmp_path / "s", slow, clock)
    yield reader, writer, clock
    reader.close()
    writer.close()


BEFORE = issue(1)
AFTER = issue(1, T0 + 2 * MINUTE)


def write_on_one(slow: Slow, writer: Cache, clock: Clock) -> None:
    """A write on #1 that lands two minutes on: GitHub moves, then the writer's cache forgets it"""
    clock.at = T0 + 2 * MINUTE
    slow.put(AFTER)
    writer.forget([ref(1)])
    clock.at += MINUTE


def test_s171_45_a_list_read_after_the_write_leaves_the_slower_read_refused(
    two: tuple[Cache, Cache, Clock], slow: Slow
) -> None:
    """The mark a write leaves outlives the next list read, and a mark a list read drops still
    refuses every read begun before it"""
    reader, writer, clock = two
    slow.put(BEFORE)
    write_on_one(slow, writer, clock)
    writer.refresh(REPO)
    assert not reader.write(BEFORE, T0 + MINUTE)
    clock.at += 2 * MARK_KEPT
    writer.refresh(REPO)
    marks = sqlite3.connect(writer._opened.db.execute("PRAGMA database_list").fetchone()[2])  # type: ignore[union-attr]
    assert marks.execute("SELECT count(*) FROM forgotten").fetchone()[0] == 0
    marks.close()
    assert not reader.write(BEFORE, T0 + MINUTE)
    assert reader.known(ref(1)) is None
    assert reader.write(AFTER, clock.at)


@pytest.mark.parametrize("max_age", [dt.timedelta(0), DAY])
def test_s171_45_a_read_a_write_lands_in_reads_the_item_again(
    two: tuple[Cache, Cache, Clock], slow: Slow, max_age: dt.timedelta
) -> None:
    reader, writer, clock = two
    slow.put(BEFORE)
    slow.during.append(lambda: write_on_one(slow, writer, clock))
    found = reader.read([ref(1)], max_age=max_age, list_age=AS_IS)
    assert found == {ref(1): Known(AFTER, T0 + 3 * MINUTE)}
    assert reader.known(ref(1)) == Known(AFTER, T0 + 3 * MINUTE)


def test_s171_45_a_kept_row_a_write_moves_while_another_item_is_read_is_not_served(
    two: tuple[Cache, Cache, Clock], slow: Slow
) -> None:
    reader, writer, clock = two
    slow.put(BEFORE)
    slow.put(issue(2))
    assert writer.write(BEFORE, T0)
    slow.during.append(lambda: write_on_one(slow, writer, clock))
    found = reader.read([ref(1), ref(2)], max_age=DAY, list_age=AS_IS)
    assert found[ref(1)] == Known(AFTER, T0 + 3 * MINUTE)
    assert found[ref(2)] == Known(issue(2), T0)
    assert slow.item_reads == [ref(2), ref(1)]


def test_s171_45_an_item_written_on_during_every_read_is_unread_not_stale(
    two: tuple[Cache, Cache, Clock], slow: Slow
) -> None:
    reader, writer, clock = two
    slow.put(BEFORE)

    def again() -> None:
        clock.at += MINUTE
        writer.forget([ref(1)])

    slow.during.extend([again] * 3)
    found = reader.read([ref(1)], max_age=DAY, list_age=AS_IS)[ref(1)]
    assert isinstance(found, Unread) and "written on" in found.why
    assert len(slow.item_reads) == 3


def test_s171_45_another_fresh_read_is_no_write(two: tuple[Cache, Cache, Clock], slow: Slow) -> None:
    """A read at max_age 0 drops the row it reads again; a read it crosses is not made twice"""
    reader, other, clock = two
    slow.put(BEFORE)

    def fresh() -> None:
        clock.at += MINUTE
        other.read([ref(1)], max_age=dt.timedelta(0))

    slow.during.append(fresh)
    assert reader.read([ref(1)], max_age=DAY, list_age=AS_IS) == {ref(1): Known(BEFORE, T0)}
    assert len(slow.item_reads) == 2
    assert reader.known(ref(1)) == Known(BEFORE, T0 + MINUTE)


def test_s171_45_facts_older_than_the_stored_row_are_not_served(two: tuple[Cache, Cache, Clock], slow: Slow) -> None:
    """GitHub may answer from before what another process already read"""
    reader, writer, clock = two
    slow.put(BEFORE)
    slow.during.append(lambda: None if writer.write(AFTER, T0) else None)
    assert reader.read([ref(1)], max_age=DAY, list_age=AS_IS) == {ref(1): Known(AFTER, T0)}


def test_s171_45_an_older_list_replaces_neither_the_listing_nor_a_row(
    two: tuple[Cache, Cache, Clock], slow: Slow
) -> None:
    reader, writer, clock = two
    slow.put(pull(1))
    older = slow.listing(REPO)
    slow.put(issue(2))
    clock.at = T0 + 2 * MINUTE
    newer = writer.refresh(REPO)
    assert writer.write(issue(2), clock.at)
    assert not reader.keep(REPO, older, T0 + MINUTE, None)
    kept = reader.kept_listing(REPO)
    assert kept is not None and kept == (newer, T0 + 2 * MINUTE)
    assert reader.known(ref(2)) is not None and set(kept[0].items) == {1, 2}


def test_s171_45_a_clock_set_back_doesnt_stop_the_list_reads(two: tuple[Cache, Cache, Clock], slow: Slow) -> None:
    reader, writer, clock = two
    clock.at = T0 + DAY
    writer.refresh(REPO)
    clock.at = T0
    slow.put(BEFORE)
    listed = reader.refresh(REPO)
    assert reader.kept_listing(REPO) == (listed, T0)


def test_s171_45_a_list_read_a_newer_one_overtook_gives_the_newer(tmp_path: Path) -> None:
    clock = Clock()

    class Overtaken(Forge):
        def listing(self, repo: str, recorded: object = None):  # type: ignore[no-untyped-def]
            found = super().listing(repo)
            if len(self.list_reads) == 1:
                clock.at += MINUTE
                self.put(issue(2))
                other.refresh(repo)
            return found

    forge = Overtaken()
    forge.put(issue(1))
    first, other = cache_in(tmp_path / "s", forge, clock), cache_in(tmp_path / "s", forge, clock)
    assert set(first.refresh(REPO).items) == {1, 2}
    first.close()
    other.close()


def test_s171_45_a_listing_held_in_memory_goes_once_another_process_wrote(
    two: tuple[Cache, Cache, Clock], slow: Slow
) -> None:
    reader, writer, clock = two
    slow.put(BEFORE)
    listed = reader.refresh(REPO)
    held = reader.kept_listing(REPO)
    assert held is not None and held[0] is listed  # not decoded again while the file holds the same
    clock.at += MINUTE
    writer.unlist([REPO])
    assert reader.kept_listing(REPO) is None


# -- a locked or damaged cache --------------------------------------------------------------------


@pytest.mark.parametrize(
    "use",
    [
        lambda c: c.known(ref(1)),
        lambda c: c.listed_at(REPO),
        lambda c: c.drill(ref(1), 2),
        lambda c: c.answer("asked", DAY),
        lambda c: c.kept_listing(REPO),
        lambda c: c.direction(REPO),
        lambda c: c.threads(ref(1)),
        lambda c: c.write(BEFORE, T0),
        lambda c: c.forget([ref(1)]),
        lambda c: c.unlist([REPO]),
        lambda c: c.refresh(REPO),
        lambda c: c.keep_answer("asked", "{}", T0),
        lambda c: c.read([ref(1)], max_age=DAY),
    ],
)
def test_s171_45_a_damaged_cache_is_a_shipmill_error(
    tmp_path: Path, slow: Slow, use: Callable[[Cache], object]
) -> None:
    slow.put(BEFORE)
    cache = cache_in(tmp_path, slow, Clock())
    db = sqlite3.connect(tmp_path / NAME, isolation_level=None)
    db.execute("PRAGMA writable_schema = ON")
    db.execute("UPDATE sqlite_master SET rootpage = 99999 WHERE type = 'table'")
    db.execute("PRAGMA schema_version = 999")
    db.close()
    with pytest.raises(ShipmillError, match="item cache"):
        use(cache)
    cache.close()


def test_s171_45_a_file_that_is_no_database_names_the_file_and_the_fix(tmp_path: Path, slow: Slow) -> None:
    (tmp_path / NAME).write_bytes(b"not a database " * 400)
    with pytest.raises(ShipmillError, match=f"{NAME} is damaged.*delete it"):
        cache_in(tmp_path, slow, Clock())


def test_s171_45_a_locked_cache_is_a_shipmill_error_and_keeps_its_connection_usable(tmp_path: Path, slow: Slow) -> None:
    cache = cache_in(tmp_path, slow, Clock())
    db = cache._opened.db
    assert db is not None
    db.execute("PRAGMA busy_timeout = 1")
    holder = sqlite3.connect(tmp_path / NAME, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    with pytest.raises(ShipmillError, match="is locked"):
        cache.forget([ref(1)])
    holder.execute("ROLLBACK")
    holder.close()
    cache.forget([ref(1)])
    cache.close()


OPEN = """
import sys, time
from pathlib import Path
from shipmill.store.cache import Mode, NoReads, Cache
while time.time() < float(sys.argv[2]):
    pass
for n in range(20):
    cache = Cache(Path(sys.argv[1]) / str(n), NoReads(), listed_mounts="/dev/disk1 on / (apfs, local)")
    assert cache.mode is Mode.WRITE, cache.why
    cache.close()
"""


def test_s171_45_processes_that_first_open_the_cache_at_once_all_open_it(tmp_path: Path) -> None:
    at = str(time.time() + 1.5)
    ran = [
        subprocess.Popen([sys.executable, "-c", OPEN, str(tmp_path), at], stderr=subprocess.PIPE, text=True)
        for _ in range(6)
    ]
    assert [p.communicate(timeout=60)[1] for p in ran] == [""] * 6
    assert [p.returncode for p in ran] == [0] * 6


def test_s171_45_writers_beside_the_cache_report_a_damaged_file_and_go_on(tmp_path: Path, slow: Slow) -> None:
    """The gate's tick and the merge gate lose the cache, not their work"""
    (tmp_path / NAME).write_bytes(b"not a database " * 400)
    slow.put(BEFORE)
    why = read_listing(tmp_path, REPO, None, lambda: slow.listing(REPO), lambda: T0, lambda: LOCAL).unkept
    assert why is not None and "is damaged" in why
    with verdict_store(tmp_path, LOCAL) as store:
        assert store is None
