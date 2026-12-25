### Changed

- `shipmill claim` prints one flat JSON object unless stdout is a terminal or `--text` is given: `ok`, `command`, `item`, `outcome` (`claimed`, `released`, `not claimed`, `held` or `not ready`), `holder`, `until` and `take`, which `--build` fills. `claim --list` prints one object with the list under `claims`, where `--json` printed the bare list. The exit codes stay: 1 when another holder's claim is live or `--build` found the start held (#3523)
- `shipmill claim` reads `[agents] claim_minutes` from `origin/HEAD`'s config, not the working tree's, and refuses a config with a key shipmill doesn't declare or no longer reads (#3523)

### Fixed

- `shipmill claim` whose new ref GitHub created without answering reads as claimed, and any other failed claim names the `--holder` to run it again with, so a rerun never meets its own claim as another holder's (#3523)
- `github-issue-resolve` claims an issue with `--build` in a session the gate didn't start, and stops naming what holds it (#3217)
