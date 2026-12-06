### Added

- `shipmill queue --json` and `shipmill status --item N --json` carry `answer_by` on each record: an open or overdue goal plan's answer date as `"YYYY-MM-DD"`, from its PLAN_STATE row, and `null` on every other record, so a reader no longer takes the date out of `why`; the schema stays 1 (#2225)
