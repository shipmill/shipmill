# S-146: One domain model module: one holder and the open item record with its chain

status: built
serves: G-23

## Problem

shipmill/shipmill#2648, part of the foundation project #2646. The package declares who holds an
open item twice and builds the open item's record in a reader of its own:

- `triage_states.Holder` has seven values and `status_summary.Holder` four, joined by a `FOLD`
  table (`docs/domain-inventory.md` 1.3 and 2.3)
- `queue.Item` is the one record of an open item (spec 094), but its parts are declared in
  three other modules: `Kind`, `Who` and `Condition` in `item_status`, `Step` in
  `triage_states`, `ItemRef` and `Waiter` in `item_links`
- the rule that places an item on its holder through its links (the chain, spec 091's S-091-7
  and spec 094's S-094-2) is `queue.placed`, which `status_summary` calls with its own
  four-value order

So a reader that needs "who holds this item" picks one declaration, and the next change to one
of them doesn't reach the other. The inventory's Part 5 puts the holder first among the
disagreeing concepts, and its Layers section names the place: the model, which "doesn't exist
yet".

This spec builds that module with the holder, the record and the rules that fill it, and moves
no behaviour. Every output stays as it is today. The later concepts of Part 5 each get their own
spec, under #2646.

## Behaviour

Adds: `src/shipmill/model.py`, `Holder.line`, `model.carrier`.

### The module

`src/shipmill/model.py` is the model layer's module (`docs/domain-inventory.md`, Layers). It
reads and never writes: it imports nothing that reads GitHub, git or the host, and nothing from
`item_status`, `queue`, `status_summary`, `walk` or `gate`. It holds:

- **`Holder`**: the seven values of today's `triage_states.Holder` (`maintainer`, `agent`,
  `attention`, `people`, `elsewhere`, `postponed`, `nobody`), with the same strings, and its
  property `line`, spec 091's summary line: `people`, `elsewhere`, `postponed` and `nobody`
  give `Holder.NOBODY`, the other three give themselves (S-094-13). `status_summary.Holder` and
  `status_summary.FOLD` are removed: the summary's four lines are `Holder` values
- **`PRECEDENCE`** and **`LINES`**: the order an item's holder is chosen in (S-094-5) and the
  lines `queue` prints with their labels, moved from `src/shipmill/queue.py`.
  `status_summary.PRECEDENCE` is removed: placing on the seven and then taking `line` gives the
  summary's line, since `line` keeps the order
- **`Step`**, from `src/shipmill/triage_states.py` (spec 117)
- **`Kind`**, **`Who`**, `WHO_HOLDER` and **`Condition`**, from `src/shipmill/item_status.py`
  (specs 088, 094, 117). `Who` stays its own concept, who clears a condition, mapped to a
  holder by `WHO_HOLDER`
- **`ItemRef`** and **`Waiter`**, from `src/shipmill/item_links.py`, unchanged: unifying
  `ItemRef` with the other references is a later spec
- **`Item`**, the open item's record, moved from `src/shipmill/queue.py` with its fields and its
  `placing()` and `record()` as they are: number, kind, holder, via, accept, why, clears, step,
  waits on, conditions, blocks, parent, answer by
- **The rules** that fill the record's holder and chain, as functions of the module:
  - `own_holder(conditions)`: the first holder in `PRECEDENCE` among an item's conditions,
    `nobody` for none (S-094-5), moved from `queue`
  - `placed(own, links, order)`: each item's holder, the first in order among its own and its
    links' holders, and the link it took it from; a cycle of links counts by its own
    conditions alone (S-091-7, S-094-2), moved from `queue`
  - `carrier(lines, n)`: the chain's end, the item whose own condition places `n`, at the end
    of its `via` links (S-094-7), today a closure inside `queue.items`

### The holder rule stays where the state table is

