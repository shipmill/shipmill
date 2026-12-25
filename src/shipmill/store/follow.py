"""The item cache after an operation's writes: a row a write changed shows it, and a row no change
covers is dropped and read again"""

import datetime as dt
import sys
from collections.abc import Callable
from pathlib import Path

from shipmill.domain.author import Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Change
from shipmill.domain.items.item_text import own_text, text_asks, text_marks
from shipmill.domain.marks.codec import Malformed, Marker
from shipmill.domain.reference import ItemRef
from shipmill.store.cache import Cache, Mode, NoReads
from shipmill.store.files import state_folder


def extract(
    ref: ItemRef, body: str, author: Author, at: dt.datetime, app: str | None
) -> tuple[bool, tuple[Marker, ...], tuple[Malformed, ...], tuple[str, ...]]:
    """A text as the cache's reads extract it"""
    owner, name = ref.repo.split("/")
    marks, malformed = text_marks(body, author, at, (owner, name), app)
    return own_text(body, author, app), marks, malformed, text_asks(body, author, app, marks)


def follow(
    top: Path, command: str, touched: tuple[ItemRef, ...], wrote: tuple[Change, ...], login: Callable[[], str | None]
) -> None:
    """The cache of top's clone brought up to an operation's writes. login gives the App's bot login the
    rows were read by. A cache that can't follow is one line on stderr: the writes went through, so it
    never changes the operation's result"""
    if not touched and not wrote:
        return
    folder = state_folder(top)
    if folder is None:
        return
    try:
        cache = Cache(folder, NoReads(), login=login, text=extract)
        try:
            if cache.mode is Mode.WRITE:
                updated = cache.apply(wrote)
                cache.forget(ref for ref in touched if ref not in updated)
        finally:
            cache.close()
    except (ShipmillError, OSError) as error:
        print(
            f"shipmill: {command} wrote on {', '.join(map(str, touched))}, but the item cache in {folder} couldn't"
            f" follow the writes ({error}); their rows age out by a reader's max_age",
            file=sys.stderr,
        )
