# S-149: queue and the walk read one open item record with its chain

status: approved
serves: G-23

## Problem

shipmill/shipmill#2649 and shipmill/shipmill#2667, both under the foundation project #2646.

`shipmill queue` and the gate's walk build their own views of the open items, so they can name
different holders and chains for one item. An issue blocked by an issue whose pull request waits
on the maintainer's answer reads under `postponed` in `queue`, while its blocker reads as
waiting on the maintainer (#2649). And the walk can't answer the three questions a maintainer
asks of a repo in one read: what waits on me and in what order, what blocks what, and what the
gate takes and why it passed the rest (#2667). Since #2486 every tick, a quiet or unchanged one
included, writes `not_taken` to `tick.json` from `snapshot.json` alone: the open issues whose
state no tier hands, each with its state, holder, and step. It has no chain, no pull request, no
item a tier names, and no forecast of what an answer frees.

Two specs set the ground this builds on, and neither closes the gap alone:

- Spec 141 (shipmill/shipmill#2637) makes `queue` an alias of `gate --dry-run --walk`, the
  listing of every open item, and `status --item` print the same listing's record, so the two
  can't decide a holder apart; it owns the listing's text and `--view` (S-141-6). But its
  `waiting` holder is the item's own row's alone (S-141-4), so a blocked issue still reads
  `postponed` behind a blocker that waits on the maintainer: the symptom of #2649 stays. It drops
  `via`, `why`, and `clears` because they were a second placement algorithm, and keeps its
  holder table in `src/shipmill/walk.py`
- Spec 146 (shipmill/shipmill#2758) moves the open item record, `Item`, and the chain rules,
  `placed` and `carrier`, into `src/shipmill/model.py`, the model layer, with no output change.
  It leaves the walk's reading of an item, the fields this needs, and spec 141's holder table to
  this spec

This spec makes the walk's reading a type of the model that wraps the facts record, places
every item's holder through its chain with spec 146's one rule over the walk's holders, and
writes the result into the listing (which `queue` prints), `status --item`, and every tick's
`tick.json`. It builds on
spec 141's listing and spec 146's record, and supersedes the parts of spec 141 named below.

## Behaviour

Adds: `model.Reading`, `model.Walk`, `model.WAITING`, `model.waiting_holder`, `model.chain`, `model.next_of`, `Item.title`, `Item.state`, `Item.note`, `Item.row`, `Item.tier`, `Item.since`, `own`, `chain`, `root`, `since`, `next`, `takes`, `frees`, `clause`, `read_at`; it builds on spec 146's model module and `src/shipmill/state/`, which #2645 adds, and reads and writes only the gate's state files `tick.json` and `snapshot.json`, which exist at run time

This changes the model (`src/shipmill/model.py`, spec 146), the walk and the gate
(`src/shipmill/walk.py`, `src/shipmill/gate.py`, spec 141's listing, `tick.json`, beside #2486's `not_taken`),
the tier 7 read of `skills/github-ship-watch/scripts/watch_state.py` (section 1's plans),
`shipmill queue` (`src/shipmill/queue.py`), `shipmill status --item`
(`src/shipmill/item_status.py`, `src/shipmill/status.py`), and the CLI (`src/shipmill/cli.py`).
It reads triage_state.py's readings through the package (`src/shipmill/triage_states.py`, and
`src/shipmill/state/` once #2645 moves the script's logic there), never by running the script
anew. It writes nothing on GitHub; on disk it writes only what a tick already writes,
`tick.json`.

### 1. The facts record gains the fields the walk reads

Spec 146's `model.Item` stays the facts record: what GitHub's facts alone say of an open item,
before the walk reads it. It gains, each read from the reads the listing makes:

- `title`; `state` and `note`, triage_state.py's state and note of an issue, null for a pull
  request; `row` and `tier`, spec 141's watch row and its walk tier, or null
- `since`: the item's last activity, as the reads already hold it: an issue's `updated` from
  its triage_state.py reading (`snapshot.json`), a pull request's `updatedAt` from the change
  check's read, ISO in UTC, or null when no read gives one. It moves on any comment or edit,
  not only a change of state: when the item entered its state would need a timeline read per
  item, which no tick makes
- a goal plan that waits on the maintainer's accept (its PLAN_STATE row PLAN_OPEN or
  PLAN_OVERDUE, the rows spec 094's S-094-17 reads) is an open item like any issue, with its row
  `PLAN_OPEN` and its own holder `maintainer`. PLAN_OPEN and PLAN_OVERDUE are in no `--tier`
  read today (`skills/github-ship-watch/scripts/watch_state.py`), so the tier 7 read, whose
  intake_state.py run already reads them, prints them too, as rows of no tier: no walk hands
  them, and they reach a tick only when its read reached tier 7

### 2. The walk's reading wraps the facts record

`model.Reading` is the walk's reading of one open item. It holds the `Item` it reads, never a
copy of its fields, and adds:

- `walk`, a `model.Walk`: spec 141's ten statuses (`hand`, `due`, `running`, `handed`,
  `backoff`, `idle`, `claimed`, `held`, `observe`, `waiting`), or null only in a tick's record
  of an item that tick didn't walk (section 4)
- `reason`, `until`, `session`: spec 141's
- `clause`: for `held`, the start predicate's clause that holds it (spec 130: `blocker`,
  `spec`, `revert`, `veto`, `stack`, `claim`, `wip`, `questions`), with its reason as `reason`;
  spec 141's questions-limit `held` is the `questions` clause. Null for every other status. A
  clause whose holder spec 130 gives directly (`veto` nobody, `claim` elsewhere, `wip` the agent,
  `questions` and `found` the maintainer) is the reading's `own`. A clause whose holder comes through an item
  (`blocker` and `stack` through what it waits on, `spec` through its spec pull request, `revert`
  through #R) gives no holder of its own: `own` is `model.waiting_holder(item)`, the clause's item
  is one of its links, and `model.chain` places it (section 3), so a held reading and the same
  item's facts reading name the same holder and chain
- `verdict` and `verdict_error`: spec 141's, a pull request's alone
- `own`: the holder spec 141's table gives the item itself, by its `walk` status, or for
  `waiting` by `model.waiting_holder`

`model.WAITING` is spec 141's `waiting` holder table, moved out of `src/shipmill/walk.py` into the
model with no change to its rows: an issue's holder is its state row's `held_by` read through
`status.Issue.holder` (spec 146), a pull request's is its watch row's. `model.waiting_holder(item)`
reads it. This refines spec 141's sentence that the table "lives in `src/shipmill/walk.py`",
and no other module holds a copy.

With no gate job of the repo on the host, `queue` still runs the same walk in its checkout
(S-141-9), so its readings carry a `walk` like any other and are placed by the same chain.

### 3. One chain, placed over the readings

`model.chain(readings)` places every reading with spec 146's `model.placed`, its own holder
`own` and its links the open items of this repo it waits on (`waits_on`, and a held reading's
clause item, section 2), in `PRECEDENCE`, then
names each one's chain end with `model.carrier`. Each reading gets:

- `holder`: the placed holder, the first in `PRECEDENCE` among its own and its chain's
- `chain`: the numbers from the item to its chain's end, nearest first, `[]` when its holder is
  its own
- `root`: the chain's end, the item whose own holder places it, as `#N`; itself when `chain` is
  empty
- `clears`: what moves the root, the root's own reason (its `reason`, or for a facts reading its
  state's or row's note)
- `blocks`: the open items whose `chain` passes through it, nearest first (S-094-14's shape)

So an issue blocked by an issue whose pull request waits on the maintainer's answer reads
`holder` `maintainer` with that pull request as its `root`, in `queue` and in the walk alike,
whether the walk reads it `waiting` or holds it by spec 130's `blocker` or `stack` clause.
No other function places a holder through links: the listing (and so `queue`, its alias),
`status --item`, and the tick all call `model.chain`.

### 4. What reads the records

- **The listing** (`gate --dry-run --walk`, spec 141 section 1) builds one `Reading` per open
  item and runs `model.chain` once over them; `--json`'s `items` is each reading's record,
  ascending by number, with spec 141's keys plus `own`, `chain`, `root`, `clears`,
  `since`, `title`, `clause`, and its `blocks` following the chain
- **`queue`**, spec 141's alias of the listing (S-141-7), prints those records byte for byte,
  with or without a gate job on the host; the listing's `split` puts each record on its placed
  `holder`
- **`status --item N`** prints the record of N from the same listing, its `walk:` line
  naming the root when the holder came through the chain: `  walk:    waiting: <reason> (maintainer
  via #<root>)`
- **Every tick** writes the records it can build from its own reads into `tick.json` as `items`,
  beside `not_taken`, which stays as #2486 writes it (the open issues whose state no tier hands,
  and the summary a quiet or unchanged line ends with). It makes no read for them that it doesn't
  already make. A tick that didn't walk (quiet, unchanged) writes the issues of `snapshot.json`
  alone, each with `walk` null and `reason` `no walk this tick`. A walking tick writes:
  - the open issues of `snapshot.json` (tier 6's newest readings), the open pull requests of
    the tick's own list read, and, when its read reached tier 7, the plans that tier's read
    printed (section 1), each a `Reading` with `walk`, `reason`, `until`, `session`, and
    `clause` as the walk read them this tick, chained with `model.chain` over that set
  - an item the walk didn't reach this tick has `walk` null and a `reason` that says why: `not
    reached: the tick handed #N` behind the item a tick hands (D-58), or `tier <n> skipped by the
    list read` for a tier the list read showed nothing due in (D-154); no new status
  - `read_at`: when the readings it was built from were read, the tick's time for its list read
    and its tier 7 read, `snapshot.json`'s `at` for an issue's state
  - the keys only the listing has, `verdict`, `verdict_error`, and the `due` status, are absent
    from a tick's records: a tick runs no `pr_gate.py` for them and stops at the item it hands
    (D-58, D-154)

### 5. What the gate takes and what an answer frees

The listing's `--json` and a walking tick's `tick.json` carry a top-level `next`:

- `takes`: the numbers the walk hands now (`hand`), in its order
- `frees`: one `{"root": "#N", "frees": ["#M", "#K"]}` per reading the maintainer holds as its
  own (`own` is `maintainer`), each listing the readings whose `root` is it, nearest first;
  roots that free nothing are left out

A reading under a root moves when its root does: `model.chain` places it again, on its next
blocker's holder or its own, which need not unblock it. An item with two blockers, one whose root
the maintainer holds and one an agent's pull request, sits under the maintainer's root, and once
that root moves it reads the agent's. `model.next_of(readings)` computes `next`. The text prints, after the decision line,
`  next: takes #a, #b` and one `  after #N moves, #M and #K move` line per entry of `frees`.

### 6. The listing's text view

Spec 141 owns the listing's text and `--view` (S-141-6). This spec changes two things in it:
the holder view groups each record under its placed `holder` (section 3), and a line whose
holder came through the chain ends ` via #<root>`, in either view.

### What this supersedes

- S-141-4: a `waiting` item's own holder is still its row's, now `own`; its `holder` is placed
  through its chain (section 3), so a blocked issue reads its root's holder
- S-141-1, S-141-7, S-141-11: the record, which `queue` prints and `status --item` reads,
  gains `own`, `chain`, `root`, `clears`, `since`, `title`, and `clause`, and its `blocks`
  follows the chain (section 3); the schema stays 2
- S-141-6 in part: the holder view groups by the placed `holder`, and a chained line ends
  ` via #<root>` (section 6)
- spec 141's sentence that the `waiting` table lives in `src/shipmill/walk.py`: it lives in
  `model` (section 2)
- spec 141's removal of `clears` (its section 2): `clears` returns, read from the root through
  the one chain, not from a condition's own holder; `via` and `why` stay removed, replaced by
  `root` and `reason`

### Decision to record

Spec 141's `D-n`, "queue is an alias of the gate's dry-run walk, and status --item reads the
same walk", reads a `waiting` item's holder from its own row (S-141-4). The build records
spec 141's `D-n` with this refinement, or, if spec 141's build recorded it first, adds a new
`D-n` that refines it:

- **D-n: an open item's holder is placed through its chain by the model's one rule**
- Rule: `queue`, `status --item`, `gate --dry-run --walk`, and the tick's `items` read one
  record per open item, `model.Reading` over `model.Item`, and place its holder through the open
  items it waits on with `model.chain` (spec 146's `placed` and `carrier`) over the walk's own
  holders. No module keeps a second rule for who holds an
  item or for its chain
- Why: a blocked issue read `postponed` in `queue` while its blocker waited on the maintainer
  (#2649), and the walk's record couldn't say what waits on the maintainer behind what (#2667)
- Applies to: `src/shipmill/model.py`, `src/shipmill/walk.py`, `src/shipmill/gate.py`,
  `src/shipmill/queue.py`, `src/shipmill/item_status.py`, `shipmill queue`,
  `shipmill status --item`, `shipmill gate --dry-run --walk`, `tick.json`
- Supersedes: none; refines spec 141's `D-n` ("queue is an alias of the gate's dry-run walk,
  and status --item reads the same walk")

### 7. Amended by #4051: the holder from the item's conditions

Adds: D-271, `graph_build.holders_of`, `graph_build.Whose`, `walk.along`, `GateVerdict.refusals`, `TriageRow.closes`, `TriageIssue.closes`

Spec 162 section 9 (#4046, D-268) gives `shipmill items show N` a node's `holder` as the `who` of
its first condition in S-094-5's order, and the holder its state names only for a node with no
condition, while D-268 left the gate's listing (`shipmill gate <owner/name> --dry-run --walk`) and
the tick's items on this spec's placement: `waiting_holder` for the item's own holder and
`model.chain` passing it along its links (sections 2 and 3). Two rules for one fact drift apart: a
pull request whose head isn't judged yet reads `nobody` in the listing and `agent` in `items
show`, and every item that waits on it carries the difference (#4051). This section puts the
listing and the tick's items on `items show`'s rule, through one function. It changes
`src/shipmill/domain/items/graph_build.py`, `src/shipmill/domain/items/walk.py`,
`src/shipmill/domain/gate/listing.py`, `src/shipmill/domain/gate/tick_items.py`,
`src/shipmill/ops/item_answer.py`, `src/shipmill/commands/gate.py` (the listing's verdicts keep
their refusals), `src/shipmill/views/gate.py` (the text follows the new `root`), and the triage
line's `closes` (`src/shipmill/domain/items/triage_rows.py`,
`src/shipmill/domain/items/triage_shown.py`, `src/shipmill/domain/gate/triage_line.py`), and departs from
sections 2 to 5 and 6 where they place a holder or a chain, as D-271 records. Sections 1 and 2's
records, the walk's statuses and what the walk hands stay as they are.

**One function gives the holder.** `graph_build.holders_of`, lifted from the rule #4046 put inside
`graph_build.built` (its `holder` and `Resolved`), takes a set of open items, each with the
function that gives its `model.Take` from the holders of the items its entries are on, and the
holder its state names, and gives each item a `graph_build.Whose`: its `holder`, its `conditions`
(`graph.conditions_of` over its take, so the gate's queue clauses `hand`, `claim`, `wip`,
`questions` and `window` give none) and the condition that gave the holder, the first in the item's
own order whose `who` is the holder, or none. The holder is `graph.holder_of`: the `who` of the
first condition in S-094-5's order, else the holder its state names. A condition on an item of the
set reads that item's holder by the same rule, worked out from the ends inward; one on an item
reached again while its own holder is being worked out (a loop) reads that item's state holder.
`graph_build.built` (`items show`), the listing and the tick's items call it, and no module of the
gate keeps a second rule for who holds an item. `shipmill status` keeps `model.chain` (D-270), the
one reader left on it; moving `status` too is its own issue.

**What the listing and the tick hand the function.** Each take is built as `items show` builds
it, from what the reader already read and no GitHub read of its own:

- an open issue: `start.take` of its triage reading (`snapshot.json`'s tier 6 line: its state,
  note, `held_by` and start record, S-130-11) over the start predicate's facts the walk gathered
  this tick (`reconcile.walk`'s `start.Facts`), with no hand, no claim and no walk reading: the
  gate's record enters no take, as `items show` builds with `GateRecord()` (spec 162 section 9)
- which pull requests close an issue (`IssueTake.closes`, which puts an IN_PROGRESS or AGENT_DRAFT
  issue's `<pull> merging` condition `on` the pull request, `start.own_clears`): neither the change
  check nor the triage line reads it today, so the triage line gains `closes`, the open pull
  requests of this repo that close the issue, as `owner/name#N`, written by the triage read from
  the facts it already holds for its note (the issue's `ItemFacts.closes`, or for an issue whose
  facts the model refuses the whole links `item_rules.linked_prs` reads from its text), as S-094-18
  added `blocked_by`, `depends` and `sub_issues` to that line, with no new GitHub read. The listing
  and the tick read it from `snapshot.json`; a line written before the build has none, so its
  issue's condition is on no item and its chain stops at it until the next tier 6 read writes the
  line again
- the open shipmill-hold issues of the repo (`start.Facts.held`, the `hold` condition, D-15), which
  `reconcile.walk` doesn't pass to `start.gather`: the listing and the tick take them from the list
  read the walk already made (`walk_state.listing`), the issues its items label `shipmill-hold`, as
  `item_answer.held_of` reads them from `items show`'s listing; a tick that made no list read has
  none, so no `hold` condition. The walk's own `start.holds` is unchanged: only the takes the
  records are built from read them
- an open pull request: `start.take` of its facts from the change check's list read (open, its
  `needs-decision` label, its open in-repo waits, its head) and the verdict in hand: in the listing,
  the verdict its own `pr_gate.py` run printed at that head (S-141-5), with its refusals, which
  `GateVerdict.refusals` now keeps beside its lines (no key of the listing's `verdict` record
  changes); an unread one reads as `items show` reads an unread stored verdict
- a goal plan on its PLAN_OPEN row (S-149-8): its `maintainer` condition, as section 1 gives it
- the holder its state names: `waiting_holder` of its triage reading or pull request row (a row
  the WAITING table doesn't name reads as no row), asked only for an item with no condition

What only the gate knows, a hand, its retry, a backoff, a running session, a claim, an idle hand and
land observe, stays in `walk`, `reason`, `until`, `session` and `clause` and never changes
`holder`: a handed issue whose state names `agent` reads `agent` because its state does, and a
pull request under land observe reads what its conditions give, not `maintainer` for the observe.
So a judged `READY` pull request with no condition, which the walk would hand, reads the holder its
row names, `nobody` for a non-draft one, as `items show` reads it, with `walk` `hand`. `own` stays
the walk's own holder as sections 2 and 4 give it, since `status` reads it back from `tick.json`
(D-270); no record's `holder` reads it.

**The chain follows the condition that gave the holder.** `walk.along` replaces `model.chain` in
the listing and the tick's items and gives each record its `chain`, `root`, `clears` and `blocks`
from the `Whose` of the set:

- `chain`: from the item along its giving condition's `on` while that `on` is an open item of
  this repo in the set whose holder the condition read, nearest first; empty when the item has no
  condition, when its giving condition is on no item, on another repo's or on an item outside the
  set, and when it closes a loop
- `root`: the chain's last item, else the item itself; so a record's `holder` is always the
  `holder` of the record its `root` names, and the chain ends at the item whose condition, or
  whose state with none, gave the holder
- `clears`: the root's giving condition's `missing`; for a root with no condition, the words its
  state names (`cleared_by` of its state and note, a pull request's row reason, a plan's
  `plan_waits`), never the walk's reason, so no `clears` names a session or a retry time
- `blocks`: the records whose `chain` passes through it, nearest first, in S-094-14's shape

The listing's `split` and its holder view group by this `holder`, and a line ends ` via #<root>`
when its `chain` is not empty (section 6).

**What the maintainer's answer frees (`next.frees`).** An entry per record whose `chain` is empty
and whose `holder` is `maintainer`, listing the records whose `root` it is, nearest first; roots
that free nothing are left out. It no longer reads `own`: a pull request under land observe, whose
`own` is `maintainer`, frees nothing unless its conditions give `maintainer`. `takes` is unchanged.
How many entries change on a live repository couldn't be counted before the build (it needs the
new function); the build's pull request counts `next.frees` and its entries on shipmill/shipmill
before and after and records both in Verification.

**A tick's items (section 4), with the inputs a tick lacks.**

- A walking tick runs no `pr_gate.py` (S-149-10), so it has no verdict: each open pull request's
  verdict reads as unread, with the why `a tick reads no verdict`, the condition `items show` gives
  an unread stored verdict (`who` `agent`, `missing` `a read of <owner/name>#<P>'s stored
  verdict`). A pull request whose verdict in the listing gives it a condition or none, where the
  tick gives it this one, may read another `holder`, `clears` and `root` in the tick than in the
  listing, and so may every record whose chain in the listing passes through that pull request or
  ends at it (an issue waiting on it takes its holder through it); the tick's `read_at` says when
  it read. These are the tick's only departures from the listing, with a `hold` condition a tick
  without a list read can't give
- A tick that didn't walk (`still_items`) has the issues of `snapshot.json` alone: it runs the
  same function over them with the start predicate's facts it can build from those readings (no
  open pull request, no limit count); a condition on an item outside that set reads the `who` its
  clause names, as `start.who_of` does with no holder placed, and its chain ends at the item. Each
  record keeps `walk` null and `reason` `no walk this tick`

**No more GitHub calls.** The listing makes the reads and the one `pr_gate.py` run it made before
(S-141-5), and a tick the reads S-149-10 counts: each take is built from those reads and the state
files, and the one function reads nothing.

**Readers switched in the same pull request.** `docs/gate-walk.md`'s row for `shipmill gate
owner/name --dry-run --walk` says the holder is worked out from the item's conditions as `items
show` works it out, with its chain along the condition that gave it, in place of "its own holder,
then the one placed through the open items it waits on"; `docs/domain-inventory.md`'s rows for
`domain/items/walk.Placement` and `domain/gate/tick_items.TickItems` name `walk.along` and
`graph_build.holders_of`. No skill names the listing's placement.

**Release.** The build's changelog fragment has a `### Changed` entry: the listing's and the
tick's `holder`, `chain`, `root`, `clears`, `blocks`, `split`, the ` via` lines and `next.frees`
follow each item's conditions as `items show` does, so a pull request whose head isn't judged yet
reads `agent`, a hand, backoff or land observe no longer sets the holder, and a judged pull request
with nothing missing reads the holder its row names; no key is added or removed and the schema stays 2.

Every test of S-149-12 to S-149-20 fails on the commit before the build.

## Acceptance criteria

- S-149-1: `model.Reading` holds a `model.Item` and adds `walk`, `reason`, `until`, `session`, `clause`, `verdict`, `verdict_error`, and `own`, and declares none of `Item`'s fields; `model.Item` gains `title`, `state`, `note`, `row`, `tier`, and `since`, and no module but `model` declares an open item record or a walk status enum
- S-149-2: `model.WAITING` holds spec 141's `waiting` rows, `model.waiting_holder` gives each case of S-141-4 its holder, and `src/shipmill/domain/gate/listing.py`, `queue.py`, and `item_status.py` hold no copy of the table
  - Amended by #4046 (spec 162 section 9): `shipmill items show` asks `model.waiting_holder` only for a node with no condition, and places no node by `model.chain`: a node's holder there is the `who` of its first condition in S-094-5's order; the gate's listing and the tick's items keep this criterion and S-149-3 and S-149-4 as they are
  - Amended by #4051 (section 7): the gate's listing and the tick's items too ask `model.waiting_holder` only for an item with no condition, and give every record's `holder` from `graph_build.holders_of`; the WAITING table keeps its rows and its one copy
- S-149-3: `model.chain` places every reading with `model.placed` and `model.carrier` alone, over each reading's `own` and its open in-repo `waits_on` and clause item; on fixture readings an issue blocked by an issue whose pull request is `waiting` on `NEEDS_DECISION` reads `holder` `maintainer`, `own` `postponed`, `chain` `[<blocker>, <pull>]`, `root` the pull request, and `clears` the pull request's reason, and the pull request's `blocks` lists both issues nearest first; the same issue held on a gated host by spec 130's `blocker` or `stack` clause reads the same `holder`, `chain`, and `root`
  - Amended by #4051 (section 7): the listing and the tick's items place no reading by `model.chain`, which `status` alone keeps (D-270); `walk.along` gives `chain`, `root`, `clears` and `blocks` along each item's giving condition, so on the same fixture, the blocker's triage line naming the pull request in its `closes` (section 7), the issue reads `holder` `maintainer`, `own` `postponed`, `chain` `[<blocker>, <pull>]` and `root` the pull request as before, and `clears` the pull request's giving condition's `missing` in place of its reason; with a triage line whose `closes` doesn't name it, the blocker's `<pull> merging` condition is on no item, so the issue reads `chain` `[<blocker>]` and `root` the blocker, with the holder the blocker's state names
- S-149-4: on one fixture of facts and gate state, `gate --dry-run --walk --json`'s records and a walking tick's `items` give every open item both walked the same `holder`, `own`, `chain`, `root`, and `clears`, and a test asserts that `listing.py`, `tick_items.py`, `gate.py`, `queue.py`, and `item_status.py` place no holder through links but by calling `model.chain`
  - Amended by #4051 (section 7): the listing's records and a walking tick's `items` give every open item both walked the same `holder`, `own`, `chain`, `root` and `clears`, but for the records section 7's tick rule names: a pull request whose verdict in the listing gives it another condition than the tick's unread verdict, every record whose chain in the listing passes through or ends at such a pull request, and, in a tick that made no list read, an item with a `hold` condition; `listing.py` and `tick_items.py` place every record by `graph_build.holders_of` and `walk.along` alone (S-149-12)
- S-149-5: dropped in #3048, see D-205: `status --item N --json` carries the same `holder`, `own`, `chain`, `root`, and `clears` as `queue --json`'s record of N, and its text's `walk:` line names `via #<root>` when the holder came through the chain
- S-149-6: on a host with no gate job of the repo, `queue --json` in a checkout with no gate state gives every record a `walk` (S-141-9) and places it by `model.chain`, so the blocked issue of S-149-3 reads `holder` `maintainer` with the same `chain` and `root` there too
  - Amended by #4051 (section 7): the listing places each record by `graph_build.holders_of` and `walk.along`, not `model.chain`; the blocked issue of S-149-3 reads the same `holder`, `chain` and `root` there
- S-149-7: each record carries `since`, an issue's `updated` from its triage_state.py reading and a pull request's `updatedAt` from the change check's read, or null when neither gives one, and `title`; a held candidate's record carries `clause` with spec 130's clause, a `veto`, `claim`, `wip`, or `questions` clause's holder as `own`, and for a `blocker`, `spec`, `revert`, or `stack` clause `own` from `model.waiting_holder` with the clause's item among its links; every other record has `clause` null
- S-149-8: a goal plan whose PLAN_STATE row is PLAN_OPEN or PLAN_OVERDUE is a record with row `PLAN_OPEN`, `own` `maintainer`, and its `answer_by`, in the listing, `queue`, and the `items` of a tick whose read reached tier 7, and in no tick's that stopped before it; the tier 7 read prints the plan as a row no tier hands, and a plan in any other plan state is none
- S-149-9: the listing's `--json` and a walking tick's `tick.json` carry `next`: `takes` the numbers the walk hands, in order, and `frees` one entry per reading the maintainer holds as its own that is the `root` of another, listing those readings nearest first; on S-149-3's fixture `frees` is `[{"root": "#<pull>", "frees": ["#<blocker>", "#<issue>"]}]`, and the text prints `after #<pull> moves, #<blocker> and #<issue> move`; an issue with a second blocker, an agent's pull request that reads `handed`, is listed under the maintainer's root and, on the same fixture with that root closed, reads `holder` `agent` with the agent's pull request as its `root`
  - Amended by #4051 (section 7): `frees` has one entry per record whose `chain` is empty and whose `holder` is `maintainer`, not per record whose `own` is; on S-149-3's fixture it reads as above. The second blocker's `handed` walk no longer gives it `agent` (a hand never changes `holder`, section 7): the fixture gives that pull request a condition whose `who` is `agent` (no verdict at its head), so the issue is listed under the maintainer's root and, with that root closed, reads `holder` `agent` with the agent's pull request as its `root`, the same with and without its hand in `handed.json`
- S-149-10: a walking tick writes `items` records for the open issues of `snapshot.json`, the open pull requests of its list read, and the plans of its tier 7 read when it reached tier 7, each with `read_at`, chained by `model.chain` over that set, and none with `verdict`, `verdict_error`, or the `due` status; on a fixture where the tick hands #N, an item of a later tier reads `walk` null and `reason` `not reached: the tick handed #N`, and on one where the list read shows nothing due in tier 4, a tier 4 item reads `walk` null and `reason` `tier 4 skipped by the list read`; the tick makes no GitHub read and runs no `pr_gate.py` it didn't make before this spec, as counted on the same fixture before and after; `not_taken` is the same as before this spec on that fixture, and a tick that didn't walk writes `items` with the issues of `snapshot.json` alone, each `walk` null and `reason` `no walk this tick`
  - Amended by #4051 (section 7): a tick's records, walking or not, are placed by `graph_build.holders_of` and `walk.along` over that set, not `model.chain`; a walking tick's pull request reads its verdict as unread, and a tick that didn't walk reads a condition on an item outside its set by the `who` its clause names (S-149-18)
- S-149-11: in the text of `gate --dry-run --walk`, the holder view puts S-149-3's blocked issue under the label of its placed `holder`, `waits on you`, and its line, in both views, ends ` via #<pull>`; a line whose holder is its own ends without ` via`
- S-149-12: one function gives a holder: `graph_build.holders_of`, which `graph_build.built`, `listing.listing`, `tick_items.tick_items` and `tick_items.still_items` each call; a test over the source finds that `src/shipmill/domain/gate/listing.py` and `src/shipmill/domain/gate/tick_items.py` call none of `chain`, `placed`, `carrier` and `holder_of`, call `waiting_holder` only to give `holders_of` the holder an item's state names, and take every record's `holder` from `holders_of`'s result and its `chain`, `root`, `clears` and `blocks` from `walk.along`'s; `src/shipmill/ops/item_answer.py` still calls no `model.chain`
- S-149-13: on one fixture of facts and gate state, with an open issue in each state of the state table (spec 127), an open pull request on each watch row, and items carrying each kind of condition `start.take` gives (blocker, stack, spec, hold, revert, veto, sub-issue, in-progress pull request, question, verdict, ci, refusal), the listing's records (`gate --dry-run --walk --json`), a walking tick's `items` and `items show N --json`'s node of each open item give every open item not on a blocking cycle the same `holder`, the fixture's `snapshot.json` carrying each issue's `closes` and its list read the open `shipmill-hold` issue the `hold` condition reads; in the tick, the records section 7's tick rule names are excepted (a pull request whose listing verdict gives it another condition than an unread verdict, and every record whose chain in the listing passes through or ends at one), and every other record of the tick reads the listing's `holder`; the listing's and the tick's `holder` of each item is the same with the gate's `handed.json` holding a hand, a backoff, a running session, a claim and an idle hand of it and under land observe as with none, while its `walk`, `reason`, `until` and `session` differ
- S-149-14: on a fixture whose one open pull request has no verdict at its head (none stored for `items show`, none printed by the listing's `pr_gate.py` run) and nothing else open on it, the pull request reads `holder` `agent` in the listing, a walking tick's `items` and `items show`, and an open IN_PROGRESS issue whose one condition is that pull request merging, the pull request closing it (its facts' `closes` for `items show`, its triage line's `closes` in `snapshot.json` for the listing and the tick), reads `holder` `agent` in all three, with `chain` `[<pull>]` and `root` `#<pull>` in the listing and the tick
- S-149-15: in every record of the listing and of a walking tick's `items`, on every fixture of S-149-13 and S-149-14, `holder` equals the `holder` of the record its `root` names; each step of `chain` is the `on` of the giving condition of the item before it; a record with no condition has `chain` `[]`, `root` itself and the `holder` `waiting_holder` gives its state; on a blocking cycle of two issues each record's `chain` stops before it meets itself again
- S-149-16: each record's `clears` is its root's giving condition's `missing`, and for a root with no condition the words its state names; on S-149-13's fixture no `clears` contains `session`, `handed` or a retry time, and a handed issue with no condition reads its state's words
- S-149-17: `next.frees` has one entry per record whose `chain` is empty and whose `holder` is `maintainer`, listing the records whose `root` it is, nearest first; on a fixture with a pull request under land observe (`own` `maintainer`) whose conditions give another holder and an issue waiting on it, no entry names that pull request, and an issue waiting on a pull request whose verdict's refusal names the maintainer's step is listed under that pull request
- S-149-18: a walking tick gives each open pull request the condition of an unread verdict (`who` `agent`, `missing` `a read of <owner/name>#<P>'s stored verdict`); a tick that didn't walk places the issues of `snapshot.json` by `holders_of` over that set alone, so an IN_PROGRESS issue whose pull request isn't in it reads the `who` its clause names, `chain` `[]` and `root` itself, with `walk` null and `reason` `no walk this tick`
- S-149-19: counted on one fixture whose source logs every GitHub read and every `pr_gate.py` run, the listing makes the same reads and the same one `pr_gate.py` run before and after the build, and a walking tick and a tick that didn't walk the same reads as before it (S-149-10's count); `docs/gate-walk.md`'s row for `gate owner/name --dry-run --walk` names the holder worked out from the item's conditions and no longer says "placed through the open items it waits on"
- S-149-20: the triage read's line of an open issue carries `closes`, the open pull requests of its repo that close it as `owner/name#N` (empty for none), from the facts the read already holds: on a fixture whose source logs every GitHub read, the triage read makes the same reads with the key as without it, an IN_PROGRESS issue with a closing pull request names it and one whose note's pull request only mentions it doesn't, and `TriageIssue.closes` reads it back; a line without the key reads `closes` empty; the listing's and a walking tick's takes read the open `shipmill-hold` issues from the walk's list read, so an issue on a fixture with one open reads the `hold` condition in the listing and in `items show`, a tick that made no list read gives none, and `reconcile.walk`'s `start.gather` call and the walk's hands are unchanged

## Out of scope

- `queue` reading the last tick's `tick.json` instead of running the listing (#2667's cost of
  about half a minute per `queue`): a later spec, which must say how old a tick's records may be
  before `queue` reads the listing anew
- `status --summary`: it keeps its own placement, as spec 141 leaves it
- Changing what the walk hands, or when, or what `pr_gate.py` decides: the records report only
- A chain across repos: `model.chain` follows this repo's open items; an item that waits on
  another repo's reads `own` `elsewhere` as spec 141 says; spec 141 removes `queue --fleet`
- Moving triage_state.py's logic and `held_by` into the package: #2645, after which
  `model.WAITING` reads `held_by` from `model` instead of the script's line
- Amended by #4051 (section 7): `shipmill status`'s holder, which keeps `model.chain` under D-270
  until its own issue moves it onto `graph_build.holders_of`; a `conditions` key in the listing's
  or the tick's records (the record names the giving condition through `clears` alone); and which
  edge closes a blocking cycle in `items show`, where spec 162 section 9 marks it from the root
  asked, so an item on a cycle may read another holder there than in the listing

## Decisions relied on

- D-5
- D-55
- D-58
- D-87
- D-153
- D-154
- D-245 (as D-268 and D-271 amend it)
- D-268 (as D-271 amends it for the gate's listing and the tick's items)
- D-270
- D-271

## Issues

- shipmill/shipmill#2837: S-149-1, S-149-3
- shipmill/shipmill#2838: S-149-2, S-149-5, S-149-6
- shipmill/shipmill#2839: S-149-4, S-149-7, S-149-8, S-149-9, S-149-10, S-149-11
- shipmill/shipmill#4051: S-149-12, S-149-13, S-149-14, S-149-15, S-149-16, S-149-17, S-149-18, S-149-19, S-149-20

## Verification

Checked on main at dd2b2305, where #2841, #2892, and #2893 landed the three build issues.
`specs.py coverage --spec 149` names a test for every criterion, and the 51 tests matching
`s149` pass. The live reads ran main's code against shipmill/shipmill from a fresh clone, with
`SHIPMILL_GATE_SWITCHED` set so the gate didn't re-execute into the plugin's 0.325.0 (D-164):
`gate --dry-run --walk --json` (168 records, 153 issues and 15 pull requests, every `walk`
set, tiers 1 to 7 read), its holder and tier text views, `queue --json` (run in the gate job's
checkout, all 15 verdicts read), and `status --item 2867` with and without `--json`. Nothing
was written to GitHub. This host's gate job still runs 0.325.0, so no live tick.json carries
`items` yet: a tick's side reads through its tests and the count below.

- S-149-1: `model.py` read on main: `Reading` holds `item: Item` and adds the eight fields, and `Item` carries `title`, `state`, `note`, `row`, `tier`, and `since`; the AST test finds no other module declaring an item record or a walk status enum; holds
- S-149-2: `model.WAITING` holds spec 141's `waiting` rows and `model.waiting_holder` gives each S-141-4 case its holder; `walk.py`, `queue.py`, and `item_status.py` only refer to `model.WAITING`, keeping no copy; holds
- S-149-3: `model.chain` calls `placed` and `carrier` alone; the fixture reads as the criterion says under a `blocker` and a `stack` clause alike (`test_s149_3_*`), and live, #2867 (own `nobody`, IN_PROGRESS on #2871) reads `holder` `maintainer`, `chain` `[2871]`, `root` `#2871`, and `clears` `NEEDS_DECISION: #2871`, while a blocker held by `nobody` places no chain since `nobody` ranks last; holds
- S-149-4: the dry run's and `queue --json`'s `holder`, `own`, `chain`, `root`, and `clears` agree on all 168 records live; the dry run against a walking tick's `items` on one fixture (`test_s149_4_the_listing_and_a_walking_tick_place_every_item_both_walked_alike`), and the AST test finds no call of `placed` or `carrier` in `walk.py`, `gate.py`, `queue.py`, or `item_status.py`; holds
- S-149-5: dropped in #3048, see D-205: `status --item 2867 --json` carries the same five keys as `queue --json`'s record of #2867, and its text reads `walk:    waiting: IN_PROGRESS: #2871:open (maintainer via #2871)`; holds
- S-149-6: this host runs a gate job of the repo, so the no-job case reads through `test_s149_6_*` (the listing runs in the repo checkout, every record walked and chained, the S-149-3 issue on `maintainer` with the same chain); holds
- S-149-7: live, every record carries `since` and `title`; no `since` is null, every issue has a title and every pull request's is null (no read the listing makes gives one); the 30 held records carry their clause (23 `blocker`, 5 `stack`, 2 `veto`) and every other record `clause` null; `test_s149_7_*` cover each clause's `own`; holds
- S-149-8: no plan waits on the maintainer's accept on shipmill/shipmill today, so the live read lists none, as the criterion asks; the sweep's `PLAN_OPEN` and `PLAN_STATE` rows, the record on `maintainer` with its `answer_by`, a tick's items only when it read tier 7, and a plan another row names first read through `test_s149_8_*`; holds
- S-149-9: live, `next` reads `takes` empty (the tick hands FEEDBACK_DUE, a whole item with no number) and 17 `frees` entries, among them `{"root": "#2871", "frees": ["#2867", "#2800", "#2868", "#2869"]}`, and the text prints `next: takes nothing` and each `after #N moves, ...` right after the decision's lines; the fixture's `frees` and the second blocker moving to the agent read through `test_s149_9_*`; holds
- S-149-10: counted on one fixture whose source logs every GitHub read, at b6c74c56^ (before this spec), at 95415af5 (main before #2893), and at dd2b2305: a tick that hands #13 reads `changes`, the sweep, and tiers 1 to 3, a walking tick under `observe` reads tiers 4 and 6 too, and a quiet tick reads `changes` alone, the same in all three; none runs `pr_gate.py`, and `not_taken` is byte for byte the same; at dd2b2305 the handing tick writes six `items`, #7 reading `walk` null and `not reached: the tick handed #13`; the skipped tier 4, the quiet tick's `no walk this tick`, and an unreadable snapshot read through `test_s149_10_*`; holds
- S-149-11: live, the holder view lists #2867 under `waits on you` ending ` via #2871`, 39 lines end ` via #` in each view, and #2871's own line has none; holds
