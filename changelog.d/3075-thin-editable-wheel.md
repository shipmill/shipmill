### Fixed

- An editable install of shipmill (each worktree's `uv run` or `uv sync`) builds a wheel of a few kilobytes instead of 2.2 MB: the skills, the plugin manifest and `land.yml` go into the published wheel only, through a build hook, since an editable install reads them from the checkout. uv keeps every worktree's editable build in its cache for good, so thousands of agent worktrees had left gigabytes there; `uv cache clean shipmill`, run while no shipmill process is active, removes the copies already in a cache (#3075)
