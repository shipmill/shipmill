### Fixed

- The watch's CHAIN_CYCLE, CHAIN_STALLED, CHAIN_UNREADABLE, UPSTREAM_UNREADABLE and DRIFT rows name the pinned CLI in their fix (`uvx shipmill==<version> script chains show ...`, `state upstream <repo>`, `script trends <repo> --repo-dir .`) instead of `uv run --no-project python <path>` into the checkout or uv cache that ran the watch, so the report `status` keeps prints a command that still works from another checkout or after that one is gone (#3921)
