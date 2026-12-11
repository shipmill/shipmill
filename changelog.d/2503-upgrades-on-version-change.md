### Changed

- `shipmill gate` runs the config-upgrade proposal on the first tick after its version or the default branch's `.github/shipmill.toml` changed, and the App permission notice on the first tick after its version changed, each once, instead of on every sweep; `proposed.json` in the gate's state directory records what each last ran at, and a failed one runs again on the next sweep (D-171) (#2503)
