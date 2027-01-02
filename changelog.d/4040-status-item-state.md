### Changed

- `shipmill status` takes an open item's state and holder from the same derivation and cached facts as `shipmill items show N`, so what a session did while it runs (an issue triaged, a pull request opened, a question answered) shows before the gate's next walk. The gate's walk, sweep and triage readings place an item only where the item cache keeps no facts of it, or older ones (the cache marks when shipmill's own write changed a row, so a write after the walk counts; its file becomes `items-v31.db` and is read again once), or where its facts link to a row the cache lacks; a hand given for an item's earlier state gives no retry for its present one. It makes no GitHub call more than before (#4040)

### Breaking

- `shipmill status --json` gives `unplaced` as an object with `total` and `refs`, the open items no read here places, no longer as a count, and the text names each of them by its number (#4040)
