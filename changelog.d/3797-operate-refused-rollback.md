### Fixed

- `shipmill operate`: when GitHub refuses to start a tag environment's rollback, the incident now opens as failing and names GitHub's error, for failed health checks and for answers that differ; every environment is reported, the run exits 2, and no later run tries the rollback again. Before, no incident opened and the run stopped there on every pass (#3797)
- `shipmill operate`: one environment that can't be read, or that an error stops, no longer ends the pass for the others. It is reported with its error, nothing is promoted from it or to it, the others get their checks, promotions, rollbacks and incidents, and the run still exits 2, now naming the environment. The error is on the report's last lines rather than on stderr, and `--json` gains `failed` (#3798)
