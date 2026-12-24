### Changed

- shipmill's own CI runs a pull request's tests from the test map: `check` and `pytest-2` to `pytest-4` restore the newest map and pass `--test-map-select` on a pull request alone, while a push to main, a run by hand and a release's call still run the full suite; on a push to main, a pytest job that failed names each failed test the selection would have left out (`selection miss: <test id>`) from the map saved for the commit's parent (spec 164) (#3158)
