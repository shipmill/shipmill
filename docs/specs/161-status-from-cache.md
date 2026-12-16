# S-161: status --item, queue and status --summary answer from the item cache

status: approved
serves: G-15, G-23

## Problem

Spec 158 built the item cache and `shipmill items show N` beside the commands it may replace,
and left the choice of which side changes to "a later spec with its own `D-n`" (its section 6).
This is that spec. The skills and sessions still call the old commands: `shipmill status --item
N` (the start predicate's `start.holds` a session reads before a build, a check run's "still open"
lines, the triage and landing references), `shipmill queue` and `shipmill status --summary`. Each
of them reads GitHub on its own: `status --item` and `queue` run the gate's whole dry-run walk
(D-190), which reads every tier and runs `pr_gate.py` on every open pull request, and took 103 s
for 14 open pull requests on 2026-12-15 to print one item (shipmill/shipmill#2889, #2898), with
no timeout of its own; `status --summary` reads every open item again through `watch_state.py`
and `triage_state.py` (spec 091).

The maintainer chose on 2026-12-16 to move the existing commands onto the cache internally
(option 1) rather than rewrite the skills to call `items show`: the commands keep their names,
flags and output shapes, so every skill and session that calls them gets the cached answer with
no change to its text.

The side-by-side test spec 158 asked for has run: `items show --compare` over the 12 open items
of a test repo gave `compare: same` on 11 (#2947, #2949), the twelfth a plan issue's `PLAN_OPEN`
row, which spec 160 part 3c-5 gives from the cache as intake does (S-160-25, #2992).

## Behaviour

Adds: D-200, `items_show.listing`, `items_show.answer`, `model.ItemSource.read`'s `list_age`, `status --item --fresh`, `status --item --compare`, `status --summary --fresh`, `queue --fresh`, `queue --compare`, the `cache` key of `status --item --json` and `queue --json`; the gate's state files it reads exist at run time: `tick.json`, `handed.json`

It changes `shipmill status --item N`, `shipmill queue` and `shipmill status --summary`
(`src/shipmill/cli.py`, `src/shipmill/item_status.py`, `src/shipmill/status.py`,
`src/shipmill/status_summary.py`, `src/shipmill/item_records.py`) to read through spec 158's read
path (`model.ItemSource`, `src/shipmill/item_cache.py`) and derive with the code `items show`
derives with (`src/shipmill/items_show.py`, `model.derive`, `model.chain`, `src/shipmill/start.py`).
It leaves the gate's tick and its listing (`src/shipmill/gate.py`, `src/shipmill/walk.py`,
`shipmill gate --dry-run --walk`), the merge (`src/shipmill/merge_gate.py`,
`src/shipmill/scripts/pr_gate.py`) and the lifecycle moves (`src/shipmill/moves.py`) as they
are, changes no skill (`skills/`), and writes nothing on GitHub.

### 1. One derivation, three printers

The three commands and `items show` share one derivation, so two of them can't name different
holders for one item on the same cache (D-191, D-195):

- `items_show.answer(source, ref, gate, rules, now, max_age)` is `items show`'s drill and
  derivation of spec 158 section 5 (`items_show.show` today), returning N's `model.Reading`,
  its placement through `model.chain`, what waits on it and the unread links
- `items_show.listing(source, repo, gate, rules, now, max_age)` is the same over every open item
  of the repo, the open set the list read names: each item derived with `model.derive` from its
  facts, the gate's state and the clock, and placed through `model.chain` over all of them
- the rules are those `items show` derives with today (`_item_rules_of` in `src/shipmill/cli.py`:
  the resolved roles, the App's bot login, `[agents] parked_days`, `retry_hours`, `[product]`
  home, the hold read), and the gate's state is the last tick's `tick.json` and `handed.json` in
  the state folder the command reads (`items_show.gate_record`)

Each command then prints from that answer:

- **`status --item N`** (an open issue or pull request): `items_show.answer` over N's drill,
  printed in `status --item`'s text and `--json` (section 4). Its `start` record is the start
  predicate's answer (spec 130), computed by `src/shipmill/start.py`'s clauses over the derived
  readings of the open set (the `wip` clause's in-progress issues, the `questions` clause's
  items waiting on the maintainer), so `start.holds` needs `items_show.listing`, not N's drill
  alone; no clause is computed a second way
- **`queue`**: `items_show.listing`, printed as `gate --dry-run --walk` prints its listing today
  (D-190): one record per open item, grouped by holder, or in the walk's tier order with `--view
  tier`. It still reads the state folder of this host's gate job's checkout for the repo when
  there is one, else the checkout it is given (S-141-7), so it reads that gate's hands and walk
  readings. It is no longer an alias of the walk: it starts no `gate` process
- **`status --summary`**: `items_show.listing`, summarized by `status_summary.summarize` as
  today, beside the gate's state files and the landed read (section 2)

### 2. What stays a live read

The cache answers what an item's facts decide. A decision that a write depends on, or that the
cache doesn't hold, is read live:

- **A pull request's verdict.** `status --item N` for an open pull request takes spec 159's stored
  verdict (`model.VerdictStore.get`) when its key matches the pull request's current key, else
  runs `pr_gate.py` on N alone, which records its verdict (spec 159, section 4). `queue` and
  `status --summary` run no `pr_gate.py` without `--fresh`: each pull request's record carries the
  stored verdict whose key matches, else `verdict` null and `verdict_error` `not judged at
  <sha7>: shipmill status --item <N> judges it`. Until spec 159's store is built, no key matches,
  so `status --item` judges N on every call and `queue` prints no verdict
- **The merge** runs `pr_gate.py` fresh on the head it merges and never reads the cache or a
  stored verdict (spec 055, D-194); unchanged
- **A lifecycle move** reads what it needs before its write fresh and nothing after it (D-192);
  unchanged
- **The gate's real tick** reads GitHub and walks as before (D-58, D-87, D-154), and writes no
  row (S-158-8): its walk decides hands and launches, and this spec reads its result, never
  replaces it
- **A closed item** under `status --item N` reads its closer and the release tags that carry its
  fix live, as today (#2001): a closed item isn't in the open set
- **A goal** under `status --item G-n` (spec 106) reads as today
- **The host's own state**: the checkout's config, git, the launchd job, the gate's state files
  and, for `status --summary`, the default branch's last landed pull request and the no-tick read
  (S-091-10), as today

### 3. Freshness

Each of the three commands asks the read path for the items it prints with two bounds:

- `list_age`, the oldest the repo's list read may be: **0** for the command's own repo, so every
  call runs that repo's list read first (one paged GraphQL query, spec 123, 100 items a page),
  which deletes every row whose `updatedAt`, head or check rollup moved (S-158-3, S-158-27); and
  `item_cache.ANSWER_AGE` (one hour, D-196) for another repo a drill reaches (S-158-28). These
  commands answer what a session acts on (a build's start, a landing), so a comment, a push or a
  finished check is seen on the next call, not after `cache_days`. `model.ItemSource.read` gains
  `list_age`, which defaults to its `max_age`, so `items show` reads as spec 158 has it
- `max_age`, the oldest a row may be: `[agents] cache_days` (S-158-19). A row the list read
  didn't delete holds facts GitHub hasn't moved since, so it is kept for that long
- the triage rules' repo reads (tags, decided pull requests, the direction's history, the hold
  read) are served from the cache's answers for at most `ANSWER_AGE` and read again after (D-196)
- time-bound states (a hand past `retry_hours`, a parked issue, a veto window, a walk reading's
  `until`) are derived with the reader's clock (S-158-20)
- the walk readings are the last tick's: an item that tick walked reads its `walk`, `reason`,
  `until` and `session`; one it didn't, or with no tick recorded, reads `walk` null and
  `walk_error` `not walked by the last tick` (with its time) or `no tick recorded`, and its holder
  is its own (`model.waiting_holder`) placed through its chain, as `items show` reads it

`--fresh`, on `status --item`, `queue` and `status --summary`, reads every item the command
prints again from GitHub (`max_age` 0), serves no kept answer, and judges with `pr_gate.py`
every open pull request it prints a verdict for: N alone for `status --item`, every open one for
`queue`. `status --summary --fresh` judges none, as `status --summary` prints no verdict.

### 4. The output keeps its shape

- **`status --item N --json`** stays one object of `schema` 2 with every key it has today
  (S-141-11, S-149-5, S-130-15, S-131-8: the bucket and conditions, `own`, `chain`, `root`, the
  walk keys, `verdict` and `verdict_error`, `checkout`, `walk_error`, `zone` and `start`), each
  with the same meaning and type; it adds one key, `cache`, as `items show --json` carries it
  (`read_at`, `walked_at`, `listed_at`, `fresh`, `read_only`). `checkout` names the checkout whose
  state folder was read. No key is removed or renamed
- **`status --item N`**'s text keeps its lines in their order, and adds a last `cache:` line as
  `items show` prints it
- **`queue --json`** stays the listing's object `gate --dry-run --walk --json` prints, with every
  key, and adds `cache` at its top level; its text keeps its groups and adds a `cache:` line
- **`status --summary`** and its `--json` keep every line and key, and add `cache`
- the exit codes stay: 0 for an answer, 1 when the cache can't open at all (S-158-12), 2 for a
  missing item or a bad argument

Parity is proved on a fixture of every item state: for each open item of a stand-in repo whose
items cover every triage state of `triage_states`, every walk status, `PLAN_OPEN`, `LEGACY`,
`UNREAD`, a chain through a closed blocker and through another repo's item, and a pull request
with each verdict word, the record `status --item N --json` prints from the cache equals the
record the walk path printed before this spec, on the same GitHub answers and the same tick
files, in every key but `cache`.

### 5. The old walk

- `shipmill gate --dry-run --walk` stays: it is the gate's own listing, and the real tick walks as
  before. `queue` is no longer its alias (D-200 supersedes that part of D-190); a person who wants
  the walk's listing runs it by name
- `status --item N --compare` and `queue --compare` run that listing (`gate --dry-run --walk
  --json`, with a 180 s timeout) beside the cached answer and print one `compare:` line per field
  of `holder`, `own`, `chain`, `root`, `clears` and `walk` where the two disagree on an item, or
  `compare: same`; a listing that fails or times out prints `compare: unread: <why>` and the
  command exits 0. `items show N --compare` compares with the same listing's record of N, since
  `status --item` now answers from the cache itself. `--compare` is kept for one release after
  the one that ships this spec, then removed by its own issue
- the code that only the old paths ran is deleted in the last build pull request: `status
  --item`'s `watch_state.py` read and its `_item_walk` listing run, `_queue_gate`'s alias and
  `_listing_argv` (but for `--compare`), and `status --summary`'s `_read_open`
- `shipmill items show` stays the inspection command, not an alias: its own `schema` 1 output
  with the item's facts, its drill, its unread links and unknown markers, and the cache's ages.
  It and `status --item` give the same `holder`, `own`, `chain`, `root`, `clears` and `walk` for
  an item on the same cache, since both run `items_show.answer`

### 6. Speed and calls

On shipmill/shipmill with at least 14 open pull requests, measured as S-158-26 measured (a
logging `gh` first on `PATH`), with the cache's rows and answers within their bounds and each
pull request's verdict stored at its current head:

- `status --item N` makes one list read (a query per 100 open items) and no read per open item,
  runs no `gate` process, and runs `pr_gate.py` only on N and only when no stored verdict
  matches; it answers within 10 s (103 s before)
- `queue` makes one list read and the full reads of the rows it deleted, and runs no
  `pr_gate.py`; it answers within 15 s
- `status --summary` makes one list read and the landed read, and answers within 10 s
- on an empty cache each command reads every item it prints once, in full, which spends no more
  GitHub calls than the walk path spent on the same repo, and the next call is warm

The counts and times are written into this spec's Verification. None of the commands runs a
subprocess without a timeout: only `--compare` runs one, bounded at 180 s.

### 7. Release

The switch ships alone: it is not part of spec 160's hold (shipmill/shipmill#2965) and needs no
hold of its own, since each build pull request keeps every command's shape and exit codes. Its
pull requests merge only after spec 160 part 4 (shipmill/shipmill#2961) has merged, so the
parity fixture reads with the readers the release carries, and part 4's retirement of legacy
parsers in `src/shipmill/item_status.py`, `src/shipmill/status.py` and `src/shipmill/walk.py`
lands before this spec rewires or deletes those paths. Its `queue` pull request also merges after
spec 159's store (shipmill/shipmill#2918), without which `queue` prints no verdict. While the
lanes are held, a merged switch pull request waits for that release like any other.

### 8. The build, in three pull requests

1. The shared derivation and `status --item` on the cache: `items_show.answer` and
   `items_show.listing`, `model.ItemSource.read`'s `list_age`, `status --item`'s text and
   `--json` from them with the start predicate over the listing, its verdict from the store or
   `pr_gate.py` on N, `--fresh`, `--compare`, and `items show --compare` against the listing.
   S-161-1 to S-161-9, S-161-15
2. `queue` and `status --summary` on the cache, with `--fresh` and `queue --compare`, after
   shipmill/shipmill#2918. S-161-10 to S-161-14, S-161-16
3. The old paths' code deleted, and the measurement. S-161-17, S-161-18

## Acceptance criteria

`status --item N`:

- S-161-1: `status --item N` on an open item reads through `model.ItemSource` with `list_age` 0
  for its repo and `max_age` of `[agents] cache_days`, runs no `gate` process and no
  `watch_state.py`, and on a warm stand-in repo of 14 open pull requests makes one list query and
  no read per open item
- S-161-2: on the fixture of every item state (section 4), `status --item N --json` from the cache
  equals the walk path's record of N before this spec in every key but `cache`, with `schema` 2;
  and its text prints the same lines in the same order with a last `cache:` line
- S-161-3: `status --item N` and `items show N` on the same cache give the same `holder`, `own`,
  `chain`, `root`, `clears` and `walk` for every item of that fixture
- S-161-4: `status --item N --json`'s `start` is `src/shipmill/start.py`'s answer over the derived
  readings of the repo's open set: on a fixture at the `wip` limit and one at the `questions`
  limit, a candidate's `start.holds` names that clause, its holder and what clears it, as the walk
  path's did
- S-161-5: for an open pull request whose stored verdict's key matches, `status --item N` prints
  that verdict and runs no `pr_gate.py`; with no matching key it runs `pr_gate.py` on N alone and
  prints its verdict
- S-161-6: a comment, a push or a finished check run on N since the last call moves the list read's
  `updatedAt`, head or rollup, and the next `status --item N` reads N again and prints the new
  state with no `--fresh`
- S-161-7: an item the last tick didn't walk reads `walk` null and `walk_error` `not walked by the
  last tick` with its time, and with no `tick.json` `no tick recorded`; its holder is its own
  placed through its chain
- S-161-8: `status --item N --fresh` reads N and its drill with `max_age` 0, serves no kept
  answer, and for a pull request runs `pr_gate.py` on N whatever is stored
- S-161-9: `status --item N --compare` runs `gate --dry-run --walk --json` with a 180 s timeout and
  prints a `compare:` line per disagreeing field or `compare: same`; on a listing that fails or
  times out it prints `compare: unread: <why>` and exits 0

`queue` and `status --summary`:

- S-161-10: `queue` starts no `gate` process and no `pr_gate.py`, reads the state folder of this
  host's gate job's checkout for the repo when there is one, else its own checkout's, and on a
  warm stand-in repo of 14 open pull requests makes one list query and no read per open item
- S-161-11: on the fixture of every item state, `queue --json` equals the `gate --dry-run --walk
  --json` listing before this spec on the same GitHub answers and tick files in every key but
  `cache` and a pull request's `verdict` and `verdict_error`; `--view tier` orders as the walk's
  tiers do
- S-161-12: in `queue`, a pull request with a matching stored verdict carries it; one without
  carries `verdict` null and `verdict_error` `not judged at <sha7>: shipmill status --item <N>
  judges it`; `queue --fresh` reads every open item again and runs `pr_gate.py` on every open pull
  request
- S-161-13: `status --summary` reads through `model.ItemSource` with `list_age` 0, runs no
  `watch_state.py` or `triage_state.py`, and on the fixture of every item state prints every line
  and key it printed before this spec, plus `cache`; `--fresh` reads every open item again
- S-161-14: `queue --compare` prints a `compare:` line per item and field where the cached listing
  and the walk's disagree, or `compare: same`

The read path and the shared derivation:

- S-161-15: `model.ItemSource.read(refs, *, max_age, list_age)` runs a repo's list read when its
  `listed_at` is older than `list_age`, which defaults to `max_age`; a drill reaching another repo
  relists it when older than `item_cache.ANSWER_AGE`; `items show` reads as S-158-5 has it
- S-161-16: an AST check finds that `status --item`, `queue`, `status --summary` and `items show`
  reach their readings through `items_show.answer` or `items_show.listing` alone, and that no
  module but `src/shipmill/start.py` computes a start predicate clause

The old paths and the saving:

- S-161-17: `_item_walk`, `_queue_gate` and `_read_open` are gone from `src/shipmill/cli.py`, no
  command but `gate` and a `--compare` starts `gate --dry-run --walk`, and `shipmill gate
  --dry-run --walk` prints what it printed before this spec
- S-161-18: on shipmill/shipmill, warm, with at least 14 open pull requests, a recorded count and
  time show `status --item N` at most one list read and no read per open item within 10 s,
  `queue` within 15 s, and `status --summary` within 10 s; on an empty cache each spends no more
  calls than the walk path did; the numbers are written into Verification

## Out of scope

- Rewriting the skills to call `items show` (option 2): declined on 2026-12-16; the skills keep
  calling `status --item`, `queue` and `status --summary`
- `shipmill items list` and `shipmill items summary` (spec 158 section 7): `queue` and `status
  --summary` are those readers now, under their own names
- The gate's tick as the cache's writer (spec 158 section 4): the tick still reads GitHub and writes
  no row; when it becomes a writer, these commands get warmer rows with no change here
- `pr_gate.py`, `triage_state.py` and `chains.py` reading through the read path (after
  shipmill/shipmill#2879)
- `status` without `--item` or `--summary` (the full report, `--rows`, `--json`) and `status
  --item G-n`: they read as today
- Removing `--compare`: its own issue, a release after this ships

## Decisions relied on

- D-190
- D-191
- D-193
- D-194
- D-196
- D-200

## Issues

## Verification
