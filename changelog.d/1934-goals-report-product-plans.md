### Added

- `shipmill goals report <owner/repo>` prints spec 027's goal report, as the wheel's `retro.py gather --goals --json` prints it, and `shipmill product plans <owner/repo>` the plan and goal rows, as its `intake_state.py --plans --goals --json` prints them; each passes `--checkout` and its script's flags, and exits with the script's code, so a session or a `## Check` names no script path (spec 112) (#1934)
