### Changed

- `shipmill script landed` prints one JSON object off a terminal: `landed`, and each commit's `commit`, `subject`, `fate` and `copy`; `--text` prints the lines it printed before. It still exits 1 when a commit didn't land, and a git failure now exits 2, never 1. `shipmill marker render` prints its pair as before, and takes `--json` (spec 171) (#3520)
