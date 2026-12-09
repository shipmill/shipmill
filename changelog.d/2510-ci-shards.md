### Changed

- CI: the suite runs as 4 groups at once, `check` holding the first beside the lint and type check and `pytest-2` to `pytest-4` the rest, chosen by a new `pytest --shard N/M` option, with xdist's `worksteal` scheduling, and a newer push to a pull request cancels its older run (#2510)
