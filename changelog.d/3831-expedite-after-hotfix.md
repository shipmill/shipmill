### Fixed

- After a hotfix of an older series (v1.0.1 cut from v1.0.0 once v1.1.0 shipped), the release plan no longer releases the next version at once as `expedite #N complete` for an expedite item v1.1.0 already shipped, nor waits on a veto window of a pull request v1.1.0 shipped: both measure from the lane's highest version the candidate contains, not its newest tag by date (#3831)
