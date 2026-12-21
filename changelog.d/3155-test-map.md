### Added

- shipmill's own test suite records a test map under `pytest --test-map-build <dir>`: each process writes a part naming, for every test, the functions it ran (by coverage.py's per-test contexts, reduced to the innermost `def`), the checkout paths it opened, the folders it listed, and whether it spawned Python or ran `git` on the checkout, with what a test module's collection and a shared fixture ran given to the tests they serve; without the option nothing of coverage.py is imported (spec 164) (#3155)
