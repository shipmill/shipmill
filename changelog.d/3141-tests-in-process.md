### Changed

- The test suite runs fewer processes: the config refusal tables' process twins are gone, the whole-package scans share one parse of `src/shipmill`, `pr_gate`'s retry wait can be passed in (`pause=`, the real sleep by default) so its failure cases run in process, and the shard and eval-scaffold tests run their setup once (#3141)
