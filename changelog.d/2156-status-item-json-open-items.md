### Fixed

- `shipmill status --item N --json` for an item that counts with other open items reads the open items' rows, as `queue` does, in place of the full report, so it answers in seconds rather than minutes and within the 180 s a move under `[agents] state_labels` waits for it; its record still equals `queue --json`'s (#2156)
