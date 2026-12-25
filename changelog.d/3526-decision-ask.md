### Changed

- `decision ask`, `decision decide` and `triage verdict` print one flat JSON object unless stdout is a terminal or the run is told to print text: `ok`, `command`, `item`, `comment`, `dry_run`, `label_added`, `label_removed`, `already` and `lines`, with `head` for the first two, `until` for `decision decide` and `files` for `triage verdict`, where `--json` gave `operation` and `result`. A refusal is the object every moved command prints, names every broken rule and exits 2 (S-171-29, #3526)
- `decision ask` on an item whose newest question still waits for a person refuses with `OPEN_QUESTION` and writes nothing, also when the pull request got a new push since. The refusal names the open question and prints the comment that takes it back, after which the question is asked at once (S-171-30, #3526)
- `decision ask --new` names the issue it filed in `item`, where it wrote `#new`, and refuses a `--label` the repo doesn't have before it files anything (#3526)

### Fixed

- `decision ask`, `decision decide` or `triage verdict` that stopped after its comment is finished by the same command again: it adds the label that is left and posts no second comment. The same command given twice posts one comment and answers `already` (S-171-3, #3526)
- `decision ask` no longer emails the maintainer again about a question already open (#3225)
- `decision ask` counts the newest run of each check, so a cancelled run that a newer one replaced holds no question (#2968)
- The `CI on` line of a question counts as green only the checks that passed and names the others, as `5 checks green, 1 skipped` (#2815)
- `decision decide` with a stage's zone, such as `release`, refuses with `NOT_NOTIFY` and the zone's level, where it had no code (#2815)
- `decision ask` refuses a text that cites an option by its number when the recommended option moves to the top and changes the numbers (#3309)
