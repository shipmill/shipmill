### Changed

- The specs.py, test_proof.py and watch_state.py tests run their cases in the test's own process, through the package function each shim calls, keeping each script's process cases for the shim and its guard: `specs.main` and `test_proof.main` take the folder they read, and `watch.main` the home folder and the working folder, each this process's by default, so the seven modules' test seconds fall from 104 to 63 (#3136)
