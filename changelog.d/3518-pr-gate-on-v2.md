### Changed

- `script pr-gate` prints one JSON object unless stdout is a terminal or the run is told `--text`: `ok`, `command` (`script pr-gate`, where `--json` gave `operation` `pr-gate`), `exit` and `prs`, each pull request's entry as `--json` gave it. `ok` is true whenever it judged; the verdict is each entry's `verdict` and the run's `exit`. With `--text` it prints the lines it printed, and each verdict keeps its exit code (S-171-18, #3518)
- `script pr-gate` exits 2 when a `gh` read or write fails, or GitHub lists fewer files than the pull request changes, with the refusal every moved command prints on stdout: `ok` false, `command` and `refusals`, and no `exit` or `prs`. It exited 1, the code of a FAILED verdict, with a `pr_gate:` line on stderr (S-171-18, #3518)
- `shipmill gh pr merge` and the gate's tick read the merge gate's verdict from its JSON, never from its printed lines (S-171-20, #3518)
