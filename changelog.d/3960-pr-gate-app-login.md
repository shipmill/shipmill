### Changed

- `script pr-gate` run without `--bot-login` in a repo whose config at the default branch sets `[agents] app_id` takes the App's login from it, so the App's relayed answers count; where that login can't be read it exits 2 naming `--bot-login '<slug>[bot]'` instead of reading on without them (#3960)
