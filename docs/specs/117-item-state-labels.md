# S-117: Each open item carries its state as labels: who holds it, the kind of its next step, the zone of its question

status: built
serves: G-4

## Problem

The maintainer can't read an item's state from GitHub's own pages: "an item's state can be read
without reading the item whole and going through its comments" is what was asked for
(shipmill/shipmill#2136, grouped into shipmill/shipmill#2147, which the maintainer accepted on
2026-12-04). shipmill works out one state per open item, and only its commands show it:

- Who holds an item is in no label. `shipmill queue` (spec 094) puts every open item on one of
  seven holders, and that read took about 20 s on shipmill/shipmill on 2026-12-04
- The kind of the next step shows only as the free text of a condition's `clears`, so nothing
  tells an item the maintainer settles with a number from one that needs weighing, or from one
  that only waits for the gate
- The zone of an open question is a hidden line of its comment (`<!-- shipmill:zone scope -->`,
  D-130), so GitHub can't list the `scope` questions apart from the `security` ones

More than half of the repo's 28 labels say something of a state, each set by a different step,
and none says whose turn it is. The maintainer ruled out a second tracker: every item, question
and answer lives on GitHub, so the state belongs on the item itself.

Two facts of the code shape the design. Placing one item takes the whole repo's read:
`status --item` reads `triage_state.py`'s states of every open issue, the open pull requests
and `watch_state.py`'s rows, as `queue` does, so no command knows an item's new holder without
that read. And a gate tick builds no such picture: it reads `watch_state.py`'s rows tier by
tier (spec 046).

## Behaviour

This adds to spec 088 (`status --item`), spec 094 (`queue`), spec 046 (the gate's tick and its
change check), and specs 107 and 108 (the relayed answers and moves), in
`src/shipmill/item_status.py`, `src/shipmill/queue.py`, `src/shipmill/agents.py`,
`src/shipmill/cli.py`, `src/shipmill/walk.py`, `src/shipmill/gate.py`, `src/shipmill/moves.py`
and `docs/install.md`. It leaves the idle hand (specs 061 and 089), the parked clock (spec 092)
and a project's idle clock (spec 106) as they are.

Adds: `src/shipmill/state_labels.py`, `--clear`, `state_labels`, `labels.json`, `step_kind`
Adds: `holder:maintainer`, `holder:agent`, `holder:attention`, `holder:people`
Adds: `holder:elsewhere`, `holder:postponed`, `holder:nobody`
Adds: `step:decide`, `step:accept`, `step:build`, `step:land`, `step:person`, `step:intake`, `step:triage`

### The kind of the next step

Every condition `src/shipmill/item_status.py` builds names the kind of step that clears it, a
typed value beside its `clears` text, so the kind is read from the code that prints the step
and never from the text:

| Kind | Who clears | The step |
|---|---|---|
| `decide` | the maintainer | Answers a question on the item or settles it in their own words: a needs-decision question, a goal review, a project's continue, hold or stop, a declined or duplicate issue that waits to be closed, an upstream report nobody took |
| `accept` | the maintainer | Accepts, declines or edits a proposal: an opportunity, a goal's plan, a goal proposal |
| `land` | the maintainer or an agent | A pull request moves to its merge: the maintainer's own merge ("merge it once you have read it"), or a session that reviews it, rebases it, addresses its review or fixes its checks |
| `build` | an agent | The work itself: an issue triaged to implement that the gate takes up, the App's own draft that a session resumes |
| `intake` | an agent | A product intake pass: it groups a request, proposes or files a plan, posts its outcome, or makes a project's move |
| `triage` | an agent | A triage pass: a verdict on a new issue, the spec gate's feature verdict and spec, a close |
| `person` | a person | A person's step: the assignees of a person's item (the maintainer included, when it is assigned to them), the reporter's answer, a draft's author |

A condition whose `who` is `event` (a check finishing, a window opening, another item closing, a
timer, a release) has no kind, and neither has one the gate's record holds (holder `attention`,
spec 091: a retry's back-off, an idle hand, a pause), whoever clears it: the item needs
attention, and no step of the table moves it. Every other condition, whose `who` is the
maintainer, an agent or a person, has exactly one, and building a condition otherwise is
refused, so a new condition can't be added without its kind.

