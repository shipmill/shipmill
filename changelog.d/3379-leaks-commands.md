### Changed

- `leaks check` and `leaks push` print JSON on stdout when it is not a terminal, and a check that couldn't run is JSON there too. A finding is `ok: true` with `outcome: found`, still exit 2; `--text` prints the refusal or the warnings as before, now on stdout. The delivery hook reads the JSON, and still reads an older version's text (#3379)

### Fixed

- The leak check prints `…` for a secret in the place a finding names, such as a file's path or the name `--field` gives, and `leaks check` and `leaks push` do the same in the text of an error, such as a ref that doesn't exist (#3379)
