### Fixed

- `shipmill state upstream` reads the issues GitHub records an upstream report blocked by, as it reads its sub-issues: a report blocked by an open issue, in any repo, reads `ROUTED` instead of `ROUTE_DUE` with `no children`, and one with more than a page of them is refused rather than read in part (#3718)