`queue --json` and `status --item --json` carry it as a new key, `step_kind`, which leaves the
schema at 1 (S-094-9): each condition has `"step_kind"`, the kind or `null`, and each item
record has `"step_kind"`, the kind of the condition that places it (with `via`, that of the
item it counts with), beside its `why` and `clears`. The key is not `step`: `status --item
--json` already carries `step`, the item's hand-off (spec 088), which keeps its meaning. The
text of `queue` and `status --item` stays as it is.

### The labels

One function (`src/shipmill/state_labels.py`) gives an open item's state labels from its
`queue` record and the zone of its open question:

- `holder:<holder>`, always, one of the seven holders of spec 094 as `queue --json` names them
- `step:<kind>`, when the record has a kind
- `zone:<id>`, when the item has an open question whose zone is read (below)

Every label whose name starts with `holder:`, `step:` or `zone:` is a state label; shipmill
writes them and nobody sets one by hand. No other label is read or changed here: `needs-decision`,
`postponed`, `blocked`, `planned` and the rest keep their meaning and their writers.

The zone is the item's own question's: for an open item that carries the `needs-decision`
label, the zone line of its newest needs-decision question by the App or an OWNER, MEMBER, or
COLLABORATOR, found by the reader the label's own guard uses (`src/shipmill/decision_label.py`,
`triage_state.py`'s `question`), when it names a known zone id (D-130). An item without the
label, with no such question, or whose question names no known zone has no `zone:` label. An
item without the `needs-decision` label has none of its comments read.

### `shipmill labels`

`shipmill labels [--item N]... [--dry-run] [--clear] [--json] [--repo PATH]` sets the state
labels of the open issues and pull requests of the checkout's repo to what the function gives:
of every open item, or with `--item`, repeatable, of the open items named. It is a command of
its own because `queue` reads only and writes nothing (spec 094).

It reads the repo's facts once, as `queue` does, with no `status --item` and no read per item
but the zone's: one paged read of the open items' labels, and the comments of each item it
sets that is labelled `needs-decision`. Then, for each item whose state labels differ from the
function's, it adds the missing ones in one call and removes each one that shouldn't be there.
An item whose state labels already match gets no write, so a second run right after the first
writes nothing. A state label the repo lacks is created before its first use, with a
description naming what it says and that shipmill writes it.

It prints one line per item it changes, `#N <kind>: +holder:agent +step:build
-holder:maintainer`, then `K changed, M unchanged`. `--json` prints one object:

```json
{"schema": 1, "repo": "owner/name", "created": ["step:build"],
 "items": [{"number": 2136, "kind": "issue",
            "labels": ["holder:agent", "step:build"],
            "add": ["holder:agent", "step:build"], "remove": ["holder:maintainer"]}]}
```

with one record per item it sets, ascending, `labels` what the function gives, and `add` and
`remove` empty for an item that matches. An `--item` that names no open item exits 2 before
any write.

`--dry-run` prints the same and writes nothing. `--clear` treats every item's state labels as
none, so it removes them from the open items; it is how a repo that switches the labels off
takes them down.

The writes go out as every write of `shipmill gh` does (D-54, spec 082): as the App with
`[agents] app_id`, as the host's login with `identity = "host"`, and refused with exit 2 before
any write where `shipmill gh` would refuse one. A failed read exits 2 and writes nothing. A
failed write exits 2 naming the item, and the items already written stay written: the next run
finishes the rest.

Run with no `--item`, it writes on every open item whose labels differ, and each write moves
that item's `updatedAt`, which the gate reads as somebody's change (below): an idle subject is
handed once more, and a parked or idle clock starts again. That is the price of labelling a
whole repo at once, when the labels are switched on or taken down; `docs/install.md` says so.

### The switch

A new `[agents]` key, `state_labels` (`src/shipmill/agents.py`), a boolean, defaults to
`false`: a release that carries this spec writes no label in a repo whose owner didn't choose
it (D-4, D-63). Without `state_labels = true`, `shipmill labels` exits 2 naming the key and
writes nothing; `--dry-run` and `--clear` run either way. `docs/install.md` documents the key,
the three groups, and that the labels are shipmill's to write.

### `status --item`

