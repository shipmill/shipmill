### Added

- Gate history: `tick.json` and `ticks.jsonl` say why a tick's change check ran (`precheck.why`, which the decision line ends with as `; checked: <why>`), whether it swept (`sweep`), the seconds of each phase that ran (`phases`), and its `prune` and `catch_up`; a session's `sessions.jsonl` line counts its `seconds` from its own start, not its LAUNCH tick's, and says how it ended as the gate reads it (`end`, `stopped` for one stopped as stalled) and its result's `is_error`, which `shipmill history` and its chart name; lines written before read as before (#2484)
