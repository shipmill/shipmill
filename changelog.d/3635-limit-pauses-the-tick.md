### Changed

- Gate: a tick whose GitHub call the rate limit refuses ends `PAUSED`, naming the budget and its reset, and no longer `ERROR`. It starts no session and counts no failed sweep. A refusal by GitHub's secondary limit pauses the bucket for 10 minutes, during which no gate on it reads GitHub (#3635, #2819)

### Fixed

- Gate: above `max_sessions` 1, no session's claims are released while the pause that a session's end put on the host holds; the first tick after it releases them. Until now a session other than the newest let its claims go at once, and read GitHub under its own rate-limit pause to do so (#3635, #3145)
