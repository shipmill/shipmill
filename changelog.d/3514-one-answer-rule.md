### Fixed

- `state triage`, `items show`, `state upstream` and the watch read whether a needs-decision question is answered by one rule: an answer or a relay that names another question, or a relay in the name of someone who is no maintainer, no longer answers it and leaves an earlier answer standing. An item that read answered by one may ask again once (#3514)
- A maintainer's veto or answer that quotes an agent's line counts in the triage read where the App is set (#3514)
