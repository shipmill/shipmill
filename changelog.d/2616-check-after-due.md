### Added

- `triage_state.py --patch` keeps a BLOCKED `check waits until <time>` reading with that time as its `due` (the earliest of it, a veto window's end and `parked_at`), so the gate's first patched read at or after it reads the issue again as VERIFY_DUE, with nothing changed or written on GitHub; spec 133 is built (#2616)
