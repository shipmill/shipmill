### Fixed

- `shipmill items show N`'s start predicate counts the agents' work alone against `[agents] wip`, as the triage read's `--wip` does (a person's issue in progress no longer counts), and its `conditions` name the items a holding start clause names (a blocker, a release hold) and no longer the pull requests that close the issue; D-207 records the `hold` clause (#3058)
