### Added

- A gate with `[agents] max_sessions` above 1 pauses for every live session: the `limit`, `auth`, `github_limit`, or `disk` end of any launch in `gate.json` writes its credential's, host's, or bucket's pause on the tick that records it; a tick under the cap decides PAUSED while a pause holds, naming the live sessions and stopping none; and each live session's claims are renewed while it works and released when it ends (#2213)