`status --item N --json` also carries `"labels"`, the item's state labels as the function
gives them, the zone read for that one item. It equals the `labels` of N's record in `shipmill
labels --dry-run --json`.

### A move writes its item's labels

`decision answer` and `goal-plan answer` (spec 107) and `project` and `opportunity` (spec 108)
already read `status --item` for the item they wrote on, to print its state line (S-108-13).
Today that is the text form, which places no holder. With `state_labels = true`, each reads
`status --item N --json` in its place, once: it prints the same state line from that record
(`state: <bucket>; <the first condition's reason>`) and sets the item's state labels to the
record's `labels`, with no second read of the repo, so an answer relayed in a session shows on
the item at once. Without the key the move reads the text form as before. A closed item gets no
labels. A label write that fails prints one line on stderr saying the move is written and the
labels aren't, and leaves the command's exit code as it was.

### The gate reconciles the items somebody changed

A gate tick (`src/shipmill/gate.py`) with `state_labels = true` sets state labels after its
decision, as `shipmill labels --item` does, on the open items its change check
(`src/shipmill/walk.py`, spec 046) read as updated at or after the cursor: the updated issues,
and the open pull requests whose `updatedAt` is at or after it. The change check reads each
updated issue's `updatedAt` beside its number and labels, as it reads a pull request's already.
It leaves out:

- the subjects the tick handed to a session: the session writes on them, and they come back as
  updated
- an item whose `updatedAt`, as the change check read it, equals the one the reconcile
  recorded after its own last write on it: its only change since is that write

With no item left, the tick reads nothing for the labels. A tick whose change check listed no
updated item reconciles nothing, a sweep included.

The gate writes on no item nobody changed, because a label write moves the item's `updatedAt`,
and `updatedAt` is how the gate knows somebody wrote on an item: the idle hand and its wake
(specs 061 and 089, D-87, D-111), the parked clock (spec 092), a project's idle clock (spec 106)
and the tick's pre-check (D-118) all read it. A label written on an untouched item would wake
the idle subject whose state it reports, restart the clock that made it due, and do so again on
the next change of its label.

An item somebody changed has moved already. A hand's `at` is its tick's start and the cursor is
a walk's start less `CURSOR_OVERLAP`, so an item a later change check lists has an `updatedAt`
the walk reads as a change since any hand on it already (`untouched` in `walk.py`); only the
subjects the tick itself hands can be listed and still read untouched, which is why the
reconcile leaves them out. The clocks move by the time between the change and its label, a
tick or two.

One reading can still move. `woken` and `stirred` in `walk.py` compare the `updatedAt` of an
item a subject waits on with the `at` of the subject's hand. A subject handed after an item's
last change and before the reconcile's label on that item, in practice by the tick that writes
the label, whose session then leaves it with a waits-on marker naming that item (spec 089),
reads the label as the item's change after its hand: past `retry_hours` it is handed once more
where it would have gone idle, and goes idle on the walk after, since that hand is newer than
the label. That is one session, once, the walk's own bias (one more session, never a missed
one), and what any write on a waited-on item after the hand costs today.

The price is that a state that changes with no write on the item shows late: a check that
turned green, a conflict after the default branch moved, a waited-on item that closed, a veto
window or a back-off that ran out, a hand that went idle. Its labels are set with the item's
next change, by a session, a person or a move, or when `shipmill labels` is run by hand. The
maintainer's own turns nearly always start with a write on the item (a question, a proposal, a
hand-off), so those show at once; `holder:attention` shows least, since an idle hand is by
definition an item nobody wrote on.

