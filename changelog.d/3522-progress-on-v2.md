### Changed
- `shipmill progress --json` prints one flat object: `ok`, `command`, `item`, `comment`, `dry_run`, `label_removed`, `already`, `lines` and `created`, where it nested them under `result` and named the command `operation`. `shipmill gh issue|pr comment <n> --status` runs the same operation and prints the comment's URL, where it printed GitHub's whole answer (#3522)
