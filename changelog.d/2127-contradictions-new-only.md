### Changed

- `shipmill spec open` no longer refuses to amend an approved or built spec over findings the default branch's copy already has: it runs the new `specs.py contradictions --new-only`, which also checks the spec's copy at REF and drops each finding with the same kind, name, and other side, at any line, so an amendment exits 2 only on the findings it adds; a new spec reports every finding as before, `specs.py split` still reports every finding, the spec gate's contradictions step runs `--new-only` for an amendment, and spec 099 is built (#2127)
