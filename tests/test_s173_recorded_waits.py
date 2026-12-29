"""S-173-34 (D-242): no command reads or writes the retired label, and an issue's recorded waits reach the list
read from the item cache's rows"""

import datetime as dt
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.domain.items import listing as items_listing
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.label import Labels
from shipmill.domain.items.listing import RecordedWaits
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_list
from shipmill.store.cache import Cache, recorded_waits
from shipmill.store.files import NAME

from .test_list_read_line_waits import REPO as LISTED
from .test_list_read_line_waits import GitHub, node, page, state
from .test_s158_item_cache import DAY, LOCAL, MINUTE, REPO, T0, Clock, Forge, iso, issue, pull, ref

ROOT = Path(__file__).parents[1]
BOT = "shipmill-acme"
LIB = ItemRef("acme/lib", 9)
OTHER = ItemRef("acme/lib", 10)


class Lister(Forge):
    """The fake GitHub that keeps what the cache passes its list read"""

    def __init__(self) -> None:
        super().__init__()
        self.recorded: list[object] = []

    def listing(self, repo: str, recorded: object = None) -> items_listing.Listing:
        self.recorded.append(recorded)
        return super().listing(repo)


def stored(folder: Path, *facts: ItemFacts, login: str | None = BOT) -> Lister:
    """The cache in folder holding facts as login reads them"""
    forge = Lister()
    cache = Cache(folder, forge, Clock(), listed_mounts=LOCAL, login=lambda: login)
    try:
        for one in facts:
            forge.put(one)
            assert cache.write(one, T0)
    finally:
        cache.close()
    return forge


# proves: S-173-34
def test_s173_34_no_shipped_file_names_the_label() -> None:
    named = [
        str(path.relative_to(ROOT))
        for folder in ("src", "skills", ".github")
        for path in sorted((ROOT / folder).rglob("*"))
        if path.suffix in {".py", ".md", ".toml", ".yml", ".json", ".sh"}
        and any(word in path.read_text(encoding="utf-8").casefold() for word in ("text-wait", "label_waits"))
    ]
    assert named == []


# proves: S-173-34, S-126-11
def test_s173_34_the_waits_no_relation_holds_reach_the_list_read_whatever_the_labels(tmp_path: Path) -> None:
    both = issue(4, waits_on=(ref(2), LIB), blocked_by=(ref(2),))
    labelled = issue(5, waits_on=(OTHER,), labels=Labels.of(["text-wait"]))
    forge = stored(tmp_path, both, labelled, issue(6, waits_on=(ref(2),), blocked_by=(ref(2),)), issue(7))
    cache = Cache(tmp_path, forge, Clock(T0 + MINUTE), listed_mounts=LOCAL, login=lambda: BOT)
    try:
        cache.refresh(REPO)
    finally:
        cache.close()
    want = {4: RecordedWaits(T0, (LIB,)), 5: RecordedWaits(T0, (OTHER,))}
    assert forge.recorded == [want]
    assert recorded_waits(tmp_path, REPO.upper(), BOT) == want


# proves: S-173-34
def test_s173_34_a_closed_issue_a_pull_request_and_another_repos_issue_record_none(tmp_path: Path) -> None:
    closed = issue(4, waits_on=(LIB,), open=False, closed_at=iso(T0))
    waiting = replace(pull(5), waits_on=(LIB,))  # its wait is read by the change check
    stored(tmp_path, closed, waiting, issue(6, repo="acme/lib", waits_on=(LIB,)))
    assert recorded_waits(tmp_path, REPO, BOT) == {}


# proves: S-173-34
def test_s173_34_rows_another_login_or_extraction_read_say_nothing(tmp_path: Path) -> None:
    stored(tmp_path, issue(4, waits_on=(LIB,)))
    assert recorded_waits(tmp_path, REPO, BOT) == {4: RecordedWaits(T0, (LIB,))}
    assert recorded_waits(tmp_path, REPO, None) == {}
    assert recorded_waits(tmp_path, REPO, "someone-else") == {}
    with sqlite3.connect(tmp_path / NAME) as db:
        db.execute("UPDATE items SET extraction = extraction - 1")
    db.close()
    assert recorded_waits(tmp_path, REPO, BOT) == {}


# proves: S-173-34
def test_s173_34_rows_read_with_no_app_are_matched_too(tmp_path: Path) -> None:
    stored(tmp_path, issue(4, waits_on=(LIB,)), login=None)
    assert recorded_waits(tmp_path, REPO, None) == {4: RecordedWaits(T0, (LIB,))}


# proves: S-173-34
@pytest.mark.parametrize("kept", ["no file", "a broken file", "another schema"])
def test_s173_34_a_cache_that_cant_be_read_records_none_and_is_left_as_it_was(tmp_path: Path, kept: str) -> None:
    path = tmp_path / NAME
    if kept == "a broken file":
        path.write_bytes(b"no database at all" * 100)
    elif kept == "another schema":
        stored(tmp_path, issue(4, waits_on=(LIB,)))
        with sqlite3.connect(path) as db:
            db.execute("UPDATE meta SET value = '0' WHERE key = 'schema'")
        db.close()
    was = path.read_bytes() if path.exists() else None
    assert recorded_waits(tmp_path, REPO, BOT) == {}
    assert (path.read_bytes() if path.exists() else None) == was


# proves: S-173-34, S-126-12
def test_s173_34_an_issue_is_due_once_its_recorded_wait_closes_and_not_before(tmp_path: Path) -> None:
    stored(tmp_path, issue(4, repo=LISTED, waits_on=(LIB,)))
    recorded = recorded_waits(tmp_path, LISTED, BOT)
    four = {**node(4), "updatedAt": iso(T0)}
    waits = GitHub([page([four])], items={str(LIB): state("OPEN")})
    assert not item_list.read(LISTED, waits, recorded).items[4].freed(T0)
    closed = GitHub([page([four])], items={str(LIB): state("CLOSED", iso(T0 + DAY))})
    freed = item_list.read(LISTED, closed, recorded).items[4]
    assert freed.freed(T0 + dt.timedelta(hours=1)) and not freed.freed(T0 + 2 * DAY)


# proves: S-173-34
def test_s173_34_a_dry_run_reads_the_waits_and_leaves_no_file_behind(tmp_path: Path) -> None:
    stored(tmp_path, issue(4, waits_on=(LIB,)))
    was = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    assert recorded_waits(tmp_path, REPO, BOT, dry_run=True) == {4: RecordedWaits(T0, (LIB,))}
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == was


# proves: S-173-34
def test_s173_34_a_dry_run_reads_what_an_open_cache_wrote_last(tmp_path: Path) -> None:
    cache = Cache(tmp_path, Lister(), Clock(), listed_mounts=LOCAL, login=lambda: BOT)
    try:
        assert cache.write(issue(4, waits_on=(LIB,)), T0)
        assert recorded_waits(tmp_path, REPO, BOT, dry_run=True) == {4: RecordedWaits(T0, (LIB,))}
    finally:
        cache.close()
