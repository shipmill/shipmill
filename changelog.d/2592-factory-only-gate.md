### Added

- `shipmill factory --only <check>` runs one factory check alone; `--only gate` (with `--json` too) reads the gate's launchd job and tick.json and nothing of GitHub, and the `gate` entry of `factory --json` carries a typed `state`: `on`, `off`, `missing`, `failing`, or `stalled` (#2592)
