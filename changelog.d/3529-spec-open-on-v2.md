### Changed

- `spec open` and `spec adopt` run on the v2 core, and `spec open` opens its pull request through the operation `pr open` uses. Both take `--json`, which prints one flat object: `ok`, `command` and `item`, with `pull`, `url` and `already` for `spec open`, and `issue`, `dry_run`, `already`, `warnings` and `lines` for `spec adopt`. Off a terminal that object is what they print, where they printed plain lines: `--text` gives the lines. A refusal names every broken rule at once, each with its code; a spec that isn't ready is `SPEC_UNREADY`, and a branch another change holds is `BRANCH_TAKEN`. A shipmill marker line in `spec open`'s `--body-file` is refused, as `pr open` refuses one (#3529)

### Fixed

- `spec open` run again after a failure finishes the job: it finds the branch and the pull request the first run left, and posts the verdict or the hold the issue lacks, where it refused the branch it had pushed itself. A run under another session's id finishes it too, such as the gate's next session's, and the pull request keeps the origin lines of the session that opened it. A run with another `--body-file` is refused. A run with nothing left to do says so (#3529)
- `spec open` refuses a body over GitHub's size before it pushes the branch, where the refusal came after the push (#3529)
