### Fixed

- Reads of GitHub that stopped short without saying so now read to the end or fail. An error on an issue that waits by a recorded line no longer drops its wait, an issue keeps its blockers past the first 20, a plan held until a release sees the release behind any number of newer tags, and a page with no cursor to go on from fails the read instead of being asked for again (#3496)
