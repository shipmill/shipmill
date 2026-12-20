### Changed

- The github-ship-watch skill maps each question about an item to its call: `items show N --view take`, `waits`, `waited-by`, `members`, or the whole `tree`, and `gate <owner/name> --dry-run --walk` (with `--view tier` for the take order) for who holds what; it says `--fresh` is a person's debugging read and `--view` cuts the answer's size, not its reads, and that the answer is one typed graph, not fields picked out of `--json` or a `gh pr list` by hand (#3233)
