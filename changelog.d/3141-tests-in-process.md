### Changed

- The test suite parses `src/shipmill` once per worker for more of its whole-package scans: the item graph, items show, take, model, dropped-command, label and state-dir scans read the cached tree in `tests/source_tree.py`, which now also lists `skills/` and all of `src/` once, over the same files as before (#3141)
