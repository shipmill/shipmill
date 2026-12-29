# S-155: One path for every gh call shipmill makes: tracked, waited for the limit, retried by kind

status: approved
serves: G-15

## Problem

shipmill/shipmill#2803. On 2026-12-13 the shipmill App's installation on shipmill/shipmill ran
out of its 5,000 GraphQL points an hour several times. Gate ticks ended `ERROR`, commands failed
on the first refusal, a pause lifted 49 s before the real reset on a stale `/rate_limit`, and
finding who spent the points took a manual dig through transcripts. Spec 114's budget
(`src/shipmill/github_budget.py`) and `gh_call.py`'s retries exist, but:

- **Calls outside the one path.** The budget is reached only through a gh shim or helper first on
  `PATH` (a gate session, a tick's reads) and through `shipmill gh`'s admission. `gh_call.run`,
  which the package and every skill script use, never reaches it. So a person's read commands
  (`status`, `status --item`, `queue`, `goals report`, `product plans`), which read as the App
  (S-112-20), spend the installation's points with no reserve, no wait, and no record; so do the
  gate's `gh api user` login read, the plugin's marketplace read, `precheck.py`'s `gh api -i`, and
  `shipmill gh`'s own pre-write reads (`app_gh.capture_gh`, `probe_gh`) and its queue label
  writes. `shipmill gh`'s GraphQL reads through `_through_gh` are admitted but never retried
- **Waits.** A primary-limit refusal of a GraphQL query, a `--paginate` read, or a list or view
  gets no wait; only a single-page `gh api` read waits, up to 60 s (`GH_LIMIT_WAIT`). The
  ledger's GraphQL budget is read from REST `gh api rate_limit`, which at 11:46Z showed 2,384
  points left while GraphQL's own `rateLimit` showed 0. A refusal whose reset is already past
  fails at once, though GitHub's counters disagree for some seconds. A tick refused on a read
  ends `ERROR`
- **Writes.** D-174 runs a write again only after GitHub's secondary-limit refusal of a
  one-request `gh api` call. A label set or a merge pinned to its head, which are safe to run
  twice, end `WRITE_UNSURE` after a cut connection; a comment, which is not, can't be read back
  for having landed, so it ends `WRITE_UNSURE` too
- **Tracking.** No record names a call's bucket, command, caller, GraphQL cost, result, waits,
  and retries, so #1848 and #1882 stay open and G-15's source (each run's own spend, per-minute
  refusals per bucket) has nothing to read

