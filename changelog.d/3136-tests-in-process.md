### Changed

- The triage rule, chains, tier 6 patch and coordinator tests, and the transient-read rerun tests of every script family and of the package, run their cases in process, with a no-op pause in place of the real five-second wait before a rerun; `gh_call.executing` and `GhCli` take that pause, the real sleep by default (#3136)
