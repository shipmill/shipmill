### Fixed

- `pr_gate.py` no longer reads `requirements.txt`, `constraints.txt`, `CMakeLists.txt`, or a markdown file under a `tests`, `test`, `fixtures`, or `fixture` folder as documentation: a `.txt` counts only under `docs/`, so such a PR needs its review record and a base that gained such a file keeps the `behind:` line; a base that set a spec to `status: built` keeps that line too, as a docs-only PR setting one needs a record (#2406)
