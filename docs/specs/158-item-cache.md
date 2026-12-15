# S-158: The item cache is the one source every reader takes an item's facts from

status: approved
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
source every reader takes an item's facts from: one row of derived facts per item, computed by
the model's functions (`model.Item`, `model.Reading`, `model.waiting_holder`, `model.chain`,
`model.next_of`, spec 149), a cache of the forge (N-2) that the gate's tick fills and every
full read of an item refreshes. The readers then move onto it in order, `status --item` first.
Sharing the per-item rules, not the walk's traversal, keeps D-190's reason (#2407): two readers
of the same rows can't name different holders.

## Behaviour

Adds: `src/shipmill/item_cache.py`, `items-v<N>.db`, `item_cache.read`, `status --item --fresh`, `queue --fresh`, `status --summary --fresh`, `cache:`, `due_at`, `[agents] cache_days`, `src/shipmill/item_row.py`, `model.ItemSource`, `model.LinkKind`, `model.GoalRef`, `Item.closed_by`, `Done.touched`, `operations.settle`, the `items` command's `--ref`, `--holder`, `--state`, `--kind`, `--open`, `--closed`, `--goal` and `--links-of`; the gate's state files it reads or replaces exist at run time: `listed.json`, `tick.json`

This adds the cache (`src/shipmill/item_cache.py`) and its read command, makes the gate's tick
(`src/shipmill/gate.py`, `src/shipmill/walk.py`, `src/shipmill/item_list.py`, spec 123's
`listed.json`) its first writer, has the triage, chains and pull request reads
(`src/shipmill/state/triage.py`, `src/shipmill/triage_states.py`, `src/shipmill/item_links.py`,
`src/shipmill/scripts/pr_gate.py`) and the lifecycle moves (`src/shipmill/moves.py`) keep it
fresh, and moves its first readers onto it: `shipmill status --item`
(`src/shipmill/item_status.py`, `src/shipmill/status.py`, specs 088, 104, 141, 149), then
`shipmill queue` and `shipmill status --summary` (`src/shipmill/cli.py`,
`src/shipmill/status_summary.py`, specs 091, 094, 123, 141). It writes nothing on GitHub.

### Layers

The cache is built in the Foundation's layers (shipmill/shipmill#2646, `docs/domain-inventory.md`,
Layers), so it adds a reader of the model, not a second model:

- **The model** keeps every rule a row comes from. A row's state, holder, chain and `due_at` are
  computed by the code that computes them today: `model.py` (`waiting_holder`, `chain`,
  `placed`, `next_of`), `triage_states` (spec 127), and the walk's rules. The model declares
  the read path's interface, `model.ItemSource` (section 3), and the types a row is written in
  (section 1); `src/shipmill/item_row.py`, a module of the model layer, holds the one codec
  between a `model.Reading` and a row. Spec 146's rule stands: the model imports nothing that
  reads GitHub, git or the host, so neither `model.py` nor `src/shipmill/item_row.py` imports `item_cache`
  or `sqlite3`
- **An adapter**, `src/shipmill/item_cache.py`, implements `model.ItemSource` over SQLite: it
  reads GitHub through the existing reads, writes the host's disk, and holds no rule of its
  own; it calls the model's functions and the codec for everything a row says
- **The operations** delete the rows of what they wrote through spec 143's shared path
  (section 2), not in each command
- **The reconciler**, the gate's tick, is the cache's first writer (section 4)
- **The policy**, `[agents] cache_days` (section 3), is read from `.github/shipmill.toml` by
  `src/shipmill/agents.py` and never written by the code that acts
- **The readers**, `item_status`, `status`, `status_summary`, the `queue` command and the gate,
  take a `model.ItemSource` and never import `item_cache` or `sqlite3`; the CLI's entry point
  alone builds the SQLite adapter and hands it to them, and tests hand them a fake

The build adds `item_cache` (Adapter) and `item_row` (Model) to the inventory's "Where each
module sits" table.

