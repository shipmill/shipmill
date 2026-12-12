# S-130: The gate's walk alone decides whether build work starts, from one start predicate

status: draft
serves: G-23

## Problem

Whether build work starts is decided by several rules in several places (`docs/state-model.md`
2.2; shipmill/shipmill#2352, W-5 of the G-23 plan shipmill/shipmill#2367):

- blockers, the spec gate hold, the veto window and the revert hold are read by
  `triage_state.py`, which reads the issue BLOCKED; the gate never sees which hold it was
- claims (spec 102) and `[agents] questions` (spec 120) are tested in `walk.py`, each in its own
  branch of the walk; a session handed something else applies `questions` again in prose
- `[agents] wip` is decided in prose only: the session runs `triage_state.py --wip N` and starts
  no more than the room it prints. The gate hands NEEDS_PR rows the session then refuses: with
  `wip = 8` full it handed #2287, #2221 and #2124 again, each session wrote nothing, and `queue`
  listed 25 issues as `needs attention` whose only hold was `wip` (#2312); on 2026-12-05 eight
  such hands met the same full `wip` and waited two days on idle hands (#2336)
- "Ready to stack" (`skills/github-issue-triage/references/spec-gate.md`) is prose only: a
  dependent may start on its dependency's open pull request, and nothing checks that the pull
  request waits on no answer, so a dependent can build on code whose design is still open

And the list read of spec 123, from which the walk's due test reads, runs only with
`[agents] state_labels = true` (`src/shipmill/gate.py`), though the model reads the pick's inputs
from the list and keeps labels as display only (`docs/state-model.md` 3.1).

## Behaviour

Adds: `src/shipmill/start.py`, `held.json`, `questions.json`, `listed.json`, `labels.json`

### The start predicate

`src/shipmill/start.py` (new) holds the start predicate: one function per clause, and
`holds(candidate, facts, now)`, which returns every clause that holds a candidate, in the order
below, each as a `Held` with the clause, a one-line reason, what clears it, and the holder that
clears it. A candidate may start when `holds` returns nothing. No other code or prose decides
whether build work starts.

A **candidate** is an open issue the tier 6 read reads NEEDS_PR or UNBLOCKED, or reads BLOCKED
where without its holds it would read NEEDS_PR or UNBLOCKED (its `start.unheld`, below). The
clauses, in the order `holds` returns them:

| Clause | Holds when | Its source | Clears | Holder |
|---|---|---|---|---|
| `blocker` | an item it waits on is open: a blocked-by relation, or a `Depends on` line of an issue labelled `text-wait` (source `line`), save a stack's dependency (`stack`) | the list read's `Blocker`s (spec 123, spec 126, D-148) | the item closing | as today's `waits on` condition: elsewhere for another repo's item, else the item's own |
| `spec` | its spec pull request is open: an open pull request of the repo whose first body line is `Spec for #N` naming it | the tier 6 read's `start.holds` (spec 126: `triage_state.py`'s `spec_prs`) | the spec pull request merging; refused when it closes unmerged (SPEC_REFUSED) | via the spec pull request |
| `revert` | a revert of its merged pull request stands open: the `--bot-login`'s `<!-- shipmill:reverted #N by #R -->` with #R open | the tier 6 read's `start.holds` (spec 079) | #R merging or closing | via #R |
| `veto` | it is a build issue of a spec approved at notify whose veto window is open, or whose approval carries an unanswered veto | the tier 6 read's `start.holds`, with the window's `until` (spec 067, D-138) | `until` passing with no veto; a veto's take-up closes the issue | nobody: the clock |
| `stack` | every item it waits on that is open is an issue of the repo with an open pull request that closes it (its stack base), and one such pull request is labelled `needs-decision`, or the issue it closes is labelled `needs-decision` | the tier 6 read's `start.holds` (`pr` on a blocker), and the list read's labels | the answer on that pull request or issue | the maintainer, via the pull request |
| `claim` | a live claim by a holder other than the gate's own sessions holds it | spec 102's claims, read once a walk would hand a subject (S-102-10) | the claim's release or lapse | elsewhere |
| `wip` | the repo sets `[agents] wip = N` and N or more of its agents' issues are in progress | the tier 6 read's states: IN_PROGRESS, AGENT_DRAFT, AGENT_DRAFT_HELD, and an OFF_MILESTONE issue with an open pull request, never a person's item, as `triage_state.py --wip` counts them; plus the build rows this walk already holds (spec 116) | an in-progress pull request merging or closing | the agent |
| `questions` | the repo sets `[agents] questions = N` and N or more items wait on the maintainer's answer | the tier 4 read's NEEDS_DECISION rows, or the list read's `needs-decision` labels when the walk skipped tier 4 (S-123-5) | that many answers, as spec 120 says | the maintainer |

`blocker`, `spec`, `revert` and `veto` read facts only the tier 6 read or the list read hold, so
`triage_state.py` (`skills/github-issue-triage/scripts/triage_state.py`) gives each candidate's
`--json` row a `start` record, beside the state it reads as today:

- `"unheld"`: NEEDS_PR or UNBLOCKED, the state it would read without the holds
- `"holds"`: each hold the issue has, `{"kind": "blocker" | "spec" | "revert" | "veto", "on": "<owner/repo#N>", "state": "open" | "closed" | "merged", "until": <UTC time or null>, "vetoed": <login or null>, "pr": "<#P or null>"}`; `pr`, on a blocker of the repo that reads IN_PROGRESS through one open pull request that is no draft and closes it, names that pull request

`triage_state.py` keeps its states and notes: a hold still reads BLOCKED, and the start record is
data for the gate, never a second decision. `skills/github-ship-watch/scripts/watch_state.py`'s
tier 6 read carries the `start` record of each candidate, and prints a candidate it reads BLOCKED
as a row that is no action, so the walk, `queue` and `status` read every candidate from the same
read.

The `veto` clause compares `until` with the walk's `now`, so a window that ends makes its issue
start on the first walk that reads tier 6 after it, as the tier 6 read's `due` already says
(spec 103). The `spec` clause needs no new read: a merged spec pull request leaves the list
read's open items, which makes the next walk due (S-123-4, its third case), and that walk's tier 6
read finds the issue unheld.

### The walk

The walk (`src/shipmill/walk.py`) hands a build row only when `holds` returns nothing for it.
Spec 120's branch for the questions limit and the build-row half of spec 102's claim test become
calls of the predicate; a claim keeps holding every other subject as spec 102 says.

- **A held candidate** is no item: the walk neither hands nor takes it, an `expedite` one
  included, and records no hand for it. Its idle hand keeps its mark, save one due after
  `idle_days`, which drops, as S-120-2 has it for `questions`: the subject is handed once its
  clause clears, and until then its hand is no change
- **A stack** that no clause holds (its only open blockers are stack bases, none waiting on an
  answer) is handed as the build row `ISSUES UNBLOCKED`, its detail naming each base as
  `stack on #P`, and the session's prompt carries a line
  `Stack on: #P (branch <head branch>)` for each: the implementer branches from that head and
  opens its pull request on it, saying `Stacked on #P` (D-96 lands the stack in order). A
  candidate with an open blocker that is no stack base is held by `blocker`
- **`wip`** counts the build rows the walk already holds as in progress, so a walk with room for
  more than one session (spec 116) never hands past the limit; the `expedite` issues (spec 070)
  come first among the build rows, as the walk's order already puts them
- **The prompt** of a session started while `wip` holds every candidate carries a line
  `WIP limit: <K> of your agents' issues are in progress at the limit of <N> ([agents] wip). Start no new build work in this session ...`,
  worded as spec 120's `Questions limit:` line, after it when both hold; a prompt below the limit
  or without the key carries none

The walk's result (`Walked`) names the held candidates with their clauses. The tick writes them to
`held.json` in the gate's state directory, `{"at": <time>, "held": {"<N>": [<clause>, ...]}}`, a
cache like `questions.json` that decides no hand: written by a walk that read tier 6, kept by one
that skipped it, removed by one that read tier 6 and held nothing, and never by a dry run; a
malformed file fails the tick naming its path. The tick's decision line ends with
`start held: #a (<clause>), #b (<clause>)` when the walk held a candidate, after spec 120's
questions text, and `shipmill gate --json` carries `held` with the same pairs. A QUIET or
UNCHANGED line already ends with the open issues the walk can't take, `waiting: ...`, and
`tick.json` and `--json` carry them as `not_taken` (#2486); `start held:` comes before it.

### `queue` and `status --item` print the holding clause

- `shipmill status --item N` (`src/shipmill/item_status.py`) evaluates `holds` for a candidate
  from its own full read and prints one condition per holding clause, with its holder and what
  clears it; `--json` carries `start: {"candidate": true, "holds": [{"clause", "reason", "clears", "holder"}]}`,
  or `{"candidate": false}` for an issue that is no candidate
- `shipmill queue` (`src/shipmill/queue.py`) places a held candidate on its first clause's holder
  with that clause's reason as its `why` and what clears it as its `clears`: its full read
  evaluates `holds` itself, and its labels read (spec 123) takes the clauses from `held.json` when
  the gate on this host wrote one, and places the item by its labels otherwise. `--json` adds `clause` to each such item, so `schema` stays 1. A held
  candidate never reads `needs attention`: "waits for room under wip" is the agent's, "stacked on
  #P, which waits on your answer" and "the questions limit holds build work" are the
  maintainer's

### The list read runs whatever `state_labels` says

A walk that reaches tier 4 reads the list read of spec 123 (`src/shipmill/item_list.py`) and
decides from its due test (S-123-4) whether to read tiers 4 and 6, with or without
`[agents] state_labels`. `listed.json` is written and read as spec 123 says, in every repo.
`[agents] state_labels` switches only the state labels: the sweep's reconcile of `holder:`,
`step:` and `zone:` and the moves' own writes of them (S-117-19), and whether `queue` and
`status --summary` read the list's labels or the repo's facts (S-123-9, S-123-10). With it off,
the due test has no `labels.json`, so no write is the reconcile's own. `docs/install.md` says
so. The `text-wait` label's upkeep is spec 126's, and writing state labels at each transition is
shipmill/shipmill#2372's; this spec changes neither.

### Skill prose points to the gate

- `skills/github-issue-triage/SKILL.md`, its paragraph on `[agents] wip` and dependency order,
  and `skills/github-issue-triage/references/spec-gate.md`, its "Ready to stack" and "WIP limit"
  items, no longer decide: a gate session builds the build rows it was handed, stacking only on
  the bases its prompt names on `Stack on:` lines, and starts no build its own verdict made when
  its prompt carries a `Questions limit:` or `WIP limit:` line; a session the gate didn't start
  reads `shipmill status --item N --json` and starts a build only when its `start.holds` is
  empty. Neither tells a session to run `triage_state.py --wip` to decide
- `docs/state-model.md` 3.2 lists the eight clauses and says the list read runs whatever
  `state_labels` says (corrected in this spec's own change)

### Repos with and without `wip`

shipmill/shipmill sets neither `[agents] wip` (dropped in #2362) nor `[agents] questions`, so the
gate here takes every candidate no item clause holds. A repo that keeps `wip` gets the `wip`
clause, for as long as the key stays (W-7, shipmill/shipmill#2354, deprecates it).

The `wip` clause is the maintainer's answer to shipmill/shipmill#2312 (option 1, "Skip them"),
built here rather than as a change of its own. While the room under `wip` is 0, the walk skips
the rows that can only start under it, NEEDS_PR and UNBLOCKED of a build issue, and hands every
other tier 6 row (NEW, DECIDED, REVISIT, the verify and close rows) and tier 3's pull requests as
today, so the in-progress pull requests whose landing frees room are still handed. A row skipped
for room is not handed, so it never turns GATE_IDLE. `status --item`, `status --summary` and
`queue` read such an item as waiting for room under `wip`, naming the in-progress items whose
landing frees it, never as `needs attention`. #2312's case is what S-130-9 and S-130-20 prove,
and the build's pull request closes #2312 as well as its own build issue.

### Decision to record

The build records a new `D-n` (the next free number on its base, after the one
shipmill/shipmill#2285 renumbers to, since spec 126 took the D-148 it claimed), once the maintainer
approves this spec:

- **D-n: The gate's walk alone decides whether build work starts, from one start predicate in code**
- Rule: The walk hands an ISSUES NEEDS_PR or UNBLOCKED row, or a stack whose bases wait on no
  answer, only when no clause of the start predicate (`src/shipmill/start.py`, spec 130) holds:
  `blocker`, `spec`, `revert`, `veto`, `stack`, `claim`, `wip`, `questions`, each read from the
  source spec 130 names. A held candidate is no item and records no hand; its idle hand keeps its
  mark save one due after `idle_days`. `queue` and `status --item` print the clause; `held.json`
  is a cache of the last walk's held candidates and decides no hand. A walk that reaches tier 4
  reads the list read and its due test whatever `[agents] state_labels` says, which switches only
  the state labels' writes and `queue`'s and `status --summary`'s labels read. Skill prose
  points to the gate and decides nothing. This refines D-58 (a tier 6 build row is an item only
  when the predicate holds), D-87 (a held subject's hand, as above) and D-142 (the list read
  without state labels)
- Why: the gate handed rows a session then refused under a full `wip` (#2312, #2336), and a
  dependent could stack on a pull request waiting on the maintainer's answer, since those rules
  lived in prose; one predicate gives the gate, `queue`, `status` and the skills one answer
- Applies to: `src/shipmill/start.py`, `src/shipmill/walk.py`, `src/shipmill/gate.py`,
  `src/shipmill/queue.py`, `src/shipmill/item_status.py`, `src/shipmill/item_list.py`,
  `skills/github-issue-triage/scripts/triage_state.py`,
  `skills/github-ship-watch/scripts/watch_state.py`, `skills/github-issue-triage/SKILL.md`,
  `skills/github-issue-triage/references/spec-gate.md`, `docs/install.md`,
  `docs/state-model.md`, `[agents] wip`, `[agents] questions`, `[agents] state_labels`,
  `held.json`
- Enforced by: tests of spec 130 (test_s130_*)

## Acceptance criteria

- S-130-1: `start.holds` returns no clause for a candidate no clause holds, and every clause that holds otherwise, in the order `blocker`, `spec`, `revert`, `veto`, `stack`, `claim`, `wip`, `questions`, each with a reason, what clears it, and its holder
- S-130-2: the `blocker` clause holds while a blocked-by relation on the list read is open, and while an item named by a `Depends on` line of an issue labelled `text-wait` is open, and holds neither once every such item closed
- S-130-3: the `spec` clause holds while the issue's spec pull request (`Spec for #N`) is open, and the first walk after that pull request merged reads tier 6 with no write on the issue and hands it
- S-130-4: the `revert` clause holds while a revert #R named by the `--bot-login`'s `reverted #N by #R` marker is open, and not once #R merged or closed
- S-130-5: the `veto` clause holds while `now` is before the window's `until`, and on an unanswered veto whenever it came; at `until` with no veto it holds nothing, with no write on the issue
- S-130-6: the `stack` clause holds a candidate whose only open blockers are stack bases when one base pull request, or the issue it closes, is labelled `needs-decision`; with neither, the walk hands it as `ISSUES UNBLOCKED` noted `stack on #P`, and the session's prompt carries `Stack on: #P (branch <head>)`
- S-130-7: a candidate with an open blocker that is no stack base (no open pull request, a draft one, or another repo's issue) is held by `blocker`, never handed as a stack
- S-130-8: the `claim` clause holds a candidate a live claim by another holder holds, and a claim keeps holding a subject that is no candidate as spec 102 says
- S-130-9: with `[agents] wip = N` and N of the agents' issues in progress (IN_PROGRESS, AGENT_DRAFT, AGENT_DRAFT_HELD, or OFF_MILESTONE with an open pull request, never a person's item), the `wip` clause holds every NEEDS_PR and UNBLOCKED row of a build issue, an `expedite` one included, and the walk still hands a NEW row, a DECIDED row and tier 3's pull requests as before (#2312); with fewer, a walk with room for several sessions hands at most N less those in progress, `expedite` first; without the key it never holds
- S-130-10: the `questions` clause holds as S-120-2 says, from the tier 4 read or, when the walk skipped tier 4, the list read's `needs-decision` labels, and S-120-3 to S-120-10 hold unchanged
- S-130-11: `triage_state.py --json` gives each candidate a `start` record with `unheld` and `holds` (kind, on, state, until, vetoed, pr), and its states and notes are unchanged; `watch_state.py`'s tier 6 read carries it for every candidate, one read BLOCKED as a row that is no action
- S-130-12: the walk hands no build row while a clause holds it and records no hand for it; a held subject's idle hand keeps its mark, and one due after `idle_days` drops
- S-130-13: a session started while `wip` holds every candidate has a `WIP limit:` line in its prompt, after any `Questions limit:` line, and one below the limit or without the key has none
- S-130-14: a walk that held a candidate ends its decision line with `start held: #a (<clause>), ...`, `gate --json` carries `held`, and the tick writes `held.json`; a walk that skipped tier 6 keeps it, one that read tier 6 and held nothing removes it, a dry run writes nothing, and a malformed file fails the tick naming its path
- S-130-15: `status --item N` prints one condition per clause holding a candidate with its holder and clears, and `--json` carries `start` with `candidate` and `holds`
- S-130-16: `queue` places a held candidate on its first clause's holder with its reason as `why`, never on `needs attention`, from its own full read or from `held.json` on a labels read, and `--json` adds `clause` with `schema` 1
- S-130-17: with `[agents] state_labels = false`, a walk that reaches tier 4 reads the list, skips tiers 4 and 6 when no item is due, and writes `listed.json`, while the tick writes no state label and `queue` and `status --summary` read the repo's facts
- S-130-18: `docs/install.md` says `state_labels` switches only the state labels' writes and `queue`'s and `status --summary`'s labels read
- S-130-19: neither `skills/github-issue-triage/SKILL.md` nor `references/spec-gate.md` tells a session to run `triage_state.py --wip` to decide or to stack on a base its prompt doesn't name; both name the gate's start predicate and `status --item`'s `start`
- S-130-20: an item the `wip` clause holds is never handed, never reads GATE_IDLE, and reads in `status --item`, `status --summary` and `queue` as waiting for room under `wip`, naming the in-progress items whose landing frees it, on the agent's line and never on `needs attention` (#2312)

## Out of scope

- Deprecating, then refusing, `[agents] wip` and `triage_state.py --wip`, and what holds a goal plan's trigger instead of `intake_state.py --wip`: W-7, shipmill/shipmill#2354
- The session's outcome marker `held <clause>` and waking a held hand when its clause clears: W-6, shipmill/shipmill#2353; until then a held candidate is handed on the walk that finds its clause cleared, as any subject whose hand it has none of
- Writing state labels at each transition, and dropping the sweep's reconcile: shipmill/shipmill#2372
- The `text-wait` label's writers and the list read's body read: spec 126
- Holding a pull request already open on a base that later waits on an answer: `landing.md`'s hold with `shipmill link --blocked-by` stays for that; the `stack` clause only refuses a new stack
- Reading the `blocked` label as nothing: spec 126 deprecates it; refusing it is its own decision (D-63, D-64)

## Decisions relied on

- D-5: this spec merges before its build
- D-32: `[agents] wip` stays the work-in-progress limit while a repo sets it; the `wip` clause is how the gate honours it until W-7
- D-58: the walk still stops at its first untaken item; a held candidate is no item. Refined by the `D-n` above
- D-87: the state directory decides no hand: `held.json`, like `questions.json`, is a cache. Refined by the `D-n` above
- D-96: a stack lands in order
- D-111: the gate writes nothing to GitHub to hold or free a candidate
- D-138: a spec approved at notify holds its build issues for its veto window
- D-154 (D-142 as D-154 restates it): the list read is labels, `updatedAt` and blocked-by relations, and runs whatever `state_labels` says
- D-149: the list read reads the bodies of issues labelled `text-wait`, the `blocker` clause's `line` source (D-148 as D-149 restates it)

## Issues

The build's pull request also closes shipmill/shipmill#2312, whose answer the `wip` clause builds.

## Verification
