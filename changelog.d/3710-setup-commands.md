### Changed

- v2: `shipmill init`, `app-create`, `app-install` and `launchd` run on the v2 packages, and `shipmill.init`, `shipmill.land_job`, `shipmill.ticks`, `shipmill.app_create`, `shipmill.app_install` and `shipmill.launchd` are gone. Off a terminal each prints JSON, with `--text` for the lines, and a refusal as an object; `launchd --print` still prints the bare plist. `app-create` and `app-install` write what happens on the way to stderr and their answer to stdout. Off a terminal, `app-create` without `--owner` is refused when you administer more than one account, instead of taking your personal one. `init` needs a git checkout and writes at its top folder (#3710)

### Fixed

- `shipmill-setup` passes the self-hosted runner you chose to `init --operate` too (#2717)

### Removed

- `shipmill launchd --every`, which spec 138 left accepted and ignored: it is refused. `shipmill gate --every` still takes the flag, so an installed job keeps running (#3710)
