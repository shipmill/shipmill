### Changed

- `shipmill script plans check` and `items` print one JSON object when stdout is not a terminal, or with `--json`, and labelled text on one, or with `--text`: `check` an `outcome` (`well formed`, or `broken` with exit 2) and its `problems`, each a `file`, `line` and `rule`, instead of lines on stderr; `items` the `plan` and its `items`, which hold the fields each JSON line had. A check needs a direction that `shipmill product check` passes, and `items` counts an author with write access whose association reads NONE (D-223) (spec 169, S-169-27) (#3369)
