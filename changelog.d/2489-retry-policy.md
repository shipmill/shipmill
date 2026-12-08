### Added

- `docs/retry-policy.md`: one retry policy for every command, tick, and session, with the failure classes by operation kind, the retries, waits and longest wait for each, what follows when they run out, how a session's end maps to a pause or backoff, and where each rule is built, each gap linking its issue; D-155 makes it binding, and the gate walk, install, README, the skills, and `shipmill.gh_call` point at it (#2489)
