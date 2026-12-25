### Changed

- `shipmill claim --list` leaves out the claims of closed items. It reads which are closed in one query per 100 claims; when that read fails it lists every claim and says why in `unread` (S-102-13, #2860)

### Fixed

- A renewal by `shipmill claim` without `--minutes` never ends the claim sooner than it did, so a session's renewal no longer cuts a longer lease to the default; `--minutes` still sets the lease asked for, and the rerun a failed write suggests now names it (S-102-11, #2860)
