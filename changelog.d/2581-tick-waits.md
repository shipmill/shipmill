### Added

- A gate's LAUNCH tick line in `ticks.jsonl` keeps `waits`: for each subject it handed (or each item handed without subjects), when it became ready (its `updatedAt`, a blocker's close, the replaced hand's session end, the time that hand fell due, or when the gate first saw the move), which read gave that time, and the whole seconds from then to the session's start, read from what the tick already read; `shipmill history` reads them strictly, and a line without them as one with none, as spec 136 says (#2581)
