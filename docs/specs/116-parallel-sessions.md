# S-116: A gate runs more than one session at a time, up to a cap

status: built
serves: G-1

## Problem

A gate starts at most one session per repo: a tick that finds a session running starts none
(shipmill/shipmill#1520). Two independent ready items queue behind each other, so the second
waits for the whole of the first session, often tens of minutes, before any session takes it.
G-1 counts that wait in `issue_to_release_p90`, and the maintainer's accepted plan for G-1
(shipmill/shipmill#1919, W-6) names it as one of the gate's three gaps; its check asks that "two
independent ready items in one repo run in sessions at once".

What holds the gate to one session today (`src/shipmill/gate.py`):

- `gate.json` records only the last launch (session, pid, start time, item); every launch
  overwrites it, so a second live session would be lost to the tick that reads it
- `busy()` returns RUNNING while `claude agents` lists any running session for the repo, and the
  still-working check returns RUNNING while the one launch's process lives
- Sessions start in the gate's checkout, which a tick refreshes (`refresh()`, a detached checkout
  of `origin/<default>`); that is safe only because a tick with a live session decides before the
  refresh
- A usage limit or GitHub's limit is read from the end of the last launch alone (`noted_pause`
  reads `gate.json`), so the end of any other session would go unread

The preconditions the issue named are on `main` or approved: spec 089 (a gate waits after a
session by why it ended), spec 095 (an outside failure ends a session by its cause), spec 114 (one
budget per GitHub limit on a host), and spec 102 (an issue is never worked by two sessions at
once, W-5, whose build is open). This spec builds on them and changes nothing for a repo that
sets no cap.

## Behaviour

