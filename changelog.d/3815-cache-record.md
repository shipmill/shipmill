### Fixed

- A damaged item cache, or one another process keeps locked, no longer stops `script pr-gate` and `state triage`: each gives its answer and a note, `item cache: not written: <why>`, that names any item whose old row it couldn't drop (#3815)
