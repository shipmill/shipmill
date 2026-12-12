### Changed

- A session's end is read from its result: a network failure it retried on its way to an ok result reads `ok`, not `error`; a session whose result is an error, or that has none, after network failures ends `network`, which counts toward no `DEAD_STREAK` and pauses the host until GitHub answers; Claude's API 403 refusing the account ends `auth` and pauses the host until one probe session, started by one gate at most every 30 minutes once `claude auth status` passes, ends with no refusal (D-175) (#2493)
