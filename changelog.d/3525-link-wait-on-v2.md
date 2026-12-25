### Changed

- `link`, `unlink`, `wait` and `project check` run on the v2 core as one operation each, with a code for every refusal; `script chains link` and `unlink` are the same operation. Their JSON is one flat object: `link` and `unlink` gain `other`, `error` and `lines`, and lose `comment`, `dry_run` and `label_removed`, which were always null or false. `wait --linked` and `link --by-wait`, which the two called each other with, are gone. The settings are the default branch's (#3525)
- In a repo whose config sets no identity (no `.github/shipmill.toml`, no `[agents]`, or neither `app_id` nor `identity` in it), `link`, `unlink` and their `script chains` forms are refused, where without `[agents]` they wrote with plain gh: add `--as-host` to write that one call as your own gh login, as `shipmill gh` has it. It is refused where `app_id` is set or `identity = "none"`. The same refusal of `pr open` names its own `--as-host` form (#3525)
- Where the config sets no identity, the refusal of `decision note`, `decision veto`, `goal-plan answer`, `project add`, `focus`, `unfocus`, `continue`, `hold`, `resume`, `stop` and `check`, `opportunity accept` and `decline`, and `wait` no longer ends with a `gh --as-host` line to allow the one call: it named a temporary file the command had deleted. The three identity choices and the setup command stay (#3524, #3525)
- A command that writes as the App asks for its key before any read of GitHub, so on a host without the key it exits 2 at once, a rerun with nothing left to write included. A dry run skips this check, but still needs the key for what it reads as the App (#3525)

### Fixed

- `wait` in a repo whose config sets no identity is refused before it writes anything, where it linked the two items with plain gh and then had its comment refused (#3525)
- `wait` names the link it made when its comment then fails, a `link` or `unlink` that fails between two writes names what landed, and each run again finishes the job; `project check` run again links the check issue it already filed, where it filed a second one (#3525)
- A link the forge refuses says why by its code: the blocker the token can't read, a goal plan whose body stays as accepted, a private item that no text on a public one may name, or the forge's own refusal (#3238)
- Every caller of `link`, `pool take` among them, tells shipmill's own text by the App's login, so a body or a comment a person pasted never counts as a record of a wait (#3117)
- A marker with a number longer than 18 digits is refused when it is written, where it was written and then read as malformed, and the gate's journal and walk read none (#3354)
