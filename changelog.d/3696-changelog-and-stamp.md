### Changed

- v2: `notes` and `sync` run from v2's commands, and `prepare` and `land` take the changelog, its fragments and stamping from v2's modules (spec 174). Stamping works out every edit first, so a changelog it refuses, or a version line it doesn't find exactly once, leaves the CHANGELOG, the fragments and the version files as they were. `notes` and `sync` take `--json`, work from a subfolder of the checkout, and read the config strictly: a key shipmill no longer reads stops them with exit 2 (#3696)
