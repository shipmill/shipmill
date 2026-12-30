### Changed

- `state watch` hands its rows to `status` as rows that carry what each detail says (the pull requests and items a row lists, and a parked pull request's people, merge and waits), so `status` reads those fields instead of reading the detail's words back, and no longer refuses a `PRS_OPEN`, `PRS_PARKED` or `PLAN_OPEN` row whose detail it can't parse; what every command prints is unchanged (#3818)
