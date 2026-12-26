### Changed

- `shipmill worktrees` prints JSON off a terminal without `--json`, and a table on one or with `--text`; its JSON gains `ok` and `command` beside `worktrees`, and a failure, `--dry-run` without `--prune` included, is a JSON refusal on stdout with exit 2, no longer a line on stderr. Its verdicts, reasons and removals are unchanged (#3615)
