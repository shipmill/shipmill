### Breaking

- `shipmill status` and `shipmill factory` no longer call a gate stuck that waits for a retry (#4028): after an `UNCHANGED` tick the verdict of `status` comes from the rest of its answer, and the gate check of `factory --json` reads `state` `on` and `ok` true, no longer `failing` and false, with no fix

### Changed

- `shipmill status --json` gives each piece of work in `next`, and each problem and notice, the field `retry_at`: when the gate can take again an item it handed out. One notice names every such item in `refs`. `last_landed` has `recorded_at`, when the gate wrote the record it comes from, since a later merge may be missing. The text says all three (#4028)

### Fixed

- Whether the gate is stuck or waits is one rule over the action its last tick recorded, so `status` and `factory` answer the same for the same items whatever that tick's line in the log says (#4028)
