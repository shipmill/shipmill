### Changed

- A gate's launchd job written before spec 103 (no `--every`) is written again at the 5-minute pre-check default, its old interval kept as `--every`, on `shipmill@latest` too; `shipmill doctor`, `status`, and `factory` name such a job slower than 5 minutes with that command, and a running tick's claim renewal reads with the cached read token, minting none while it has 30 minutes left (D-159) (#2482)
