### Added

- `shipmill status --item --json` carries what its text shows since spec 104: `warnings` (each loop's source, waiter, and path to the item), `pulls` (each open closing pull request's title, checks, merge state, and who may merge it as `merger`, or why that is unread as `merger_error`; a pull request item has one entry for itself), and `blocks_unread` (why the product's search stopped); `"schema"` stays 1 and every earlier key is kept (#1987)
