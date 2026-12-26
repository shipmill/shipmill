# S-158: The item cache holds GitHub's facts, and shipmill items show reads one item from it

status: built
serves: G-23, G-15

## Problem

Every reader of an item's state reads it from GitHub on its own, and computes it again: the
gate's tick reads every tier, `status --item` runs the gate's whole dry-run walk to print one
item (spec 141, D-190), `queue` runs the same walk, `status --summary` runs spec 123's list
read and its own records, and the sessions and the skill scripts (`triage_state.py`,
`pr_gate.py`, `chains.py`) read again what the tick read seconds before. So one fact has as
many copies as readers, each as fresh as its own read, which G-23 (shipmill/shipmill#2363:
every fact the gate starts work from has one source, read alike by the gate, the skills and
`status`) sets out to end; and each copy costs its own GitHub reads, which G-15 caps.

The cost showed first in `status --item`: its walk took 103 s for 14 open pull requests on
shipmill/shipmill on 2026-12-15, with no timeout of its own, and a lifecycle move whose state
line ran it timed out after its 180 s (shipmill/shipmill#2898, shipmill/shipmill#2889). The
moves stopped reading state in shipmill/shipmill#2906; `status --item` still pays a read per
open item to answer a question about one.

The design worked out with the maintainer on shipmill/shipmill#2889 makes one item cache the
source every reader takes an item's facts from: one row per item holding the facts GitHub holds
about it, and nothing derived. Who holds an item, its triage state and its chain are a
deterministic function of those facts, the rules in code, the clock, and the gate's own record
of what it handed; so every reader derives them on read, with the code it runs, from the same
facts (`model.Item`, `model.Reading`, `model.waiting_holder`, `model.chain`, `model.next_of`,
spec 149). The cache is a cache of the forge (N-2) that every full read of an item fills and
refreshes (the gate's tick joins as a writer in a later step); the gate's own state stays apart, in its own files. Sharing the facts and the per-item rules,
not the walk's traversal, keeps D-190's reason (#2407): two readers of the same facts with the
same code can't name different holders, and a reader on another shipmill version derives with
its own rules rather than reading another version's result.

The cache is built as a second version beside the commands it may replace, with no
compatibility with them: the maintainer chose to start with one new command, `shipmill items
show N`, which answers what `status --item N` answers, and to decide after testing the two side
by side which side changes. `status --item`, `queue` and `status --summary` keep working as they
do, through the walk (D-190), until that decision.

## Behaviour

Adds: `src/shipmill/item_cache.py`, `items-v<N>.db`, `model.ItemFacts`, `model.derive`, `--fresh`, `--compare`, `cache:`, `[agents] cache_days`, `model.Known`, `Item.facts`, `model.ItemSource`, `model.LinkKind`, `model.GoalRef`, `Done.touched`, `operations.settle`; the gate's state files it reads exist at run time: `tick.json`, `handed.json`, `listed.json`

This adds the cache (`src/shipmill/item_cache.py`) and its first reader, `shipmill items show`
(`src/shipmill/cli.py`); leaves the gate's tick (`src/shipmill/gate.py`, `src/shipmill/walk.py`)
as it is, a writer only in a later step; and has the list read (`src/shipmill/item_list.py`),
the triage, chains and pull request reads (`src/shipmill/state/triage.py`,
`src/shipmill/triage_states.py`, `src/shipmill/item_links.py`, `src/shipmill/scripts/pr_gate.py`)
and the operations (`src/shipmill/operations.py`, `src/shipmill/moves.py`) keep it fresh. It
changes none of `shipmill status --item`, `shipmill queue` and `shipmill status --summary`
(`src/shipmill/item_status.py`, `src/shipmill/status.py`, `src/shipmill/status_summary.py`), and
writes nothing on GitHub.

### Layers

The cache is built in the Foundation's layers (shipmill/shipmill#2646, `docs/domain-inventory.md`,
Layers), so it adds a reader of the model, not a second model:

- **The model** keeps every rule, and the cache keeps none of their results. The model declares
  `model.ItemFacts`, one item's facts as GitHub holds them (section 1), and `model.derive`, which
  turns the facts of a set of items, the gate's own state and the time into their
  `model.Reading`s with the code that computes them today: `model.py` (`waiting_holder`,
  `chain`, `placed`, `next_of`), `triage_states` (spec 127) and the walk's rules. It declares the
  read path's interface, `model.ItemSource`, and its answer, `model.Known` (section 3). Spec
  146's rule stands: the model imports nothing that reads GitHub, git or the host, so `model.py`
  imports neither `item_cache` nor `sqlite3`
- **An adapter**, `src/shipmill/item_cache.py`, implements `model.ItemSource` over SQLite: it
  reads GitHub through the existing reads, writes the host's disk, and holds no rule of its
  own. Its codec between `model.ItemFacts` and a row is part of it, since no module outside the
  cache sees a row
- **The operations** delete the rows of what they wrote through spec 143's shared path
  (section 2), not in each command
- **The reconciler**, the gate's tick, writes no row in this spec (section 4). What it decides
  (its hands, claims and walk readings) is its own state, kept in its own files (`handed.json`,
  `tick.json`), never in the cache, and readers take it from there
- **The policy**, `[agents] cache_days` (section 3), is read from `.github/shipmill.toml` by
  `src/shipmill/agents.py` and never written by the code that acts
- **The readers**, `shipmill items show` now and every later reader, take a `model.ItemSource`
  and never import `item_cache` or `sqlite3`; the CLI's entry point alone builds the SQLite
  adapter and hands it to them, and tests hand them a fake

### What is the model's and what is the cache's

The rule that places each concept: a concept any module outside the cache sees is the model's
(or, for a move, the operations', for a setting, the policy's), declared once in the Foundation;
a concept only the cache sees stays inside the adapter.

| Concept | Seen outside the cache by | Place |
|---|---|---|
| `model.ItemFacts`, an item's facts | `model.derive`, the triage read's rule (S-158-6), `items show`'s JSON | the model, as `Item.facts` (below) |
| `model.LinkKind`, the relations between items | `items show`'s drill and output, `model.chain` through the relations | the model; the first part of the inventory's Part 5 step 6 (Wait) |
| The types of the markers the facts carry: a triage verdict, a question and its answer, a decision note, a claim, a hand-off's step, a hold's references | `model.derive`, which derives the state from them | the model: each one this spec finds outside it moves into it here, with no second declaration |
| `model.GoalRef` | the facts, `model.derive`, `items show`'s JSON | the model, moved from `item_status.GoalRef` |
| `model.ItemSource`, `model.derive` | every reader | the model |
| `model.Known`, facts with their `read_at`, and a repo's `listed_at` | the `cache:` line and `items show`'s JSON | the model, as the read path's answer |
| `Done.touched`, `operations.settle` | every operation | the operations (spec 143) |
| `[agents] cache_days` | every reader | the policy (`src/shipmill/agents.py`) |
| The tables `items`, `links`, `lists`, `forgotten` and `meta`, the schema version `<N>`, the columns, the tombstones, the codec, WAL, `busy_timeout`, the read-only mode | nothing outside the cache | the adapter, `src/shipmill/item_cache.py` |

`Item.facts`: `model.Item` holds its `model.ItemFacts` as `facts` and adds only what is derived
from them (`holder`, `why`, `clears`, `conditions`, `state`, `note`, `row`, `tier`), as spec
149's `model.Reading` holds its `Item` and declares none of its fields. The fields `Item` keeps
today that are facts (`number`, `kind`, `title`, `waits_on`, `parent`, `since`) move into
`ItemFacts`, so no field is declared twice; a reader reaches them through `Item.facts`. This is
the inventory's Part 4 (fields every item declaration repeats) for the item record.

The build adds `item_cache` (Adapter) to the inventory's "Where each module sits" table, and
`model.LinkKind` and `model.ItemFacts` to its Part 1, `LinkKind` as the first part of Part 5
step 6 (Wait).

### The links are the record's relations, not a wait's forms

A wait has several source forms today (`docs/domain-inventory.md` 2.7, `docs/state-model.md`
Part 3: the native blocked-by relation, a `Depends on` line, a sub-issue, a spec pull request's
first line), and Part 5 step 6 of the inventory is to settle which source a wait is read from.
The cache must not declare those forms a sixth time. So this spec moves the link concept into
`model.py` as the relations the open item record already carries, whatever form filled them, and
builds on step 6 rather than waiting for it:

- `model.LinkKind` has four values, each one relation field of `model.ItemFacts`: `waits_on`
  (the items it waits on, whatever form GitHub holds the wait in), `parent`, `child` (the
  reverse of a child's `parent`), and `closes` (the pull requests that close an issue, which
  `item_links` reads today)
- A `links` row is derived from those fields alone by the adapter's codec. Which source forms fill
  `waits_on` stays the reads' concern until step 6 moves it into the model; when it does, the
  cache follows with no change of its own

### 1. The item cache

`items-v<N>.db` is one SQLite database in the gate's state folder, `<git common dir>/shipmill`,
which every worktree of the clone shares, so the gate, its sessions and `status` on one host
read one copy. `<N>` is the cache's schema version, a constant of `src/shipmill/item_cache.py`
starting at 1: the gate and the sessions often run different shipmill versions, and each
version reads and writes its own file rather than rebuilding a shared one.

It is opened in WAL mode with a `busy_timeout` of 5 s; every write is one short `BEGIN
IMMEDIATE` transaction. It holds three tables:

- `items`: one row per item, keyed by its `model.ItemRef` (spec 153) in that type's one string
  form, `owner/repo#N`, holding its `model.ItemFacts`: flat columns for what readers select on,
  each written from and read back into the model's type (`kind` as `model.Kind`, `open`,
  `title`, `updated_at` and `closed_at` as GitHub gave them, `goal` as `model.GoalRef`, which
  this spec moves from `item_status.GoalRef` into `model.py`, from its `Serves: G-n` line,
  `project` its project or opportunity as an `ItemRef`, and `read_at`), and `facts`, the rest of
  the record: its labels (`model.LabelName`), its author's association, the markers its
  comments carry as the reads parse them today (the newest triage verdict with its author and
  time, an open question with its zone and time, a hand-off's step, a claim, a hold sentence's
  references, a decision note), and for a pull request its head (`headRefOid`), base, draft,
  merge state and the state of its head's check rollup.
  Never a body or a comment's text
- `links`: `src`, `dst`, `kind`, one row per relation of an item's facts, `src` and `dst`
  `model.ItemRef`s in their string form and `kind` a `model.LinkKind` (above), indexed on
  `(src, kind)` and on `(dst, kind)`, so what N waits on and what waits on N are both lookups
- `lists`: one row per repo the cache holds items of, with its `listed_at` (the start, less
  `CURSOR_OVERLAP`, of the last list read of that repo that refreshed the cache)
- `forgotten`: one tombstone per row an operation deleted, its `ItemRef` and the time it was
  deleted, kept as S-158-29 says
- `meta`: `schema`

The adapter's codec, inside `src/shipmill/item_cache.py`, turns a `model.ItemFacts` into an
`items` row and its `links` rows, and a row back into the same `model.ItemFacts`, parsing every
column with its type's own parser and refusing a value the type refuses. No other module reads or
writes a column.

A row holds facts only: nothing it holds depends on shipmill's rules, the trust flags (D-16),
the clock or the gate's state. The triage state, the holder, the chain, whether an author is
trusted and whether a time-bound state has lapsed are derived on read by `model.derive` with the
reader's own code and clock, so a gate and a session on different versions share the facts and
each derives with its own rules. What a fact record holds, and how a read extracts a marker from
a comment, is the schema: a change to either raises `<N>`, so no version reads a fact another
extracted differently. A reader that needs an item's text (a move before its write, `pr_gate.py`
at a merge) reads it fresh, since a cached copy can't make a write correct.

