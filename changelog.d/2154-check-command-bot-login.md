### Fixed

- A check issue's `## Check` that runs `triage_state.py`, `intake_state.py`, `watch_state.py` or `upstream_state.py` now writes `--bot-login '<slug>[bot]'` in its command when the repo sets `[agents] app_id`, so the check shows the App's verdicts it describes (#2154)
