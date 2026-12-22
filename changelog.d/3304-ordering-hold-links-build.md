### Changed

- A session that leaves a handed build issue unstarted for an ordering rule of a merged spec the start predicate doesn't read now records the wait with `shipmill wait <left> --on <the build issue in progress>`, as the spec gate's "Dispatch the build" and both triage skills say, and the gate's walk ends an issue's hand once every item it depends on closed after the hand, so the left build is handed on the first walk after the build it waited on merges instead of a day later (spec 168) (#3304)
