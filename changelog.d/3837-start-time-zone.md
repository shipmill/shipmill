### Fixed

- Gate: a change of the machine's time zone no longer makes a running headless session read as ended, which removed its clean worktree and freed its place for a second session; a session an older release recorded is still found after the upgrade (#3837)
