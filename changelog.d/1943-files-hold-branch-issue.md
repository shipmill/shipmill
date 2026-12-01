### Fixed

- `pr_gate.py` also takes the allowed files of an agent's pull request (spec 085) from the issue its head branch names, `<prefix>/<N>-<slug>`, whatever its body links, so a body edited to drop its `Part of #N` no longer clears a `files:` hold (#1943)
