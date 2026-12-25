### Fixed

- `shipmill gh` as the App: a merge or a direct write to the default branch is refused unless it passes the merge's checks, and so are a direct write to a `release/` branch and a call that can't be read for certain. The refusal comes before any token and names `shipmill gh pr merge`. Under `--product` they are refused too. Reads, writes to other branches of the repository and all other writes run as before, and a release's own commit doesn't go through `shipmill gh` (#3589)
