# S-113: A gate keeps its history: a tick journal, each session's end, and shipmill history

status: built
serves: G-1

## Problem

A maintainer can't see what a gate did over a day (shipmill/shipmill#1965). `tick.json` is the
structured record of a tick, but each tick overwrites it; `handed.json` says a hand's session
ended, not when, for how long, or at what cost; and the gate's text log has no time on any
line. On 2026-12-01 a day's history had to be rebuilt by hand from the session logs, and every
tick that launched nothing (`QUIET`, `UNCHANGED`, `RUNNING`), the ones that explain idle time,
was lost. Meanwhile the session logs are never deleted: one Mac held about 1.4 GB of them.

## Behaviour

### The tick journal

After a real tick writes `tick.json` (spec 048), it appends one line to `ticks.jsonl` in the
gate's state folder (`src/shipmill/gate.py`, `src/shipmill/history.py`): the object `tick.json`
holds, plus

- `ended`: when the tick ended, an ISO time with its offset
- `session` and `item`: the session a LAUNCH started and its item's brief line, null otherwise
- `tier`: the tier of the item a LAUNCH hands, null otherwise
- `findings`: the decision's rows, each `{"kind": ..., "numbers": [...]}`, its kind (spec 046)
  and the numbers its subject names; never a row's detail, which anyone who edits an issue
  controls
