### Fixed

- A parent's open sub-issue with an open closing pull request is no longer read as a stack base the parent could build on: it holds the parent by the blocker clause, so `items show` keeps it in the parent's `needs` and `take.because`; an issue blocked by that sub-issue still stacks on the pull request (#3176)
