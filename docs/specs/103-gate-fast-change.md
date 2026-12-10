# S-103: A gate acts on a change within minutes, and its session starts from the gate's read

status: approved
serves: G-1

## Problem

A change on GitHub reaches a gate session's first step late, twice over
(shipmill/shipmill#1626, grouping #1515 and #1518):

- **The gate notices late.** The gate polls on its launchd interval, 15 minutes by default
  (`src/shipmill/launchd.py`, `DEFAULT_EVERY`), so "a maintainer's answer, a failed check or a
  new issue waits 7.5 minutes on average, up to 15, before anything reacts" (#1518). Polling
  more often multiplies the GraphQL change check's points by the same factor (spec 046), and the
  hold read before it (`gh issue list`, GraphQL too) with it, so the delay can't be cut by
  turning the interval down
- **The session reads it all again.** The tick read the state seconds before it launched the
  session, and the change check's data is already in `known.json` for the tier reads, but the
  session gets none of it: its prompt says "Rerun watch_state.py for the details"
  (`src/shipmill/gate.py`, `UNTRUSTED`), and it reads the repo in full. #842 measured that as
  "17 to 31% of a headless session's main-thread time (36 min in one repo, 22.5 min in
  another), 44 to 121 s a call" (#1515)
- **Each walk reads tier 6 whole.** A walk that reaches tier 6 runs `triage_state.py` over every
  open issue, though the change check already knows which few items changed since the cursor
  (#1515, "Updating the snapshot by changes only")

The requests come from the maintainer's own fleet of 24 gates on one host. Success, from #1626:
a gate notices a change within minutes (the `--check-every` interval, 5 by default) at no more GraphQL points an hour than today; a
session launched on a state nothing changed since reads no repo state before its first step and
decides as a session that read it fresh would.

## Behaviour

This spec extends spec 046 (the change check, the tiers, `cursor.json`, `known.json`), spec 061
(handing by subject, `handed.json`), and spec 093 (the tick's reads go as the App's read token:
every read below that a tick makes goes as spec 093 says). It has three parts, each buildable
on its own in this order: the pre-check, the session's snapshot, and the patched tier 6 read.

Adds: `precheck.json` and `snapshot.json`, files of the gate's state directory, never of the tree, as are the ones it reads from specs 046, 048, and 061: `cursor.json`, `known.json`, `handed.json`, and `tick.json`

### Part 1: the pre-check

**What it reads.** A set of conditional REST reads (`If-None-Match` with the ETag GitHub gave
last time), each reduced to a digest of the fields that matter:

| Read | Digest | A move means |
|---|---|---|
| `repos/{repo}/issues?state=all&sort=updated&direction=desc&per_page=1` | the newest item's number and `updated_at` | an issue or pull request was opened, edited, commented on, labelled, pushed to, or closed: this covers spec 046's updated items, a pull request's new head, its labels and draft state, the open incidents, and the `shipmill-hold` issues |
| `repos/{repo}/git/ref/heads/{default}` | the head SHA | the default branch moved |
| `repos/{repo}/releases/latest` | the tag, or none on a 404 | a new release |
| `repos/{repo}/actions/workflows/{file}/runs?per_page=10`, one per watched workflow (`watched()`, D-58) | each run's id, status, and conclusion | a release or operate run started or finished |
| `repos/{repo}/actions/runs?per_page=10` | `total_count`, and each run's id, status, and conclusion | an Actions run started or finished anywhere in the repo: the default head's and the open pull requests' checks, which don't move a pull request's `updated_at` (#1518) |

A 304 answer is no move. A 200 answer is a move only when its digest differs from the one kept,
so a new ETag over the same content (another token, a header GitHub changed) is no move. A
failed read (anything but 200, 304, and the latest release's 404) is a move: the tick goes on to
the change check, which fails as a failed read does today (S-008-11).

The digest rules live once, in `skills/github-ship-watch/scripts/precheck.py` (Python 3.10, the
standard library, `gh api -i`), which the gate runs and `watch_state.py` imports (Part 2).

**What it keeps.** `precheck.json` in the gate's state directory, beside `cursor.json`: each
read's path, ETag, and digest; `checked`, when the change check last ran; `tried`, when a tick
last set out to run it with its hold read (so `--every` spaces a held or failed try too);
`pending`, when a move
was first seen that no change check has read yet, or null; `hold`, the open `shipmill-hold`
issues the last hold read found; `flight`, what was in flight at the last change check (spec
048); and `outside` (amended in #2483), whether the last change check found an open pull
request's `Depends on` line or an idle hand's `waits` naming another repo's item (spec 092),
true in a file written before it. Like `handed.json` it is a cache of what the forge holds (N-2): deleted, the next tick
reads every answer as a move and runs the change check, never missing one. A dry run writes no
`precheck.json`.

**When the change check runs.** The pre-check is the tick's first GitHub read: it runs after the
Claude credential and the session list and `attend` (spec 003), before the hold check; at
`max_sessions` 1 a session still running or working, not stalled, decides first and no
pre-check runs
([Part 1, amended in #2499](#part-1-amended-in-2499-a-tick-while-the-session-runs-reads-nothing)). The
change check is **wanted** when the pre-check moved, `pending` is set, or a gate-side change is
due (no `cursor.json`, a hand past `retry_hours` not yet marked idle, a dead last session, a
sweep due, a pull request queued for the land window, spec 056; at `max_sessions` 1, the last
launch's session ended with no change check since its launch, amended in #2499), or there is no
`checked` yet.
The sweep, every `sweep_hours` (default 6), is the floor (amended in #2483, D-156): what the
pre-check can't see (an outside App's check run, a run that finished behind 10 newer ones, a
reaction) is read on the next change check another move runs, or on the sweep's. One gate
keeps a 60-minute floor: while `outside` is true, the change check is also wanted once `checked`
is 60 minutes or more ago, so the close of another repo's item that a pull request or an idle
hand waits on wakes it within 60 minutes (D-135). A repo whose pull requests wait on an outside
App's check run, which no pre-check read covers, sees that run up to `sweep_hours` late unless
something else moves; it shortens the wait with a lower `[agents] sweep_hours`, or asks in an
issue for its own pre-check read: one more conditional REST read of those check runs in
`precheck.py`'s `paths()`, kept and compared like the others. It **runs** when it is wanted and the later of `checked` and
`tried` is at least `--every` minutes ago, or there is neither. So the change check runs at most once in
any `--every` minutes, as it does today with the tick on that interval, save after a trusted
person's comment on an idle gate, which the amendment in #2209 runs at once.

- **Not wanted:** the tick reads nothing else from GitHub. It runs the hold, busy, and
  still-working checks with the hold `precheck.json` keeps, and when none of them decides, it
  decides QUIET `no change since <cursor>; pre-check unchanged`, ending with what was in flight
  at the last change check (spec 048). It runs no App check, no role resolution, and no
  `--refresh` fetch
- **Wanted, not yet due:** the tick sets `pending` (keeping an earlier one) and decides QUIET
  `change seen at <HH:MM>; the change check runs at <HH:MM> (--every <N>)`, reading nothing
  else from GitHub as above, save the one move that runs it at once
  ([Part 1, amended in #2209](#part-1-amended-in-2209-a-trusted-persons-comment-on-an-idle-gate))
- **Runs:** the tick goes on as today: `--refresh`, the hold read (which `precheck.json` then
  keeps), busy, still working, the App check, the roles, the change check, and the walk. Once
  the change check's reads went through it sets `checked` to the tick's start, clears
  `pending`, and records `outside`; a failed read keeps them, so the next tick that may tries
  again

A hold opened between change checks is read at the next one: a launch only ever follows a
change check, so the hold read before it still stops every launch (D-15). A paused credential
or host (specs 089, 095) is probed, and the App's identity checked, only on a tick that runs the
change check, so a shorter launchd interval probes no more often than today.

`{default}` is the default branch the last change check read, kept in `precheck.json`; before
the first, the checkout's `origin/HEAD`.

`--walk` and `--sweep` force the change check whatever `checked` says, for a run by hand.

**The intervals.** `shipmill gate` gains `--every N` (minutes, 5 to 1440, default 15): the
least time between two change checks. `shipmill launchd` keeps `--every N` (same range and
default) and passes it to the gate in the job's arguments, and gains `--check-every M` (minutes,
1 to N, default 5): the job's `StartInterval`, how often the pre-check runs. The default is 5,
not 2, on the maintainer's answer on the spec's pull request: each tick is a `uvx` start, and a
2-minute default on a host's fleet of gates is about 720 starts a day per gate. A job written
before this spec has no `--every` in the gate's arguments and its old `StartInterval`, so it
runs the pre-check on its old interval and the change check at most every 15 minutes: never
more points than before, and no faster until `shipmill launchd` writes it again.
`cli_fix` (`src/shipmill/launchd.py`) keeps a job's `--every` and `--check-every` when it
writes the job again; a job with no `--every` it writes at the 5-minute `--check-every`
default, its old `StartInterval` as its `--every`
([Part 1, amended in #2482](#part-1-amended-in-2482-old-jobs-at-5-minutes-and-the-renewals-token)).

**What it records.** `tick.json` (spec 048) and `shipmill gate --json`'s `walk` gain
`"precheck": {"moved": [<read>, ...], "requests": <n>, "not_modified": <n>, "due": <time> |
null}`: the reads that moved, the reads made, how many answered 304, and when a pending change
check runs.

### Part 2: the session starts from the gate's read

**The snapshot.** A walk that launches a session writes `snapshot.json` in the state directory
before the launch:

- `at`: the walk's start; `flags`: the state read's flags (`--trusted-only`, `--bot-login`, the
  role flags, `StateRead.flags()`), since rows read with other flags are other rows (D-16)
- `precheck`: the pre-check's digests the tick read, the snapshot's version of the forge
- `tiers`: the tiers the walk read, and `rows`: every row they printed, with the sweep's stored
  rows (spec 046), as `watch_state.py --json` prints them

It is a local cache of the forge, like `known.json` (N-2): the session never takes a row from it
without checking that the forge still matches.

**The prompt.** A launched session's prompt (`src/shipmill/gate.py`, `prompt`) replaces "Rerun
watch_state.py for the details" with `Run watch_state.py <owner/repo> --snapshot <path> <flags>
for the details: it reads the state again when it changed since the gate read it.`,
`<owner/repo>` being the repo the gate read, `<path>` the snapshot's absolute path, and `<flags>`
the flags the snapshot was read with, its `flags` (`StateRead.flags()`: the role flags,
`--trusted-only`, `--bot-login <slug>[bot]`), each argument shell-quoted as the path is
(`--bot-login 'shipmill-romamo[bot]'`). A gate whose read carries no flags names
`<owner/repo> --snapshot <path>` alone. `watch_state.py` takes the repo as its one required
positional, so a line without it exits 2 on a usage error and the session must guess the
missing argument (#2124). So the line, run as written, runs, and reads with the snapshot's
flags by construction: a headless gate's read carries at least `--trusted-only`, and a session
that left it off would always fall back (#1994). The bot line (#329) and the role line (S-036-5)
stay as they are: they tell the session which flags `triage_state.py` and every later
`watch_state.py` read take. The rest of `UNTRUSTED` is unchanged.

**The read.** `watch_state.py --snapshot PATH` (`skills/github-ship-watch/scripts/watch_state.py`)
uses the snapshot only when it is **fresh**:

- the file exists, reads as the JSON the gate writes, its `at` is less than 15 minutes old, and
  its `flags` equal the flags of this run
- the pre-check, run again now by `precheck.py` with the session's own token, gives the same
  digest for every read the snapshot holds

A fresh snapshot prints its rows, as `--json` or the table, for the tiers it holds and the
sweep's sections, and one stderr line `read from the gate's snapshot of <at> (tiers <span>)`.
It runs no GraphQL query and no REST read but the pre-check's. Anything else, a missing,
unreadable, old, or other-flags snapshot, or a moved digest, reads the state fresh exactly as
without `--snapshot`, after one stderr line `snapshot not used: <why>`. A snapshot is never an
error: the forge stays the source.

Only the session's first read moves to the snapshot. Every read a write depends on stays fresh
as today: `pr_gate.py` before a land, `triage_state.py` before a close or a label, and the
skills' other state scripts take no `--snapshot`.

The skills that tell a gate session to read the state first (`skills/github-ship-watch/SKILL.md`,
`skills/github-issue-triage/SKILL.md`, `skills/github-pr-triage/SKILL.md`) say to run the
`--snapshot` line the prompt names as written, its flags included, and that it falls back by
itself.

`watch_state.py` never takes the snapshot's own `flags` in place of the session's: the run's
flags decide which rows it prints, so a run with none, or other ones, reads fresh: snapshot rows
are used only with the flags they were read with (D-16, under Decisions relied on).

### Part 3: a walk patches tier 6 by the items that changed

`snapshot.json` also keeps `triage`: tier 6's reading of each open issue, by number: its
triage state and note as `triage_state.py --json` gives them; `links`, the numbers its reading
depends on (its `Depends on` lines, its parent and sub-issues, the members of a cycle through
it, the pull requests that name it); and `due`, the earliest time its reading changes by the
clock alone (a hand-off, an assignment, or a check falling due, a postpone's window), or null.
With them it keeps `inputs`, a digest of the repo-wide inputs tier 6 reads (the newest stable
tag, the milestones, the trusted roles), `reconciled`, when tier 6 was last read in full, and
`read`, when tier 6 was last read, patched or in full.

A walk that reads tier 6 runs `watch_state.py --tier 6 --known <known.json> --patch
<snapshot.json>`, and `triage_state.py` asks GitHub, in one query of its own, for the issues
and pull requests updated since `read` less 5 minutes. It doesn't take them from the change
check: that reads only open issues, so a closed blocker never shows there, and its cursor moves
on ticks whose walk never reaches tier 6. It reads again, by number, only:

- the issues and pull requests that query returns
- every issue whose `links` name one of those (the reverse index, built from `links`), so
  closing a blocker reads its dependents again and turns them from BLOCKED to UNBLOCKED
- every issue whose `due` has passed
- issues not in `triage`: a new one, or one the last read didn't reach

and keeps every other issue's reading from `triage`; an issue that query returns as closed
drops out. It reads every open issue, as today, when: `snapshot.json` has no `triage`, is
unreadable, or was read with other flags; `inputs` changed; the query returns more than 100
changes; a pull request merged since `read` opened a veto window (spec 067's notify window over
a spec's build issues), read as a merged pull request labelled `decided` that the query
returns; or `reconciled` is 24 hours or more ago.

**The reconciliation.** A full read with a `triage` to compare against compares each issue's
patched reading with the full one. A difference is a bug in the patching: the tick records
`"patch_drift": [<number>, ...]` in `tick.json` (spec 048) and prints `tier 6 patch drift:
#<N> <patched state> != <read state>` to stderr, one line each; the full read replaces `triage`
either way, and `reconciled` becomes the walk's start. The known gaps it covers: an event that
moves no `updated_at` (a reaction), a link to an item in another repo, and a new cycle of three
or more issues, which reads BLOCKED until then rather than CYCLE.

Tiers other than 6 read as today: tiers 1 and 3 already cost no read beyond the change check
(S-046-6), and tier 4 reads only the labelled items.

### Part 1, amended in #2209: a trusted person's comment on an idle gate

The `--every` window holds every move the pre-check sees until `--every` minutes have passed
since the last change check (S-103-4), so a maintainer's answer posted 3 minutes after one
waits 12 more before a session takes it up (shipmill/shipmill#2209). Most moves the window holds
back are the gate's own session writing on its subject; an answer while the gate is idle is the
move the maintainer waits on. This amendment lets that one move through and keeps the window
for every other, so S-103-6's bound holds as stated below. It refines D-118 by D-146.

**Who made the move.** The pre-check's issues read names the newest item's number and
`updated_at`, but not who changed it: the REST issue carries its author, never its last actor.
So telling the actor takes one more read, the **attribution read**:

| Read | Gives |
|---|---|
| `repos/{repo}/issues/comments?sort=updated&direction=desc&per_page=1` | the newest issue or pull request conversation comment's item (the number `issue_url` ends with), `updated_at`, `user.login`, and `author_association` |

The move is **a trusted person's comment** when all of these hold:

- the issues read moved on this tick (a 200 whose digest differs from the kept one), and its
  answer's newest item is the comment's item
- the comment's `updated_at` is no more than 5 seconds before that item's `updated_at`: the two
  stamps come from one write, so the comment is the item's last change; a later change (a
  label, a push, a review, a close, an edit of the body) leaves the item's newer
- the comment's `author_association` is `OWNER`, `MEMBER`, or `COLLABORATOR` (D-16)
- the comment's `user.login` is not the gate's writer kept in `precheck.json` (below)

Anything else keeps the window: a move by the writer, by an author outside those three
associations, or one the attribution read can't tell (a move other than a comment, a newest
comment on another item, a failed or unreadable attribution read, or no writer kept). A failed
attribution read is not a move of its own: the issues read already moved.

**When it runs at once.** A tick whose change check is wanted and not due (S-103-4) makes the
attribution read only when the issues read moved and no session of this gate is running,
waiting, or still working (the `busy` and `still_working` checks `prechecked` already makes,
`src/shipmill/gate.py`). When the move is a trusted person's comment, the change check **runs**
on that tick though `checked` or `tried` is under `--every` minutes ago: the hold read first (S-103-7),
then the change check and the walk as any run, and `checked` and `pending` as S-103-8 says. Every
other move sets `pending` and decides S-103-4's QUIET line, as before. A tick with a session of
this gate working makes no attribution read: the tick stops at RUNNING or WAITING as today, and
a move then waits for the window.

**The writer.** `precheck.json` gains `writer`: the login the gate's sessions write as, kept by
each change check whose reads went through. It is the App's login (`<slug>[bot]`, the identity
`as_app` returns) when `[agents] app_id` is set, the host's gh login (`host_login`, read once on
that tick) under `[agents] identity = "host"`, and null under `identity = "none"`. A
`precheck.json` written before this amendment has no `writer` key and loads with `writer` null,
not as malformed (`Prechecks.load`, `PRECHECK_KEYS`); with no writer kept, every move keeps the
window until the next change check keeps one. A dry run writes none.

**The bound.** The attribution read is a REST read through the tick's read token (spec 093) and
the bucket's ledger at tick priority (spec 114, D-124): at most one request a tick, on a tick
whose issues read moved, and no GraphQL point. Each early change check costs what any change
check costs (D-58), and needs a new comment by a trusted person other than the writer, seen on
a tick with no session of this gate working; it runs at most once a tick. So:

- S-103-6 holds as written for every move this amendment leaves to the window: the writer's,
  an untrusted author's, and a move the attribution read can't tell. A busy repository whose
  moves are its own gate's sessions and outsiders makes no more GraphQL requests than before
- With trusted people's comments, an hour of ticks makes at most S-103-6's count plus one
  change check per such comment, and never more change checks than ticks: 60 / `--check-every`
  an hour, 12 at the default 5, against 4 with `--every 15`, only while a trusted person
  comments on every tick with no session of the gate working. No cap on early checks is added:
  a second answer within `--every` minutes is the case #2209 exists for

**Where it is built.** `skills/github-ship-watch/scripts/precheck.py` gains the attribution
read's path and its reduction, and returns the issues read's newest number and `updated_at` with
a 200 answer (the digest is unchanged, so a kept `precheck.json` and a session's snapshot still
match); `src/shipmill/gate.py` makes the read in `prechecked`, keeps `writer` in `Prechecks`,
and sets it in `Prechecked.checked`. The pre-check's reads table, its digests, `precheck.py`'s
command line, and `watch_state.py --snapshot` are unchanged. The tests go in
`tests/test_gate_precheck.py`.

**Docs.** `skills/shipmill-setup/SKILL.md` (The gate), `docs/install.md` (Schedule it), and
`skills/github-ship-watch/SKILL.md` say the change check runs at most once in any `--every`
minutes save on a trusted person's comment while no session of the gate works, which runs it on
the next tick.

### Part 1, amended in #2499: a tick while the session runs reads nothing

At `[agents] max_sessions` 1, a gate's tick ran the pre-check, minting the tick's read token,
before it loaded `gate.json` and found its session still running: 584 RUNNING ticks across 29
gates in 5 days made 3,373 pre-check requests for a decision the local process check had already
made. D-157 moves that check first, for `max_sessions` 1 alone:

- With no `live` key in `gate.json`, right after `attend` and the bucket check (spec 114), the
  tick checks `busy()` and `still_working()`. A session still running, or a headless one still
  working, decides RUNNING with no pre-check and no hold read, and mints no token unless a
  renewal is due: the gate's own running session's claims are renewed when their lease is less
  than half its span away (S-102-9), and that renewal reads the claims with the tick's read
  token (the cached one while it has 30 minutes left, else one minted for it; amended in #2482,
  D-159) before writing them
- A held repo whose session runs reads RUNNING, naming the session, where it read HELD naming
  it; a hold doesn't stop a running session (D-15), and the next launch follows a fresh hold read
  as every launch does. A session waiting on the user, or a headless one stalled, goes on
  through the pre-check, the hold check, busy, and the stall's stop as before, so a held repo's
  stalled session still reads HELD and is left to a person (D-15)
- The first tick that finds the last launch's session ended, with no change check since its
  launch (`checked` at or before the launch's `at`), wants the change check, as a dead last
  session does; it runs once `--every` allows
- Above `max_sessions` 1 (spec 116) nothing changes

### Part 1, amended in #2482: old jobs at 5 minutes, and the renewal's token

Once a tick reuses its cached read token (#2539, spec 093 as amended there), a 5-minute tick
costs no mint, so the jobs written before this spec move to 5 minutes too:

- `cli_fix` writes a job with no `--every` in its gate's arguments at the 5-minute
  `--check-every` default, with its old `StartInterval` as its `--every` when that isn't 15, so
  its change check still runs no more often than its gate ran. Such a job on `shipmill@latest`
  is written again too, not kicked, since a kickstart keeps its interval.
  `skills/github-ship-watch/scripts/watch_state.py`'s `relaunch_fix` writes it the same way
- `shipmill doctor`, `shipmill status`, and `shipmill factory` report such a job that runs
  slower than every 5 minutes, though its CLI is current, with `cli_fix`'s fix: `the gate's
  launchd job predates spec 103 and runs every <N> minutes; write it again to run the pre-check
  every 5: <fix>`. shipmill still rewrites no job by itself (Out of scope)
- S-102-9's renewal on a running tick (the amendment in #2499) reads the claims with the tick's
  read token as every tick's read takes it: the cached one while it has 30 minutes left, so it
  mints none, else one minted anew (D-159, superseding D-157 on that point)

### Docs

- `skills/shipmill-setup/SKILL.md`, The gate, and `docs/install.md`: the pre-check every
  `--check-every` minutes, the change check at most every `--every`, and that an existing job
  speeds up once `shipmill launchd` writes it again
- `skills/github-ship-watch/SKILL.md`: `--snapshot` and `--patch`, and `precheck.py`
- Specs 046 and 061, under S-046-1 and S-046-3: a line saying spec 103 runs a pre-check before
  the change check and reuses the hold read between change checks

## Acceptance criteria

Part 1, the pre-check:

- S-103-1: a tick whose pre-check reads every answer 304 (or a 200 with the kept digest), with no `pending`, no gate-side change due, and either `outside` false, however long ago `checked` is, or `checked` under 60 minutes ago (amended in #2483), makes no GraphQL request, no REST request but the pre-check's reads, and no `--refresh` fetch, and decides QUIET `no change since <cursor>; pre-check unchanged`
- S-103-2: each of a newer `updated_at` on the newest issue or pull request, a moved default head, a new latest release, a changed run in a watched workflow's newest 10, and a changed `total_count` or run in the repo's newest 10 Actions runs reads as a move, and a tick with that move and `checked` and `tried` at least `--every` minutes ago runs the change check
- S-103-3: a 200 answer whose digest equals the kept one is no move, and a failed pre-check read is a move
- S-103-4: a move seen while `checked` is under `--every` minutes ago runs no change check, sets `pending`, and decides QUIET `change seen at <HH:MM>; the change check runs at <HH:MM> (--every <N>)`; the first tick at or after that time runs the change check though its own pre-check reads every answer 304; a trusted person's comment on an idle gate runs it at once instead (S-103-25, amended in #2209)
- S-103-5: with no `cursor.json`, a hand past `retry_hours` not yet idle, a dead last session, a sweep due, or a pull request queued for the land window, the change check is wanted without a pre-check move; with nothing else wanted, a tick runs it 60 minutes after `checked` only while the last change check recorded `outside` (an open pull request's `Depends on` line or an idle hand's `waits` naming another repo's item), and a gate without one, two hours after `checked`, runs none until a move or the sweep (amended in #2483)
- S-103-6: on a fake transport that counts GraphQL requests, 60 simulated minutes of ticks every 5 minutes, and again every 1 minute, with `--every 15` make no more GraphQL requests than the same 60 minutes of today's ticks every 15 minutes, under each of: nothing changes; one issue updated at minute 7; an issue updated every minute; and the change check runs at most once in any 15 minutes; it holds for every move the window keeps, and S-103-29 bounds the moves that run it at once (amended in #2209)
- S-103-7: a tick that runs no change check reads no hold from GitHub and decides HELD from the hold `precheck.json` keeps when it names an open `shipmill-hold` issue; a tick that runs the change check reads the hold first and keeps it, and no LAUNCH follows a tick that read no hold
- S-103-8: a change check whose reads went through sets `checked` to the tick's start, clears `pending`, and records `outside` (amended in #2483); a failed read changes neither; a dry run writes no `precheck.json`; a deleted `precheck.json` makes the next tick run the change check; a `precheck.json` with no `outside` key loads with `outside` true and no malformed error
- S-103-9: `shipmill gate --every` and `shipmill launchd --every` refuse a value outside 5 to 1440; `shipmill launchd --check-every` refuses one outside 1 to `--every`; the job's `StartInterval` is `--check-every` times 60 and its gate arguments carry `--every <N>`; with neither flag the job runs every 5 minutes with `--every 15`
- S-103-10: `cli_fix` writes a job again with its `--every` and `--check-every`, and a job with no `--every` in its gate's arguments, on any source `shipmill@latest` included, at the 5-minute `--check-every` default with its old `StartInterval` as its `--every` (amended in #2482)
- S-103-11: `tick.json` and `shipmill gate --json` record `precheck` with the reads that moved, the requests made, how many answered 304, and when a pending change check runs; `--walk` and `--sweep` run the change check whatever `checked` says; a tick that runs no change check runs no `/usage` probe (spec 089) and no host pause check (spec 095)

Part 2, the session's snapshot:

- S-103-12: a walk that launches a session writes `snapshot.json` with `at`, `flags`, `precheck`, `tiers`, and `rows`, the rows exactly those the walk's tiers printed and the sweep's, before the session starts; a dry run writes none
- S-103-13: a launched session's prompt names `watch_state.py <the gate's owner/repo> --snapshot <the snapshot's absolute path>` followed by the flags the snapshot was read with (its `flags`, `StateRead.flags()`), each argument shell-quoted, and none when the read carries none, and no longer says "Rerun watch_state.py for the details"
- S-103-14: `watch_state.py --json --snapshot` with a snapshot under 15 minutes old, the same flags, and every pre-check digest unchanged prints the snapshot's rows, which equal what `watch_state.py --json` restricted to the same tiers and sections prints on the same fake forge, and makes no GraphQL request and no REST request but the pre-check's
- S-103-15: `watch_state.py --snapshot` with a missing file, a file that isn't the JSON the gate writes, a snapshot 15 minutes old or more, other flags, or one pre-check digest moved prints the rows a run without `--snapshot` prints and one stderr line `snapshot not used: <why>`, and exits as that run does
- S-103-16: `pr_gate.py`, `triage_state.py`, and the skills' other state scripts take no `--snapshot`, so a read before a write is always fresh

Part 3, the patched tier 6 read:

- S-103-17: a walk after one issue was updated, with a `triage` read in full under 24 hours ago and unchanged `inputs`, makes `triage_state.py` read that issue and the issues whose `links` name it and no other, and the tier 6 rows it prints equal a full read's on the same fake forge
- S-103-18: closing an issue that another names in a `Depends on` line turns the other's reading from BLOCKED to UNBLOCKED in the patched read
- S-103-19: an issue whose `due` has passed is read again though nothing updated it, and a row that fell due by the clock alone reads the same patched as fresh
- S-103-20: no `triage`, one read with other flags, changed `inputs`, a merged pull request labelled `decided` updated since `read`, or `reconciled` 24 hours or more ago makes tier 6 read every open issue
- S-103-21: a full read whose reading of an issue differs from the patched one records `patch_drift` with that issue's number in `tick.json`, prints `tier 6 patch drift: #<N> <patched> != <read>` to stderr, and replaces `triage` with the full read
- S-103-22: `skills/shipmill-setup/SKILL.md`, `docs/install.md`, `skills/github-ship-watch/SKILL.md`, `skills/github-issue-triage/SKILL.md`, `skills/github-pr-triage/SKILL.md`, and specs 046 and 061 say what the Behaviour's Docs list and The read say

Part 2, amended in #1994:

- S-103-23: a headless gate with an App and resolved roles launches a session whose prompt's `--snapshot` line, split as a shell splits it and run against the same fake forge within 15 minutes with no digest moved, prints the stderr line `read from the gate's snapshot of <at> (tiers <span>)` and not `snapshot not used: it was read with other flags: ...`

Part 2, amended in #2124:

- S-103-24: a launched session's prompt's `--snapshot` line, from `watch_state.py` to the last argument before ` for the details`, split as a shell splits it and run with no argument added against the same fake forge, exits without a usage error (not 2 with `the following arguments are required: repo`), and its first positional is the gate's repo

Part 1, amended in #2209:

- S-103-25: a tick whose issues read moved, with `checked` and `tried` under `--every` minutes ago, no session of this gate running, waiting, or still working, and an attribution read whose newest comment is on the issues read's newest item, at most 5 seconds before its `updated_at`, by an `OWNER`, `MEMBER`, or `COLLABORATOR` whose login is not the kept `writer`, runs the change check on that tick: it reads the hold first, runs the change check and the walk, sets `checked` to the tick's start, and clears `pending`
- S-103-26: each of a newest comment by the kept `writer`, one whose `author_association` is anything but `OWNER`, `MEMBER`, or `COLLABORATOR`, one on another item than the issues read's newest, one more than 5 seconds before that item's `updated_at`, a failed or unreadable attribution read, and no `writer` kept, under S-103-25's other conditions, runs no change check, sets `pending`, and decides S-103-4's QUIET `change seen at <HH:MM>; the change check runs at <HH:MM> (--every <N>)`
- S-103-27: the attribution read, `repos/{repo}/issues/comments?sort=updated&direction=desc&per_page=1`, is made only on a tick whose change check is wanted and not otherwise due, whose issues read moved, and with no session of this gate running, waiting, or still working; it makes no GraphQL request, counts in `precheck`'s `requests`, and a tick under S-103-1, a tick whose only moved reads are others than the issues read, and a tick whose session still works make none
- S-103-28: a change check whose reads went through keeps `writer` in `precheck.json`: the App's login when `[agents] app_id` is set, the host's gh login under `identity = "host"`, and null under `identity = "none"`; a `precheck.json` with no `writer` key loads with `writer` null and no malformed error; a dry run writes none
- S-103-29: on S-103-6's fake transport, 60 simulated minutes of ticks every 5 and every 1 minutes with `--every 15` make no more GraphQL requests than S-103-6 allows when every comment is by the writer or an untrusted author, or every move is other than a comment; with a trusted person's comment at minute 7 and no session working, the change check runs on the first tick at or after minute 7, and the hour's GraphQL requests exceed that run's without the comment by at most one change check's; with such a comment on every tick, the change check runs at most once a tick
- S-103-30: `skills/shipmill-setup/SKILL.md`, `docs/install.md`, and `skills/github-ship-watch/SKILL.md` say the change check runs at most once in any `--every` minutes save on a trusted person's comment while no session of the gate works, which runs it on the next tick

Part 1, amended in #2499:

- S-103-31: at `max_sessions` 1, a tick whose gate session still runs decides RUNNING with no pre-check read, no hold read, no change check, no claims read, and no token minted, though the pre-check would have moved; a held repo's such tick reads RUNNING naming the session and reads no hold
- S-103-32: such a tick whose session's claims are less than half `claim_minutes` from their until renews them to the tick's start plus `claim_minutes`, reading the claims before writing them with the tick's read token, the cached one while it has 30 minutes left, minting none, else one minted once for it (amended in #2482, D-159), and makes no pre-check, hold, or change-check request
- S-103-33: the first tick that finds that session ended runs the change check though every pre-check answer is 304, reading the hold first; the tick after it, with nothing else wanted, runs none

Part 1, amended in #2482:

- S-103-34: `gate_cli` of a current CLI whose launchd job has no `--every` in its gate's arguments and a `StartInterval` over 5 minutes owes its rewrite, and its line reads `the gate's launchd job predates spec 103 and runs every <N> minutes; write it again to run the pre-check every 5: <fix>` with `cli_fix`'s fix; one at 5 minutes, or one whose gate has `--every`, owes none for it

## Out of scope

- Webhooks instead of polling: they need a public receiver, a host decision per maintainer
  (#1518's later step, spec 046's Out of scope)
- `pr_gate.py` sharing the gate's read: it reads before a land, a write, so it stays fresh; the
  session's share of time in it is measured, not cut, here
- `fleet.py overview` taking a repo's snapshot: a side reader (#1515), cheap enough today
- One pre-check or change check for every gate on a host: shipmill/shipmill#1519
- A tick staying QUIET when every change is the App's own write: shipmill/shipmill#1517
- Patching tiers other than 6, and the rows of items in other repos: the daily full read covers
  the latter
- Measuring the share of a session's time in `watch_state.py` and `pr_gate.py` before and after
  (#1626's third success line): a measurement, run as #842 did once the build ships, not a
  criterion a test can check
- Rewriting existing launchd jobs to the shorter interval without the maintainer running
  `shipmill launchd` (Decisions for you)
- `watch_state.py --snapshot` adopting the snapshot's `flags` when the session passes none
  (#1994's other proposal): it would print rows read under flags the session never chose, for
  instance a trust filter a session reading interactively doesn't want, and a session that
  passed none could not tell; the prompt carrying the flags gets the same match without it
- Telling the actor of a move other than a conversation comment (a label, a review, a push, a
  close, a merge) for the amendment in #2209: each would need a read of its own, and the
  answers the maintainer waits on come as comments; those moves keep the window
- An early change check for a gate under `identity = "none"`, which keeps no writer: its
  moves keep the window

## Decisions relied on

- D-14: the pre-check and the snapshot only read; sessions still write as the App alone
- D-15: a hold starts nothing; a launch follows only a change check, which reads the hold first
- D-16: snapshot rows are used only with the flags they were read with, and the prompt still
  names digits the gate parsed
- D-56: a tick that decides from the pre-check still prunes when one is due
- D-58: the change check is unchanged and runs after the hold check; this spec puts a pre-check
  before both and reuses the hold read between change checks (Decisions for you names the
  departure)
- D-87: hands, idle subjects, and their `updatedAt` reads are unchanged; a hand past
  `retry_hours` not yet idle is a gate-side change, as today
- D-118: the pre-check, `precheck.json`, and the `--every` window, which the amendment in #2209
  refines by D-146 for a trusted person's comment on an idle gate
- D-146: the amendment in #2209 (added with it): such a comment runs the change check at once;
  every other move keeps D-118's window
- D-16: in the amendment in #2209, only an `OWNER`, `MEMBER`, or `COLLABORATOR`'s comment runs
  an early change check, so an outsider can't spend the change check's points
- D-14 and D-54: the writer is the App's login when `app_id` is set, the identity every
  session writes as; the host's login only under `identity = "host"`
- D-124: the attribution read goes through the bucket's ledger at tick priority, like the
  pre-check's other reads
- D-135: the amendment in #2483 keeps the 60-minute floor for a gate whose last change check
  found a wait on another repo's item, so its close still wakes the waiting item within 60
  minutes
- D-156: the amendment in #2483 (added with it): the sweep is the floor for every other gate,
  superseding D-118's 60-minute clause there
- D-157: the amendment in #2499 (added with it): at `max_sessions` 1 a running session decides
  before the pre-check and the hold read, superseding D-118's order there
- D-15 and spec 102: in the amendment in #2499 a hold still stops every launch, and the running
  session's claims are still renewed
- D-159: the amendment in #2482 (added with it): the renewal reads with the cached read token,
  superseding D-157's clause that minted one for it

## Issues

- shipmill/shipmill#1949: S-103-1, S-103-2, S-103-3, S-103-4, S-103-5, S-103-6, S-103-7, S-103-8, S-103-9, S-103-10, S-103-11
- shipmill/shipmill#1950: S-103-12, S-103-14, S-103-15, S-103-16
- shipmill/shipmill#1951: S-103-17, S-103-18, S-103-19, S-103-20, S-103-21
- shipmill/shipmill#1952: S-103-22
- shipmill/shipmill#1994: S-103-23
- shipmill/shipmill#2124: S-103-13, S-103-24
- shipmill/shipmill#2209: S-103-25, S-103-26, S-103-27, S-103-28, S-103-29, S-103-30
- shipmill/shipmill#2499: S-103-31, S-103-32, S-103-33
- shipmill/shipmill#2482: S-103-34

## Verification

Checked against the default branch at 77e7c309 (v0.227.0) plus #1952's docs, beyond the tests
`specs.py coverage --spec 103` lists for each criterion (`tests/test_gate_precheck.py`,
`tests/test_launchd_precheck.py`, `tests/test_gate_snapshot.py`, `tests/test_watch_snapshot.py`,
`tests/test_gate_patch.py`, `tests/test_triage_patch.py`, `tests/test_spec103_docs.py`).

- S-103-1: read `decide()` in `src/shipmill/gate.py`: with the pre-check not running the change check, the tick returns `Prechecked.quiet` before `refresh`, the config, the App check, and the state read, and the line is `no change since <cursor>; pre-check unchanged`; `precheck.py shipmill/shipmill --default main --workflow release.yml --kept <its own output>` run against GitHub made 5 reads and moved none, holds
- S-103-2: `precheck.py`'s reads are the five the table names, one per watched workflow, each digest over the fields it lists; the live run above, with no kept reads, read all five as moved, and `prechecked()` runs the change check on a move once `--every` passed since the last try, holds
- S-103-3: the live run with a made-up ETag over the repo's Actions runs got a 200 with the kept digest and listed no move; `precheck()` marks any status but 200, 304, and the latest release's 404 as moved and keeps the old entry, holds
- S-103-4: read `prechecked()` and `Prechecked.quiet`: a wanted check not due sets `pending` (keeping an earlier one) and decides `change seen at <HH:MM>; the change check runs at <HH:MM> (--every <N>)`, and a kept `pending` keeps it wanted on the next tick whatever its own reads, holds
- S-103-5: read `gate_side()` and `prechecked()`: no `cursor.json`, a hand past `retry_hours` not idle, a dead last session, a sweep due, and a queued pull request each make it wanted, and `PRECHECK_FLOOR` is 60 minutes, holds (before #2483, which keeps that floor, as `OUTSIDE_FLOOR`, only while `outside` is true)
- S-103-6: read `prechecked()`: the change check runs only when the last try is `--every` or more ago, whatever the launchd interval, so a 5- or 1-minute tick runs it no more often than a 15-minute one, holds
- S-103-7: read `decide()`: the hold (`gh issue list`) is read only when the change check runs, then kept by `Prechecked.holding`; otherwise `held()` reads the kept hold, and a LAUNCH only follows the change check's path, holds
- S-103-8: read `Prechecked.checked` (sets `checked`, clears `pending`, only after the change check's reads went through), `Prechecked.save` (nothing on a dry run), and `Prechecks.load` (a missing file reads as no `checked`, so the change check is wanted), holds
- S-103-9: ran `shipmill gate --every 4` (exit 2, `--every must be 5..1440 minutes, got 4`), `shipmill launchd --every 1441` (exit 2, `--every must be 5..1440 minutes, got 1441`), and `shipmill launchd --every 15 --check-every 16` (exit 2, `--check-every must be 1..15 minutes (--every)`); read `build()` in `src/shipmill/launchd.py`: `StartInterval` is `--check-every` times 60, the gate's arguments carry `--every`, and the defaults are 5 and 15, holds
- S-103-10: read `cli_fix()` in `src/shipmill/launchd.py`: a job with `--every` is written again with it and `--check-every` from its `StartInterval`; one without keeps its `StartInterval` as both, holds (before #2482, which writes one without at the 5-minute `--check-every` default with its `StartInterval` as `--every`, on `shipmill@latest` too)
- S-103-11: read `decide()`'s caller: `walk.precheck` carries `moved`, `requests`, `not_modified`, and `due` into `tick.json` and `--json`; `--walk` and `--sweep` pass `forced`; the `/usage` probe and the host pause check sit after the early QUIET return, holds
- S-103-12: read the launch path in `src/shipmill/gate.py`: `save_snapshot` writes `snapshot.json` with `at`, `flags`, `precheck`, `tiers`, and `rows` (the walk's tier rows, then the sweep's) before the session starts, and not on a dry run, holds
- S-103-13: read `details_line()`: `Run watch_state.py <owner/repo> --snapshot <absolute path> <flags> for the details`, joined with `shlex.join`, and no flags when the read carries none; the old line appears only in the snapshot-less test path, holds
- S-103-14: read `fresh_snapshot()` in `watch_state.py`: a fresh snapshot prints its rows, writes `read from the gate's snapshot of <at> (tiers <span>)`, and makes no read but `precheck.py`'s, holds
- S-103-15: read `fresh_snapshot()` and `main()`: every refusal (missing, unreadable, 15 minutes old, other flags, other repo, a moved digest) returns its reason, printed as `snapshot not used: <why>` before the full read, holds
- S-103-16: ran `pr_gate.py 1 --snapshot tmp/x.json` and `triage_state.py shipmill/shipmill --snapshot tmp/x.json`: each exits 2, `unrecognized arguments: --snapshot`, holds
- S-103-17: `triage_state.py --help` names `--patch FILE`, and `watch_state.py --tier 6 --patch` passes it on; read the patch read: the updated-since query, the reverse index of `links`, and the issues not in `triage`, holds
- S-103-18: read the reverse index in `triage_state.py`'s patch: closing an issue reads again every issue whose `links` name it, so its `Depends on` reading is recomputed, holds
- S-103-19: read the patch's selection: an issue whose `due` has passed is read again, holds
- S-103-20: read the full-read conditions in `triage_state.py`'s patch: no `triage`, other flags, changed `inputs`, more than 100 changes, a merged `decided` pull request since `read`, and `reconciled` 24 hours or more ago, holds
- S-103-21: read the reconciliation: a full read compares with the patched `triage`, prints `tier 6 patch drift: #<N> <patched> != <read>`, and the gate records `patch_drift` in `tick.json`, holds
- S-103-22: read each doc the Docs list names after #1952: `skills/shipmill-setup/SKILL.md` (The gate, Schedule it, Move the gate), `docs/install.md` (Schedule it), `skills/github-ship-watch/SKILL.md`, `skills/github-issue-triage/SKILL.md`, `skills/github-pr-triage/SKILL.md`, and specs 046 (under S-046-1 and S-046-3) and 061 (its tick order), holds
- S-103-23: read `decide()`'s launch: the snapshot's `flags` and the prompt's line both come from `StateRead.flags()` of the same read, so the line run as written matches, holds
- S-103-24: `tests/test_gate_snapshot.py::test_s103_24_the_snapshot_line_runs_as_written_without_a_usage_error` splits a launched session's `--snapshot` line as a shell does and runs it against the fake forge: it exits without a usage error, its first positional is the gate's repo, and it reads the gate's snapshot, holds
