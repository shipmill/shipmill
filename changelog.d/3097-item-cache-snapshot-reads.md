### Fixed

- The item cache reads a row's item, links, texts and markers in one snapshot, so a write or a list read committed in between can no longer serve mixed facts or drop an item's holds and markers; and a list read that deletes a stale row leaves a tombstone, so another reader's write of facts read before it is refused instead of being served until the next list read (#3097)
