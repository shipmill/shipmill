### Changed

- `shipmill review history` prints one JSON object with `ok` and `command` when stdout is not a terminal, or with `--json`; a script that reads its text adds `--text`. The items and their keys are the same. A refusal is an object on stdout, still exit 2. It reads `.github/shipmill.toml` strictly, so a key `shipmill upgrade` removes, such as `[agents] notify` or `remind_hours`, is refused (spec 169, S-169-38) (#3418)
