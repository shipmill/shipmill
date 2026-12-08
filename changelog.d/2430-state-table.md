### Added

- `triage_state.py` holds one table of its states, `STATES` (spec 127): each state's walk tier and place, the watch row that hands it, its holder and step, whether its holder is refined, the fact on GitHub that produces it and who writes that fact. `triage_state.py --states` prints it with no repo and no GitHub read, with `--json` one object per state, and each `--json` issue line now carries its state's `tier`, `place`, `holder` and `step` (#2430)
