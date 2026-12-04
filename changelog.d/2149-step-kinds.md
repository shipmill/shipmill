### Added

- `queue --json` and `status --item --json` carry `step_kind` on every condition and on each item's record: the kind of the step that clears it, one of `decide`, `accept`, `land`, `build`, `intake`, `triage` or `person`, or `null` for an item that waits on an event or that the gate's record holds. The schema stays 1 and the text of both commands is unchanged (spec 117, #2149)
