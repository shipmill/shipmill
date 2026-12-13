### Changed

- github-issue-resolve and the implementer brief tell a session to open its pull request with the `Shipmill-Session:` and `Shipmill-Origin:` lines (a person's session writes `${CLAUDE_SESSION_ID}` with `steered`; in a gate session shipmill gh writes them), and github-ship-watch names Merges by origin among metrics.py's measures (spec 119) (#2206)
