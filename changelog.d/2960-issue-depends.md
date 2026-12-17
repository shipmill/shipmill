### Changed

- An issue's link no longer writes a `Depends on` line: `shipmill link` writes the blocked-by relation alone, and where the forge refuses it records the wait as the `item depends=` pair on shipmill's own issue or as the App's `waits-on` comment, posted through `shipmill wait`, on a person's issue; `shipmill unlink` takes that record off, `chains.py show` drops its `MALFORMED_DEPENDS` column and the `--json` rows' `malformed` key, and `shipmill link --migrate` is gone (#2960)
