### Added

- The test-map workflow, `.github/workflows/test-map.yml`, builds the test map on every push to main and by hand: the full suite in 4 shards under `--test-map-build` with `COVERAGE_CORE=ctrace`, its parts combined by `python -m tests.testmap combine` into `test-map.json.gz` and saved to the actions cache under `test-map-v<format>-<sha>`; a shard passes on pytest's exit 0 or 1 and fails on any other, and the combine fails on a missing or mismatched part, spec 164 (#3156)