An issue line's holder, `held_by` in `skills/github-issue-triage/scripts/triage_state.py`
(#2485, S-094-4), stays declared there, once: the script computes it for its JSON line, runs on
Python 3.10 with no dependencies and imports nothing from the package. The package reads its
value through `status.Issue.holder`, as `Holder`, as spec 127 reads the state table through
`triage_states`. The module holds no copy of it.

### Who reads it

- `src/shipmill/triage_states.py` imports `Holder` and `Step` from the module and still checks
  each `STATES` row against them at load (S-127-11)
- `src/shipmill/item_status.py`, `src/shipmill/item_links.py`, `src/shipmill/queue.py`,
  `src/shipmill/status.py`, `src/shipmill/status_summary.py` and `src/shipmill/walk.py` import
  what they use from `model`, and every test does too. No module keeps an alias of a moved
  name (`from shipmill.triage_states import Holder as Holder` goes)
- `queue.items` still reads the repo's facts and builds each record, now with the module's
  `Item` and rules; `status --summary` folds each record's holder with `line`
- `status_summary` keeps its `LINES` (the summary's four lines and labels, now `Holder`
  values), and its `own_holder` and `resolve` become `line` of the module's `own_holder` and
  `placed`

### What stays the same

`shipmill queue`, `queue --json`, `queue --fleet --json`, `status --item`, `status --item --json`
and `status --summary` print what they print today, key for key and line for line, and the
schema stays 1 (S-094-9). A test that pins one of those outputs passes with only its imports
changed.

`docs/domain-inventory.md`'s Layers section places `model` in the model layer, and its "Where
each lives" names the module in place of "it doesn't exist yet".

## Acceptance criteria

- S-146-1: `src/shipmill/model.py` declares `Holder`, `Step`, `Kind`, `Who`, `Condition`,
  `ItemRef`, `Waiter` and `Item`, and `triage_states`, `item_status`, `item_links`, `queue` and
  `status_summary` declare none of these names, save `item_links.Step`, the hand-off's sentence
  (S-088-13, inventory 2.4), which stays, nor a `FOLD` or a `PRECEDENCE`, and bind none of
  them under an alias; `model` imports none of `item_status`, `item_links`, `queue`,
  `status_summary`, `status`, `walk`, `gate`
- S-146-2: `Holder` has exactly the seven values `maintainer`, `agent`, `attention`, `people`,
  `elsewhere`, `postponed`, `nobody`, and `Holder.line` gives `attention`, `maintainer` and
  `agent` themselves and `nobody` for the other four
- S-146-3: `model.own_holder`, `model.placed` and `model.carrier` give an item's holder, the
  link it took it from, and the end of its chain: on a cycle of links each item counts by its
  own conditions, and `carrier` of an item placed through two links is the second link's item
- S-146-4: for every set of items, placing their own holders with `model.placed` and taking
  `line` of each gives the same summary line as placing the folded holders, so `status
  --summary` reads the same line it read with `status_summary.Holder`
- S-146-5: dropped in #3048, see D-205: the inventory's case 2.3 holds as specified from one record: an open issue that waits
  on an assigned person reads `"holder": "people"` in `queue --json` and counts on the waits on
  nobody line of `status --summary`, and the same issue assigned to the maintainer reads
  `maintainer` in both
- S-146-6: dropped in #3048, see D-205: an open issue blocked by an open issue whose question waits on the maintainer reads
  `"holder": "maintainer"` in `queue --json` with `via` naming its blocker, and its blocker's
  own condition as its why, built by `model.carrier`

## Out of scope

- What #2649 and #2667 add on top of this record, each in their own spec: `Item` stays the
  facts record, read from GitHub's facts alone, so `queue` on a host with no gate prints it as
  it is (spec 141's S-141-9); the walk's reading (its status, reason, until, session, the tier
  it read the item in and why it passed it, and the holder it gives) is a separate type that
  wraps an `Item`, never fields of it. The facts fields they need (title, state, note, watch
  row, tier, a pull request's verdict, since) are added to `Item` there, as is each plan that
  waits on the maintainer's accept read as an open item
- The chain stays one function: `model.placed` takes any holder per item, the facts holder or
  the walk's, and `model.carrier` names the item at the chain's end, whose holder is the first
  that can act; #2649 and #2667 compute the chain over their records with these two and add no
  second chain rule
- The holder table spec 141 adds (its `waiting` table, which it puts in `src/shipmill/walk.py`,
  #2637): #2649 moves it into `model`, refining spec 141's sentence that it lives in `walk.py`
- Moving the state scripts' logic into the package: #2645, whose `src/shipmill/state/` readers
  import from `model` and never the other way; when its slice moves `triage_state.py`'s logic,
  `STATES` and the holder rule `held_by` move into `model` too, and the script copy goes
- A goal's and a project head's holder (`projects`, `none` as text in `item_status.GoalState`,
  inventory 2.3's second case): #2756
- One item reference in place of `link.LinkRef`, `milestones.IssueRef`, `chains.Ref`,
  `walk.Waited` and `owner/repo#N` text (inventory 2.2, 2.6): #2757
- A label's spelling (inventory 2.1, Part 5's first step): #2755
- The rest of Part 5 (the hand-off step `item_links.Step`, hand, wait, watch row, state name,
  session, pull request): later specs under #2646
- `claims.Holder`, which only shares the name (inventory Part 3): it stays

## Decisions relied on

- D-5
- D-153
- D-154

## Issues

- shipmill/shipmill#2773: S-146-1, S-146-2, S-146-3, S-146-4, S-146-5, S-146-6

## Verification

Checked on main at 0d5ff3cb plus the build's pull request. Besides the tests, `shipmill queue
--json`, `status --summary --json` and `status --item 2649 --json` were run on
shipmill/shipmill from both: the queue's 159 records and the item's JSON were byte for byte the
same, and the summary differed only in its "last landed ... min ago" clock.

- S-146-1: read `src/shipmill/model.py` and the five former modules: the eight classes are
  declared in `model` alone (`item_links.Step`, the hand-off sentence, stays), no `FOLD` or
  `PRECEDENCE` is left outside it, no alias of a moved name remains, and `model` imports only
  `shipmill.errors` from the package; `test_s146_1_*` reads the same from the syntax trees
- S-146-2: `[h.value for h in Holder]` printed the seven values in spec 094's order, and
  `Holder.line` folded `people`, `elsewhere`, `postponed` and `nobody` to `nobody`
- S-146-3: `test_s146_3_*` places an item two links from the maintainer's item with that item as
  its chain's end, and a two-item cycle by each item's own holder; `queue.items` now calls
  `model.carrier` where its closure was
- S-146-4: `test_s146_4_*` compares the two placings on every link graph of three items and every
  holder of each (21,952 cases), and `status_summary.resolve` with them; the live summary's
  `split` was the same as main's
- S-146-5: dropped in #3048, see D-205: `test_s146_5_*` reads a person's item as `people` in the queue's JSON and on waits on
  nobody in the summary, and the maintainer's assigned item as `maintainer` in both
- S-146-6: dropped in #3048, see D-205: `test_s146_6_*` reads #12, blocked by #13's question, as `maintainer` via 13 with
  #13's why; on the live repo `status --item 2649 --json` read `maintainer` via 2762 with the
  question's why, as main did
