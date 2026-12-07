### Fixed

- A gate session's `watch_state.py --snapshot` line now names the gate's repo, `watch_state.py <owner/repo> --snapshot <path> <flags>`, so it runs as written instead of exiting 2 with `the following arguments are required: repo` (#2124)
