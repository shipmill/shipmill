### Changed

- `script metrics` and `script trends` print JSON when stdout is not a terminal, or a line per measure or series with `--text`, and a failure is JSON on stdout with its refusals, still exit 2. Each measure's JSON gains `detail`, and always holds its own counts, zero or null with no data; `--markdown` stays. `metrics.py` and `trends.py` run the commands with the same arguments, but no script can load them for their names (#3366)
- `script trends` reads the whole config strictly, as every moved command does: a key a release took out, such as `[notices]` or `[agents] notify`, is refused by name until `shipmill upgrade` removes it, and with `[trends]` set the watch's full report stops on it too (#3366)

### Fixed

- `script metrics` counts only a pull request merged into the repo's default branch as a merge, so a stacked pull request merged into the branch below it no longer counts twice (#2750)
