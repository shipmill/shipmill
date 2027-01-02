# How the gate picks its next item

`shipmill gate` runs once per tick (launchd, every few minutes) and starts at most one new
session per free slot. This page explains, in one place, how a tick decides what that session
works on and why it leaves every other open item alone. The rule itself is spread over spec 046
and the specs that amend it (061, 070, 086, 089, 092, 102, 103, 112, 114, 116, 120, 123, 127, 137);
the code that holds all of it is `src/shipmill/reconcile/walk.py` (`walk`),
`src/shipmill/domain/gate/walk_order.py` (`KINDS`, `order`) and
`src/shipmill/commands/gate.py` (`tick`), whose decision `src/shipmill/reconcile/deciding.py` makes, with the change check in
`src/shipmill/forge/change_check.py` (`check`) and the read of each tier in
`src/shipmill/reconcile/state_read.py` (`WatchState`). When this page and the code
disagree, the code wins: open an issue.

The commands below are written as `shipmill <command>`: run each as `uvx shipmill==<plugin version>
<command>`, the plugin's own release, as the [README](../README.md#running-the-cli) says; a
`shipmill` from `uv tool install shipmill` is for use without the plugin.

No model runs during a tick. Every step below is a script reading GitHub and git; a model only
runs inside the session the tick starts.

## The short version

1. A tick first checks whether it may start anything at all: the credential, pauses, the hold,
   a session still working, the session cap
2. It asks GitHub whether anything changed since the last walk. No change and no sweep due:
   the tick ends `QUIET`
3. On a change it **walks the work tiers** 1 to 7 in order. Each tier reads rows of work, sorts
   them, and drops what is not an agent's or already taken
4. The first row nobody holds is the item. The session gets that item, its tier, and its fix
   line. A walk never reads the whole queue to sort it: the order of the checks is the queue
   (spec 046)

## 1. Before the walk

A tick's decision (`reconcile/deciding.py`) runs these steps in this order. Each one that holds ends the tick with
the action shown, printed first on the decision line and in `--json`'s `action`.

| # | Step | Action when it holds |
|---|---|---|
| 1 | the Claude token file is refused, or an API key is set under interactive mode (S-100-8) | `CLAUDE_AUTH` |
| 2 | the gate's GitHub budget is paused (spec 114), then a preflight paused the host (D-167): `github_auth` on its bucket, then, at `max_sessions` 1 unless the gate's session runs, stalled, or ended with a result not yet recorded, `claude_auth` on the gate's credential (otherwise, and above 1, read after step 7 and the last launch's end is recorded). Before a paused GitHub budget, or GitHub's outage, ends the tick, it renews its working sessions' claims that are due, each read and write at the `write` reserve (D-238) | `PAUSED` |
| 3 | the pre-check (spec 103), the tick's first GitHub read: it decides whether the change check runs | none by itself |
| 4 | an open issue labelled `shipmill-hold` holds the repo (D-15); without a change check, from the hold the pre-check kept | `HELD` |
| 5 | a session waits on the user (`claude attach <id>`), or, with `[agents] max_sessions` 1, a session still runs | `WAITING`, `RUNNING` |
| 6 | a headless session's log was silent for `[agents] stall_minutes` (default 30); a real tick stops it | `STALLED` |
| 7 | the live sessions fill `[agents] max_sessions` (spec 116) | `RUNNING` |
| 8 | the pre-check found nothing new, so no change check runs | `QUIET` |
| 9 | the sessions' credential is paused by a usage limit or a refused credential (spec 089), then the host is paused after a session ended on GitHub's rate limit or a full disk (spec 095) | `PAUSED` |
| 10 | the App check fails: key, installation, or bot account (D-14) | `GITHUB_AUTH` |

So a tick that the pre-check ends at step 8 never reaches the pauses of step 9 or the App check.

