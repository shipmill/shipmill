### Changed

- A gate sweeps at its repo's phase points, once per `sweep_hours` at a time its repo's name sets, so the gates of one host no longer sweep together; a failed sweep keeps `sweep.json`, writes `sweep-failed.json`, and backs off (none after one failure, 30 minutes after two, doubling up to `sweep_hours`), and a tick that skips a due sweep for it says until when in its line and in `--json`'s `walk.sweep_backoff` (#1933)
