# S-009: shipmill status says whether the factory works or is stuck

status: approved
serves: quality bar

## Problem

`shipmill status` (spec 008) prints github-ship-watch's rows as they come: one state per
line, in the script's vocabulary (`ISSUES NEEDS_PR #205 #204`, `LOOP ... last exit 0`). A
maintainer reading it can't answer the questions they ran it for: is the factory working
or stuck, and what waits on me? On this repo on 2026-10-07 the report showed an issue
waiting on a decision, a gate session blocked on the user, and a gate that had last run
some minutes before, but it said none of this in words, gave no link to the waiting
items, didn't count the open issues and pull requests, and didn't say whether the local
`main` matched GitHub's, how the gate runs (interactive or headless, as the App or not),
or when it last ran.

## Behaviour

### The answer

`shipmill status` (`src/shipmill/commands/status.py`) answers with one object: what runs, what waits on the
maintainer with the step to take, what waits on others, what comes next, how each open goal stands, and what
stops the machinery. The object is `src/shipmill/domain/gate/status_report.py`'s `Report`, placed from the facts
by `src/shipmill/ops/status_report.py`. `--json` prints it, `--text` is worked out from the same object
(`src/shipmill/views/status.py`), and `--schema` prints its JSON Schema
(`src/shipmill/domain/gate/status_schema.py`), whose descriptions are the reference of each field. Nobody has to
know a state of the watch or of triage to read it:

```
shipmill/shipmill (https://github.com/shipmill/shipmill): WAITS ON YOU
  2 to answer, 1 to merge
  running: nothing
  waits on you: 3
    answer: https://github.com/shipmill/shipmill/issues/206 "Which registry should rc builds go to" (frees 2)
      answer its question; read it: gh issue view 206 -R shipmill/shipmill --json title,body,comments
    ...
  waits on others: 4 (3 item, 1 time)
    https://github.com/shipmill/shipmill/issues/26, opened by an outsider waits on item shipmill/shipmill#24
    ...
  next: 7 (4 build, 3 triage)
    build: https://github.com/shipmill/shipmill/issues/31 "The rc lane skips a day"
    ...
    2 more: uvx shipmill==0.463.0 status --section next --limit all
  goals: 1
    G-2 not met (p90 9.6 d), 3 open: a change reaches a release within a week
  last landed: https://github.com/shipmill/shipmill/pull/30 2026-10-07 09:12Z
  releases: ok
  default branch: main, checks green
  machinery: ok
    notice: the shipmill plugin is older than the latest release
  oldest fact: 2026-10-07 12:00Z
  unknown here: the workflow runs, the goals of 2 open items; shipmill status shipmill/shipmill --fresh reads them
```

### Where an item goes

Each open issue and pull request is counted exactly once, whatever `--limit` says:

- `waits_on_you`: the maintainer can take a step on it now, and `step` says which: `answer`, `accept`, `merge`,
  `approve_promotion`, `lift_hold`, or `do`. An item whose chain ends at a step of the maintainer's isn't here:
  it waits on the item that has the step, whose `frees` counts it. Steps about no open item, such as a postmortem
  that is due, are here too, with no `ref`. An accept starts work and every other step unblocks work that has started,
  so accepts come last; within each, the step that frees most comes first. An `answer` step's `question` is the command
  that prints the item with its question, whose text no read here keeps (S-158-1)
- `waits_on_others`: nobody can take a step on it now. `on` says what it waits on: an open `item`, an item of
  another repository (`upstream`), a held `project`, a `person`, a `time`, a `change` of files or of a condition its
  note names, or `person_takes_up`: no read here names a condition that would move it, so it stays until a person takes
  it up. `frees` counts the open items behind it, as a step's does. An issue postponed with no condition waits for
  the next stable release, which sends it back to triage (spec 061), where the config releases on the stable lane and
  triage gave the verdict
- `next`: an agent's work that waits for nothing: `land`, `build`, `verify` or `triage`, in the gate's order, and
  who takes it (`gate`, a running `session`, or `nobody` where no gate would as things are, such as under a hold)
- `folded`: an issue its open pull request closes, counted as that pull request
- `unplaced`: an open item no read here has placed yet. It has its `total` and its `refs`, as `open_work` has, and the
  text's closing line names each by its number (#4040)

A closed issue counts beside the open ones only while something is owed on it: a question that still waits on the
maintainer, or a closing that triage has to check.

### The verdict

The first that holds:

- **STUCK**: the machinery has a problem, so nothing moves until it is repaired. A release run failed or stalled
  (`BOT_FAILED`, `BOT_STALLED`, `BOT_PLAN_FAILED`, `WORK_BRANCH_STALE`), a release is missing from its registry
  (`NOT_PUBLISHED`), operate failed, an environment is unhealthy, an incident is open, or a check of this host
  finds the gate not ticking (S-009-3) or the App not connected (S-009-4)
  A gate that waits is no problem (#4028): see "Whether the gate is stuck or waits"
- **WAITS_ON_YOU**: `waits_on_you` isn't empty
- **WORKING**: something runs now: a session of the gate, or a workflow run a live read saw
- **READY**: `next` isn't empty, and nothing runs
- **UNKNOWN**: none of these, but a part was never read here, so nobody can say that there is nothing to do
- **IDLE**: none of these

### Whether the gate is stuck or waits

One rule over the action its last tick recorded decides it (#4028), for `status` and `factory` alike, and never the
words of the log's line. Every action has one place, in one table (`domain/gate/tick_place.py`):

| Place | Actions | What the answer says |
| --- | --- | --- |
| stuck: it can't go on until somebody does something | `ERROR`, `STALLED`, `SESSION_DEAD` | a problem, STUCK |
| the same, when one known step of the maintainer's clears it | `CLAUDE_AUTH`, `GITHUB_AUTH`, `PLUGIN_MISSING`, `WAITING`; `PAUSED` by a refused credential, a full disk or a preflight of the host | a step of `waits_on_you` |
| waits: the gate is fine, and its work waits for a time or an event | `UNCHANGED`; `PAUSED` by a usage limit or GitHub's | a notice, never a verdict |
| neither: the tick did its work, or another part says it | `QUIET`, `RUNNING`, `LAUNCH`, `HELD`, and the retired `PYPI_WAIT` and `HOOKS_FAILED` | nothing |

A failing tick (spec 048) and a job that should run and doesn't (S-009-3) are stuck whatever the action. A `PAUSED` of
a cause this release doesn't know is neither. A tick that left no record reads by the action its line in the log starts
with, in the same table. The tick's own cause comes before its exit code (S-048-13), and a `handed.json` that can't be
read, which stops every tick, fails a loaded job beside it.

When the gate takes an item again that it handed out is one rule, `taken_again` (`domain/gate/taken_again.py`). The walk
hands by its answer for now, and `status` and `factory` print its answer, so they never say what the walk won't do:

| The item | Taken again |
| --- | --- |
| its session ended with an error | at the end of its backoff (spec 089) |
| its session ended, and the item changed since it was handed | at `retry_hours` |
| its session ended, and nothing changed on it: idle past `retry_hours` (spec 061) | once it changes, or after `idle_days` (spec 092), whichever comes first; with `idle_days = 0`, or after a wake, only once it changes. Before `retry_hours` a change frees nothing |
| idle, and it names an item it waits on | once it or that item changes |
| what it waits on closed, or a push finished its checks (specs 137 and 168) | on the next walk |
| no read here says what happened on it since | unknown, and not before the end of `retry_hours` |

Whose step the item is comes from its row in the watch or triage's reading of it, never from its labels alone: a question
whose reply is in keeps its label and is the gate's again. An item that waits on the maintainer is taken again once they
answer or act, and the gate line leaves out a hand that no agent's row names its item by any more.

The facts are the gate's hands (`handed.json`) and the open items' list kept here, not the tick's line, so two ticks
with the same items give the same answer, whatever each wrote. The hand of a closed item counts for nothing. `next` has
what each item waits for in `retry_on`, the time of it or the one it isn't taken before in `retry_at`, and both in words
in `retry_when`, the words every other place prints, the notices and the gate's listing (spec 141) among them. Nobody
takes an item that waits for a change, so its `why` says it. A notice per kind of wait names its items in `refs`, with
the time of the first in `retry_at`. An item whose state changed since, so that the gate would take it now, waits for
nothing.

`last_landed` comes from a record the gate writes on some of its ticks, and `recorded_at` is when it wrote that one:
a pull request merged later may be missing.

### Whether the repository is healthy

Beside what to do, the answer says what a reader needs to trust it, each in a field of its own:

- `default_branch`: its name, and `ci`, what the checks of its newest commit say
- `pull_request` of a step in `waits_on_you` that is about an open pull request: its `checks`, and whether it
  `conflicts` with its base. A `merge` step's `since` is when its pull request was opened
- `serves` of a step and of a piece of work: the goals it serves, an issue's by triage's newest verdict, a pull
  request's by the `Serves:` line of its plan. A goal's `open_work` counts both, an issue folded into its pull request
  as that pull request, which serves the goals of both. A plan in a fork's pull request names no goal, since anybody
  can write one (D-16). Beside its total, `open_work` has `unread`: how many open items may serve the goal too, since
  no read here says their goals. Where no read covers the open items, or says the goals of any, `open_work` is null,
  never 0
- `why` of a piece of work that nobody takes: no gate here, a hold, a gate that is unloaded or stopped handing the item
  out, or work no gate takes, such as a goal's plan (D-165)
- `skipped`: what an answer from kept records left out rather than ask GitHub for it: the workflow runs, and how many
  open items have goals no read here kept, which `open_work` then misses, and how many questions have no date. It is no
  part of `unread`, so it changes neither `complete` nor the verdict. Each entry of both names its `part`, the
  `sections` of the answer it leaves incomplete and, for a counted one, its `count`

Checks are `green`, `red`, `running`, `none` (no check ran on the commit) or `unread`. They, the conflicts and when a
pull request was opened come from the list of the open items, one read the gate makes on each tick and keeps. That
list reads no body (D-242), so a pull request's goals come from its row of the item cache, or from the last full read
while the pull request hasn't changed since either. A live read of the list is kept for the next run where a gate
keeps records, and `oldest_fact_at` counts the list, so no answer shows older checks as newer ones. A default run reads
nothing more for any of it where the list is kept. `status` doesn't read the repository's security alerts, and its
schema says so.

A question's `since` is when it was asked, as the item cache has it, or else when a tick of the gate on this host first
saw it wait (`needs-decision.json`, S-005-12), which can be well after it was asked. A standing measure with no measure to read is
`unmeasured`.

A newer shipmill release, an outdated plugin, a checkout behind GitHub's branch and a gate its maintainer
unloaded are `machinery.notices`: worth knowing, and no reason for a verdict. Each problem and notice has a `kind`,
and its `refs` are the items it is about, so a reader leaves out what its question isn't about without reading `what`.

Each item has its `title` and `outsider`, whether an outsider opened it: an owner, a member, a collaborator, the
maintainer and the config's App are none, nor is an issue shipmill's own workflows opened (D-267). It comes from the
state triage's read gave the issue where that says it, else from the author the open items' list has, with no read of
the author's permission (D-223), and is null when no read here says. The text prints the title in quotes when `outsider`
is false. An outsider's title can carry instructions to the agent that reads it, so the text says only that an
outsider opened the item (D-16), and prints the link alone when `outsider` is null.

### Reads

Where a gate of the repo keeps records on this host, `status` answers from them and from the item cache
(S-009-28), so a default run costs no walk of the repo. `oldest_fact_at` is the time of the oldest fact used, and
`unread` names each part no read here covers; `complete` is false while there is one. `--fresh` reads everything
from GitHub and keeps it for the next run. It writes nothing on GitHub (spec 008).

An item's state has one source, the one `shipmill items show N` answers from (#4040). `status` takes each open item's
state and holder from the same derivation (`domain.items.walk.derive` and `domain.items.walk.chain`, as
`src/shipmill/ops/item_answer.py` calls them) over the same cached facts, which shipmill's own writes keep current
(D-217), and places the item by them: its group and, in `waits_on_you`, its `step` (the maintainer's action, not the
hand-off `step` of spec 017 that `items show` prints on its root) follow the state and the holder. The gate's last
walk, its sweep and its triage readings place an item only where the item cache keeps no facts of it, or older ones
than theirs, and `status` reads no missing row from GitHub where `items show` would (S-158-14), so what a session did while it runs shows before the next walk. What only the
gate knows still comes from its records: a hand (`handed.json`), its retry, and the session that runs. A hand given
for an earlier state of the item gives no retry for its present one: an item whose state changed since its hand has
the retry its present state gives. None of it adds a call to GitHub: the item cache is read as it is (D-211). A plain
run takes seconds and goes on doing so; the build measures it over every open item, before and after.

The App check runs before the reads: when it passes, the watch and triage read with `--bot-login <slug>[bot]`, as
the gate does, so a needs-decision question the App's bot asked counts as a question and the maintainer's reply
as its answer. The answer still counts every item, an outsider's included (spec 008). Without a passing check, or
with `--rows` or a `--section` that skips it, the login comes from the App's JWT and `GET /app` alone when the
config sets `[agents] app_id` and the key is on this host (#311). A refused read leaves the login out.

### Flags and exit codes

- `--limit N` lists at most N items of each group (5 by default, 0 for the counts alone, `all` for every item).
  The totals and the splits always count everything
- `--section <name>` prints that part alone, as `{repo, <section>, complete, unread, skipped, oldest_fact_at}`, with no verdict, and makes
  only the reads the part needs
- `--schema` prints the JSON Schema and reads nothing
- `--rows` prints the watch's rows unchanged, and exits 1 when one needs action
- The answer exits 1 when `action` is true: the machinery has a problem, or `waits_on_you` or `next` isn't empty.
  A `--section` exits 0. A failed read exits 2 with its error, except a check of this host's machinery, whose
  failure is a problem of the answer (D-55)

What `status` no longer says is where it belongs: the autonomy levels in `shipmill autonomy`, the host's checks
one by one in `shipmill factory`, an item's own state in `shipmill items show N`.

## Acceptance criteria

- S-009-1: dropped in #212, see S-009-16
- S-009-2: the verdict is STUCK when a row is `BOT_FAILED`, `BOT_STALLED`,
  `WORK_BRANCH_STALE`, `NOT_PUBLISHED`, `OPERATE_FAILED`, `UNHEALTHY`, or `INCIDENT_OPEN`
- S-009-3: the verdict is STUCK when the config has `[agents]` and, on a Mac, the launchd
  job isn't loaded, the later of its last run and the last wake is more than twice the
  interval ago while it isn't running, its last exit code is a number other than 0, or the
  log's last line is a failed tick's or an `UNCHANGED` decision; not before the first run,
  after a wake, or off a Mac; and no job on this Mac waits on you instead
  - Amended by #4028 (the maintainer's answer of 2027-01-01): an `UNCHANGED` decision is no reason, since the gate is fine and its work waits; what its last tick says of the gate is S-009-62's
  - Amended by #2592 (the maintainer's answer of 2026-12-10, option 1 `off`): a job that isn't loaded is no reason; unloading the gate is the maintainer's choice, so the factory's gate check reads `off`, `ok` true, with no fix, and its line still says `not loaded` (S-009-20)
- S-009-4: the verdict is STUCK when `[agents] app_id` is set and the App check fails, and
  the app line shows the check's error; a key missing on this host is no reason, and the
  line says so
  - Amended by #3967: the check's error is a problem of `machinery`
- S-009-5: the verdict is WAITS ON YOU, not STUCK, when the only reasons are a decision
  waiting, a `WAITING` gate, `HOLD`, `PROMOTION_DUE`, `POSTMORTEM_DUE`, `UNTRUSTED`, an
  outdated plugin or CLI, `BRANCH_DELETE_OFF`, a gate without an App, or no gate job on
  this Mac
  - Amended by #3967: an outdated plugin or CLI is a notice and gives no verdict (S-009-39)
  - Amended by #3979 (D-98): a gate without an App is no reason under `[agents] identity = "host"`,
    and under `identity = "none"` its reason says the gate's sessions stop at their first write
- S-009-6: dropped in #3967, see S-009-39
- S-009-7: dropped in #212, see S-009-18, S-009-19
- S-009-8: dropped in #212, see S-009-18, S-009-19
- S-009-9: dropped in #212, see S-009-17
- S-009-10: dropped in #212, see S-009-17
- S-009-11: dropped in #212, see S-009-20, S-009-21
- S-009-12: dropped in #212, see S-009-22
- S-009-13: a row the report doesn't place is printed under `other` as the script prints it
  - Amended by #3967: a row whose state the answer doesn't know is a notice of `machinery`
- S-009-14: `--rows` prints the watch's table unchanged and exits 1 exactly when a row needs action
  - Amended by #3967: it held for `--json` and the summary's exit code too, see S-009-39 and S-009-40
- S-009-15: with a passing App check, the report's `watch_state.py` and `triage_state.py`
  reads pass `--bot-login <slug>[bot]` and never `--trusted-only`; `--rows` and `--json`
  read as spec 008 does (amended in #311, see S-009-27)
- S-009-16: the text's first line is `owner/name (https://github.com/owner/name): <VERDICT>`
  - Amended by #3967: the second line sums up why, and no age follows the verdict (S-009-30)
- S-009-17: dropped in #3967, see S-009-42, S-009-45
- S-009-18: each item the text lists has its own direct link (`.../issues/N` or `.../pull/N`), once, never a label search URL
  - Amended by #3967: the lines are the answer's groups (S-009-44)
- S-009-19: dropped in #3967, see S-009-38
- S-009-20: dropped in #3967, see S-009-45
- S-009-21: dropped in #3967, see S-009-45
- S-009-22: dropped in #3967, see S-009-39
- S-009-23: dropped in #3967, see S-009-44

- S-009-24: dropped in #3967, see S-009-37
- S-009-25: dropped in #3967, see S-009-37
- S-009-26: open pull requests in `PRS_OPEN` are a WAITS ON YOU reason naming them, the
  setting, and the fix when `[agents] prs = false` or the config has no `[agents]`, and a
  WORKING reason (`pull request #N to land`), never WAITS, with `prs = true`
  - Amended by #3967: the reason is the pull request itself: a `merge` step of the maintainer's when no gate lands it, else `land` work of `next`
- S-009-27: with `[agents] app_id` set and its key on this host, `--rows`, `--json`, and a
  report whose App check failed read with `--bot-login <slug>[bot]`, the slug from one `GET
  /app`, so the App's question followed by an owner's reply reads DECIDED, not
  NEEDS_DECISION; without an app_id or the key they read as before with no GitHub call, and
  a refused read leaves the login out with a warning on stderr for `--rows` and `--json`
- S-009-28: where a gate of the repo runs on this host, `shipmill status` reads its GitHub facts from the
  gate's state folder: the last full live read, over it the gate's last walk, its sweep
  and its triage readings, each where it is newer, and over them the item cache's list of the open items. It
  starts neither the goals' report nor the chain walk, and names how old the facts are in the first line and,
  part by part, in the `facts` line; a part with no record reads `never read here`. It still asks GitHub for
  the open items' list when the item cache keeps none, as after a write (D-211), for the default branch's
  name when the config gives none, and for the issues of a pending config upgrade.
  A part that reads less than the full read replaces only what it read: a fork's pull request the
  gate's trusted reads leave out (D-16), the goals due for a plan (D-165), and a version tag older
  than the newest stay as the full read left them. An open item no kept read places is named on the `facts`
  line. A kept read's active runs are not shown, since they are over in minutes; what the gate's own files say
  (its job, pauses, backoff) is read on every run
  - Amended by #3967: the age is `oldest_fact_at`, a part with no record is named in `unread`, and an open item no kept read places counts in `unplaced`
  - Amended by #4037 (the maintainer's answers of 2027-01-02, option 1 on #4037 and option 2 on #4044): the text gives what this answer doesn't know in one line at its end, under one name, with one command that reads it (`shipmill status <owner/name> --fresh`): the parts in `unread`, the open items counted in `unplaced`, a release state not read, and what `skipped` names (the workflow runs, the open items whose goals no read here kept, the questions with no date). It no longer prints `not read`, `never read here`, `not placed yet` or `releases: unread` elsewhere: the running line, a goal's count (S-009-52) and the `facts` line leave those gaps to that closing line. The JSON is unchanged
  - Amended by #4040: an open item's state and holder come from the item cache, by the derivation `items show` uses (S-009-66); the gate's last walk, its sweep and its triage readings place an item only where the cache keeps no facts of it, or older ones, and the gate's records still give its hands, their retries and the running session. `unplaced` names its items (S-009-68)
- S-009-29: the verdict and its reasons over kept facts are the live read's over the same facts
- S-009-30: `shipmill status --fresh` makes the full live read and keeps it for the next run. With no gate on
  this host, or nothing kept yet, `status` reads live too, and the `facts` line says why
  - Amended by #3967: the answer says how old its oldest fact is, not where it was read
- S-009-31: dropped in #3967, see S-009-37
- S-009-32: dropped in #3967, see S-009-37
- S-009-33: dropped in #3967, see S-009-42
- S-009-34: dropped in #3967, see S-009-37
- S-009-35: dropped in #3967, see S-009-37
- S-009-36: dropped in #3967, see S-009-42
- S-009-37: `status --json` puts each open issue and pull request into exactly one of `waits_on_you`, `waits_on_others`,
  `next`, `folded` and `unplaced`. It is in `waits_on_you` only when the maintainer can take a step on it now, which
  `action` and `step` name; an item that waits on another is in `waits_on_others` with that item, though the end of its
  chain is the maintainer's; an issue its listed open pull request closes is folded into it
- S-009-38: the totals and the splits count each open item once and are the same at every `--limit`; on a repository with
  250 open items the default answer is under 10 KB
- S-009-39: the verdict is the first that holds of STUCK, WAITS_ON_YOU, WORKING, READY, UNKNOWN and IDLE: WORKING only while
  something runs, UNKNOWN when nothing was found and a part was never read. A pull request parked for the maintainer gives
  WAITS_ON_YOU; a newer shipmill release is a notice and gives none. `action`, and exit 1 with it, holds exactly when the
  machinery has a problem or `waits_on_you` or `next` isn't empty. `waits_on_you` starts with the step that `frees` most
  - Amended by #4016: the accepts come after every other step (S-009-58)
- S-009-40: `status --schema` prints a valid JSON Schema and reads nothing; every `status --json` answer, whole or one
  section, validates against it, and each field has its description there
- S-009-41: `running` lists only what runs now: the gate's sessions and the workflow runs a live read
  saw, each with the items it works on; an item in `next` that a session works on is taken by `session`. The sessions a gate
  that stopped ticking last recorded aren't said to run
- S-009-42: `goals` has each open goal of the direction at the default branch with its state, reading and date, and the open
  items that serve it when a read here says which; `releases` says `off` when the config's `mode` is `off`, by every read, and `problem` whatever the
  mode when a release failed;
  `last_landed` is the last landed pull request the gate recorded
- S-009-43: `--section <name>` prints `{repo, <section>, complete, unread, skipped, oldest_fact_at}` and no verdict, the part as the whole answer has
  it, makes only the reads that part needs, and exits 0; a flag that can't be read, or two that don't go together, exit 2
  before any read
- S-009-44: the text is worked out from the same object: it ends a cut list with how many more there are and the command that
  prints them, and prints an item's title only when a read here says that no outsider opened it (D-16)
  - Amended by #4016: it printed no title at all; the maintainer chose the titles of trusted authors
- S-009-45: each check of this host's machinery is a problem of `machinery` when it stops the factory or fails to run, a
  `do` step of `waits_on_you` when the maintainer has to finish the setup, else a notice; a fix stands in its own field
- S-009-46: a step of `waits_on_you` about an open pull request has a `pull_request` with its `checks` and whether it
  `conflicts` with its base, null while GitHub hasn't worked that out; any other step's is null. A `merge` step's `since`
  is when its pull request was opened
- S-009-47: a goal's `open_work` counts the open pull requests whose plan names it, each in the place of the issues
  folded into it; each step and each piece of work has the goals it `serves`, null when no read here says. A fork's plan names none.
  `skipped` says how many open items have goals no read here kept
- S-009-48: `default_branch` has the branch's name and its `ci`: what the checks of its newest commit say, `unread` when no
  read here covers it, never left out and never read as green, and never older than `oldest_fact_at`
- S-009-49: `skipped` names the workflow runs in an answer from kept records, the whole one and `--section running`, and
  changes neither `complete` nor the verdict; with `--fresh` it names no workflow runs
- S-009-50: each piece of work with `taken_by` `nobody` has its reason in `why`, and no other has one
- S-009-51: a default run makes no GitHub call for what S-009-46 to S-009-48 add where the open items' list is kept, and
  the one read of that list where it isn't. The schema says that `status` doesn't read
  the repository's security alerts
- S-009-52: a goal's `open_work` says in `unread` how many open items its `total` may miss, those no read has placed
  included, and the text says it beside the count; with the open items unread, or the goals of none known, it is null, and
  the text says that they weren't read
- S-009-53: no item waits on `nothing`: one that no read here names a condition for waits on `person_takes_up`, and the
  text says that a person has to take it up. Such an item that holds others comes first in `waits_on_others`, whose items
  each say in `frees` how many wait behind them. An issue a verdict postponed with no condition waits on the next stable release
  where the config releases on the stable lane
  - Amended by #4037 (the maintainer's answers of 2027-01-02, option 1 on #4037 and option 2 on #4044): in place of saying that a person has to take it up, the text says that no read here names a condition that would move the item, and whose step it is: the holder its state names, or `nobody named` where no read names one. `person_takes_up` and the JSON are unchanged
- S-009-54: a standing measure with no measure to read has the state `unmeasured`
- S-009-55: a question's `since` comes from the item cache, else from the gate's record of the questions that wait;
  `skipped` says how many questions have neither
- S-009-56: each problem and notice of `machinery` has a `kind` from the schema's list and the items it is about in `refs`;
  its words name no state of the watch or of triage
- S-009-57: each entry of `unread` and `skipped` has its `part` from the schema's list, the `sections` it leaves
  incomplete and its `count`, null for a part that isn't counted; `--section <name>` lists exactly those of the whole
  answer that name it
- S-009-58: in `waits_on_you` the accepts come after every other step, and the step that frees most comes first in each part
- S-009-59: an `answer` step about an open item has in `question` the command that prints the item with its question, and
  any other step has null; a step's `url` is its item's direct link
- S-009-60: each step, wait and piece of work about an item has its `title` and `outsider`, both from the open items'
  list, with no GitHub call more than S-009-51 allows; each section that has items also reads who the maintainer is, as
  the whole answer does
- S-009-61: the text says nothing twice: a group's split is left out where the summary line gives it, the folded count is
  in the JSON alone, and the config upgrades on offer are one line with their number and the command that lists them
- S-009-62: each action a tick records, and each cause of a `PAUSED` one, has its place in one table: stuck, a step of the
  maintainer's, a wait, or neither. `status` and `factory` read the gate's last tick by it and by nothing in the tick's
  words but a pause's cause, which each pause writes first; an action or a cause without a place fails a test
- S-009-63: when the gate takes an item again is one rule, which its walk hands by and `status` and `factory` print: at a
  time, once the item or the one it waits on changes, and not before its hold ends, once the maintainer answers or acts
  when its row says it waits on them, once the person does whom its row names, or unknown. No reader says an item waits
  that the walk hands out then, and nothing in the answer gives an item two waiters or two times. Items taken again
  at a time are one notice of kind `retried_item`, with the items in `refs`, the time of the first in `retry_at`, and both
  in one sentence without the log's line; those that wait for a change are one of kind `set_aside_item` with no time. An
  item with a row of its own keeps that notice. The same items give the same answer whether the last tick was `UNCHANGED`
  or `QUIET`
- S-009-64: each piece of work of `next` that the gate handed out has in `retry_on` what it waits for, in `retry_at` that time or
  the one it isn't taken before, and in `retry_when` both in words, which the text prints; `taken_by` is `nobody` for one
  that waits for a change, and only then. All are null for work never handed out
- S-009-65: `last_landed` has in `recorded_at` when the gate wrote the record it comes from, and the text says it; a
  record without a time gives null
- S-009-66: with a walk kept from before a session's writes and an item cache those writes updated, `status --json` and
  `shipmill items show N` give the same state and holder for an issue triaged since, an issue whose pull request
  opened since, that pull request, and a question answered since, and `status` places each in the group, and in
  `waits_on_you` the `step`, that this state and holder give; the walk places an item only where the item cache keeps
  no facts of it, or older ones
- S-009-67: an item whose state changed since the gate handed it has no `retry_on`, `retry_at` or `retry_when` from that
  hand: none of those four items is in `next` with the retry of its earlier state's hand
- S-009-68: `unplaced` is an object with `total` and `refs`, the numbers of the open items no read here places, and the
  text's closing line names each of them; the schema describes both fields
- S-009-69: a plain `status` makes no more GitHub calls than before #4040; the build's pull request gives the time of a
  plain run over every open item of this repository before and after it

## Out of scope

- Repairing anything the report names: that stays github-ship-watch's "watch" scope
- Changing `watch_state.py`'s rows or exit code: the gate and `fleet.py` read them
- Several repos at once (`fleet.py report`)
- A gate on another host than this one: the job, log, and sessions are this machine's
- Reading the headless gate's process record (`gate.json`): the gate's last decision says
  whether its session runs

## Decisions relied on

- D-3: prose calls the release automation shipmill
- D-4: `[agents]` is read from `.github/shipmill.toml`
- D-14: the App line runs the gate's App check, which writes nothing
- D-15: a hold stops the gate on purpose; the report counts it as the person's to lift
- D-16: `--trusted-only` stays the unattended gate's; the report shows every item, and an outsider's title only as a
  JSON field beside `outsider`
- D-267: an issue shipmill's own workflows opened has the holder and the step its kind's row gives: a release or a
  deploy proposal is a step in `waits_on_you`, with the command that starts it. An outsider's issue is the
  maintainer's to review where the gate runs unattended, before any row that names it, so a command is given for
  none, and the live read and the kept one say so alike. Where the config names an App whose login this host doesn't
  know, an issue it may have opened counts in `unplaced` with its `outsider` null, and `unread` says why
  (`issue_authors`)
- D-223: who is trusted, as far as the author's association says it: `status` makes no permission read
- D-55: a check that fails to run is a problem of the answer, and the rest is still answered
- D-17: a headless session never reads as waiting on the user, and isn't in `claude agents`
- D-98 (supersedes D-19): a gate without an App is unfinished setup: a reason the report waits on you, and
  `GATE_NO_APP` is placed on the app line
- D-201: one answer object, whose JSON is its full serialization and whose text is worked out from it

## Issues

- shipmill/shipmill#211: S-009-1, S-009-2, S-009-3, S-009-4, S-009-5, S-009-6, S-009-7, S-009-8, S-009-9, S-009-10, S-009-11, S-009-12, S-009-13, S-009-14, S-009-15
- shipmill/shipmill#212: S-009-16, S-009-17, S-009-18, S-009-19, S-009-20, S-009-21, S-009-22, S-009-23
- shipmill/shipmill#231: S-009-24, S-009-25, S-009-26
- shipmill/shipmill#311: S-009-27
- shipmill/shipmill#3843: S-009-28, S-009-29, S-009-30
- shipmill/shipmill#3235: S-009-31, S-009-32, S-009-33
- shipmill/shipmill#3948: S-009-34, S-009-35, S-009-36
- shipmill/shipmill#3992: S-009-46, S-009-47, S-009-48, S-009-49, S-009-50, S-009-51
- shipmill/shipmill#4015: S-009-52, S-009-53, S-009-54, S-009-55
- shipmill/shipmill#4016: S-009-56, S-009-57, S-009-58, S-009-59, S-009-60, S-009-61
- shipmill/shipmill#4028: S-009-62, S-009-63, S-009-64, S-009-65
- shipmill/shipmill#4040: S-009-66, S-009-67, S-009-68, S-009-69
- shipmill/shipmill#3967: S-009-37, S-009-38, S-009-39, S-009-40, S-009-41, S-009-42, S-009-43, S-009-44, S-009-45

## Verification

Checked on main plus #212's PR with `tests/test_status_picture.py`, whose facts are built
in the test (rows, issues, pull requests, the job, the App), and the CLI tests run against
fakes of `watch_state.py`, `triage_state.py`, and `gh`. `shipmill status` was also run for
real on this repo on 2026-10-07: WORKING, with the summary's lines as Each line names them.

- S-009-1: dropped in #212
- S-009-2: `test_s009_2_a_broken_pipeline_row_is_stuck`, passing
- S-009-3: `test_s009_3_a_gate_that_isnt_ticking_is_stuck`, `test_s009_3_a_gate_after_sleep_or_before_its_first_run_isnt_stuck`, `test_s009_3_no_job_on_this_host_waits_on_you_rather_than_stuck`, `test_s009_3_the_log_failure_after_a_decision_is_its_last_line`, and `test_s009_3_a_traceback_shows_its_error_and_a_named_exit_code_is_still_a_number`, passing
- S-009-4: `test_s009_4_a_failed_app_check_is_stuck_and_shown` and `test_s009_4_an_app_key_missing_on_this_host_is_not_a_failure`, passing
- S-009-5: `test_s009_5_what_a_person_owes_waits_on_you`, passing
- S-009-6: dropped in #3967
- S-009-7: dropped in #212
- S-009-8: dropped in #212
- S-009-9: dropped in #212
- S-009-10: dropped in #212
- S-009-11: dropped in #212
- S-009-12: dropped in #212
- S-009-13: `test_s009_13_a_row_the_report_doesnt_place_is_printed_under_other` and `test_s009_13_a_row_the_sessions_line_shows_is_not_under_other_too`, passing
- S-009-14: `test_s009_14_rows_and_the_exit_code_stay_spec_008s`, passing for exit 0 and 1
- S-009-15: `test_s009_15_with_the_app_the_reads_pass_its_bot_login`, passing
- S-009-16: `test_s009_16_the_heading_is_the_repo_its_link_and_the_verdict_with_no_reasons_list`, `test_s009_16_the_whole_summary_reads_as_the_spec_shows_it`, `test_s009_16_each_reason_is_a_line_of_the_summary`, and `test_s009_16_the_gate_reasons_are_lines_too`, passing
- S-009-17: dropped in #3967
- S-009-18: `test_s009_18_each_item_has_its_own_link_never_a_search` and `test_s009_18_an_untrusted_pull_request_links_to_the_pull`, passing
- S-009-19: dropped in #3967
- S-009-20: dropped in #3967
- S-009-21: dropped in #3967
- S-009-22: dropped in #3967
- S-009-23: dropped in #3967
- S-009-24: dropped in #3967
- S-009-25: dropped in #3967
- S-009-26: `test_s009_26_pull_requests_no_gate_lands_wait_on_you` and `test_s009_37_an_issue_its_open_pull_request_closes_is_folded_into_it`, passing
- S-009-27: `test_s009_27_rows_and_json_read_the_apps_question_as_answered`, `test_s009_27_without_an_app_id_or_its_key_rows_and_json_read_as_before`, `test_s009_27_a_refused_login_read_warns_and_reads_as_before`, and `test_s009_27_a_failed_app_check_still_reads_with_the_bot_login`, passing
- S-009-28: `test_s009_28_a_default_run_starts_neither_the_goals_report_nor_the_chain_walk`, passing
- S-009-29: `test_s009_29_the_answer_matches_the_live_reads_on_the_same_facts`, passing
- S-009-30: `test_s009_30_fresh_reads_everything_live_and_keeps_it` and `test_s009_30_with_no_record_to_answer_from_status_reads_live`, passing
- S-009-31: dropped in #3967
- S-009-32: dropped in #3967
- S-009-33: dropped in #3967
- S-009-34: dropped in #3967
- S-009-35: dropped in #3967
- S-009-36: dropped in #3967
- S-009-37: the `test_s009_37_*` tests of `tests/test_3967_status_answer.py`, passing
- S-009-38: `test_s009_38_each_open_item_is_counted_once_at_every_limit`, `test_s009_38_the_default_answer_on_250_open_items_is_under_10_kb`, passing
- S-009-39: the `test_s009_39_*` and `test_3965_*` tests of `tests/test_3967_status_answer.py`, passing
- S-009-40: `test_s009_40_schema_prints_a_valid_json_schema_and_reads_nothing`, `test_s009_40_the_schema_has_each_field_of_each_object_and_describes_it`, and `tests/status_said.py`'s `valid` on every answer the suite builds, passing
- S-009-41: `test_s009_41_only_what_runs_is_running_and_its_item_is_taken_by_the_session`, `test_s009_41_a_stale_gates_last_sessions_are_not_said_to_run`, passing
- S-009-42: the `test_s009_42_*` and `test_3954_*` tests of `tests/test_3967_status_answer.py`, passing
- S-009-43: the `test_s009_43_*` tests of `tests/test_3967_status_answer.py`, passing
- S-009-44: `test_s009_44_the_text_ends_a_cut_list_with_the_command_that_prints_the_rest`, `test_s009_44_an_outsiders_title_is_in_the_json_alone_and_the_text_says_whose_it_is`, `test_s009_44_a_trusted_title_is_quoted_on_one_line_and_an_unknown_authors_left_out`, passing
- S-009-45: `test_s009_45_a_check_that_fails_is_the_machinerys_problem_and_the_rest_still_answers`, passing
- S-009-46: the `test_s009_46_*` tests of `tests/test_3992_status_health.py`, passing
- S-009-47: the `test_s009_47_*` tests of `tests/test_3992_status_health.py`, passing
- S-009-48: `test_s009_48_the_default_branch_says_its_checks_or_that_nobody_read_them`, passing
- S-009-49: the `test_s009_49_*` tests of `tests/test_3992_status_health.py`, passing
- S-009-50: `test_s009_50_work_nobody_takes_says_why_and_other_work_says_nothing`, `test_s009_50_a_reason_goes_with_nobody_alone`, passing
- S-009-51: the `test_s009_51_*` tests of `tests/test_3992_status_health.py`, passing
- S-009-52: the `test_s009_52_*` tests of `tests/test_4015_status_unread.py`, passing
- S-009-53: the `test_s009_53_*` tests of `tests/test_4015_status_unread.py`, passing
- S-009-54: `test_s009_54_a_standing_measure_with_no_measure_to_read_is_unmeasured_never_held`, passing
- S-009-55: the `test_s009_55_*` tests of `tests/test_4015_status_unread.py`, passing
- S-009-56: the `test_s009_56_*` tests of `tests/test_4016_status_kinds.py`, passing
- S-009-57: the `test_s009_57_*` tests of `tests/test_4016_status_kinds.py`, passing
- S-009-58: `test_s009_58_an_accept_comes_after_every_other_step_whatever_it_frees`, passing
- S-009-59: `test_s009_59_a_question_has_the_command_that_prints_it_and_no_other_step_has`, passing
- S-009-60: the `test_s009_60_*` tests of `tests/test_4016_status_kinds.py`, passing
- S-009-61: the `test_s009_61_*` tests of `tests/test_4016_status_kinds.py`, passing
- S-009-62: the `test_s009_62_*` tests of `tests/test_4028_gate_waits.py`, passing
- S-009-63: the `test_s009_63_*` tests of `tests/test_4028_gate_waits.py`, passing
- S-009-64: the `test_s009_64_*` tests of `tests/test_4028_gate_waits.py`, passing
- S-009-65: the `test_s009_65_*` tests of `tests/test_4028_gate_waits.py`, passing