- `starts` (#2484): on a tick that started sessions, when each began, `{"<uuid>": "<ISO>"}`,
  read on the gate's clock right after its process (or `claude --bg`) started

Amended in #2484, `tick.json`, and so each line, also holds

- `precheck.why`, on a tick whose pre-check ran the change check: each reason it ran, in order:
  `moved`, `pending`, `no precheck.json` or `no change check yet`, `outside wait` (the 60
  minutes since a change check that found a wait on another repo's item, #2483), the gate
  side's reason (`no cursor.json`, `claim lapsed`, `retry_hours`, `idle_days`, `session ended`,
  `sweep due`, `land window`), `comment #N` (a trusted person's comment, D-146), and `--walk`
  or `--sweep`; a tick whose change check didn't run writes no `why`. The decision line ends
  `; checked: <why>`
- `sweep`: `true`, `false`, or the back-off a due sweep waited for, `{"until": ..., "count": ...}`
- `phases`: the seconds of each phase that ran, of `token`, `precheck`, `change_check`, `tier1`
  to `tier7`, `sweep`, `preflights`, `verify`, `claims`, `session_start`, `prune`, and
  `catch_up`, timed on a monotonic clock; a phase that didn't run is left out
- `prune` and `catch_up`, as `--json` builds them: `tick.json` is written once the decision
  stands, as before, and again after the prune and the catch-up with them and every phase,
  and only then does the tick's line go in `ticks.jsonl`

A tick whose walk read a tier (#2486) adds `rows`, every row the walk read in the same
`{"kind", "numbers"}` form, and `not_taken`, the open issues the walk can't take: `{"at", "count",
"issues"}`, `at` the time of the tier 6 read the list comes from and each issue `{"number",
"state", "holder", "step"}`, the first 50 of `count`. A tick that walked nothing leaves both out,
`not_taken` too, which `tick.json` carries in full on any tick whose `snapshot.json` keeps tier
6's readings.

A tick a shipmill error ends appends its ERROR record the same way, with no session and no
findings, its phases those it ran before it failed. A dry run appends nothing. A line written
before #2484 or #2486, without these keys, reads as before.

### The session's end

On a tick whose decision is one the gate reaches only once no session of it runs (QUIET,
UNCHANGED, SESSION_DEAD, PAUSED, LAUNCH, PLUGIN_MISSING, and in an earlier release PYPI_WAIT and HOOKS_FAILED), each session a journalled
LAUNCH started that has no line in `sessions.jsonl` yet gets one, save the session this tick
launched, after the tick's own line goes in `ticks.jsonl`:

```json
{"session": "<uuid>", "item": "ISSUES NEW #12", "launched": "<ISO>", "ended": "<ISO>", "seconds": 1680, "subtype": "success", "cost_usd": 1.23, "end": "ok", "is_error": false}
```

`launched` is the session's own start, as its LAUNCH line's `starts` keeps it (#2484), or that
tick's start for a line written before it; `ended` is the session log's last write, and
`seconds` the wall-clock span from `launched` to that write, the session's own run, never the
gate's walk before it. `subtype` (Claude Code's field), `is_error`, and `cost_usd` come from
the log's last `result` event (`subtype`, `is_error`, `total_cost_usd`), null when no result
says. `end` is how the session ended as the gate reads it (spec 089, spec 095: `ok`, `limit`,
`auth`, `error`, `github_limit`, `disk`, `no_github`), or `stopped` for a session a STALLED
tick named or gate.json records stopping, whatever its log says; `shipmill history` and its
chart name the end by it, and by `subtype` on a line without it. A result's `duration_ms` is
not read: a multi-turn session writes one `result` per turn, and the last counts its own turn
alone (#2116). Lines already in `sessions.jsonl` keep the `seconds` they were written with. A
session with no log, an interactive one's, has `ended`, `seconds`, `subtype`, `cost_usd`,
`end`, and `is_error` null. A result field of another type than Claude Code writes fails the step.

### Retention

After appending, the tick drops the lines of `ticks.jsonl` whose `at`, and of `sessions.jsonl`
whose `launched`, is more than 30 days old, and deletes each `sessions/<uuid>.log` not written
for 30 days, save the logs of the session `gate.json` names and of every session `handed.json`
names (D-122). The 30 days is fixed; no config key sets it.

As the prune (D-56), a shipmill error in this step is the decision's `history_error`, the line
`  history failed: <first line>` in the tick's text, and changes nothing else in the tick.

### shipmill history

`shipmill history [--since WHEN] [--json] [--fleet]` (`src/shipmill/cli.py`) reads the two
journals and prints one line per tick that started at `WHEN` or later, in time order, in the
reader's local time: `09:15-09:16 QUIET no change since ...`, and for a LAUNCH its item, its
session, and the session's end, `09:20-09:21 LAUNCH ISSUES NEW #12: session <uuid>, ended 09:48
after 28 min, success, $1.23`. `WHEN` is `today` (the default, the local midnight), `<N>h`,
`<N>d`, a date `YYYY-MM-DD` (its local midnight), or an ISO time with its offset; anything else
exits 2 naming the forms. `--json` prints `{"since": ..., "ticks": [...]}`, each tick its
journal line plus `session_end`, the session's line or null. `--fleet` reads every gate job on
this host from its job's `WorkingDirectory`, as `queue --fleet` finds them (spec 094), each text
line starting with its repo, and `--json` prints `{"since": ..., "repos": [{"repo": ..., "ticks":
[...]}]}`. It reads no GitHub and writes nothing.

### The text log

`shipmill gate`'s text lines, which the launchd job's log holds, each start with the UTC time
they were printed, `2026-12-01T09:15:02+00:00 QUIET: ...`. `shipmill status` and ship-watch's
`watch_state.py`, which read the log's last decision line, read each line without its time. `--json` is unchanged but for the
new `history_error` key.

## Acceptance criteria

- S-113-1: a real tick appends tick.json's record to `ticks.jsonl` with its `ended`, `session`, `item`, `tier`, and `findings` (kind and numbers, no detail), and (#2484) its `precheck.why` when the change check ran, `sweep`, the `phases` that ran, `prune`, and `catch_up`; an ERROR tick appends too, and a dry run appends nothing
- S-113-2: a LAUNCH tick's line names the session it started and the item gate.json records for it
- S-113-3: on a settled tick, each journalled session without an end gets one line in `sessions.jsonl`, from its log's last `result` event (subtype, is_error, total_cost_usd) and the log's last write, its seconds the wall-clock span from the session's own start (its LAUNCH line's `starts`, else that tick's start) to that write, never a result's duration_ms, and its `end` as the gate reads it, `stopped` for one the gate stopped as stalled, exactly once; a RUNNING tick records none
- S-113-4: a session with no log records a null end, and a result field of the wrong type is the tick's `history failed:` line, changing nothing else
- S-113-5: the journals drop records older than 30 days, and a session log not written for 30 days is deleted unless gate.json or handed.json names its session
- S-113-6: `shipmill history` prints one line per tick since `--since`, a LAUNCH with its session's end, `--json` one object, `--fleet` every gate job's journal, and an unknown `--since` exits 2
- S-113-7: each text line `shipmill gate` prints starts with its UTC time

## Out of scope

- A tick's GitHub spend and duration in `tick.json`: shipmill/shipmill#1848 and #1882; the journal carries whatever `tick.json` holds, so it gains them when they land
- A config key for the retention: 30 days for every gate until someone needs another window
- Interactive sessions' ends: they leave no log, so their end stays null

## Decisions relied on

- D-17: headless sessions write `sessions/<uuid>.log`; D-122 changes only its deletion
- D-56: a step after the decision fails on its own line, as the prune does
- D-4: no new settings, so nothing goes in `.github/shipmill.toml`

## Issues

- shipmill/shipmill#1965: S-113-1, S-113-2, S-113-3, S-113-4, S-113-5, S-113-6, S-113-7

S-113-1 and S-113-3 were amended in shipmill/shipmill#2484.

## Verification

- S-113-1: `test_s113_1_*` (tests/test_history.py) runs a QUIET tick, an ERROR tick, and a dry run through `gate()` and reads `ticks.jsonl`, holds; `test_s113_1_*` (tests/test_gate_journal_why.py) reads `why`, `sweep`, `phases`, `prune`, and `catch_up` for a pre-check move, a sweep, a quiet tick, and a first and a forced tick, holds
- S-113-2: `test_s113_2_*` (tests/test_history.py) runs a headless LAUNCH and reads its line's session and item, holds
- S-113-3: `test_s113_3_*` (tests/test_history.py) records a launched session's end from a stream-json log once, and none on a RUNNING tick, holds; `test_s113_3_*` (tests/test_gate_journal_why.py) counts a session from its own start and reads `end` for an is_error 403 (`auth`), a usage limit (`limit`), and a stalled stop (`stopped`), holds
- S-113-4: `test_s113_4_*` (tests/test_history.py) reads a missing log as a null end and a string `total_cost_usd` as `history failed:`, holds
- S-113-5: `test_s113_5_*` (tests/test_history.py) prunes old journal lines and old logs, sparing the named sessions', holds
- S-113-6: `test_s113_6_*` (tests/test_history.py) runs `shipmill history` in text, JSON, and fleet form, and with a bad `--since`, holds
- S-113-7: `test_s113_7_*` (tests/test_history.py) runs `shipmill gate` and reads the time on each line, holds