### The links are the record's relations, not a wait's forms

A wait has several source forms today (`docs/domain-inventory.md` 2.7, `docs/state-model.md`
Part 3: the native blocked-by relation, a `Depends on` line, a sub-issue, a spec pull request's
first line), and Part 5 step 6 of the inventory is to settle which source a wait is read from.
The cache must not declare those forms a sixth time. So this spec moves the link concept into
`model.py` as the relations the open item record already carries, whatever form filled them, and
builds on step 6 rather than waiting for it:

- `model.LinkKind` has four values, each one field of `model.Item`: `waits_on`
  (`Item.waits_on`), `parent` (`Item.parent`), `child` (the reverse of a child's `parent`), and
  `closes` (`Item.closed_by`, the pull requests that close an issue, which `item_links` reads
  today and this spec moves onto the record as `ItemRef`s)
- A `links` row is derived from those fields alone by the codec. Which source forms fill
  `waits_on` stays the readers' concern until step 6 moves it into the model; when it does, the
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
  form, `owner/repo#N`, with flat columns for what readers select on, each written from and read
  back into the model's type: `kind` (`model.Kind`), `open`, `state` (`triage_states.State`),
  `note`, `own` and `holder` (`model.Holder`), `step` (`model.Step`), `walk` (`model.Walk`),
  `reason`, `until`, `clause`, `goal` (`model.GoalRef`, which this spec moves from
  `item_status.GoalRef` into `model.py`, from its `Serves: G-n` line), `project` its project or
  opportunity (an `ItemRef`), `updated_at` as
  GitHub gave it, `read_at`, `walked_at`, and `due_at`, the earliest time the row's state
  changes with the clock alone, or null) and `record`, the item's `model.Reading` record
  as spec 149 writes it to `tick.json`'s `items`, with a pull request's last `pr_gate.py`
  verdict and when it was read
- `links`: `src`, `dst`, `kind`, one row per relation of an item's record, `src` and `dst`
  `model.ItemRef`s in their string form and `kind` a `model.LinkKind` (below), indexed on
  `(src, kind)` and on
  `(dst, kind)`, so what N waits on and what waits on N are both lookups
- `meta`: `listed_at` (the start, less `CURSOR_OVERLAP`, of the last list read that refreshed
  the cache), `flags` (a digest of the read's trust flags, D-16), and `schema`

`src/shipmill/item_row.py` is the one codec: it turns a `model.Reading` into an `items` row
and its `links` rows, and a row back into the same `model.Reading`, parsing every column with
its type's own parser and refusing a value the type refuses. No other module reads or writes a
column.

A row holds derived facts only, never an item's body or comments: a reader that needs an
item's text (a move before its write, `pr_gate.py` at a merge) reads it fresh, since a cached
copy can't make a write correct. Every row is computed by the functions that compute it today,
so the cache adds no rule.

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
- **The list read** (`src/shipmill/item_list.py`, spec 123: every open item's `updatedAt` and
  blocked-by relations, one paged query) deletes every row whose `updated_at` differs from the
  list's, the rows of items `listed_at`'s set held open that the list no longer names, and the
  rows of open issues one of whose blockers closed at or after `listed_at`; it writes
  `listed_at`
- **A change of the read's flags** (`flags` differs from this reader's) or a schema the file
  doesn't carry deletes the file, which the next reader creates empty
- **A missing row** is read from GitHub by the one read path below, and written

Some states change with the clock alone while GitHub shows nothing new: a hand past
`retry_hours`, an idle subject past `idle_days`, a parked issue past `parked_days`, a veto
window that closes, a walk reading's `until`. A row holding such a state carries `due_at`, the
earliest of those times, computed when the row is written by the code that applies each rule;
a reader treats a row past its `due_at` as missing and reads it again, as the patched tier 6
read re-reads its due items today (spec 103), so no row holds such a state past its due time.

