### Changed

- `shipmill status --summary` says why no tick is recorded, from this host's launchd as `shipmill factory` reads the gate's job: no launchd or no launchd job on this host (the gate may run on another host), the job installed but not loaded, or the job loaded and never ticked, with `factory`'s fix on a line under the gate line; `--json`'s `gate` carries `no_tick_reason` and `no_tick_fix` (spec 091) (#1900)
