### Fixed

- Gate: a headless session whose `gate.json` couldn't be saved is no longer lost: the launch is on record before the session starts, and the next tick finds a session whose record wasn't completed by the lock on its log, keeps its worktree and claims, and starts no second one in its place. A launch the disk refuses to record starts nothing and gives back its claims, worktree and hand (#3809)
