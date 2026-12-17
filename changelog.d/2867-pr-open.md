### Added

- `shipmill pr open` opens an agent's pull request as an operation (spec 156): it takes the plan's lines as flags (`--serves`, `--files`, `--order`, `--proof`, `--kind`, `--tests-changed`), checks every rule before any write with the new codes `PLAN_INCOMPLETE`, `SERVES_UNLISTED`, `DIRECTION_UNREADABLE`, and `ORIGIN_SESSION`, composes the body with its `## Plan` section and origin lines, and opens the pull request as `shipmill gh pr create` writes it, printing one object with `--json` (#2867)