Which text a read counts as shipmill's own, and so which markers and `item depends=` pairs its
facts and links hold, depends on the `--bot-login` it read with (D-62). An `items` row records
that login (folded, its `[bot]` suffix kept, or none) and `item_cache.EXTRACTION`, the version of
how a read extracts facts, raised by an extraction change the schema's fingerprint can't see. A
reader serves only a row of its own login and version and reads any other again, as a missing
one; its drill follows only such rows' links. The recorded login is no trust verdict (D-210): the
reader still derives trust with its own rules.

The cache is a cache of the forge (N-2): GitHub stays the source, nothing is written to it
that GitHub doesn't hold, and deleting the file loses nothing a read can't rebuild. A closed
item's row is kept only while an open item's row links to it; another repo's item keeps its
row, read the same way, under its own `owner/repo#N`.

### 2. Stale is deleted, missing is read

A signal that a row may be stale deletes it at once, and a reader that finds no row reads the
item. Time bounds a row only where no signal reaches it (section 3):

- **An operation's write** deletes the rows of the items it wrote on, through spec 143's
  shared path: every operation's `Done` names the items it wrote on (`Done.touched`, a tuple of
  `model.ItemRef`, required), and `operations.settle(done, items)` calls the source's `forget`
  on them. The adapters that run an operation (the CLI, `shipmill gh`'s routes, the gate's
  in-process calls) run `settle` on every `Done` they get, so an operation added later deletes
  its rows without a line of its own. A lifecycle move is one such operation, and reads nothing
  after its writes (shipmill/shipmill#2906)
  Amended in #3187 (D-217): an operation's write updates the rows it can in place from what it
  wrote, and drops only the rest (section 11)
- **The list read** (`src/shipmill/item_list.py`, spec 123: every open item's `updatedAt` and
  blocked-by relations, one paged query, and for a pull request its `headRefOid` and its head's
  check rollup state, which this spec adds to `PULL_NODES`) deletes every row whose
  `updated_at` differs from the list's, a pull request's row whose head or check rollup state
  differs (a push or a finished CI run moves no `updatedAt`), the rows of items its repo's
  `listed_at` set held open that the list no longer names, and the rows of open issues one of
  whose blockers closed at or after that `listed_at`; it writes the repo's `listed_at` and drops
  its old tombstones as S-158-29 says
- **Another repo's rows** are refreshed the same way: a reader whose drill reaches an item of
  another repo runs that repo's list read when its `listed_at` is older than `max_age`, one query
  per repo, so a change of holder or state in a linked repo is seen as soon as in this one
- **A schema the file doesn't carry** deletes the file, which the next reader creates empty
- **A missing row** is read from GitHub by the one read path below, and written

Some states change with the clock alone while GitHub shows nothing new: a hand past
`retry_hours`, an idle subject past `idle_days`, a parked issue past `parked_days`, a veto
window that closes, a walk reading's `until`. None of them is in a row: `model.derive` applies
each with the reader's clock, so a row read a week ago gives today's state without a read.

A slow reader can't write back a row it read before an operation deleted it: a write is refused
when the row's `updated_at` is older than the stored row's, or when the item has a tombstone
deleted after the write's read began. Both checks run inside the write's transaction, with no
lock beyond SQLite's own.

### 3. The one read path: item N, no older than T

`model.ItemSource` is a Protocol the model declares, the one way a package module asks for
items' facts: `read(refs, *, max_age)`, a `model.Known` (the item's `model.ItemFacts` and their
`read_at`) for each of those `model.ItemRef`s no older than `max_age`; `listed_at(repo)`, the time
of that repo's last list read, or none; and `forget(refs)`, which drops them. `item_cache.Cache` implements it over
SQLite; tests use an in-memory fake. Its `read`:

