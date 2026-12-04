### Fixed

- Triage: a request grouped into an opportunity that has since closed reads `OPPORTUNITY_CLOSED` in `triage_state.py`, an action whose triage pass closes it as completed (the opportunity closed `planned`) or as not planned quoting the decline, and `shipmill status --item` says it waits on that pass instead of on a product intake pass that never runs (#2054)
