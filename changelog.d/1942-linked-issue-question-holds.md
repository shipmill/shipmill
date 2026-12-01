### Fixed

- `pr_gate.py` reads a pull request NEEDS_DECISION, `needs-decision: #N waits on its question`, while an issue it closes or names as `Part of #N` carries the `needs-decision` label and its newest trusted question has no answer, so a pull request can no longer settle in code the question put to the maintainer (#1942)
