### Changed

- `shipmill gate` reads the checkout's git common dir once per tick instead of on every state-folder access, so a tick no longer starts a `git rev-parse --git-common-dir` process for each read or write of its state (#2512)
