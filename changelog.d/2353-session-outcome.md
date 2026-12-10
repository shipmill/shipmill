### Added

- Spec 134: a session that leaves its subject unmoved ends with an outcome marker in its status comment (`waits-on owner/repo#N`, `held <clause>`, or `nothing`), written by `shipmill gh ... comment --status --outcome`; the gate wakes the hand from it (the item changing, the start predicate clause clearing, or a change then `idle_days`), `handed.json` drops `idle` and `waits`, `outcomes.json` caches the markers read, and an unparsable one is a `shipmill doctor` FAIL (#2353)
