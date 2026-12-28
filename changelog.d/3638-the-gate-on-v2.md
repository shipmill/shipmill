### Changed

- Internal: the gate's move to the new core (spec 173) is done. The golden files of the old gate's decisions and the tests that ran them are gone, each case held by a test of the parts; `shipmill.history`, the old gate's journal code, is deleted; no import allowance waits on the gate any more (#3638)

### Fixed

- Gate: the summary of a session's end keeps a `- `, `* `, `> ` or `# ` inside its line; only one that opens the line is dropped (#3638)
