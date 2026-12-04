### Changed

- Landing: an answered `files:` question of spec 085 is no longer asked again when a pull request's head moves and the file's own change is unchanged; `pr_gate.py` lifts each `files:` line whose file's lines added and removed match the answered head's, keeps a file new or changed since with `, and changed since the answer at <sha7>`, and still asks about security and protected paths at every new head (D-131, supersedes D-109) (#2134)
