### Breaking

- `shipmill status --json` says what it didn't read instead of a value that reads as a fact (#4015): an item in `waits_on_others` no longer waits on `nothing` but on `person_takes_up`, or on the next stable release when it was postponed with no condition and the repository releases; a standing measure with no measure to read is `unmeasured`, no longer `held`; and a goal's `open_work` is null when the open items weren't read or the goals of none are known, never a count of 0

### Changed

- `shipmill status --json` gives a goal's `open_work` the field `unread`, how many open items its count may miss since no read says their goals, and each item of `waits_on_others` the field `frees`, how many items wait behind it (#4015)

### Fixed

- `shipmill status` dates a question by the gate's own record when the item cache has no time of it, and `skipped` says how many questions have no date (#4015)
