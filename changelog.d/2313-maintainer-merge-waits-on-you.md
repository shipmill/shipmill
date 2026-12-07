### Fixed

- A pull request parked for the maintainer's merge (labelled `role:maintainer` and assigned the maintainer, so the watch lists it as WITH_PERSON) reads under `waits on you` in `status --item`, `status --summary` and `queue`, with the merge as its clear, instead of `needs attention` because the gate once handed it to a session that wrote nothing on it (#2313)
