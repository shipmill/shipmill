### Changed

- `shipmill gate` skips the walk when the change check's only change is items updated since the cursor whose hands still wait (within `retry_hours`, not idle) and the pre-check ran it for a move of its issues read alone: the tick decides `QUIET`, `walk skipped: #N changed, each a hand still waiting (D-175)`, moves the cursor, and writes `walk_skipped` in `tick.json` and its `ticks.jsonl` line; a sweep, an ended session, a closed issue, an answered decision, an item not handed, or any other move still walks (#2501)
