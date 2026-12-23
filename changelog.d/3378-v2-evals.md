### Changed

- `shipmill evals check` and `shipmill evals compare` print one JSON object with `ok`, `command` and `outcome` when stdout is not a terminal, or with `--json`, and labelled text on one, or with `--text`, instead of their own lines; `evals explain` still prints its Markdown, or an object holding it with `--json`. Exit codes are the same: 1 when a case breaks a rule or a run is worse, 2 on a malformed input, now printed as a refusal object on stdout (spec 169, S-169-35) (#3378)
