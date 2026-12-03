### Changed

- Spec 103 (a gate session starts from the gate's read) has the prompt's `watch_state.py --snapshot` line carry the flags the snapshot was read with, each shell-quoted, so a headless gate's session reads from the snapshot instead of always falling back; S-103-13 is amended and S-103-23 added, both on #1994 (#1994)
