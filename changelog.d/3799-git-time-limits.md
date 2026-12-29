### Fixed

- A git command that hangs no longer stops the gate's tick for good. A stalled HTTP read ends after 300 s under 1 byte/s, `git ls-remote` after 5 min in all, and `git fetch` and `git push` after 60 min, with every process they started; the error names the command. A read ended so runs once more, as after any network failure. A push ended so says it may have landed and is never run again blindly, and `shipmill prepare` reads the work branch on origin before it calls its push rejected (#3799)
