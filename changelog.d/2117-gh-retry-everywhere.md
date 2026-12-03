### Fixed

- A transient GitHub error (a 5xx, a timeout, a cut connection) on a `gh` read in any of shipmill's scripts, child scripts such as `intake_state.py --plans` included, is run once more after a pause instead of ending the gate's tick, through one module every script calls `gh` through; a read held by a rate limit waits as GitHub's `Retry-After` or `X-RateLimit-Reset` says, up to a minute, and a longer wait fails naming it; a mutation is never rerun (#2117)
