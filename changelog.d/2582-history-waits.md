### Added

- `shipmill history --waits` prints, per gate, how long each ready item waited for its session (count, nearest-rank p50 and p90, max, count by the read that gave the ready time, then one line per wait) and the sessions running at once (the peak and the time at each count), with `--json` and `--fleet` forms; `--until WHEN` ends the window of every `history` form, and `--until` or `--waits` with `--chart` is refused (#2582)
