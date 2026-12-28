### Changed

- `shipmill state upstream` reads a report whose child is outside the product and can't be read any more, deleted or made private, as the new state `CHILD_UNREADABLE`, its note naming the child and GitHub's reason, and the watch lists it in the new row `UPSTREAM_CHILD_UNREADABLE`, a person's action that starts no session. Before, one such child made the command exit 2 and no report of the product was routed or closed (D-242, #3758)

### Fixed

- `shipmill unlink --blocked-by` takes shipmill's own records of a wait off (the `item depends=` pair, the waits-on comments, the `text-wait` label) when the issue waited on is outside the product and no login reads it any more, deleted or made private. It answers `text only`, its `error` naming GitHub's own relation as what it can't see or remove; with no record to take off it exits 2 with `UNREAD_BLOCKER`. Before, it exited 2 and the item waited forever (#3758)
