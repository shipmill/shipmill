### Changed

- shipmill's own writes (decision answers, lifecycle moves, questions, readings, progress, waits, links, and the `GhCli` writes of operate, proposals, upgrades and the permission notice) now go through `gh api`, name what they changed, and update the item cache's row and the repo's kept listing from GitHub's answer instead of dropping them, so `items show` serves the write with no read of GitHub; a change the row can't take drops it as before, and settle opens the cache with the App's bot login (#3193)
