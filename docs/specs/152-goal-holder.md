# S-152: A goal's and a project head's holder as the model's Holder

status: built
serves: G-23

## Problem

shipmill/shipmill#2756, part of the foundation project #2646, the rest of
`docs/domain-inventory.md` Part 5's second step after spec 146.

Spec 146 made `model.Holder` the one holder of an open item, but a goal's and a project head's
holder are still text the package passes around untyped (inventory 1.3 and 2.3):

- `intake_state.py --goals --json` prints a goal's `"holder"` as `maintainer`, `agent`,
  `projects`, or null; `watch_state.py`'s GOAL_STATE row writes null as `holder=none`
- `item_status.GoalState.holder` keeps that word as a `str`, and `item_status.goal_condition`
  compares it with `"maintainer"` and `"none"`; a goal with an accepted plan reads `projects`, a
  word no `Holder` has, and nothing checks the word at all: a word the row never writes falls
  through to the branch its state alone picks ("written: a plan is due", or "planned: its
  projects run")
- a project head's row names its holder with its own words, `start`, `agents`, `maintainer`,
  `checker`, `agent`, or null (`PROJECT_HOLDERS` in `intake_state.py`, spec 106's table), not
  the goal's words as inventory 1.3 says; `item_status.HeadState` and `moves.Head` read the row
  and drop the holder

So the goal's and the head's holder are the one place the package still decides who holds
something by comparing strings, and the head's holder is lost on the way in.

## Behaviour

Adds: `model.GOAL_HOLDER`, `model.HEAD_HOLDER`, `HeadState.holder`, `Head.holder`.

### The choice: mapped at the boundary, not new values of `Holder`

The script's words stay the script's, and the package maps them to `Holder` once, where it
reads them. `projects`, `none`, `start`, `agents` and `checker` do not become values of
`Holder`:

- `Holder` is spec 094's holder of an open item: every value is a line of `queue`, placed in
  `PRECEDENCE` and printed as a key of `queue --json`'s `split` (S-094-1), and spec 146 pins
  exactly seven values (S-146-2). A new value would add a `split` key to `queue --json` and a
  line no item could ever be on
- each word already means one of the seven for the reader that acts on it:
  `item_status.goal_condition` reads a planned goal whose projects run as the agent's
  (`Who.AGENT`, step `build`) and a goal with no plan due as nobody's (`Holder.NOBODY`, #1905)
- D-185 moves the scripts' logic into the package (spec 148) as it is, with the same output;
  the words are that output's, so they stay, and the table below is where the moved reader
  meets the model

### The tables

`src/shipmill/model.py` gains two tables from a row's holder word to `Holder`, each keyed by
every word its row may carry, `none` standing for the script's null:

| Word | `model.GOAL_HOLDER` | `model.HEAD_HOLDER` |
|---|---|---|
| `maintainer` | `maintainer` | `maintainer` |
| `agent` | `agent` | `agent` |
| `projects` | `agent` (its projects are built) | |
| `start` | | `postponed` (a held head waits for its slot or its turn) |
| `agents` | | `agent` |
| `checker` | | `people` (someone other than the builder runs the check) |
| `none` | `nobody` | `nobody` |

A test pins each table's keys to the scripts' vocabularies, as Part 5 asks of a concept a
script shares with the package: `GOAL_HOLDER`'s keys are `watch_state.py`'s `GOAL_HOLDERS`
and `none`, and `HEAD_HOLDER`'s are `watch_state.py`'s `PROJECT_HOLDERS` and `none`, which are
in turn `intake_state.py`'s `PROJECT_HOLDERS` values with null as `none`. Wherever spec 148's
move puts those names, the test reads them there.

### Who reads them

- `src/shipmill/item_status.py`: `goal_states` builds each `GoalState`, a goal's and a goal
  proposal's, with `holder: Holder` read through `model.GOAL_HOLDER`; `projects` builds each
  `HeadState` with a new field `holder: Holder` read through `model.HEAD_HOLDER`. A word the
  table lacks is refused as the row's unreadable part, `watch_state.py's GOAL_STATE row is
  unreadable: '<part>'` (or `PROJECT_STATE`), the error `unreadable` gives today for a part its
  pattern doesn't match
- `item_status.goal_condition` branches on `GoalState.holder` as a `Holder`
  (`Holder.MAINTAINER`, `Holder.NOBODY`) and on `state`, and compares no holder with a string.
  For every state and word pair the GOAL_STATE row can carry, the condition it gives has the
  goal's holder as its `holder`: one holder per goal
- `item_status.head_condition` and `held_for` are unchanged: a head's condition has the head's
  holder as its `holder`, save where the condition reads facts the row doesn't carry, as today:
  a held head behind an overdue plan or labelled `held` reads `maintainer`, and a closing head
  whose check waits on an open item reads that item's holder (#2188)
- `src/shipmill/moves.py`: `read_projects` builds each `moves.Head` with a new field
  `holder: Holder` from the row's `"holder"` through `model.HEAD_HOLDER`, a JSON null read as
  `none`; a row without `holder`, or with a word the table lacks, is refused with the
  `ReleaseError` that `read_projects` gives today for a head without its fields, which names
  the line
- No module in `src/shipmill/` compares a goal's, a head's, or an item's holder with a string;
  `claims.Holder`, a claim's writer (inventory Part 3), is another concept and stays a string

### What stays the same

Every output stays byte for byte as it is, and no key is added or removed:

- `intake_state.py --goals --json` and `--projects --json` print `"holder"` with the script's
  words, `projects`, `start`, `agents`, `checker`, and null, as today
  (`skills/product-intake/scripts/intake_state.py`)
- `watch_state.py`'s GOAL_STATE and PROJECT_STATE rows, text and `--json`, write `holder=<word>`
  with `none` for null, as today (`skills/github-ship-watch/scripts/watch_state.py`)
- `shipmill status --item G-<n>` and `--json`, `status --item N` on a goal proposal or a project
  head, `queue` and `queue --json`: each condition's `holder` is the `Holder` value it prints
  today, so a planned goal's condition still reads `"holder": "agent"` and a goal with no plan
  due `"holder": "nobody"`; the schema stays 1
- the project moves of `shipmill project` (spec 108) refuse and write as today

`docs/domain-inventory.md` 1.3's two rows name the typed holder and the tables, with a project
head's own words, and 2.3's goal case is marked done by this spec.

## Acceptance criteria

- S-152-1: `model.GOAL_HOLDER` maps exactly `maintainer`, `agent`, `projects`, `none` to
  `Holder.MAINTAINER`, `Holder.AGENT`, `Holder.AGENT`, `Holder.NOBODY`, and `model.HEAD_HOLDER`
  maps exactly `maintainer`, `agent`, `start`, `agents`, `checker`, `none` to
  `Holder.MAINTAINER`, `Holder.AGENT`, `Holder.POSTPONED`, `Holder.AGENT`, `Holder.PEOPLE`,
  `Holder.NOBODY`; `Holder` keeps exactly spec 146's seven values
- S-152-2: a test loads `watch_state.py` and `intake_state.py` and finds `GOAL_HOLDER`'s keys
  equal to `watch_state.py`'s `GOAL_HOLDERS` plus `none`, and `HEAD_HOLDER`'s keys equal to
  `watch_state.py`'s `PROJECT_HOLDERS` plus `none` and to `intake_state.py`'s `PROJECT_HOLDERS`
  values with null as `none`
- S-152-3: dropped in #3048, see D-205: the inventory's case: from a GOAL_STATE row whose parts are `G-1 GOAL_WRITTEN
  holder=none` and `G-2 GOAL_PLANNED holder=projects on=#7`, `item_status.goal_states` gives G-1
  a `GoalState` whose `holder` is `Holder.NOBODY` and G-2 one whose `holder` is `Holder.AGENT`,
  each a `Holder` and no `str`; `status --item G-1 --json`'s first condition reads `"holder":
  "nobody"` with the reason `written: no plan is due`, and `status --item G-2 --json`'s reads
  `"holder": "agent"` with `planned: its projects run (#7)`, as before this spec
- S-152-4: dropped in #3048, see D-205: for every state and holder word pair `intake_state.py`'s `goal_rows` can write, and
  a goal proposal's `GOAL_PROPOSED holder=maintainer`, `item_status.goal_condition` on the
  `GoalState` read from its GOAL_STATE part gives a condition whose `holder` is that
  `GoalState`'s `holder`
- S-152-5: `item_status.projects` gives each `HeadState` its `holder` through
  `model.HEAD_HOLDER`, and `moves.read_projects` gives each `moves.Head` its `holder` the same
  way, a JSON null as `Holder.NOBODY`; for each head state of spec 106's table,
  `item_status.head_condition` gives a condition whose `holder` is the `HeadState`'s, or None
  for a closed or stopped head, save a PROJECT_HELD head behind an overdue plan or labelled
  `held`, which reads `maintainer`, and a PROJECT_CLOSING head whose check waits on an open
  item, which reads the holder of what it waits on
- S-152-6: a GOAL_STATE part `G-1 GOAL_WRITTEN holder=someone` and a PROJECT_STATE part `#5
  PROJECT_ACTIVE holder=someone` are each refused with `ReleaseError` naming the row and the
  part, and `moves.read_projects` refuses a `kind: project` line with `"holder": "someone"`, or
  with no `holder` key, with the `ReleaseError` it gives a head without its fields, naming the
  line
- S-152-7: no comparison in `src/shipmill/` (an `==`, `!=`, `is`, `is not`, `in` or `not in`)
  has on one side a name or attribute called `holder` and on the other a string literal or a
  tuple, list, or set of string literals, as a test reads from the syntax trees; `GoalState`,
  `HeadState` and `moves.Head` declare `holder` as `Holder`
- S-152-8: on one fixture of goals in every state, a goal proposal, and project heads in every
  state, `intake_state.py --goals --json` and `--projects --json`, `watch_state.py`'s GOAL_STATE
  and PROJECT_STATE rows, and `status --item --json` on each goal, proposal and head print the
  same as before this spec, byte for byte, the existing S-106-25 and spec 108 tests passing
  with no expected output changed

## Out of scope

- One parser for `intake_state.py --projects`' line in place of `moves.Head` and
  `item_status.HeadState` (inventory 2.8): Part 5's seventh step, under #2646. This spec gives
  both the same typed holder from the same table and merges neither
- Changing a script's holder words or its JSON (`"holder": "projects"`, null): the scripts'
  output stays as spec 148's move keeps it; a reader outside the package reads the words it
  reads today
- `item_status.Who` and whether it folds into `Holder` (Part 5's second step names it): it stays
  its own concept, who clears a condition, as spec 146 left it
- A goal or a project head as an open item of `queue` (`model.Item`), and spec 149's readings:
  a goal is no open item, and a head is read as the issue it is
- The goal's and head's state names (`GOAL_*`, `PROJECT_*`) as types: Part 5's eighth step
- One item reference (spec 153), a label's spelling (spec 151)

## Decisions relied on

- D-5
- D-185

## Issues

- shipmill/shipmill#2833: S-152-1, S-152-2, S-152-3, S-152-4, S-152-5, S-152-6, S-152-7, S-152-8

## Verification

- S-152-1: read `model.GOAL_HOLDER`, `model.HEAD_HOLDER` and `Holder`'s members against the
  criterion's table; each word maps as listed, and `Holder` keeps its seven values. Holds
- S-152-2: loaded `watch_state.py` and `intake_state.py` by path and compared their
  `GOAL_HOLDERS` and `PROJECT_HOLDERS` with the tables' keys; equal with `none` for null. Holds
- S-152-3: dropped in #3048, see D-205: ran `status --item G-1 --json` and `G-2 --json` on the inventory's GOAL_STATE row;
  `"holder": "nobody"` with `written: no plan is due`, and `"holder": "agent"` with
  `planned: its projects run (#7)`, the `GoalState`s holding `Holder.NOBODY` and `Holder.AGENT`.
  Holds
- S-152-4: dropped in #3048, see D-205: built a GOAL_STATE part from every state and holder pair `goal_rows` writes, and a
  goal proposal's, through `watch_state.py`; each condition's holder is its goal's. Holds
- S-152-5: read one head per state of spec 106's table through `item_status.projects` and
  `moves.read_projects`; each holder is the table's, a null `nobody`, and each condition's
  holder is the head's, save the labelled held head, the head behind an overdue plan
  (`maintainer`), a closing head whose check waits on another repo's item (`elsewhere`, the
  check's), and closed and stopped heads (no condition). Holds
- S-152-6: fed `holder=someone` to a GOAL_STATE and a PROJECT_STATE part, and a
  `kind: project` line with `"holder": "someone"` and one with no `holder`; each refused with
  `ReleaseError` naming the row and the part, or the line. Holds
- S-152-7: walked the syntax trees of `src/shipmill/`; no comparison has `holder` on one side
  and string literals on the other, and `GoalState`, `HeadState` and `moves.Head` declare
  `holder: Holder`. Holds
- S-152-8: wrote one fixture of 11 goal rows, a goal proposal and 11 heads, and printed its
  intake JSON, watch rows, and each item's `status --item --json` record on the default branch
  (5206f2a8) before this spec, then the same on the built branch: byte for byte equal, and the
  S-106-25 and spec 108 tests pass with no expected output changed. Holds
