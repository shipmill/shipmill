"""#2939, S-158-11, D-196, spec 166 section 7 (S-2): GitHub's answers to the triage rules' repo
reads, kept in the item cache's `answers` table, lifted from `item_cache.StoredReads`.

The store keeps an answer under the key its caller gives and reads it through the runner its
caller passes, so it knows no query, no command and no read of its own: the triage rules' runners
and the keys they keep their answers under are the caller's (`item_cache.StoredReads`).
"""

import datetime as dt
from collections.abc import Callable

from shipmill.domain.source import AS_IS
from shipmill.store.cache import Cache

ANSWER_AGE = dt.timedelta(hours=1)  # D-196: the longest an answer to a repo read is served


class StoredReads:
    """D-196: each answer served from the cache while read no longer than max_age ago, at most
    ANSWER_AGE (a release, a veto or a direction change is seen within the hour), or at any age
    under `model.AS_IS` (D-211), else read through the caller's runner and kept, when the caller
    calls it whole"""

    def __init__(self, cache: Cache, max_age: dt.timedelta = ANSWER_AGE) -> None:
        # D-211: `model.AS_IS` serves a kept answer at any age, as items show reads by default
        if max_age != AS_IS and not dt.timedelta(0) <= max_age <= ANSWER_AGE:
            raise ValueError(f"an answer is served for at most {ANSWER_AGE} (D-196) or as it is (D-211), got {max_age}")
        self._cache = cache
        self._max_age = max_age

    def answer[Found](
        self,
        asked: str,
        read: Callable[[], Found],
        kept: Callable[[Found], str | None],
        found: Callable[[str], Found],
    ) -> Found:
        """The answer kept under the key asked, as found reads its text back; else read's, kept
        under asked as kept writes it, read at the time asked before the read. kept gives None for
        an answer that isn't whole, which is returned as it came and kept not. A read that raises
        keeps nothing and raises as it came"""
        text = self._cache.answer(asked, self._max_age)
        if text is not None:
            return found(text)
        read_at = self._cache.clock()
        said = read()
        whole = kept(said)
        if whole is not None:
            self._cache.keep_answer(asked, whole, read_at)
        return said
