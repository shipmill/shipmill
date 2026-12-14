### Changed

- `status --item N` reads the item from the gate's listing, `gate --dry-run --walk --json` run in the checkout `queue` would choose: it prints a `walk:` line with the walk's status, reason, and holder, and a pull request's `verdict:` with pr_gate.py's lines; its `--json` is schema 2, with `walk`, `reason`, `until`, `session`, `holder`, `verdict`, `verdict_error`, `checkout`, and `walk_error`, and without `via`, `why`, and `clears`; and the `merge:` row reads the verdict to tell an ask zone that holds the merge from one that doesn't (spec 141, #2852)
