### Changed

- `shipmill gate`: a tick reads `.github/shipmill.toml` once, from git at the landing branch it has current, writes it to `config.toml` in its state directory, and hands it to the walk's `watch_state.py` runs with the new `--config FILE`, which read it in place of the checkout's and pass it on to `intake_state.py --config`, whose copy of the direction then takes it instead of reading the config at `origin/HEAD` from git; a missing or malformed `--config` file exits 2, and a session's own run, without the flag, reads the checkout's config as before (#2502)
