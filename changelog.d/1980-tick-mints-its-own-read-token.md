### Fixed

- Gate: every tick mints its own read token at its first GitHub read instead of reusing a cached one with 10 minutes left, so a tick of 20 minutes or more no longer fails with `Bad credentials` when the token expires partway; a person's read command keeps the 10-minute reuse (S-093-6, #1980)
