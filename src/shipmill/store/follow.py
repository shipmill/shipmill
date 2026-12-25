"""The item cache after an operation's writes: a row a write changed shows it, and a row no change
covers is dropped and read again"""

import datetime as dt
import json
import sys
from collections.abc import Callable
from pathlib import Path

from shipmill.domain.author import Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Change
from shipmill.domain.items.item_text import own_text, text_asks, text_marks
from shipmill.domain.items.source import AS_IS
from shipmill.domain.marks.codec import Malformed, Marker
from shipmill.domain.reference import ItemRef
from shipmill.store.answers import StoredReads
from shipmill.store.cache import Cache, Mode, NoReads
from shipmill.store.files import NAME, state_folder


def extract(
    ref: ItemRef, body: str, author: Author, at: dt.datetime, app: str | None
) -> tuple[bool, tuple[Marker, ...], tuple[Malformed, ...], tuple[str, ...]]:
    """A text as the cache's reads extract it"""
    owner, name = ref.repo.split("/")
    marks, malformed = text_marks(body, author, at, (owner, name), app)
    return own_text(body, author, app), marks, malformed, text_asks(body, author, app, marks)


def follow(
    top: Path,
    command: str,
    touched: tuple[ItemRef, ...],
    wrote: tuple[Change, ...],
    login: Callable[[], str | None],
    *,
    unlisted: tuple[str, ...] = (),
    texts: tuple[ItemRef, ...] = (),
    kept: int | None = None,
) -> None:
    """The cache of top's clone brought up to an operation's writes. login gives the App's bot login the
    rows were read by. A cache that can't follow is one line on stderr: the writes went through, so it
    never changes the operation's result. unlisted and texts are `Cache.unlist`'s, for a write no change
    tells. kept is the App whose login is served from the cache's own answers, so a warm one asks GitHub
    nothing"""
    if not (touched or wrote or unlisted or texts):
        return
    folder = state_folder(top)
    if folder is None:
        return
    try:
        cache = Cache(folder, NoReads(), login=lambda: _login(cache, kept, login), text=extract)
        try:
            if cache.mode is Mode.WRITE:
                updated = cache.apply(wrote)
                cache.forget(ref for ref in touched if ref not in updated)
                if unlisted or texts:
                    cache.unlist(unlisted, texts=texts)
        finally:
            cache.close()
    except (ShipmillError, OSError) as error:
        print(
            f"shipmill: {command} wrote on {', '.join(map(str, touched or unlisted))}, but the item cache in {folder} "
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


def kept_here(top: Path) -> bool:
    """Whether the clone has an item cache to follow a write with"""
    folder = state_folder(top)
    return folder is not None and (folder / NAME).exists()
