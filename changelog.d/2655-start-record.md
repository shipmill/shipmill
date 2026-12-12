### Added

- `triage_state.py --json` gives each candidate for build work (NEEDS_PR or UNBLOCKED, or BLOCKED that would read so without its holds) a `start` record naming the state it reads without its holds and each blocker, spec pull request, revert, and veto window that holds it, with the stack base's pull request on a blocker in progress; its states and notes are unchanged. `watch_state.py`'s tier 6 read carries the record for every candidate and lists the BLOCKED ones in an `ISSUES_OPEN` row that is no action (#2655)
