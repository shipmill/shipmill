### Fixed

- A headless gate session whose `git commit -m` message has a line starting with `#` now learns why Claude Code denied it: the delivery hook's new `commit-message` rule refuses the commit first, naming the line and the fix (rewrap it, or write "issue N"), and the implementer brief and needs-decision's "A denied tool call is a decision" say it is reworded and rerun, never an allowlist question (#3928)
