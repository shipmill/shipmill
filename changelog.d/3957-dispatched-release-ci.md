### Fixed

- A failed job of a dispatched run of the release workflow, its `ci` job included, no longer marks the default branch red in `script base-red`, nor in the merge gate when the config names a lane's or an environment's workflow: a hotfix dispatched from the default branch tests an older line's tree though GitHub records the run on the branch's head, whose own push CI tests its code. A release run started by a push keeps its `ci` job counted against the head (#3957)
