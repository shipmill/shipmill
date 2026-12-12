### Added

- `shipmill history --follow` prints the history since `--since`, then each tick line and session end the journals gain, each once, as they come, a journal the retention step rewrote printing nothing again; `--json` prints one object per line and `--fleet` starts each line with its repo; it reads no GitHub, writes nothing, exits 0 on SIGINT or SIGTERM, and refuses `--chart`, `--waits` and `--until` (spec 138) (#2634)

### Changed

- `shipmill history`, its pause lines and `--waits` print every time in UTC, as the gate's log and decision text do, and `--since`/`--until` read `today` and `YYYY-MM-DD` as UTC midnight; `--json` keeps each time's offset, and `--chart` keeps the host's local zone and local midnight (spec 138) (#2634)
