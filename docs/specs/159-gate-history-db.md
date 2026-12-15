# S-159: The gate's history moves into history.db, append-only and pruned by age

status: approved
serves: G-15

## Problem

A gate keeps its record of its own work in several files of its state folder, each with its
own format and reader: `ticks.jsonl` and `sessions.jsonl` (spec 113, kept 30 days by D-122),
`handed.json` (spec 061, rewritten whole on every hand), and the metrics windows of `metrics/`
(spec 112, retro.py's `CACHE_DIR`). `shipmill history`, `states` (`src/shipmill/state_counts.py`)
and the retro read the journals by scanning every line in the window, and `handed.json` is
rewritten in place, with dated backups by hand when it broke.

The design worked out with the maintainer on shipmill/shipmill#2889 moves that record into a
database of its own, beside the item cache of spec 158 but not in it: the item cache is a cache
of the forge that any read can rebuild, while the history is the host's record of the gate's
work, which GitHub doesn't hold and nothing can rebuild (N-2 holds for it as for the `.jsonl`
journals now: it is not the product's state).

## Behaviour

Adds: `src/shipmill/history_db.py`, `history.db`; the gate's state files it replaces exist at run time: `ticks.jsonl`, `sessions.jsonl`, `handed.json`, `metrics/`

This changes the gate's tick (`src/shipmill/gate.py`), its history and journals
(`src/shipmill/history.py`, `src/shipmill/history_chart.py`, specs 113, 136, 138), the hands
(`handed.json`, spec 061, `src/shipmill/walk.py`), `shipmill states`
(`src/shipmill/state_counts.py`, spec 129), and the metrics windows
(`src/shipmill/scripts/retro.py`, `src/shipmill/scripts/metrics.py`, spec 112).

### 1. One database, never the cache's file

`history.db` is one SQLite database in the gate's state folder, `<git common dir>/shipmill`,
in WAL mode with a `busy_timeout` of 5 s, every write one short `BEGIN IMMEDIATE`
transaction, under the same disk and read-only rules as spec 158's section 7. Its name carries
no version and it is never deleted with the item cache.

Its tables hold what the files hold today, one row per record:

- `ticks`: a real tick's record as `ticks.jsonl` holds it (spec 113, #2484, spec 136's `waits`)
- `sessions`: a launched session's end as `sessions.jsonl` holds it (spec 138's `summary` and
  `touched`)
- `hands`: each hand, idle mark and release of `handed.json`, as an event with its subject,
  session and time; the current hands are each subject's latest event, which the walk reads as
  it reads `handed.json` today
- `metrics`: each metrics window the sweep's goal report computes, keyed by repo, measure and
  window

### 2. Append-only, migrated forward

Rows are only appended, never updated; a correction is a new row. The schema moves forward by
numbered migrations recorded in a `migrations` table: a newer version adds tables and columns,
and an older one, which the gate and the sessions may run at the same time, leaves what it
doesn't know alone and still writes the columns it knows. No migration drops or renames a
column.

### 3. Pruned by age

Each real tick deletes the rows older than the retention (the open question below) in one
transaction, save a `hands` event that is still a subject's latest and a `sessions` row whose
log a kept hand names, as D-122 keeps those logs. D-122's deletion of session logs stays.

### 4. The readers

`shipmill history` (with `--waits`, `--follow`, `--until`), `history_chart.py`, `shipmill
states` and the retro read the tables with queries over the window, and print what they print
today on the same records. `--follow` polls `ticks` and `sessions` by rowid. Nothing writes
`ticks.jsonl`, `sessions.jsonl`, `handed.json` or `metrics/` once a tick has opened
`history.db`.

### Open questions

Put to the maintainer on this spec's pull request:

1. How long `history.db` keeps its rows (D-122 keeps the journals 30 days)
2. Whether the existing journals are imported once into `history.db`, or the history starts
   empty and the old files are deleted

## Acceptance criteria

- S-159-1: `src/shipmill/history_db.py` creates `history.db` in `<git common dir>/shipmill` in
  WAL mode with `busy_timeout` 5000 ms and the tables `ticks`, `sessions`, `hands`, `metrics`
  and `migrations`; deleting the item cache leaves it untouched
- S-159-2: a real tick appends its record to `ticks`, a session's end to `sessions`, each hand,
  idle mark and release to `hands`, and each metrics window to `metrics`, and writes none of
  `ticks.jsonl`, `sessions.jsonl`, `handed.json` and `metrics/`
- S-159-3: no code path updates or deletes a row of `history.db` but the prune of section 3
- S-159-4: a database migrated by a newer schema is written and read by the older version's
  code with no error, and the older code never drops or renames a column
- S-159-5: the walk's current hands read from `hands` equal those read from `handed.json` on
  one fixture of events
- S-159-6: a real tick deletes rows past the retention, keeps a subject's latest `hands` event
  and the `sessions` rows of logs a kept hand names
- S-159-7: `shipmill history` (`--waits`, `--follow`, `--until`), `shipmill states` and the retro
  print the same output from `history.db` as from the journals on one fixture of records

## Out of scope

- The item cache and `status --item`'s drill: spec 158
- `tick.json`, `gate.json`, `precheck.json` and the other files that hold a tick's current
  state, not its history
- Session logs (`sessions/<uuid>.log`): they stay files, pruned by D-122

## Decisions relied on

- D-122

## Issues

## Verification
