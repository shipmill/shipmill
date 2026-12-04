### Fixed

- `shipmill history` shows how long a session ran as its wall-clock span, from its launch to its log's last write, instead of the last `result` event's `duration_ms`, which a multi-turn session's last turn counts alone (`ended 11:36 after 0 min` for a session of 110 min); lines already in `sessions.jsonl` keep their seconds (#2116)
