### Fixed

- `shipmill gate` now saves a walk's `handed.json` before its `cursor.json`, as D-259 orders it ("read" marked last): a tick killed, or refused by the disk, between the two writes no longer leaves the change marked read and the hand it led to lost; the next walk reads the change again and finds its hand (#3871)
