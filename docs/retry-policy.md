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
| transient network | a timeout, `deadline exceeded`, a reset or refused connection, a cut-off response (`unexpected EOF`) |
| 5xx | GitHub answered `HTTP 5xx` |
| rate limit | GitHub answered 403 or 429 with its rate-limit headers, or `API rate limit exceeded`, or `secondary rate limit`; or shipmill's own budget holds the call at its reserve (spec 114) |
| refused auth | 401, or a 403 without the rate-limit headers; for Claude, a refused credential, or its API's 403 refusing the account |
| client 4xx | any other `HTTP 4xx`: not found, a bad query, a ref that already exists (422) |
| disk | `No space left on device` |

**Operation kinds**

- **read**: changes nothing on GitHub. `gh ... list` and `gh ... view`, `gh api` with GET (its
  default without a field), a GraphQL query, `git fetch`, `git ls-remote`
- **conditional write**: lands only if the state it read still holds, so its outcome can be
  read back. A claim's compare-and-swap (spec 102): `create_ref` that GitHub refuses with 422
  when the ref exists, and `updateRefs` from the tip it read; a `git push` without force: a
  new tag, which origin refuses once the tag exists, or a branch, which only fast-forwards
- **plain write**: anything else that changes GitHub: a comment, a label, a pull request, a
  merge, a release

A write runs again only after a failure that proves it did not land: GitHub's secondary-limit
refusal of a one-request write, or a read of the ref that shows it unchanged. After any other
failure it may have landed, and it never runs again.

**What each pair does**

