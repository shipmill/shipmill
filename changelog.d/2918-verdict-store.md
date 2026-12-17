### Added

- `pr_gate.py` keeps each pull request's verdict in the item cache (`items-v22.db`, a new `verdicts` table) under a key of every input its judgment read, and `shipmill items show N` carries a still-matching stored verdict as its answer's `verdict` (`word`, `lines`, `refusals`, `judged_at`, the land window applied at your clock; `--json` and `-v`), or with none `verdict_error` `not judged at <sha7>`. Its output and exit codes are unchanged, the merge still judges fresh, and a run from a source checkout keeps and reuses none; spec 159 (#2918)