This amends spec 046 (the tick's order and the walk), spec 048 (`gate.json`, `tick.json`,
RUNNING and STALLED), spec 061 (the cut item), spec 087 (the sandbox's write scope), spec 089 and
spec 095 (ends and pauses), spec 091 (`shipmill status --summary`), and spec 044 (`shipmill
factory`), in `src/shipmill/gate.py`, `src/shipmill/walk.py`, `src/shipmill/agents.py`,
`src/shipmill/status_summary.py`, `src/shipmill/status.py`, `src/shipmill/factory.py`,
`src/shipmill/doctor.py`, `src/shipmill/sandbox.py` and `src/shipmill/cli.py`.

### The cap

A new `[agents]` key, `max_sessions` (`src/shipmill/agents.py`), an integer from 1 to 8, defaults
to 1: the most gate sessions that run at once in the repo. It lives in `.github/shipmill.toml`
like every setting (D-4), and its default changes nothing on upgrade (D-63). With
`max_sessions = 1` every tick decides, launches, and writes its state exactly as before this spec:
one live session holds the repo, it starts in the gate's checkout, and `gate.json`, `tick.json`,
and `shipmill gate --json` carry no key this spec adds.

The cap applies in `[agents] mode = "headless"` (D-17), where the gate tracks each session by its
own process. In interactive mode the gate reads `max_sessions` as 1, and `shipmill doctor` warns
that it does (see the open questions, Q-3).

A **live session** is a launch in `gate.json` whose process runs (D-17: its pid and recorded start
time), or a session `claude agents` lists for the repo that the gate didn't launch. A session that
waits on the user still decides WAITING, as `busy()` does today.

### `gate.json` records every live launch

`gate.json` keeps today's object for the newest launch, and gains `live`: a list of every other
launch whose session's end isn't recorded yet, each an object in the same form. With
`max_sessions` above 1 each launch object also records `worktree`, the path of the session's
worktree. A `gate.json` without `live`, as written before this spec, reads as its one launch and
no other. At `max_sessions = 1` no `live` key is ever written, since no launch happens while
another session lives.

Every tick checks each launch in `gate.json` on its own:

- **Running:** its process runs; its log's last write is read for spec 048's stall check
- **STALLED:** its log was silent for `[agents] stall_minutes`; the tick stops that session's
  process group as spec 048 does, whatever the other sessions do, and it stays live until its
  process is gone
- **Ended:** its process is gone; its end is read from its own log as spec 089 and spec 095 read
  it (`ok`, `limit`, `auth`, `error`, `github_limit`, `disk`), recorded on its own hands in
  `handed.json`, and its claims are released (spec 102). The launch leaves `live` on that tick,
  and its worktree is removed as below

### A tick under the cap starts another session

The one-session rule of `busy()` becomes a count. With `max_sessions = M`:

- **At the cap** (M or more live sessions), the tick decides RUNNING and starts none. Its line
  names each live session, `<n> of <M> sessions running: session <id8> on <item>, running <m>
  min; ...`, and it reads from GitHub only what a RUNNING tick reads today (D-118: the kept hold,
  no change check)
- **Under the cap**, the tick goes on as a tick with no session goes on today: the pre-check, the
  hold, the refresh of the gate's checkout, the pauses, the App, the change check, and the walk
  (spec 046, spec 103)
- **Room** is M minus the live sessions. The walk stops once it holds as many untaken items as
  the room, or the tiers end, and the tick launches one session per item in walk order, each
  claimed (spec 102) and recorded in `handed.json` before its session starts (Q-1). With room 1
  the walk stops at the first untaken item, as D-58 says
- **Taken** gains the live sessions: a subject (an issue or pull request number) or an item
  handed to a live session is never handed again while that session lives, whatever
  `retry_hours` says, and in every tier that names it. A spec 102 claim whose holder is `gate
  <session id>` of one of this gate's live sessions reads as handed, never as "claimed by another
  holder"
- **One subject per session:** with M above 1, an item with subjects (tiers 3, 4, and 6, spec
  061) is handed cut to its first untaken subject in the row's order; its other subjects stay
  untaken for the next launch, on this tick or a later one (Q-2). With M at 1 the cut item keeps
  every untaken subject, as today

A walk that finds nothing untaken decides UNCHANGED or QUIET as today, and its line names the
live sessions after its reason.

### A worktree per session

With M above 1, each session starts in its own git worktree,
`<gate checkout>/.claude/worktrees/gate-<session id>`, which the tick creates after its refresh
with `git worktree add --detach` at `origin/<default>`'s tip, the same commit the refresh checked
out. The session's working directory is that worktree, so it reads the `[agents]` section,
`CLAUDE.md` and the skills of that commit. No session runs in the gate's checkout itself, so a
tick refreshes it while sessions live; the refresh's rules (`require_dedicated`, the untracked
files moved aside, D-66's catch-up) are unchanged.

- **The sandbox** (spec 087): a sandboxed session's `sandbox.filesystem.allowWrite` names its own
  worktree in place of the gate's checkout; the main working tree's `.claude/worktrees`, the git
  common dir, the uv cache, the ledger (spec 114), and each `[agents.sandbox] write` entry stay.
  So a session writes neither the gate's checkout nor another session's worktree outside the
  shared paths
- **Removal** (D-12, D-91): the gate created the worktree, so the gate removes it, on the tick
  that records its session's end, with `git worktree remove` (never `--force`), only when `git
  status --porcelain` in it prints nothing (untracked files count), no other worktree lies inside
  it, and its `HEAD` is contained in `origin/<default>` or in a local branch (Q-4). A worktree that
  fails any of these is kept, the tick says why in one line, each prune step (spec 045) tries it
  again by the same rule, and `shipmill factory`'s worktrees check lists it as `kept: gate session
  <id8>: <why>`. Spec 002's prune keeps judging it as today (a detached `HEAD` keeps it), so
  nothing a session left unlanded is lost

### Pauses hold every live session

A pause belongs to the credential or the GitHub bucket, not to one session, so it holds the
whole gate:

- A `limit` or `auth` end of **any** launch in `gate.json`, not only the newest, writes its
  credential's pause (spec 089), and a `github_limit` or `disk` end writes the host's or the
  bucket's pause (spec 095, spec 114), on the tick that records that end
- While a pause holds, a tick under the cap decides PAUSED, naming the pause and the live
  sessions, and starts none, whatever room is left; a tick at the cap decides RUNNING as above
- Live sessions are not stopped by a pause (Q-5): each ends on its own, and its end is read on
  its own, so a second session that runs into the same usage limit ends `limit`, drops its hands,
  and counts no attempt (S-089-6)
- Spec 102's renewal runs for each live session: a tick that finds a session still working renews
  that session's claims as S-102-9 says, and the tick that records its end releases them

### What the reports show

- `tick.json` and `shipmill gate --json` gain `live`, written only with M above 1: one object per
  live session, `session`, `item`, `minutes`, `log_grew` (as `running` holds them, S-048-16) and
  `worktree`. `running` keeps naming the newest live session, so a reader of spec 048's record
  reads what it read before
- `shipmill status --summary`'s gate line (spec 091) names each live session, `session <id8> on
  <item>`, joined by commas, and with M above 1 says `<n> of <M> sessions`; `shipmill status
  --json`'s gate record gains `live`, the same list
- `shipmill factory`'s sessions check (spec 044) lists each live gate session with its item, its
  minutes, and with M above 1 its worktree
- `ticks.jsonl` (spec 113): a LAUNCH tick's line names each session it started and the item
  `gate.json` records for it
- D-122's log deletion keeps the log of every session `gate.json` names, `live` included

### Documentation

`skills/shipmill-setup/SKILL.md` (The gate) and `docs/install.md` (the `[agents]` keys) describe
`max_sessions`: its default, that it applies in headless mode, that each session runs in its own
worktree, and that a usage limit then drains up to M times faster.

### Open questions

Each departs from a `D-n` entry or chooses between designs the maintainer may want to weigh. The
spec follows the recommendation; an answer that takes another option revises it.

- **Q-1: several launches on one tick.** D-58 says a walk stops at the first item no session was
  handed, and D-118 runs the change check at most once in any `--every` minutes. With one launch
  per tick, the second ready item waits for the next change check, which runs only once the
  pre-check sees GitHub move, at most once in any `--every` minutes (15 by default), or after 60
  minutes with no move (spec 103), past the plan's 5-minute wait.
  Recommended: a tick with room R walks on until it holds R untaken items and launches one
  session per item, on one change check and one hold read (refines D-58; D-118's reads unchanged).
  Other option: one launch per tick, and a launch that leaves room and an untaken item marks a
  gate-side change due, so the next tick runs the change check before `--every` has passed
  (refines D-118, and costs one more change check per launch)
- **Q-2: one subject per session.** Spec 061 hands a session the whole item cut to its untaken
  subjects, so two ready issues in one `HANDOFF_DUE` row go to one session, which runs them one
  after the other. Recommended: with M above 1, a session is handed one subject, which is what
  "two independent ready items run in sessions at once" needs; D-87's one-by-one hands are
  unchanged. Other option: keep the whole cut item per session, so parallelism comes only from
  different items
- **Q-3: interactive mode stays at one session.** An interactive session can wait on the user and
  is tracked through `claude agents`, not its process (D-17 covers headless only). Recommended: the
  cap applies in headless mode, and interactive mode reads it as 1 with a `doctor` warning. Other
  option: cap interactive sessions too, each started with `claude --bg` in its own worktree
- **Q-4: the gate removes its session's worktree.** D-12 and D-91 say whoever creates a worktree
  removes it once its pull request merges, and the prune removes only what spec 002 proves
  landed; a session's worktree is detached and has no pull request, so spec 002's prune would
  keep it for good. Recommended: this is the creator's removal under D-12, with the proof above
  (clean, nothing nested, `HEAD` contained in `origin/<default>` or a branch), and needs no new
  `D-n`. Other option: record a new `D-n` that lets the prune judge a detached `gate-<id>`
  worktree whose session ended
- **Q-5: a pause doesn't stop live sessions.** Stopping them would save little: a session past a
  usage limit gets no more model calls, and spec 114's reserves already refuse its GitHub reads
  near the limit. Stopping one mid-push could leave a half-written branch. Recommended: leave
  them to end on their own. Other option: on a pause, stop every live session as a STALLED tick
  stops one

## Acceptance criteria

- S-116-1: `[agents] max_sessions` defaults to 1, and the config refuses a value that isn't an integer from 1 to 8
- S-116-2: with `max_sessions` absent or 1, a tick with a live session decides RUNNING, WAITING, or STALLED as before this spec, a launch starts its session in the gate's checkout, and `gate.json`, `tick.json`, and `shipmill gate --json` carry no `live` key and no `worktree`
- S-116-3: with `max_sessions` above 1, `gate.json` holds the newest launch as today's object and `live`, every other launch whose end isn't recorded, each with its `worktree`; a `gate.json` written before this spec reads as one launch and no other
- S-116-4: each launch in `gate.json` is checked on its own on every tick: of two live launches, one whose process is gone has its end read from its own log, recorded on its own hands, and its claims released, and it leaves `live` on that tick, while the other stays live and running
- S-116-5: of two live launches, one whose log was silent for `stall_minutes` is stopped as spec 048 stops one, and the other is not
- S-116-6: with `max_sessions = M` above 1 and M live sessions (launches whose process runs, plus sessions `claude agents` lists for the repo that the gate didn't launch), a tick decides RUNNING `<M> of <M> sessions running: ...` naming each, starts none, and makes no change check; with fewer it goes on to the pre-check, the change check, and the walk
- S-116-7: a tick under the cap never hands a subject or an item handed to a live session, whatever `retry_hours` says and in whichever tier it appears, and reads a spec 102 claim held by `gate <id>` of its own live session as handed, not as claimed by another holder
- S-116-8: with room R, the walk stops once it holds R untaken items or the tiers end, and the tick launches one session per item in walk order, each claimed and recorded in `handed.json` before its session starts; with room 1 the walk stops at the first untaken item
- S-116-9: with `max_sessions` above 1, an item with subjects is handed cut to its first untaken subject in the row's order, and its next subject goes to the next launch; with `max_sessions = 1` the cut item keeps every untaken subject
- S-116-10: with `max_sessions` above 1, each session starts with its working directory `<gate checkout>/.claude/worktrees/gate-<session id>`, a worktree created detached at the commit the tick's refresh checked out, and a tick with live sessions under the cap refreshes the gate's checkout
- S-116-11: a sandboxed session started with `max_sessions` above 1 has its own worktree in `sandbox.filesystem.allowWrite` and not the gate's checkout, with the rest of S-087-5's entries unchanged
- S-116-12: the tick that records a session's end removes its worktree with `git worktree remove` without `--force` when it is clean (untracked files count), holds no other worktree, and its `HEAD` is contained in `origin/<default>` or a local branch; otherwise it keeps it, prints why, retries it on each prune step, and `shipmill factory` lists it as `kept: gate session <id8>: <why>`
- S-116-13: a `limit` or `auth` end of a launch in `live`, not the newest, writes its credential's pause, and a `github_limit` or `disk` end of one writes the host's or the bucket's pause, on the tick that records the end
- S-116-14: while a credential, host, or bucket pause holds, a tick under the cap decides PAUSED naming the pause and the live sessions, starts no session, and stops none of the live ones
- S-116-15: a tick that finds two of its sessions still working renews each one's claims as S-102-9 says, and releases each one's claims on the tick that records its end
- S-116-16: with `max_sessions` above 1, `tick.json` and `shipmill gate --json` carry `live`, one object per live session with `session`, `item`, `minutes`, `log_grew`, and `worktree`, and `running` names the newest live session
- S-116-17: `shipmill status --summary` names each live session as `session <id8> on <item>` and, with `max_sessions` above 1, `<n> of <M> sessions`; `shipmill status --json` carries `live`; `shipmill factory`'s sessions check lists each live gate session with its item, minutes, and worktree
- S-116-18: a LAUNCH tick's `ticks.jsonl` line names each session it started with its item, and D-122's deletion keeps the log of every session `gate.json` names, `live` included
- S-116-19: in `[agents] mode = "interactive"`, the gate reads `max_sessions` above 1 as 1, and `shipmill doctor` warns naming the key
- S-116-20: `skills/shipmill-setup/SKILL.md` and `docs/install.md` describe `max_sessions` as "Documentation" says

## Out of scope

- **Sessions across hosts:** two gates on one repo, on one host or two, share only spec 102's
  claims; this cap counts one gate's sessions, and no cap spans gates
- **Landing collisions:** concurrent rebases and CI runs on the default branch when several
  sessions land at once are github-pr-triage's to handle (D-119's behind check, the merge gate),
  as they are for a person's merges today
- **Measuring the wait and the sessions at once:** a 7-day record of the wait from a ready change
  to its session and of the sessions running side by side is W-7 of shipmill/shipmill#1919, its
  own spec; this spec only writes `live` where W-7 can read it
- **A cap per tier or per kind of item,** or a release lane that runs alone: every item counts
  toward the one cap
- **Sharing a usage budget between sessions:** the cap is a count; how much of the account's
  usage M sessions spend is the maintainer's choice of M
- **Interactive sessions above one,** unless Q-3 is answered the other way

## Decisions relied on

- D-4: the one setting, `[agents] max_sessions`, lives in `.github/shipmill.toml`
- D-15: a hold starts no session, and sessions already running finish, all of them
- D-17: each headless session is tracked by its own recorded pid and start time
- D-58: a tick checks for change first and walks the tiers in order (refined by Q-1)
- D-242 (supersedes D-63): the default of 1 changes nothing for a repo upgrading shipmill alone
- D-87: the gate hands an item's subjects one by one, recorded in `handed.json`; the state folder
  stays a cache of the gate's own launches (N-2)
- D-212: whoever creates a worktree removes it (D-12's rule, carried by D-24, D-91 and D-212), so the
  gate removes each session's worktree it created; the prune removes only what it proves landed,
  and a kept session worktree stays for it
- D-100: each handed session's end is read from its own log, and a limit or auth end pauses the
  credential on the whole host
- D-112: a `github_limit` or `disk` end pauses the host
- D-118: a tick at the cap reads only what a RUNNING tick reads
- D-122: session logs `gate.json` names are kept
- D-124: GitHub's limits are kept per bucket, and a paused bucket launches nothing

## Issues

- shipmill/shipmill#2211: S-116-1, S-116-2, S-116-3, S-116-4, S-116-5
- shipmill/shipmill#2212: S-116-6, S-116-7, S-116-8, S-116-9
- shipmill/shipmill#2214: S-116-10, S-116-11, S-116-12
- shipmill/shipmill#2213: S-116-13, S-116-14, S-116-15
- shipmill/shipmill#2216: S-116-16, S-116-17, S-116-18
- shipmill/shipmill#2215: S-116-19, S-116-20

## Verification

Checked on `main` at 9c4a7e8a, with the criteria's tests run (139 passed) and the code read:

- S-116-1: `AgentsConfig.max_sessions` in `src/shipmill/agents.py` reads `table.integer("max_sessions", default=1, low=1, high=MAX_SESSIONS)` with `MAX_SESSIONS = 8`; `tests/test_gate_live_launches.py` (S-116-1 tests) pass, delivered by #2328
- S-116-2: at `max_sessions = 1` a launch starts in the gate's checkout and writes no `live` or `worktree`, and a live session decides RUNNING or STALLED as before; `tests/test_gate_live_launches.py` (S-116-2 tests) pass, delivered by #2328
- S-116-3: `gate.json` carries the newest launch and `live`, each with its `worktree`, and one written before the spec reads as one launch; `tests/test_gate_live_launches.py` (S-116-3 tests) pass, delivered by #2328
- S-116-4: an ended live launch records its end on its own hands, releases its claims, and leaves `live`, while the other stays running; `tests/test_gate_live_launches.py` (S-116-4 tests) pass, delivered by #2328
- S-116-5: only the live launch silent for `stall_minutes` is stopped; `tests/test_gate_live_launches.py` (S-116-5 tests) pass, delivered by #2328
- S-116-6: `LiveSessions` in `src/shipmill/gate.py` counts own launches plus `claude agents` sessions the gate didn't launch and writes `<n> of <M> sessions running: ...`; at the cap no change check runs; `tests/test_gate_max_sessions.py` (S-116-6 tests) pass, delivered by #2333
- S-116-7: a live session's subject and item are never handed again, and its own `gate <id>` claim reads as handed; `tests/test_gate_max_sessions.py` (S-116-7 tests) pass, delivered by #2333
- S-116-8: with room R the walk stops at R untaken items and launches one session each in order, claimed and recorded first; room 1 stops at the first; `tests/test_gate_max_sessions.py` (S-116-8 tests) pass, delivered by #2333 (the end journal of a multi-launch tick by #2359)
- S-116-9: above 1 an item is cut to its first untaken subject, at 1 it keeps every untaken subject; `tests/test_gate_max_sessions.py` (S-116-9 tests) pass, delivered by #2333
- S-116-10: `add_session` in `src/shipmill/ops/worktrees.py` runs `git worktree add --detach <checkout>/.claude/worktrees/gate-<session id>` at the refreshed `HEAD`; `tests/test_gate_session_worktrees.py` (S-116-10 tests) pass, delivered by #2335
- S-116-11: `sandbox_where` takes the session's worktree in the checkout's place and keeps the common dir and the other entries; `tests/test_gate_session_worktrees.py` (S-116-11 test) passes, delivered by #2335
- S-116-12: `remove_sessions` runs `git worktree remove` without `--force` only when `why_kept` finds no nested worktree, an empty `git status --porcelain --untracked-files=all`, and `HEAD` in a local branch or `origin/<default>`; `src/shipmill/factory.py` lists `kept: gate session <id8>: <why>`; `tests/test_gate_session_worktrees.py` (S-116-12 tests) pass, delivered by #2335
- S-116-13: a `limit`, `auth`, `github_limit`, or `disk` end of a live launch writes its pause on the tick that records it; `tests/test_gate_live_pauses.py` (S-116-13 tests) pass, delivered by #2332
- S-116-14: a pause under the cap decides PAUSED naming the live sessions and stops none, and at the cap decides RUNNING; `tests/test_gate_live_pauses.py` (S-116-14 tests) pass, delivered by #2332
- S-116-15: two sessions still working each have their claims renewed, then each released at its end; `tests/test_gate_live_pauses.py` (S-116-15 tests) pass, delivered by #2332
- S-116-16: `tick.json` and `shipmill gate --json` carry `live` with `session`, `item`, `minutes`, `log_grew`, and `worktree`, and none at 1; `tests/test_gate_live_record.py` (S-116-16 tests) pass, delivered by #2339
- S-116-17: `shipmill status --summary` names each live session and `<n> of <M> sessions`, `--json` carries `live`, and `shipmill factory`'s sessions check lists each with item, minutes, and worktree; `tests/test_gate_live_record.py` (S-116-17 tests) pass, delivered by #2339
- S-116-18: a LAUNCH tick's `ticks.jsonl` line names each session it started with its item, and D-122's deletion keeps every log `gate.json` names, `live` included; `tests/test_gate_live_record.py` and `tests/test_history.py` (S-116-18 tests) pass, delivered by #2339
- S-116-19: `sessions_cap` in `src/shipmill/gate.py` reads 1 outside headless mode, and `src/shipmill/doctor.py` warns naming `[agents] max_sessions`; `tests/test_doctor_max_sessions.py` (S-116-19 tests) pass, delivered by #2452
- S-116-20: `skills/shipmill-setup/SKILL.md` (The gate) and `docs/install.md` (the `[agents]` keys) describe the default, headless only, a worktree per session, and the faster drain of a usage limit; `tests/test_doctor_max_sessions.py` (S-116-20 test) passes, delivered by #2452
