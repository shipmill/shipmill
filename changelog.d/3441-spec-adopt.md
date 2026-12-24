### Added

- CLI: `shipmill spec adopt <PR> [--dry-run]` names the feature issue of a spec pull request the App opened before the `item spec_for=` pair existed. It checks the pull request, its spec and the issue, then writes the pair into the body, so the thread, the approval and the reviews stay (#3441)

### Fixed

- Merge gate: `SPEC_NO_ISSUE` on shipmill's own pull request body names `shipmill spec adopt`, not `readings record`, which always refuses that body, so an approved spec pull request from before the pair can land (#3441)
