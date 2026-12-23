### Fixed

- The watch, the triage read and `items show` no longer wait on the maintainer for a question that was withdrawn: they read the item by the question before it, as `pr_gate.py` and `shipmill decision answer` do (D-182) (#3386)