A slow reader can write a row it read before a move deleted it; the row carries GitHub's
`updatedAt`, so the next list read deletes it again. Such an error lives at most until the next
list read, with no lock beyond SQLite's own.

### 3. The one read path: item N, no older than T

`model.ItemSource` is a Protocol the model declares, the one way a package module asks for
items' records: `read(refs, *, max_age)`, the records of those `model.ItemRef`s no older than
`max_age`, and `forget(refs)`, which drops them. `item_cache.Cache` implements it over SQLite;
tests use an in-memory fake. Its `read`:

1. when `meta.listed_at` is older than `max_age`, it runs the list read first (section 2), so
   every row it returns is no older than `max_age` as far as `updatedAt` can tell
2. it treats as missing a row read longer than `max_age` ago (`read_at`) or past its `due_at`
3. it returns each row there is; for each missing row it reads the item from GitHub in full (its
   triage reading for an issue, its list and detail reads for a pull request, another repo's
   item by the same reads against that repo), computes its record, writes the row and its links
   in one transaction, and returns it

`max_age` 0 is a fresh read: the rows asked for are deleted and read again. A reader that
states no `max_age` takes the repo's `[agents] cache_days` in `.github/shipmill.toml`, an
integer from 1 to the config's day bound, 7 by default (`src/shipmill/agents.py`); the readers
of sections 6 and 7 take it. The maintainer chose a week on this spec's pull request: some repos
don't change for months, and a short age would make every reader read them again for nothing.
The week is only an upper bound: a change signal deletes a row at once (section 2), and a gate
that ticks keeps `listed_at` within minutes, so on a gated repo the bound is rarely reached.
The same `max_age` bounds the reader's own list read (step 1): on a repo with no ticking gate,
a reader may print a state up to `cache_days` old, with its age on the `cache:` line. The review
on this spec's pull request proposed a separate bound of minutes for the list read; the
maintainer kept one bound of a week.

Every full read of an item writes its row, whoever made it: the gate's tier reads, the
in-process triage read (`src/shipmill/state/triage.py`), `chains.py`'s reads in
`src/shipmill/item_links.py`, and `pr_gate.py`'s read of a pull request at a merge each write
the rows of the items they read in full. Until they move onto the read path (Out of scope),
they keep making their own reads and only write.

### 4. The gate's tick is the first writer

The tick already reads every open item, so it fills the cache: without it the cache starts
empty and fills one missing row at a time. A real tick that makes the list read refreshes the
cache as section 2 says, then reads in full only the items whose rows are missing, and writes
the rows of every item its walk read with the walk's reading (`walk`, `reason`, `until`,
`clause`, `walked_at`): the records spec 149 writes to `tick.json`'s `items`. Each of those
writes is one transaction, so a reader sees the cache before or after a tick's refresh, never
half of it. A full read of the repo happens only on an empty cache.

The cache takes over `listed.json`'s role (spec 123): the time of the last list read and the
items it read open are `meta.listed_at` and the `open` rows, and spec 123's "due" rules read
them from there. A tick no longer writes `listed.json` and deletes one it finds. `tick.json`
stays the tick's journal of what it decided; the cache is the items' latest state. A dry run
writes no row.

### 5. `shipmill items`, the sessions' read

Sessions and scripts read the cache through `shipmill items`, never with SQL: SQLite stays an
implementation detail, and a headless gate's allowlist already covers the command through
`uvx` (D-160).

`shipmill items [owner/repo]` prints the rows that match its selection: `--ref
owner/repo#N` (repeatable), `--holder`, `--state`, `--kind` (`issue` or `pull`), `--open` or
`--closed`, `--goal G-n`, and `--links-of REF` (the rows linked to REF, either way); it prints them
one line each (`#N  <kind>  <state>  <holder>  read <age>`) or as JSON (`{"schema": 1,
"listed_at", "items": [<record>...]}`). It reads only: a missing row stays missing, and it never
reads GitHub. With no cache file it prints `items: no cache yet (no tick or status --item read
this repo)` and exits 0.

