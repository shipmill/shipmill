### Fixed

- `shipmill items show N` names the pull request that closed an issue in `detail.closed.by`: the item cache's read of an issue now asks GitHub for its last close event and its closer, which it never did, so `by` was always null (#4076)