Scope, the maintainer's decision: only the GitHub calls shipmill's own code makes, in the package
(`src/shipmill/`, `shipmill gh`, the gate's tick) and the skill scripts (`skills/*/scripts/*.py`).
What an agent runs with plain `gh` is the agent's: no new `PATH` shim for sessions and no hook
routing an agent's own commands. The session's gh helper and the tick's shim stay as spec 114
built them, and run the same policy.

## Behaviour

Adds: `D-188`, `shipmill budget spend`, `shipmill budget spend --bucket --since --by --json`, `src/shipmill/gh_kind.py`, `src/shipmill/call_ledger.py`, `SHIPMILL_GH_BUCKET`, `SHIPMILL_GH_CALLER`, `LIMIT_TRIES`, `PAST_RESET_SPREAD`, `AMBIGUOUS_WAITS`, `CALLS_DAYS`, `CALL_MARKER`, `GH_SPENT`, `SECONDARY_HOLD`, `REPORT_SECONDARY_WAITS`, `SESSION_WAIT`.

### One function

`gh_call.run` (`skills/github-ship-watch/scripts/gh_call.py`, the package's `src/shipmill/gh_call.py`,
and after spec 148's slice 2 its module under the package's scripts folder) stays the one function shipmill's
code calls to run gh. Every call now runs through `shipmill.github_budget.call` exactly once:

- **gh is spec 114's shim or the session's gh helper** (the file gh resolves to on the call's
  `PATH` starts `#!/bin/sh` and its second line `# Written by shipmill`): `gh_call.run` spawns it
  once with `SHIPMILL_GH_CALLER` set, and the shim's own `call` runs the policy below. gh_call adds
  no retry and no wait of its own (S-011-23 carries over)
- **gh is the real gh**: `gh_call.run` calls `github_budget.call` in process on the bucket named
  by `SHIPMILL_GH_BUCKET` in the call's environment, else `host`, at the priority the call's kind
  gives (a write `write`; a read `session`, lowered by `SHIPMILL_GH_PRIORITY` to `tick` or
  `report`). TickReads.env sets `SHIPMILL_GH_PRIORITY=tick`, and `metrics.py` and `retro.py` set
  `report`, as they do today
- **gh spawned from inside an attempt** (`BUDGET_ENV` already set in its environment: a script a
  budget call runs, or the shim's own gh): gh runs as given, once, and writes no ledger line; the
  enclosing call's attempts and line count it

The loop of attempts has one owner, `github_budget._attempts`: it tells the failure, the kind, and
the waits below, runs gh at most `LIMIT_TRIES` times, and writes the ledger line. Its runner is one
spawn of gh (`gh_call.spawn`, or `app_gh`'s capturing spawn for `shipmill gh`), which retries
nothing; `run_by_policy` and `gh_call.run`'s own rerun and rate-limit wait fold into it, so no wait
is ever stacked on another (S-011-23 holds). A call's `timeout` bounds each run of gh, not the
waits between runs.

Each place that puts an App token in a gh environment names its bucket beside it in
`SHIPMILL_GH_BUCKET`: `app_gh.as_app`, TickReads.env (`src/shipmill/tick_read.py`), cli._PersonReads.env, the `--product`
read token (`cli._gh_component_read`), and the gate's sandbox-grant and proposal readers. A token
shipmill didn't mint (Actions' `GITHUB_TOKEN`, a person's `GH_TOKEN`) is `host`'s.

In a skill script started without the package (`uv run --no-project python`), `gh_call.py` keeps
today's rules, since no budget is there to reach; with the package importable it hands the call to
the package's `gh_call.run`. Spec 148's slice 2 (shipmill/shipmill#2766) moves the logic into the
package and removes the no-package branch with the guard of slice 1 (shipmill/shipmill#2765).

Every gh process shipmill's code starts goes through `gh_call.run`, save these, each named in a
comment beside its spawn:

- `gh api rate_limit` and the GraphQL `rateLimit` probe of the budget and the host pause, which
  spend nothing of the limit they read or at most one point, and run inside a budget call
- `gh auth token` and `gh auth status`, which ask GitHub nothing
- `shipmill gh` run from a terminal, with `--watch`, or with `--paginate` streaming to the
  terminal, whose output can't be captured: admitted by the budget and recorded in the ledger,
  run once, as today (`app_gh.run_gh`)

The calls found outside today are routed through it: `precheck.py`'s `gh_transport` (its `-i`
read kept: `gh_call.run` returns the status and headers it parses), the gate's `run_command` for
`gh api user` and the plugin's marketplace read, `app_gh.capture_gh` and `probe_gh` and every
caller of them (the pre-write reads of `shipmill gh`, `_through_gh`, `_queue`, `_unqueue`,
`_visibility`), `app_gh.feed_gh`, and `cli._gh_component_read`. `metrics.patient`'s own waits are
removed: a `report` read's secondary-limit waits are the budget's, 60, 120, then 240 s
(`REPORT_SECONDARY_WAITS`, S-112-10's numbers), and no read waits twice.

### Kinds

`src/shipmill/gh_kind.py` gives each call one kind, from its words alone:

| Kind | Calls |
|---|---|
| read | `list`, `view`, `status`, `diff`, `checks` without `--watch`; `gh api` with GET (its default without a field); a GraphQL query whose text is in a `query=` field and starts with neither `mutation` nor a name that `is_read` refuses; `gh repo clone`; `gh run view --log-failed` |
| idempotent write | `gh issue edit`, `gh pr edit`, `gh release edit`; `gh issue comment --edit-last`, `gh pr comment --edit-last`; `gh issue close`, `gh issue reopen`, `gh pr close`, `gh pr reopen`, `gh pr ready` without `--comment`; `gh pr merge --match-head-commit`, `gh pr merge --auto`; `gh label create --force`, `gh label edit`; `gh api` with `-X PUT`, `-X PATCH`, or `-X DELETE` and no `--paginate`; `gh api -X POST repos/<o>/<r>/issues/<n>/labels` (adding labels that are there is no change) |
| marked write | `gh issue comment`, `gh pr comment` (without `--edit-last`), `gh issue create`, `gh pr create`; `gh api -X POST` (or a field without `-X`) to `repos/<o>/<r>/issues`, `repos/<o>/<r>/pulls`, or `repos/<o>/<r>/issues/<n>/comments`, its body in a `body` field |
| once write | every other write: a GraphQL mutation, a GraphQL call whose query is in a file (`-F query=@file`, `--input`), `gh release create`, `gh pr review`, `gh pr merge` without `--match-head-commit` or `--auto`, any write with `--comment`, any `gh api` POST not listed above |

A call that reads its stdin (`github_budget.reads_stdin`) from a terminal or a pipe shipmill
doesn't hold is never run twice, whatever its kind. A call given its stdin as text in process
(`gh_call.run(..., stdin=...)`) is fed the same text on each run.

### Failures

`gh_call.run` tells a call's failure as one of: the **primary limit** (GitHub answered 403 or 429
with `X-RateLimit-Remaining: 0`, or gh's stderr reads `API rate limit (already )?exceeded`, or a
GraphQL error of type `RATE_LIMITED`), the **secondary limit** (`secondary rate limit`, or 403 or
429 with `Retry-After`), **ambiguous** (a timeout or a cut connection, `unexpected EOF`, any 5xx,
gh killed by its timeout), or another failure (refused auth, a client 4xx, disk), which runs once
as today.

A refusal's reset comes from the call's own answer, never from REST `/rate_limit`'s `graphql`:

- `Retry-After` or `X-RateLimit-Reset` in the answer's headers. Every single-page `gh api` call,
  GraphQL queries and mutations included, runs with `--include`; a `--paginate` call never does
- else, for a call that spends `graphql`, the GraphQL probe: `gh api graphql --include` with
  `rateLimit { limit remaining used resetAt }`, run with `BUDGET_ENV` set. A spent installation
  answers it `RATE_LIMITED` with no data, so its reset is read from that answer's
  `X-RateLimit-Reset` (with `X-RateLimit-Resource: graphql`), and from `resetAt` only when it
  succeeds. It costs one point when it succeeds and none when refused
- else, for `core`, `gh api rate_limit`'s `core`, which matched GitHub on 2026-12-13

The host's `github_limit` pause (spec 095, S-114-8) lifts on the same probes: `graphql` room from
the GraphQL probe, `core` from `gh api rate_limit`, so it no longer lifts on REST's `graphql`
before the real reset.

### What runs again

| Failure | read | idempotent write | marked write | once write |
|---|---|---|---|---|
| primary limit | waits until the reset plus 5 to 15 s (`READ_SPREAD`) when the reset is within the call's bound (below), then runs again | as a read, the spread 0 to 5 s (`WRITE_SPREAD`) | read back first (below); runs again only when the marker is absent | runs again as a read does when it is one request (`gh api` without `--paginate`); else once, with `WRITE_UNSURE` |
| primary limit, reset already past | runs again after 5 to 15 s (`PAST_RESET_SPREAD`) | the same | read back first, then the same | as above |
| secondary limit | after 60 s, then 120 s (`SECONDARY_WAITS`) | the same | read back first, then the same | the same, one request only |
| ambiguous | once more after 5 s (`GH_PAUSE`) | runs again after 5 s, then 15 s (`AMBIGUOUS_WAITS`) | read back; runs once more only when the marker is absent | once, with `WRITE_UNSURE` |

**The bound.** A call whose priority before the write override is `session` (the default, a
person's or a session's script and its writes) waits at most `SESSION_WAIT` (90 s) in all, its
admission wait included, so it ends inside Claude Code's 2 min Bash timeout; a `tick` or `report`
call waits up to `WAIT_MAX` (5 min) for each limit, as admission does (S-114-5). A wait that would
take a `session` call past 90 s in all is not taken: so a `session` call gets the secondary
limit's 60 s wait and not its 120 s one, and an admission whose reset is further away than what is
left of 90 s exits 75 as S-114-5's refusal does.

One `shipmill gh` call makes several gh calls, some in the session's gh helper, so its bound is a
moment: `SESSION_WAIT` after it starts, which it hands to each of them in `SHIPMILL_GH_WAIT_UNTIL`.
No wait of any of them goes past it, a write's wait for its bucket's turn (S-114-7) included: a write
whose turn doesn't come by then isn't sent, and the call exits 75 and says so, or ends with
`WRITE_UNSURE` when an earlier run of it may have gone through (#3842).

A call runs at most `LIMIT_TRIES` (4) times in all. A limit whose reset is beyond the call's bound
is not waited out: the call exits `REFUSED_EXIT` (75) and its stderr ends
`GitHub's <resource> limit of <bucket> is spent until <time>` (`GH_SPENT`), and the reset is saved
in the bucket's record, so the next call on it is refused by admission (S-114-5) without spending.
A retried idempotent write whose answer says the state already holds is done: a 404 removing a
label that is gone, and a `gh api -X PUT repos/<o>/<r>/pulls/<n>/merge` answered 405 or 422 for a
pull request `gh pr view --json state,headRefOid` reads merged at the pinned `sha`. `gh pr merge`
itself reads the state first and exits 0 on a pull request already merged, so its rerun needs no
read back; with `--delete-branch` its rerun deletes a branch already gone, which gh reports and
which is done too.

**The marker.** A marked write carries the `call` pair as the last lines of its body: a kind
registered in `domain.codec`'s `MARKS` with one key, `id`, 16 random hex digits, written through
the codec's `render` in spec 160's grammar (D-197), so its marker line
`<!-- shipmill:call id=<id> -->` stands under its visible line, `Sent as write <id>.` (amended by
spec 166 section 8: the positional `<!-- shipmill:call <id> -->` this spec first named predates
D-197, and the codec would read it as malformed). `forge.call` adds it (`forge.marked`) before the
first run and after every check `shipmill gh` makes of the body (D-187's markers are first lines,
untouched), and a body that already ends with a call pair keeps it, so a retried write never
carries two. This refines D-187: the runner finds the body to add the marker, and reads nothing
else in it. By the body's form:

| Body given as | The marker goes |
|---|---|
| `--body <text>`, `-b <text>`, `--body=<text>` | appended to the value, after a newline |
| `--body-file <path>`, `-F <path>` of a `comment` or `create` | the file's text is read, the marker appended, and gh given the result on its stdin as `--body-file -` |
| `--body-file -` with stdin text held in process | appended to that text |
| `-f body=<text>`, `-F body=<text>`, `--raw-field body=<text>` | appended to the field's value |
| `-F body=@<path>` | the file's text read and passed as `-f body=<text and marker>` |
| `--input <path>` JSON with a `body` string | the JSON read, the marker appended to `body`, passed on stdin as `--input -` |
| none of these (an editor, `--fill`, a stdin shipmill doesn't hold) | no marker: the write is a once write |

Its read back waits `GH_PAUSE` first, since GitHub's lists trail a fresh write by seconds, then
reads through `gh_call.run`:

- a comment: `gh api --paginate "repos/<o>/<r>/issues/<n>/comments?since=<the first run's start less 60 s>&per_page=100"`
- an issue: `gh api "repos/<o>/<r>/issues?state=all&sort=created&direction=desc&per_page=100&since=<same>"`,
  pull requests in the list skipped
- a pull request: `gh pr list --head <branch> --state all --json url,body`; a create that names
  no `--head` (gh takes the checkout's branch), and `gh api`'s create, read
  `gh api "repos/<o>/<r>/pulls?state=all&sort=created&direction=desc&per_page=100"`

The marker found means the write landed: the call succeeds, its result `landed`, printing the URL
gh would have printed. Absent, the write runs once more with the same marker. A read back that
fails ends the call with `WRITE_UNSURE`, as today.

### The tick defers

A tick whose GitHub read ends on `GH_SPENT` or a budget refusal ends `PAUSED` (D-124), naming the
bucket and its reset, and starts no session; it no longer ends `ERROR`. The next tick reads the
bucket's record before any read (S-114-9). A read that ends on the secondary limit past its waits,
which carries no reset, writes the bucket's `github_limit` pause (S-114-8) for `SECONDARY_HOLD`
(10 min), which the next ticks honour before any read, and ends the tick `PAUSED` naming that
time. A sweep's read that ends either way does not count toward the sweep's back-off
(`walk_records.SweepFailed`).

### The ledger

The bucket's record (`host/github/<bucket>.json`, S-114-2) is updated from every answer's
`X-RateLimit-Remaining`, `X-RateLimit-Limit`, and `X-RateLimit-Reset` for the resource the call
spent, at no cost; its `graphql` budget is read from GraphQL's `rateLimit` when probed, never from
REST `/rate_limit`'s `graphql`. A missing record is no longer probed before a call: the call runs,
and its answer's headers seed the record; a stale record is probed as before, and so is the
bucket after a call that failed on a limit (another failure says nothing of the budget, and its
answer's headers are already saved).

Each call `gh_call.run` makes, whichever path, appends one JSON line to
`host/github/calls/<bucket>/<YYYY-MM-DD>.jsonl` (`src/shipmill/call_ledger.py`, the UTC day of its
start), written with `O_APPEND` in one write, so concurrent writers never interleave:

| Key | Value |
|---|---|
| `at` | the first run's start, ISO 8601 UTC |
| `ms` | the call's whole time, waits included |
| `bucket`, `priority`, `resource` | as the budget took them (`resource`: `core`, `graphql`, or both) |
| `kind` | `read`, `idempotent`, `marked`, `once` |
| `command` | gh's words up to the first flag, and for `gh api` its endpoint; never a field value, a body, a query's text, or a token |
| `caller` | `SHIPMILL_GH_CALLER` when set, else the skill script's file name or `shipmill <subcommand>`; `gh_call.run`'s `caller=` sets it |
| `cost`, `cost_from` | GraphQL points: the answer's `rateLimit.cost` (`rateLimit`), else the drop in `X-RateLimit-Remaining` from the bucket's record just before gh ran, in the same window and only when no other call changed that record while it ran (`remaining`, an upper bound, since other callers share the bucket; #3347), else null; a REST call's requests, 1 a page when known |
| `remaining`, `reset` | the resource's after the call, null when unknown |
| `result` | `ok`, `failed`, `spent`, `refused` (admission), `unsure`, `landed` (a marker read back) |
| `exit` | gh's last exit code, or 75 |
| `waits` | each wait in order: `{"s": <seconds>, "why": "reserve" \| "primary" \| "past_reset" \| "secondary" \| "ambiguous" \| "transient" \| "turn"}`; `turn` is a write's wait for its bucket's turn inside a `shipmill gh` call, the only one the ledger holds |
| `runs` | how many times gh ran |

A ledger line that can't be written prints one stderr line and never stops gh. The first line of
a UTC day removes that bucket's files older than `CALLS_DAYS` (7) days.

`shipmill budget spend` reads the lines: by default the last hour on every bucket, summed by
caller: calls, GraphQL points, REST requests, refusals by the limit, and the time spent waiting.
`--bucket B`, `--since <n>m|<n>h|<n>d`, `--by caller|command|bucket`, and `--json` (one object
with `buckets`, `since`, and `rows`).

docs/retry-policy.md is rewritten to these rules in the build that changes them (D-174 holds:
the page and the code change together).

### What this replaces

- D-174, in part: its write rule and its one-implementation sentence (D-188)
- D-124, in part: the ledger's `graphql` budget is read with GraphQL's own probe and the answers'
  headers, not with `gh api rate_limit` alone (D-188)
- S-011-21, S-011-22, S-011-23: `--include` now goes on GraphQL calls too, the 60 s
  `GH_LIMIT_WAIT` gives way to `WAIT_MAX`, and the no-double-wait rule holds by `_attempts`
  owning every wait
- S-114-5, for a `session` call: its admission waits at most what is left of `SESSION_WAIT`
  (90 s), not `WAIT_MAX`; a `tick`, `report`, or `write` call outside a session keeps 5 min
- S-114-2, S-114-6: the record is also filled from each answer's headers, a missing record is
  seeded by them rather than probed, and its `graphql` is probed by GraphQL; a primary refusal is
  waited out as above, its reset still recorded
- S-112-10: `metrics.patient`'s waits move into the budget as `REPORT_SECONDARY_WAITS`
- S-112-13: a sweep that fails on a GitHub limit ends the tick `PAUSED`, not `ERROR`; any other
  failed sweep read still ends it `ERROR`
- D-187, refined: the runner adds the `call` pair to a marked write's body

## Acceptance criteria

- S-155-1: `gh_call.run` on the real gh calls `github_budget.call` once on the bucket
  `SHIPMILL_GH_BUCKET` names, else `host`: a call at the bucket's `tick` reserve with
  `SHIPMILL_GH_PRIORITY=tick` is refused with exit 75 and gh never runs; with gh resolving to a
  file whose second line is `# Written by shipmill` it spawns gh once and calls no budget
- S-155-2: a skill script's call goes through the shared function: `pr_gate.py`'s `gh_run`,
  `watch_state.py`'s runner, and `precheck.py`'s `gh_transport`, run with the package importable
  and a fake gh, each write one ledger line naming the script as `caller`; a static check finds no
  `subprocess` call in `src/shipmill/` or `skills/*/scripts/` whose program can be gh outside
  `gh_call.py`'s spawn and the exceptions this spec names
- S-155-3: `cli._PersonReads`, TickReads.env, `app_gh.as_app`, and `cli._gh_component_read`
  set `SHIPMILL_GH_BUCKET` to the App's bucket beside the App's token: `status --item` with
  `[agents] app_id` writes ledger lines on `app-<id>-<owner>`
- S-155-4: a GraphQL read refused on the primary limit with `X-RateLimit-Reset` 120 s ahead
  waits 120 s plus 5 to 15 s and runs again, and its second run's success is the call's result;
  a `gh pr list` refused so reads its reset from the GraphQL probe, from the `X-RateLimit-Reset`
  of the probe's own `RATE_LIMITED` answer when the installation is spent and from `resetAt` when
  it answers, never from REST `/rate_limit`'s `graphql`
- S-155-5: a read refused on the primary limit whose reset is already past runs again after 5 to
  15 s; a call refused four times stops with the last refusal
- S-155-6: a `tick` read refused on a reset more than 5 min away, and a `session` read refused
  on a reset more than 90 s away, is not waited out: it exits 75 with
  `GitHub's graphql limit of <bucket> is spent until <time>`, the reset is saved in the bucket's
  record, and the next call on the bucket is refused by admission without running gh; a `session`
  read refused on a reset 80 s away waits it out, while one already past 30 s of admission wait
  exits 75 rather than going past 90 s in all, and one refused twice on the secondary limit stops
  after the 60 s wait
- S-155-7: an idempotent write (`gh pr edit --add-label`, `gh api -X PATCH`, `gh api -X POST
  .../issues/<n>/labels`, `gh pr merge --match-head-commit`) refused on the primary or the
  secondary limit waits and runs again; one that fails ambiguously (a 502, `unexpected EOF`) runs
  again after 5 s and then 15 s; a `gh api -X PUT .../pulls/<n>/merge` rerun answered 405 for a
  pull request read merged at the pinned head is done, and a `gh pr merge --match-head-commit
  --delete-branch` rerun that exits 0 on an already merged pull request is done
- S-155-8: a marked write carries the `call` pair `domain.codec` registers and renders, its
  marker line `<!-- shipmill:call id=<id> -->` (spec 160's grammar, D-197; amended by spec 166
  section 8), as its last body lines in each body form the spec's table lists (`--body`,
  `--body-file <path>`, `--body-file -` with held stdin, `-f body=`, `-F body=@<path>`,
  `--input <path>`), and a write with none of them is a once write; after an ambiguous failure
  its read back finding the marker ends the call `landed` with exit 0 and gh run once, and not
  finding it runs the write once more with the same marker; a read back that fails ends it with
  `WRITE_UNSURE`
- S-155-9: a once write (`gh release create`, a GraphQL mutation) that fails ambiguously runs
  once and ends with `WRITE_UNSURE`; refused on the secondary limit it runs again only when it is
  a one-request `gh api` call
- S-155-10: every call appends one ledger line with each key the spec names, in one write: a
  GraphQL read's `cost` is its answer's `rateLimit.cost` when it asks for it, else the drop in
  remaining with `cost_from` `remaining`; `command` holds no field value or query text; two
  threads writing at once leave whole lines; a day's first line removes files older than 7 days;
  an unwritable ledger prints one line and gh still runs
- S-155-11: each answer's `X-RateLimit-*` headers update the bucket's record for the resource it
  spent, and a missing record is seeded by them with no probe run; a stale record's `graphql` is
  probed with the GraphQL probe, and REST `/rate_limit`'s
  `graphql` is never saved; a `github_limit` pause whose REST `graphql` shows room while the
  GraphQL probe answers `RATE_LIMITED` holds until the probe's reset
- S-155-12: a tick whose read ends `GH_SPENT` or refused by admission ends `PAUSED` naming the
  bucket and its reset; one whose read ends on the secondary limit past its waits writes the
  bucket's `github_limit` pause for 10 min and ends `PAUSED` naming its end, and the next tick
  inside it makes no GitHub read; neither starts a session or counts a failed sweep, and neither
  ends `ERROR`
- S-155-13: `shipmill budget spend --since 1h --by caller --json` sums calls, GraphQL points, REST
  requests, refusals, and wait time per caller from the ledger lines, and `--bucket` keeps one
  bucket's
- S-155-14: a call's waits are `_attempts`' alone: a `report` read refused on the secondary limit
  waits 60, 120, then 240 s and no more (`metrics.patient` adds none), a read `gh_call.run` runs
  through the budget gets no second rate-limit wait, a tick's reads carry `SHIPMILL_GH_PRIORITY=tick`,
  and a call's `timeout` bounds each run of gh
- S-155-15: docs/retry-policy.md states these rules and names each constant, and D-188 is in
  docs/decisions.md

## Out of scope

- An agent's own `gh` calls (the maintainer's scope decision): no new shim or hook for them
- Deferred writes and resuming a session after the limit (shipmill/shipmill#2020): a write past
  `WAIT_MAX` still fails here; the marker is what an outbox would deduplicate by, and #2020 stays
  postponed until a session dies on a limit under this spec
- Spending fewer calls (the read cuts in flight, shipmill/shipmill#2789, #2790): this spec counts
  and paces calls, it removes none
- Adding `rateLimit { cost }` to every GraphQL query shipmill sends (#1848's proposal): the
  ledger reads it where a query asks for it, and the drop in remaining otherwise; per-tick totals
  in `tick.json` follow as their own issue once the ledger exists
- `land.py`'s git pushes, `metrics.py`'s report waits, and claims' compare-and-swap (spec 102):
  their rules in docs/retry-policy.md stay

## Decisions relied on

- D-14
- D-124
- D-174
- D-185
- D-187

## Issues

- shipmill/shipmill#2816: S-155-1, S-155-4, S-155-5, S-155-6, S-155-7, S-155-9, S-155-10, S-155-11, S-155-14
- shipmill/shipmill#2817: S-155-8
- shipmill/shipmill#2818: S-155-2, S-155-3
- shipmill/shipmill#2819: S-155-12
- shipmill/shipmill#3355: S-155-13, S-155-15

## Verification
