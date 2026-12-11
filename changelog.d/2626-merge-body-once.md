### Fixed

- A credited `shipmill gh pr merge --squash` or `--merge` whose default body already names every decider reads the repo's commit-message setting and the pull request's commits once, not twice, to write the merge's origin lines (#2626)
