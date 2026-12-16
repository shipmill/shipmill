### Changed

- `items show` gives an open goal plan its `PLAN_OPEN` or `PLAN_OVERDUE` row, its answer date and the maintainer as its holder from the cached plan markers and readings, by the same rule as `status --item` and product intake, so `items show --compare` reports `same` for it; a held plan and a reply no reading covers yet keep the triage reading (#2960)
