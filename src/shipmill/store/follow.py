"""The item cache after an operation's writes: a row a write changed shows it, and a row no change
covers is dropped and read again"""

import json
import sys
from collections.abc import Callable
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Change
from shipmill.domain.items.source import AS_IS
from shipmill.domain.reference import ItemRef
from shipmill.store.answers import StoredReads
from shipmill.store.cache import Cache, Mode, NoReads
from shipmill.store.files import NAME


def follow(
    state: Callable[[], Path | None],
    mounts: Callable[[], str],
    command: str,
    touched: tuple[ItemRef, ...],
    wrote: tuple[Change, ...],
    login: Callable[[], str | None],
    *,
    unlisted: tuple[str, ...] = (),
    texts: tuple[ItemRef, ...] = (),
    kept: int | None = None,
) -> None:
    """The item cache in the clone's state folder brought up to an operation's writes; outside a clone there is
    none. login gives the App's bot login the rows were read by. A cache that can't follow is one line on stderr:
    the writes went through, so it never changes the operation's result. unlisted and texts are `Cache.unlist`'s,
    for a write no change tells. kept is the App whose login is served from the cache's own answers, so a warm one
    asks GitHub nothing. mounts are the host's, asked for only once there is something to follow"""
    if not (touched or wrote or unlisted or texts):
        return
    folder: Path | None = None
    try:
        folder = state()
        if folder is None:
            return
        cache = Cache(folder, NoReads(), listed_mounts=mounts(), login=lambda: _login(cache, kept, login))
        try:
            if cache.mode is Mode.WRITE:
                updated = cache.apply(wrote)
                cache.forget(ref for ref in touched if ref not in updated)
                if unlisted or texts:
                    cache.unlist(unlisted, texts=texts)
        finally:
            cache.close()
    except (ShipmillError, OSError) as error:
        where = folder or "its state folder"
        print(
            f"shipmill: {command} wrote on {', '.join(map(str, touched or unlisted))}, but the item cache in {where} "
            f"couldn't follow the writes ({error}); their rows age out by a reader's max_age",
            file=sys.stderr,
        )


def _login(cache: Cache, app_id: int | None, login: Callable[[], str | None]) -> str | None:
    """login's answer, kept under the App's id as `KeptRepoReads.app` keeps it"""
    if app_id is None:
        return login()
    asked = json.dumps({"read": f"app-login {app_id}"})

    def back(text: str) -> str | None:
        found = json.loads(text)
        if found is not None and not isinstance(found, str):
            raise ValueError(f"the answer kept for {asked} has another shape: {text[:80]!r}")
        return found

    return StoredReads(cache, AS_IS).answer(asked, login, lambda said: None if said is None else json.dumps(said), back)


def kept_here(folder: Path | None) -> bool:
    """Whether the clone whose state folder it is has an item cache to follow a write with"""
    return folder is not None and (folder / NAME).exists()
