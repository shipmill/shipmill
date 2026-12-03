### Fixed

- `shipmill queue` and `status --item` read an opportunity under an open goal proposal as accepted for a new goal only when the App (`--bot-login`) opened that proposal, as product intake reads it: one a person filed under their own proposal keeps its own reading (waits on the maintainer to accept or decline it, or on a session to open its goal proposal once accepted with `accept new goal`), and both reads agree on it. `triage_state.py` notes the App's goal proposal as `goal proposal: waits on the maintainer; opened by the App` (#2073)