### 6. First reader: `status --item N` drills from N

`status --item N` reads through the read path and never runs `gate --dry-run --walk` or
`pr_gate.py`. It:

1. drills from N with one recursive query (`WITH RECURSIVE`) over `links`: what N waits on, its
   open sub-issues, the pull requests that close it, and its waits on other repos, transitively,
   with a depth bound of 20; and one level of what waits on N (its `blocks` and its parent)
2. asks its `model.ItemSource` for every item on the drill, which reads the missing ones and runs
   the list read when the cache is older than its `max_age`, and drills again from what a newly
   read row links to
3. places N's holder with `model.chain` over the readings it drilled, each with its own
   `walk` from its row (null when no tick walked it), so N's `holder`, `own`, `chain`, `root`
   and `clears` are what the walk would place from the same readings

It prints what it prints today (specs 088, 104, 149), with the `walk:` line from N's row as
the last tick read it, and a new line after the item's heading:

```
  cache:   read 4 min ago (tick 12:03 UTC); walked 4 min ago
```

`--json` adds `cache`: `{"read_at", "walked_at", "listed_at", "fresh"}`. An item no tick has
walked reads `walk: not walked: no tick read it since <read_at>` and its holder is its own row's
(`model.waiting_holder`), chained as above. A pull request's `verdict:` line prints the verdict
its row holds from the last merge or tick that ran `pr_gate.py` on it, with its age, or
`verdict: unread: no gate read since <read_at>`.

`--fresh` reads N and every item its drill reaches with `max_age` 0, and runs `pr_gate.py` on
N alone when N is a pull request, writing its verdict to N's row, so a reader can pay for the
newest state of one item without paying for the repo. A failed read of a linked item prints
that link as `unread: <why>` and `status --item` still exits 0; a failed read of N itself exits
1 as today.

### 7. Next readers: `queue` and `status --summary`

Once section 6 is built, `queue` and `status --summary` read the cache through the read path
instead of their own reads:

- `queue` prints the rows of every open item, each with the walk's reading its row holds from
  the last tick, placed and printed as spec 141 and spec 149 print the listing (`--view
  holder|tier`, `--json`'s records), with a `cache:` line giving `listed_at` and the last
  tick's time. `queue --fresh` runs `gate --dry-run --walk` as today, which writes nothing to
  the cache since it is a dry run, and prints its listing
- `status --summary` takes its records from the rows of the open items instead of spec 123's
  own list read and records, with the same `cache:` line; `status --summary --fresh` reads with
  `max_age` 0

A row no tick walked prints as section 6 says. Neither command runs the walk or `pr_gate.py`
without `--fresh`.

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

Each real tick deletes an `items-v<M>.db` (and its `-wal` and `-shm`) of another schema version
not written for 7 days, so a version the gate or a session still runs keeps its file.

### 10. The build, in three pull requests

The build lands in three pull requests, each green on its own, in this order:

1. The model's types and codec (`model.ItemSource`, `model.LinkKind`, `model.GoalRef`,
   `Item.closed_by`, `src/shipmill/item_row.py`), the SQLite adapter, `shipmill items`, and the
   tick as the first writer, with `listed.json`'s role (S-158-1 to S-158-6, S-158-8 to
   S-158-14, S-158-22 to S-158-25, S-158-27 to S-158-29)
2. `status --item`'s drill (S-158-15 to S-158-19)
3. `queue` and `status --summary` on the cache, and `Done.touched` with `operations.settle` for
   every operation (S-158-7, S-158-20, S-158-21, S-158-26)

The readers that only write their rows here (`triage_state.py`, `pr_gate.py`, `chains.py`) move
onto the read path in a follow-up after shipmill/shipmill#2879 (Out of scope).

## Acceptance criteria

The cache and its writers:

