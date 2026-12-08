### Added

- `shipmill doctor` FAILs a `ci` row in a repository whose `.github/shipmill.toml` has `[agents]` when no workflow under `.github/workflows/` runs on `pull_request`, `pull_request_target`, or `merge_group`, naming the fix: a pull-request CI workflow, on a self-hosted runner for a private repository; `shipmill-setup` names that step and doesn't count the agent side connected until it passes (#2269)
