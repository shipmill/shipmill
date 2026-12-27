### Changed

- v2: `shipmill downstream start` and `shipmill downstream collect` run on the v2 packages, and `shipmill.downstream` is gone. They write their checks with the workflow's own token through a writer of their own, so they now run only in a GitHub Actions job with `GH_TOKEN` set, and refuse an agent's session. `downstream.yml` calls them as before. When the pull request's head has moved, the line that says so is on stdout, still with exit 1 (#3695)