- S-158-1: `src/shipmill/item_cache.py` creates `items-v<N>.db` in `<git common dir>/shipmill`
  with `journal_mode=WAL`, `busy_timeout` 5000 ms, and the tables `items`, `links` (with indexes
  on `(src, kind)` and `(dst, kind)`) and `meta`; two worktrees of one clone open the same file
- S-158-2: an `items` row holds the flat columns of section 1 and the item's `model.Reading`
  record, and no column or record key holds an item's body or comment text
- S-158-3: on a fixture where one item's `updatedAt` moved, an item left the open set, and an
  issue's blocker closed after `listed_at`, the list read deletes exactly those three rows and
  writes `listed_at`; a row whose `updatedAt` is unchanged is kept
- S-158-4: a cache whose `meta.flags` differs from the reader's, or whose `schema` is not the
  reader's, is deleted and recreated empty on open
- S-158-5: `ItemSource.read(refs, max_age=T)` runs the list read only when `listed_at` is older
  than T, returns an existing row read within T and not past its `due_at` with no other GitHub
  read, and on a missing row, a row read more than T ago, or a row past its `due_at` reads the
  item, writes its row and links in one transaction, and returns the same record the tick would
  write for it; `max_age` 0 reads every asked row again
- S-158-6: the triage read, `chains.py`'s reads and `pr_gate.py`'s read of a pull request each
  write the rows of the items they read in full
- S-158-7: a lifecycle move's `Done` names its item in `touched`, the shared path deletes that
  row after its writes, and the move reads nothing after them
- S-158-8: a real tick refreshes the cache in one transaction per write, reads in full only the
  items whose rows are missing, fills an empty cache with every open item, and writes each walked
  item's `walk`, `reason`, `until`, `clause` and `walked_at`; a reader running during the refresh
  sees either every row before it or every row after it; a dry run writes no row
- S-158-9: a tick writes no `listed.json` and deletes one it finds; spec 123's due rules give the
  same answers from `meta.listed_at` and the `open` rows as from `listed.json` on one fixture
- S-158-10: a closed item's row is deleted at a tick's refresh once no open item's row links to it
- S-158-11: a real tick deletes another schema version's `items-v<M>.db`, `-wal` and `-shm` not
  written for 7 days, and keeps one written within 7 days

The sessions' read:

- S-158-12: `shipmill items` selects rows by `--ref`, `--holder`, `--state`, `--kind`,
  `--open`/`--closed`, `--goal` and `--links-of`, prints text or `--json` with `schema` 1, never
  reads GitHub, and with no cache prints `items: no cache yet ...` and exits 0
- S-158-13: with the state folder not writable, a reader opens the cache read-only or reads
  GitHub without writing and `status` prints `cache: read-only: <why>`; `shipmill items` exits 1
  naming it
- S-158-14: `shipmill doctor` warns when the git common dir is on a network or synced
  filesystem, and the cache opens with `journal_mode=DELETE` there

First reader, `status --item`:

- S-158-15: `status --item N` starts no `gate --dry-run --walk` and no `pr_gate.py` (without
  `--fresh`), and on a warm cache of a repo with 14 open pull requests makes at most one list
  query and no read per pull request
- S-158-16: `status --item N` drills with one recursive query over `links` to depth 20, reads the
  missing rows on its path through its `model.ItemSource`, and on the fixture of S-149-3 gives the
  blocked issue `holder` `maintainer`, `own` `postponed`, `chain` `[<blocker>, <pull>]` and
  `root` the pull request, as `gate --dry-run --walk --json` gives it on the same facts
- S-158-17: `status --item N` prints a `cache:` line with the row's read and walked ages, and
  `--json` carries `cache` with `read_at`, `walked_at`, `listed_at` and `fresh`; an unwalked item
  reads `walk: not walked: ...`, and a pull request's `verdict:` line reads its row's verdict
  with its age or `unread: no gate read since ...`
