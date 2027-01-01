### Added

- `shipmill factory --json` names the folder the gate's launchd job runs in as the gate check's `checkout`, read from the job's own definition (its `--repo`, else its WorkingDirectory), for the states `on`, `off`, `failing` and `stalled`, and null for `missing` or where no launchd job is read; the text line is unchanged (#3966)