The reconcile never fails a tick, as the prune doesn't (D-56): an error leaves the tick's
decision and exit code as they were, prints one line on stderr, and is recorded. `labels.json`
in the gate's state directory holds the last run and its own writes: `{"at": <when>,
"changed": <count>, "error": <its first line, or null>, "written": {"<number>":
"<updatedAt>"}}`, each written item's `updatedAt` read in one query after the writes, and
`written` keeping only the entries of the items the tick's change check listed: an item it no
longer lists comes back only with a newer `updatedAt`. The record decides only whether the
reconcile reads again for that item; no hand, wake or clock reads it (D-87). A tick run with `--dry-run` reconciles nothing and writes no `labels.json`.
The reconcile's reads run at the budget's `report` priority (spec 114), the lowest, so they
are refused before a tick's own reads are, and a refused read is an error like any other.

An item the reconcile wrote on, an issue or a pull request, still reads as updated on the
next tick, which walks once more for it and finds nothing new, as it does after a session's
write (shipmill/shipmill#1517); the reconcile reads nothing for it on that tick. The change
check's signature leaves the state labels out of each pull request's labels, so a `holder:`,
`step:` or `zone:` label on a pull request is no change of the signature. That spares no walk
while the pull request reads as updated; it keeps the signature a reading of what the walk
decides on, so the walk a gate's own write starts can be dropped in one place
(shipmill/shipmill#1517).

### What it costs

- Each change of an item's state labels adds label events to its timeline; GitHub sends no
  email for a label
- A reconcile is one read of the size of `queue`'s, one paged read of labels, one read of
  comments per item it sets that has a question, and one query after its writes, on a tick
  whose change check listed an item somebody changed
- Until shipmill/shipmill#1517 is built, a reconcile that wrote on an item, an issue or a pull
  request, costs one more walk on the next tick
- A subject handed by the tick that labels an item, whose session leaves it waiting on that
  item, costs one more session past `retry_hours` before it reads idle
- A label follows a change on its item by up to one tick, and a state that changed with no
  write on the item by as long as nobody writes on it; `status --item` stays the reading with
  the reason and what clears the item

## Acceptance criteria

- S-117-1: a condition whose `who` is maintainer, agent, or person and that the gate's record doesn't hold carries exactly one step kind, one whose `who` is event or that the gate's record holds carries none, and building a condition otherwise raises
- S-117-2: the conditions `item_status.py` builds carry the kinds of the table: an open needs-decision question `decide`, an opportunity or a plan waiting on the maintainer `accept`, the maintainer's own merge and a session's rebase, review or check fix `land`, an issue the gate takes up to implement `build`, a product intake pass `intake`, a triage pass or the spec gate `triage`, a person's item or the reporter's answer `person`
- S-117-3: each condition of `queue --json` and `status --item --json` carries `step_kind`, and each item record carries the `step_kind` of the condition that places it, with `via` that of the item it counts with; `schema` stays 1, `status --item --json`'s `step` is unchanged, and the text of both commands is unchanged
- S-117-4: the labels function gives `holder:<holder>` for every record, `step:<kind>` only for a record with a kind, `zone:<id>` only when a zone is given, and nothing else
- S-117-5: an open item labelled `needs-decision` whose newest needs-decision question by the App or an OWNER, MEMBER, or COLLABORATOR has a zone line naming a known zone gets that zone; one with no such question, no zone line, or an unknown id gets none; an item without the label has no comments read
- S-117-6: `shipmill labels --dry-run` prints `#N <kind>: +<label> -<label>` for each open item whose state labels differ and `K changed, M unchanged`, and runs no command that writes; `--json` prints one object with `schema`, `repo`, `created`, and one record per item it sets with `number`, `kind`, `labels`, `add`, and `remove`; with `--item N` it sets only the items named, and an `--item` naming no open item exits 2
- S-117-7: `shipmill labels` adds an item's missing state labels in one call and removes each state label the function doesn't give, on issues and pull requests alike, and never adds or removes a label whose name doesn't start with `holder:`, `step:`, or `zone:`
- S-117-8: an item whose state labels already equal the function's gets no write, so a run over a repo that matches runs no command that writes
- S-117-9: a state label the repo lacks is created with its description before the first item gets it, and no label is created that no item gets
- S-117-10: `state_labels` defaults to false and accepts only a boolean; without `state_labels = true`, `shipmill labels` exits 2 naming the key and runs no command that writes, and `--dry-run` and `--clear` run
- S-117-11: `shipmill labels --clear` removes every state label from every open issue and pull request and adds none
- S-117-12: `shipmill labels` writes with the environment `shipmill gh` writes with, and exits 2 before any write where `shipmill gh` refuses a write
- S-117-13: `shipmill labels` reads the repo's facts once, the open items' labels in one paged read, and comments only of items labelled `needs-decision`; a failed read exits 2 and runs no command that writes
- S-117-14: `status --item N --json` carries `labels`, equal to the function's for N with its zone
- S-117-15: `docs/install.md` names `state_labels`, the `holder:`, `step:`, and `zone:` groups, and that shipmill writes them
- S-117-16: with `state_labels = true`, a tick sets state labels after its decision on the open issues its change check lists as updated and the open pull requests whose `updatedAt` is at or after the cursor, and on no other item; the change check reads each updated issue's `updatedAt` in its one query; a tick that lists none, a `--dry-run` tick, and a tick without the key reconcile nothing and run none of the reconcile's reads
- S-117-17: a reconcile that fails leaves the tick's decision and exit code unchanged, prints one stderr line, and writes its error to `labels.json`; its reads run at the `report` priority
- S-117-18: after its writes the reconcile records each written item's `updatedAt`, read in one query, under `written` in `labels.json`; a later tick leaves out an updated item whose `updatedAt`, as its change check read it, equals its entry and sets one whose `updatedAt` differs, and `written` keeps only the entries of the items the tick's change check listed
- S-117-19: with `state_labels = true`, `decision answer`, `goal-plan answer`, `project`, and `opportunity` read `status --item N --json` once, print the state line `state: <bucket>; <why>` from it, and set the open item's state labels to its `labels`; without the key they read the text form and write no label, and a closed item gets none
- S-117-20: a label write that fails after a move prints one stderr line saying the move is written, and the move's exit code is unchanged
- S-117-21: the reconcile leaves out the subjects the tick handed to a session
- S-117-22: the change check's signature is the same with and without a `holder:`, `step:`, or `zone:` label on a pull request, and differs with any other label added

