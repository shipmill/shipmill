### Fixed

- Gate: emptying `tmp/` before a headless launch keeps a worktree at any depth under it with its files, not only one on the first level; `tmp/reviews/pr-1` was deleted with its uncommitted work (#3836)
