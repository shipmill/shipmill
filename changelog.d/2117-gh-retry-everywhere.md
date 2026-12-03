### Fixed

- A transient GitHub error (a 5xx, a timeout, a cut connection) on a `gh` read in any of shipmill's scripts, child scripts such as `intake_state.py --plans` included, is run once more after 5 seconds instead of ending the gate's tick with ERROR: every skill script and the package now run `gh` through one module, `skills/github-ship-watch/scripts/gh_call.py`, which holds the rerun `watch_state.py` and `status.py` kept to themselves; a mutation is still never run twice (#2117)
