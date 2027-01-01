### Changed

- In a headless gate session, the delivery hook now refuses the session's own `git commit` and its own `git switch` or `checkout` to a branch in the gate's checkout, and names a worktree of its own instead (`git worktree add tmp/<name> origin/main`); `switch --detach`, a checkout of a commit, file restores, and every read still pass, so a gate session can no longer leave the checkout on a branch that every later tick refuses (D-264, superseding D-155) (#3955)
