### Added

- `shipmill gate` hands an idle subject that names nothing to wait on once more after `[agents] idle_days` (default 3, 0 never): its new hand records `"wake": "idle"` in `handed.json` and is never due again until the subject changes, and the session's prompt names it with `, idle <n> d` and a line asking it to act, post its hold with the waits-on marker, or ask one needs-decision question; the gate itself writes nothing on GitHub to wake it (spec 092) (#1657)
