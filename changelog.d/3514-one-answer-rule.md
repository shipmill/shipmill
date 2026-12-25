### Fixed

- `state triage`, `items show`, `state upstream` and the watch read whether a needs-decision question is answered by one rule: an answer or a relay that names another question, or a relay in the name of someone who is no maintainer, no longer answers it and leaves an earlier answer standing. An item that read answered by one may ask again once (#3514)
- A maintainer's veto that quotes an agent's line counts for the triage read and the merge gate where the App is set (#3514)
- `state triage` and `items show` read a question that repeats an answered one as answered, as the merge gate does. The item cache keeps a hash of each ask a question names, so its schema rises to 28 and each cache is read once more in full (#3514)
