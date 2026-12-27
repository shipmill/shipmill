### Fixed

- Gate: a session that ends because Claude's API can't be reached (`api_error: "connection_failed"`, or a text with `ENOTFOUND`) reads `network`, not `error`: the host pauses until GitHub answers, and the end counts no attempt (#3719)
