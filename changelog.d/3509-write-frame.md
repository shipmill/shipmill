### Changed

- `decision answer` prints one flat JSON object unless stdout is a terminal or `--text` is given: `ok`, `command`, `item`, `comment`, `dry_run`, `label_removed`, `already` and `lines`, where `--json` gave `operation` and `result`. A refusal is the object every moved command prints, with every broken rule in it, and it exits 2 (S-171-1, S-171-2, #3509)
- Every moved command's refusal says whose move comes next, in `next`: `you`, `maintainer` or `gate` (#3509)
- `decision answer` reads the maintainers from `origin/HEAD`'s config, not the working tree's; where `origin/HEAD` names no commit it refuses before any write, with the two git commands that set it. It refuses a config with a key shipmill doesn't declare or no longer reads, such as `[agents] state_labels`, naming the key and the edit (S-171-48, #3509)

### Fixed

- `decision answer` stopped halfway exits 2 with `written`, the relay's URL, and the same command again takes the label off without posting a second relay (S-171-3, #3509)
- `decision answer` given twice posts one relay: the second says `already posted` with its URL and exits 0. `decision note` does the same when the newest record on the item already holds the same choice by the same person (#3226)
