"""Spec 158 section 11, as amended in #3187 (D-217, #3195): a real gate tick keeps its own list
read as the item cache's listing through `item_cache.Cache.keep`, so `items show N` without
`--fresh` answers as of the last tick (S-158-38)"""

import ast
import datetime as dt
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from shipmill import cli, item_cache, item_list, model
from shipmill.domain.items.listing import ListingRead
from shipmill.gate import state_dir, tick_lines
from shipmill.host.git import Git
from shipmill.item_cache import CURSOR_OVERLAP, Cache
from shipmill.model import AS_IS, GateRecord, ItemRef
from shipmill.ops import item_answer

from .conftest import inited_checkout
from .test_gate_walk import NOW, Source, tick
from .test_gate_walk import checkout as checkout  # noqa: F401  (a fixture)
from .test_s158_item_cache import LOCAL, T0, Clock, Forge, issue
from .test_s161_items_show import WIP, candidate, held

REPO = "romamo/demo"  # the gate's repo in the tick tests
BOT = "shipmill-demo[bot]"
STARTED = T0 + dt.timedelta(minutes=1)  # when the tick's list read began
HOLD = model.Labels.of(["shipmill-hold"])


def ref(number: int) -> ItemRef:
    return ItemRef(REPO, number)


def held_forge() -> Forge:
    """#4 a build candidate, #77 an open shipmill-hold issue that holds it"""
    forge = Forge()
    forge.put(issue(4, repo=REPO))
    forge.put(issue(77, repo=REPO, labels=HOLD))
    return forge


@dataclass
class Listing(Source):
    """A tick's state read whose list read lists the forge's open items, as WatchState's does"""

    forge: Forge = field(default_factory=Forge)

    def listing(self) -> item_list.Listing:
        self.reads.append("list")
        return self.forge.listing(REPO)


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


def test_s158_38_after_a_tick_items_show_answers_from_its_listing_with_no_list_read(checkout: Git) -> None:
    forge = held_forge()
    source = Listing(forge=forge)
    tick(checkout, source, clock=lambda: NOW, cache=item_cache.read_listing)
    assert source.reads.count("list") == 1 and forge.list_reads == [REPO]
    cache = opened(state_dir(checkout), forge, at=STARTED)
    try:
        assert cache.listed_at(REPO) == NOW - CURSOR_OVERLAP  # the read's start, as the tick's clock read it
        found = item_answer.answer(
            cache,
            ref(4),
            GateRecord(),
            WIP,
            STARTED,
            AS_IS,
            listed=lambda repo: cache.listing(repo, AS_IS),
            later=AS_IS,
            open_age=AS_IS,
            start_of=candidate,
        )
    finally:
        cache.close()
    assert forge.list_reads == [REPO]  # items show made no list read: the tick's listing answered
    assert set(held(found)) == {"hold"}  # the hold the tick listed holds the build candidate


def test_s158_38_a_dry_run_keeps_nothing(checkout: Git) -> None:
    """S-173-15, spec 166's S-4: it reads GitHub once, and never through the cache"""
    forge = held_forge()
    asked: list[Path] = []

    def through(
        folder: Path,
        repo: str,
        login: str | None,
        read: Callable[[], item_list.Listing],
        clock: Callable[[], dt.datetime],
    ) -> ListingRead:
        asked.append(folder)
        return item_cache.read_listing(folder, repo, login, read, clock)

    tick(checkout, Listing(forge=forge), dry_run=True, cache=through)
    assert asked == []
    assert forge.list_reads == [REPO]
    assert not (state_dir(checkout) / item_cache.NAME).exists()


def test_s158_38_a_cache_that_fails_to_write_leaves_the_tick_as_it_was(tmp_path: Path, checkout: Git) -> None:
    kept = tick(checkout, Listing(forge=held_forge()), clock=lambda: NOW, cache=item_cache.read_listing)
    broken = inited_checkout(tmp_path / "broken")
    (state_dir(broken) / item_cache.NAME).mkdir(parents=True)  # a path SQLite can't open as its file
    failed = tick(broken, Listing(forge=held_forge()), clock=lambda: NOW, cache=item_cache.read_listing)
    assert kept.cache_error is None
    assert (failed.action, failed.work, failed.tier) == (kept.action, kept.work, kept.tier)
    assert failed.cache_error is not None and failed.cache_error.startswith("the item cache kept no listing: ")
    assert f"  {failed.cache_error}" in tick_lines(failed, None, (), (), False)
    lines = (state_dir(broken) / "ticks.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[-1])["cache_error"] == failed.cache_error


def test_s158_38_the_cli_hands_every_real_tick_the_cache_and_the_gate_imports_none() -> None:
    """The gate imports no cache (S-158-24), so the CLI's tick is the one that keeps the listing"""
    tree = ast.parse(Path(cli.__file__).read_text(encoding="utf-8"))
    handed = [
        k.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "gate"
        for k in n.keywords
        if k.arg == "cache"
    ]
    assert [ast.unparse(v) for v in handed] == ["item_cache.read_listing"]
