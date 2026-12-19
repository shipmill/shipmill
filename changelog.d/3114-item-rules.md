### Changed

- `items show` builds the triage rules' setup from the policy as typed values, with no `--role`, `--bot-login`, `--home` or `--parked-days` strings parsed back: `triage.rules_of` takes a `Setup`, which refuses an empty bot login, a malformed home and parked days out of range itself, and the flag parsing stays for the triage read's own flags (#3114)
