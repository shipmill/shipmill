### Added

- `intake_state.py` reads the direction once a run, when the checkout has `docs/product.md`, and reads an open or accepted opportunity whose `Serves:` names a goal the direction no longer lists or records as dropped as GOAL_GONE, and a declined one whose reason names a non-goal it no longer lists as DECLINE_RECHECK, both exit 1 until the App's `<!-- shipmill:direction-recheck <id> -->` comment asks about it; a declined opportunity's requests still read as declined, and `--plans` shares the one `product show --json --local` read (spec 111) (#1891)
