### Fixed

- The merge gate and `script base-red` count the newest run of an Actions job's workflow, started by the same event, on the base's head, so an older failed run, such as a dispatched one, no longer keeps the base red after a newer run of the same workflow passed; a newer run whose job was cancelled or skipped leaves the older failure standing, two workflows with a job of the same name stay two checks, and a dispatched run never replaces a push-started run's failure (#3958)
