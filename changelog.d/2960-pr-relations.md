### Changed

- A pull request builds part of an issue by the `item part_of=#N` pair opening shipmill's own body, which `shipmill pr open --part-of N` writes, or a reading's `part_of=` on a person's, and closes one by GitHub's closing references from its body; a `Part of #N` line and a body's closing keyword text count for nothing in triage, `pr_gate.py` and `shipped.py`, while `pr_gate.py` still reads a title's `Fixes #N` as the squash commit it becomes (#2960)
