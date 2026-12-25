### Fixed

- The gate writes `gate.json`, the record of the sessions it started, to a temporary file and moves it into place, so no reader finds half a file. A malformed one now says to check that no session it names still runs and then to move it aside, never to delete it, and a launch time with no time zone, or a fingerprint or a session that is no string, reads as malformed (#3495)
