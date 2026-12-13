### Added

- `shipmill spec open` and `shipmill revert open` open their pull request with its `Shipmill-Session:` and `Shipmill-Origin:` lines: in a gate session the gate's, from `SHIPMILL_SESSION`, and elsewhere from a new `--session <uuid|none>` (`steered` for a session's id, `hand` for `none`); outside a gate session without it they exit 2 before any push or write (#2205)
