### Fixed

- `state intake --plans`: a plan accepted in part, or one with a Work item an accepted opportunity carries, no longer costs a read of every `project` issue on each pass, since such an item is never filed (G-15) (#2991)
