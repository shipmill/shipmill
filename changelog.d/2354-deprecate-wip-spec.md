### Added

- Spec 135: `[agents] wip` is deprecated in favour of `[agents] questions` and the gate's start predicate: `doctor` warns, a `drop-agents-wip` upgrade removes it, the `--wip` flags of `triage_state.py` and `intake_state.py` name the gate on stderr, the skills stop telling a session to read room, and a goal plan's `no-work` and `stalled` triggers wait on the questions limit instead; refusing the key stays its own later decision (#2354)
