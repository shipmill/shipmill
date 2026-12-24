### Changed

- The watch's tiers 1 to 3 (`watch_state.py --tier 1`, `2` and `3`, which the gate runs on each tick) read `.github/shipmill.toml` once and whole, as `shipmill` itself does: a key it doesn't know, `[agents] notify` and `remind_hours` among them, or a missing required key now ends the read with exit 2, naming the key and the fix, where the tier read past it. `shipmill upgrade` drops the two old keys. Every row reads and prints as before (spec 169) (#3372)
