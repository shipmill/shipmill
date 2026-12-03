### Added

- `shipmill spec open` runs `specs.py contradictions` on the spec against origin's default branch before its first write: a finding exits 2, prints each finding, and pushes, opens, and comments nothing. `specs.py split` gains `--base REF` (default `origin/main`) and runs the same check before it prints any build issue, since the code may have moved since the spec merged: a finding prints each on stderr, no build issue, and exits 1, and a REF git can't read exits 2 (spec 099, #1699)
