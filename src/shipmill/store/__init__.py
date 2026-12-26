"""v2's store (spec 166 section 7): the item cache's tables and codec (`store.codec`), the cache
over them (`store.cache`), its file and where it sits (`store.files`), the kept answers
(`store.answers`), the verdict rows (`store.verdict_row`) and `Kept`, lifted from the old `item_cache.py`
and `verdict_row.py` in 4.0's seventh pull request. It imports `domain`, `policy` and itself,
never `ops`, `forge` or `host`"""

from shipmill.store.kept import Kept as Kept
