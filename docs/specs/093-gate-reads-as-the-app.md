# S-093: A gate's ticks read GitHub as the App, not on the maintainer's budget

status: built
serves: G-1

## Problem

A gate's own reads spend the maintainer's GitHub budget. The tick's hold check, its change
check, and its walk (`src/shipmill/gate.py`'s `WatchState`, `run_command`, and `run_state`)
run `gh` in the gate's own environment, so they read as the user the gate runs as; only the
sessions the gate starts get the App's token (`session_env`). Spec 004 chose this when the
gate's reads were few ("Only sessions change identity", S-004-12). Every gate on a host now
draws on one personal budget of 5,000 GraphQL points an hour, shared with the maintainer's own
`gh`, every interactive session, and any fleet report:

- On one host with 24 gates the ticks spent about 430 points an hour (2026-11-22)
- On 2026-11-24 a fleet overview left 136 points, and the next reader failed on "API rate
  limit already exceeded"; a gate tick in that window fails the same way, so a maintainer who
  exhausts their budget stalls every gate on the host

An App's installation token draws on the installation's own limit, which GitHub counts apart
from the user's. The App already mints read-only tokens (spec 065, D-84) and narrowed tokens
(D-90); the tick just doesn't use one (shipmill/shipmill#1516, accepted as an opportunity on
2026-11-25).

## Behaviour

With `[agents] app_id` set, every GitHub read a gate tick makes through `gh` runs with an App
installation token that can only read, the tick's read token, instead of the maintainer's
login. Without an App, or when the token can't be minted, the tick reads as today and says so.
What the tick decides, writes, and exits with is unchanged; only whose budget its reads draw
on changes.

### The reads that move

Each of these runs with `GH_TOKEN` set to the tick's read token in the environment of that
one command or subprocess, never in the gate's own process environment:

- The hold check (`Hold.read`, the open `shipmill-hold` issue)
- The change check (`WatchState.changes`: `walk.py`'s `check` GraphQL query, the per-workflow
  runs reads of D-58, and the land window's last held merge of spec 056)
- The issue subjects' `updatedAt` (`WatchState.issues`, spec 061) and the waits-on markers
  (`WatchState.waited`, spec 089)
- Each tier and the sweep (`watch_state.py --tier N` and `--sweep`), with every script those
  run in turn (`triage_state.py` and the rest), which inherit the subprocess's environment

The token is minted for each tick at the tick's first GitHub read, never read from its cache
(#1980), from
`[agents] app_id` and the key `shipmill gate` already uses (`--app-key`, else
`~/.config/shipmill/app-<app_id>.pem`).

### The reads that stay

- `gh api user` (`host_login`): an installation token can't read `/user`, and the login it
  reads is the maintainer's by definition (spec 005, spec 036)
- The GitHub preflight (spec 048's `reached`), the upgrade proposal (spec 047), and the
  permission notice (spec 060, D-86): each already reads or writes with its own token, as now
- Sessions: their `gh` and git helpers (spec 004) and their tokens are unchanged; the tick's
  read token never reaches a session

### The tick's read token

`src/shipmill/app.py` gains a table, `TICK_READ_PERMISSIONS`: `actions`, `checks`,
`contents`, `discussions`, `issues`, `pull_requests`, `statuses`, and `metadata`, each at
`read`, plus `deployments: read` where the installation grants it (D-77). Every entry is a
permission of the session's table at no more than its access (D-90's rule for a narrowed
token), so the App needs no new permission.

The token covers the gate's repo. In a repo whose `.github/shipmill.toml` has a `[product]`
table, it also covers the repos the watch reads there under the gate's repo's owner: in a
component, its `[product] home` and the repos the home's `[product] repos` lists, as D-84 names
them; in a home repo, its own `[product] repos`. A product that lists a repo of another owner
makes the tick read as the host (see Falling back). GitHub's answer must cover exactly the
asked repos and grant nothing beyond the table, as S-065-4 checks the read token; anything else
refuses the token.

It is cached in the gate's state directory as `app-token-tick.json` (mode `0600`), apart from
the session's `app-token.json`, the coordinator's, the component's read token, and every
narrowed token's file. A tick reuses it while the same App minted it, it covers the same repos,
and it has at least 30 minutes left, else mints a new one, valid an hour (amended in #2482):
a tick can run 20 minutes or more, and a cached token reused with 10 minutes left expired under
it, failing the tick with `Bad credentials` (#1980), while a token minted on every tick cost
most of a quiet tick's time, and its pre-check's `If-None-Match` reads never answered 304,
since GitHub's ETag varies by the token. A pre-check read GitHub refuses (401) makes the tick
mint a new token once and read again with it, and the rest of the tick reads with the new one,
so a revoked cached token fails no tick until its margin. A person's read command (spec 112)
reuses it while the same App minted it, it covers the same repos, and it has at least 10
minutes left (spec 004's rule). It is never written to the session's
helpers, a session's environment or `--settings`, a git credential, a process's arguments,
stdout, a log, or `tick.json`. A dry run reuses or mints the token as a tick does and writes no
cache file, as a dry run writes no bot ids (#1034).

### Falling back

The tick reads as the host, with the gate's environment as today, when:

- `[agents] app_id` is unset (including `[agents] identity = "host"` or `"none"`, spec 082)
- The product lists a repo of another owner than the gate's repo
- Minting the token fails with a shipmill error (the key missing or readable by others, the App
  not installed on a covered repo, a permission the installation hasn't granted, GitHub
  unreachable, an answer that refuses the token)

A failed mint never fails the tick and never changes its decision: reads write nothing, so
D-14's reason against a fallback (an agent's text reading as the maintainer's) doesn't apply to
them. A read that fails once the token is in use (a rate limit, a network error) fails the tick
as a host read's failure does today, ending it `ERROR` (spec 048); the tick doesn't retry it as
the host.

### What the tick records

`tick.json` (spec 048, `TickRecord`) and `shipmill gate --json` gain `reads_as`:

- `{"identity": "app", "why": null}` when the tick's reads went as the App
- `{"identity": "host", "why": "<reason>"}` when they went as the host: `no [agents] app_id`,
  `the product lists <owner/name> of another owner`, or the mint's error's first line
- `null` when the tick read nothing from GitHub (a `CLAUDE_AUTH` refusal before the hold check)

An `ERROR` tick records the `reads_as` of the reads it made before it failed, so a rate-limit
failure tells the App's limit from the maintainer's. A `tick.json` written before this spec,
without the key, still loads, as `reads_as` null.

The tick's text line ends `; reads as host: <why>` when `[agents] app_id` is set and the reads
fell back; it is unchanged when they went as the App or when no App is configured.

`docs/install.md`'s sentence "The gate's own reads still use your `gh` login" changes to say
that with an App the gate's reads go as the App with a read-only token, and without one as
your login. This spec replaces S-004-12 and spec 004's sentence "Only sessions change
identity": the tests of S-004-12 change to this spec's.

## Acceptance criteria

- S-093-1: with `[agents] app_id` set and the App's token minted, the hold check, the change check's GraphQL query and each per-workflow runs read, `WatchState.issues`, and `WatchState.waited` run with `GH_TOKEN` equal to the tick's read token in the environment passed to that command
- S-093-2: with `[agents] app_id` set and the token minted, each `watch_state.py --tier N` and `--sweep` subprocess gets `GH_TOKEN` equal to the tick's read token in its environment
- S-093-3: in every case `gh api user` (`host_login`) runs without the tick's read token in its environment, and after a tick the gate process's own `os.environ` holds no `GH_TOKEN` it didn't hold before
- S-093-4: the tick's read token is asked with exactly `TICK_READ_PERMISSIONS` at `read`, plus `deployments: read` only when the installation grants it; a GitHub answer that grants a permission beyond them, write or admin access, or a repo not asked refuses the token, which is never returned or cached
- S-093-5: in a repo without `[product]`, the token is asked for the gate's repo alone; in a component it is asked for the gate's repo, its `[product] home`, and the home's `[product] repos` of the same owner; in a home repo for the gate's repo and its `[product] repos`; a product listing a repo of another owner mints no token and the tick reads as the host with `why` naming that repo
- S-093-6: each tick takes its token at its first GitHub read: the cached one while the same App minted it, it covers the same repos, and it has at least 30 minutes left, else a new one; a pre-check read GitHub refuses with that token makes the tick mint a new one once and read again (amended in #2482, which replaced #1980's "mints its own and never reuses a cached one"); the token is cached in the state directory's `app-token-tick.json` with mode `0600`, where a person's read command (spec 112) reuses it while the same App minted it, it covers the same repos, and it has at least 10 minutes left, else mints again; it never appears in `app-token.json`, the session's helpers, a session's environment or `--settings`, a process's arguments, stdout, or `tick.json`
- S-093-7: a dry run reuses or mints a token, as a tick does, and writes no `app-token-tick.json`
- S-093-8: with `[agents] app_id` unset, the tick's reads run in the gate's environment with no `GH_TOKEN` added, and `tick.json`'s `reads_as` is `{"identity": "host", "why": "no [agents] app_id"}`
- S-093-9: with `[agents] app_id` set and the mint failing with a shipmill error, the tick reads as the host, its decision and exit code are those of the same tick reading as the host, `tick.json`'s `reads_as` is `{"identity": "host", "why": <the error's first line>}`, and its text line ends `; reads as host: <the error's first line>`
- S-093-10: with the token minted, `tick.json` and `shipmill gate --json` record `reads_as` as `{"identity": "app", "why": null}` and the text line carries no `reads as` part
- S-093-11: a read as the App that fails (such as GitHub's rate limit) ends the tick `ERROR` with exit 2 as a host read's failure does, `tick.json` records `reads_as` app, and the read is not run again as the host. Its rate limit part is replaced by S-155-12: a read the limit refuses ends the tick `PAUSED`
- S-093-12: a tick that reads nothing from GitHub records `reads_as` null, and a `tick.json` without `reads_as` loads as null
- S-093-13: `docs/install.md` says the gate's own reads go as the App with a read-only token when `[agents] app_id` is set, and as the maintainer's `gh` login without one

## Out of scope

- `shipmill status`, `shipmill factory`, and `fleet.py`: they keep reading as the person who
  runs them; taking the same token there is a later request
- A gate session's reads: its helpers already read as the App (spec 004)
- shipmill/shipmill#1515, a gate session starting from the snapshot the gate read instead of
  reading the state again: it cuts a session's time and reads, a different outcome, with new
  state handed to the session (specs 046, 061)
- shipmill/shipmill#1517, a tick that stays QUIET when every change since the cursor is the
  App's own write on an item it handed: a new rule in the change check (spec 046) that cuts
  walks, not whose budget a walk spends
- shipmill/shipmill#1518, a free conditional REST pre-check so a gate notices a change within a
  minute or two: an outcome about latency, with new stored ETags and a shorter interval
- shipmill/shipmill#1519, one change check for every gate on a host: a host-level reader and a
  hand-off between gates; it reads with this spec's token once both are built
- Webhooks instead of polling (#1518's later step)

## Decisions relied on

- D-14
- D-54
- D-58
- D-77
- D-84
- D-90

## Issues

- shipmill/shipmill#1653: S-093-4, S-093-5, S-093-6, S-093-7
- shipmill/shipmill#1654: S-093-1, S-093-2, S-093-3, S-093-8, S-093-9, S-093-10, S-093-11, S-093-12, S-093-13

## Verification

Checked on main plus #1654's pull request. Beyond the tests, `shipmill gate shipmill/shipmill
--dry-run --json` on this repo's checkout, whose config sets `[agents] app_id`, read its hold
check as the App and printed `"reads_as": {"identity": "app", "why": null}`, and the state
folder held no `app-token-tick.json` after it.

- S-093-1: read `tick_hold` and `tick_state` in `src/shipmill/gate.py`: the hold check's `GhCli` and every `gh` call of `WatchState` (the change check's query, each workflow's runs, the land window's last held merge, `issues`, `waited`) take `TickReads.env()` for that one command; `test_s093_1_*`, with a stand-in `gh` that saw the token, passing; holds
- S-093-2: `run_state` passes the env to `watch_state.py`'s subprocess, which the scripts it runs inherit; `test_s093_2_*`, passing; holds
- S-093-3: `host_login` and `ClaudeCli` keep running in the gate's own environment, and `TickReads` never writes `os.environ`; `test_s093_3_*` (interactive and headless launches, as the App and the host), passing; holds
- S-093-4: by #1653's build (`mint_tick`), `test_s093_4_*`, passing; holds
- S-093-5: by #1653's build (`tick_repos`); the other owner's `why` reaching `reads_as` by `test_s093_9_a_product_of_another_owner_reads_as_the_host_naming_it`, passing; holds
- S-093-6: by #1653's build; the token kept out of `tick.json` and `repr` by `test_s093_10_*`, passing; holds
  - Amended by #1980: a tick mints its own token (`tick_token` without `reuse`), and only a person's read command reuses the cache; `test_s093_6_a_ticks_reads_run_with_a_fresh_token_though_the_cached_one_has_20_minutes_left` and `test_s093_6_a_tick_mints_a_fresh_token_though_the_cached_one_has_20_minutes_left`, passing
  - Amended by #2482: a tick reuses the cache with 30 minutes left (`TICK_REUSE_FOR`, `TickSettle`), and a pre-check read refused with 401 mints anew once (`TickReads.refused`, `forge.precheck.through_tick`); `test_2482_*` in `tests/test_gate_reads_as.py`, and the #1980 tests above (20 minutes left still mints), passing
- S-093-7: by #1653's build, and the dry run above wrote no cache; holds
  - Amended by #1980: `test_s093_7_a_dry_run_tick_mints_and_leaves_the_cached_token_as_it_is`, passing
- S-093-8: `settle` in `src/shipmill/forge/tick_read.py` returns no token without `app_id`, so each read's env is the gate's own; `test_s093_8_*`, passing; holds
- S-093-9: a shipmill error reading the config or minting in `settle` reads as the host with its first line (a malformed `app-token-tick.json` is no failed mint: it ends the tick `ERROR`, exit 2, Q-1), and `tick_lines` appends `; reads as host: <why>` only when an App's reads fell back; `test_s093_9_*`, passing; holds
- S-093-10: `tick_record` and `TickRecord.record` write `reads_as`; the dry run above printed it as the App; `test_s093_10_*`, passing; holds
- S-093-11: a failed read raises its `ReleaseError` as before, `gate()` records ERROR with the reads' `reads_as`, and `run` exits 2; nothing retries it; `test_s093_11_*`, passing; holds
- S-093-12: `reads_as` stays None until the first `env()` call, and `load_tick` reads a missing key as null; `test_s093_12_*`, passing; holds
- S-093-13: `docs/install.md`'s App section says it; `test_s093_13_*`, passing; holds
