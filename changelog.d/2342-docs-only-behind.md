### Changed

- `pr_gate.py` reads a green pull request behind its base only by commits that change documentation as READY, so it lands without a rebase and a new CI run; one code path among the base's new files, or a compare GitHub cuts at 300 files, keeps the `behind:` line (D-151) (#2342)
