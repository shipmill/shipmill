### Fixed

- `triage_state.py` no longer reads a relayed decision as the agent's hold: a relay's `Basis:` and `Note:` name no hold, so a Note mentioning another item's `Depends on` line neither asks for a link (HOLD_UNLINKED) nor blocks the issue, while a relayed answer that says the issue waits still holds it (#1976)
