### Fixed

- `intake_state.py` keeps a symlinked file under `docs/product/` a symlink when it copies the direction from origin/HEAD, so a moved section kept as a link reads there as it does in the checkout instead of malformed (#2270)
