"""Spec 158 section 11, as amended in #3187 (D-217, #3195): a real gate tick keeps its own list
read as the item cache's listing through `store.cache.Cache.keep`, so `items show N` without
`--fresh` answers as of the last tick (S-158-38)"""

import ast
import datetime as dt
from pathlib import Path

from shipmill.commands import gate as gate_command
from shipmill.domain.items import label
from shipmill.domain.reference import ItemRef
from shipmill.store.cache import CURSOR_OVERLAP, Cache

from .test_gate_walk import checkout as checkout  # noqa: F401  (a fixture)
from .test_s158_item_cache import LOCAL, T0, Clock, Forge, issue

REPO = "romamo/demo"  # the gate's repo in the tick tests
BOT = "shipmill-demo[bot]"
STARTED = T0 + dt.timedelta(minutes=1)  # when the tick's list read began
HOLD = label.Labels.of(["shipmill-hold"])


def ref(number: int) -> ItemRef:
    return ItemRef(REPO, number)


def held_forge() -> Forge:
    """#4 a build candidate, #77 an open shipmill-hold issue that holds it"""
    forge = Forge()
    forge.put(issue(4, repo=REPO))
    forge.put(issue(77, repo=REPO, labels=HOLD))
    return forge


def opened(folder: Path, forge: Forge, login: str | None = None, at: dt.datetime = STARTED) -> Cache:
    return Cache(folder, forge, Clock(at), listed_mounts=LOCAL, login=lambda: login)


# -- Cache.keep: refresh's work after its read, split out


def test_s158_38_keep_writes_the_listing_and_listed_at_and_drops_the_stale_rows(tmp_path: Path) -> None:
    forge = held_forge()
    folder = tmp_path / "shipmill"
    cache = opened(folder, forge)
    cache.write(issue(4, repo=REPO), T0)
    cache.write(issue(5, repo=REPO), T0)  # no longer open: the listing doesn't name it
    listing = forge.listing(REPO)
    forge.list_reads.clear()
    assert cache.keep(REPO, listing, STARTED, None)
    cache.close()
    again = opened(folder, forge)  # read back from the file, not this process's memory
    try:
        assert again.kept_listing(REPO) == (listing, STARTED)
        assert again.listed_at(REPO) == STARTED - CURSOR_OVERLAP
        assert again.known(ref(4)) is not None and again.known(ref(5)) is None
        assert not again.write(issue(5, repo=REPO), T0)  # its tombstone at the read's start (S-158-29)
        assert forge.list_reads == [] and forge.item_reads == []  # no GitHub call of its own
    finally:
        again.close()


def test_s158_38_a_listing_read_with_another_login_is_not_kept(tmp_path: Path) -> None:
    forge = held_forge()
    cache = opened(tmp_path / "shipmill", forge, login=BOT)
    cache.write(issue(5, repo=REPO), T0)
    try:
        assert not cache.keep(REPO, forge.listing(REPO), STARTED, None)
        assert cache.kept_listing(REPO) is None and cache.listed_at(REPO) is None
        assert cache.known(ref(5)) is None  # the rows it shows stale still go
        assert cache.keep(REPO, forge.listing(REPO), STARTED, "Shipmill-Demo[bot]")  # case aside, its own
    finally:
        cache.close()


def test_s158_38_a_listing_whose_read_began_before_a_tombstone_is_not_kept(tmp_path: Path) -> None:
    forge = held_forge()
    cache = opened(tmp_path / "shipmill", forge)
    try:
        cache.forget([ref(4)])  # a write-through or forget at STARTED, after a read that began earlier
        assert not cache.keep(REPO, forge.listing(REPO), STARTED - dt.timedelta(seconds=1), None)
        assert cache.kept_listing(REPO) is None and cache.listed_at(REPO) is None
        assert cache.keep(REPO, forge.listing(REPO), STARTED, None)  # a read that began with it is kept
    finally:
        cache.close()


# -- the real tick


def test_s158_38_the_command_hands_every_real_tick_the_cache() -> None:
    """The command's own wiring gives it, so each tick it runs keeps the listing"""
    tree = ast.parse(Path(gate_command.__file__).read_text(encoding="utf-8"))
    handed = [
        k.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "Tick"
        for k in n.keywords
        if k.arg == "cache"
    ]
    assert [ast.unparse(v) for v in handed] == ["partial(read_listing, mounts=mounts)"]
