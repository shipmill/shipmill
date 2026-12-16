### Changed

- shipmill's own `.github/shipmill.toml` sets `[agents] fanout_usage = 80`, so its sessions dispatch one agent at a time once a usage window reaches 80% (spec 157, S-157-10) (#2881)
