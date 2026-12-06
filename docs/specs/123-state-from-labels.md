# S-123: A tick, queue and status --summary read each open item's state from one list query

status: built
serves: G-14

## Problem

Spec 117 writes `holder:`, `step:` and `zone:` labels that only display a state the full read
has already computed, so they add reads and writes and save none (shipmill/shipmill#2208):

- with `state_labels` on, every tick whose change check lists an item somebody changed runs a
  reconcile, one read of the size of `queue`'s (about 20 s on shipmill/shipmill), a labels read
  and a query after its writes, and each label write moves the item's `updatedAt`, so the next
  tick walks once more and finds nothing new
- to pick its next item, every tick that walks reads tier 4 (the comments of every item
  labelled `needs-decision` or `decided`) and tier 6 (`triage_state.py` over every open issue),
  whatever changed: a check that finished on a pull request, a workflow run, a land window
  opening
- `queue` and `status --summary` each run the whole-repo read; `status --summary` took 9 to
  11 s on a 20-issue repo (shipmill/shipmill#1995), and the full report over 600 s here
  (shipmill/shipmill#2256)

On 2026-12-06 the App installation that writes for the shipmill org ran out of its 5000
requests an hour, spent mostly by these reads. The maintainer accepted #2208 as `expedite` and
added that `status --summary` and `queue` read from the same list query.

One query lists what those reads need to start from: every open issue and pull request with
its labels, its `updatedAt`, and an issue's GitHub-native blocked-by relations with each
blocker's state and `closedAt`. On shipmill/shipmill on 2026-12-06 it read 127 issues and 12
pull requests for 3 GraphQL points.

## Behaviour

This changes spec 117 (`state_labels`, `labels.json`), spec 046 (the tick's walk of the
tiers), spec 094 (`queue`) and spec 091 (`status --summary`), in `src/shipmill/item_list.py`
(new), `src/shipmill/walk.py`, `src/shipmill/gate.py`, `src/shipmill/label_reconcile.py`,
`src/shipmill/queue.py`, `src/shipmill/status_summary.py`, `src/shipmill/cli.py` and
`docs/install.md`. Everything here runs only with `[agents] state_labels = true`; without it
every command reads as before.

Adds: `src/shipmill/item_list.py`, `listed.json`, `labels.json`, `handed.json`, `--full`

### The list read

`src/shipmill/item_list.py` reads the open items in one paged GraphQL query, 100 issues and
100 pull requests a page: each one's number, title, `updatedAt` and labels (the first 50), and
for an issue its blocked-by relations (the first 20), each with its repo, number, state and
`closedAt`. A page that is not that shape is refused; nothing is guessed.

Each listed item's state is read from its labels alone: its holder is its one `holder:` label
(an item with none, or with more than one, is unlabelled), its step kind its one `step:` label,
its zone its one `zone:` label. An issue waits on its open blockers.

### The tick reads tiers 4 and 6 only when an item is due

A walk with `state_labels = true` that reaches tier 4 reads the list once, before it reads tier
4, and then reads tiers 4 and 6 only when the list names an item that is due. An item is due
when any of these holds:

1. the gate has no `listed.json`, the change check is forced, the tick is a sweep tick (once
   per `sweep_hours`, spec 112), or a claim the last walk honoured lapsed (spec 102)
2. an open issue or pull request whose `updatedAt` is at or after `listed.json`'s `at`, save
   one whose `updatedAt` is the one the reconcile's own last write left on it (`labels.json`'s
   `written`): somebody wrote on it since the tiers were last read
3. an open issue with a blocker that closed at or after `listed.json`'s `at`, or an item
   `listed.json` holds open that the list no longer names: a wait ended, a question was freed,
   or a spec merged, with no write on an open item
4. a hand in `handed.json` of a tier 4 or tier 6 subject (`ISSUES <state> #N` or `VETOED #N`)
   whose item is open, and that the walk would hand again or re-mark: past `retry_hours` and
   not idle, or idle and due after `idle_days` (spec 092), or idle and waiting on an item the
   change check didn't read or read as updated after the hand; or a hand keyed by an item's
   fingerprint (an item with no subjects, as `SPEC_UNSPLIT`) past `retry_hours`

With an item due, the walk reads both tiers as it does today, and so briefs the session it
hands from the same rows as before. With none, it reads neither tier and records neither as
read (so the snapshot names neither, and a session reads them itself), keeps the hands of tier
4 and 6 subjects of open items as they are, idle marks included, and every hand keyed by
fingerprint within `retry_hours` (a skip can't tell a tier 6 one from a gone item's of a tier it
read, so a gone item's waits out its `retry_hours`), and drops those of items no longer open.
With `[agents] questions` (spec 120), the items waiting on the maintainer are then
the open items labelled `needs-decision` on the list, and the walk holds no build row, since it
read none.

`listed.json` in the gate's state directory holds `{"at": <time>, "open": [<n>, ...]}`: the
start, less `CURSOR_OVERLAP`, of the last walk that read both tiers and handed an item of
neither, and the numbers its list read open. A real tick writes it once its walk read tiers 4
and 6 and handed from neither. A walk that handed an item of tier 4 or 6 deletes it, since the
rows after the one it handed are left unhanded, so the next walk reads both tiers again until
one hands from neither. A walk that stopped before tier 4, a skipped one and a dry run leave
it as it is. It is a cache of what the gate read: deleted, the next walk reads both tiers. A
malformed file fails the tick with its path and the command that deletes it.

What a skip costs: a state that changes with no write on the item and no hand of its own, by
time alone (a veto window running out, `parked_days`, a hand-off falling due), is read on the
next walk that reads the tiers, at the latest on the next sweep tick, which always reads them.

### The labels are corrected once per sweep

The per-tick reconcile of spec 117 goes: a tick reconciles the state labels on a sweep tick
alone, after its decision, over every open item, as `shipmill labels` does, at the budget's
`report` priority, and never fails the tick (D-56). `labels.json` keeps its shape: `at`,
`changed` (how many items the reconcile corrected, the measure of the writers' defects), `error`
(its first line, or null) and `written` (each written item's `updatedAt`, read in one query
after the writes; replaced by each reconcile). A dry run reconciles nothing.

A state label set by hand is overwritten: the labels are shipmill's. A move (`decision answer`,
`goal-plan answer`, `project`, `opportunity`) still writes its own item's labels at once
(S-117-19).

### `queue` and `status --summary` read the labels

With `state_labels = true`, `queue` and `status --summary` read the list instead of the repo's
facts, and `--full` reads the facts as before.

`queue` places each open item on the holder its label names, its `step_kind` the one its label
names, its `waits_on` its open blockers as `owner/name#N`, its `why` `labelled <its state
labels>`, its `clears` `the step its labels name; queue --full says why`, and no conditions,
link or blocks. An unlabelled item is placed on no holder: the text prints it on a line of its
own, `  not labelled yet: #N, #M (shipmill labels places them)`, after the holders, and `--json`
lists it under `"unlabelled"`. `--json` adds `"read": "labels"` (or `"full"` for the full read);
both keys are added, so `schema` stays 1. `queue --fleet` reads each repo by its own config.

`status --summary` folds each item's holder label onto its four lines (S-094-13), and prints the
unlabelled ones on a line `not labelled` after them when there are any; `--json`'s `split` adds
`"unlabelled"` with them. It reads the list, the default branch's last landed pull request and
the gate's state files, and runs no `watch_state.py`.

## Acceptance criteria

- S-123-1: the list read is one paged GraphQL query of the open issues and pull requests with their number, title, `updatedAt`, labels, and an issue's blocked-by relations with each blocker's repo, number, state, and `closedAt`; a page of another shape is refused
- S-123-2: a listed item's holder, step kind, and zone are its one `holder:`, `step:`, and `zone:` label, none with zero or several, and its open blockers are those whose state isn't closed
- S-123-3: with `state_labels = true`, a walk that reaches tier 4 reads the list once, and with no item due reads neither tier 4 nor tier 6, names neither among the tiers it read, and hands an item of a later tier as before
- S-123-4: an item is due when there is no `listed.json`, the change check is forced, the tick sweeps, or a claim lapsed; when an open item's `updatedAt` is at or after `listed.json`'s `at` and isn't its `labels.json` `written` entry; when an open issue's blocker closed at or after `at`, or an item `listed.json` holds open is no longer on the list; when a hand keyed by fingerprint is past `retry_hours`; and when a hand of a tier 4 or 6 subject of an open item is past `retry_hours` and not idle, idle and due after `idle_days`, or idle and waiting on an item unread or updated after the hand; with one due the walk reads both tiers
- S-123-5: a walk that skips the tiers keeps the hands of tier 4 and 6 subjects of open items with their idle marks and those keyed by fingerprint within `retry_hours`, drops those of items no longer open, and with `[agents] questions` counts the open items labelled `needs-decision` as waiting and holds no build row
- S-123-6: a real tick whose walk read tiers 4 and 6 and handed an item of neither writes `listed.json` with its walk's start less `CURSOR_OVERLAP` and the numbers its list read open; one that handed an item of tier 4 or 6 deletes it; a walk that skipped them or stopped before tier 4, and a dry run, leave it as it is; a malformed one fails the tick naming its path
- S-123-7: without `state_labels = true`, or from a source that has no list, the walk reads the tiers as before and reads no list
- S-123-8: a tick reconciles state labels only on a sweep tick, over every open item, and records `at`, `changed`, `error`, and `written` in `labels.json`; a tick that doesn't sweep, a dry run, and a tick without the key reconcile nothing; a failure leaves the decision and exit code as they are
- S-123-9: with `state_labels = true`, `queue` reads the list and not the repo's facts, places each item on its label's holder with its step kind and open blockers, lists unlabelled items apart, and adds `read` and `unlabelled` to `--json` with `schema` 1; `queue --full` reads as before and says `"read": "full"`
- S-123-10: with `state_labels = true`, `status --summary` reads the list and not `watch_state.py`, folds the holder labels onto its four lines, and prints the unlabelled items on a line of their own; `--full` reads as before
- S-123-11: `docs/install.md` says what `state_labels` now switches: the tick's list read, the reconcile once per `sweep_hours`, and `queue` and `status --summary` read from the labels

## Out of scope

- Writing the labels at each transition by the command that makes it (#2208's point 1) beyond the moves that write them today (S-117-19): the pick reads `updatedAt`, which every write moves, so a writer that leaves a label stale costs a read, never a missed item; the reconcile counts what it corrects, and a writer that shows up there gets its own issue
- Carrying `Depends on` lines into blocked-by relations: `chains.py link --blocked-by` writes the relation for the holds it links today; a hold written only as a line is read by `triage_state.py` as before
- Briefing a session from the labels alone: a tick that hands from tier 4 or 6 reads their rows, since a label can lag its item by up to `sweep_hours`
- Shrinking the pre-check's `--every` window (spec 103): a later change, once the tick's spend is measured
- The full report (`status` with no flag, shipmill/shipmill#2256): it reads every section by design; `status --summary` and `queue` are the reads this spec makes cheap

## Decisions relied on

- D-56: the reconcile follows the prune's rule, after the decision and never failing a tick
- D-58: the change check is the tick's one question about change; the list read is asked only by a walk that reaches tier 4
- D-87: the state directory decides no hand; `listed.json`, like `known.json`, is a cache of what the gate read, deleted with no loss but one more read. This spec records D-142, which refines the reading spec 117 gave D-87 (labels decide only the reconcile's own read)
- D-111: the gate writes nothing to GitHub to wake anything; the reconcile writes only on a sweep tick
- D-118: the pre-check stays the tick's trigger

## Issues

- shipmill/shipmill#2208: S-123-1, S-123-2, S-123-3, S-123-4, S-123-5, S-123-6, S-123-7, S-123-8, S-123-9, S-123-10, S-123-11

## Verification

- S-123-1: `item_list.read` read; one query pages issues and pulls on their own cursors, and a node, page or answer of another shape is refused, in `tests/test_state_from_labels.py`; holds
- S-123-2: `Listed.holder`, `step`, `zone` and `waits_on` read; none or two labels of a group read as none, a closed blocker isn't waited on, in `tests/test_state_from_labels.py`; holds
- S-123-3: `walk` with a `Pick` read; the list is read once at tier 4, a skip reads neither tier 4 nor 6 and names neither, and a later tier's item is still handed, in `tests/test_state_from_labels.py`; holds
- S-123-4: `due_items` and `prints_due` read; each of the four conditions, a close since the last read and a fingerprint hand past retry make the walk read both tiers, and a write the reconcile made doesn't, in `tests/test_state_from_labels.py`; holds
- S-123-5: a skip keeps tier 4 and 6 hands of open items with their idle marks and a `SPEC_UNSPLIT` hand by fingerprint in `handed.json`, drops closed ones, and at the questions limit counts `needs-decision` labels with no build row, in `tests/test_state_from_labels.py`; holds
- S-123-6: `listed.json` written with the open numbers after a walk that read both tiers and handed from neither, deleted by a hand from tier 4 or tier 6 (the next tick hands the second tier 6 item), left by a skip, a stop before tier 4 and a dry run, and a malformed one fails naming its path, in `tests/test_state_from_labels.py`; holds
- S-123-7: without the key or a source with no `listing` the walk reads both tiers and no list, in `tests/test_state_from_labels.py`; holds
- S-123-8: `label_reconcile.step` read; only a sweep tick reconciles, every open item, and records `labels.json`, a failure leaves the decision and exit code, in `tests/test_state_from_labels.py` and `tests/test_state_labels_gate.py`; holds
- S-123-9: `queue` with the key reads the list alone, places items by label, lists unlabelled ones apart with `read` and `unlabelled` and `schema` 1, and `--full` reads the facts with `"read": "full"`, in `tests/test_state_from_labels.py`; holds
- S-123-10: `status --summary` with the key reads the list and no `watch_state.py`, folds holder labels, prints the unlabelled line, and `--full` goes with `--summary` only, in `tests/test_state_from_labels.py`; holds
- S-123-11: `docs/install.md`'s `state_labels` paragraph read, in `tests/test_state_from_labels.py`; holds
