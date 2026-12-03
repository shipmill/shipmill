### Fixed

- Gate: a launched session's prompt names `watch_state.py --snapshot <path>` followed by the flags the gate's snapshot was read with (the role flags, `--trusted-only`, `--bot-login`), each shell-quoted, so a headless session's first read uses the snapshot instead of falling back with `snapshot not used: it was read with other flags` (#1994)
