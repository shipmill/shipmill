### Fixed

- `shipmill items show N` answers an issue whose parent has a parent of its own outside the drill, such as a project's check issue under a project head that sits under a goal's issue: it reads each open item's parents through the item cache within `[agents] cache_days`, rather than exiting 1 with "its parent's read and its facts' parent disagree"; a parent that can't be read is named with why, and a real disagreement names both parents (#3062)
