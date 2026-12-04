### Added

- Spec 117 sets how each open issue and pull request carries its state as labels: `holder:<holder>` in `queue`'s terms, `step:<kind>` for the kind of its next step, and `zone:<id>` for an open question, written by `shipmill labels`, by the gate's tick on the items somebody changed, and by the moves that change the state, behind `[agents] state_labels` (default false, nothing changes without it) (#2147)
