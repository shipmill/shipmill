### Fixed

- A parent's open sub-issue with an open closing pull request is no longer read as a stack base the parent could build on: the start record holds the parent on it by the blocker clause, so the gate no longer hands the parent as `UNBLOCKED stack on #P`, and `items show` keeps the sub-issue in the parent's `needs` and `take.because`, the same take the gate reads; an issue only blocked by that sub-issue still stacks on the pull request (#3176)