1. for each repo of the refs asked, when that repo's `listed_at` is older than `max_age`, it runs
   that repo's list read first (section 2), so every row it returns is no older than `max_age` as
   far as `updatedAt`, a pull request's head and its checks can tell
2. it treats as missing a row read longer than `max_age` ago (`read_at`)
3. it returns each row there is; for each missing row it reads the item from GitHub in full (its
   triage read's facts for an issue, its list and detail reads for a pull request, another
   repo's item by the same reads against that repo), writes its facts and links in one
   transaction, and returns them

A reader then derives what it prints with `model.derive` over the facts it got. Every reader of
the cache reads through this path, so a missing or too old row is always read from GitHub: no
command prints from the cache alone.

`max_age` 0 is a fresh read: the rows asked for are deleted and read again. A reader that
states no `max_age` takes the repo's `[agents] cache_days` in `.github/shipmill.toml`, an
integer from 1 to the config's day bound, 7 by default (`src/shipmill/agents.py`); `items show`
takes it. The maintainer chose a week on this spec's pull request: some repos
don't change for months, and a short age would make every reader read them again for nothing.
The week is only an upper bound: an operation's write deletes its rows at once (section 2), and
a reader's own list read (step 1) deletes every row a change signal reaches. That list read runs
only when the repo's `listed_at` is older than `max_age`, and while no tick writes the cache
(section 4) no other list read refreshes it, so a reader may print a state up to `cache_days`
old, with its age on the `cache:` line; `--fresh` reads it again. The review on this spec's pull
request proposed a separate bound of minutes for the list read; the maintainer kept one bound of
a week, and kept it when the tick's writing moved to a later step.

Every full read of an item by the reads this spec names writes its row: the in-process
triage read (`src/shipmill/state/triage.py`), `chains.py`'s reads in
`src/shipmill/item_links.py`, and `pr_gate.py`'s read of a pull request at a merge each write
the facts of the items they read in full. An item is read in full when the read holds its
labels, relations and comments; `chains.py`'s reads hold no comments, so they write no row until
their query grows, which would cost GitHub reads (G-15) and is not this spec's to add (#2919).
To do so the triage read is split in two: its reading of an item's labels, relations and comments into `model.ItemFacts` (an adapter's work), and its
state rule over those facts (`triage_states`, the model). Until those readers move onto the read
path (Out of scope), they keep making their own reads and only write.

#2915 builds the triage read's rule over facts in slices: #2919 the gate, #2920 an issue's pull
requests, #2921 its holds, #2922 a person's item and its decisions (a relay bound to its
questions), #2923 the cross-issue context, and #2924 the production `model.Rules`, which proves
S-158-6 and S-158-22 and closes #2915.

A relay's remark is bound to its questions when its facts are extracted: it carries, for each
question remark before it, the reason `relay_refusal` refuses it against that question (`format`,
`zone`) or none (D-93). Which question it answers depends on the reader's `--bot-login`, so it
stays the reader's rule (D-16); the facts keep no option's or answer's words (S-158-2).

### 4. The gate's tick: its own state now, a writer later

In this spec the tick writes no row and reads none: it reads GitHub, decides and writes
`tick.json`, `listed.json` and `handed.json` as it does today. What readers take from it is its
own state, apart from the cache: its hands and claims in `handed.json`, and its walk readings
(`walk`, `reason`, `until`, `clause`, `session`) in `tick.json`'s `items` as spec 149 writes
them, with the tick's time, as the gate's state `model.derive` combines with the facts.

The tick becomes the cache's writer in a later step (section 7): its list read would refresh the
cache and keep `listed_at` within minutes, and its tier reads would write the facts they read,
with no change to what it decides.

