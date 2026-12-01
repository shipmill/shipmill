### Added

- An issue triaged with nothing pending on which nothing happened for `[agents] parked_days` (default 7, 0 never) goes back to triage: `triage_state.py --parked-days N` reads it as PARKED_DUE, `triaged <YYYY-MM-DD>, nothing since (<n> d): plan, postpone, or close`, save a goal plan, an opportunity, or a request handed to product intake (its newest trusted triage verdict **opportunity**), which wait on the maintainer, and the gate hands it in tier 6, since `watch_state.py` passes the key (spec 092) (#1658)
