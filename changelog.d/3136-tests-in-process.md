### Changed

- The changelog_guard.py and intake_state.py outcome tests and the `shipmill state`/`script` command tests run their cases in the test's own process, through the package function each shim calls, keeping each script's `--help` and run-as-a-program cases as processes for the shim and its guard (#3136)
