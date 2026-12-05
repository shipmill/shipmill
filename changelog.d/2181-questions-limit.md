### Added

- `[agents] questions = N` holds a gate's new build work while N or more items wait on the maintainer's answer (the issues and pull requests in `watch_state.py`'s NEEDS_DECISION row): the walk hands no issue that reads NEEDS_PR or UNBLOCKED, goes on with landing, answers, and triage, and its line says `the questions limit holds build work ...` with how many answers free it; a session started at the limit carries a `Questions limit:` line, `gate --json` gains `questions`, and `status` and `queue` show the count against the limit. Without the key nothing changes (spec 120, #2181)