Amended in #3187 (D-217): a real tick keeps its own list read as the repo's kept listing
(section 11, The gate's tick), so the listing is written by the gate as well as by `items show`.
The rest of this section stands

### 5. `shipmill items show N` drills from N

`shipmill items show N`, with `-R owner/repo`, `--fresh`, `--compare` and `--json`, answers why N is not done
and who moves it, from the cached facts alone, reading through the read path. It never runs
`gate --dry-run --walk` (but on `--compare`) and never runs `pr_gate.py`: this first version
answers from facts and prints no pull request verdict. Sessions read it through `uvx` (D-160), never with SQL: SQLite stays
an implementation detail. It:

1. drills from N with one recursive query (`WITH RECURSIVE`) over `links`: what N waits on, its
   open sub-issues, the pull requests that close it, and its waits on other repos, transitively,
   with a depth bound of 20; and one level of what waits on N (its `blocks` and its parent)
2. asks its `model.ItemSource` for every item on the drill, which reads the missing ones from
   GitHub and runs the list read when the cache is older than its `max_age`, and drills again
   from what a newly read row links to
3. derives every drilled item with `model.derive` from its facts, the gate's state (each item's
   walk reading from the last tick's `tick.json`, null when that tick didn't walk it, and the
   hands of `handed.json`) and the clock, and places N's holder with `model.chain` over those
   readings

It prints N's heading, its state, holder, own holder, chain and root with what clears it, what
waits on it, and its walk reading of the last tick, then:

```
  cache:   read 4 min ago; walked 4 min ago (tick 12:03 UTC)
```

Its text and `--json` (`{"schema": 1, "item": <record>, "cache": {"read_at", "walked_at",
"listed_at", "fresh"}}`, the record its facts and what was derived) are its own: no
compatibility with `status --item`'s output is kept. An item the last tick didn't walk reads
`walk: not walked: no tick read it since <read_at>`, and its holder is its own
(`model.waiting_holder`), chained as above. A pull request's `pr_gate.py` verdict is not a
fact (it is derived from the pull request's facts, the rules, the repo's policy files and the
clock), so it is never written to a row, and this version neither prints nor computes one; a
later spec keeps verdicts for reuse, keyed by their inputs, and adds it (section 7).

`--fresh` reads N and every item its drill reaches with `max_age` 0 from GitHub, and nothing
more. A failed read of a linked item prints that
link as `unread: <why>` and the command still exits 0; a failed read of N itself exits 1.

Amended by spec 169 (D-224): a failed read of N, and a cache that can't open at all (section 8),
exits 2 with the refusal object, as every moved command's refusal does.

### 6. Side by side with `status --item`

`--compare` also runs `status --item N --json` as it is today and prints, after its own answer,
one `compare:` line per field where the two disagree on N (`holder`, `own`, `chain`, `root`,
`clears`, `walk`), or `compare: same`. It is the testing aid for the maintainer's later choice:
it changes neither command, and costs what `status --item` costs. The decision of which side
changes, and when `status --item`, `queue` and `status --summary` move onto the cache, is a later
spec with its own `D-n`.

### 7. What comes next

These are named here so the order holds, and are not built by this spec:

- `shipmill items list`, the open items with their holders, as `queue` lists them, and `shipmill
  items summary`, as `status --summary`: both read through the read path, so a missing row is
  read from GitHub as for `items show`
- a store of `pr_gate.py`'s verdicts for reuse, apart from the facts, each keyed by its inputs
  (the pull request's head, checks and `updatedAt`, the rules version, the repo's policy files),
  so the gate and sessions reuse a verdict whose inputs haven't moved, and `items show` prints a
  pull request's verdict from it
- the gate's tick as the cache's writer (section 4): a real tick's list read refreshes the cache,
  it reads in full only the items whose rows are missing and writes their facts, one transaction
  per write, a full read of the repo only on an empty cache, and it decides as before
- the switch of `status --item`, `queue` and `status --summary`, by the later decision of
  section 6
- `triage_state.py`, `pr_gate.py` and `chains.py` reading through the read path, after
  shipmill/shipmill#2879

### 8. Readers without write access, and the disk

WAL needs write access to its `-shm` file even to read. The gate's headless sessions write the
state folder already (spec 087). A reader that can't open the database for writing (a sandboxed
interactive session, a read-only mount) opens it read-only (`mode=ro`); when even that fails, it
reads GitHub through the read path without writing, `status` prints `cache: read-only: <why>`,
and `shipmill items` exits 1 naming it.

WAL's locks don't hold on network or synced folders (NFS, iCloud, Dropbox). The state folder
sits in the clone's git directory; `shipmill doctor` warns when that directory is on a network
or synced filesystem, and the cache then opens in rollback-journal mode (`journal_mode=DELETE`)
instead of WAL.

### 9. Old files

Opening the cache deletes an `items-v<M>.db` (and its `-wal` and `-shm`) of another schema version
not written for 7 days, so a version the gate or a session still runs keeps its file.

### 10. The build, in three pull requests

The build lands in three pull requests, each green on its own, in this order:

1. The model's types and codec (`model.ItemFacts`, `model.derive`, `model.ItemSource`,
   `model.Known`, `Item.facts`, the marker types the facts carry, `model.LinkKind`,
   `model.GoalRef`), the triage read's split into
   facts and rule, the SQLite adapter, and the tick left as it is (S-158-1 to S-158-6,
   S-158-8 to S-158-10, S-158-12, S-158-13, S-158-19 to S-158-22, S-158-24, S-158-25,
   S-158-27 to S-158-30)
2. `shipmill items show` with `--fresh` and `--compare` (S-158-11, S-158-14 to S-158-18,
   S-158-26)
3. `Done.touched` with `operations.settle` for every operation (S-158-7, S-158-23)

### 11. Write-through: shipmill's own writes update the cache

Amended in #3187 (D-217). Until now an operation's write dropped the rows of the items it wrote
on (section 2), so the next `items show N` read N again alone, while the repo's kept listing
(spec 161, D-211) still held what N was before the write: an issue the move closed still counted
in the open set, a `shipmill-hold` issue it filed held nothing, a label it added
(`needs-decision`, `held`) was missing from what the start predicate counts. A session then ran
`items show N --fresh` to see its own write. The writer knows what it wrote, so it tells the
cache, and the default read shows the write at once with no read.

Adds: `model.Change`, `model.Commented`, `model.CommentEdited`, `model.Labelled`, `model.Closed`, `model.Reopened`, `model.Created`, `model.Linked`, `model.Unlinked`, `Done.wrote`, `model.ItemSource.apply`, `model.apply_change`, `item_cache.Cache.apply`, `item_cache.Cache.keep`, `Written.wrote`, `StepFailed.wrote`

