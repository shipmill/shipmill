### Changed

- A `shipmill gate` tick fetches the default branch at most once, shared by the refresh, the walk's `watch_state.py` runs (new `--fetched <branch>`), the sweep's config reads, the prune, and the catch-up, and not at all when the pre-check saw its head unmoved; `origin`'s default branch is asked with `git ls-remote` once a tick, and the catch-up fast-forwards from `origin/<branch>` with `git update-ref` or `git merge --ff-only` instead of a fetch or a pull (D-158) (#2502)
