### Fixed

- The item cache reads the items it misses in batched GraphQL queries of 25, not one `gh` run each, so `items show N` on an empty cache with `[agents] wip` set no longer makes about 200 calls; an item GitHub can't give, or a batch that fails, reads as unread with why while the other batches go on (#3095)
