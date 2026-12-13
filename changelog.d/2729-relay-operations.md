### Added

- `--json` on `shipmill decision answer`, `decision note`, `goal-plan answer`, `project` and `opportunity`: one JSON object on stdout, the result (`comment`, `dry_run`, `label_removed`) or every refusal at once, each with a stable `code`, its `rule`, the `fix` command and who takes the `next` step, and `written` when a step after the relay failed (spec 143) (#2729)
- `shipmill decision veto <n> --by <login> [--text "<what instead>"]` relays the maintainer's veto of a decision taken at notify, read back as their veto first (D-103, spec 143) (#2729)

### Changed

- `shipmill gh` refuses a relay posted by hand (`Decision by ...` with an answer line) with `RELAY_BY_OPERATION` before any read, naming the command that writes it; a veto relay after a decided marker still posts (D-120), and one under a question alone is refused (#2729)
- A relay command's refusal line starts with its code (`shipmill: NOT_MAINTAINER: ...`), and `decision answer` reports a `--by` that isn't the maintainer and a missing question together (#2729)
