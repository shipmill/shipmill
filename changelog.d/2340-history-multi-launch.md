### Fixed

- A gate tick that launched more than one session above `[agents] max_sessions` 1 now gets a `sessions.jsonl` end line for each of them, read from its `ticks.jsonl` line's `launches`, not only for the first; a line written before `launches` reads as before (#2340)
