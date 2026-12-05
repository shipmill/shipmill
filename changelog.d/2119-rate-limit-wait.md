### Changed

- A `gh api` read GitHub refuses for a rate limit now waits as its `Retry-After` or `X-RateLimit-Reset` header says, up to a minute, and runs once more, and a longer wait fails naming it (`rate limited: resets in <n> s`) instead of gh's bare error; single-page reads run with `--include` and take their status and headers from the response, their stdout unchanged (#2119)
