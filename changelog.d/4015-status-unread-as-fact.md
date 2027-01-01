### Changed

- `shipmill status --json` says what it didn't read instead of a value that reads as a fact (#4015): a goal's `open_work` has `unread`, the open items whose goals no read says, and is null when it knows the goals of none; an item in `waits_on_others` no longer waits on `nothing` but on `person_takes_up`, or on the next stable release when it was postponed with no condition and the repository releases, and each has `frees`, how many items wait behind it; a standing measure with no measure to read is `unmeasured`, no longer `held`

### Fixed

- `shipmill status` dates a question by the gate's own record when the item cache has no time of it, and `skipped` says how many questions have no date (#4015)
