### Fixed

- github-pr-triage no longer fails a later session's review of a pull request with `fatal: refusing to fetch into branch 'refs/heads/review-N' checked out at <another agent worktree>`: the reviewer, verifier, and landing branches carry the first 8 characters of the session's id, `review-{N}-{session8}`, `review-{N}-{session8}-verify`, and `land-<N>-<session8>`, so no two sessions fetch into or reset one branch, and `shipmill worktrees --prune` reads the pull request's number from the new names as from the old ones (#2875)
