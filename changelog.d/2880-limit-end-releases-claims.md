### Fixed

- A gate session that the usage limit stopped gives its claims back on the tick that records its end: the release now runs before the credential's pause ends that tick PAUSED, and it releases every live claim held as `gate <session id>`, the ones the session took itself included, leaving another holder's claim alone; a tick held by the bucket's or the host's pause still releases none (#2880)
