### Changed

- Tests copy a repo built once per session instead of running `git init` and its commits for each test, in the shared `checkout` helper and in the lanes, land-as-App, headless gate, PR origin, and rebase-conflict modules (#3137)
