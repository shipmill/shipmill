### Fixed

- The credential and host pauses the gates of one host share are read again and written under an exclusive flock, so a pause another gate wrote between a gate's read and its write is no longer overwritten, nor its start or lift journalled twice; the triage read's `snapshot.json` is written through a temporary file of its own per write, so two reads no longer move each other's away (#3871)
