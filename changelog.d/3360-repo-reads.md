### Changed

- v2's reads (spec 169, slice 5): the triage rules' reads of a repo, its tags, compares, direction history, decided pull requests and the two logins, have one protocol, `domain.RepoReads`: `forge/repo_reads.py` reads them live, `store/answers.py` keeps each for the `max_age` asked for, and `RuleReads` in `domain/item_rules.py` derives what the rules ask. `items show` reads through them; its first run after the upgrade reads those answers from GitHub once more, and its answers don't change (#3360)
