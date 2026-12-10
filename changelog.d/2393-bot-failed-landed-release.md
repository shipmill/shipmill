### Fixed

- github-ship-watch: a failed release run whose land already pushed its tag no longer gets a BOT_FAILED fix that reruns it, which land refuses (`<tag> exists on origin already`); the fix names what is left instead, the tag's publish (its NOT_PUBLISHED fix when there is one) and then what land's error leaves unstarted, read from the run's log. A run that failed before its tag reached origin keeps the rerun (#2393)
