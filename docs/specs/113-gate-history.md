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

A tick whose walk read a tier (#2486) adds `rows`, every row the walk read in the same
`{"kind", "numbers"}` form, and `not_taken`, the open issues the walk can't take: `{"at", "count",
"issues"}`, `at` the time of the tier 6 read the list comes from and each issue `{"number",
"state", "holder", "step"}`, the first 50 of `count`. A tick that walked nothing leaves both out,
`not_taken` too, which `tick.json` carries in full on any tick whose `snapshot.json` keeps tier
6's readings.

A tick a shipmill error ends appends its ERROR record the same way, with no session and no
findings. A dry run appends nothing. `tick.json` keeps its shape, save the optional
`not_taken` (#2486).

### The session's end

On a tick whose decision is one the gate reaches only once no session of it runs (QUIET,
UNCHANGED, SESSION_DEAD, PAUSED, LAUNCH, PYPI_WAIT, HOOKS_FAILED), each session a journalled
LAUNCH started that has no line in `sessions.jsonl` yet gets one, save the session this tick
launched, after the tick's own line goes in `ticks.jsonl`:

```json
{"session": "<uuid>", "item": "ISSUES NEW #12", "launched": "<ISO>", "ended": "<ISO>", "seconds": 1680, "subtype": "success", "cost_usd": 1.23}
```

`ended` is the session log's last write, and `seconds` the wall-clock span from the session's
launch to that write. `subtype` and `cost_usd` come from the log's last `result` event
(`subtype`, `total_cost_usd`), null when no result says. A result's `duration_ms` is not read:
a multi-turn session writes one `result` per turn, and the last counts its own turn alone
(#2116). Lines already in `sessions.jsonl` keep the `seconds` they were written with. A session with no log, an interactive one's, has `ended`, `seconds`, `subtype`,
and `cost_usd` null. A result field of another type than Claude Code writes fails the step.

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

- S-113-1: a real tick appends tick.json's record to `ticks.jsonl` with its `ended`, `session`, `item`, `tier`, and `findings` (kind and numbers, no detail); an ERROR tick appends too, and a dry run appends nothing
- S-113-2: a LAUNCH tick's line names the session it started and the item gate.json records for it
- S-113-3: on a settled tick, each journalled session without an end gets one line in `sessions.jsonl`, from its log's last `result` event (subtype, total_cost_usd) and the log's last write, its seconds the wall-clock span from launch to that write, never a result's duration_ms, exactly once; a RUNNING tick records none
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

## Verification

- S-113-1: `test_s113_1_*` (tests/test_history.py) runs a QUIET tick, an ERROR tick, and a dry run through `gate()` and reads `ticks.jsonl`, holds
- S-113-2: `test_s113_2_*` (tests/test_history.py) runs a headless LAUNCH and reads its line's session and item, holds
- S-113-3: `test_s113_3_*` (tests/test_history.py) records a launched session's end from a stream-json log once, and none on a RUNNING tick, holds
- S-113-4: `test_s113_4_*` (tests/test_history.py) reads a missing log as a null end and a string `total_cost_usd` as `history failed:`, holds
- S-113-5: `test_s113_5_*` (tests/test_history.py) prunes old journal lines and old logs, sparing the named sessions', holds
- S-113-6: `test_s113_6_*` (tests/test_history.py) runs `shipmill history` in text, JSON, and fleet form, and with a bad `--since`, holds
- S-113-7: `test_s113_7_*` (tests/test_history.py) runs `shipmill gate` and reads the time on each line, holds
