### Fixed

- A gate tick no longer ends `ERROR` on one dropped connection: shipmill's `git fetch` and `git ls-remote` run once more after 5 s when git reports a transient network failure (an unresolved host, a reset, refused, or timed-out connection, the remote hanging up, a 5xx), and still fail at once on refused auth or a missing ref, as `docs/retry-policy.md` says; the page now also says what a gate does when `uvx` can't reach the package index (#2491)
