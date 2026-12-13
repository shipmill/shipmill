### Fixed

- `shipmill pool propose cluster` refuses a `--case` holding a carriage return or any other line break the record's reader splits at, not only a newline, so the run comment keeps that event's kind and items (#2740)
