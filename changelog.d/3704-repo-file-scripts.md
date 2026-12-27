### Changed

- `script specs`, `script decisions`, `script test-proof` and `script failed-tests` print one JSON object when stdout is not a terminal, a refusal too, and their lines with `--text`; `script suite-lock` still prints its command's output alone and exits with its code. `script specs check` holds the `serves:` lines to the direction as `product check` reads it, so a `docs/product.md` that breaks its grammar fails the check (#3704)

### Fixed

- `script decisions check` fails on a git conflict marker left in the log (#2916), and `script decisions find` finds a path written in backticks or with a note after it (#3063) and exits 0 in a repo with no log
- `script specs contradictions` no longer reports a file the repo's own command keeps on its host (#2814) or a flag that a skill script's package module holds (#2905), and reports a subcommand that the code only quotes elsewhere (#2763)
- `script test-proof` reads a module of the package named `test_*.py` as no test (#3263)