- S-158-18: `status --item N --fresh` reads N and its drill with `max_age` 0, and runs
  `pr_gate.py` on N alone when N is a pull request, writing the verdict to N's row
- S-158-19: a failed read of a linked item prints `unread: <why>` on that link and `status --item`
  exits 0; a failed read of N exits 1

Next readers, `queue` and `status --summary`:

- S-158-20: `queue` (`--json`, `--view holder|tier`) prints every open item's row with the walk's
  reading of the last tick and a `cache:` line, runs no walk and no `pr_gate.py`, and on one
  fixture gives each record the same `holder`, `own`, `chain`, `root` and `clears` as `gate
  --dry-run --walk --json` gives on the facts the tick read; `queue --fresh` prints the dry run's
  listing
- S-158-21: `status --summary` builds its lines from the open items' rows, prints a `cache:`
  line, and makes no list read of its own when `listed_at` is within its `max_age`; `--fresh`
  reads with `max_age` 0

The cache's age and time-dependent states:

- S-158-22: `[agents] cache_days` loads as an integer from 1 to the config's day bound, 7 when
  absent, and refuses any other value; `status --item`, `queue` and `status --summary` read with
  `max_age` of that many days
- S-158-23: a row whose state is a hand past `retry_hours`, an idle subject past `idle_days`, a
  parked issue past `parked_days`, a closing veto window, or a walk reading's `until` carries
  `due_at` the earliest of those times, and a reader after `due_at` reads the item again rather
  than print the row

The Foundation's layers:

- S-158-24: every flat column of `items` and `links` is written from and read back into its
  model type (`ItemRef`, `Kind`, `triage_states.State`, `Holder`, `Step`, `Walk`, `GoalRef`,
  `LinkKind`) by `src/shipmill/item_row.py` alone, a value the type refuses is refused on read,
  and for every `model.Reading` of the S-149-3 fixture and the tick fixture of S-158-8 the
  round trip through a row gives back an equal `Reading`
- S-158-25: `model.ItemSource` is a Protocol in `model.py`; an import check, as spec 146 checks
  `model.py`, finds no import of `shipmill.item_cache` or `sqlite3` in `model`, `item_row`,
  `item_status`, `status`, `status_summary`, `walk` or `gate`, and their tests run on a fake
  `ItemSource`
- S-158-26: `operations.Done` has a required `touched`; every operation's adapter path runs
  `operations.settle`, and a test over every operation the CLI registers finds that its run
  deletes the rows of the items in its `touched` and no operation deletes a row itself
- S-158-27: `model.LinkKind` has exactly `waits_on`, `parent`, `child` and `closes`, each
  `links` row is derived by the codec from `Item.waits_on`, `Item.parent` and `Item.closed_by`
  alone, and no module but `model` declares a link kind
- S-158-28: `docs/domain-inventory.md`'s "Where each module sits" places `item_cache` as an
  Adapter and `item_row` in the Model, and `model.GoalRef` replaces `item_status.GoalRef`

The saving:

- S-158-29: on one repo with a warm cache, a recorded count of GitHub reads (REST calls and
  GraphQL points, each run's own spend as G-15's source counts it) for one real tick, one `status --item`, one `queue`
  and one `status --summary`, before the build and after it, shows `status --item`, `queue` and
  `status --summary` each spending at most the list read's points and no read per open item, and
  the tick no more than before; the counts are written into this spec's Verification

## Out of scope

- Moving `triage_state.py`, `pr_gate.py` and `chains.py` onto the read path as readers, not only
  writers: a follow-up spec once this one is built and shipmill/shipmill#2879 (spec 148's
  follow-up) has their reads in process; each needs to say where a row may stand in for its read
  and where it needs the item's text fresh
- `snapshot.json` (spec 103), the session's snapshot: it stays as it is, and is not built from
  the cache here
- `history`, `states` and `factory`: they read the gate's journal and files as today

## Decisions relied on

- D-16
- D-160
- D-190
- D-191
- D-192

## Issues

## Verification
