### Fixed

- From version 1.0.0 `shipmill status` and the gate's upgrade proposal no longer crash with an internal error when they read the repository's committed workflow files; no 0.x reads them. A committed workflow that isn't UTF-8 is an error that names the file (#3806)