- **What a write names.** `Done` gains `wrote`, a tuple of `model.Change` (required, as
  `touched` is; empty on a dry run), and `Written` (#2934) and `moves.StepFailed` carry the same
  for the writes made before the step that failed. A change is one typed value per kind of
  write, each naming its item's `model.ItemRef`:

  | Change | Built from | Applies to |
  |---|---|---|
  | `model.Commented` (comment id, author login, body, created at) | the comment's text the write sent and GitHub's JSON answer to it (its `id`, `user.login`, `created_at`) | the item's row: the comment's markers, extracted by the same extraction a read uses (`item_cache.EXTRACTION`), appended in order |
  | `model.CommentEdited` (comment id, body, updated at) | the edit's text and GitHub's answer | the row's comment with that id; none such held, the row is dropped |
  | `model.Labelled` (added, removed) | the labels the write sent and the labels GitHub's answer lists | the row's labels, and the item's entry in the kept listing |
  | `model.Closed` (closed at, reason) and `model.Reopened` | GitHub's answer to the close (`state`, `closed_at`, `state_reason`) | the row's open state: a close sets its `close` to `model.CloseEvent(closed_at, the writer's login, None)` and `closed_as` from `state_reason`, and takes the item out of the kept listing's open set; a reopen drops its row and the repo's kept listing, so the next read reads both |
  | `model.Created` (kind, title, body, labels, author login, created at) | the create's text and GitHub's answer (`number`, `created_at`, `user.login`, `labels`) | a new row, and a new entry in the kept listing's open set |
  | `model.Linked` and `model.Unlinked` (the other item, `model.LinkKind`) | the link's arguments and chains.py's reported state (`linked`, `not linked`) | the `links` rows of both items, and a blocker in the waiting item's listing entry; `text only` names no change and drops both rows, and `already linked` changes nothing |

  A change carries only facts the write's own request and GitHub's answer to it give. Today the
  operations' hubs in `src/shipmill/cli.py` run `gh issue|pr comment|edit|close|create` through
  `shipmill gh`'s path, and `GitHub.comment_issue`, `create_issue`, `close_issue` and
  `remove_label` shell out to `gh issue ...` too, so each gets a URL at most. The build moves
  every write a change is built from to a REST call through `gh api` that reads GitHub's JSON
  answer to it, with no second request: the hubs of the operations the commands run on the write
  frame (`commands.frame`; `progress` included, which finds the status comment and creates or
  edits it) through `forge.writer.Writer`, which vets each text it sends (`Writer.sent`), and those `GitHub` writes through `GitHub`'s own `_gh`. A `shipmill gh` route a session runs by hand still runs
  `gh`, whose output is a URL at most, so its changes hold what its arguments and that URL give
  (labels added or removed, the number of an item it created, a close), and a fact they lack (a
  comment's `created_at`, a close's `closed_at`) makes the change apply to no row
- **How it is applied.** `operations.settle(done, items)` calls `items.apply(done.wrote)`, then
  `items.forget` on each ref of `done.touched` that `apply` didn't update. `model.ItemSource.apply`
  takes the changes in one transaction. For each item: when the cache holds its row, of the
  reader's `--bot-login` and `item_cache.EXTRACTION` (S-158-31), where the reader is the cache
  `settle` is handed, which the adapter opens with the checkout's App bot login
  (`cli._bot_login`, #3110) or none where no App is set, as `items show` opens it, and every
  change of that item applies to it, the row becomes `model.apply_change` over its
  `model.ItemFacts`, a pure function in the model, so no adapter decides what a change means;
  its `read_at` and `updated_at` stay as they were, and a tombstone is written as `forget`
  writes one, so a reader whose read began before the write can't write its older row over it
  (S-158-29). Otherwise the row is dropped, as before. A `model.Created` item gets its row only
  when GitHub's answer holds every fact a full read extracts (its labels, body and author; no
  comments and no relations yet); else it gets none and the next reader reads it
- **The kept listing.** The repo's kept listing is updated in the same transaction: a close takes
  the item out of the open set (it needs no time) and marks it closed, with the change's
  `closed_at`, in every entry whose blockers name it (a close that lacks `closed_at` drops the
  listing); labels move an item in or out of the `wip` and `questions` counts; a link adds a
  blocker. A change the listing needs a fact for that the change lacks (a created item's
  `updatedAt` from a `shipmill gh` route) drops the repo's kept listing instead, so the next
  `items show` runs the list read once (D-211, S-161-34). With no listing kept, nothing is
  written. A list read that began before a write-through of its repo keeps no listing: it
  compares its start with the newest tombstone of the repo, as a row write does. So a row and a
  listing are each updated or dropped, never left holding what the item was before the write
- **Why `updated_at` stays.** The write moved the item's `updatedAt` on GitHub, and someone else
  may have moved it between the operation's read and its write. Keeping the row's old
  `updated_at` makes the next list read (the gate's tick, or `--fresh`) see the item as moved and
  read it again, so a write-through row never hides a change it didn't make; it costs one item
  read at the next list read, which a dropped row cost anyway
- **What it never does.** No write-through reads GitHub (D-192 stands: a move reads nothing after
  its writes). A change the table doesn't name (a body edit through `shipmill gh issue edit`, an
  assignee, a milestone) drops the row. A `gh api` write a session runs by hand names no change.
  A cache opened read-only, or none, applies nothing and the write's result is unchanged (#2934)
- **Who writes through.** Every operation a command runs on the write frame
  (`commands.frame.Desk.carry`), the gate's
  in-process calls of them, every `GitHub` write that files or closes an issue (`operate`'s
  `shipmill-hold` issues, `propose`, `upgrades`, `permission_notice`), and these `shipmill gh`
  routes: `issue comment`, `issue create`, `issue close`, `issue reopen`, `issue edit` with
  `--add-label` or `--remove-label`, `pr comment`, `pr close`, `pr reopen`, and `pr merge`,
  which closes the pull request and the issues it fixes and so drops its row and the repo's kept
  listing. Each names its changes, so an operation added later writes through by naming its own.
  Apart from `issue|pr comment --status`, which runs `ops.progress` through the write frame, no
  `shipmill gh` route drops a row today, so the routes' drops are new. `shipmill claim` writes a claim ref, which is the gate's
  state and no row's fact, and changes nothing here
- **The gate's tick.** A real tick's list read (`gate.py`'s `listing`, the same
  `item_list.read` the cache's own list read runs) is kept in the cache as that repo's listing,
  through the path `item_cache.Cache.refresh` takes after its read, split out as
  `item_cache.Cache.keep(repo, listing, started, login)`: in one transaction it deletes the rows
  the listing shows stale (S-158-3, S-158-9, S-158-27, S-158-29), keeps the listing in the
  `answers` table and writes `listed_at` at the read's start. The tick opens the cache of the
  state folder of the checkout it runs in, as `store.follow.follow` does, with the bot login its own
  reads use, and records `started` before it calls `listing()`. `keep` keeps the listing only
  when `login` is the cache's own login (D-210), since `item_list.read` picks text-wait blockers
  by it, and only when `started` is no older than the repo's newest tombstone (a write-through
  or a `forget` after the read began); otherwise it keeps no listing and writes no `listed_at`,
  and deletes the rows the listing shows stale as `refresh` does. It makes no GitHub call beyond the tick's own read, and changes nothing the
  tick decides. So while a gate runs, `items show N` without `--fresh` answers as of the last
  tick. A cache the tick can't open for writing, or a write that fails, keeps nothing and fails
  no tick: the tick says so in its journal. A dry run (`gate --dry-run`) keeps nothing, so its
  reads stay apart from the state the real tick writes. This amends S-158-8: besides the listing
  it keeps and the rows that listing shows stale, the tick writes no row and reads none

The build, in three pull requests, each green on its own:

1. `model.Change` and its kinds, `model.apply_change`, `Done.wrote`, `model.ItemSource.apply`
   over SQLite and the kept listing, `operations.settle` applying them with the App's login,
   the operations' writes (`progress`'s `--status` create or edit included) and `GitHub`'s writes
   moved to `gh api` with GitHub's JSON answer read, and
   the registered operations and the `GitHub` writers naming their changes (S-158-32 to
   S-158-36)
