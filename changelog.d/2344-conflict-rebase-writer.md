### Changed

- Where app-writes is on, the delivery hook refuses `git rebase --continue` while a rebase stopped with a change not yet committed, such as a resolved conflict, and names `git commit -C REBASE_HEAD --trailer "Shipmill-Session: <id>"` then `git rebase --continue` (`--skip` under the apply backend), so the session that resolved a conflict reads as a writer of the head and its own review record reads UNREVIEWED (D-150) (#2344)