## Out of scope

- A GitHub Projects field that mirrors the labels in one view across a product's repos: a separate request; the labels are the record
- Waits recorded as GitHub's native blocked-by relation wherever both ends have an issue (`chains.py link --blocked-by` writes it for the holds it links today): a separate request
- Retiring or renaming the older state labels (`postponed`, `blocked`, `held`, `focus`, and the rest), and reading any state from a state label: they are output only
- The text of `queue` and `status --item` (shipmill/shipmill#2133, shipmill/shipmill#2139)
- State labels on closed items: they keep the ones last written, and `--clear` covers open items
- A fleet form: each repo's gate reconciles its own
- Labels for a state that changed with no write on the item, set by the gate on its own: that needs every reading of `updatedAt` to tell the gate's label from somebody's change, in the walk, the pre-check, `triage_state.py` and `intake_state.py`, and a rule beside D-87 for the record that would decide it; a later spec, if the lag hurts
- The walk a gate's own write starts on the next tick (shipmill/shipmill#1517)
- Webhooks in place of the tick (spec 046's own out of scope)

## Decisions relied on

- D-4: the switch is a key of `.github/shipmill.toml`
- D-54: the labels are written through the path `shipmill gh` writes by, as the identity the repo's config chooses
- D-56: the reconcile follows the prune's rule, after the decision and never failing a tick
- D-58: the change check is the tick's one question to GitHub about change, and it names the items the reconcile sets
- D-87: an idle subject waits until it changes, and the state directory decides no hand: the gate labels no item nobody changed, and `labels.json` decides only the reconcile's own read
- D-111: the gate writes nothing to GitHub to wake anything, so it writes no state label on an untouched item
- D-118: the tick's pre-check reads an item's `updated_at`, which a label on an untouched item would move
- D-63: the new key's default changes nothing for a config that loads today
- D-130: a needs-decision question names its zone on a zone line

## Issues

The build issues, filled in once they are filed: one `- owner/repo#N: S-NNN-1, S-NNN-2` per
line, naming the criteria that issue delivers. Each criterion belongs to exactly one.

- shipmill/shipmill#2149: S-117-1, S-117-2, S-117-3
- shipmill/shipmill#2150: S-117-4, S-117-5, S-117-6, S-117-7, S-117-8, S-117-9, S-117-10, S-117-11, S-117-12, S-117-13, S-117-14, S-117-15
- shipmill/shipmill#2151: S-117-16, S-117-17, S-117-18, S-117-19, S-117-20, S-117-21, S-117-22

## Verification

- S-117-1: `test_s117_1_*` (tests/test_step_kinds.py) builds every condition of the open-item explanations and refuses one somebody clears without a kind and an event's or the gate's record's with one, holds
- S-117-2: `test_s117_2_*` (tests/test_step_kinds.py) reads the kind of each issue verdict in the table, of a pull request's conditions, and of the stage the gate takes an issue up at, holds
- S-117-3: `test_s117_3_*` (tests/test_step_kinds.py) reads `step_kind` in `queue --json` and `status --item --json` beside the unchanged `step`, schema, and text, holds
- S-117-4: `test_s117_4_*` (tests/test_state_labels.py) gives the labels of every holder with and without a kind and a zone, and a description for each, holds
- S-117-5: `test_s117_5_*` (tests/test_state_labels.py) reads the zone from the newest trusted question's zone line, none without one or with an unknown id, and comments only of an item labelled `needs-decision`, holds
- S-117-6: `test_s117_6_*` (tests/test_state_labels.py) runs `labels --dry-run` in text and JSON, with `--item`, and with an `--item` that is no open item; on shipmill/shipmill on 2026-12-04 `shipmill labels --dry-run` printed a line for each of the 145 open items and `145 changed, 0 unchanged`, exit 0, and wrote nothing, holds
- S-117-7: `test_s117_7_*` (tests/test_state_labels.py) adds in one call, removes one by one, leaves every other label, and stops at a failed write keeping what is written, holds
- S-117-8: `test_s117_8_*` (tests/test_state_labels.py) runs over a repo whose labels match and counts no write, holds
- S-117-9: `test_s117_9_*` (tests/test_state_labels.py) creates a label the repo lacks, with its description and colour, before its first use, holds
- S-117-10: `test_s117_10_*` (tests/test_state_labels.py) loads the key's default and a non-boolean, and runs the command without it, with `--dry-run`, and with `--clear`, holds
- S-117-11: `test_s117_11_*` (tests/test_state_labels.py) clears every state label of every open item and adds none, holds
- S-117-12: `test_s117_12_*` (tests/test_state_labels.py) reads the environment each write runs with, and the exit 2 with no write where `shipmill gh` refuses one; no label was written to GitHub by hand: the first real writes come with the pull request that sets the key in this repository, holds
- S-117-13: `test_s117_13_*` (tests/test_state_labels.py) counts one read of the facts, one of the open items' labels, and comments only under a question, and a failed read's exit 2 with no write, holds
- S-117-14: `test_s117_14_*` (tests/test_state_labels.py) reads `labels` in `status --item N --json` and compares it with the function's; on shipmill/shipmill on 2026-12-04 `status --item 2151 --json` carried `"step_kind": "land"` and `"labels": ["holder:agent", "step:land"]`, holds
- S-117-15: `test_s117_15_*` (tests/test_state_labels.py) reads `docs/install.md` for the key, the three groups, and whose the labels are, holds
- S-117-16: `test_s117_16_*` (tests/test_state_labels_gate.py) reads each updated item's `updatedAt` from the change check's one query, runs a tick through `gate()` that sets the listed items and no other, and ticks that list none, run dry, or have no key and make none of the reconcile's reads, holds
- S-117-17: `test_s117_17_*` (tests/test_state_labels_gate.py) fails the reconcile and compares the decision with a tick without it, reads the one stderr line and `labels.json`'s error, and reads `SHIPMILL_GH_PRIORITY=report` in the environment of every read; a gate runs it only from the release that carries it, so no tick ran it against GitHub yet, holds
- S-117-18: `test_s117_18_*` (tests/test_state_labels_gate.py) records the written items' `updatedAt` from one query, leaves out an item listed with that `updatedAt` on the next tick, sets one listed with a newer one, and drops the entries of the items no longer listed, holds
- S-117-19: `test_s117_19_*` (tests/test_state_labels_gate.py) runs `project focus` and `opportunity accept` with the key and reads the one `--json` read, the state line, and the label calls, runs a move without the key and a decline, and reads the JSON record strictly; the move's reader gave `state: parked; waits on shipmill/shipmill#2150 (open)` and those two labels from that real record, the line the text form gives; that `--json` read took 4 min 58 s there against the text form's 20 s, since `status --item --json` reads the full report's rows for an item that links, which is past the 180 s a move waits, so on a repo that size a move on such an item prints its failed-read line and sets no label until that read is made cheaper (a follow-up, to settle before the key is set there), holds
- S-117-20: `test_s117_20_*` (tests/test_state_labels_gate.py) fails the label write after a move and reads exit 0, the state line, and the one stderr line, holds
- S-117-21: `test_s117_21_*` (tests/test_state_labels_gate.py) runs a tick that hands PRS_OPEN #3 and sets only the other listed item, and a later tick that hands nothing and sets #3, holds
- S-117-22: `test_s117_22_*` (tests/test_state_labels_gate.py) signs a pull request with and without a `holder:`, `step:`, or `zone:` label and with another label added, holds