2. `shipmill gh`'s writing routes naming their changes from their arguments and `gh`'s output
   (S-158-37)
3. The gate's tick keeping its list read as the kept listing through `item_cache.Cache.keep`
   (S-158-38); it stands apart from the two above

## Acceptance criteria

The cache and its writers:

- S-158-1: `src/shipmill/store/cache.py` creates `items-v<N>.db` in `<git common dir>/shipmill`
  with `journal_mode=WAL`, `busy_timeout` 5000 ms, and the tables `items`, `links` (with indexes
  on `(src, kind)` and `(dst, kind)`), `lists`, `forgotten` and `meta`; two worktrees of one clone open the same file
- S-158-2: an `items` row holds the item's `model.ItemFacts` alone: no column or key holds a
  triage state, a holder, a chain, a walk reading, a verdict, a trust verdict, a due time, or a
  body or comment's text
- S-158-3: on a fixture where one item's `updatedAt` moved, an item left the open set, and an
  issue's blocker closed after `listed_at`, the list read deletes exactly those three rows and
  writes its repo's `listed_at`; a row whose `updatedAt` is unchanged is kept
- S-158-4: a cache whose `schema` is not the reader's is deleted and recreated empty on open, and
  a change to `model.ItemFacts`'s fields or to a marker's extraction fails a test until `<N>` is
  raised
- S-158-5: `ItemSource.read(refs, max_age=T)` runs a repo's list read only when its `listed_at` is older
  than T, returns an existing row read within T with no other GitHub read, and on a missing row
  or a row read more than T ago reads the item, writes its facts and links in one transaction,
  and returns the same facts a full read gives; `max_age` 0 reads every asked row again
- S-158-6: the triage read and `pr_gate.py`'s read of a pull request each write the facts of
  the items they read in full (their labels, relations and comments), `chains.py`'s reads, which
  read no item in full, write none, and the triage read's state rule takes `model.ItemFacts` and
  reads no GitHub
- S-158-7: a lifecycle move's `Done` names its item in `touched`, the shared path deletes that
  row after its writes, and the move reads nothing after them
- S-158-8: a real tick with the cache present writes no row, reads no row, and writes
  `tick.json`, `listed.json` and `handed.json` as before the build on the same GitHub answers;
  `items show` reads its walk readings from `tick.json` and its hands from `handed.json`.
  Amended in #3187 (D-217): besides the listing it keeps and the rows that listing shows stale
  (S-158-38), the tick writes no row and reads none; its triage read and `pr_gate.py` still take
  `--no-cache`
- S-158-9: a closed item's row is deleted at a list read's refresh once no open item's row links to it
- S-158-10: opening the cache deletes another schema version's `items-v<M>.db`, `-wal` and `-shm` not
  written for 7 days, and keeps one written within 7 days

`shipmill items show`:

- S-158-11: `items show N` starts no `pr_gate.py`, and no `gate --dry-run --walk` without `--compare`,
  and on a warm cache of a repo with 14 open pull requests makes at most one list query and no
  read per pull request
- S-158-12: with the state folder not writable, a reader opens the cache read-only or reads
  GitHub without writing, and `items show` prints `cache: read-only: <why>`
- S-158-13: `shipmill doctor` warns when the git common dir is on a network or synced
  filesystem, and the cache opens with `journal_mode=DELETE` there
- S-158-14: `items show N` drills with one recursive query over `links` to depth 20, reads every
  missing or too old row on its path from GitHub through its `model.ItemSource`, derives with
  `model.derive`, and on the fixture of S-149-3 gives the blocked issue `holder` `maintainer`,
  `own` `postponed`, `chain` `[<blocker>, <pull>]` and `root` the pull request
- S-158-15: dropped in #3048, see D-205: `items show N` prints a `cache:` line with the row's read age and the last tick's
  walk age, and `--json` carries `schema` 1, `item` and `cache` with `read_at`, `walked_at`,
  `listed_at` and `fresh`; an item the last tick didn't walk reads `walk: not walked: ...`; no
  pull request verdict is printed or computed
- S-158-16: `items show N --fresh` reads N and its drill from GitHub with `max_age` 0, writes
  their facts, and runs nothing else
- S-158-17: a failed read of a linked item prints `unread: <why>` on that link and `items show`
  exits 0; a failed read of N exits 1
  - Amended by spec 169 (D-224): a failed read of N exits 2, with the refusal object on stdout
- S-158-18: dropped in #3048, see D-205: `items show N --compare` runs `status --item N --json` and prints one `compare:` line
  per field of `holder`, `own`, `chain`, `root`, `clears` and `walk` where the two disagree, or
  `compare: same`; `status --item`'s output is unchanged by this spec

The cache's age, time and facts:

- S-158-19: `[agents] cache_days` loads as an integer from 1 to the config's day bound, 7 when
  absent, and refuses any other value; `items show` reads with `max_age` of that many days
- S-158-20: on fixture facts of a hand past `retry_hours`, an idle subject past `idle_days`, a
  parked issue past `parked_days`, a closing veto window and a walk reading's `until`, a reader
  whose clock is past each time derives the lapsed state from the same rows, with no GitHub read
- S-158-21: rows written by a reader whose holder rule gives one holder are read by a reader whose
  rule gives another (two fixture rule sets over the same rows), and each derives its own rule's
  holder from the same rows, with no GitHub read and no row rewritten

The Foundation's layers:

- S-158-22: every column of `items` and `links` is written from and read back into its model
  type (`ItemRef`, `Kind`, `GoalRef`, `LabelName`, `LinkKind`) by the adapter's codec in
  `src/shipmill/store/cache.py` alone, a value the type refuses is refused on read, and for the facts of every item of the
  S-149-3 fixture and of a fixture repo's open items the round trip through a row gives back equal
  `model.ItemFacts`, a relay's refusals against each question before it included (bound when
  its facts are extracted), from which `model.derive` gives the same `Reading`s as from the reads
- S-158-23: `operations.Done` has a required `touched`; every operation's adapter path runs
  `operations.settle`, and a test over every operation the CLI registers finds that its run
  deletes the rows of the items in its `touched` and no operation deletes a row itself
- S-158-24: `model.ItemSource` is a Protocol in `model.py`; an import check, as spec 146 checks
  `model.py`, finds no import of `shipmill.store.cache` or `sqlite3` in `model`, `walk`, `gate`
  or the module of `items show`'s logic, and their tests run on a fake
  `ItemSource`
- S-158-25: `model.LinkKind` has exactly `waits_on`, `parent`, `child` and `closes`, and each
  `links` row is derived by the codec from `model.ItemFacts`'s relation fields alone;
  `docs/domain-inventory.md` places `store/cache` as an Adapter in "Where each module sits" and
  lists `model.ItemFacts` and `model.LinkKind` in its Part 1, and `model.GoalRef` replaces
  `item_status.GoalRef`

The saving:

- S-158-26: on one repo with a warm cache, a recorded count of GitHub reads (REST calls and
  GraphQL points, each run's own spend as G-15's source counts it) for one `status --item N` and
  one `items show N`, shows `items show` spending at most the list read's points and no read per
  open item, and a real tick spending what it spent before the build; the counts are
  written into this spec's Verification

Freshness without `updatedAt`:

- S-158-27: the list read's `PULL_NODES` reads each pull request's `headRefOid` and its head's
  check rollup state, and a pull request's row whose head or rollup state differs from the list's
  is deleted though its `updatedAt` is unchanged
- S-158-28: a drill that reaches an item of another repo runs that repo's list read when its
  `listed_at` is older than `max_age`, one query per repo, and deletes that repo's changed rows as
  S-158-3 does for this one
- S-158-29: a write of a row whose `updated_at` is older than the stored row's, or of an item
  with a tombstone newer than the write's read, is refused and leaves the stored state; a
  tombstone is dropped by a list read of its repo that is kept and began over an hour after it, and
  the newest time dropped stays for the whole repo, so a read begun before it is refused for any
  item however late it ends (amended by S-171-45)

One declaration each:

- S-158-30: `model.Item` holds its `model.ItemFacts` as `facts` and declares none of its fields,
  as S-149-1 checks `model.Reading`; and an AST check finds no module but `model` declaring an
  item's facts record, a link kind, `model.Known`, `model.GoalRef`, or a type of a marker the
  facts carry, and no class in `src/shipmill/store/cache.py` that a module outside it imports

What a row was extracted with:

- S-158-31: an `items` row records the `--bot-login` its facts were extracted with, or none, and
  `item_cache.EXTRACTION`; a reader whose login or extraction version differs reads the item
  again and does not follow that row's links, one whose login is the same (case aside) serves it,
  and every writer (`items show`, the triage read, `pr_gate.py`) passes the login it extracted
  with; an outsider's agent-marked body with an `item depends=` pair gives an App-login reader
  no `waits_on`, though a no-login reader wrote the row first

