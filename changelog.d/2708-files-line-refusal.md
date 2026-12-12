### Changed

- `shipmill gh` refuses, with exit 2 before gh runs, a `Triage: **implement**` or `Proposed plan:` verdict whose `Files:` line `pr_gate.py` can't read for the issue's allowed files (no path in backticks, as a list under a bare `Files:` line, or an empty, absolute, or `..` path), in a repo whose config has `[agents]`, so the gate no longer holds the pull request on it after review and CI pass (D-177) (#2708)
