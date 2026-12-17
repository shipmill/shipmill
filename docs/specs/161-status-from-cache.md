# S-161: status --item, queue and status --summary answer from the item cache, as one typed answer each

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
(option 1) rather than rewrite the skills to call `items show`: the commands keep their names and
flags, so every skill and session that calls them gets the cached answer with no change to its
text.

Each of these commands also computes as it prints: `status --item`'s text holds lines its JSON
has no field for, and its JSON is assembled from several records with keys dropped and added
(`WALK_DROPS`, `WALK_KEYS`, `PLACING_KEYS` in `src/shipmill/cli.py`). So the text and the JSON can
say different things, and a person reading the text sees a dozen lines where three answer the
question. The maintainer decided on 2026-12-16 that every read command builds one typed answer
and only presents it (D-201), and this spec applies that to the four commands it moves.

The side-by-side test spec 158 asked for has run: `items show --compare` over the 12 open items
of a test repo gave `compare: same` on 11 (#2947, #2949), the twelfth a plan issue's `PLAN_OPEN`
row, which spec 160 part 3c-5 gives from the cache as intake does (S-160-25, #2992).

## Behaviour

Adds: D-200, D-201, `model.ItemAnswer`, `model.ListingAnswer`, `model.SummaryAnswer`, `items_show.answer`, `items_show.listing`, `src/shipmill/views.py`, `views.View`, `views.ITEM`, `views.LISTING`, `views.SUMMARY`, `src/shipmill/present.py`, `present.json_of`, `present.text_of`, `model.ItemSource.read`'s `list_age`, `--text`, `-v`, `status --item --fresh`, `status --item --compare`, `status --summary --fresh`, `queue --fresh`, `queue --compare`, the `cache` and `due` fields; the gate's state files it reads exist at run time: `tick.json`, `handed.json`

It changes `shipmill items show N`, `shipmill status --item N`, `shipmill queue` and `shipmill
status --summary` (`src/shipmill/cli.py`, `src/shipmill/item_status.py`, `src/shipmill/status.py`,
`src/shipmill/status_summary.py`, `src/shipmill/item_records.py`) to read through spec 158's read
path (`model.ItemSource`, `src/shipmill/item_cache.py`), to compute their answers in one place
(`src/shipmill/items_show.py`, `model.derive`, `model.chain`, `src/shipmill/start.py`), and to
print them through one generic presenter (`src/shipmill/present.py`) by the output model's
declarations (`src/shipmill/views.py`). It leaves the gate's tick and its
listing (`src/shipmill/gate.py`, `src/shipmill/walk.py`, `shipmill gate --dry-run --walk`), the
merge (`src/shipmill/merge_gate.py`, `src/shipmill/scripts/pr_gate.py`) and the lifecycle moves
(`src/shipmill/moves.py`) as they are, changes no skill (`skills/`), and writes nothing on
GitHub.

### 1. One answer per command, computed in one place

Each of the four commands builds one typed answer, and nothing anywhere else computes what it
prints (D-201). The answers are the model's (D-195), since the readers build them and the
presenter and every caller see them:

- `model.ItemAnswer`, one item: what it is (its `model.ItemRef`, kind, title, open or closed,
  bucket and state), who holds it (`holder`, placed through its chain), what is needed (`needs`:
  the step that clears it, named as `clears` names it today) and by when (`due`, below), then its
  detail: `own`, `chain`, `root`, `conditions`, the walk reading (`walk`, `reason`, `until`,
  `session`, `walk_error`), `verdict` and `verdict_error`, `zone`, `start`, `blocks`, `unread`,
  `unknown`, `facts`, `checkout` and `cache` (`read_at`, `walked_at`, `listed_at`, `fresh`,
  `read_only`)
- `model.ListingAnswer`, every open item of a repo: one `model.ItemAnswer` each, in holder order
  or the walk's tier order (`--view tier`), and `cache`
- `model.SummaryAnswer`, the summary: what `status_summary.summarize` gives today, built from a
  `model.ListingAnswer` and the gate's state, and `cache`

`due` is the time the item's next step is due, from its derived reading alone: a question's
answer-by, a veto window's close, a hand's retry, a walk reading's `until`, the earliest that
applies; null when none does.

They are built by:

- `items_show.answer(source, ref, gate, rules, now, max_age)`: N's drill and derivation of spec
  158 section 5 (`items_show.show` today), giving N's `model.ItemAnswer`. Its `start` is the start
  predicate's answer (spec 130), computed by `src/shipmill/start.py`'s clauses over the derived
  readings of the repo's open set (the `wip` clause's in-progress issues, the `questions` clause's
  items waiting on the maintainer), so it reads the open set as `items_show.listing` does; no
  clause is computed a second way
- `items_show.listing(source, repo, gate, rules, now, max_age)`: the same over every open item the
  repo's list read names, each derived with `model.derive` from its facts, the gate's state and
  the clock, and placed through `model.chain` over all of them
- the rules are those `items show` derives with today (`_item_rules_of` in `src/shipmill/cli.py`:
  the resolved roles, the App's bot login, `[agents] parked_days`, `retry_hours`, `[product]`
  home), and the gate's state is the last tick's `tick.json` and `handed.json` in the state folder
  the command reads (`items_show.gate_record`)

So:

- **`status --item N`** (an open issue or pull request) and **`items show N`** both print N's
  `model.ItemAnswer`: one answer, so `items show` is now the same command under spec 158's name,
  keeping its `-R`, and its `schema` 1 output goes (spec 158 promised it no compatibility)
- **`queue`** prints `model.ListingAnswer`. It still reads the state folder of this host's gate
  job's checkout for the repo when there is one, else the checkout it is given (S-141-7), so it
  reads that gate's hands and walk readings. It is no longer an alias of the walk: it starts no
  `gate` process
- **`status --summary`** prints `model.SummaryAnswer`, beside the gate's state files and the
  landed read (section 3)

### 2. Presentation computes nothing

Output has its own model beside the data model, and a renderer that knows no field:

- **The data model** (`model.ItemAnswer`, `model.ListingAnswer`, `model.SummaryAnswer`) is flat
  and knows nothing of output: no field order, label or text selection is declared on it
- **The output model**, `src/shipmill/views.py`, declares one `views.View` per answer type: the
  answer type it presents and `text`, the names of the fields text shows by default, in their
  order. It holds `views.ITEM = View(model.ItemAnswer, text=("ref", "kind", "title", "state",
  "holder", "needs", "due"))`, `views.LISTING` (each item by `views.ITEM`, grouped by holder as
  today) and `views.SUMMARY`. Every output declaration lives in this one file: no command and no
  renderer holds a list of fields
- **The renderer**, `src/shipmill/present.py`, is generic. `present.json_of(answer)` serializes
  every field of the answer, named as the answer names it, nothing added, dropped or renamed.
  `present.text_of(answer, view)` prints one labelled line for each field `view.text` names, from
  that field's value alone, and under `-v` one for every field. It has no other formatting logic,
  so no text line exists without a JSON field behind it
- **`status --item --json`** stays `schema` 2: `model.ItemAnswer`'s fields carry every key it has
  today under the same names and types (S-141-11, S-149-5, S-130-15, S-131-8); the new fields
  (`needs`, `due`, `blocks`, `unread`, `unknown`, `facts`, `cache`) are added keys, none removed
  or renamed
- **The format:** JSON when stdout is not a terminal (an agent, a script, a pipe), text when it is;
  `--json` forces JSON and `--text` forces text, and the two are refused together. A person piping
  to `grep` passes `--text`. The skills run their commands with stdout captured, so they now get
  JSON with no text change; a skill line that quotes a command's text reads the same fields from
  its JSON
- the exit codes stay: 0 for an answer, 1 when the cache can't open at all (S-158-12), 2 for a
  missing item or a bad argument

### 3. What stays a live read

The cache answers what an item's facts decide. A decision that a write depends on, or that the
cache doesn't hold, is read live:

- **A pull request's verdict.** `status --item N` for an open pull request takes spec 159's stored
  verdict (`model.VerdictStore.get`) when its key matches the pull request's current key, else
  runs `pr_gate.py` on N alone, which records its verdict (spec 159, section 4). `queue` and
  `status --summary` run no `pr_gate.py` without `--fresh`: each pull request's answer carries the
  stored verdict whose key matches, else `verdict` null and `verdict_error` `not judged at
  <sha7>: shipmill status --item <N> judges it`. Until spec 159's store is built, no key matches,
  so `status --item` judges N on every call and `queue` prints no verdict
- **The release hold.** Whether a `shipmill-hold` issue is open (D-15), which lowers the land level
  and holds the start predicate, is read live on every call, one list read of the open issues with
  that label, never served from the cache's kept answers: a hold opened a minute ago holds
  `start.holds` on the next call. D-196's hour stands for the other repo reads
- **The merge** runs `pr_gate.py` fresh on the head it merges and never reads the cache or a
  stored verdict (spec 055, D-194); unchanged
- **A lifecycle move** reads what it needs before its write fresh and nothing after it (D-192);
  unchanged
- **The gate's real tick** reads GitHub and walks as before (D-58, D-87, D-154), and writes no
  row (S-158-8): its walk decides hands and launches, and this spec reads its result, never
  replaces it
- **A closed item** under `status --item N` reads its closer and the release tags that carry its
  fix live, as today (#2001), into its `model.ItemAnswer`: a closed item isn't in the open set
- **A goal** under `status --item G-n` (spec 106) reads and prints as today
- **The host's own state**: the checkout's config, git, the launchd job, the gate's state files
  and, for `status --summary`, the default branch's last landed pull request and the no-tick read
  (S-091-10), as today

### 4. Freshness

Each command asks the read path for the items it answers with two bounds:

- `list_age`, the oldest the repo's list read may be: **0** for the command's own repo, so every
  call runs that repo's list read first (one paged GraphQL query, spec 123, 100 items a page),
  which deletes every row whose `updatedAt`, head or check rollup moved (S-158-3, S-158-27); and
  `item_cache.ANSWER_AGE` (one hour, D-196) for another repo a drill reaches (S-158-28). These
  commands answer what a session acts on (a build's start, a landing), so a comment, a push or a
  finished check is seen on the next call, not after `cache_days`. `model.ItemSource.read` gains
  `list_age`, which defaults to its `max_age`
- `max_age`, the oldest a row may be: `[agents] cache_days` (S-158-19). A row the list read
  didn't delete holds facts GitHub hasn't moved since, so it is kept for that long
- the triage rules' repo reads (tags, decided pull requests, the direction's history) are served
  from the cache's answers for at most `ANSWER_AGE` and read again after (D-196); the hold read
  is not one of them (section 3)
- time-bound states (a hand past `retry_hours`, a parked issue, a veto window, a walk reading's
  `until`) are derived with the reader's clock (S-158-20)
- the walk readings are the last tick's: an item that tick walked carries its `walk`, `reason`,
  `until` and `session`; one it didn't, or with no tick recorded, carries `walk` null and
  `walk_error` `not walked by the last tick` (with its time) or `no tick recorded`, and its holder
  is its own (`model.waiting_holder`) placed through its chain

`--fresh`, on each of the four commands, reads every item the command answers again from GitHub
(`max_age` 0), serves no kept answer, and judges with `pr_gate.py` every open pull request it
answers a verdict for: N alone for `status --item` and `items show`, every open one for `queue`.
`status --summary --fresh` judges none, as its answer holds no verdict.

### 5. Parity is tested on the answer

Parity is proved on the answer, not by setting two outputs side by side: on a fixture of every
item state (a stand-in repo whose open items cover every triage state of `triage_states`, every
walk status, `PLAN_OPEN`, `LEGACY`, `UNREAD`, a chain through a closed blocker and through another
repo's item, and a pull request with each verdict word), each item's `model.ItemAnswer` from the
cache has, in every field `status --item --json` carries today, the value the walk path gave on
the same GitHub answers and tick files before this spec; for `queue`, each item's answer in
`model.ListingAnswer` the same, but a pull request's `verdict` and `verdict_error`; and
`model.SummaryAnswer` every field `status --summary --json` had.

### 6. The old walk

- `shipmill gate --dry-run --walk` stays: it is the gate's own listing, and the real tick walks as
  before. `queue` is no longer its alias (D-200 supersedes that part of D-190); a person who wants
  the walk's listing runs it by name
- `status --item N --compare` (and `items show N --compare`) and `queue --compare` run that
  listing (`gate --dry-run --walk --json`, with a 180 s timeout) beside the answer and add a
  `compare` field: one entry per field of `holder`, `own`, `chain`, `root`, `clears` and `walk`
  where the two disagree on an item, or `same`; a listing that fails or times out gives `unread:
  <why>` and the command exits 0. `--compare` is kept for one release after the one that ships
  this spec, then removed by its own issue
- the code that only the old paths ran is deleted in the last build pull request: `status
  --item`'s `watch_state.py` read and its `_item_walk` listing run, its record assembly
  (`WALK_DROPS`, `WALK_KEYS`, `PLACING_KEYS`), `_queue_gate`'s alias and `_listing_argv` (but for
  `--compare`), `status --summary`'s `_read_open`, and `items_show.Shown`'s own text and record

### 7. Speed and calls

On shipmill/shipmill with at least 14 open pull requests, measured as S-158-26 measured (a
logging `gh` first on `PATH`), with the cache's rows and answers within their bounds and each
pull request's verdict stored at its current head:

- `status --item N` makes one list read (a query per 100 open items), the hold read, and no read
  per open item, runs no `gate` process, and runs `pr_gate.py` only on N and only when no stored
  verdict matches; it answers within 10 s (103 s before)
- `queue` makes one list read, the hold read and the full reads of the rows it deleted, and runs
  no `pr_gate.py`; it answers within 15 s
- `status --summary` makes one list read, the hold read and the landed read, and answers within
  10 s
- on an empty cache each command reads every item it answers once, in full, which spends no more
  GitHub calls than the walk path spent on the same repo, and the next call is warm

The counts and times are written into this spec's Verification. None of the commands runs a
subprocess without a timeout: only `--compare` runs one, bounded at 180 s.

### 8. Release

The switch ships on its own schedule, possibly in spec 160's release: it is not part of spec
160's hold (shipmill/shipmill#2965) and needs no hold of its own. Its pull requests merge only
after spec 160 part 4 (shipmill/shipmill#2961) has merged, so the parity fixture reads with the
readers the release carries, and part 4's retirement of legacy parsers in
`src/shipmill/item_status.py`, `src/shipmill/status.py` and `src/shipmill/walk.py` lands before
this spec rewires or deletes those paths; while the lanes are held, a merged pull request of this
spec goes out in that release like any other. Its `queue` pull request also merges after spec
159's store (shipmill/shipmill#2918), without which `queue` prints no verdict.

### 9. The build, in three pull requests

1. The answers and the presenter, and `status --item` and `items show` on the cache:
   `model.ItemAnswer`, `src/shipmill/views.py` with `views.ITEM`, `src/shipmill/present.py`, the
   format choice, `-v`, `items_show.answer` and
   `items_show.listing`, `model.ItemSource.read`'s `list_age`, the live hold read, `--fresh` and
   `--compare`. S-161-1 to S-161-9, S-161-15, S-161-19 to S-161-23
2. `queue` and `status --summary` on the cache as `model.ListingAnswer` and
   `model.SummaryAnswer` with `views.LISTING` and `views.SUMMARY`, with `--fresh` and `queue
   --compare`, after shipmill/shipmill#2918.
   S-161-10 to S-161-14, S-161-16
3. The old paths' code deleted, and the measurement. S-161-17, S-161-18

## Acceptance criteria

`status --item N` and `items show N`:

- S-161-1: `status --item N` on an open item reads through `model.ItemSource` with `list_age` 0
  for its repo and `max_age` of `[agents] cache_days`, runs no `gate` process and no
  `watch_state.py`, and on a warm stand-in repo of 14 open pull requests makes one list query, the
  hold read and no read per open item
- S-161-2: on the fixture of every item state (section 5), each item's `model.ItemAnswer` from the
  cache has, in every field `status --item --json` carried before this spec, the walk path's value
  on the same GitHub answers and tick files, and `status --item N --json` prints `schema` 2 with
  every one of those keys
- S-161-3: `status --item N` and `items show N` print the same answer on the same cache, in either
  format
- S-161-4: the answer's `start` is `src/shipmill/start.py`'s answer over the derived readings of
  the repo's open set: on a fixture at the `wip` limit and one at the `questions` limit, a
  candidate's `start.holds` names that clause, its holder and what clears it, as the walk path's
  did
- S-161-5: for an open pull request whose stored verdict's key matches, `status --item N` carries
  that verdict and runs no `pr_gate.py`; with no matching key it runs `pr_gate.py` on N alone and
  carries its verdict
- S-161-6: a comment, a push or a finished check run on N since the last call moves the list read's
  `updatedAt`, head or rollup, and the next `status --item N` reads N again and answers the new
  state with no `--fresh`
- S-161-7: an item the last tick didn't walk carries `walk` null and `walk_error` `not walked by
  the last tick` with its time, and with no `tick.json` `no tick recorded`; its holder is its own
  placed through its chain
- S-161-8: `status --item N --fresh` reads N and its drill with `max_age` 0, serves no kept
  answer, and for a pull request runs `pr_gate.py` on N whatever is stored
- S-161-9: `status --item N --compare` runs `gate --dry-run --walk --json` with a 180 s timeout and
  adds a `compare` field with an entry per disagreeing field or `same`; on a listing that fails or
  times out the field reads `unread: <why>` and the command exits 0

`queue` and `status --summary`:

- S-161-10: `queue` starts no `gate` process and no `pr_gate.py`, reads the state folder of this
  host's gate job's checkout for the repo when there is one, else its own checkout's, and on a
  warm stand-in repo of 14 open pull requests makes one list query, the hold read and no read per
  open item
- S-161-11: on the fixture of every item state, each item's answer in `queue`'s
  `model.ListingAnswer` has the walk path's value in every field `gate --dry-run --walk --json`
  carried for it, but a pull request's `verdict` and `verdict_error`; `--view tier` orders as the
  walk's tiers do
- S-161-12: in `queue`, a pull request with a matching stored verdict carries it; one without
  carries `verdict` null and `verdict_error` `not judged at <sha7>: shipmill status --item <N>
  judges it`; `queue --fresh` reads every open item again and runs `pr_gate.py` on every open pull
  request
- S-161-13: `status --summary` reads through `model.ItemSource` with `list_age` 0, runs no
  `watch_state.py` or `triage_state.py`, and on the fixture of every item state its
  `model.SummaryAnswer` has every field `status --summary --json` had before this spec, with the
  same values; `--fresh` reads every open item again
- S-161-14: `queue --compare` adds a `compare` field with an entry per item and field where the
  answer and the walk's listing disagree, or `same`

The read path and the one place of computation:

- S-161-15: `model.ItemSource.read(refs, *, max_age, list_age)` runs a repo's list read when its
  `listed_at` is older than `list_age`, which defaults to `max_age`; a drill reaching another repo
  relists it when older than `item_cache.ANSWER_AGE`
- S-161-16: an AST check finds that the four commands reach their answers through
  `items_show.answer` or `items_show.listing` alone, that no module but `src/shipmill/start.py`
  computes a start predicate clause, and that `src/shipmill/present.py` imports no module that
  reads GitHub, the cache or the clock and names no field of any answer

The old paths and the saving:

- S-161-17: `_item_walk`, `_queue_gate`, `_read_open`, `WALK_DROPS`, `WALK_KEYS` and
  `PLACING_KEYS` are gone from `src/shipmill/cli.py`, no command but `gate` and a `--compare` starts
  `gate --dry-run --walk`, and `shipmill gate --dry-run --walk` prints what it printed before this
  spec
- S-161-18: on shipmill/shipmill, warm, with at least 14 open pull requests, a recorded count and
  time show `status --item N` at most one list read, the hold read and no read per open item
  within 10 s, `queue` within 15 s, and `status --summary` within 10 s; on an empty cache each
  spends no more calls than the walk path did; the numbers are written into Verification

Presentation:

- S-161-19: for each of the four commands, `--json` prints `present.json_of` of its answer, every
  field of the answer's type present and none added, and `status --item --json` keeps `schema` 2
  with every key it had
- S-161-20: an integrity test finds that every name in every `views.View`'s `text` is a field of
  that View's answer type, that each of the four commands prints through a View declared in
  `src/shipmill/views.py`, and that no module but `src/shipmill/views.py` declares a list of an
  answer's fields for output
- S-161-21: for each of the four commands, text prints one labelled line per field its View's
  `text` names, in that order, from that field's value alone, and `-v` one line per field of the
  answer; `views.ITEM.text` is `ref`, `kind`, `title`, `state`, `holder`, `needs`, `due`
- S-161-22: with stdout not a terminal, each of the four commands prints JSON; on a terminal,
  text; `--json` and `--text` force their format, and both together exit 2
- S-161-23: with a `shipmill-hold` issue opened after the cache's kept answers were read, the next
  `status --item N` of a build candidate carries the hold in `start.holds`, the hold read made live
  with no `--fresh`

## Out of scope

- Rewriting the skills to call `items show` (option 2): declined on 2026-12-16; the skills keep
  calling `status --item`, `queue` and `status --summary`
- The other read commands (`status` without `--item` or `--summary`, `status --item G-n`,
  `history`, `states`, `factory`, `gate --dry-run`): D-201 applies to each when it is next
  touched, not here
- `shipmill items list` and `shipmill items summary` (spec 158 section 7): `queue` and `status
  --summary` are those readers now, under their own names
- The gate's tick as the cache's writer (spec 158 section 4): the tick still reads GitHub and writes
  no row; when it becomes a writer, these commands get warmer rows with no change here
- `pr_gate.py`, `triage_state.py` and `chains.py` reading through the read path (after
  shipmill/shipmill#2879)
- Removing `--compare`: its own issue, a release after this ships

## Decisions relied on

- D-190
- D-191
- D-193
- D-194
- D-195
- D-196
- D-200
- D-201

## Issues

- shipmill/shipmill#3046: S-161-1, S-161-2, S-161-3, S-161-4, S-161-5, S-161-6, S-161-7, S-161-8, S-161-9, S-161-15, S-161-19, S-161-20, S-161-21, S-161-22, S-161-23
- shipmill/shipmill#3047: S-161-10, S-161-11, S-161-12, S-161-13, S-161-14, S-161-16
- shipmill/shipmill#3048: S-161-17, S-161-18

## Verification
