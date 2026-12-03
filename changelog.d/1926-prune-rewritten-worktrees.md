### Fixed

- `shipmill worktrees --prune` no longer keeps for good a clean worktree whose branch was rewritten after it committed before its pull request merged: such a worktree loses its directory and keeps its local branch, its note naming the commits not proven landed; one with uncommitted changes, an open pull request, or a live session stays kept (#1926)
