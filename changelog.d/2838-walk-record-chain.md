### Changed

- `queue` (the gate's `--dry-run --walk` listing) places each open item's holder through the open items it waits on with the model's one chain, so an issue blocked behind a pull request that waits on your answer reads `holder` `maintainer`, with or without a gate job or gate state on the host; each `--json` record adds `own`, `chain`, `root`, and `clears`, and `split` follows the placed holder. `status --item --json` carries the same four keys from the listing's record, and its `walk:` line ends `via #<root>` when the holder came through the chain (spec 149) (#2838)
