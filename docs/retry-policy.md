# Retry policy

One page for what every shipmill command, tick, and session does when a call fails: which
failures run again, how long they wait, and what follows when the retries run out. It is
binding (D-174): a command that calls GitHub, git, or the package index follows it, and a
change to a retry, a wait, or what follows changes this page in the same pull request.

Every number below is a constant on the default branch, named beside it. When this page and
the code disagree, the code wins and the page is the bug: open an issue.

## The rules

**Failure classes**

| Class | How it is told |
|---|---|
| transient network | a timeout, `deadline exceeded`, a reset or refused connection, a cut-off response (`unexpected EOF`); a git network command stopped at its limit (below) |
| 5xx | GitHub answered `HTTP 5xx` |
| rate limit | GitHub answered 403 or 429 with its rate-limit headers, or `API rate limit exceeded`, or `secondary rate limit`; or shipmill's own budget holds the call at its reserve (spec 114) |
| refused auth | 401, or a 403 without the rate-limit headers; for Claude, a refused credential, or its API's 403 refusing the account |
| client 4xx | any other `HTTP 4xx`: not found, a bad query, a ref that already exists (422) |
| disk | `No space left on device` |

**Operation kinds**

- **read**: changes nothing in a repository. `gh ... list` and `gh ... view`, `gh api` with GET (its
  default without a field), a GraphQL query, `git fetch`, `git ls-remote`, and `gh event listen`,
  which waits for minutes and so takes no write turn (#3808)
- **conditional write**: lands only if the state it read still holds, so its outcome can be
  read back. A claim's compare-and-swap (spec 102): `create_ref` that GitHub refuses with 422
  when the ref exists, and `updateRefs` from the tip it read; the create of a number's ref
  (spec 177), which the same 422 refuses; a `git push` without force: a
  new tag, which origin refuses once the tag exists, or a branch, which only fast-forwards
- **plain write**: anything else that changes GitHub: a comment, a label, a pull request, a
  merge, a release

A write runs again only after a failure that proves it did not land: GitHub's limit refusal of
a one-request write, or a read of the ref that shows it unchanged. After any other failure it
may have landed, and it never runs again, save an idempotent write (below).

**How long a git command may take (#3799).** A connection that hangs without closing never fails
by itself, so git's network commands end after a limit (`host/git.py`). A limit ends what
will never answer; it is no measure of speed, since one that cut a slow command that works would
cut it again on every tick:

- **A stalled HTTP read** ends by git's own low-speed limit (`LOW_SPEED`): under 1 byte/s for
  300 s. A transfer that moves at all goes on. A value the environment sets
  (`GIT_HTTP_LOW_SPEED_LIMIT`, `GIT_HTTP_LOW_SPEED_TIME`) is kept. It is never set for a push,
  which is quiet while git packs and while origin's hooks run
- **The whole command** ends after `LIMITS`, over ssh too, which has no low-speed limit: 5 min for
  `git ls-remote`, which gets a list of refs; 60 min for `git fetch`, which may bring a whole large
  repository; 60 min for `git push`, which runs the checkout's own `pre-push` hook first
- **A local git command** has no limit: it waits on nobody, and one stopped half way could leave
  the checkout broken

git and every process under it get SIGTERM, on which git removes its lock files, and after 10 s
(`GRACE`) SIGKILL. A fetch or `ls-remote` ended by either limit is a transient network failure: it
runs once more, so a read that hangs over ssh ends a tick after at most twice its limit and
`GIT_PAUSE`. A push ended so may have landed: it is never run again by `Git.push`, its error ends
with `PUSH_UNSURE`, and the release's pushes read the ref on origin before they call it rejected.

**Kinds under the budget (spec 155, D-188).** Every gh call shipmill's own code makes runs
through `forge/gh_call.run`, a shim over `forge.call`, and the budget's `call_ran`, which sorts it by
`forge.gh_kind.kind`:

- **read**: as above
- **idempotent**: a write whose second landing changes nothing: `gh issue edit`, `gh pr edit`,
  a close, reopen, or ready without a comment (`--comment`, `-c`), `gh pr merge --match-head-commit` or `--auto`,
  `gh api` with `-X PUT`, `PATCH`, or `DELETE` and no `--paginate`, and a `POST` to an issue's
  `labels` (spec 155's kinds table lists every one)
- **marked**: a write that adds a comment, an issue, or a pull request with its body in one of
  spec 155's forms (`--body`, `--body-file`, held stdin, a `body` field, `--input`): `forge.call`
  ends the body with the `call` pair (`domain.codec`'s kind, `id=` 16 random hex digits,
  `forge.marked`), and reads the write back before it runs it again (S-155-8). One whose body is
  in none of them (an editor, `--fill`, a stdin shipmill doesn't hold), or that the pair would
  take past GitHub's 65,536 characters (`forge.marked.BODY_LIMIT`), runs as a once write, and
  so does every marked write the session's gh helper or a tick's shim runs
- **once**: any other write: a release, a GraphQL mutation, a close or reopen with a comment

**What each pair does**

| Class | Kind | Retries and waits | Longest wait | When they run out |
|---|---|---|---|---|
| transient network, 5xx | read | 1 rerun after 5 s (`GH_PAUSE`; a git read, `GIT_PAUSE`); `downstream collect`'s read of a downstream's runs or jobs (`ops/downstream_collect.py`, #3830) is read again on each poll, every 30 s (`POLL_SECONDS`), until that downstream's `timeout_minutes` from its dispatch, while the other downstreams are still collected; a malformed answer, a failed write of a check, and any 4xx are not read again | 5 s; collect's 30 s | the command's stderr ends `transient GitHub API error: rerun` (`GH_RERUN`); a git read's error reads `git <args> failed, run again after 5 s: <git's error>`; collect's ends that downstream's check `failure` titled `couldn't read`, and collect exits 2 naming the downstream and the error once every other check has ended |
| transient network, 5xx | conditional write | a claim's write, and the create of a number's ref: none. A release's push (`ops/release_land.py`): the tag's push runs again after 2, 5, then 10 s (`TAG_RETRY_WAITS`), each time only once `git ls-remote` shows no tag on origin; the sync commit's push to the default branch runs up to 5 times (`SYNC_ATTEMPTS`), each rebuilt on a fresh fetch, until the branch's rules refuse it; a sync that landed although git reported an error is found on the fetched branch and not pushed again; the release commit's push to its branch: none, and one that landed although git reported an error is found on origin and counts as pushed; so do the work branch's push and the delete of an orphaned one (`ops/release_prepare.py`), each run once | 10 s for a tag | a failed move (`updateRefs`) reads the ref back: its new commit there is written, another writer's is taken, the old tip is the command's error naming the ref (`forge/claim_refs._move`); a failed `create_ref` is the command's error, and a number's is never read back: one created all the same is a gap, and a rerun takes the next number (`forge/id_refs.py`); a tag found on origin at the release commit counts as pushed, one at another commit is the release's error, and so is a fourth failed tag push or a fifth failed sync push |
| transient network, 5xx | plain write | none: never run twice; under the budget, an idempotent write runs again after 5 s, then 15 s (`AMBIGUOUS_WAITS`), and a rerun that fails only because the first run landed (a `DELETE` answered 404, a merge answered 405 or 422 for a pull request read merged at the pinned head) is done; a marked write is read back after 5 s (`GH_PAUSE`): the item's comments, the repo's issues, or its pull requests since the first run's start less 60 s (`forge.marked.BACK_SINCE`), and its `call` marker found ends the call `landed`, exit 0, printing what gh would have; not found, it runs once more with the same marker | 15 s; a marked write's 5 s | the command's error is gh's; under `shipmill gh`, the session's gh helper, a tick's gh shim, and `forge/gh_call.run` it ends with a line saying the write was not run again and may have gone through, naming the reads to check it with first (`forge.gh_kind.WRITE_UNSURE`); so does a marked write whose read back fails, or whose second run fails too |
| rate limit (primary) | read, idempotent write, one-request write | under the budget, the call waits for the reset its answer's headers carry (`Retry-After`, or `X-RateLimit-Reset` once `X-RateLimit-Remaining` is 0), else the reset the probes read: GraphQL's own `rateLimit` (`RATE_QUERY`) for graphql, never REST `/rate_limit`'s, and REST's for core; then 0 to 5 s for a write or 5 to 15 s for a read, and runs again; a reset already past waits 5 to 15 s (`PAST_RESET_SPREAD`); at most 4 runs in all (`LIMIT_TRIES`). Outside the budget, a single-page `gh api` read waits up to 60 s (`GH_LIMIT_WAIT`) and runs once more | 5 min (`WAIT_MAX`); a `session` call's waits 90 s in all (`SESSION_WAIT`) | a reset beyond the bound exits 75 with `GitHub's <resource> limit of <bucket> is spent until <time>` (`GH_SPENT`), the reset saved in the bucket's record so the next call is refused by admission; outside the budget, `rate limited: resets in <n> s` (`GH_LIMITED`) |
| rate limit (secondary) | read | under the budget, runs again after 60 s, then 120 s (`forge.budget.SECONDARY_WAITS`), 180 s in all; a `report` read (`script metrics`, `script retro`) after 60, 120, then 240 s (`REPORT_SECONDARY_WAITS`, S-112-10), 420 s in all, and metrics adds none; a `session` call stops at its 90 s | 240 s | gh's error; under the budget, the bucket's ledger is read again |
| rate limit (secondary) | conditional or plain write | an idempotent write and a write of one request (`gh api` without `--paginate`) run again after 60 s, then 120 s, since the refusal proves GitHub did not perform it; a marked write waits as they do, is read back, and runs again only when its marker is absent (a primary refusal the same, after its reset); any other write runs once, since it may be several requests and some may have gone through | 180 s in all | gh's error, and for a write that ran once the may-have-gone-through line; the bucket's ledger is read again |
| rate limit (budget reserve) | every kind | a reset at most 5 min away (`WAIT_MAX`; a `session` call's 90 s in all, `SESSION_WAIT`) is waited out, plus 0 to 5 s for a write (`WRITE_SPREAD`) or 5 to 15 s for a read (`READ_SPREAD`), then the ledger is read again | 5 min and the spread | exit 75 (`REFUSED_EXIT`) with `GitHub's <resource> budget of <bucket> is at its <priority> reserve until <time>`; gh never runs |
| refused auth | every kind | none, save a tick's pre-check read refused (401) with its cached read token, which runs once more on a token minted anew (#2482) | 0 | the command's error; a session's end maps to `auth` (below) |
| client 4xx | every kind | none, save `shipmill land`'s read of a publish run GitHub just named, whose 404 is read again every 15 s up to its 30 min deadline (below) | 0; 15 s for that read | the command's error; a claim's 422 reads as taken, and a number's 422 that says its ref exists sends the command on to the next number |
| disk | every kind | none | 0 | the command's error; a session's end maps to `disk` (below) |

A call that read its stdin (`--body-file -`, `--input -`, a field's `@-`) never runs again,
since its input went to the first attempt (`forge.gh_kind.reads_stdin`), save a marked write
whose stdin shipmill holds and feeds again. Writes on one bucket
run one at a time, at least 1 s apart (`WRITE_GAP`); a write waits up to 5 min for its turn
(`TURN_WAIT`), then runs without it. A call's waits are the budget's `_attempts`' alone: a
read the budget runs gets no second wait from `gh_call.py` (S-011-23, S-155-14), and a call's
`timeout` bounds each run of gh, a run it kills read as an ambiguous failure (`TIMED_OUT`).

**One `shipmill gh` call.** Every wait of one `shipmill gh` call ends within 90 s of its start
(`SESSION_WAIT`), under Claude Code's 2 min Bash timeout: its admission's, each of its gh calls', the
session's gh helper's, and a write's for its turn. It hands that moment to its gh calls in
`SHIPMILL_GH_WAIT_UNTIL` (`gh_call.WAIT_UNTIL_ENV`), and a wait that would go past it isn't taken: a
reset further away exits 75 naming its time, and a write whose turn doesn't come by then is not sent
and exits 75 saying so (`forge.budget.NO_TURN`), or ends with the may-have-gone-through line when an
earlier run of it may have landed. Exit 75 means nothing was written: run the command again. A write
outside `shipmill gh`, such as a tick's or a release's, keeps the 5 min turn.

**What a call leaves.** Each call writes one line to the host's call ledger,
`$XDG_STATE_HOME/shipmill/host/github/calls/<bucket>/<YYYY-MM-DD>.jsonl`, kept 7 days
(`forge.call_ledger.CALLS_DAYS`): its bucket, priority, kind, command words (no field value or query
text), caller (`SHIPMILL_GH_CALLER`, else the script or command), cost, result, runs, and each
wait with its reason. Each answer's `X-RateLimit-*` headers update the bucket's record, and a
missing record is seeded by them with no probe run (S-155-10, S-155-11).

`shipmill budget spend` sums those lines for the host: calls, GraphQL points, REST requests,
refusals by a limit and the seconds waited, by default over the last hour on every bucket, a row
per caller. `--bucket B` keeps one bucket's, `--since <n>m|<n>h|<n>d` goes further back, at most the
7 days the ledger keeps, and `--by caller|command|bucket` picks the rows (S-155-13). `points` counts
what each line knows; `unpriced` is how many calls may have spent points their line doesn't know. A
refusal is a wait on GitHub's primary or secondary limit, or a call that ended `spent` or `refused`.

**What a tick does when its retries run out.** A failure a tick can't get past ends it `ERROR`
(`tick.json`'s action), naming the failure; the next tick starts over, save for a failed sweep.
A call GitHub's limit refused is no such failure: it ends the tick `PAUSED`, starts no session
and counts no failed sweep (S-155-12). When the refusal is shipmill's own (`GH_SPENT`, or the
bucket at the tick's reserve) the line names the bucket and its reset, which the bucket's record
holds, so the next tick stops before any read. GitHub's secondary limit past its waits carries no
reset: unless the record knows one, the tick writes the bucket's `github_limit` pause, a
10 min hold (`SECONDARY_HOLD`) counted from the refusal, and no tick on that bucket reads GitHub
until it ends, whatever `gh api rate_limit` shows. A tick the limit paused doesn't prune worktrees
either, since a prune reads GitHub: one that was due runs on the first tick the pause lets through. When the refusal meets a later launch of the same tick, the sessions
already started stand.
A sweep whose read fails ends the tick `ERROR` too (`reconcile/walking.SweepError`, S-112-13) and leaves
`sweep-failed.json` with the failures in a row; the next tick sweeps again at once after one
failure, but after two in a row the due sweep backs off 30 min (`walk_records.FIRST_WAIT`), then twice
the last wait after each further failure (60 min, 2 h, ...), at most `sweep_hours` (default 6),
measured from the last failed sweep's start (`walk_records.SweepFailed.until`, S-112-14). A backed-off
tick skips only the sweep and walks on the last good one; `--sweep` sweeps through the
back-off, and a sweep that succeeds ends it (S-112-15). A bucket at the tick's reserve or paused ends it
`PAUSED` before any GitHub read (D-124), and so does a host pause a launch preflight wrote for
GitHub's outage, or a session's `network` end wrote, which asks GitHub again at most every 5 min
(`preflight_pause.PROBE_EVERY`, D-167, D-183).

## Claude's own retries and a session's end

Claude Code runs the model's API calls and retries them itself; shipmill neither sets nor
counts those retries. shipmill reads only how a headless session ended, from its stream-json
log, once the session is gone (`SessionLog.end` of `store/session_log.py`, `domain/gate/gate_records.py` `End`), and what follows is by that end:

| End | Read from the log | What follows |
|---|---|---|
| `ok` | the last result has `is_error` false, and no failed tool call reads GitHub's limit or a full disk; a network failure the session retried on its way is no end (D-183) | the hand ends its run |
| `limit` | a usage limit stopped it: Claude's API answered 429, a `rate_limit_event` was rejected, or the credit balance ran out | the credential pauses on every gate on the host (spec 089); it lifts on a `/usage` probe that shows room, else at the `resetsAt` the log carried, else `retry_hours` after it began |
| `auth` | Claude's API answered 401, or the log shows a refused credential | the credential pauses (spec 089); it lifts when the token or key file changes, or, for the host login, when `claude auth status` reports a login |
| `auth`, Claude's 403 | Claude's API answered 403 refusing the account (`api_error_status` 403, or `API Error: 403` or `organization has disabled Claude` in a failed result or on stderr, never a tool's result) | no credential pause: the host pauses on the credential (`host/claude_refused/<credential>.json`, D-183). At most once every 30 min across the host (`preflight_pause.REFUSED_EVERY`) one gate asks `claude auth status`; when it passes, that gate alone probes: a session launched after the latest refusal lifts the pause when it ends ok, however long it ran, and re-arms it for 30 min when the API refuses it again |
| `github_limit` | a failed tool call read GitHub's rate limit or the budget's refusal | the bucket pauses on the host (spec 095, spec 114); it lifts once `gh api rate_limit` shows room in `core` and GraphQL's own `rateLimit` in `graphql` (spec 155: REST's `graphql` can show room while GraphQL refuses), else at the reset it recorded, else 1 h on (`GITHUB_WINDOW`) |
| `disk` | a failed tool call read `No space left on device` | the host pauses (spec 095); it lifts once the checkout's file system has 2 GiB free (`DISK_FLOOR`) |
| `no_github` | every GitHub call the session made failed, none on a rate limit (D-147) | no pause: the tick reads `SESSION_DEAD`, naming the fix (the gate's allowlist, sandbox, or GitHub token) |
| `network` | the last result has `is_error` true, or there is none, and a network failure (`NETWORK` of `domain/grammar.py`) shows in a failed `gh` or `shipmill` call in the log's tail, or a `git` call to a remote (`fetch`, `pull`, `push`, `clone`, `ls-remote`, `remote update`, `submodule update`) on git's own `fatal:`, `error:`, or `ssh:` line (`domain/grammar.GIT_NETWORK`), run with nothing beside it but the shell's builtins and filters of its pipe (`domain/gate/session_command.network_call`) and not run again since with a result that went through, or in Claude Code's own error (`domain/gate/session_end.network_failed`): a failed result whose `api_error` is `connection_failed`, or the text of `CLAUDE_UNREACHED`, which adds `ENOTFOUND` and `Can't reach the API server` (#3719); a test run's, a hook's, a local `git` call's, or any other command's output never counts, chained with a `git` call or not; save a session a `STALLED` tick stopped (D-183) | the host pauses on the gate's bucket (`host/network/<bucket>.json`), read before any GitHub read of a tick; it lifts once GitHub answers the App check's `GET /app` or the host login's repo read, asked at most once every 5 min across the host (`PROBE_EVERY`) |
| `error` | anything else | the item is handed again after 15 min, 1 h, then 4 h, one delay per error end in a row (`domain/gate/gate_records.BACKOFF`), then after `retry_hours` (default 24) |

`limit`, `auth`, `github_limit`, `disk`, and `network` count no attempt: the pause is the wait
(`domain/gate/gate_records.CAUSED`). `error`
and `no_github` are dead ends: after `DEAD_STREAK` (3) of them in a row the gate starts nothing
until `retry_hours` pass.

## Where each rule is built

One function runs gh for shipmill's own code: `shipmill.forge.call`, whose
caller passes it the host's budget folder (spec 155, D-188; spec 166, F-2, F-5). A gh call runs through spec 114's budget exactly once: in process by
`forge.budget.call_ran` on the bucket `SHIPMILL_GH_BUCKET` names, else `host`; spawned once when
gh is the session's gh helper or a tick's shim, whose own call runs the policy; as given, once,
inside another budget call. The rules of `gh_call.py` (`src/shipmill/forge/gh_call.py` since
spec 166 lifted it there, F-6, its patterns in `forge/gh_output.py`, F-9) hand a gh
call run without a runner of its own to `shipmill.forge.call`, and keep their own rules for a
caller's own runner. A
path that retries on its own joins them rather than adding a second mechanism. One path
predates this page and keeps its own: `ops/release_land.py`'s pushes, which are git's, not gh's, and never
land twice (the tag's runs again only once `git ls-remote` shows no tag on origin; the sync's
is rebuilt on a fresh fetch, unless that fetch shows the sync landed; the release commit's runs once).

| Rule | Built in | Covers |
|---|---|---|
| a transient read's one rerun after 5 s; a 4xx and a write never run again by `gh_call.py` | `gh_call.py` `run`, `transient` (S-011-11) | the gate's and the package's GitHub reads |
| `--include` on a single-page `gh api` read, the rate-limit wait up to 60 s, and its one rerun | `gh_call.py` `includes`, `limit_wait` (S-011-21, S-011-22) | the same |
| no second wait after the budget waited | `gh_call.py` `GH_BUDGET_WAITED` (S-011-23) | the same |
| `shipmill gh`'s read runs through `gh_call.py` `run`, its output captured and written once, so a read run again prints once; a write runs once, and one that failed on a transient error says it may have gone through; a `--paginate` or `--watch` read, a read of stdin, and every command run from a terminal keep the terminal's stdio and run once | `forge/gh_run.py` `run_gh`, `read_gh`; `forge/gh_kind.py` `retried`, `unsure` (#2490) | `shipmill gh`, the agents' path |
| `shipmill gh`'s pre-write reads, its writes fed held stdin, its `issue create` whose URL it reads, a component's `--product` read, the gate's `gh api user` and marketplace reads, and the pre-check's `gh api -i` run through `forge.call`, by their kind and into the call ledger; from a terminal `feed_gh` and `tee_gh` run once with its stdio. The App's bucket goes beside the App's token (`SHIPMILL_GH_BUCKET`), a decider's token naming none | `forge/gh_run.py` `capture_gh`, `probe_gh`, `feed_gh`, `tee_gh`, `run_routed`; `forge/writer.py` `as_app`, `as_person`; `commands/gate.py` `run_command`; `forge/precheck.py`; `forge/tick_read.py` `TickReads.env` (S-155-2, S-155-3, spec 166 F-7) | `shipmill gh`, the gate, a tick's and a person's reads |
| a marked write's `call` pair and its read back | `forge/marked.py` `mark`, `Marked.read_back`, `Marked.landed`; `forge/budget.py` `_attempts`, `_read_back`; `domain/marks/codec.py` the `call` kind (S-155-8) | `forge/gh_call.run`'s in-process calls |
| the session's gh helper and a tick's gh shim run gh one run at a time, a read captured with `--include` on a single-page `gh api` call and its last run's output written once, so a read run again prints once; a `--paginate` or `--watch` read, a read of stdin, a command run from a terminal, and a call inside another budget call keep their stdio | `forge/budget.py` `run_by_policy`, `spawn`, `main`, run by `forge/budget.py` `main` (#2670, spec 155) | bare `gh` in a session, a tick's gh shim |
| the kinds, what runs again by kind and failure, the primary reset from headers or GraphQL's probe, the reserve, its wait up to 5 min (a session's 90 s) and exit 75, the secondary limit's waits, one write at a time | `forge/gh_kind.py` `kind`; `forge/budget.py` `call_ran`, `admit`, `_attempts`, `_refused`, `_primary_wait`, `failure_of`, `graphql_probe`, `write_turn` (spec 114, spec 155) | `forge/gh_call.run`, a session's gh helper, a tick's gh shim, the reports |
| one line a call in the call ledger; the record kept by each answer's headers | `forge/call_ledger.py` `CallLedger`; `forge/budget.py` `BudgetRecord.note`, `_line`, `_costed` (spec 155) | the same |
| what the ledger's calls spent, summed by caller, command or bucket | `commands/budget_spend.py` `read` (S-155-13) | `shipmill budget spend` |
| a number's ref created once, the next number tried while its ref is there | `forge/id_refs.py` `IdRefs.create`, `ops/ids.py` `Reserving.take` (spec 177) | `adr add`, `spec new`, `product add`, `review add-rule`, `script ids reserve` |
| a conditional write read back, never run twice | `ops/claim.py` `swap` (spec 102) | `shipmill claim`, the gate's claims |
| a release's tag push run again after 2, 5, then 10 s, each only once origin shows no tag; a sync commit's push run up to 5 times, each from a fresh fetch | `ops/release_land.py` `_push_tag`, `TAG_RETRY_WAITS`, `_sync_main`, `SYNC_ATTEMPTS` | `shipmill land` |
| a publish run GitHub named but answers 404 for (#1467), and PyPI's no answer or any answer but 200 for the release, read again every 15 s until 30 min after the publish wait began, then the release's error | `ops/publish_wait.py` `PublishWait.run`, `PublishWait.index`, `PUBLISH_POLL`, `PUBLISH_TIMEOUT` (D-50) | `shipmill land` |
| a `git fetch` or `git ls-remote` whose stderr reads a transient network failure (an unresolved host, a reset, refused, or timed-out connection, the remote hanging up, a cut-off pack, a 5xx, a stop at its limit) runs once more after 5 s; one that reads refused auth or a missing repository or ref runs once, whatever else git printed; when the rerun fails too, the tick ends `ERROR` naming git's error (D-66 holds: a failed catch-up never fails the tick) | `host/git.py` `Git.run`, `Git.ok`, `GIT_READS`, `GIT_TRANSIENT`, `GIT_REFUSED`, `GIT_PAUSE` (#2491) | every `Git` read: the tick's refresh, the default branch's `ls-remote --symref`, the catch-up's and the prune's fetches, and the package's other git reads; never a push, a write: `Git.push` runs git once, and `ops/release_land.py`'s pushes keep their own rule above |
| git's network commands end after a limit, with every process they started; a push ended so, or by any transient network failure, reads as unsure | `host/git.py` `run_git`, `LIMITS`, `LOW_SPEED`, `GRACE`, `Git.push`, `PUSH_UNSURE` (#3799) | every `Git` command; the watch's `git fetch` and `git ls-remote` (`forge/gh_call.py` `spawn`) and the merge gate's fetch of a commit (`host/merge_base.py`), which end at the limit and don't run again |
| `uvx` when the package index can't be reached: uv retries on its own, 8 times (about a minute of backoff) in the gate's launchd job, whose environment sets `UV_HTTP_RETRIES` (uv's default is 3, about 7 s); when they run out uv fails before shipmill starts, so the tick never runs, writes no `tick.json`, and the job's next interval tries again. A job written before #848 gets the variable once `shipmill launchd` runs again, which writes the whole job anew | `domain/gate/launchd_job.py` `UV_HTTP_RETRIES`, `job` (#848, #2491) | the gate's launchd job; a `uvx` run outside it, by hand or by another scheduler, gets uv's default |
| the tick's switch to the plugin's version: a `uvx shipmill==<plugin version> --version` probe or re-exec that fails (the index unreachable, a version uv won't resolve) is not run again; the tick runs on its own version and records the error under `switched`, and the next tick tries again | `domain/gate/plugin_install.py` `switch` (D-164) | a gate tick's start |
| a launch preflight's `GITHUB_AUTH` from an outage (a 5xx, a timeout, GitHub unreachable) pauses the bucket on the host; every tick reads the pause before any GitHub read, and GitHub is asked again at most every 5 min across the host (`PROBE_EVERY`) until it answers | `store/preflight_pauses.py` `github_held`; `domain/gate/preflight_pause.py` `PROBE_EVERY` (D-167) | every gate on the host |
| a pre-check read GitHub refuses (401) with the tick's cached read token: the token is minted anew at once, and the read runs once more | `forge/precheck.py` `through_tick`; `forge/tick_read.py` `TickReads.refused` (spec 093, #2482) | a gate tick's pre-check |
| a report read's secondary-limit waits of 60, 120, then 240 s | `forge/budget.py` `REPORT_SECONDARY_WAITS` (S-112-10, S-155-14); `script metrics` and `script retro` name the `report` priority | their reads (`forge/graphql_pages.py`, `forge/retro_reads.py`, `forge/finding_reads.py`) |
| how a session's end is read | `domain/gate/session_end.py` `stream_end`, `outside_end`, `github_end`, `refused_by_claude` (spec 089, spec 095, D-147, D-183) | every headless session |
| the credential's pause and how it lifts | `domain/gate/credential_pause.py` `writes`, `holding`; `store/credential_pauses.py` (spec 089) | `limit`, `auth` |
| the host's pause and how it lifts | `domain/gate/host_pause.py` `still_held`; `store/host_pause.py` (spec 095, spec 114) | `github_limit`, `disk` |
| a session end's pause of the host: `network` lifted once GitHub answers, at most every 5 min; Claude's 403 lifted by one probe gate's session, a probe at most every 30 min | `store/preflight_pauses.py` `noted_by_end`, `noted_network`, `noted_refused`, `refused_held`, `probe_passed`; `domain/gate/preflight_pause.py` `REFUSED_EVERY`; `commands/gate.py` `end_step` (D-183) | `network`, `auth` on Claude's 403 |
| a tick a limit refuses ends `PAUSED`; the 10 min hold of a refusal that names no reset | `domain/gate/limit_refusal.py` `limit_refusal`; `reconcile/pausing.py` `refused_by_limit`; `domain/gate/host_pause.py` `SECONDARY_HOLD`; `store/host_pause.py` `noted_refusal` (S-155-12) | a gate tick's GitHub calls |
| a failed sweep's back-off: none after one failure, 30 min after two, doubling up to `sweep_hours` | `domain/gate/walk_records.py` `FIRST_WAIT`, `SweepFailed.until`, `sweep_due`; `commands/gate.py` `SweepError` (S-112-13 to S-112-15) | a gate tick's sweep |
| the error backoff and `DEAD_STREAK` | `domain/gate/gate_records.py` `BACKOFF`, `Hand.backed_off`, `CAUSED`; `domain/gate/session_state.py` `DEAD_STREAK` (spec 089) | `error`, `no_github` |

**Gaps.** A path found not to follow this page is its own issue, listed here until it is fixed:

- gh itself has no limit unless its caller passes a `timeout`, nor has the git that
  `gh repo clone` starts for `script fleet` (#3822)
- a marked write the session's gh helper or a tick's shim runs (`python -m
  shipmill.forge.budget run`) carries no `call` pair, so it runs as a once write, and so do
  `shipmill gh`'s own reads and its writes not fed held stdin (`forge.gh_run.run_gh`, `_spawn`,
  `forge.budget.run_relayed`), admitted on the bucket and run outside `forge.call`; each other
  module that spawns gh itself moves to `forge.call` with its command (spec 166, F-8: 4.1 to
  4.5, #3254), and `tests/test_s166_forge_spawns.py` lists each until then
