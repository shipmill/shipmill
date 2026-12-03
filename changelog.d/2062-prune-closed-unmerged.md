### Fixed

- `shipmill worktrees --prune` no longer keeps for good a clean worktree whose pull request closed unmerged: it loses its directory and keeps its local branch, the only copy of its commits, its note naming them; one with uncommitted changes, an open or reopened pull request, or a live session stays kept, and the closed pull requests come in the same GraphQL read as the merged ones (#2062)
