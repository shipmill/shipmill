### Added

- `pr_gate.py` keeps each pull request's verdict in the item cache (`items-v16.db`, a new `verdicts` table) under a key of every input its judgment read, and `shipmill items show N` prints a still-matching stored verdict, `verdict: <word> (stored, judged <age> ago)` with its lines and the land window applied at your clock, or `verdict: none stored for this head and inputs`; `--json`'s `item` gains `verdict`. Its output and exit codes are unchanged, the merge still judges fresh, and a run from a source checkout keeps and reuses none; spec 159 (#2918)
