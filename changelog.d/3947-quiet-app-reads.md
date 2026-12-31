### Changed

- `shipmill status`, `shipmill goals report` and `shipmill product plans` print no `reads as app <app_id>` line on stderr when their reads went as the App, so a normal run's stderr no longer lands above the JSON. `reads as host: <why>` stays as a warning when `[agents] app_id` is set and the reads fell back to your `gh` login (#3947)
