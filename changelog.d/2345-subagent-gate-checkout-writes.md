### Fixed

- In a headless gate session, the delivery hook refuses a subagent's git write (switch, checkout, commit, cherry-pick, push, reset, rebase, merge, pull, revert, am, restore) in the gate session's own checkout, and tells it to leave that checkout alone so a fresh agent does the work in its own worktree; the gate session itself, a subagent's own worktree, and git reads are unchanged (D-155) (#2345)
