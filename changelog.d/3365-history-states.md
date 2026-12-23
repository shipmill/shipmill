### Changed

- `shipmill history` and `shipmill states` run from v2's `commands/` (spec 169, slice 11), start without the gate or the old CLI, and print JSON when stdout is not a terminal, `--text` for the lines. Their JSON has a new shape: each answer is one object with `ok` and `command` first; `history` gains `until`, a limit end's `unpushed` is null on every other session's end, `--chart` answers with `wrote`, and `--follow` prints one object per line with `repo`, null without `--fleet`, and one with `since` alone for a gate with no tick yet. No key was removed. A refusal is `{"ok": false, "command": ..., "refusals": [...]}` on stdout with exit 2. `states --add` reads a file with or without `ok` and `command`, so it takes an older release's; an older release refuses a new one's, so update the host that sums first (#3365)
- `shipmill states` refuses a row named by no triage state or kind in its table too, as `--json` did, since it might be an item's text (#3365)

### Fixed

- `shipmill history` prints the ticks in a row that only waited on one session as one line, from the first's start to the last's end, instead of a `RUNNING` line per tick; a line of its own begins where another tick comes between them or the session's log stops growing. `--json` and `--follow` keep one record per tick (#2861)