With `[agents] max_sessions` 1 (a `gate.json` with no `live` key), a session that still runs,
or a headless one still working, decides `RUNNING` right after step 2, before the pre-check
(#2499, D-157): such a tick reads no pre-check and no hold, and its only GitHub calls are the
renewal of the gate's session's claims once their lease is less than half its span away (spec
102), which reads the claims with the tick's read token before writing them (the cached one
while it has 30 minutes left, so it mints none, else one minted anew; #2482, D-169), besides the worktree prune that follows any tick's decision on its own schedule (spec 045); a
tick with no renewal due mints nothing. A held repo whose session runs so reads `RUNNING`,
naming the session; the hold stops the next launch, which always follows a fresh hold read
(D-15). A session waiting on the user, or a headless one stalled, still goes through steps 3 to
5, so a held repo's stalled session reads `HELD` and is not stopped. The first tick that finds
the session ended wants the change check, as a dead session does. Above `max_sessions` 1 (spec
116) the order is as the table shows.

A call that fails along the way (a GitHub read, `git fetch`, a session's end) runs again, waits,
pauses, or ends the tick `ERROR` as the [retry policy](retry-policy.md) says (D-174). One GitHub's
limit refused ends it `PAUSED`, and the next tick walks again (S-155-12).

The tick that records a session's end releases its claims (S-102-9), unless an end it records
pauses the host (GitHub's limit, a full disk, the network). Then it releases no session's claims:
the newest launch keeps its own in `gate.json`, the others wait in `unreleased.json`, and the
first tick the pause lets through releases them all (S-157-1).

## 2. The change check

**How often.** A tick with no session of the gate working runs the change check whenever its
pre-check moved or a gate-side change is due: a pre-check move runs the change check on the same
tick, with no window between two change checks (spec 138, D-179), and `--walk` or `--sweep`
forces it (spec 103). It runs only for a pre-check move or a gate-side change: elapsed time alone runs
it only through the sweep, every `[agents] sweep_hours` (default 6), the floor (D-156). One
exception keeps an hourly floor: while the last change check found an open pull request's
`Depends on` line or an idle hand's `waits` naming another repo's item (`outside` in
`precheck.json`), it also runs 60 minutes after the last one, since that item's close moves no
pre-check read (D-135). What the pre-check can't see, such as an outside App's check run on a
pull request, waits for the next change check, up to `sweep_hours`; a repo that relies on such
checks lowers `sweep_hours`, or asks for its own pre-check read, one more conditional REST read
in `forge/precheck.py`'s `paths()`. `precheck.json` keeps the reads the last change check that went
through started from until the tick settled: the last thing a tick writes of its walk is the move
marked read, after its walk is on record or its sessions started. A tick whose change check failed,
or that stopped anywhere before that (a failed read, save or launch, a kill), leaves them as it
found them, so the next tick's pre-check reads the same move and runs the change check again
(S-138-13). `shipmill gate --every` is still accepted, so a launchd job
written before spec 138 keeps running, and is read by nothing.

**What it reads.** One GraphQL query plus one read of each watched workflow's newest runs
(D-58). It reads a change when any of these holds (S-046-2):

- the signature of open issues, pull requests, incidents, or runs differs from `cursor.json`'s,
  or an item was updated after the cursor
- the land window opened, or its spacing passed with a pull request queued (spec 056)
- there is no cursor yet, or a handed item is past `retry_hours`
- for an interactive gate, the last session ended dead, below `DEAD_STREAK` dead sessions in a
  row (S-046-15)
- for a headless gate, a hand dropped because its session ended `limit`, `auth`, `error`, or
  `no_github` (spec 089)
- an ended session's pull request is now labelled `needs-decision` and was updated since its
  hand, or `needs-decision` came off it at or after its hand, the question answered while the
  session ran (#1447); either way its hand no longer holds it, within `retry_hours` or not (D-240)
- an item an idle hand waits on was updated after the hand, or an idle hand is due after
  `idle_days` (spec 092)
- an item an open pull request depends on (its reading's `depends=` or a `waits-on` pair,
  S-160-23) was updated after the cursor (S-092-18); a pull request whose waited items all
  closed after its hand is then handed on that walk, within `retry_hours` or past them (spec 137)
- for a headless gate, a session ended `ok` on a pull request whose new head's checks
  finished, read on the tick that records the end; that walk hands it for review (spec 137)
- a claim lapsed (spec 102)

With no change and no sweep due the tick ends `QUIET`: `no change since <cursor>`, or `no
change since <cursor>; pre-check unchanged` when the pre-check ended it. Either line may add the
questions limit and what is in flight.

`shipmill gate --walk` runs the change check whatever the pre-check read and walks the tiers
whether or not anything changed. `--sweep` does the same and forces a sweep.

**The sweep** reads the timed sections whole: `BOT_STALLED`, `UPGRADE_PENDING`,
`UPSTREAM_DUE`, `DIRECTION_PENDING`, `PLANS`, `SPEC_DUE`, `FEEDBACK_DUE`. It
runs every `[agents] sweep_hours` (default 6) at the repo's phase points and backs off after a
failure (spec 112). Its rows are kept in `sweep.json`, and every walk in between reads tiers 5
and 7 (and tier 2's `BOT_STALLED`) from that file, not from GitHub. A sweep runs only the reads
those rows come from, listed in `watch_state.py`'s `SWEPT_READS` beside `SWEPT` (#2494): the
release workflow's runs and plan, the open `shipmill-upgrade` issues, the upstream reports, the
direction's state, and product intake's run, which gives `PLANS`, `SPEC_DUE` and
`FEEDBACK_DUE`; it reads no triage, pull request, tag or PyPI, milestone, incident, or hold,
since the change check it forces covers those. The sweep builds no goal
report (D-165): its intake read runs without the goal triggers, so its `PLANS` row carries the
steps that take up a reply (an answered plan, an accepted plan's items, a project's start or
stop) and no goal's `PLAN_DUE`, and `DIRECTION_DUE` is no gate row; github-ship-watch's weekly
retro runs the full report and takes up `DIRECTION_DUE` and a goal's `PLAN_DUE`.

After its walk, a sweep tick deletes the lapsed claims of closed items (S-102-18, D-172): each
claim ref whose `until` has passed on a number the walk's list read doesn't name among the open
issues and pull requests, from the claims and the list the tick already read, so a sweep whose
walk read no claims or no list deletes none and no read is added. A live claim, a lapsed claim
of an open item, and an unreadable one are kept. Each delete is GraphQL `updateRefs` at the tip
read, so a ref moved since is kept, and a failed delete is `sweep.json`'s `claims` line and
fails nothing. A dry run, and a repo with no writer of claims (D-54), delete none.

**The upgrade proposal and the permission notice** run on their own trigger, not on the sweep
(D-171, #2503). `proposed.json` in the state directory keeps the gate's version and the config
digest the config-upgrade proposal (spec 047) last ran at, and the version the permission
notice (spec 060) last ran at, each with whether it failed. Right after the change check, the
proposal runs when the version or the config at the default branch's head differs, and the
notice when the version does, each once, a sweep or not: a `QUIET` tick runs them too, and on a
sweep they run before its read, so its `UPGRADE_PENDING` rows see the issue just opened. A
sweep with neither changed runs neither; one that failed runs again on the next sweep. The
notice still reads the App's whole installation with its own read token (D-86). While
`proposed.json` is missing, unreadable, or behind the gate's version, the pre-check's gate side
runs the change check (`new version`), so a gate's first tick after an upgrade proposes. The
tick that ran one keeps its outcome in `sweep.json`, beside the last sweep's rows.

## 3. Where the rows come from

A walk reads **rows**, not issues. A row is one kind of work: a state, a subject, a detail, a
fix line, and `agent: true` or `false`. One row may name several issues (`NEEDS_PR #12 #15`).

Two scripts produce them:

| Script | What it reads | What it gives the walk |
|---|---|---|
| `skills/github-ship-watch/scripts/watch_state.py --tier N` | the whole pipeline: release automation, the default branch, publishing, pull requests, the land window, operate and incidents, upgrades, direction and plans | the rows of tier N |
| `skills/github-issue-triage/scripts/triage_state.py` | every open issue, run by `watch_state.py` in tiers 4 and 6 | one state per issue, from the state table `STATES` (spec 127); `watch_state.py` turns them into `ISSUES` rows |

`triage_state.py` classifies **every** open issue into exactly one state, and each state in
`STATES` carries its tier, its place in the tier, its holder, and its step
(`triage_state.py --states` prints the table). Only the action states have a tier and become
rows the walk can hand:

| Kind of state | States | Becomes a row? |
|---|---|---|
| Action, tier 3 | `AGENT_DRAFT` | yes, `agent: true` |
| Action, tier 4 | `DECIDED`, `VETOED` | yes, `agent: true` |
| Action, tier 6 | `NEW`, `NEEDS_PR`, `UNBLOCKED`, `DONE_NOT_CLOSED`, `VERIFY_DUE`, `HANDOFF_DUE`, `PARKED_DUE`, and the rest of the actions | yes, `agent: true` |
| Waits on the maintainer | `NEEDS_DECISION` (no tier) | yes, `agent: false`, kept for notifications |
| Waits on the maintainer | `PROPOSED`, `UNTRUSTED`, `UPSTREAM_UNOWNED` | no |
| Handed by a watch row of its own | `INCIDENT` (`INCIDENT_OPEN`, tier 1) | no |
| Nobody's while the App's login isn't known | `AUTHOR_UNKNOWN` | no |
| Waits on another person | `WITH_PERSON` | no |
| Waits on other work | `BLOCKED`, `IN_PROGRESS`, `AGENT_DRAFT_HELD`, `TRIAGED` | no |
| Waits elsewhere or later | `UPSTREAM`, `POSTPONED` | no |

Besides the action rows, a tier read prints a few `agent: false` rows the walk never hands:
`NEEDS_DECISION` for pull requests and issues (tiers 3 and 4), `PRS_PARKED` (tier 3), and
`CHAIN_UNREADABLE` (tiers 4 and 6).

So an issue in a waiting state that prints no row never reaches the walk at all: the walk
neither takes it nor skips it. The tick still names it (#2486): tier 6's read keeps every open
issue's reading in `snapshot.json`, with the read's time, and each tick reads from that file the
issues whose state has no tier, with their state, their holder (`triage_state.py`'s one rule,
#2485), and their step. It reads no GitHub for it, so a tick that skips tiers 4 and 6 or walks
nothing reports the newest read's list with its age, and the list never decides a hand. Who
holds such an issue is what the gate's own dry-run walk (`shipmill gate --dry-run --walk`, spec
141) and `shipmill items show N` report.

## 4. The tiers

The walk reads the tiers in this order. A kind no tier names falls to tier 6 (S-046-12).

| Tier | Kinds, in the order taken | Read from |
|---|---|---|
| 1 | `INCIDENT_OPEN`, `OPERATE_FAILED` | GitHub |
| 2 | `BASE_RED`, `BOT_FAILED`, `NOT_PUBLISHED`, `WORK_BRANCH_STALE`, `BOT_STALLED` | GitHub; `BOT_STALLED` from the sweep |
| 3 | `LAND_DUE`, `PRS_OPEN`, `AGENT_DRAFT` | GitHub |
| 4 | `VETOED`, then the tier 4 triage states (`DECIDED` read from a label still on) | GitHub |
| 5 | `UPGRADE_PENDING`, `UPSTREAM_DUE` | the sweep |
| 6 | the tier 6 triage states in their place order, with `SPEC_UNSPLIT` (an approved spec nobody split, spec 053) right after `UNBLOCKED` | GitHub |
| 7 | `DIRECTION_PENDING`, `PLANS`, `SPEC_DUE`, `FEEDBACK_DUE` | the sweep |

The table is `KINDS` in `domain/gate/walk_order.py`, built from the watch's `TIERS`
(`domain/gate/watch_tiers.py`) and `triage_state.py`'s `STATES`, so
tiers 4 and 6 follow the state table and never drift from it. A tier's own read may name an
earlier tier's kind, and the walk takes it where it is read: a `DECIDED` relayed with the label
off is read and taken in tier 6, since tier 4 reads only labelled items.

**Tiers 4 and 6 may be skipped (spec 123, spec 131).** On every gate, on reaching tier 4 the
walk reads the list of open items once and reads tiers 4 and 6 only when some item is due:
written on since the last walk that read them (`listed.json`), closed since, freed by a closed
blocker, or holding a hand that would be handed again. Otherwise it reads neither, and the
decision line's `read tiers` leaves them out. A sweep tick and a lapsed claim always read them,
and a source that can't list reads both.

## 5. The order inside a tier

`order()` sorts all rows by tier first, so no row ever jumps to an earlier tier. Inside a tier
it sorts by, in turn:

1. **expedite** (spec 070), tiers 3 and 6 only: a row naming the issues of an opportunity a
   person labelled `expedite` comes before every standard row of its tier
2. **impact** (spec 086), tiers 4 and 6 only: a row whose issues hold more open issues, directly
   or through others, comes first. The decision line then says `first by impact: #N holds K
   open issue(s)`
3. the kind's place in the tier (the tables above)
4. the issue number when the subject is exactly `#N`, then the subject and detail

## 6. Why a row is not taken

The walk goes down the sorted rows and skips each one that matches a rule below. All of these
are in `walk()` in `reconcile/walk.py`.

| Reason | Rule | Where |
|---|---|---|
| not an agent's | the row reads `agent: false`, such as `NEEDS_DECISION` | spec 046 |
| landing is off | a land-stage row (`LAND_DUE`, `PRS_OPEN`, `AGENT_DRAFT`) while `[autonomy] land = "observe"` | S-040-9, spec 056 |
| handed recently | its fingerprint, or for tiers 3, 4, and 6 each `<kind> #N` subject, was handed to a session within `[agents] retry_hours` (default 24); `handed.json` holds the hands. A `PRS_OPEN` subject's hand ends sooner, and past `retry_hours` is not read idle, on either of two ends: every item it waits on, by a `waits-on` comment of the App or its body's `depends=`, merged or closed, the latest after the hand (S-160-23); or its session ended `ok` and a new head's checks finished (`SUCCESS`, `FAILURE`, `ERROR`). While that head's checks run, the `UNCHANGED` line adds `(or once the checks on <sha7> finish)` | spec 046, spec 061, spec 137 |
| a live session holds it | a session of the gate still running was handed it, or holds its claim | S-116-7 |
| idle | the session it was handed to ended without writing anything on it, and nothing changed since. It waits for a change, or for `[agents] idle_days` (default 3) to pass once. A `waits-on` marker by the bot names what it waits for. A pull request whose mergeable state is `CONFLICTING` is never idle: it is handed again once `retry_hours` pass after its hand, whatever happened on it, and the session rebases it or writes on it why it can't (`UNKNOWN`, not computed yet, is no conflict) | spec 092, D-168 |
| claimed elsewhere | a live claim by another holder (a person, another session) holds it, until the claim lapses | spec 102 |
| questions limit | `[agents] questions = N` is set and N or more items wait on `needs-decision`: build rows (`NEEDS_PR`, `UNBLOCKED`) are held back, expedite too | spec 120 |
| already picked | an earlier item of the same walk holds the same subject | spec 116 |

A row with several subjects is cut to the subjects not taken (spec 061). With
`[agents] max_sessions` above 1, each untaken subject becomes its own item (S-116-9).

**What the walk does not apply.** The `[agents] wip` limit is applied by the session, not the
walk: `github-issue-triage` runs `triage_state.py --wip N` and starts no more build work than
the room it reports. Spec 130 (draft) moves `wip`, blockers, open spec pull requests, reverts,
veto windows, stacks, claims, and the questions limit into one start predicate the walk applies,
with a reason, what clears it, and its holder for each held candidate.

## 7. The decision

The walk stops as soon as it holds as many untaken items as there is room for sessions
(`max_sessions` less the live ones; 1 by default). Then:

| Action | When | Decision line |
|---|---|---|
| `LAUNCH` | an untaken item was found | `<item> needs an agent (tier N)[, first by impact: ...]; read tiers 1-N` |
| `UNCHANGED` | every row the walk found was taken | names the first: who it went to, `retried after <time>`, `which wrote nothing on it; it waits for a change`, or `claimed by <holder> until <time>` |
| `QUIET` | no row needs an agent | `nothing needs an agent; read tiers 1-7` (with landing off, how many pull requests wait to land), plus what is in flight: the open pull requests waiting on CI, waiting to land, failing CI, waiting on a person or a decision, conflicting with the default branch, or drafts; of those failing CI, conflicting, or waiting to land, the ones `handed.json` holds a hand for and until when (`handed: #2521 until 06:08 UTC; #2540 while its session runs`, spec 138); the last landed one; and the last session that ended with a result; then the open issues the walk can't take, `waiting: 2 on you (#12, #15), 1 blocked` (`waiting, read 3 h ago: ...` from an older read), as an UNCHANGED line ends too |
| `SESSION_DEAD` | the last session ended dead: a launch after it reads `SESSION_DEAD` while a session starts and records the run; after `DEAD_STREAK` (3) dead sessions in a row, nothing starts until `retry_hours` pass. Ends of `limit`, `auth`, `github_limit`, or `disk` never count toward the streak: they pause instead | names the run, and when it is retried |

A `LAUNCH` then passes, in this order, Claude Code's authentication (`CLAUDE_AUTH`), the
writer's access to the repo (`GITHUB_AUTH`) and the plugin read, which reports, and stops a
headless launch when no install applies to the checkout (`PLUGIN_MISSING`, S-031-32): it pauses no
host, and the next tick reads the list again.
No launch tests the delivery hooks: `shipmill doctor` does (D-244). No launch reads PyPI: the tick already runs
on the version sessions load (D-164), having re-executed as `uvx shipmill==<plugin version>`
before its first GitHub read when it started on another, never into a release below 0.286.0,
the first that ignores a `tick.json` key it doesn't know. After them come `[agents] verify`, the sandbox
under `--sandbox`, and the claims: each subject is claimed as `gate <session id>`, a subject
already claimed is cut, and when another holder won every claim the tick ends `QUIET`. A
`HANDOFF_DUE` item is read again first and cut to the subjects still due; with none left the
tick ends `QUIET` (S-061-12). Only then does the session start. A tick whose launch stops
before any session starts (a preflight, a withdrawn item, claims lost) writes no cursor and
leaves `precheck.json` as it found it, so the next tick reads its change again and walks again
(#2200, S-138-13).

**A preflight's cause of the host pauses the host (D-167).** The first gate a preflight refuses
for a cause that isn't its repo's writes one record in `$XDG_STATE_HOME/shipmill/host/`, and
every tick of every gate reads it at step 2 (above `max_sessions` 1, or at 1 with a session to
stop or an end to record, `claude_auth` after step 7), ending `PAUSED` with what
lifts it, so one gate pays one walk and the others none:

| Refusal | Record | Lifts when |
|---|---|---|
| `CLAUDE_AUTH` | `claude_auth/<credential>.json`, named as spec 089's pauses are, never the token | `claude auth status` passes, asked by each tick |
| `GITHUB_AUTH` from an outage (a 5xx, a timeout, GitHub unreachable) | `github_auth/<bucket>.json` (spec 114's bucket) | GitHub answers the App check (`GET /app` first), or `gh api repos/<repo>` for the host's login, asked at most once every 5 minutes across the host |

A refusal of the gate's own stays its own and pauses nothing: a `GITHUB_AUTH` 401, 403 or 404.
Each start and lift goes to `host/pauses.jsonl` (spec 115); a record shipmill doesn't
write fails the tick, naming it. No gate reads the `hooks_failed.json` an older release left
there (D-244). `claude_auth` leaves GitHub answering, so at
`max_sessions` 1 a gate whose session still runs decides `RUNNING` before it reads it and
renews its claims when due (S-102-9), and one whose session stalled, or ended with a result
`last-result.json` doesn't hold yet, reads it once step 6 stopped it or its end is recorded
(spec 048). Above 1 (a `gate.json` with a `live` key) a tick reads
them after step 7, as spec 089's pause: each live session's claims are renewed when due
(S-116-15), the cap still decides `RUNNING`, and under it the pause decides `PAUSED`, naming the
live sessions it leaves running, instead of a launch. `shipmill status` names the pause, and `shipmill doctor`'s
`host pause` row names each record holding the gate with what lifts it.

**What the session receives.** The prompt is the `[agents] prompt` template, then the item by
state and subject only, never its detail (#114), with its tier and its fix line, such as
`/shipmill:github-issue-triage owner/repo`. Then come, when they apply: the cut subjects, the
idle and impact lines. Every prompt then names `watch_state.py <repo> --snapshot <path>
<flags>`, which reads the walk's own snapshot, and the `Autonomy:` levels line; the bot line,
the role line, and the questions limit line come when they apply, and a headless session's
prompt ends with the headless paragraph. The session runs that skill and reads the rest
itself.

After the decision, whatever it is, a real tick writes `tick.json`, then prunes landed
worktrees when due (every `[agents] prune_hours`, default 6; after a tick GitHub's limit paused, on
the first one the pause lets through), fast-forwards the default branch
under `[agents] catch_up`; it writes no state label (spec 131). It then writes
`tick.json` again with its prune, its catch-up, and the seconds of each phase it ran, and
appends that record to the history journal, `ticks.jsonl` (spec 113, #2484), whose line of a
tick that walked also keeps the rows it read and the not-taken list (#2486). The record says
why the change check ran (`precheck.why`, which the decision line ends with as `; checked:
<why>`) and whether the tick swept (`sweep`).

A tick fetches `origin/<default>` at most once (D-158): the refresh, the walk's
`watch_state.py` runs (`--fetched <branch>`), the sweep's config reads, the prune, and the
catch-up share that fetch, and `origin`'s default branch is asked with `git ls-remote` once.
When the pre-check's head read matches the local `origin/<default>` and its release read
didn't move, nothing fetches it; with no pre-check this tick (a paused bucket) the first of
them fetches as before.

A tick reads `.github/shipmill.toml` once, from git at that `origin/<branch>` (#2502), and
writes the text to `config.toml` in its state directory. The walk's `watch_state.py` runs read
that file (`--config <file>`) in place of the checkout's, and hand it on to `state intake
--config`, which reads the direction at `origin/HEAD` with it.
They hand it to `state triage --config` too, which checks it in the checkout's place and still
reads `docs/product.md` from the working tree.
Like `--fetched`, `--config` is never one of the flags a session's prompt names: a session's
own `watch_state.py` run reads the checkout's config as before. A `--config` file that is
missing or isn't UTF-8 TOML exits 2; it never falls back to the checkout's. A dry run writes no
`config.toml`, so its walk reads the checkout's config.

## 8. Seeing it

| Command | Shows |
|---|---|
| `shipmill gate owner/name --dry-run --walk` | the decision a tick would make now, then every open issue and pull request with the walk's reading of it (spec 141): its status (`hand`, `due`, `running`, `handed`, `backoff`, `idle`, `claimed`, `held`, `observe`, `waiting`), why, until when, who holds it (its own holder, then the one placed through the open items it waits on, spec 149: a line placed through its chain ends ` via #<root>`), and for a pull request pr_gate.py's verdict; the goal plans waiting on your accept; first what the gate takes next and what each of your answers frees; grouped by the placed holder, or `--view tier` in the walk's order; starts, stops, and writes nothing |
| `... --json` | the decision with `walk` (the tiers read, sweep, pre-check), `in_flight`, `decisions` (each `needs-decision` item and how long it waited), `work` (the item), and `not_taken` (the open issues the walk can't take, with state, holder, and step, as of the tier 6 read at `at`) |
| `.git/shipmill/tick.json` | the last real tick: its decision and fix, `not_taken`, and `items` (spec 149), one record per open item built from the tick's own reads, with when it was read (`read_at`); an item the walk didn't reach reads `walk` null with why, and a tick that didn't walk lists the open issues of its newest tier 6 read alone. A walking tick adds `next` |
| `.git/shipmill/ticks.jsonl` | one line per real tick; a tick that walked adds the rows it read (`rows`, kind and numbers) and `not_taken`, its first 50 issues |
| `.git/shipmill/snapshot.json` in the gate's git store | what the last **launching** walk read, written before its session starts: the rows with `state`, `agent`, `detail`, and `fix`, the sweep's rows, the pre-check's reads, and tier 6's readings. A tick that launches nothing and a dry run don't write it |
| `.git/shipmill/walked.json` | the tiers and rows of the last walk, whether or not it launched a session, each row with the numbers and people its detail names: `shipmill status` reads it (#3843) |
| `.git/shipmill/report.json` | the last full live read of `shipmill status` where this host's gate keeps records: a `--fresh` run's, or a plain run's while the gate has kept no read of the issues yet. Plain `status` answers from it, with what the gate has read since over it, and shows its goals, plans and stalled chains as it recorded them, with the time of the oldest fact it used (D-261, D-263) |
| `shipmill history --since 1d` | each tick from the journal, with why its change check ran and how each session it started ended (spec 113); the ticks in a row that only waited on one session are one line, and `--json` keeps each |
| `shipmill items show N` | one item's graph from the item cache (spec 162, D-213, D-268): the root node's `state`, `holder`, whether it is `ready` and the `conditions` that keep it there (each what is `missing`, the item it is `on` and `who` clears it), its link (`url`), what keeps it open (the `dst` of its blocking edges and its direct members over `part_of`), its hand-off step (`detail.step`), the items that wait on it (the `src` of the blocking edges into it), and its open sub-issues (its open members over `part_of`); by default the item and its direct links, the whole graph with `--view tree`; `items show G-n` answers for a goal, its plans and projects its members. Whether and when the gate takes an item, its hand and the hand's retry are the gate's listing's and `shipmill status`'s, never `items show`'s (spec 162 section 9). A `shipmill-hold` issue holds it as the kept listing has it; the hold is read live only with `--fresh` and before a write, by `claim N --build` and `progress N --holds` (D-217) |
| `shipmill factory --only gate --json` | the gate check alone, read from the launchd job, its log, and tick.json, with nothing read from GitHub (#2592); `--only` takes any one factory check: `gate`, `sessions`, `github app`, `shipmill`, `checkout`, `worktrees`, or `prune` |

`shipmill factory --json` prints one object, as it does when stdout is not a terminal (spec 169):
`ok` says the command answered, `passed` that every check did, and each entry of `checks` has its
own `ok`. The `gate` entry carries `state` beside `check`, `ok`, `value`,
and `fixes`, which stay as they were. It is present only when the check read a launchd job
(the config has `[agents]`, the host is a Mac, and nothing failed to read), and no other
check's entry has it. Its values:

- `missing`: no launchd job for the repo on this Mac
- `off`: the job is installed but not loaded; `ok` is `true`, with no fix, since unloading the gate is the maintainer's choice (#2592), and the value still says `not loaded`
- `stalled`: a loaded job whose first problem is a STALLED tick, or a job launchd hasn't run for over two intervals
- `failing`: a loaded job whose first problem is any other (a failing tick, a non-zero exit, a failed tick line, dead sessions, a pause that waits on you)
- `on`: a loaded job with no such problem (OK, RUNNING, QUIET, offline, HELD), and one whose work waits (UNCHANGED, a usage limit or GitHub's, #4028)

A dry-run walk answers "what does the gate take now", and with `--walk` "why does it take or
skip each open item": it walks once more, reading every tier to its end (tiers 4 and 6 too,
which a tick's walk skips when its list read shows nothing due, D-154), and runs pr_gate.py once
on every open pull request, so a pull request the merge gate holds for an incident or a head
behind the default branch says so. The decision it prints stays the tick's own walk's. `--json`
adds `"schema": 2`, `repo`, `checkout`, `totals`, `split`, and `items` beside the decision's keys.
