### Changed

- `triage_state.py --json` gives a WITH_PERSON issue assigned to the resolved maintainer (the `--role maintainer=` logins or teams) the holder `maintainer`, not `people` (S-094-4), and `queue` and `status` read that field instead of deciding the holder themselves, so they agree with the gate's reading on every open issue (#2485)
