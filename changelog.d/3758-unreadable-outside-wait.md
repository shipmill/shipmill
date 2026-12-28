### Fixed

- `shipmill unlink --blocked-by` takes shipmill's own records of a wait off (the `item depends=` pair, the waits-on comments, the `text-wait` label) when the issue waited on is outside the product and no login reads it any more, deleted or made private. It answers `text only`, its `error` naming GitHub's own relation as what it can't see or remove; with no record to take off it exits 2 with `UNREAD_BLOCKER`. Before, it exited 2 and the item waited forever (#3758)
