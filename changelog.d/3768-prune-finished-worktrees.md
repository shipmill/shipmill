### Fixed

- `shipmill worktrees --prune` no longer keeps a finished agent worktree for its first day once its pull request merged or closed and the session that started its subagent exited, and removes a clean detached baseline checkout at a landed commit together with the worktree around it, instead of keeping both for good (D-246) (#3768)
