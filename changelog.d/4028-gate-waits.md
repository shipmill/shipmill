### Breaking

- `shipmill status` and `shipmill factory` no longer call a gate stuck whose work waits (#4028): after an `UNCHANGED` tick the verdict of `status` comes from the rest of its answer, and the gate check of `factory --json` reads `state` `on` and `ok` true, no longer `failing` and false, with no fix

### Changed

- `shipmill status --json` says when the gate takes again each item it handed out: `retry_on` in `next` is a time, a change on the item, the maintainer's step or unknown, and `retry_at` there and in a notice is the time. An item that waits for a change is no longer given as the gate's to take. `last_landed` has `recorded_at`, when the gate wrote the record it comes from, since a later merge may be missing. The text says all of it (#4028)

### Fixed

- Whether the gate is stuck or waits is one rule over the action its last tick recorded, and when it takes an item again is the rule its own walk hands by, so `status`, `factory` and the gate agree for the same items whatever the log's line says (#4028)
