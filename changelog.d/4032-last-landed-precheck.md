### Fixed

- `shipmill status`'s `last_landed` no longer lags for hours on a busy gate: it comes from whichever record is newer, the last change check's `precheck.json` flight (its `checked` as `recorded_at`) or the tick's in-flight record, which only a `QUIET` tick writes. It adds no GitHub read and no new record (#4032)
