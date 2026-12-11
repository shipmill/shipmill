### Added

- `shipmill gate` names the open issues its walk can't take: a QUIET or UNCHANGED decision line ends with `waiting: 2 on you (#12, #15), 1 blocked`, `tick.json` and `--json` carry `not_taken` with each issue's state, holder, and step, and every walk's `ticks.jsonl` line keeps the rows it read and that list (its first 50 issues). The list is the newest tier 6 read's, kept in `snapshot.json`, so a tick that skips tiers 4 and 6 says how old it is (`waiting, read 3 h ago: ...`) and makes no GitHub read for it; it never decides a hand (#2486)
