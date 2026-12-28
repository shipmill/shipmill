### Added

- `shipmill upgrade` offers `workflows-major` from a shipmill whose major version is above the one a repository's workflows pin: it moves the `uses:` lines of shipmill's workflows to that major version, writes a local land job anew, and changes nothing else. No 0.x release offers it (#3707)

### Changed

- v2: `shipmill upgrade` and `shipmill merge-checks` run on the v2 packages, and `shipmill.upgrades`, `shipmill.merge_checks`, `shipmill.landing` and `shipmill.deploy_runner` are gone. Off a terminal both print JSON, with `--text` for the lines: `upgrade --json` prints an object with the list under `upgrades`. `upgrade --propose` still prints lines everywhere, so the release summary keeps them, and now runs only in a GitHub Actions job with `GH_TOKEN` set, refusing an agent's session. An issue it opens shows in the item cache at once (#3707)
