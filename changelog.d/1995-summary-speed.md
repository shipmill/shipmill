### Changed

- `intake_state.py --plans` reads the accepted plans' filings (their items, the existing items' parents, and how the items closed) beside each other, up to four at once, and still builds the rows in the plans' order, so its output and a failed read's message are as before; on a repo with three filed plans it takes 5.1 s instead of 8.2 s, and `shipmill status --summary`, which waits on it through `watch_state.py --open-items`, 6.1 to 6.6 s instead of 9.3 to 9.8 s (#1995)