| Class | Kind | Retries and waits | Longest wait | When they run out |
|---|---|---|---|---|
| transient network, 5xx | read | 1 rerun after 5 s (`GH_PAUSE`; a git read, `GIT_PAUSE`) | 5 s | the command's stderr ends `transient GitHub API error: rerun` (`GH_RERUN`); a git read's error reads `git <args> failed, run again after 5 s: <git's error>` |
| transient network, 5xx | conditional write | a claim's write: none. A release's push (`land.py`): the tag's push runs again after 2, 5, then 10 s (`_TAG_RETRY_WAITS`), each time only once `git ls-remote` shows no tag on origin; the sync commit's push to the default branch runs up to 5 times (`_SYNC_ATTEMPTS`), each rebuilt on a fresh fetch, until the branch's rules refuse it; a sync that landed is not pushed again, since its section on the fetched branch stops the rebuild (`Changelog.release`) | 10 s for a tag | a failed move (`updateRefs`) reads the ref back: its new commit there is written, another writer's is taken, the old tip is the command's error naming the ref (`claims._move`); a failed `create_ref` is the command's error; a tag found on origin at the release commit counts as pushed, one at another commit is the release's error, and so is a fourth failed tag push or a fifth failed sync push |
| transient network, 5xx | plain write | none: never run twice | 0 | the command's error is gh's; under `shipmill gh`, the session's gh helper, and a tick's gh shim it ends with a line saying the write was not run again and may have gone through, naming the reads to check it with first (`app_gh.WRITE_UNSURE`) |
| rate limit (GitHub's headers) | read | a single-page `gh api` read waits as `Retry-After` says, or until `X-RateLimit-Reset` once `X-RateLimit-Remaining` is 0, and runs once more; a GraphQL query, a `--paginate` read, or a list or view gets no wait here | 60 s (`GH_LIMIT_WAIT`) | a longer wait or a second refusal ends stderr with `rate limited: resets in <n> s` (`GH_LIMITED`) |
| rate limit (secondary) | read | under the budget, runs again after 60 s, then 120 s (`github_budget.SECONDARY_WAITS`), 180 s in all; a `metrics.py` or `retro.py` read runs again after 60, 120, then 240 s (`metrics.SECONDARY_WAITS`, S-112-10), 420 s in all | 240 s | gh's error; under the budget, the bucket's ledger is read again |
| rate limit (secondary) | conditional or plain write | a write of one request (`gh api` without `--paginate`) runs again after 60 s, then 120 s, since the refusal proves GitHub did not perform it; any other write runs once, since it may be several requests and some may have gone through | 180 s in all | gh's error; the bucket's ledger is read again |
| rate limit (budget reserve) | every kind | a reset at most 5 min away (`WAIT_MAX`) is waited out, plus 0 to 5 s for a write (`WRITE_SPREAD`) or 5 to 15 s for a read (`READ_SPREAD`), then the ledger is read again | 5 min and the spread | exit 75 (`REFUSED_EXIT`) with `GitHub's <resource> budget of <bucket> is at its <priority> reserve until <time>`; gh never runs |
| refused auth | every kind | none, save a tick's pre-check read refused (401) with its cached read token, which runs once more on a token minted anew (#2482) | 0 | the command's error; a session's end maps to `auth` (below) |
| client 4xx | every kind | none, save `shipmill land`'s read of a publish run GitHub just named, whose 404 is read again every 15 s up to its 30 min deadline (below) | 0; 15 s for that read | the command's error; a claim's 422 reads as taken |
| disk | every kind | none | 0 | the command's error; a session's end maps to `disk` (below) |

A call that read its stdin (`--body-file -`, `--input -`, a field's `@-`) never runs again,
since its input went to the first attempt (`github_budget.reads_stdin`). Writes on one bucket
run one at a time, at least 1 s apart (`WRITE_GAP`); a write waits up to 5 min for its turn
(`TURN_WAIT`), then runs without it. A rate-limited read the budget already waited on gets no
second wait from `gh_call.py` (S-011-23).

**What a tick does when its retries run out.** A failure a tick can't get past ends it `ERROR`
(`tick.json`'s action), naming the failure; the next tick starts over, save for a failed sweep.
A sweep whose read fails ends the tick `ERROR` too (`gate.SweepError`, S-112-13) and leaves
`sweep-failed.json` with the failures in a row; the next tick sweeps again at once after one
failure, but after two in a row the due sweep backs off 30 min (`walk.FIRST_WAIT`), then twice
the last wait after each further failure (60 min, 2 h, ...), at most `sweep_hours` (default 6),
measured from the last failed sweep's start (`walk.SweepFailed.until`, S-112-14). A backed-off
tick skips only the sweep and walks on the last good one; `--sweep` sweeps through the
back-off, and a sweep that succeeds ends it (S-112-15). A bucket at the tick's reserve or paused ends it
`PAUSED` before any GitHub read (D-124), and so does a host pause a launch preflight wrote for
GitHub's outage, or a session's `network` end wrote, which asks GitHub again at most every 5 min
(`host_pause.PROBE_EVERY`, D-167, D-183).

## Claude's own retries and a session's end

Claude Code runs the model's API calls and retries them itself; shipmill neither sets nor
counts those retries. shipmill reads only how a headless session ended, from its stream-json
log, once the session is gone (`gate.session_end`, `walk.End`), and what follows is by that end:

| End | Read from the log | What follows |
|---|---|---|
| `ok` | the last result has `is_error` false, and no failed tool call reads GitHub's limit or a full disk; a network failure the session retried on its way is no end (D-183) | the hand ends its run |
| `limit` | a usage limit stopped it: Claude's API answered 429, a `rate_limit_event` was rejected, or the credit balance ran out | the credential pauses on every gate on the host (spec 089); it lifts on a `/usage` probe that shows room, else at the `resetsAt` the log carried, else `retry_hours` after it began |
| `auth` | Claude's API answered 401, or the log shows a refused credential | the credential pauses (spec 089); it lifts when the token or key file changes, or, for the host login, when `claude auth status` reports a login |
| `auth`, Claude's 403 | Claude's API answered 403 refusing the account (`api_error_status` 403, or `API Error: 403` or `organization has disabled Claude` in a failed result or on stderr, never a tool's result) | no credential pause: the host pauses on the credential (`host/claude_refused/<credential>.json`, D-183). At most once every 30 min across the host (`host_pause.REFUSED_EVERY`) one gate asks `claude auth status`; when it passes, that gate alone probes: a session launched after the latest refusal lifts the pause when it ends ok, however long it ran, and re-arms it for 30 min when the API refuses it again |
| `github_limit` | a failed tool call read GitHub's rate limit or the budget's refusal | the bucket pauses on the host (spec 095, spec 114); it lifts once `gh api rate_limit` shows room in `core` and `graphql`, else at the reset it recorded, else 1 h on (`GITHUB_WINDOW`) |
| `disk` | a failed tool call read `No space left on device` | the host pauses (spec 095); it lifts once the checkout's file system has 2 GiB free (`DISK_FLOOR`) |
| `no_github` | every GitHub call the session made failed, none on a rate limit (D-147) | no pause: the tick reads `SESSION_DEAD`, naming the fix (the gate's allowlist, sandbox, or GitHub token) |
| `network` | the last result has `is_error` true, or there is none, and a network failure (`gate.NETWORK`) shows in a failed `gh` or `shipmill` call in the log's tail, or a `git` call to a remote (`fetch`, `pull`, `push`, `clone`, `ls-remote`, `remote update`, `submodule update`) on git's own `fatal:`, `error:`, or `ssh:` line (`gate.GIT_NETWORK`), run with nothing beside it but the shell's builtins and filters of its pipe (`gate.network_call`) and not run again since with a result that went through, or in Claude Code's own error (`gate.network_failed`); a test run's, a hook's, a local `git` call's, or any other command's output never counts, chained with a `git` call or not; save a session a `STALLED` tick stopped (D-183) | the host pauses on the gate's bucket (`host/network/<bucket>.json`), read before any GitHub read of a tick; it lifts once GitHub answers the App check's `GET /app` or the host login's repo read, asked at most once every 5 min across the host (`PROBE_EVERY`) |
| `error` | anything else | the item is handed again after 15 min, 1 h, then 4 h, one delay per error end in a row (`walk.BACKOFF`), then after `retry_hours` (default 24) |

`limit`, `auth`, `github_limit`, `disk`, and `network` count no attempt: the pause is the wait
(`walk.CAUSED`). `error`
and `no_github` are dead ends: after `DEAD_STREAK` (3) of them in a row the gate starts nothing
until `retry_hours` pass.

## Where each rule is built

One implementation runs gh for shipmill's own code: `gh_call.py`
(`src/shipmill/scripts/gh_call.py` since spec 148 moved it there, S-148-4; the package reaches it
through `shipmill.gh_call`, and `skills/github-ship-watch/scripts/gh_call.py`, which every skill
script loads, is the guard and a shim that hands them that module), under the budget's entry
point, `shipmill.github_budget.call`. A path that
retries on its own joins them rather than adding a second mechanism. Two paths predate this
page and keep their own: `land.py`'s pushes, which are git's, not gh's, and never land twice
(the tag's runs again only once `git ls-remote` shows no tag on origin; the sync's is rebuilt
on a fresh fetch, and a sync that landed leaves a CHANGELOG section that stops the rebuild
with the release's error); and `metrics.py`'s secondary-limit waits
for the reports' reads (S-112-10), which are reads and so safe to run again.

| Rule | Built in | Covers |
|---|---|---|
| a transient read's one rerun after 5 s; a 4xx and a write never run again by `gh_call.py` | `gh_call.py` `run`, `transient` (S-011-11) | the gate's and the package's GitHub reads, every skill script |
| `--include` on a single-page `gh api` read, the rate-limit wait up to 60 s, and its one rerun | `gh_call.py` `includes`, `limit_wait` (S-011-21, S-011-22) | the same |
| no second wait after the budget waited | `gh_call.py` `GH_BUDGET_WAITED` (S-011-23) | the same |
| `shipmill gh`'s read runs through `gh_call.py` `run`, its output captured and written once, so a read run again prints once; a write runs once, and one that failed on a transient error says it may have gone through; a `--paginate` or `--watch` read, a read of stdin, and every command run from a terminal keep the terminal's stdio and run once | `app_gh.py` `run_gh`, `retried`, `read_gh`, `unsure`, `feed_gh` (#2490) | `shipmill gh`, the agents' path |
| the session's gh helper and a tick's gh shim run a read through `gh_call.py` `run` without `--include`, its output captured and written once, so a read run again prints once and the budget's secondary-limit waits stay its only rate-limit waits; a write runs once, and one that failed on a transient error says it may have gone through; a `--paginate` or `--watch` read, a read of stdin, a command run from a terminal, and a call inside another budget call run once | `github_budget.py` `run_by_policy`, `main` (#2670) | bare `gh` in a session, a tick's gh shim |
| the reserve, its wait up to 5 min and exit 75, the secondary limit's 60 s and 120 s, one write at a time | `github_budget.py` `admit`, `_attempts`, `write_turn` (spec 114) | a session's gh helper, `shipmill gh`, a tick's gh shim, the reports |
| a conditional write read back, never run twice | `claims.py` `take`, `_move` (spec 102) | `shipmill claim`, the gate's claims |
| a release's tag push run again after 2, 5, then 10 s, each only once origin shows no tag; a sync commit's push run up to 5 times, each from a fresh fetch | `land.py` `_push_tag`, `_TAG_RETRY_WAITS`, `_sync_main`, `_SYNC_ATTEMPTS` | `shipmill land` |
| a publish run GitHub named but answers 404 for (#1467), and PyPI's no answer or any answer but 200 for the release, read again every 15 s until 30 min after the publish wait began, then the release's error | `land.py` `_await_run`, `_await_pypi`, `PUBLISH_POLL`, `PUBLISH_TIMEOUT` (D-50) | `shipmill land` |
| a `git fetch` or `git ls-remote` whose stderr reads a transient network failure (an unresolved host, a reset, refused, or timed-out connection, the remote hanging up, a cut-off pack, a 5xx) runs once more after 5 s; one that reads refused auth or a missing repository or ref runs once, whatever else git printed; when the rerun fails too, the tick ends `ERROR` naming git's error (D-66 holds: a failed catch-up never fails the tick) | `gitrepo.py` `Git.run`, `Git.ok`, `GIT_READS`, `GIT_TRANSIENT`, `GIT_REFUSED`, `GIT_PAUSE` (#2491) | every `Git` read: the tick's refresh, the default branch's `ls-remote --symref`, the catch-up's and the prune's fetches, and the package's other git reads; never a push, a write: `Git.push` runs git once, and `land.py`'s pushes keep their own rule above |
| `uvx` when the package index can't be reached: uv retries on its own, 8 times (about a minute of backoff) in the gate's launchd job, whose environment sets `UV_HTTP_RETRIES` (uv's default is 3, about 7 s); when they run out uv fails before shipmill starts, so the tick never runs, writes no `tick.json`, and the job's next interval tries again. A job written before #848 gets the variable once `shipmill launchd` runs again, which writes the whole job anew | `launchd.py` `UV_HTTP_RETRIES`, `build` (#848, #2491) | the gate's launchd job; a `uvx` run outside it, by hand or by another scheduler, gets uv's default |
| the tick's switch to the plugin's version: a `uvx shipmill==<plugin version> --version` probe or re-exec that fails (the index unreachable, a version uv won't resolve) is not run again; the tick runs on its own version and records the error under `switched`, and the next tick tries again | `plugin.py` `switch` (D-164) | a gate tick's start |
| a launch preflight's `GITHUB_AUTH` from an outage (a 5xx, a timeout, GitHub unreachable) pauses the bucket on the host; every tick reads the pause before any GitHub read, and GitHub is asked again at most every 5 min across the host (`PROBE_EVERY`) until it answers | `host_pause.py` `github_held`, `PROBE_EVERY` (D-167) | every gate on the host |
| a pre-check read GitHub refuses (401) with the tick's cached read token: the token is minted anew at once, and the read runs once more | `gate.py` `gh_precheck`; `tick_read.py` `TickReads.refused` (spec 093, #2482) | a gate tick's pre-check |
| a report read's secondary-limit waits of 60, 120, then 240 s | `metrics.py` `patient`, `SECONDARY_WAITS` (S-112-10, S-011-23) | `metrics.py` and `retro.py` reads (`retro.gh_output`, `retro`'s GraphQL runner) |
| how a session's end is read | `gate.py` `session_end`, `outside_end`, `github_end`, `refused_by_claude` (spec 089, spec 095, D-147, D-183) | every headless session |
| the credential's pause and how it lifts | `claude_pause.py` (spec 089) | `limit`, `auth` |
| the host's pause and how it lifts | `host_pause.py` (spec 095, spec 114) | `github_limit`, `disk` |
| a session end's pause of the host: `network` lifted once GitHub answers, at most every 5 min; Claude's 403 lifted by one probe gate's session, a probe at most every 30 min | `host_pause.py` `noted_network`, `noted_refused`, `refused_held`, `probe_passed`, `REFUSED_EVERY`; `gate.py` `noted_by_end`, `end_step` (D-183) | `network`, `auth` on Claude's 403 |
| a failed sweep's back-off: none after one failure, 30 min after two, doubling up to `sweep_hours` | `walk.py` `FIRST_WAIT`, `SweepFailed.until`, `sweep_due`; `gate.py` `SweepError` (S-112-13 to S-112-15) | a gate tick's sweep |
| the error backoff and `DEAD_STREAK` | `walk.py` `BACKOFF`, `Hand.backed_off`, `CAUSED`; `gate.py` `DEAD_STREAK` (spec 089) | `error`, `no_github` |

**Gaps.** None known: every path above follows the rules on this page. A path found not to is
its own issue, listed here until it is fixed.
