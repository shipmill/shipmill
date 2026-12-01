### Added

- Status: `shipmill status --item` on an issue prints a `pr:` line for each open pull request that closes it, with its title, its checks (`passing`, `failing: <names>`, `pending: <names>`, or `none`), and its mergeability from `mergeStateStatus`, all from the item's one GraphQL read, with no `gh pr view` (#1985)
