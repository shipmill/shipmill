### Fixed

- github-ship-watch: a failed release run whose land already pushed its tag no longer gets a BOT_FAILED fix that reruns it, which land refuses (`<tag> exists on origin already`); the fix names what is left instead, the tag's publish (its NOT_PUBLISHED fix when there is one, a wait while it may still run) and then what land's error leaves unstarted, read from the run's log. A run that failed before its tag reached origin, or whose only failed jobs come after land (read from the run's jobs, for such a run alone), keeps the rerun (#2393)
