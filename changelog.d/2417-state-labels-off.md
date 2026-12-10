### Changed

- shipmill's own repository turns `[agents] state_labels` off again: since the gate, `queue` and `status` read the repo's facts in every repo (spec 131), the key only drove the display-only label reconcile, whose writes made each sweep hand idle items again (#2417)
