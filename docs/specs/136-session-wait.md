# S-136: A gate journals each ready item's wait for its session, and shipmill history reports the waits and the sessions at once

status: built
serves: G-1

## Problem

A maintainer can't read how long a ready item waits for the gate, nor whether a gate really runs
sessions side by side (shipmill/shipmill#2038). The accepted plan for G-1
(shipmill/shipmill#1919, W-7) asks that a maintainer can read, per gate and over any 7 days, "how
long each ready item waited from the change that made it ready to the session that took it, and
how many sessions ran at once in each repo". Its check reads both: "for 7 days in a row on a host
running every gate of its fleet, the p90 wait from the change that makes an item ready to the
session that takes it is under 5 minutes, two independent ready items in one repo run in sessions
at once". The plan left where the gate records the wait and the sessions to this spec (its Notes,
N-2: a gate's own records stay in its state folder).

Spec 113 gave the gate its journals, `ticks.jsonl` and `sessions.jsonl`, and spec 116
(shipmill/shipmill#1520, W-6) lets a gate run up to `[agents] max_sessions` sessions at once. Neither
records when the item a session takes became ready: a LAUNCH tick's line names the session and its
item, not the change that made the item ready, so the wait can't be read back. The sessions that
ran at once can be read from `sessions.jsonl`'s spans, but nothing reports them, and until
shipmill/shipmill#2484 a session's `launched` is its tick's start, which counts the gate's walk as
the session's time.

## Behaviour

This amends spec 113 (`ticks.jsonl` and `shipmill history`) in `src/shipmill/gate.py`,
`src/shipmill/walk.py`, `src/shipmill/history.py` and `src/shipmill/cli.py`. It reads no more from
GitHub than a tick reads today (D-58, D-118, D-154) and adds no setting (D-4).

It depends on shipmill/shipmill#2484, which makes `sessions.jsonl`'s `launched` the session's
process start and its `seconds` the session's own run, and gives each line its `end`. This spec
reads those fields as #2484 defines them and specifies none of them again.

Adds: `shipmill history --waits --until` and the `waits` key of `ticks.jsonl`; it adds no file of the tree, and the files it names are of the gate's state directory as specs 048, 103, and 113 write them: `ticks.jsonl`, `sessions.jsonl`, `tick.json`, `gate.json`, and `precheck.json`

### When an item became ready

A LAUNCH tick hands each session an item: with subjects (an issue or pull request number, tiers 3,
4 and 6, spec 061) or without (tiers 1, 2, 5, 7 and 8). Each subject handed, and each item handed
without one, has a **ready time**, read from what the tick already read; the tick makes no read for
it:

- **A subject** is ready at the latest of these it can read, and the ready time names which gave it
  as `from`:
  - `updated`: its `updatedAt`, from the change check's open pull requests (`Changes.pulls`, spec
    061) for a pull request, or from spec 123's list read for an issue
  - `blocker`: the newest `closedAt` of its closed blockers, from spec 123's list read
  - `session_end`: when this tick replaces a hand of the subject (D-87), the last write of the log
    of the session that hand went to, `sessions/<uuid>.log`, the time spec 113 records as that
    session's `ended`; read from the log, since the tick journals that end only after its own line
    (spec 113), and absent for a session that left no log
  - `due`: when the walk hands it again because its last hand fell due by the clock, the time it
    fell due: that hand's `at` plus `retry_hours`, its error backoff's `until` (D-100), or its wake
    after `idle_days` (D-111)
- **A subject neither read gives a time** (an issue the walk handed with no list read), and **an
  item without subjects**, are ready when the gate first saw the move the launching change check
  read: `precheck.json`'s `pending` as the tick found it, before the change check cleared it
  (spec 103), or else the tick's `at` (a move seen on this tick, a gate-side change, `--walk`,
  `--sweep`). Its `from` is `seen`
- A ready time later than the session's start reads as the session's start, so no wait is negative

### The wait in the tick journal

A LAUNCH tick's line in `ticks.jsonl` gains `waits`: one object per subject handed, and one per item
handed without subjects, for every session the tick started, in launch order:

```json
{"session": "<uuid>", "subject": 12, "ready": "<ISO>", "from": "updated", "seconds": 95}
```

`subject` is null for an item without subjects. `seconds` is the whole seconds from `ready` to the
session's start: its process start, the `started` `gate.json` records for that launch (D-17), read
as shipmill/shipmill#2484 reads it for `sessions.jsonl`'s `launched`, so the wait includes the
tick's walk before the launch; a launch with no `started` (an interactive one, or a process gone
before it was read) uses its LAUNCH tick's `ended`. A line of any other tick
carries no `waits`, and a line written before this spec reads as one with none. A `waits` of
another shape (a missing key, a `from` outside the five, a negative or non-integer `seconds`, a
session the line didn't start) fails the read naming its line, as spec 113's lines do. `tick.json`
keeps its shape. The journal keeps 30 days (D-122), so any 7 days within the last 30 can be read.

### Sessions at once

The sessions at once are read from `sessions.jsonl`, never recorded again: a session runs from its
`launched` to its `ended`. A session a LAUNCH tick started that `sessions.jsonl` doesn't end yet runs
from its LAUNCH tick's `ended` to the newest journalled tick's `ended`, as spec 115 draws it; one
whose `ended` is null (it left no log) is not counted. The count at an instant is the number of the
gate's sessions running then; sessions `claude agents` lists that the gate didn't launch are not in
the journal and not counted.

### shipmill history --waits

`shipmill history --waits [--since WHEN] [--until WHEN] [--json] [--fleet]` reads the two journals
and reports, per gate, the waits of the LAUNCH ticks whose `at` falls at `WHEN` or later and before
`--until`, and the sessions at once over the same window:

```
shipmill/shipmill: 42 waits, p50 1 min 30 s, p90 4 min 12 s, max 31 min 2 s (updated 30, blocker 2, session_end 4, due 3, seen 3); sessions at once: peak 2, 2 for 3 h 10 min, 1 for 40 h 5 min, 0 for 124 h 45 min
  12-01 09:20 #12 waited 3 min 5 s (updated), session 1a2b3c4d
  12-01 09:20 release lane waited 0 min 40 s (seen), session 5e6f7a8b
```

- `--until` takes `--since`'s forms (spec 113) and defaults to now; an `--until` not after `--since`
  exits 2 naming both. `--until` applies to `history`'s tick lines too, and `--chart` with `--until`
  exits 2
- The percentiles are nearest-rank: the p-th of n waits sorted ascending is the one at rank
  ceil(p × n / 100); with no wait the line reads `no wait recorded in that window` and the sessions
  part still follows
- The sessions part names the peak, then the time at each count from the peak down to 0, clipped to
  the window and to the journalled span (spec 115's no data counts in none)
- Each wait has its own indented line, in time order: the LAUNCH tick's local date and time, the
  subject as `#N` or the item's brief line without subjects, the wait, its `from`, and the session's
  first 8 characters
- `--json` prints `{"since": ..., "until": ..., "waits": [...], "summary": {"count", "p50", "p90",
  "max", "from": {...}}, "at_once": {"peak": n, "seconds": {"0": ..., "1": ..., ...}}}`, each wait its
  journal object plus `at`, its tick's start; the percentiles in seconds, null with no wait.
  `--fleet` reads every gate job on this host as spec 113's `--fleet` does, each text block starting
  with its repo, and `--json` prints `{"since": ..., "until": ..., "repos": [{"repo": ..., "waits":
  ..., "summary": ..., "at_once": ...}]}`
- `--waits` with `--chart` exits 2. It reads no GitHub and writes nothing

### Documentation

`skills/github-ship-watch/SKILL.md`, where it describes `shipmill history`, names `--waits` and
`--until` and says the p90 wait and the peak of sessions at once are the numbers G-1's plan check
reads.

## Acceptance criteria

- S-136-1: a LAUNCH tick's `ticks.jsonl` line carries `waits`, one object per subject handed and one per item handed without subjects, for every session it started, each with `session`, `subject`, `ready`, `from`, and `seconds`; no other tick's line carries `waits`, and the tick makes no GitHub read it would not make without them
- S-136-2: a pull request subject's ready time is the latest of its `updatedAt` from the change check, the last write of the log of the session its replaced hand went to, and, on a hand that fell due by the clock, the time it fell due, with `from` naming which gave it
- S-136-3: an issue subject in spec 123's list read is ready at the latest of its `updatedAt`, its closed blockers' newest `closedAt`, the last write of the replaced hand's session log, and the time a clock hand fell due, with `from` naming which: `updated`, `blocker`, `session_end`, or `due`
- S-136-4: a subject handed again after `retry_hours`, after its error backoff's `until`, or on its wake after `idle_days`, with nothing on it changed since, is ready when its hand fell due, `from` `due`
- S-136-5: an item without subjects, and a subject no read of the tick gives a time for, is ready at `precheck.json`'s `pending` as the tick found it, or the tick's `at` with none, `from` `seen`
- S-136-6: `seconds` is the whole seconds from `ready` to the session's process start, the `started` `gate.json` records for its launch, or its LAUNCH tick's `ended` when the launch has no `started`; a ready time after that start reads as the start, giving 0
- S-136-7: a `ticks.jsonl` line without `waits` reads as one with none, and a `waits` with a missing key, a `from` outside the five, a negative or non-integer `seconds`, or a session the line didn't start fails the read naming its line
- S-136-8: `shipmill history --waits` prints per gate the count, nearest-rank p50 and p90, the maximum, and the count by `from` of the waits whose LAUNCH tick started in the window, then one indented line per wait in time order; with none it prints `no wait recorded in that window`
- S-136-9: `shipmill history --waits` prints the peak of sessions running at once and the time at each count from the peak down to 0 within the window, each session from `sessions.jsonl`'s `launched` to its `ended`, an unended one from its LAUNCH tick's `ended` to the newest tick's `ended`, and one with a null `ended` not counted
- S-136-10: `--until` takes `--since`'s forms and defaults to now, limits `history`'s tick lines and `--waits` to ticks that started before it, and exits 2 when it isn't after `--since`; `--until` or `--waits` with `--chart` exits 2
- S-136-11: `shipmill history --waits --json` prints one object with `since`, `until`, `waits`, `summary`, and `at_once`, and with `--fleet` one entry per gate job under `repos`, each with its repo
- S-136-12: `skills/github-ship-watch/SKILL.md` names `--waits` and `--until` and says the p90 wait and the peak of sessions at once are what G-1's plan check reads

## Out of scope

- The fields shipmill/shipmill#2484 adds to `ticks.jsonl` and `sessions.jsonl` (`precheck.why`, `sweep`, `phases`, `prune`, `catch_up`, and each session's `launched`, `seconds`, `end`, `is_error`): this spec reads `launched` and `ended` as that issue defines them
- When a pull request's checks finished: a check run moves no `updatedAt`, so a pull request that became ready when its checks passed reads ready at the later of its last update and its session's end, which may come before its checks passed, so its wait reads longer; reading each check run's completion is a read of its own
- Sessions `claude agents` lists that the gate didn't launch, and interactive sessions with no log: neither is in the journal
- Waits of items the gate never handed (an item still waiting at the window's end, or one a person took): only a hand has a session to wait for
- A chart of the waits or of the sessions at once: spec 115's chart already draws the sessions, and `--until` with `--chart` is refused here
- Ship-watch's weekly metrics reading these numbers, and a threshold that alerts on them: the plan's check reads `history --waits` by hand

## Decisions relied on

- D-4: no new setting, so nothing goes in `.github/shipmill.toml`
- D-17: a headless session's process start is recorded in `gate.json` for its launch, and the wait ends there
- D-58: the change check and the walk read what they read today; the ready time uses only their reads
- D-87: hands are per subject in `handed.json`, so a hand replaced by this tick's names the session it went to
- D-100: an error end's backoff sets the `until` a hand falls due at
- D-111: an idle subject's wake after `idle_days` is a hand that falls due by the clock
- D-118: the pre-check's `pending` keeps the first move a change check hasn't read yet
- D-122: the journals keep 30 days, so any 7 days within them can be read
- D-154: the list read gives each open issue's `updatedAt` and its blockers' `closedAt`

## Issues

- shipmill/shipmill#2581: S-136-1, S-136-2, S-136-3, S-136-4, S-136-5, S-136-6, S-136-7
- shipmill/shipmill#2582: S-136-8, S-136-9, S-136-10, S-136-11, S-136-12

## Verification

Checked on main at fad55186 plus the pull request closing shipmill/shipmill#2582 (#2581 closed by
#2587). The tests naming each criterion pass there (`tests/test_gate_waits.py` and
`tests/test_history_waits.py`, with `tests/test_history.py`, `tests/test_history_chart.py`,
`tests/test_history_no_data.py` and `tests/test_history_pauses.py` unchanged and passing). The
commands ran against a real gate's journals on the host; nothing ran against GitHub.

- S-136-1: a real gate's `ticks.jsonl` holds a LAUNCH line whose `waits` names its session, subject, ready, from and seconds, and its other lines carry none; read `gate.ready_times`, which reads only the change check's pulls, the kept list read, handed.json and the session logs, and `gate.tick_waits`; `test_s136_1_*` in `tests/test_gate_waits.py`, asserting the tick's reads are the change check, sweep and tiers alone, passing; holds
- S-136-2: read `history.subject_ready`, the latest of a pull's `updatedAt`, the replaced hand's log end and its due time; `test_s136_2_*`, passing; holds
- S-136-3: read the same function's listed-issue branch, adding the closed blockers' newest `closedAt`; `test_s136_3_*`, passing; holds
- S-136-4: read the due time `gate.ready_times` takes from a hand past `retry_hours`, its backoff's `until`, or its `idle_days` wake; `test_s136_4_*`, passing; holds
- S-136-5: read the `seen` fallback, precheck.json's `pending` as the tick found it, else the tick's `at`; `test_s136_5_*`, passing; holds
- S-136-6: read `gate.tick_waits` and `Ready.wait`, whole seconds to the session's process start, else its LAUNCH tick's end, with a later ready time read as the start; `test_s136_6_*`, including a launch with no `started`, passing; holds
- S-136-7: read `history._waits`; `test_s136_7_*`, a line without `waits` and each malformed shape failing naming its line, passing; holds
- S-136-8: `shipmill history --waits --since 1d` on a real gate printed `1 wait, p50 .., p90 .., max .. (updated 1); sessions at once: ..` and one indented line naming `#N`, the wait, `(updated)` and the session's first 8 characters; read `history.nearest_rank`; `test_s136_8_*`, including the nearest-rank ranks and `no wait recorded in that window`, passing; holds
- S-136-9: the same run printed the peak and the time at each count down to 0; read `history.session_spans` and `at_once`, clipped to the window and to `uncovered`, the no-data rule the chart's `missing` now reads too; `test_s136_9_*`, with an unended session to the newest tick's end, a null `ended` uncounted and a gap over an hour counted in none, passing; holds
- S-136-10: `shipmill history --since 2h --until 3h` exited 2 naming both times, and `--waits --chart` exited 2; `test_s136_10_*`, with `--until`'s forms, its default of now, and the tick lines and waits it bounds, passing; holds
- S-136-11: `shipmill history --waits --fleet --since 7d --json` printed `since`, `until` and `repos`, one entry per gate job each with `repo`, `waits`, `summary` and `at_once`; `test_s136_11_*`, passing; holds
- S-136-12: read `skills/github-ship-watch/SKILL.md`'s Metrics section, naming `--waits` and `--until` and the p90 wait and the peak of sessions at once as G-1's plan check's numbers; `test_s136_12_*`, passing; holds
