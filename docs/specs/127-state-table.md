# S-127: One state table gives each triage state its tier, place, holder, step, fact and writer

status: built
serves: G-23

## Problem

W-2 of G-23's plan, shipmill/shipmill#2367 (shipmill/shipmill#2350; `docs/state-model.md` 1.2,
2.3, 3.1 and Part 4.1 spec 2). G-23 asks that every fact the gate starts work from have one
source in code; the plan's Order makes this item one of the four that start at once, and its
table is what the state merges W-4's counts propose would edit.

`triage_state.py` computes each issue's state once, but every mapping from that state is its
own table, kept equal by hand and by tests that compare copies (on `main` at 6c0df490):

- **Which states are action states:** `ACTION` in `triage_state.py` and `TRIAGE_ACTION` in
  `watch_state.py`, the same 26 names twice
- **Tier and place:** `walk.py`'s `TIERS` lists tier 4's `ISSUES DECIDED` and tier 6's 21
  `ISSUES <state>` kinds in hand order; `watch_state.py` has a second `TIERS` of the rows a
  `--tier` read prints, with `DECIDED_STATES` for tier 4's ISSUES and `BY_PULL_REQUEST` for the
  two action states another row hands (VETOED, AGENT_DRAFT). PARKED_DUE, DECLINE_RECHECK and
  OPPORTUNITY_CLOSED are named in no tier, so `tier_of` reads them `UNPLACED` (tier 6) and
  `order()` puts them after REVISIT by number, an order no table chose
- **Print order:** `ORDER` in `triage_state.py`, a third list of every state
- **Bucket:** `ISSUE_LINES` in `status.py`, read by `item_status.py`'s `bucket()` and by the
  `status` picture, maps 29 states to `to triage`, `to build`, `in progress` and `parked`;
  every other state reads `open`
