### Changed

- `readings record` and `readings show` print one flat JSON object unless stdout is a terminal or `--text` is given. `readings record` gives `ok`, `command`, `item`, `comment`, `dry_run`, `label_removed`, `already`, `lines`, `of`, `replaced` and `dropped`, where `--json` gave `operation` and `result`; `readings show` adds `ok` and `command` to its `item` and `texts`. A refusal is the object every moved command prints, and it exits 2 (S-171-1, S-171-23, #3521)
- `readings record` writes only the readings comments that change: the same reading again writes nothing and says `already` (#3521)

### Fixed

- A readings comment counts in the hold rules only from the App or, where no App is set, a trusted author, so an outsider's can no longer hold an item or undo a reading (#3015)
- `readings record` stopped between two comments exits 2 with `written`, the URLs of those it wrote, and the same command again makes the writes that are left (S-171-3, #3521)
- `readings record` and `readings show` refuse a page of comments that names no next cursor, where they read the first page again without end (#3521)
