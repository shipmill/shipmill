### Fixed

- `shipmill history --chart` draws a session bar for every session a LAUNCH tick started above `[agents] max_sessions` 1, each from its own end, and counts each session and its cost once, where it drew and counted only the tick's first (#2361)
