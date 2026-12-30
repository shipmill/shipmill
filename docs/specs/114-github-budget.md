# S-114: One budget per GitHub limit on a host

status: built
serves: G-1

## Problem

Several gates on one host share GitHub's rate limits, and shipmill had no single place that
knew how much of each limit was left (shipmill/shipmill#2014). Spec 095's host pause was the
only shared guard, and on 2026-12-02 it lifted four minutes after a session ended on `API rate
limit already exceeded for installation ID …`, while that installation's limit still held:

- Its probe, `gh api rate_limit`, ran as the host's gh login, while sessions and tick reads go
  as the App's installation (spec 004, spec 093). The pause lifted on the wrong budget's room
- It held launches only: a tick still ran its state reads during a pause, spending the
  exhausted budget and failing
- One record per host fits neither side: a host serves several App installations (one per
  owner) and a host login, each with its own `core` and `graphql` budgets

## Behaviour

This amends spec 095's `github_limit` pause, in `src/shipmill/github_budget.py`,
`src/shipmill/host_pause.py`, `src/shipmill/gate.py`, `src/shipmill/tick_read.py`,
`src/shipmill/app.py`, `src/shipmill/cli.py`, `skills/github-ship-watch/scripts/watch_state.py`,
`src/shipmill/sandbox.py` and `skills/github-ship-watch/scripts/retro.py`.

**A bucket per budget.** A bucket is whose budget a GitHub call spends: `app-<app id>-<owner>`
for an App's installation on an owner (the owner in lower case), or `host` for the host's gh
login. A gate's bucket is its App's on its repo's owner with `[agents] app_id`, else `host`.

**The ledger.** Each bucket has one record under the host's state folder,
`$XDG_STATE_HOME/shipmill/host/github/<bucket>.json` (`~/.local/state` when `XDG_STATE_HOME`
is unset or empty), holding for `core` and `graphql` each its `remaining`, `limit`, `reset`, and
`read_at`, when it was read. It is filled by `gh api rate_limit` made with the bucket's own
token, which spends no request of the budget: before a call when the record is missing or was
read more than 60 seconds ago (`STALE`), and after a call that failed. gh shows a response's
`X-RateLimit-*` headers to none of its commands but `gh api --include`, so the probe is how the
ledger stays current at no cost to the budget. A record is written to a temporary file of its
own and moved into place, so concurrent writers never leave half a file; a record shipmill
doesn't write is refused.

**One entry point.** Every gh call shipmill makes or hands out runs through
`python -m shipmill.github_budget run --bucket <bucket> --priority <priority> -- <gh> <args>`,
or the same function in process:

- the session's gh helper in `bin/` (spec 004) runs the real gh through it, on the App's bucket
  of the session's repo, `--priority session`
- `shipmill gh` runs its gh through it, on the App's bucket of the repo it writes as the App, the
  `host` bucket as the host's login, with the session priority for a read; it admits by the
  ledger as it stands, runs no probe, and takes no write turn of its own, since in a session its
  gh is the gh helper, which does both, and the gates' ticks keep the ledger read
- a tick's reads (spec 093) run with a `gh` shim first on `PATH`, written in the gate's state
  folder, that runs the real gh through it on the bucket the tick reads as, `--priority tick`;
  so do the state scripts the tick runs, whose `gh` the shim answers
- `retro.py` sets `SHIPMILL_GH_PRIORITY=report` in the environment of its gh and of the
  `metrics.py` it runs, whose gh inherits it (spec 066 keeps `metrics.py` from reading its own
  environment); the variable lowers a call's priority to `report` and never raises one

This also amends spec 087's write scope (S-087-5): a sandboxed session may write the ledger's
folder, which its gh helper writes:
`sandbox.filesystem.allowWrite` adds `host/github`, and nothing else of the host's state.

A call through it sets `SHIPMILL_GH_BUDGET` to its bucket in gh's environment, and a call that
finds it set runs gh as given, so a nested call never waits on its own lock. `shipmill gh` in a
session is admitted twice, by itself and by the helper its gh is, and holds no lock while the
helper takes the write turn. Where a budget call runs behind it, the helper's or `forge.call`'s, its
own admission only refuses, and leaves a reset within the bound for that call to wait out (#3842).

A ledger file that can't be read or written (a full disk, an unwritable folder) costs one stderr
line and holds no call back: gh still runs, a write without its turn. A write waits at most 5
minutes for its bucket's turn (`TURN_WAIT`) and then runs without it, saying so, so a hung write
stalls no other. A write inside a `shipmill gh` call waits for its turn only within that call's 90
seconds (spec 155, The bound); when the turn doesn't come by then the write isn't sent, and the call
exits 75 saying so (#3842). A call whose gh reads its stdin (`-`, `@-`) isn't run again after the
secondary limit, since its input went to the first attempt. A dry run of the gate writes no
ledger record.

**Priorities with a reserve.** A call that writes (by `shipmill gh`'s read list, spec 037) has
priority `write`; a read has the priority it was given. Before a call, the bucket's record for
the resources it spends (`graphql` for `gh api graphql`, `core` for another `gh api` endpoint,
both for any other command) is read, and the call is refused while a resource's `remaining` is
at or below its priority's reserve of its `limit` and its `reset` is still ahead: `write` 0,
`session` 5%, `tick` 10%, `report` 20% (`RESERVES`). A share of each bucket so stays for
writes, and a session's finished work can still be posted when ticks and reports have stopped.

**Waiting out a limit.** A refused call whose reset is at most 5 minutes away (`WAIT_MAX`) waits
for it inside the call, then reads the bucket again and goes on; a write wakes 0 to 5 seconds
after the reset and a read 5 to 15 seconds after it, at random, so the host's gates don't wake
at once and writes waiting go first. A refused call whose reset is further away doesn't run gh:
it exits 75, its stderr line `shipmill: GitHub's <resource> budget of <bucket> is at its
<priority> reserve until <reset>`; the ledger already holds that reset. A read, or a write of one request (`gh api` without
`--paginate`), whose gh fails on GitHub's secondary limit (`secondary rate limit` on its stderr)
waits 60 seconds, then 120, and runs again; the third refusal is gh's exit. Any other write runs
once: gh may have made several requests (`issue close --comment`, `pr merge --delete-branch`),
and running it again would repeat those that went through. A call that failed on GitHub's primary limit reads
the bucket again, so the ledger records its reset.

**Writes one at a time.** A write holds an exclusive `flock` on its bucket's
`host/github/<bucket>.lock` while gh runs, and starts at least one second after the bucket's last
write, which the lock file records: GitHub's guidance for the secondary limit. The lock is the
open file's, so a killed holder frees it at once.

**The pause follows the ledger.** Spec 095's `github_limit` pause becomes per bucket:
`host/github_limit/<bucket>.json`, spec 095's record with `bucket` added, written on a session's
`github_limit` end for the bucket the gate's sessions spend, its `resets_at` read with that
bucket's own token. The pause lifts on the first tick `gh api rate_limit`, read with the bucket's
own token, shows room in `core` and `graphql`; when the bucket can't be read that way (no
token for it, or the probe fails), at its `resets_at`, or an hour after the end without one.
A pause of one bucket holds no gate of another. `host/github_limit.json`, spec 095's one record
for the host, is no longer read or written.

**A paused bucket reads nothing.** Before a tick's first GitHub read (spec 103's pre-check, the
hold), the gate reads its bucket: while its `github_limit` pause holds, or its ledger shows a
resource at or below the `tick` reserve with its reset ahead, the tick makes no GitHub read,
reads `PAUSED: github_limit: ...` naming the bucket and when it lifts, starts no session, and
counts no attempt, as S-095-4 says. A `disk` pause keeps spec 095's place in the tick.

**The watch names the bucket.** `watch_state.py`'s `GATE_PAUSED github_limit` row, and so
`shipmill status`, is one row per bucket whose pause holds, its detail naming the bucket.

## Acceptance criteria

- S-114-1: A bucket is `app-<app id>-<owner>` (the owner in lower case) or `host`; a gate's bucket is its App's on its repo's owner with `[agents] app_id`, else `host`; any other name is refused
- S-114-2: The ledger keeps one record per bucket at `host/github/<bucket>.json` with `remaining`, `limit`, `reset`, and `read_at` for `core` and `graphql`, filled from `gh api rate_limit` with the call's own environment when the record is missing or older than 60 seconds, and after a failed call; a malformed record is refused
- S-114-3: The session's gh helper, `shipmill gh`, and a tick's reads (through a `gh` shim first on the reads' `PATH`) run gh through the budget on their bucket, with priorities `session`, `session`, and `tick` for a read and `write` for a write; `SHIPMILL_GH_PRIORITY=report` lowers a read to `report` and never raises one, and a call that finds `SHIPMILL_GH_BUDGET` set runs gh as given
- S-114-4: A call is refused while a resource it spends is at or below its priority's reserve (`write` 0, `session` 5%, `tick` 10%, `report` 20% of its limit) with its reset ahead: with the reserve reached, a tick read is refused and a write still goes through
- S-114-5: A refused call whose reset is at most 5 minutes away waits until after it (a write 0 to 5 seconds, a read 5 to 15 seconds), reads the bucket again, and runs; one whose reset is further away exits 75 without running gh, naming the resource, bucket, priority, and reset
- S-114-6: A read, or a write of one request (`gh api` without `--paginate`), whose gh fails on GitHub's secondary limit runs again after 60 and then 120 seconds, and any other write runs once, since running it again would repeat its requests that went through; one that fails on the primary limit records the bucket's reset in the ledger
- S-114-7: A write holds an exclusive flock on its bucket's lock file while gh runs and starts at least one second after the bucket's last write: two writes on one bucket at once run one after the other
- S-114-8: A `github_limit` end writes `host/github_limit/<bucket>.json` for the gate's bucket with `resets_at` read with that bucket's own token; the pause lifts when that bucket's probe shows room, else by the clock, and holds no gate of another bucket: a session that ends on an installation's limit while the host login has room keeps that installation's gates paused until the installation's reset
- S-114-9: While the gate's bucket has a holding `github_limit` pause or its ledger shows a resource at or below the `tick` reserve with its reset ahead, a tick makes no GitHub read, reads `PAUSED` naming the bucket, and starts no session
  - Its one exception (D-238): such a tick, and one that reads GitHub's outage, still renews its working sessions' claims when due (S-102-9), their read and write at the `write` priority's reserve (through a shim at `write` priority on the tick's bucket and read token); a renewal GitHub refuses leaves the claim to lapse, and the tick still reads `PAUSED`
- S-114-10: `watch_state.py` prints one `GATE_PAUSED github_limit` row per bucket whose pause holds, naming the bucket, and none for a lifted one

## Out of scope

- A proxy process every call goes through: on one host, files and `flock` are enough, and a
  proxy would be one more thing that can stop every gate
- Reading `X-RateLimit-*` from each response's headers: gh shows them to no command but
  `gh api --include`, so the ledger is read with the free probe instead
- GitHub calls shipmill makes without gh (the App's token mint over HTTP), which spend the App's
  own budget, not an installation's
- Recording what each tick spends (#1848, #1882) and spending less (#1847, #1519)

## Decisions relied on

- D-112
- D-124

## Issues

- shipmill/shipmill#2014: S-114-1, S-114-2, S-114-3, S-114-4, S-114-5, S-114-6, S-114-7, S-114-8, S-114-9, S-114-10

## Verification

Checked on the build's pull request beside the tests `specs.py coverage --spec 114` lists, in
`tests/test_github_budget.py`, with a fake gh that answers `api rate_limit` from a file and
records each call.

- S-114-1: bucket names, a gate's bucket, and malformed names refused
- S-114-2: a record read from `gh api rate_limit` and saved, read again when missing, stale, or after a failed call, and a malformed record refused
- S-114-3: priorities by write and read and as `SHIPMILL_GH_PRIORITY` lowers them, a nested call run as given, the shim run end to end through `python -m shipmill.github_budget` with a fake gh, the tick's reads' `PATH`, and `shipmill gh`'s gh held at an empty bucket
- S-114-4: each priority stopping at its reserve, a tick read refused and a write going through at the tick's reserve, and a passed reset holding nothing
- S-114-5: a reset 4 minutes away waited out (a read later than a write), and one 6 minutes away exiting 75 with its line
- S-114-6: a secondary-limit refusal run again after 60 and 120 seconds, and a primary one's reset recorded
- S-114-7: two writes from two threads on one bucket running one after the other, a second apart, and reads taking no write turn
- S-114-8: an installation's pause holding while the host login has room, lifting on its own probe, a bucket that can't be read lifting by the clock, and a record naming its bucket
- S-114-9: a gate at the tick's reserve, and one with a holding pause, making no pre-check read, no hold read, no walk, and no prune (`tests/test_3792_paused_tick.py`); its one exception (D-238), the renewal of its working sessions' claims with every read at the `write` reserve, in `tests/test_s114_9_paused_renewal.py` and `tests/test_3792_paused_tick.py`
- S-114-10: one watch row per bucket whose pause holds, naming it, and a record whose bucket isn't its file's refused
