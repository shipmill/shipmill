### Fixed

- Parallel tick reads no longer fail with `FileNotFoundError` writing the `gh` shim, and the GitHub ledger no longer reports itself unusable when threads of one process save a record at once: each write now goes through a temporary file of its own instead of one per process (#2235)