- **Holder and step:** `item_status.py` builds them per condition, and `explain()` derives the
  stage it checks (and so the step kind of the gate's condition) from the bucket: `to triage`
  is triage, `to build` and `in progress` are fix. The step is read back from the bucket, the
  inverse of what the bucket means
- **Transitions:** no table says which fact on GitHub produces a state or who writes that
  fact; that is known only by reading `triage_state.py`'s 5,000 lines

A new state has to be added to each list, and one that misses a list is read silently by a
default: tier 6 `UNPLACED`, bucket `open`, no stage, as the three states above show.

## Behaviour

### The table

`skills/github-issue-triage/scripts/triage_state.py` gains `STATES`, a tuple of rows, one per
state it reads, open and closed, in today's `ORDER`. Each row is a frozen dataclass of plain
strings and ints, so the script stays Python 3.10 with no dependency:

| Column | Values | Meaning |
|---|---|---|
| `name` | the state, such as `NEEDS_PR` | |
| `tier` | 3, 4, 6, or none | the walk tier that hands it; none for a state the gate never hands |
| `place` | 1 up, or none | its place among its tier's triage states, the hand order |
| `row` | `ISSUES`, `VETOED`, `AGENT_DRAFT`, or none | the watch row that hands it |
| `holder` | a `Holder` value of `item_status.py` | who takes its next step when nothing else holds the item |
| `step` | a `Step` value, or none | the kind of that step, the stage the item is in |
| `refined` | true or false | its holder may differ by its note or verdict |
| `fact` | one line | the fact on GitHub that produces it |
| `writer` | `session`, `person`, `event`, or `clock` | who writes that fact |

A state is read from facts, never stored and moved, so no state machine is added: `fact` and
`writer` are the transition model. The rows, as the code on `main` reads today, with the three
`UNPLACED` states given a place:

| State | Tier | Place | Row | Holder | Step | Fact | Writer |
|---|---|---|---|---|---|---|---|
| MARKER_MALFORMED | 6 | 1 | ISSUES | agent | triage | a marker line of shipmill's own that breaks the grammar | session |
| UNREAD | 6 | 2 | ISSUES | agent | triage | a trusted person's text with no reading bound to it | person |
| LEGACY | 6 | 3 | ISSUES | agent | triage | a text of shipmill's own written before spec 160's markers (D-199), no verdict after it | session |
| SUSPECT_CLOSE | 6 | 7 | ISSUES | agent | triage | closed as completed with no merged closer, or a closer naming it only mid-line | person |
| VERIFY_CLOSED | 6 | 8 | ISSUES | agent | triage | a person's item closed, its `## Check` not run | person |
| DONE_NOT_CLOSED | 6 | 10 | ISSUES | agent | triage | a merged pull request that fixes it, the issue still open | event |
| DECIDED | 4 | 1 | ISSUES | agent | triage | a trusted answer, or a relay, to its needs-decision question | person |
| RELAY_REFUSED | 6 | 24 | ISSUES | agent | triage | a relay out of its grammar with the label off | session |
| VETOED | 4 | none | VETOED | agent | triage | a trusted veto of a decision taken at notify | person |
| OFF_MILESTONE | 6 | 12 | ISSUES | agent | triage | a build issue outside its feature's milestone | person |
| VERIFY_DUE | 6 | 13 | ISSUES | agent | triage | done reported on a person's item, or a parent with a `## Check` whose children closed | person |
| CHECK_FAILED | 6 | 14 | ISSUES | agent | triage | a failed `## Check` on a parent | person |
| ASSIGN_DUE | 6 | 16 | ISSUES | agent | triage | a `role:` item not assigned to its role's users | session |
| HANDOFF_DUE | 6 | 17 | ISSUES | agent | triage | a person's item whose waits closed, with no hand-off yet | event |
| STALE_HANDOFF | 6 | 15 | ISSUES | agent | triage | a person's item whose parent closed or whose pull requests merged after the hand-off | event |
| NO_ASSIGNEE | 6 | 18 | ISSUES | agent | triage | a person's item with no assignee and no role | person |
| UNBLOCKED | 6 | 5 | ISSUES | agent | build | an implement verdict whose every wait closed | event |
| HOLD_UNLINKED | 6 | 21 | ISSUES | agent | triage | an agent's hold comment that no link records | session |
| CYCLE | 6 | 22 | ISSUES | agent | triage | a cycle of the repo's open waits with no breaker | person |
| SPEC_REFUSED | 6 | 23 | ISSUES | agent | triage | a feature verdict whose spec pull request closed unmerged | person |
| REVISIT | 6 | 25 | ISSUES | agent | triage | a postponed issue whose revisit paths, direction or release changed | event |
| PARKED_DUE | 6 | 26 | ISSUES | agent | triage | triaged with nothing new for `[agents] parked_days` | clock |
| DECLINE_RECHECK | 6 | 9 | ISSUES | agent | triage | a closed won't fix whose non-goal the direction no longer lists | person |
| OPPORTUNITY_CLOSED | 6 | 11 | ISSUES | agent | triage | a request grouped into an opportunity that closed | person |
| NEW | 6 | 4 | ISSUES | agent | triage | an open issue with no triage verdict | person |
| NEEDS_PR | 6 | 6 | ISSUES | agent | build | an implement verdict with no linked pull request | session |
| AGENT_DRAFT | 3 | none | AGENT_DRAFT | agent | land | the App's own draft that closes it, nothing it waits on open | session |
| IN_PROGRESS | none | none | none | nobody | build | an open pull request that closes it | session |
| AGENT_DRAFT_HELD | none | none | none | nobody | build | the App's own draft that closes it, with a wait still open | session |
| WITH_PERSON | none | none | none | people | person | a person's item handed off, or its check waiting on a person | session |
| BLOCKED | none | none | none | nobody | none | an open wait: a `Depends on`, a hold, sub-issues, a veto window, a held project | session |
| TRIAGED | none | none | none | nobody | none | a triage verdict with nothing pending | session |
| POSTPONED | none | none | none | postponed | none | a postponed verdict or label | session |
| UPSTREAM_UNOWNED | none | none | none | maintainer | decide | an upstream report nobody linked or took | person |
| UPSTREAM | none | none | none | elsewhere | none | an upstream report linked to the owning repo | session |
| NEEDS_DECISION | none | none | none | maintainer | decide | the needs-decision label | session |
| PROPOSED | none | none | none | maintainer | decide | a release or a deploy shipmill proposes, by its author, label and opening pair | event |
| INCIDENT | none | none | none | agent | triage | with --trusted-only, an incident shipmill opened, by its author, label and opening pair | event |
| AUTHOR_UNKNOWN | none | none | none | nobody | none | a Bot's issue read where the App's login isn't known, whose reading turns on who wrote it | session |
| UNTRUSTED | none | none | none | maintainer | triage | an issue opened by an author D-16 doesn't trust | person |

Tier 6's places keep today's order for the 21 states `walk.py` names: NEW, UNBLOCKED,
SPEC_UNSPLIT (a watch kind, not a triage state, so it keeps its own slot between them), NEEDS_PR,
SUSPECT_CLOSE, VERIFY_CLOSED, DONE_NOT_CLOSED, OFF_MILESTONE and on to REVISIT. The three new
places put each beside the states of its kind: DECLINE_RECHECK after VERIFY_CLOSED (a closed
issue to check), OPPORTUNITY_CLOSED after DONE_NOT_CLOSED (an open issue owed a close), and
PARKED_DUE after REVISIT (a triaged issue back to triage by time). `refined` is true for
BLOCKED, TRIAGED and WITH_PERSON only; the table above omits the column.

Spec 160 (S-160-13, S-160-14) adds MARKER_MALFORMED and UNREAD at tier 6's places 1 and 2, ahead
of every state the agent acts on, and moves each other tier 6 place two down, its order kept.
Spec 160's D-199 (S-160-33) adds LEGACY at tier 6's place 3, right after them, and moves each
later tier 6 place one down, its order kept.

### Who reads it

Adds: `triage_state.py --states`

- **`triage_state.py`:** `ACTION` is the rows with a tier and `ORDER` is the rows' order; no
  other list of state names is left. `triage_state.py --states` prints the table, one line per
  row, with no repo and no GitHub read; with `--json`, one JSON object per row with every
  column. Each `--json` issue row gains `tier`, `place`, `holder` and `step` from its state's
  row (additive; the readings the gate keeps in its snapshot accept them)
- **`watch_state.py`**, which already loads `triage_state.py` as `TRIAGE`: `TRIAGE_ACTION`,
  `DECIDED_STATES` and `BY_PULL_REQUEST` are read from `TRIAGE.STATES`. Its `TIERS` keeps only
  which rows a `--tier` read prints (`ISSUES`, `NEEDS_DECISION`, `PRS_PARKED`, ...); which
  states go into tier 4's and tier 6's `ISSUES` rows comes from the table's `tier` and `row`
- **The package**, `src/shipmill/`: one loader, `shipmill.triage_states`, loads the wheel's
  `triage_state.py` once through `importlib.util.spec_from_file_location`, as
  `decision_label._triage()` does today (that loader moves there and both read it). It turns
  each row's `holder` and `step` into `Holder` and `Step` at load and raises `ReleaseError` on
  a value it doesn't know, so the package's strict types never see a bare string. Skill scripts
  still import nothing from the package
- **`walk.py`:** `TIERS` keeps its watch kinds and builds tier 4's and tier 6's `ISSUES <state>`
  kinds from the rows with `row` `ISSUES`, in `place` order, with `SPEC_UNSPLIT` kept in its
  slot. `UNPLACED` stays for a watch kind no tier names, and no triage state reaches it
- **`item_status.py` and `status.py`:** `ISSUE_LINES` is removed. An open issue's bucket is
  `needs decision` when its question is open and `upgrade` when an upgrade names it, as today;
  otherwise it is computed from its state's holder and step:

  | Step | Holder | Bucket |
  |---|---|---|
  | land | any | in progress |
  | triage | agent | to triage |
  | build | agent | to build |
  | build | nobody | in progress |
  | none or person | nobody, postponed, people | parked |
  | anything else | | open |

  The `status` picture groups its issue lines by the same function. `explain()` takes the stage
  it checks from the row's step (triage, fix for build, land), not from the bucket.
  `status --item`'s `bucket` field and its values stay. `CLOSED_LINES`, the closed issues'
  lines, keeps its text and reads its states from the rows `triage_state.py` reads on closed
  issues

### What changes for a user

The buckets every state reads today stay the same, and `--json` gains fields only. Three
readings change, each where today's copy disagreed with the walk:

- PARKED_DUE, DECLINE_RECHECK and OPPORTUNITY_CLOSED are handed in their place, not last in
  tier 6 by number
- An issue reading AGENT_DRAFT is in the land stage in `status --item`, as the walk hands it
  (tier 3, and only when land isn't `observe`): the gate's condition names step `land` and is
  checked against the land level, not fix
- An issue reading UNTRUSTED names the maintainer as its holder with step `triage` (D-16: only
  an interactive session takes it), where today it names no condition and `queue` reads it
  `nobody`

## Acceptance criteria

- S-127-1: `triage_state.py` holds `STATES`, one row per state it returns with every column of
  the table; a test refuses a state the script can return that has no row, a row whose holder
  or step isn't a `Holder` or `Step` value, an action row with no tier, and two rows of one tier
  with one place
- S-127-2: `triage_state.py --states` prints every row with no repo argument and no GitHub
  read, and with `--json` one object per row with every column; each `--json` issue row carries
  its state's `tier`, `place`, `holder` and `step`
- S-127-3: `triage_state.py`'s `ACTION` and `ORDER` and `watch_state.py`'s `TRIAGE_ACTION`,
  `DECIDED_STATES` and `BY_PULL_REQUEST` are derived from `STATES`, and neither script holds
  another literal list of triage state names
- S-127-4: `walk_order.py`'s tier 4 and tier 6 `ISSUES` kinds are built from the table in place
  order; for the states it names today the order is unchanged, and no triage state's kind reads
  `UNPLACED`
- S-127-5: PARKED_DUE, DECLINE_RECHECK and OPPORTUNITY_CLOSED are handed at their places:
  after REVISIT, after VERIFY_CLOSED and after DONE_NOT_CLOSED
- S-127-6: `watch_state.py`'s `TIERS` names only watch rows, and a `--tier 4` and `--tier 6`
  read prints the same rows as before for the same fixture
- S-127-7: `ISSUE_LINES` is gone; for every open state the bucket comes from the holder and
  step function and equals the bucket that state reads on `main` at 6c0df490, and the `status`
  picture's issue groups are unchanged
  - Amended by #3967: the groups are the answer's (S-009-37), each triage state in one of them
- S-127-8: `explain()` takes its stage from the state's step; an AGENT_DRAFT issue's gate
  condition names step `land` and is checked against the land level
- S-127-9: dropped in #3048, see D-205: for each state, the conditions of its plain reading name the row's holder; a note or
  verdict changes the holder only on a row marked `refined`
- S-127-10: dropped in #3048, see D-205: an UNTRUSTED issue's `status --item` names a condition the maintainer clears with
  step `triage`, and `queue` lists it under the maintainer
- S-127-11: the package reads the table through one loader of the wheel's `triage_state.py`,
  and a row with an unknown holder or step raises `ReleaseError` at load
- S-127-12: each row has a test, named with its state, that builds the row's fact and reads the
  state; a test over `STATES` fails for a row with none

## Out of scope

- Merging or retiring states: W-4 (#2356) counts how often each occurs, and a merge is its own
  change made in this table
- The watch kinds of tiers 1, 2, 3, 5 and 7 and the intake, plan, goal, project and upstream
  report states (`docs/state-model.md` 3.4 places their tiers in the same table later); they
  keep their lists here
- The pull request buckets (`to land`, `to merge`, `parked`, `drafts`), read from watch rows,
  not triage states
- The state labels: `holder:` and `step:` stay written from `queue`'s record (spec 117), and
  the pick never reads them (D-142); the label registry is W-3 (#2355)
- The start predicate (W-5, #2352), which decides whether a handed state may start

## Decisions relied on

- D-5
- D-16
- D-58
- D-67
- D-87
- D-154

## Issues

- shipmill/shipmill#2430: S-127-1, S-127-2, S-127-12
- shipmill/shipmill#2431: S-127-3, S-127-4, S-127-5, S-127-6
- shipmill/shipmill#2432: S-127-7, S-127-8, S-127-9, S-127-10, S-127-11

## Verification

Checked on main at 2c2a6192, after its build issues closed (#2430 by #2434, #2431 by #2435,
#2432 by #2436). The tests naming each criterion pass there (`tests/test_state_table.py`,
`tests/test_state_table_readers.py` and `tests/test_state_table_package.py`, 257 passed).
Nothing ran against GitHub.

- S-127-1: read `triage_state.py`'s `STATES`; `triage_state.py --states` printed 36 rows whose tier, place, row, holder, step, refined, fact and writer match the spec's table, `refined` set on BLOCKED, TRIAGED and WITH_PERSON only; `test_s127_1_*` in `tests/test_state_table.py`, including the refusals of a broken table, passing; holds
- S-127-2: `triage_state.py --states` with no repo argument printed every row at once, and `--states --json` printed 36 objects, each with every column; read `row_fields`, which adds `tier`, `place`, `holder` and `step` to each `--json` issue line; `test_s127_2_*` in `tests/test_state_table.py`, passing; holds
- S-127-3: read `triage_state.py`'s `ACTION` and `ORDER` and `watch_state.py`'s `TRIAGE_ACTION`, `BY_PULL_REQUEST` and `DECIDED_STATES`, each a comprehension over `STATES`; loaded, `ACTION` is the 26 tiered rows and `ORDER` the rows' order; `test_s127_3_*` in `tests/test_state_table_readers.py`, including the scan for another literal list, passing; holds
- S-127-4: read `walk.py`'s `issue_kinds`, `tier_6` and `tiers_from`; loaded `walk.TIERS`: tier 4 is `VETOED, ISSUES DECIDED`, tier 6 keeps the 21 states it named at 6c0df490 in the same order with `SPEC_UNSPLIT` after UNBLOCKED, and every one of the 24 `ISSUES` rows has a kind in a tier, so none reads `UNPLACED`; `test_s127_4_*` in `tests/test_state_table_readers.py`, passing; holds
- S-127-5: in the loaded `walk.TIERS`, tier 6 puts DECLINE_RECHECK right after VERIFY_CLOSED, OPPORTUNITY_CLOSED right after DONE_NOT_CLOSED and PARKED_DUE right after REVISIT; `test_s127_5_*` in `tests/test_state_table_readers.py`, passing; holds
- S-127-6: read `watch_state.py`'s `TIERS`: tier 4 is `VETOED, ISSUES, NEEDS_DECISION` and tier 6 is `ISSUES`, watch rows only; `test_s127_6_*` in `tests/test_state_table_readers.py`, comparing a `--tier 4` and `--tier 6` read of one fixture with the rows before, passing; holds
- S-127-7: `git grep ISSUE_LINES` in `src` and `skills` finds nothing; read `triage_states.bucket_of` and `issue_bucket`, the spec's step and holder table, read by `item_status.bucket` and `status.py`'s picture; `test_s127_7_*` in `tests/test_state_table_package.py`, comparing every open state's bucket with the one it read at 6c0df490, passing; holds
- S-127-8: read `item_status.explain`, which takes the stage from `stage_of(issue.state)`, and `gate_conditions`, which hands an issue in the land stage whenever land isn't observe; `test_s127_8_*` in `tests/test_state_table_package.py`, an AGENT_DRAFT issue naming step `land` at land propose and act and nothing at observe, passing; holds
- S-127-9: dropped in #3048, see D-205: read `item_status.py`'s `issue_conditions`; `test_s127_9_*` in `tests/test_state_table_package.py`, each open state's plain reading naming its row's holder and a note or verdict changing the holder only on BLOCKED, TRIAGED and WITH_PERSON, passing; holds
- S-127-10: dropped in #3048, see D-205: read `item_status.py`'s UNTRUSTED condition, held by the maintainer with step `triage` and cleared by an interactive session (D-16); `test_s127_10_*` in `tests/test_state_table_package.py`, its `status --item` condition and `queue` listing it under the maintainer, passing; holds
- S-127-11: read `shipmill/triage_states.py`, whose `script()` is the package's one `spec_from_file_location` of the wheel's `triage_state.py` (`decision_label._triage` and `walk.TIERS` read through it; `status.py` and `gate.py` only run it as a command), and `parse`, which raises `ReleaseError` on an unknown holder or step; `test_s127_11_*` in `tests/test_state_table_package.py`, passing; holds
- S-127-12: `specs.py coverage --spec 127` lists one `test_s127_12_state_<name>` per row, 36, and `test_s127_12_every_row_has_a_test_named_with_its_state` checks `STATES` against them; all in `tests/test_state_table.py`, passing; holds
