### Removed

- `state/intake.py`, which no command read, and the names `state/triage.py` still gave that no command read since their readers moved to `domain` and `forge`; the tests that checked a rule through an old name check it where the rule lives, and no command prints anything different (#3585)
