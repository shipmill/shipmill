### Changed

- `shipmill` with no command, an unknown command, an option it doesn't have or the dropped `queue` answers with the refusal object every moved command prints, exit 2, and `shipmill --help` lists every command in one list with its line; none of these, nor `--version`, loads the old CLI, and `python -m shipmill` answers as `shipmill` does (S-175-29, #3712)

### Fixed

- Triage: a release proposal issue that the release workflow closed itself no longer reads `SUSPECT_CLOSE` among the recent closes (S-175-28, #3057)
