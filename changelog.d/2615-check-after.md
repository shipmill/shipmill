### Added

- `triage_state.py` reads a trusted check-after comment (`<!-- shipmill:check-after <YYYY-MM-DDTHH:MM:SSZ> -->`) on an issue whose `## Check` is due: until that time it reads BLOCKED `check waits until <time>`, not an action, and VERIFY_DUE after; an unreadable time adds `check-after unreadable` to the VERIFY_DUE note, and github-issue-triage says to post one only for a time the check names and the session worked out (#2615)
