### Changed

- The test suite runs fewer processes: the triage_state, decisions, shipped, landed, chains, suite_lock and pr_gate failure cases, the CLI's upgrade refusals and `--help` cases and the scripts loaded by path run in process; `triage_state`'s main takes the checkout it reads (`cwd=`) and what runs its gh (`execute=`), `landed` and `decisions` take `cwd=`, and `gh_call.executing` places a runner for every gh call, each defaulting to the real one (#3141)
