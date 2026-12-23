### Fixed

- Gate: a pull request whose question was answered while the asking session still ran is handed again on the next tick, not after `retry_hours`, when the answer had already taken the `needs-decision` label off (#1447)
