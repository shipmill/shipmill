### Fixed

- `status --item` no longer warns of a loop when the item's hand-off or body names a waiter only as its parent (`Part of #N`), as what waits on the item (`#N waits on its answer`, `#N then takes it up`), or in its check; any other mention of the waiter still warns (#2259)
