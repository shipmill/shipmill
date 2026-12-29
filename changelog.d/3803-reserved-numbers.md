### Added

- `script decisions add`, `script specs new`, `product add` and `review add-rule` reserve their number on GitHub, as the ref `refs/shipmill/ids/<prefix>-<n>`, before they write their file, so two branches never take the same one; their result says `reserved`. They now need a GitHub origin and an identity that may write, and exit 2 without them; `--unreserved` counts the number from the checkout alone, as before (#3803)
- `script ids reserve <id>...` reserves numbers already written, such as a fork's (#3803)
- `script ids check [--base <ref>]` exits 1 naming each number a change adds that nobody reserved; add it to your CI, with the whole history checked out (`fetch-depth: 0`) and `--base` where the default branch is not `main` (#3803)

### Changed

- `script decisions check` accepts a gap and ids out of order, and refuses an id that is there twice (#3803)
