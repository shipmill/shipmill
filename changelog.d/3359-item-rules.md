### Changed

- v2's reads (spec 169, slice 4): the triage rules and the state table are declared in `domain/item_rules.py`, and what they read of an item's text in `domain/item_text.py`; `item_rules.py` and `forge/item_facts.py` import the names back, `domain.triage_states` no longer reaches the old tree, and no command's output changes (#3359)
