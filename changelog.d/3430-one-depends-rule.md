### Changed

- What an issue depends on beyond its relations is one rule whether it is read from the issue's text or its facts: the body's record (`item_marks.depends_named`) and whose waits-on comment records a wait (`item_text.records_wait`) are each decided in one place, and `depends_facts` moves beside `said_depends` in `item_text`, replacing `item_rules`' own copy and its `remark_recorder`. `state triage`, `items show`, the gate's listing and the tick read the same for every issue (#3430)
