### Changed

- The triage read's decisions of how far back a closed issue's comments are read (`check_due`, `reading_due`, `closed_comments_due` and `shipmills_reading`) moved as they were from `domain/items/closed_rules.py` to `forge/triage_facts.py`, since they read GitHub's answer; `state triage` prints the same rows (#3430)
