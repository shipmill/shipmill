### Fixed

- The merge gate and `script base-red` count the newest run of an Actions job's workflow on the base's head, so an older failed run, such as a dispatched one, no longer keeps the base red after a newer run of the same workflow passed; two workflows with a job of the same name stay two checks (#3958)
