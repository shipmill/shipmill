### Fixed

- The gate's command tests no longer leave stand-in `claude -p` sessions running after they end: a `worlds` fixture ends every test `World` and waits for its sessions to exit whatever the test's outcome, and a stand-in session ends by itself after a deadline of its own, 10 minutes by default (#4018)
