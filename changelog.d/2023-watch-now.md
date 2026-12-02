### Fixed

- `watch_state.py` takes `--now`, an ISO-8601 time in UTC that replaces the wall clock in every mode, so the tests comparing a full report with an `--item` or `--open-items` run no longer fail when the runs straddle an item's age turning over (#2023)
