### Fixed

- A workflow's `on:` written as a block sequence at the key's own column (`on:` then `- pull_request`), which GitHub runs, reads its events as the indented list does, so merge-checks and doctor's `ci` row no longer read it as running on nothing; the sequence still ends at the next top-level key (#2471)
