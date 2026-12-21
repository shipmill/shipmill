"""Spec 166 section 7, `docs/v2-architecture.md` section 2 (the verdict store): `Kept[Key, Value]`,
the interface of a kept judgment. A judgment that is expensive and deterministic from its inputs
is kept with a key of every input it read and reused only while a reader's own key equals it.
The verdict store (`model.VerdictStore`, spec 159) is the one kept judgment and implements it
over the cache's `verdicts` table; 4.0 adds no second one.
"""

from typing import Protocol

from shipmill.domain.reference import ItemRef


class Kept[Key, Value](Protocol):
    """A judgment of an item kept under the key of every input it read"""

    def get(self, item: ItemRef, key: Key, /) -> Value | None:
        """The judgment kept for item when its key equals key part for part; None otherwise, a
        mismatched key being no judgment, never an old one"""
        ...

    def put(self, item: ItemRef, key: Key, value: Value, /) -> bool:
        """Keep value under key, unless the kept one was judged later; whether it was written"""
        ...