Write-through (section 11, added in #3187, D-217):

- S-158-32: for each kind of `model.Change`, a row that `model.apply_change` updated from the
  write equals, in every fact `model.derive` reads (a close's `close` and `closed_as` included),
  the row a full read of the item right after the same write extracts from a fake GitHub that
  applied it; only `read_at` and `updated_at` differ, both left as the row had them
- S-158-33: after `shipmill decision answer`, `project hold`, `opportunity accept`, `progress`,
  `link`, and `shipmill operate` filing a `shipmill-hold` issue, on a warm cache whose rows the
  App's login wrote, `items show N` with no `--fresh` shows the write (the comment's marker, the
  label, the closed state, the link, the hold) and makes no read of GitHub, and the writer makes
  no request after its writes beyond the writes themselves
- S-158-34: a change applies only to a row of the `--bot-login` of the cache `settle` is handed,
  which the adapter opens with the checkout's App bot login, and of `item_cache.EXTRACTION`; a
  row of another login or version, a `model.CommentEdited` of a comment the row doesn't hold, a
  reopen, a `model.Created` whose answer lacks a fact a full read extracts, chains.py's `text
  only`, and a write the change table doesn't name each drop the row as `forget` does, and the
  next `items show N` reads it alone
- S-158-35: the kept listing follows the write in the same transaction: a `model.Closed` takes
  the item out of the open set the start predicate counts and marks it closed in every entry
  whose blockers name it, a `model.Created` issue labelled `shipmill-hold` holds a build
  candidate on the next `items show` with no read, a `model.Labelled` moves the item in or out of
  the `wip` and `questions` counts, and a `model.Linked` blocker holds the waiting item; a change
  whose listing entry lacks a fact (a `shipmill gh issue create`'s `updatedAt`), a close with no
  `closed_at`, and a reopen drop the repo's kept listing, so the next `items show` makes its list
  read once; with no listing kept, none is written
- S-158-36: a reader whose read began before a write-through can't write its older row over the
  updated one (S-158-29's tombstone), a list read of the repo that began before the write keeps
  no listing over the updated one, and the next list read of the repo reads the item again, as
  its `updatedAt` moved past the row's
- S-158-37: each `shipmill gh` route section 11 names names its changes from its own arguments
  and `gh`'s output, with no request beyond the write: `issue edit`'s labels update the row and
  the listing, a close takes the item out of the listing and drops its row, a comment drops the
  row (its `created_at` is not in `gh`'s output), `pr merge` drops its row and the repo's kept
  listing; a route the table doesn't name drops the rows it touched, and a `gh api` write names
  no change
- S-158-38: a real gate tick keeps its own list read as the repo's kept listing, with
  `listed_at` at the read's start and the rows it shows stale deleted with their tombstones, in
  one transaction and with no GitHub call beyond the tick's list read; the next `items show N`
  without `--fresh` makes no list read and answers from that listing (a hold or label the tick
  listed holds the build candidate); a listing read with another login than the cache's, or
  whose read began before a tombstone of its repo, is not kept; a dry run keeps nothing; a cache
  that fails to write leaves the tick's decisions and exit as they were

## Out of scope

- `shipmill items list` and `shipmill items summary`, and the switch of `status --item`, `queue`
  and `status --summary` onto the cache: section 7, each its own later spec
- Moving `triage_state.py`, `pr_gate.py` and `chains.py` onto the read path as readers, not only
  writers: a follow-up once shipmill/shipmill#2879 (spec 148's follow-up) has their reads in
  process; each needs to say where a row may stand in for its read and where it needs the item's
  text fresh
- The gate's tick as the cache's writer: section 7, a later spec
- `snapshot.json` (spec 103), the session's snapshot: it stays as it is, and is not built from
  the cache here
- `history`, `states` and `factory`: they read the gate's journal and files as today

## Decisions relied on

- D-16
- D-160
- D-190
- D-191
- D-192
- D-193
- D-210
- D-211
- D-217

## Issues

- shipmill/shipmill#2912: S-158-1, S-158-2, S-158-3, S-158-4, S-158-5, S-158-8, S-158-9, S-158-10, S-158-12, S-158-13, S-158-19, S-158-20, S-158-21, S-158-24, S-158-25, S-158-27, S-158-28, S-158-29, S-158-30
- shipmill/shipmill#2924: S-158-6, S-158-22
- shipmill/shipmill#2913: S-158-11, S-158-14, S-158-15, S-158-16, S-158-17, S-158-18, S-158-26
- shipmill/shipmill#2914: S-158-7, S-158-23
- shipmill/shipmill#3098: S-158-31
- shipmill/shipmill#3193: S-158-32, S-158-33, S-158-34, S-158-35, S-158-36
- shipmill/shipmill#3194: S-158-37
- shipmill/shipmill#3195: S-158-38

## Verification

- S-158-26: measured on 2026-12-15 on a small private repo (10 open issues, 2 open pull requests,
  `[agents] app_id` set), every GitHub request of each run counted by a logging `gh` first on
  `PATH` (each response's `X-RateLimit-Resource`), for item 4, an umbrella issue waiting on items in
  three other repos. `status --item 4`: 200 gh runs, 41 REST calls, 173 GraphQL requests (each at
  least 1 point) and 2 search calls. `items show 4` on a warm cache: 0 requests. Its first run on an
  empty cache: 21 GraphQL requests (the list read of each of the 4 repos its drill reached, one with
  two pages, and the full read of N and the 10 items its links reach); `items show 4 --fresh`: 11
  GraphQL requests (N and its drill, no list read). The real tick is unchanged by this build: it
  writes and reads no row (S-158-8; S-158-38 excepted: the listing it keeps), so it spends what it spent before
- S-158-1: ran the 1 test naming it in `tests/test_s158_item_cache.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-2: ran the 2 tests naming it in `tests/test_s158_item_cache.py`, `tests/test_s158_model.py`
  on main plus #3198's pull request, 2026-12-20, all passed
- S-158-3: ran the 2 tests naming it in `tests/test_s158_item_cache.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-4: ran the 3 tests naming it in `tests/test_s158_item_cache.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-5: ran the 4 tests naming it in `tests/test_s158_item_cache.py`, `tests/test_s158_model.py`
  on main plus #3198's pull request, 2026-12-20, all passed
- S-158-6: ran the 303 tests naming it in `tests/test_s158_triage_rules.py` on main plus #3198's
  pull request, 2026-12-20, all passed
- S-158-7: ran the 3 tests naming it in `tests/test_s158_settle.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-8: ran the 2 tests naming it in `tests/test_s158_writers.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-9: ran the 1 test naming it in `tests/test_s158_item_cache.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-10: ran the 1 test naming it in `tests/test_s158_item_cache.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-11: ran the 4 tests naming it in `tests/test_s158_items_show.py`,
  `tests/test_s158_pull_rows.py` on main plus #3198's pull request, 2026-12-20, all passed
- S-158-12: ran the 1 test naming it in `tests/test_s158_item_cache.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-13: ran the 2 tests naming it in `tests/test_s158_item_cache.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-14: ran the 14 tests naming it in `tests/test_s158_items_show.py`,
  `tests/test_s158_items_show_parity.py`, `tests/test_s158_pull_rows.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-15: ran the 2 tests naming it in `tests/test_s158_items_show.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-16: ran the 2 tests naming it in `tests/test_s158_items_show.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-17: ran the 5 tests naming it in `tests/test_s158_items_show.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-18: dropped in #3048
- S-158-19: ran the 1 test naming it in `tests/test_s158_item_cache.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-20: ran the 2 tests naming it in `tests/test_s158_model.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-21: ran the 1 test naming it in `tests/test_s158_model.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-22: ran the 10 tests naming it in `tests/test_s158_triage_rules.py` on main plus #3198's
  pull request, 2026-12-20, all passed
- S-158-23: ran the 34 tests naming it in `tests/test_s158_settle.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-24: ran the 2 tests naming it in `tests/test_s158_items_show.py`, `tests/test_s158_model.py`
  on main plus #3198's pull request, 2026-12-20, all passed
- S-158-25: ran the 4 tests naming it in `tests/test_s158_item_cache.py`, `tests/test_s158_model.py`
  on main plus #3198's pull request, 2026-12-20, all passed
- S-158-27: ran the 2 tests naming it in `tests/test_s158_item_cache.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-28: ran the 1 test naming it in `tests/test_s158_item_cache.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-29: ran the 2 tests naming it in `tests/test_s158_item_cache.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-30: ran the 3 tests naming it in `tests/test_s158_model.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-31: ran the 7 tests naming it in `tests/test_s158_item_cache.py`,
  `tests/test_s158_items_show.py`, `tests/test_s158_writers.py` on main plus #3198's pull request,
  2026-12-20, all passed
- S-158-32: ran the 13 tests naming it in `tests/test_s158_write_through.py` on main plus #3198's
  pull request, 2026-12-20, all passed
- S-158-33: ran the 7 tests naming it in `tests/test_s158_write_through.py` on main plus #3198's
  pull request, 2026-12-20, all passed
- S-158-34: ran the 14 tests naming it in `tests/test_s158_write_through.py` on main plus #3198's
  pull request, 2026-12-20, all passed
- S-158-35: ran the 11 tests naming it in `tests/test_s158_write_through.py` on main plus #3198's
  pull request, 2026-12-20, all passed
- S-158-36: ran the 2 tests naming it in `tests/test_s158_write_through.py` on main plus #3198's
  pull request, 2026-12-20, all passed
- S-158-37: ran the 34 tests naming it in `tests/test_s158_gh_routes.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-158-38: ran the 7 tests naming it in `tests/test_s158_tick_keeps_listing.py` on main plus
  #3198's pull request, 2026-12-20, all passed
