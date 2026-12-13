### Added

- `shipmill spec open` and `shipmill revert open` open their pull request with its `Shipmill-Session:` and `Shipmill-Origin:` lines: in a gate session `shipmill gh` writes them, and elsewhere a new `--session <uuid|none>` names them (`steered` for a session's id, `hand` for `none`); outside a gate session without it they exit 2 before any push or write (#2205)
