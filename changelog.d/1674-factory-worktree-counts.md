### Changed

- `shipmill factory`'s worktrees row is one line of counts: removable, kept, and of the kept shipmill worktrees those with commits not landed, with uncommitted changes, and over 7 days old, with one fix pointing at `shipmill worktrees` instead of a line and a fix per stale worktree; `--json` carries the counts in the check's value and the one fix in its fixes (#1674)
