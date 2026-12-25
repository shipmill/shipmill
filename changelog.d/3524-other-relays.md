### Changed

- `decision note`, `decision veto`, `goal-plan answer`, `project add`, `focus`, `unfocus`, `continue`, `hold`, `resume` and `stop`, and `opportunity accept` and `decline` print one flat JSON object unless stdout is a terminal or the run is told to print text: `ok`, `command`, `item`, `comment`, `dry_run`, `label_removed`, `already` and `lines`, where `--json` gave `operation` and `result`. A refusal is the object every moved command prints, names every broken rule and exits 2 (S-171-26, #3524)
- The same commands read the maintainers, and `opportunity accept` the goals, from `origin/HEAD` and not the working tree. They refuse a config with a key shipmill doesn't declare or no longer reads, naming the key and the edit (S-171-48, #3524)
- A move that fails after its relay exits 2, where it gave `gh`'s own exit code (#3524)

- `decision answer` finds an open question by the rule every reader uses. It takes the maintainer's answer where an earlier relay names no maintainer or another question, which it refused with `NO_OPEN_QUESTION`. A question that asks again at the same head what the maintainer answered with the recommended option is settled, and the same question at another head takes a new answer. The moves an open question holds go by the same rule (S-171-26, #3524)

### Fixed

- A `project` or `opportunity` move, or a `goal-plan answer`, that stopped after its relay is finished by the same command again: it makes the label or the close that is left and posts no second relay. The failure lists what was written in `written` (S-171-3, #3524)
- The same `goal-plan answer`, `decision veto` or move given twice posts one relay: the second says `already posted` and exits 0. A plan answer is posted even when a decision note says the same, since a note moves no plan (#3226)
- A refusal names the rule in force: `NO_DECIDED_COMMENT`, `NOT_READ_BACK`, `RELAY_UNCOUNTED` and `FORK_FIRST` named D-93, D-103 and D-218, which later decisions replaced (#3242)
