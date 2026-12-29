# S-102: An issue is never worked by two sessions at once

status: built
serves: G-1

## Problem

"Nothing tells two workers on one repo that an issue is already taken" (shipmill/shipmill#1465),
so one issue can be worked twice. The opportunity is shipmill/shipmill#1511.

- Whether a subject is taken lives only in one gate's `handed.json` (spec 061, D-87), so two
  gates on one repo, on two hosts or a gate plus a `/loop` (spec 009), can hand the same issue
  on the same tick
- A session started by hand (`github-issue-resolve` on one issue) is invisible to the gate
  until it opens a pull request
- The one shared signal, an open linked pull request (`triage_state.py` reads IN_PROGRESS),
  "appears only once the work is done, so two sessions can each spend a full fix before either
  sees the other" (#1465)

The cost is duplicate work and two competing pull requests for one issue, one of which the PR
reviewer has to refuse. A maintainer who runs more than one gate on a repo, or starts sessions
by hand while the gate runs (U-1), pays for it, and so do the agents whose work is thrown away
(U-4).

Any fix has to keep four constraints the opportunity names:

- **N-2 and D-87:** the claim is a fact on GitHub; `handed.json` stays a cache of the gate's own
  launches, not state another reader needs
- **Noise:** each claim and each renewal must not notify the issue's watchers; a lease renewed
  by comment would flood the thread, and even an edited comment moves the issue's `updatedAt`,
  which spec 061 reads as a session's write
- **D-67 and github-issue-triage's hard rule 7:** no agent parks a pull request as a draft, save
  an auto-fix loop
- **A dead session's claim lapses by itself,** or one crash blocks the issue for good

## Behaviour

### The claim is a ref on GitHub

A claim is a git ref in the repo on GitHub, `refs/shipmill/claims/<N>`, one per issue or pull
request number `N`. It points to a **claim commit**: a commit with the empty tree whose message
is exactly

```text
shipmill claim #<N>
holder: <holder>
until: <YYYY-MM-DDTHH:MMZ>
```

- `holder` names who holds it: `gate <session id>` for a gate's session, or the id
  `shipmill claim` printed for a session started by hand (a UUID4)
- `until` is the lease's end in UTC, from the writer's clock
- A claim is **live** while `until` is after now, and **lapsed** from then on. A lapsed claim
  holds nothing: nobody has to delete it, and the next claimer replaces it; a sweep deletes the
  lapsed claims of closed items (below)

A ref is the claim because it is the only fact on GitHub that is written without a notification
and without touching the issue: creating or moving a ref outside `refs/heads/` and `refs/tags/`
notifies no watcher, shows in no issue timeline, starts no workflow (`on: push` filters on
branches and tags), and leaves the issue's `updatedAt` where it was, so spec 061's idle reading
is unchanged. The claim commit is written with `POST repos/<repo>/git/commits` naming the empty
tree, `4b825dc642cb6eb9a060e54bf8d69288fbee4904`, directly (`POST git/trees` refuses an empty
tree); `claims.py` calls no issue, comment, label, or pull request endpoint. Only a writer with push access can write one, so a claim is a trusted author's by
construction (D-16). A clone's default refspec fetches `refs/heads/*` alone, so the refs never
reach a checkout.

**Writes are compare-and-swap** (`src/shipmill/claims.py`, a new module, through
`src/shipmill/github.py`):

- **Take a free number:** create the ref (`POST repos/<repo>/git/refs`) pointing to a claim
  commit with no parent. GitHub refuses a ref that exists (422), so of two writers on the same
  tick exactly one takes it
- **Renew, take over a lapsed claim, or release:** write a new claim commit whose parent is the
  claim commit read, and move the ref to it with GraphQL's `updateRefs` mutation, its
  `beforeOid` the tip read and its `afterOid` the new commit. `updateRefs` takes the
  repository's GraphQL node id, so the first move reads it with one GraphQL `repository { id }`
  query, once per client. GitHub refuses a move whose `beforeOid` isn't the ref's tip, so a
  writer that read a claim another writer has since replaced loses
- A writer may renew or release only a claim whose holder is its own; it may take over only a
  lapsed one. A **release** writes `until` as the time of the write, so the claim lapses at once,
  and keeps the ref: a release deletes nothing, since its item is still open
- **Delete a lapsed claim of a closed item** (amended by #2495, D-172): a sweep tick deletes
  each claim ref whose `until` has passed on a number the walk's list read (every open issue and
  pull request, spec 123) doesn't name, from the claims and the list the tick already read; it
  adds no read, so a sweep whose walk read no claims or no list deletes none. A live claim, a
  lapsed claim of an open item, and an unreadable claim are kept, so a delete doesn't race a
  take-over: the walk hands and claims only open items (S-102-6). The delete is conditional:
  GraphQL `updateRefs` with `afterOid` all zeros, which GitHub's schema documents as a delete,
  and `beforeOid` the tip read, 100 refs a mutation, which GitHub applies whole or not at all; a
  refused batch is tried again one ref a mutation, so a ref whose tip moved since the read (a
  hand `shipmill claim` of a closed number meanwhile) is never deleted. A failed delete is the
  `claims` line of `sweep.json` and fails nothing. A dry run, and a repo with no writer of
  claims, delete none
- **Taken:** a 422 on the create reads as **taken**, never as an error. A refused `updateRefs`
  carries no type GitHub documents (its error is an untyped "Something went wrong"), so a
  failed move reads the ref back over REST (`GET repos/<repo>/git/ref/shipmill/claims/<N>`): a
  tip that is neither the `beforeOid` nor the `afterOid` reads as **taken** and writes nothing
  more; a tip that is the `afterOid` is the move landed despite the error, a success. Any other
  failure (the tip still the `beforeOid`, the ref missing, the read-back failing, or a failed
  commit or create write) fails the command or the tick as a failed read does (S-008-11),
  naming the ref

**The read** (`src/shipmill/github.py`) lists the refs with REST `GET
repos/<repo>/git/matching-refs/shipmill/claims/`, paged, which gives each ref's tip `sha`
alone, then reads their messages with one GraphQL query per 100 claims, an aliased
`object(oid:)` with `... on Commit { message }` for each. A message that isn't the three lines
above is no claim (it holds nothing, and a gate's tick reads it so rather than failing) and is
named in `shipmill claim --list`'s output as `unreadable`. A ref under the prefix that names no
issue or pull request number fails the read.

**Probed before the build.** Two probes as the App, decided on shipmill/shipmill#1701, settle
the calls; the build may start. Both ran on shipmill/shipmill itself, the only repo the App is
installed on, under throwaway refs `refs/shipmill/probe/...` deleted afterwards:

- The first found that `PATCH repos/<repo>/git/refs/...` with `force: false` moved a ref under
  `refs/shipmill/` to a sibling commit, not a fast-forward, with no 422; that GraphQL's
  `refs(refPrefix: "refs/shipmill/")` and `ref(qualifiedName:)` return nothing for that prefix,
  while REST `git/matching-refs/shipmill/...` lists the refs (their `sha` only); that
  `POST git/trees` refuses an empty tree, so a claim commit names the empty tree directly; and
  that a second `POST git/refs` of an existing ref gets 422 `Reference already exists`
- The second found that `POST git/refs` creates a ref at a parentless commit A (201); that
  `updateRefs` with `beforeOid` A moves it to B, a child of A, and REST reads tip B; that
  `updateRefs` with a stale `beforeOid` A (tip B) to C, a sibling of B, is refused, twice, and
  the tip stays B, its error untyped (no 422, no error `type`); and that one GraphQL query of
  aliased `object(oid:)` fields reads the commits' messages

### The lease

A new `[agents]` key, `claim_minutes` (`src/shipmill/agents.py`), an integer from 15 to 1440,
defaults to 60: the length of a lease. It must outlast the gate's tick interval, since the gate
renews on its ticks; `shipmill doctor` warns when it is not more than the launchd job's
`--every`.

### The gate claims before it launches, and honours other claims

- **The walk** (`src/shipmill/gate.py`, `src/shipmill/walk.py`): when a walk meets an item with
  subjects (tier 3, 4, or 6, spec 061), it reads the claims once for the walk. A subject with a
  live claim whose holder is not one of this gate's running sessions is **taken**, as a handed
  subject is: the item is cut to its subjects not taken, and an item whose every subject is
  taken is no item. A walk that meets no item with subjects reads no claims. An UNCHANGED tick
  whose first taken item was taken by a claim reads `every item was taken; the first, <kind>
  #<N>, is claimed by <holder> until <time>`. A subject a claim takes loses its hand in
  `handed.json` once that hand is past `retry_hours`, its error back-off and idle state with
  it: another holder works it now, and only its claim's lapse (`claims_until`) is a change, so
  the old hand doesn't make every tick walk
- **Before the launch:** after the preflights and the hand-off re-read (S-061-12), the gate
  claims each subject of the cut item with the holder `gate <session id>` and `until` now plus
  `claim_minutes`, from the claims its walk read: a create where there is no ref, a take-over
  parented on a lapsed or unreadable claim. A headless launch's session id is the one it will
  start the session with; an interactive launch's is a UUID the gate takes for it, since
  `claude --bg` prints its own id only after the launch. A subject whose claim write reads
  taken is cut from the item; when none is left, the tick starts no session and writes no
  `cursor.json` or `handed.json`, and decides QUIET, `#<N> claimed by another holder meanwhile;
  the next tick walks again`. `gate.json` records the claims the launch wrote as an optional
  `claims` record (`holder`, `numbers`, `until`), so a later tick knows their holder and when a
  renewal is due without reading GitHub. Claims written before a launch that then fails to
  start its session stay until they lapse after `claim_minutes`. A dry run reads the claims
  and writes none
- **Who writes them:** `shipmill gate` (`src/shipmill/cli.py`) writes the claims as `shipmill
  claim` does, as the App where `[agents] app_id` is set (with `--app-key`'s key), else as the
  host's login where `[agents] identity = "host"`. A repo with neither has no writer of claims,
  and its gate reads and writes none, as before this spec
- **The session's env** carries `SHIPMILL_CLAIM_HOLDER=gate <session id>`, so the session's own
  `shipmill claim` renews the gate's claim instead of reading it taken
- **Renewal:** a tick that finds its session still working (spec 046's still-working check, or
  an interactive session `claude agents` lists as running) renews each of that session's live
  claims whose `until` is less than half of `claim_minutes` away, once `gate.json`'s `until` is
  that near; it reads GitHub only then. A renewal is a ref move: no comment, no label, no
  notification
- **Release:** the first tick that walks after the session's end releases its claims, before
  its walk, in both modes, and `gate.json` drops its `claims`. A gate whose host stops renews
  nothing, and its claims lapse within `claim_minutes`
- **Lapse is a change:** `cursor.json` records `claims_until`, the earliest `until` among the
  claims the walk read as taken by another holder. A tick at or after it counts as a change
  (S-046-2) and walks, so a lapsed claim's subject is handed on the first tick after it lapses.
  Deleted, `cursor.json` is missing, which is a change already (N-2: it stays a cache)

`handed.json` keeps its shape: it records the gate's own hands, and a claim is never read from
it; the walk only drops the past-retry hand of a subject a claim takes, as above.

### `shipmill claim`, for a session started by hand

A new command (`src/shipmill/cli.py`):

- `shipmill claim <N>`: claims `#N` for `claim_minutes` (or `--minutes M`, 15 to 1440) and
  prints `claimed #<N> until <time> as <holder>`, exit 0. With no `--holder` and no
  `SHIPMILL_CLAIM_HOLDER` in the environment, it takes a new holder id and prints it. With a
  live claim held by another holder it writes nothing, prints `#<N> claimed by <holder> until
  <time>`, and exits 1
- `shipmill claim <N> --holder <id>` (or the environment's `SHIPMILL_CLAIM_HOLDER`): renews that
  holder's live claim, or takes `#N` when it is free or lapsed, exit 0; exits 1 as above when
  another holder's claim is live. Without `--minutes` a renewal never ends the claim sooner than it
  did; `--minutes` sets the lease asked for (#2860)
- `shipmill claim <N> --release --holder <id>`: releases that holder's claim, exit 0; exits 1
  when the live claim is another holder's, and 0 with `#<N> not claimed` when there is none
- `shipmill claim --list`: prints each live claim of an open item as `#<N> <holder> until <time>`,
  and each unreadable one, oldest `until` first; `--json` prints one object with them under `claims`
  (spec 171). It reads which items are closed in one query per 100 of them; when that read fails it
  lists every claim and says why it can't tell (#2860)
- `--repo owner/name` as the other commands take it; it writes as the App where `[agents]
  app_id` is set, else as `[agents] identity` says, as `shipmill gh` does (D-14, D-54), and
  exits 2 on a malformed `N` or `--minutes`, a failed read, or a failed write that doesn't read
  as taken

### The skills claim before they work

- `skills/github-issue-resolve/SKILL.md`: before any code, `shipmill claim <N>` through the CLI
  the plugin pins; exit 1 stops the session on that issue with the holder named in its report,
  and no comment. It renews with `--holder` before each push, and releases once the pull
  request is open (IN_PROGRESS covers the issue from then on) or when it ends without one
- `skills/github-issue-triage/SKILL.md` and
  `skills/github-issue-triage/references/implementer-brief.md`: an implementer is dispatched
  only for an issue its `shipmill claim` took; an issue another holder claims is listed as
  claimed in the pass's report, not dispatched
- `skills/shipmill-setup/SKILL.md` (The gate) and `docs/install.md` (the `[agents]` keys):
  `claim_minutes`, and that two gates or a gate and a hand-started session on one repo share
  the claims

## Acceptance criteria

- S-102-1: `claims.py` takes a free number by creating `refs/shipmill/claims/<N>` at a parentless claim commit whose message is the three lines `shipmill claim #<N>`, `holder: <holder>`, `until: <YYYY-MM-DDTHH:MMZ>`, and renews, takes over, or releases by moving the ref with GraphQL `updateRefs`, `beforeOid` the tip read, to a claim commit on the empty tree whose parent is the one read
- S-102-2: a 422 on the create reads as taken and writes nothing more; a failed `updateRefs` reads the ref back over REST and reads as taken, writing nothing more, when its tip is neither the `beforeOid` nor the `afterOid`, and as a success when its tip is the `afterOid`; any other failed write (the tip still the `beforeOid`, the ref missing, the read-back failing, a failed commit or create) raises naming the ref
- S-102-3: of two gates that walk the same tick with the same free issue `#N`, both reading no claim, exactly one starts a session: the second's create of `refs/shipmill/claims/<N>` gets 422, its item is cut to nothing, and it decides QUIET `#<N> claimed by another holder meanwhile; the next tick walks again` with no `cursor.json` or `handed.json` written
- S-102-4: a walk that reads a live claim on `#N` held by a holder other than its running sessions treats `#N` as taken: the item is cut to its other subjects, an item with no other subject is no item, and with no other item the tick reads UNCHANGED `every item was taken; the first, <kind> #<N>, is claimed by <holder> until <time>`
- S-102-5: a claim written by `shipmill claim <N>` (a hand-started session) keeps the gate from handing `#N` while it is live, as S-102-4 says
- S-102-6: a claim whose `until` has passed holds nothing: the walk hands its subject, and the gate's create-or-move takes it over with a commit parented on the lapsed one
- S-102-7: `cursor.json` records `claims_until`, the earliest `until` of the claims a walk read as taken; a tick at or after it counts as a change and walks, and a tick before it with nothing else new stays QUIET
- S-102-8: a LAUNCH claims each subject of its cut item with holder `gate <session id>` (an interactive launch: a UUID the gate takes, kept in `gate.json`'s `claims`) and `until` now plus `claim_minutes` before it starts the session, and the session's env carries `SHIPMILL_CLAIM_HOLDER` with that holder; `shipmill gate` writes them as `shipmill claim` does, and on a repo with no writer of claims reads and writes none; a dry run writes no claim
- S-102-9: a tick that finds its session still working, headless or interactive, renews each of its live claims less than half of `claim_minutes` from its `until`, and none further out; the first tick that walks after the session's end releases its claims, before its walk, by a move whose `until` is the time of the write
  - A tick paused on its GitHub bucket renews them too, at the write's reserve: S-114-9's one exception (D-238)
- S-102-10: a walk that meets no item with subjects runs no claims query, and the claims read is REST `git/matching-refs/shipmill/claims/`, paged, plus one GraphQL `object(oid:)` query per 100 claims for their messages
- S-102-11: `shipmill claim <N>` exits 0 and prints `claimed #<N> until <time> as <holder>` on a free or lapsed number; exits 1 printing `#<N> claimed by <holder> until <time>` with no write on another holder's live claim; and with `--holder` or `SHIPMILL_CLAIM_HOLDER` naming the live claim's own holder renews it, exit 0; without `--minutes` that renewal keeps the later of the claim's `until` and now plus `claim_minutes`, and with `--minutes` it sets the lease asked for, a shorter one included (amended in #2860)
- S-102-12: `shipmill claim <N> --release --holder <id>` releases that holder's claim (exit 0), exits 1 on another holder's live claim, and exits 0 printing `#<N> not claimed` when there is none
- S-102-13: `shipmill claim --list` prints the live claims as `#<N> <holder> until <time>`, oldest `until` first, leaves lapsed ones and those of closed items out, names a claim commit whose message isn't the three lines as `unreadable`, and `--json` prints the same under `claims`; it reads the items' states in one query per 100 listed claims, none when there is no claim to list, and when that read fails it lists every claim and says why in `unread` (amended in #2860)
- S-102-14: `shipmill claim` exits 2 on a malformed number, a `--minutes` outside 15 to 1440, or `--release` without a holder, before any write
- S-102-15: `[agents] claim_minutes` defaults to 60 and the config refuses a value that isn't an integer from 15 to 1440; `shipmill doctor` warns when it isn't more than the launchd job's interval
- S-102-16: a claim's create, renewal, take-over, release, and delete (S-102-18) call only the `git/commits` and `git/refs` endpoints, GraphQL's `updateRefs` mutation, the one GraphQL `repository { id }` read per client that `updateRefs` needs, and the REST read-back of the ref after a failed `updateRefs` move, and no issue, comment, label, or pull request endpoint, and a subject whose only writes since its hand are its claim's still reads idle under S-061-4
- S-102-17: `skills/github-issue-resolve/SKILL.md`, `skills/github-issue-triage/SKILL.md`, `skills/github-issue-triage/references/implementer-brief.md`, `skills/shipmill-setup/SKILL.md`, and `docs/install.md` say what "The skills claim before they work" says
- S-102-18: after its walk, a sweep tick deletes each claim ref whose `until` has passed on a number its walk's list read doesn't name, with GraphQL `updateRefs`, `afterOid` all zeros and `beforeOid` the tip read, 100 refs a mutation and a refused batch tried one ref a mutation; it keeps a live claim, a lapsed claim of an open item, an unreadable claim, and a ref whose tip moved since the read; it makes no read beyond the walk's claims read and list read, and none when the walk made neither; a failed delete is `sweep.json`'s `claims` line and fails nothing; a tick that doesn't sweep, a dry run, and a repo with no writer of claims delete none

## Out of scope

- **An assignee or an `in-progress` label with a lease:** a label holds no time, so the lease
  would live in a comment, and a renewal is then a comment (a notification each) or an edit,
  which moves the issue's `updatedAt` and makes every claimed subject read as written on under
  spec 061, undoing its idle saving. A label add and remove is no compare-and-swap either: two
  gates that read no label both add it. An assignee notifies the person assigned, and the App's
  bot can't be one
- **An early draft pull request as the claim:** D-67 and hard rule 7 forbid an agent parking a
  pull request as a draft, it puts an empty pull request on the repo for every item, including
  ones the session ends up postponing, and it notifies the repo's watchers each time
- **A lock only the gates read** (one gate per repo at install, or a file only gates take):
  it leaves out the session started by hand, the second case of #1511. The refs here are that
  lock, taken by the skills through `shipmill claim` as well
- **`triage_state.py` reading claims:** the skill scripts stay Python 3.10 with no
  dependencies and read issues, not refs; the skills ask `shipmill claim` before they dispatch
  instead. A CLAIMED triage state is a follow-up if a report needs it
- **`shipmill status --item` and the watch report naming a claim:** `shipmill claim --list`
  shows them; adding them to spec 088's and spec 094's records is a follow-up
- **Deleting lapsed refs of open items:** a lapsed claim holds nothing and the next claimer
  replaces it, so at most one ref per open number stays; the sweep deletes only those of closed
  items (S-102-18, #2495)
- **A claim across repos of a product** (spec 038): each repo's claims are its own
- **Clock skew** between writers beyond a minute: a lease of at least 15 minutes absorbs it

## Decisions relied on

- D-4: the one setting, `[agents] claim_minutes`, lives in `.github/shipmill.toml`
- D-14: the gate and `shipmill claim` write as the App where `app_id` is set
- D-16: a claim is honoured from any writer with push access, which is trusted by construction
- D-54: shipmill writes to GitHub only as the App, or as the identity the repo chose
- D-58: a tick checks for change first; a lapsed claim the last walk skipped is one more change
- D-67: no agent parks a pull request as a draft, which rules the early draft out as the claim
- D-87: `handed.json` stays a cache of the gate's own launches, and the deciding fact, the
  claim, is read from GitHub
- D-100: the gate records how a handed session ended, and the first tick that walks after
  that end releases its claims
- D-111: an idle subject waits until it changes; a claim write changes nothing an idle reading
  reads
- D-172: a sweep deletes the lapsed claims of closed items, each at the tip read

## Issues

- shipmill/shipmill#1701: S-102-1, S-102-2, S-102-16
- shipmill/shipmill#1702: S-102-11, S-102-12, S-102-13, S-102-14, S-102-15
- shipmill/shipmill#1703: S-102-3, S-102-4, S-102-5, S-102-6, S-102-7, S-102-8, S-102-9, S-102-10
- shipmill/shipmill#1704: S-102-17
- shipmill/shipmill#2495: S-102-18

## Verification

Checked on main at 84a42dd9, once its last build issue (#1704, by #2144) closed. The tests
naming each criterion pass there (`pytest -k s102`, 100 passed). Beyond the tests, on this
repo's checkout as the App: `shipmill claim --list` and `--list --json` printed the live
claims; a release of #1511's claim and a take-over by the same holder moved
`refs/shipmill/claims/1511` through two claim commits on the empty tree, each parented on the
one before, the release's `until` the minute of its write.

- S-102-1: read `claims.py`'s `take` and `_move` and `GhCli.create_commit`, `create_ref`, and `update_ref`; `test_s102_1_*` in `tests/test_claims.py` and `tests/test_github_claims.py`, passing, and the live release and take-over above; holds
- S-102-2: read `claims.py`'s `_move` and `_naming` and `GhCli.create_ref`'s 422 reading; `test_s102_2_*` in `tests/test_claims.py` and `tests/test_github_claims.py`, passing; holds
- S-102-3: read `gate.py`'s launch claim and `claim_cut`, which returns QUIET before `cursor.json` or `handed.json` is saved; `test_s102_3_*` in `tests/test_gate_claims.py`, passing; holds
- S-102-4: read `walk.py`'s walk, which cuts a claimed subject and drops its past-retry hand, and `gate.py`'s UNCHANGED line; `test_s102_4_*` in `tests/test_gate_claims.py`, passing; holds
- S-102-5: `test_s102_5_*` in `tests/test_gate_claims.py`, passing; the walk reads every live claim of another holder, whoever wrote it; holds
- S-102-6: read `claims.py`'s `claim_each`, which takes over a lapsed or unreadable claim on its tip; `test_s102_6_*` in `tests/test_gate_claims.py`, passing; holds
- S-102-7: read `walk.py`'s `Cursor`, its `claims_until` and the change it counts; `test_s102_7_*` in `tests/test_gate_claims.py`, passing; holds
- S-102-8: read `gate.py`'s launch, which claims as `gate <session id>`, records `gate.json`'s `claims`, and sets `SHIPMILL_CLAIM_HOLDER` in the env; `test_s102_8_*` in `tests/test_gate_claims.py` and `tests/test_claim_cli.py`, passing; holds
- S-102-9: read `gate.py`'s `renewing` and the release before the walk; `test_s102_9_*` in `tests/test_gate_claims.py`, passing, and the live release above wrote `until` as the minute of the write; holds
- S-102-10: read `GhCli.matching_refs` and `commit_messages` (`MESSAGES_PER_QUERY = 100`) and the walk's claims read on its first subject; `test_s102_10_*` in `tests/test_gate_claims.py`, passing; holds
- S-102-11: `test_s102_11_*` in `tests/test_claim_cli.py`, passing, and the live take-over above printed `claimed #1511 until <time> as <holder>`; holds
- S-102-12: `test_s102_12_*` in `tests/test_claim_cli.py`, passing, and the live release above printed `released #1511 as <holder>`, exit 0; holds
- S-102-13: `test_s102_13_*` in `tests/test_claim_cli.py`, passing, and the live `--list` and `--list --json` above; holds
- S-102-14: `test_s102_14_*` in `tests/test_claim_cli.py`, passing, and `shipmill claim 0x5` and `shipmill claim 1511 --minutes 10` exited 2 with a usage error, before any read; holds
- S-102-15: read `agents.py`'s `claim_minutes` (default 60, 15 to 1440) and `doctor.py`'s warning; `test_s102_15_*` in `tests/test_claim_cli.py` and `tests/test_doctor_claims.py`, passing; holds
- S-102-16: read `claims.py`'s `ClaimsHub`, its six calls the only ones a claim makes; `test_s102_16_*` in `tests/test_github_claims.py`, passing, and after the live release and take-over above #1511's `updatedAt` still read 2026-11-26T08:58:10Z, so its idle reading is unchanged; holds
- S-102-17: read the five files, each saying what "The skills claim before they work" says; `test_s102_17_*` in `tests/test_skills_claim.py`, passing; holds
- S-102-18: added by #2495 and checked on its branch, not yet live: read `claims.py`'s `delete_lapsed` and `GhCli.delete_refs`, and `gate.py`'s `pruned_claims`, which deletes from the tick's own claims and list reads; `test_s102_18_*` in `tests/test_claims.py`, `tests/test_github_claims.py`, and `tests/test_gate_claims.py`, passing; GitHub's GraphQL schema documents `updateRefs`' all-zero `afterOid` as a delete conditioned on `beforeOid`; holds
