### Fixed

- Two gates of one host writing the same state file, such as the shared credential and host pauses, no longer lose writes to `FileNotFoundError`: each write moves a temporary file of its own into place, and a failed write is a shipmill error naming the file that leaves no temporary file behind (#3871)
