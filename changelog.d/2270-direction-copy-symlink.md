### Fixed

- `intake_state.py` keeps a symlinked file under `docs/product/` a symlink when it copies the direction from origin/HEAD, so a moved section kept as a link reads there as it does in the checkout instead of malformed; a file whose path reaches such a link, or leaves the copy's folder, exits 2 naming it instead of being written outside the copy (#2270)
