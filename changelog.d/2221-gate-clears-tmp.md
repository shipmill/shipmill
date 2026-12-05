### Changed

- A headless `shipmill gate` empties its checkout's `tmp/` before it launches a session, while no session of the gate runs, so the comment drafts sessions can't remove no longer pile up; a session's worktree there stays for the prune, and a symlink is removed without touching its target (#2221)
