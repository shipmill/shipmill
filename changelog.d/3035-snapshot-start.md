### Fixed

- `state watch --snapshot` takes the gate's snapshot when a row carries start holds, so a gate session no longer reads the whole state again (#3035)
