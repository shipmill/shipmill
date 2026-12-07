### Fixed

- `shipmill doctor` warns, in a repo whose `[agents]` run headless, when a pull-request workflow's test command runs a program a gate session's `uv run` won't start (D-82), such as `node --test`, and names the `[hooks] uv_run` line to add; before, the maintainer met the refusal of `test_proof.py` only in a session (#2346)
