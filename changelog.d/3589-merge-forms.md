### Fixed

- `shipmill gh` as the App: a merge or a direct write to the default branch is refused unless it passes the merge's checks, and so are a direct write to a `release/` branch, a change of which branch is the default, and a call that can't be read for certain. The refusal names `shipmill gh pr merge` and comes before any token, except where only the pull request tells the branch: that takes one read. Under `--product` they are refused too. Reads and all other writes run as before, and a release's own commit doesn't go through `shipmill gh` (#3589)
