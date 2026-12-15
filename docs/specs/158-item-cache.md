# S-158: status --item drills one item's links from an item cache, and never runs the walk

status: approved
serves: G-15, G-23

## Problem

`shipmill status --item N` runs the gate's whole dry-run walk to print one item (spec 141,
S-141-11, D-190): `_run_listing` in `src/shipmill/cli.py` starts `shipmill gate --dry-run
--walk` as a subprocess with no timeout of its own, and that walk reads every tier to its end
and runs `pr_gate.py` on every open pull request. On shipmill/shipmill on 2026-12-15 it took
103 s for 14 open pull requests, and a lifecycle move whose state line ran it timed out after
its 180 s (shipmill/shipmill#2898, shipmill/shipmill#2889 point 1). The moves stopped reading
state in shipmill/shipmill#2906; `status --item` itself still pays for the walk, and
spends one read per open item to answer a question about one (G-15).

D-190 chose the walk so that `status --item` and the gate could not name different holders
(#2407). The design worked out with the maintainer on shipmill/shipmill#2889 keeps that
guarantee by sharing the per-item rules instead of the traversal: the walk answers "what
starts now" and goes through every item by tier; `status --item N` answers "why is N not done,
and who moves it" and starts at N, following N's links. Both read one item with the same
functions (`model.Item`, `model.Reading`, `model.waiting_holder`, `model.chain`,
`model.next_of`, spec 149), so they can't drift. What the drill needs of the items it passes
it reads from an item cache: one row of derived facts per item, a cache of the forge (N-2),
refreshed by the tick and by every full read of an item.

This spec is the first of two from that design: the item cache and the drill. The gate's
history in a database of its own (`history.db`, taking over `ticks.jsonl`, `sessions.jsonl`,
`handed.json` and `metrics/`) is spec 159.

## Behaviour

Adds: `src/shipmill/item_cache.py`, `items-v<N>.db`, `status --item --fresh`, `cache:`, the `items` command's `--ref`, `--holder`, `--state`, `--kind`, `--open`, `--closed`, `--goal` and `--links-of`; the gate's state files it reads or replaces exist at run time: `listed.json`, `tick.json`

This changes `shipmill status --item` (`src/shipmill/item_status.py`, `src/shipmill/status.py`,
`src/shipmill/cli.py`, specs 088, 104, 141, 149), the gate's tick (`src/shipmill/gate.py`,
`src/shipmill/walk.py`, `src/shipmill/item_list.py`, spec 123's `listed.json`), the triage,
chains and pull request reads that write rows (`src/shipmill/state/triage.py`,
`src/shipmill/triage_states.py`, `src/shipmill/item_links.py`, `src/shipmill/scripts/pr_gate.py`),
and the lifecycle moves (`src/shipmill/moves.py`). It writes nothing on GitHub.

### 1. The item cache

`items-v<N>.db` is one SQLite database in the gate's state folder, `<git common dir>/shipmill`,
which every worktree of the clone shares, so the gate, its sessions and `status` on one host
read one copy. `<N>` is the cache's schema version, a constant of `src/shipmill/item_cache.py`
starting at 1: the gate and the sessions often run different shipmill versions, and each
version reads and writes its own file rather than rebuilding a shared one.

It is opened in WAL mode with a `busy_timeout` of 5 s; every write is one short `BEGIN
IMMEDIATE` transaction. It holds three tables:

- `items`: one row per item, keyed `owner/repo#N`, with flat columns for what readers select
  on (`kind`, `open`, `state`, `note`, `own`, `holder`, `walk`, `reason`, `until`, `clause`,
  `goal` from its `Serves: G-n` line, `project` its project or opportunity, `updated_at` as
  GitHub gave it, `read_at` and `walked_at`) and `record`, the item's `model.Reading` record
  as spec 149 writes it to `tick.json`'s `items`
- `links`: `src`, `dst`, `kind`, one row per link of an item's record, `kind` one of `parent`,
  `child`, `blocked-by`, `closes` and `waits-on`, indexed on `(src, kind)` and on
  `(dst, kind)`, so what N waits on and what waits on N are both lookups
- `meta`: `listed_at` (the start, less `CURSOR_OVERLAP`, of the last list read that refreshed
  the cache), `flags` (a digest of the read's trust flags, D-16), and `schema`

A row holds derived facts only, never an item's body or comments: a reader that needs an
item's text (a move before its write, `pr_gate.py` at a merge) reads it fresh, since a cached
copy can't make a write correct. Every row is computed by the functions that compute it today
(`model.Item` from the triage, list and pull request reads, `model.waiting_holder`), so the
cache adds no rule.

The cache is a cache of the forge (N-2): GitHub stays the source, nothing is written to it
that GitHub doesn't hold, and deleting the file loses nothing a read can't rebuild. A closed
item's row is kept only while an open item's row links to it; another repo's item keeps its
row, read the same way, under its own `owner/repo#N`.

### 2. Stale is deleted, missing is read

There is no expiry by time inside the cache. A signal that a row may be stale deletes it, and a
reader that finds no row reads the item:

- **A move's write** deletes the moved item's row once its writes are done (it reads nothing
  after them, shipmill/shipmill#2906)
- **The list read** (`src/shipmill/item_list.py`, spec 123: every open item's `updatedAt` and
  blocked-by relations, one paged query) deletes every row whose `updated_at` differs from the
  list's, the rows of items `listed_at`'s set held open that the list no longer names, and the
  rows of open issues one of whose blockers closed at or after `listed_at`; it writes
  `listed_at`
- **A change of the read's flags** (`flags` differs from this reader's) or a schema the file
  doesn't carry deletes the file, which the next reader creates empty
- **A missing row** is read from GitHub by the one read path below, and written

A slow reader can write a row it read before a move deleted it; the row carries GitHub's
`updatedAt`, so the next list read deletes it again. Such an error lives at most until the next
list read, with no lock beyond SQLite's own.

### 3. One read path

`item_cache.read(ref, *, fresh=False)` is the one way a package module asks for an item's
record: it returns the row when there is one and `fresh` is false; else it reads the item from
GitHub in full (its triage reading for an issue, its list and detail reads for a pull request,
another repo's item by the same reads against that repo), computes its record, writes the row
and its links in one transaction, and returns it.

Every full read of an item writes its row, whoever made it: the gate's tier reads, the
in-process triage read (`src/shipmill/state/triage.py`), `chains.py`'s reads in
`src/shipmill/item_links.py`, and `pr_gate.py`'s read of a pull request at a merge each write
the rows of the items they read in full. Readers that need fresh text keep reading GitHub
directly and only write; they never take a row in place of their read.

### 4. The tick refreshes the cache

A real tick that makes the list read refreshes the cache as section 2 says, then reads in full
only the items whose rows are missing, and writes the rows of every item its walk read with
the walk's reading (`walk`, `reason`, `until`, `clause`, `walked_at`): the records spec 149
writes to `tick.json`'s `items`. Each of those writes is one transaction, so a reader sees the
cache before or after a tick's refresh, never half of it. A full read of the repo happens only
on an empty cache.

The cache takes over `listed.json`'s role (spec 123): the time of the last list read and the
items it read open are `meta.listed_at` and the `open` rows, and spec 123's "due" rules read
them from there. A tick no longer writes `listed.json` and deletes one it finds. `tick.json`
stays the tick's journal of what it decided; the cache is the items' latest state. A dry run
writes no row.

### 5. `status --item N` drills from N

`status --item N` never runs `gate --dry-run --walk` or `pr_gate.py`. It:

1. runs the list read when `meta.listed_at` is older than the freshness bound (the open
   question below; the list read is one query, 3 GraphQL points on shipmill/shipmill), so rows
   changed since the last tick are deleted before it reads them
2. drills from N with one recursive query (`WITH RECURSIVE`) over `links`: what N waits on, its
   open sub-issues, the pull requests that close it, and its waits on other repos, transitively,
   with a depth bound of 20; and one level of what waits on N (its `blocks` and its parent)
3. reads through the read path (section 3) every item on the drill whose row is missing,
   writing its row, and drills again from what that row links to
4. places N's holder with `model.chain` over the readings it drilled, each with its own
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

`--fresh` deletes N's row and the rows of every item its drill reaches, then reads them all
through the read path, and runs `pr_gate.py` on N alone when N is a pull request, so a reader
can pay for the newest state of one item without paying for the repo. A failed read of a linked
item prints that link as `unread: <why>` and `status --item` still exits 0; a failed read of N
itself exits 1 as today.

### 6. `shipmill items`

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

### 7. Readers without write access, and the disk

WAL needs write access to its `-shm` file even to read. The gate's headless sessions write the
state folder already (spec 087). A reader that can't open the database for writing (a sandboxed
interactive session, a read-only mount) opens it read-only (`mode=ro`); when even that fails, it
reads GitHub through the read path without writing, and `status --item` prints `cache:
read-only: <why>`, `shipmill items` exits 1 naming it.

WAL's locks don't hold on network or synced folders (NFS, iCloud, Dropbox). The state folder
sits in the clone's git directory; `shipmill doctor` warns when that directory is on a network
or synced filesystem, and the cache then opens in rollback-journal mode (`journal_mode=DELETE`)
instead of WAL.

### 8. Old files

Each real tick deletes an `items-v<M>.db` (and its `-wal` and `-shm`) of another schema version
not written for 7 days, so a version the gate or a session still runs keeps its file.

### Open questions

Put to the maintainer on this spec's pull request:

1. The freshness bound of section 5 step 1: how old `meta.listed_at` may be before `status
   --item` runs the list read itself (one query) rather than printing the rows with their age
2. Whether `queue` and `status --summary` move onto the cache in this spec or a later one

## Acceptance criteria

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
- S-158-5: `item_cache.read(ref)` returns an existing row with no GitHub read, and on a missing
  row reads the item, writes its row and links in one transaction, and returns the same record
  the tick would write for it
- S-158-6: the triage read, `chains.py`'s reads and `pr_gate.py`'s read of a pull request each
  write the rows of the items they read in full, and none of them takes a row in place of its read
- S-158-7: a lifecycle move deletes its item's row after its writes and reads nothing after them
- S-158-8: a real tick refreshes the cache in one transaction per write, reads in full only the
  items whose rows are missing, and writes each walked item's `walk`, `reason`, `until`,
  `clause` and `walked_at`; a reader running during the refresh sees either every row before it
  or every row after it; a dry run writes no row
- S-158-9: a tick writes no `listed.json` and deletes one it finds; spec 123's due rules give the
  same answers from `meta.listed_at` and the `open` rows as from `listed.json` on one fixture
- S-158-10: `status --item N` starts no `gate --dry-run --walk` and no `pr_gate.py` (without
  `--fresh`), and on a warm cache of a repo with 14 open pull requests makes at most one list
  query and no read per pull request
- S-158-11: `status --item N` drills with one recursive query over `links` to depth 20, reads the
  missing rows on its path through the read path, and on the fixture of S-149-3 gives the blocked
  issue `holder` `maintainer`, `own` `postponed`, `chain` `[<blocker>, <pull>]` and `root` the
  pull request, as `gate --dry-run --walk --json` gives it on the same facts
- S-158-12: `status --item N` prints a `cache:` line with the row's read and walked ages, and
  `--json` carries `cache` with `read_at`, `walked_at`, `listed_at` and `fresh`; an unwalked item
  reads `walk: not walked: ...`, and a pull request's `verdict:` line reads its row's verdict
  with its age or `unread: no gate read since ...`
- S-158-13: `status --item N --fresh` deletes and re-reads the rows of N and its drill, and runs
  `pr_gate.py` on N alone when N is a pull request
- S-158-14: a failed read of a linked item prints `unread: <why>` on that link and `status --item`
  exits 0; a failed read of N exits 1
- S-158-15: `shipmill items` selects rows by `--ref`, `--holder`, `--state`, `--kind`,
  `--open`/`--closed`, `--goal` and `--links-of`, prints text or `--json` with `schema` 1, never
  reads GitHub, and with no cache prints `items: no cache yet ...` and exits 0
- S-158-16: with the state folder not writable, `status --item` opens the cache read-only or reads
  GitHub without writing and prints `cache: read-only: <why>`; `shipmill items` exits 1 naming it
- S-158-17: `shipmill doctor` warns when the git common dir is on a network or synced
  filesystem, and the cache opens with `journal_mode=DELETE` there
- S-158-18: a real tick deletes another schema version's `items-v<M>.db`, `-wal` and `-shm` not
  written for 7 days, and keeps one written within 7 days
- S-158-19: a closed item's row is deleted at a tick's refresh once no open item's row links to it

## Out of scope

- The gate's history in `history.db` (`ticks.jsonl`, `sessions.jsonl`, `handed.json`,
  `metrics/`): spec 159
- `queue` and `status --summary` reading the cache: they keep D-190's walk and spec 123's list
  read until the open question below is answered
- `snapshot.json` (spec 103) and `tick.json`: they stay as they are; the session's snapshot is
  not built from the cache here
- Moving `history`, `states` and `factory`: they read the gate's journal and files as today
- The status-only readers of spec 148's follow-up (shipmill/shipmill#2879): this spec needs only
  that the reads it lists run in process, which slices 1 to 8 already give for the tick's tiers;
  the reads #2879 moves write their rows once they run in process

## Decisions relied on

- D-16
- D-160
- D-190
- D-191
- D-194

## Issues

## Verification
