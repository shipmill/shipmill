### Added

- A gate keeps its history (spec 113): each tick appends its record, end, launched session, and findings to `ticks.jsonl`, each launched session's end, duration, subtype, and cost go in `sessions.jsonl`, `shipmill history [--since] [--json] [--fleet]` prints one line per tick, and each line of the gate's text log starts with its UTC time; both journals keep 30 days, and a session log not written for 30 days is deleted, save those `gate.json` and `handed.json` name (D-122) (#1965)
