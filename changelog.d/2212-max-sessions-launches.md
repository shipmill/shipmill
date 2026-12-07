### Added

- `shipmill gate` runs up to `[agents] max_sessions` headless sessions at once: at the cap a tick decides RUNNING naming each live session and makes no change check; under it the walk holds as many untaken items as there is room and the tick starts one session per item in walk order, each claimed and recorded in `handed.json` before it starts, one subject each, never handing a live session's work again; at the default of 1 nothing changes (#2212)
