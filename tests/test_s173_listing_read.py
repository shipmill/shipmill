"""S-173-15, spec 166's finding S-4: the tick's list read goes through the item cache at freshness 0. It is
one read of GitHub, the tick decides on what that read gave, and a cache that fails fails no tick. That
a dry run keeps nothing stands in `test_s158_tick_keeps_listing.py`"""

import datetime as dt
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.listing import Listing
from shipmill.store.cache import Cache, read_listing
from shipmill.store.files import NAME

from .test_gate_walk import NOW
from .test_gate_walk import checkout as checkout  # noqa: F401  (a fixture)
from .test_s158_item_cache import LOCAL, Clock, Forge, issue
from .test_s158_tick_keeps_listing import held_forge

REPO = "romamo/demo"
LATER = NOW + dt.timedelta(minutes=1)


def kept(folder: Path) -> tuple[Listing, dt.datetime] | None:
    cache = Cache(folder, Forge(), Clock(LATER), listed_mounts=LOCAL, login=lambda: None)
    try:
        return cache.kept_listing(REPO)
    finally:
        cache.close()


def test_s173_15_s4_the_list_read_is_one_call_kept_from_when_it_began(tmp_path: Path) -> None:
    forge, clock = held_forge(), Clock(NOW)

    def read() -> Listing:
        clock.at = LATER  # GitHub took a minute to answer
        return forge.listing(REPO)

    found = read_listing(tmp_path, REPO, None, read, clock, lambda: LOCAL)
    assert found.unkept is None and kept(tmp_path) == (found.listing, NOW)
    assert forge.list_reads == [REPO] and forge.item_reads == []


def test_s173_15_s4_a_newer_listing_another_process_kept_is_never_the_ticks(tmp_path: Path) -> None:
    """The trap: `Cache.listing` with max_age 0 answers the newer one here (S-171-45)"""
    forge, other = held_forge(), held_forge()
    other.put(issue(99, repo=REPO))

    def read() -> Listing:
        mine = forge.listing(REPO)
        beside = Cache(tmp_path, other, Clock(LATER), listed_mounts=LOCAL, login=lambda: None)
        try:
            assert beside.keep(REPO, other.listing(REPO), LATER, None)
        finally:
            beside.close()
        return mine

    found = read_listing(tmp_path, REPO, None, read, Clock(NOW), lambda: LOCAL)
    assert sorted(found.listing.items) == [4, 77]
    newest = kept(tmp_path)
    assert newest is not None and sorted(newest[0].items) == [4, 77, 99] and newest[1] == LATER
    assert forge.list_reads == [REPO]


def test_s173_15_s4_a_cache_that_fails_gives_the_listing_and_a_read_that_fails_raises(tmp_path: Path) -> None:
    (tmp_path / NAME).mkdir()  # a path SQLite can't open as its file
    forge = held_forge()
    found = read_listing(tmp_path, REPO, None, lambda: forge.listing(REPO), Clock(NOW), lambda: LOCAL)
    assert sorted(found.listing.items) == [4, 77] and forge.list_reads == [REPO]
    assert found.unkept is not None and found.unkept.startswith("the item cache kept no listing: ")

    def refused() -> Listing:
        raise ShipmillError("HTTP 502")

    with pytest.raises(ShipmillError, match="HTTP 502"):
        read_listing(tmp_path, REPO, None, refused, Clock(NOW), lambda: LOCAL)
