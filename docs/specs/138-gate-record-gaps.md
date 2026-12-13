# S-138: The gate's record says what each session did, follows live in one time zone, names QUIET's holds, and checks a pre-check move at once

status: built
serves: G-15

## Problem

On 2026-12-10 the maintainer followed the shipmill/shipmill gate through a morning (shipmill
0.278.1) to see what it picked, what each session did, and why it waited
(shipmill/shipmill#2568). The gate's own record couldn't answer, so a session had to dig through
state files and session logs, and the change check's window cost a launch up to 15 minutes for
no saving:

1. **What a session did is not in the record.** `shipmill history` ends a session with `ended
   09:45 after 22 min, ok, $15.70`. What it did (landed #2522, refused and fixed #2540, #2541
   and #2506, asked nothing) is only in the last `result` event of `sessions/<id>.log`, read with
   `jq`. shipmill/shipmill#2484 recorded how a session ended (`end`); nothing records what it did
2. **The LAUNCH line names fewer items than the session took.** `LAUNCH PRS_OPEN
   shipmill/shipmill #2507 #2517 #2522: session 2de3451e…`, while that session's report covers ten
   pull requests. Above `max_sessions` 1 a LAUNCH tick that started several sessions shows only
   the first
3. **No live view.** Following the gate means `tail -f` on its log and a `jq` filter over a
   session's stream-json log
4. **`shipmill history` mixes time zones.** The left column is local time, the decision text
   UTC: `09:53-09:53 QUIET change seen at 07:53; the change check runs at 08:01 (--every 15)`
5. **QUIET doesn't say the work is held.** From 21:03 to 05:56 UTC every line read `QUIET no
   change …; in flight: … 2 fail CI (#2521, #2523) … 8 conflict with main …`. That the gate held
   them because each was handed within `retry_hours`, until 06:08, was said once, on the 21:03
   `UNCHANGED` line
6. **The window between change checks saves nothing.** A tick inside `--every` still runs the
   pre-check; on a move it only sets `pending`, and the change check waits for the window (07:53
   seen, 08:01 due, 08:06 launch). The pre-check already gates the change check, so the window
   adds latency, not savings

## Behaviour

Adds: `shipmill history --follow`, the `summary` and `touched` keys of `sessions.jsonl`; it adds no file of the tree, and the files it names are of the gate's state directory as specs 048, 103, 113 and 136 write them: `ticks.jsonl`, `sessions.jsonl`, `tick.json`, `precheck.json`, `handed.json`, `cursor.json`, `gate.json`

This amends spec 113 (the journals and `shipmill history`), spec 048 (QUIET's in-flight line),
spec 103 (when the change check runs), and spec 136 (the `seen` ready time), in
`src/shipmill/gate.py`, `src/shipmill/history.py`, `src/shipmill/cli.py`, and
`src/shipmill/launchd.py`. It adds no setting (D-4) and no GitHub read. Spec 136 is approved
and not built: the parts here that touch its `--waits` and `seen` (S-138-8, S-138-9, S-138-16)
are built after it, or with it.

### 1. What a session did

It builds on what spec 113 and shipmill/shipmill#2484 already read, and restates none of it: the
end step that writes a session's line in `sessions.jsonl` already reads the log's last `result`
event (`subtype`, `is_error`, `total_cost_usd`) and records `end`. Spec 134's outcome marker is
not reused here: it says why a session left its subject unmoved, on GitHub, read by a later walk;
this says what the session did, from its own log, for every session.

- **The prompt.** The headless prompt's closing paragraph (`headless_paragraph`, spec 005) gains
  one sentence, placed before its last one (S-062-11's `Before you end, …`, which stays last):
  start the final message with one line saying what you did, naming each item by `#N` (for
  example `Landed #2522; fixed and pushed #2540, #2541; asked nothing`)
- **`summary`.** The same end step reads the last `result` event's `result` text and records its
  first non-empty line as `summary`: one leading markdown marker dropped (a run of `#`, or a `>`,
  `-` or `*`, each followed by a space), every control character (U+0000 to U+001F, U+007F to
  U+009F) removed, runs of whitespace made one space, and the line cut to 200 characters with
  `…` as its 200th. With no `result` event or an empty text, `summary` is null. A `result` that
  is not a string fails the step as spec 113's type check does
- **`touched`.** The end step reads, in the same log, each Bash tool use whose command runs
  `shipmill gh issue <verb> <N>` or `shipmill gh pr <verb> <N>` (through `uvx shipmill==<pin>`
  too), for a write verb (`comment`, `edit`, `close`, `reopen`, `merge`, `review`, `ready`), with
  no `-R`/`--repo` or one naming the gate's repo, whose `tool_result` has `is_error` false; and
  each `shipmill gh issue create` or `pr create` so read, whose result prints the gate repo's
  `/issues/<N>` or `/pull/<N>` URL. `touched` is those numbers, each once, ascending; `[]` when
  none, null for a session with no log
- A line of `sessions.jsonl` written before this has neither key and reads as both null; a line
  with only one of them is malformed, as spec 113 holds its other later keys
- `shipmill history`'s end reads `ended 07:45 after 22 min, ok, $15.70: Landed #2522; …` with
  the summary, and the touched numbers the LAUNCH didn't hand follow as `; also #2521 #2526`. The
  summary is printed for the maintainer alone: no prompt, comment or GitHub write ever carries it

### 2. LAUNCH names every session and every item handed

A LAUNCH tick's history line names every session the tick started (`TickLine.started()`, the
`launches` key of spec 116 above `max_sessions` 1), each with its item and the numbers its
findings name, as one line does today, and each with its own end: one line per session, the
first carrying the tick's span and decision, each later one indented under it. `--json` is
unchanged but for `session_ends`, one entry per started session in launch order, beside the
existing `session_end` of the first.

### 3. `shipmill history --follow`

`shipmill history --follow [--since WHEN] [--json] [--fleet]` prints the history since `WHEN` as
today, then keeps running and prints each tick line appended to `ticks.jsonl`, and each session
end appended to `sessions.jsonl` as its own line, `07:45 session 2de3451e ended after 22 min, ok,
$15.70: <summary>`, as they come. It reads the journals again when either file's size or
modification time changed, at most once a second, and never prints a tick (by its `at`) or a
session end (by its session) twice, so the retention step's rewrite of a journal (spec 113)
prints nothing again. A malformed line fails it as `history` fails (exit 2, naming the line).
With `--json` each item is one JSON object on its own line: `{"tick": ...}` or `{"session_end":
...}`. With `--fleet` it follows every gate job's journals, each line starting with its repo. It
reads no GitHub and writes nothing, and exits 0 on SIGINT or SIGTERM. `--follow` with `--chart`,
`--waits` or `--until` exits 2 naming both flags.

### 4. One time zone

`shipmill history` prints every time in UTC, as the gate's own text log (S-113-7), its decision
text, and the times GitHub shows: the tick span, a session's `ended`, `--follow`'s lines, and
spec 136's `--waits` lines (S-136-8 printed local time). Its `--since` and `--until` take
`today` and `YYYY-MM-DD` as UTC midnight; `<N>h`, `<N>d` and an ISO time with its offset are
unchanged. `--help` says the times are UTC. `--json` keeps ISO times with their offset. The chart
(spec 115) keeps the host's local zone, which it names on its axis, and with `--chart` `today`
and `YYYY-MM-DD` stay the local midnight.

### 5. QUIET says which work is handed, and until when

Both QUIET lines' in-flight part (S-048-22) gains, for the open pull requests it lists as failing
CI, conflicting with the default branch, or waiting to land, the agent's work, the ones
`handed.json` holds a hand for (D-87): `handed: #2521, #2523 until 06:08 UTC; #2540 until
09:12 UTC`, grouped by when each hand falls due and ordered by it, placed after the pull-request
groups. Each hand falls due at:

- its error backoff's `until` when it has one (D-100), else its `at` plus `retry_hours`, as
  `Handed` reads it in `src/shipmill/walk.py`
- for a hand whose session runs, `while its session runs` in place of a time
- for an idle hand (D-111) that waits on an item, `until <owner/repo>#<N> changes`; for one that
  names none, its `at` plus `idle_days` when it hasn't been handed on time yet, else `until it
  changes`

A time on the tick's own UTC day reads `HH:MM UTC`; a time on another UTC day names its date,
`until 2026-12-14 09:12 UTC`, since an idle hand's `at` plus `idle_days` is often days away and
a bare `09:12 UTC` reads as today (shipmill/shipmill#2641).

The hands are read from `handed.json` and `[agents] retry_hours` from the config, both local; a
tick reads no GitHub for them. A pull request in those groups with no hand is listed as before
only. `tick.json`'s `in_flight` gains `handed`, `[{"number": N, "until": "<ISO>" | null, "why":
"retry" | "running" | "idle", "waits": "<owner/repo>#<N>" | null}]`, `waits` naming the item an
idle hand waits on and null otherwise, so `shipmill status`, which rebuilds the QUIET line from
`tick.json`, prints `until <owner/repo>#<N> changes` as the gate does (shipmill/shipmill#2641). A
`handed` entry without `waits` loads with null. shipmill/shipmill#2486 gives the walk's record
the same for every open issue; this is the tick's one line.

### 6. A pre-check move runs the change check at once (departs from D-118)

This departs from D-118 (and the D-58 timing it refines), D-146 and D-156's "a move is pending",
and proposes a new `D-n` below to supersede them:

- A tick with no session of the gate working (no running, waiting or still-working session at
  `max_sessions` 1; room under the cap above it, spec 116) runs the pre-check as today. When it
  moved, or a gate-side change is due (`retry_hours`, `idle_days`, the sweep, a dead last
  session, a lapsed claim, the outside wait of D-156, the land window, no `cursor.json` or no
  change check yet), the change check runs on that tick: no `--every`, no `pending`, no `tried`,
  and no QUIET `change seen at <HH:MM>; the change check runs at <HH:MM> (--every <N>)` line
- A tick that ran the change check and whose reads failed, or whose walk stopped before it
  settled (a preflight stop, or a launch withdrawn or lost to another holder, #2200), writes no
  `cursor.json` (as today) and saves `precheck.json` with the reads it started the tick with, not
  this tick's, so the next pre-check reads the same move and runs the change check again; this
  replaces what `pending` does for #2200 today
- D-146's attribution read (S-103-25 to S-103-30) has no window to open and is gone; `precheck.json`
  stops keeping `writer`
- `precheck.json` loses `pending`, `tried` and `writer`; a file that has them loads, they are
  ignored, and the next save drops them. `tick.json`'s `precheck` drops `due`; `precheck.why`
  never names `pending`. A journal line with either reads as before
- `shipmill gate --every N` is still accepted, so a launchd job written before this keeps
  running, and is read by nothing; its help says so. `shipmill launchd` writes no `--every` into
  a job, accepts and ignores its own `--every`, and takes `--check-every` from 1 to 1440 (default
  5); `cli_fix` writes a job again without `--every`, keeping its `StartInterval`
- Spec 136's `seen` ready time (S-136-5) is the tick's `at`, as there is no `pending`
- The skills and docs that say the change check runs at most once in any `--every` minutes
  (`skills/shipmill-setup/SKILL.md`, `skills/github-ship-watch/SKILL.md`, `docs/install.md`,
  `docs/gate-walk.md`) say it runs on the tick that sees a move

The cost: a busy repo whose sessions don't hold the gate runs the change check on each tick
that sees a move, up to one every `--check-every` minutes (12 an hour at the default 5) where
the window allowed 4; a quiet repo runs none more than today. A tick whose session works reads
nothing (D-157), so the gate's own session's writes run no change check while it works. This
host ran shipmill/shipmill at `--every 5` from 2026-12-10, a trial of the same behaviour.

### Decision to record

The build records it with the next free number on its base once the maintainer approves this
spec:

- **D-n: A pre-check move runs the change check on the same tick, with no window**
- Rule: Supersedes D-118's clause that the change check runs at most once in any `--every`
  minutes, D-146, and D-156's "a move is pending"; the rest of D-118 (the pre-check, the hold
  read before every change check, a launch only after a change check), D-58's reads and walk,
  D-156's sweep floor and outside wait, and D-157 stand. A gate tick with no session of the gate
  working runs the change check whenever its pre-check moved or a gate-side change is due. A
  tick whose change check failed or whose walk didn't settle keeps the pre-check reads it started
  with, so the next pre-check sees the move again. precheck.json keeps no pending, tried or
  writer; `shipmill gate --every` is accepted and read by nothing
- Why: the pre-check already gates the change check, so the window only delayed a seen move,
  by up to `--every` minutes (07:53 seen, 08:06 launch on 2026-12-10, #2568); the change check's
  cost now follows the moves, at most one per tick
- Applies to: `src/shipmill/gate.py`, `src/shipmill/launchd.py`, `src/shipmill/cli.py`,
  `docs/specs/103-gate-fast-change.md`, `docs/specs/136-session-wait.md`, `docs/gate-walk.md`,
  `docs/install.md`, `skills/shipmill-setup/SKILL.md`, `skills/github-ship-watch/SKILL.md`,
  `shipmill gate`, `shipmill launchd`, `precheck.json`
- Supersedes: D-146

## Acceptance criteria

- S-138-1: the headless prompt's closing paragraph asks the session to start its final message with one line saying what it did, naming each item by `#N`, and still ends with S-062-11's sentence
- S-138-2: a session's `sessions.jsonl` line carries `summary`, the first non-empty line of its last `result` event's text with one leading markdown marker dropped, control characters removed, whitespace collapsed, and cut to 200 characters ending `…`; null with no result or an empty text; a non-string `result` is the tick's `history failed:` line
- S-138-3: a session's line carries `touched`, the ascending numbers of this repo's items named by its successful `shipmill gh issue|pr <write verb> <N>` tool uses (through `uvx` too) and by the URLs its successful `create` calls print; a failed call, a read verb, and another repo's `-R` add none; `[]` with none, null with no log
- S-138-4: a `sessions.jsonl` line without `summary` and `touched` reads as both null, and one with only one of them fails naming its line
- S-138-5: `shipmill history` ends a session with its summary after its end, and names the touched numbers its LAUNCH didn't hand as `; also #N …`
- S-138-6: a LAUNCH tick that started several sessions prints one history line per session, each with its item, its numbers and its own end, and `--json` gives `session_ends`, one per session in launch order
- S-138-7: `shipmill history --follow` prints the history since `--since`, then each tick line and each session end appended to the journals, each once, a journal rewritten by the retention step printing nothing again; `--json` prints one object per line; `--fleet` prefixes each line with its repo; it reads no GitHub, writes nothing, and exits 0 on SIGINT or SIGTERM
- S-138-8: `--follow` with `--chart`, `--waits` or `--until` exits 2 naming both flags
- S-138-9: `shipmill history` and `--waits` print every time in UTC, and `--since`/`--until` read `today` and `YYYY-MM-DD` as UTC midnight; `--json`'s times keep their offset, and `--chart` keeps the local zone and the local midnight
- S-138-10: a QUIET line whose in-flight part lists a pull request failing CI, conflicting, or waiting to land that `handed.json` holds a hand for adds `handed: #N … until HH:MM UTC` (`until YYYY-MM-DD HH:MM UTC` for a time on another UTC day than the tick's), grouped and ordered by due time, its time being the backoff's `until`, else `at` plus `retry_hours`; `while its session runs` for a running session; for an idle hand `until <owner/repo>#<N> changes` when it waits on an item, else `at` plus `idle_days` until it was handed on time and `until it changes` after; and makes no GitHub read for it
- S-138-11: `tick.json`'s `in_flight` carries `handed`, one entry per such pull request with its `until`, `why` and `waits` (the item an idle hand waits on, else null), an entry without `waits` loading with null, so `shipmill status` prints the same `until <owner/repo>#<N> changes` as the gate's QUIET line
- S-138-12: a tick with no session of the gate working whose pre-check moved runs the change check on that tick whatever `checked` says, and no tick decides QUIET `change seen at … the change check runs at …`
- S-138-13: a tick whose change check's reads failed, or whose walk stopped before it settled, saves `precheck.json` with the reads it started with, so the next tick's pre-check reads the move and runs the change check
- S-138-14: no tick makes D-146's attribution read; `precheck.json` saves no `pending`, `tried` or `writer`, and one written with them loads; `tick.json`'s `precheck` has no `due`, and `why` never names `pending`
- S-138-15: `shipmill gate --every N` is accepted and changes nothing; `shipmill launchd` writes no `--every` into a job, accepts and ignores its own, and takes `--check-every` from 1 to 1440; `cli_fix` writes a job again without `--every`, keeping its `StartInterval`
- S-138-16: a LAUNCH tick's `seen` ready time (spec 136) is the tick's `at`
- S-138-17: `skills/shipmill-setup/SKILL.md`, `skills/github-ship-watch/SKILL.md`, `docs/install.md` and `docs/gate-walk.md` say a pre-check move runs the change check on the same tick, and none says it waits for `--every`

## Out of scope

- Why a session left a subject unmoved (`waits-on`, `held`, `nothing`): spec 134's outcome marker, read by a later walk. This spec's `summary` is the session's own line, for the maintainer
- Items a session worked on without a `shipmill gh` write (a push alone, a read): a push is usually followed by a comment, which `touched` reads
- The walk's record of every open issue, taken or not, with its state and holder, and whether a pull request waiting for an independent review is an item of tier 3 (the 08:06 launch #2568 saw, not explained): shipmill/shipmill#2486
- Removing `shipmill gate --every` and `shipmill launchd --every`: they stay accepted so existing jobs keep running; removing them is its own change once no job carries them
- The chart's time zone: spec 115 names its zone on the axis, so it mixes none
- A live view of one session's own stream-json log: `--follow` prints its end, not its steps

## Decisions relied on

- D-4: no new setting, so nothing goes in `.github/shipmill.toml`
- D-17: headless sessions write `sessions/<uuid>.log`, which the end step reads
- D-54: sessions write to GitHub through `shipmill gh` as the App, so its write calls are what `touched` reads
- D-58: the change check's reads and the walk are unchanged; only when it runs changes, through D-118
- D-87: `handed.json` holds a hand per subject, which QUIET's `handed:` part reads
- D-100: an error end's backoff `until` is when such a hand falls due
- D-111: an idle hand waits for a change, so it reads `until it changes`
- D-118: the pre-check and the hold read before every change check stand; its `--every` window is superseded by the `D-n` above
- D-122: the journals keep 30 days and their rewrite is what `--follow` must not print again
- D-179: the `D-n` above, recorded in #2635; it supersedes D-146, as its window is gone
- D-156: the sweep floor and the outside wait stand; its "a move is pending" is superseded by the `D-n` above
- D-157: a tick whose session works at `max_sessions` 1 reads nothing, so the gate's own session's writes run no change check
- D-158: the pre-check's head read still settles the default branch's fetch

## Issues

- shipmill/shipmill#2632: S-138-1, S-138-2, S-138-3, S-138-4, S-138-5, S-138-6
- shipmill/shipmill#2634: S-138-7, S-138-8, S-138-9
- shipmill/shipmill#2633: S-138-10, S-138-11
- shipmill/shipmill#2635: S-138-12, S-138-13, S-138-14, S-138-15, S-138-16, S-138-17

## Verification

Checked on main at ece0390c plus the pull request closing shipmill/shipmill#2641 (#2632, #2633,
#2634 and #2635 closed). The tests naming each criterion pass there (`tests/test_history_session_did.py`,
`tests/test_history_follow.py`, `tests/test_gate_quiet_handed.py`, `tests/test_gate_precheck_move.py`
and `tests/test_launchd_precheck.py`, with `tests/test_gate_switch.py` and `tests/test_status.py`
passing). Nothing ran against GitHub.

- S-138-1: read `gate.headless_paragraph`; `test_s138_1_*` in `tests/test_history_session_did.py`, passing; holds
- S-138-2: read the end step's `summary`, the first non-empty line of the last `result` event cleaned and cut; `test_s138_2_*`, a non-string `result` the tick's `history failed:` line, passing; holds
- S-138-3: read `gate.session_touched`, successful write verbs and create URLs on the gate's repo alone; `test_s138_3_*`, a failed call, a read and another repo adding none, passing; holds
- S-138-4: read the `sessions.jsonl` load, both keys absent reading as null and one alone failing; `test_s138_4_*`, passing; holds
- S-138-5: read `shipmill history`'s session end, the summary after it and `; also #N` for the numbers the LAUNCH didn't hand; `test_s138_5_*`, passing; holds
- S-138-6: read the LAUNCH tick's line per started session and `--json`'s `session_ends`; `test_s138_6_*`, passing; holds
- S-138-7: read `history.follow`, each tick and session end printed once across a retention rewrite; `test_s138_7_*`, with `--json`, `--fleet`, SIGINT and a malformed line, passing; holds
- S-138-8: `test_s138_8_follow_refuses_chart_waits_and_until_naming_both`, passing; holds
- S-138-9: `test_s138_9_*`, UTC times, `--json`'s offsets, and `--chart`'s local zone and midnight, passing; holds
- S-138-10: read `gate.hand_held`, `handed_pulls` and `InFlight.held`, a time dated against the tick's UTC day (#2641); `test_s138_10_*` in `tests/test_gate_quiet_handed.py`, including a time on another day and `status` dating it by the tick's day, passing; holds
- S-138-11: read `HandedPull.record` and `gate._handed_pulls`, `waits` written and an entry without it loading with null (#2641); `test_s138_11_*`, including `status` printing `until <owner/repo>#<N> changes`, passing; holds. `plugin.SWITCH_FLOOR` is the release that writes `waits` (D-164), `test_2641_*` in `tests/test_gate_switch.py`
- S-138-12: `test_s138_12_*` in `tests/test_gate_precheck_move.py`, a move running the change check on its tick, passing; holds
- S-138-13: `test_s138_13_*`, failed reads and an unsettled walk leaving the move for the next tick, passing; holds
- S-138-14: `test_s138_14_*`, no attribution read, no `pending`, `tried` or `writer`, and no `due`, passing; holds
- S-138-15: read `launchd.cli_fix`; `test_s138_15_*` in `tests/test_launchd_precheck.py`, passing; holds
- S-138-16: `test_s138_16_a_launch_ticks_seen_ready_time_is_the_ticks_at`, passing; holds
- S-138-17: `test_s138_17_the_docs_say_a_move_runs_the_change_check_on_the_same_tick`, passing; holds
