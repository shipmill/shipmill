### Fixed

- The delivery hook refuses `git merge --continue` and `git cherry-pick --continue`, as it does `git rebase --continue`, while one stopped with a resolution not yet committed with the session's `Shipmill-Session:` trailer where app-writes is on, so the session that resolved the conflict reads as a writer of the head (D-150); it names the `git commit --no-edit --cleanup=strip --trailer ...` to run first, and reads a `GIT_DIR=` prefix on the command when it locates the git folder (#2405)
