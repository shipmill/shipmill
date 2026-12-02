### Fixed

- `shipmill gate --sandbox`: a sandboxed session can't create the gate's state files that don't exist yet at its launch, such as `sweep-failed.json`, `denied.json`, `precheck.json`, `known.json`, `snapshot.json`, `goal-report.json`, the metrics cache, the history journals, and the tick's `budget-bin` gh shims, which the next tick would have read; a test now fails when the code joins a name onto the state dir that `STATE_FILES` leaves out (#2029)
