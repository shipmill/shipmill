### Fixed

- `shipmill factory`'s gate check, with `--json` and `--only gate`, and `shipmill status` read a gate launchd job that is installed but not loaded as off (`state: off`, `ok: true`), with no `launchctl bootstrap` fix, rather than as STUCK: unloading the gate is the maintainer's choice; the gate line still says "not loaded" (#2592)
