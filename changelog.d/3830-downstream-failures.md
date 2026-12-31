### Fixed

- `downstream collect` no longer stops at one downstream's read that failed with no answer or a 5xx: it looks at that downstream again on each poll until its timeout, then fails its check naming the error, and still concludes the others; `downstream start` starts the collector for the runs it started even when a later check can't be written, and both exit 2 naming the downstream and the error (#3830)
