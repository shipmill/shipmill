### Fixed

- `shipmill gate <owner/name> --dry-run --walk` prints its listing while a gate session runs: the dry run walks on past `RUNNING` to the open set, reads the running session's item as `running`, and still prints the `RUNNING` decision a real tick stops at; the real tick and a dry run without `--walk` stop at `RUNNING` as before (#3220)
