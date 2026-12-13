### Added

- Every command form a skill prescribes to a headless gate session, each line of a `bash` or `sh` block and each `gh`, `git`, `uv`, `uvx`, or `shipmill` code span, now passes the gate's allowlist and the delivery hook, checked in CI and never run (spec 132): the skills now write `shipmill gh` for the writes they named as plain `gh`, run their scripts with `uv run --no-project python`, and drop the `cd`, `test`, `awk`, and `for` lines a headless session can't run; `skills/command-forms.toml` lists the forms the text forbids, a person runs, or writes as a synopsis (#2643)
