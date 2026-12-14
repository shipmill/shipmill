### Added

- `chains.py show --json`, `impact --json`, `stalled --json` and `path --json` give each row the item's `kind` (`issue`, `pull`, or null for an unreadable item) and `trusted` (false for an item, issue or pull request, whose author `--trusted-only` doesn't trust, null for an unreadable one, else true), so an outsider's issue reads kind `issue` as `shipmill status --item` does; every other key, the table lines and the exit codes are as before, and the chain walk reads references and kinds as the domain model's `ItemRef` and `Kind` (spec 153) (#2835)
