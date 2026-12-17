# S-134: A session that leaves its subject unmoved ends with an outcome the gate reads

status: approved
serves: G-23

## Problem

What happened to a hand lives only in `handed.json` on the gate's host, and the walk guesses it
from `updatedAt` (`docs/state-model.md` 2.4; shipmill/shipmill#2353, W-6 of the G-23 plan
shipmill/shipmill#2367):

- A session that leaves its subject unmoved can say why only through the waits-on marker
  (W13, spec 089), and only for a wait on one item. Every other reason reads as "wrote nothing":
  the walk marks the hand idle once `updatedAt` stayed below the hand's `at` past `retry_hours`
  (spec 061), and the hand waits for a change on the subject, or `[agents] idle_days` (D-111)
- In shipmill/shipmill#2336 sessions found no room under `wip`, knew it, and wrote nothing, so
  each hand turned idle. Room opens when other items land, which writes nothing on the idle
  subjects, so nothing woke them; they would have waited out `idle_days`. Spec 130 stops the
  gate handing such rows, but a race (two sessions taking the last room, a claim taken after the
  walk read the claims) still leaves a session that met a clause the walk missed, with nowhere
  to say so
- The idle test reads a heuristic: any write after the hand reads as a change, an accidental
  wake included (2.5), and a session's own progress edit hands its subject again after
  `retry_hours` though it found nothing to do
- A wait on a pull request is met only when it merges or closes, yet any update on it (a push,
  a review, a check) reads as the change that wakes the waiting hand, so a session is handed
  the subject again only to find it still waits (shipmill/shipmill#2556)

## Behaviour

Adds: `outcomes.json`, `shipmill gh issue comment --outcome`, `src/shipmill/start.py`, `start.py`, `held.json` (spec 130 adds the last three), `handed.json`, `questions.json`, `verify.json` (state files in the gate's state directory)

### The outcome marker

A session that leaves its subject (an issue or a pull request it was handed) without moving it
ends with one outcome on the subject, in its status comment (spec 090), as the line right after
`Updated <YYYY-MM-DD HH:MM> UTC`:

| Marker | Says | The hand wakes when |
|---|---|---|
| `<!-- shipmill:outcome waits-on <owner/repo>#<N> -->` | the subject waits on that item (W13, generalised to any item, any repo) | #N is an issue: #N is updated after the hand's `at`, read by the change check as spec 092 reads a `waits` item. #N is a pull request: it merges or closes after the hand's `at`; any other update on it (a push, a review, a comment, a check) wakes nothing. An item read as closed (a pull request merged or closed) before the hand counts as `nothing` (D-111) |
| `<!-- shipmill:outcome held <clause> -->` | a start predicate clause of spec 130 holds the subject, which the walk that handed it missed | the first walk that reads the subject as a candidate finds that clause no longer among its holds (`start.holds`), or reads the subject as no candidate |
| `<!-- shipmill:outcome nothing -->` | the session found nothing to do on it | a change on the subject; else, once per idle stretch, `idle_days` after the hand, as D-111 hands an idle subject that names nothing |

- `<clause>` is one of spec 130's clause names (`blocker`, `spec`, `revert`, `veto`, `stack`,
  `claim`, `wip`, `questions`), taken from `src/shipmill/start.py`; `held` is only for an issue
  subject, the only kind the predicate reads. `<owner/repo>#<N>` is spelled as spec 089's
  `WAITS_ON` reads it
- A session that moved its subject (a verdict, a pull request, a push, a question, a close)
  writes no outcome: the move is the change. A session writes the outcome last, after its
  other writes on the subject
- In every case a change on the subject after the outcome also wakes the hand: a later
  `updatedAt` than the status comment's own, or for a pull request a new head or check rollup,
  as spec 061 reads them. The outcome's own write is never a change, so writing one never
  wakes its own hand
- A woken hand no longer holds its subject: the walk reads it as it reads any subject past its
  hand, and hands it when its row and, for a candidate, the start predicate allow. A `held`
  hand whose clause cleared while another clause holds is a held candidate (spec 130), handed
  once that clause clears too

### Writing it: `shipmill gh ... comment --status --outcome`

`--outcome <marker text>` is shipmill's own flag of `shipmill gh issue comment <n> --status` and
`shipmill gh pr comment <n> --status` (`src/shipmill/app_gh.py`, `src/shipmill/cli.py`), never
passed to gh. Its value is the marker's text without the comment brackets (`waits-on o/r#5`,
`held wip`, `nothing`); the status comment's body gains the marker line after its `Updated` line,
and a status write without `--outcome` writes none, so the next write after a session's outcome
replaces it. It exits 2 before any write, naming what it refused:

- with `--outcome` but no `--status`
- with a value outside the three forms, a clause not in `start.py`, `held` on `pr comment`, or a
  `waits-on` item not of the form `<owner/repo>#<N>`
- when the given text has a line that starts with `<!-- shipmill:outcome`

### Reading it

When a tick finds a hand's session ended `ok` (spec 089), the next walk reads that subject's
outcome, with the waits-on markers spec 089 reads, in the same GraphQL query per 100 subjects
(`waits_query`, `src/shipmill/walk.py`), which reads each comment's `updatedAt` too:

- **The outcome** is the marker line of the subject's status comment by the `--bot-login`
  (the oldest comment whose first line is `<!-- shipmill:status -->`, by the bot, carrying the
  agent marker, as spec 090 finds it), when that comment's `updatedAt` is no earlier than the
  hand's `at` less `CURSOR_OVERLAP`; an older one is an earlier session's and counts for nothing.
  Only the bot's counts, as spec 089 counts only its waits-on markers; a gate without an App's
  bot reads no outcome
- **With no outcome**, the newest W13 waits-on comment by the bot reads as `waits-on`, as spec
  089 reads it today; with neither, the hand is read by the `updatedAt` idle heuristic of spec
  061 and D-111, unchanged. A session ended `error` keeps spec 089's backoff, and the ends that
  drop their hand (`limit`, `auth`, `github_limit`, `disk`) still drop it: no outcome is read
  for them
- **An unparsable outcome** (a line starting `<!-- shipmill:outcome` that is none of the three
  forms, a `held` on a pull request, or two such lines in one status comment) is a defect: the
  walk reads the hand as one with no outcome, never guessing what it meant, and records the
  defect

The outcome read covers only the comments spec 089's read covers (`WAIT_COMMENTS`, the subject's
50 newest); a status comment older than those reads as none, and the hand falls back to the
heuristic.

### `outcomes.json`, a cache

The tick writes what it read to `outcomes.json` in the gate's state directory, beside
`handed.json`: `{"<hand key>": {"session": "<id>", "outcome": "waits-on o/r#5" | "held wip" | "nothing" | null, "defect": "<the line>"}}`,
`outcome` null for a hand whose session wrote none, `defect` only on an unparsable one. It is a
cache of the markers on GitHub, as `questions.json` and `held.json` are: an entry whose `session`
is not its key's hand's is dropped, an entry whose hand is gone is dropped, and deleted, the
next tick reads every ended hand's outcome again. A malformed file fails the tick naming its
path. A dry run writes nothing.

- The change check (S-046-2, spec 092) reads the items the `waits-on` entries name, as it read
  the idle hands' `waits`, in the same `waited_query` per 100, only when one names one; it reads
  each item's kind (issue or pull request) and `closedAt` beside `updatedAt` and `closed`, so a
  wait on an issue wakes on its `updatedAt` and a wait on a pull request on its `closedAt`
- A hand with an entry is no gate-side change past `retry_hours`, as an idle hand is none today
  (`Handed.expired`); it wakes only as the table above says
- `shipmill doctor` (`src/shipmill/doctor.py`) reads it, as it reads `verify.json`: one FAIL row
  `outcome` per `defect`, naming the item and the line, its fix being to correct or remove the
  line (the next write by `--status` replaces it); a malformed file is one FAIL naming its path;
  no file or no defect, PASS

### `handed.json` keeps the gate's own record

`handed.json` (`Handed`, `src/shipmill/walk.py`) keeps what the gate launched: `session`, `at`,
`ended`, `until` (with `errors`, the backoff of spec 089), a pull request subject's `head` and
`rollup`, which the change test reads, and `wake`, why the gate launched an on-time hand
(spec 092; Decisions for you, 1). It drops `idle` and `waits`: whether a hand waits, and on what,
is read from the outcome, or for a session with none from the heuristic, on every walk. A
`handed.json` written before this change loads: `idle` and `waits` are read and ignored, and
the next save drops them.

### What the readers print

- `watch_state.py`'s GATE_IDLE row (`skills/github-ship-watch/scripts/watch_state.py`) reads
  `outcomes.json` beside `handed.json` and ends its detail with the outcome: `waits on
  <owner/repo>#<N>` for an issue (unchanged), `waits on <owner/repo>#<N> to merge or close` for a
  pull request, `held by <clause>; handed again when it clears`, or `found
  nothing to do; waits for a change, or is handed again <YYYY-MM-DD HH:MM> UTC to name what it
  waits on`; a hand with no outcome keeps spec 092's endings, `wrote nothing on it` included
- `shipmill status --item N` (`src/shipmill/item_status.py`) and `shipmill queue`
  (`src/shipmill/queue.py`) read those endings as they read GATE_IDLE's today: a `held` hand is
  placed on its clause's holder as spec 130 places a held candidate, never on `needs attention`
- The gate's prompt line for an on-time hand (spec 092) says to end with an outcome other than
  `nothing` or to act

### The skills

`skills/github-issue-triage/references/comments.md` (Status comment, and the hold section's
waits-on marker), `skills/github-issue-triage/references/needs-decision.md`,
`skills/github-issue-triage/SKILL.md`, `skills/github-issue-resolve/SKILL.md`,
`skills/github-pr-triage/SKILL.md` and `skills/github-pr-triage/references/landing.md` say: a
session that leaves a subject it was handed unmoved ends with `--status --outcome`; a wait on an
item is written as the outcome `waits-on` (an issue-on-issue wait is also linked, as spec 126
says, since the relation is what the start predicate reads); a clause the session met is `held
<clause>`; otherwise `nothing`. A hold comment keeps its sentence and stops carrying the W13
marker line, which the gate still reads where one stands (`docs/state-model.md` 4.2).

### Decision to record

The build records a new `D-n` (the next free number on its base) once the maintainer approves
this spec:

- **D-n: A session that leaves its subject unmoved ends with an outcome marker, and the hand
  wakes from it**
- Rule: Refines D-87 and D-111. A session that leaves a subject it was handed unmoved writes one
  outcome in its status comment (spec 090): `waits-on <owner/repo>#<N>`, `held <clause>` (a
  clause of spec 130's start predicate), or `nothing`, with `shipmill gh ... comment --status
  --outcome`, which refuses any other form. After the session ended `ok`, the walk reads the
  outcome the bot wrote at or after the hand: `waits-on` wakes the hand when the named issue
  changes, or when the named pull request merges or closes (no other update on it),
  `held` when the walk finds the clause cleared, `nothing` on a change on the subject or once
  after `idle_days`; any change on the subject after the outcome wakes it, the outcome's own
  write never. With no outcome the newest W13 marker, then the `updatedAt` heuristic of D-87,
  decides as before. An unparsable outcome is read as none and is a `shipmill doctor` FAIL,
  never a guess. `handed.json` keeps the gate's launches (`session`, `at`, `ended`, `until`,
  `errors`, `head`, `rollup`, `wake`) and drops `idle` and `waits`; `outcomes.json` is a cache
  of the markers read, and decides no hand GitHub doesn't
- Why: sessions that knew why they stopped (no room under `wip`) could write it nowhere the gate
  reads, so their hands turned idle and nothing woke them when room opened (#2336); the outcome
  puts what the session found on GitHub (N-2) and gives each hand the wake its reason needs. A
  wait on a pull request is met only by its merge or close, so its pushes and reviews woke hands
  that found it still waiting (#2556)
- Applies to: `src/shipmill/walk.py`, `src/shipmill/gate.py`, `src/shipmill/app_gh.py`,
  `src/shipmill/cli.py`, `src/shipmill/doctor.py`, `src/shipmill/item_status.py`,
  `src/shipmill/queue.py`, `skills/github-ship-watch/scripts/watch_state.py`,
  `skills/github-issue-triage/references/comments.md`,
  `skills/github-issue-triage/references/needs-decision.md`,
  `skills/github-pr-triage/SKILL.md`, `skills/github-pr-triage/references/landing.md`,
  `handed.json`, `outcomes.json`, `[agents] idle_days`
- Enforced by: tests of spec 134 (test_s134_*)

## Acceptance criteria

- S-134-1: `shipmill gh issue comment N --status --outcome "waits-on o/r#5"` writes the status comment with `<!-- shipmill:outcome waits-on o/r#5 -->` as the line after `Updated`, and `held <clause>` and `nothing` likewise; a later `--status` write without `--outcome` leaves no outcome line
- S-134-2: `--outcome` exits 2 before any write without `--status`, with a value outside the three forms, with a clause not in `start.py`, with `held` on `pr comment`, with a malformed `waits-on` item, and when the given text has a line starting `<!-- shipmill:outcome`
- S-134-3: after a hand's session ended `ok`, the walk reads the outcome from the bot's status comment updated at or after the hand's `at` less `CURSOR_OVERLAP`, in the same query as spec 089's waits-on read; one updated earlier, or by another author, counts for nothing
- S-134-4: a hand with outcome `waits-on o/r#5` naming an issue holds its subject until the change check reads o/r#5 updated after the hand's `at`; naming a pull request, until the change check reads o/r#5 merged or closed after the hand's `at`, a push, review, comment or check on it waking nothing; then the subject is handed again on that walk, with no write on the subject; an item read as closed (a pull request merged or closed) before the hand makes it a `nothing` hand
- S-134-5: a session that finds a predicate clause holding writes `held <clause>`, and its subject is handed again on the first walk after the clause clears, with no other write on it; while another clause still holds, it is a held candidate and not handed
- S-134-6: a hand with outcome `nothing` holds its subject until a change on it, else is handed once `idle_days` after the hand with `wake`, and an on-time hand is never handed on time again until the subject changes (D-111)
- S-134-7: the outcome's own write never wakes its hand: a subject whose `updatedAt` is no later than its status comment's, and for a pull request whose head and rollup are the hand's, stays held; a later `updatedAt`, head or rollup wakes it
- S-134-8: a hand whose session ended `ok` with no outcome reads the newest W13 marker by the bot as `waits-on`, and with none is read by the `updatedAt` heuristic of spec 061 and D-111, as before; an `error` end keeps spec 089's backoff and the `limit`, `auth`, `github_limit` and `disk` ends drop their hand, with no outcome read
- S-134-9: an unparsable outcome (not one of the three forms, `held` on a pull request, or two outcome lines) is read as none, recorded as `defect` in `outcomes.json`, and `shipmill doctor` prints one FAIL row `outcome` naming the item and the line; with no defect the row passes
- S-134-10: the tick writes `outcomes.json` with an entry per ended hand it read, drops entries whose session is not their hand's or whose hand is gone, writes nothing on a dry run, rebuilds every entry from GitHub when the file is deleted, and fails naming its path when the file is malformed
- S-134-11: the change check reads the items the `waits-on` entries of `outcomes.json` name in `waited_query`, one query per 100 and none when no entry names one, and a hand with an entry is no gate-side change past `retry_hours`
- S-134-12: `handed.json` saves no `idle` or `waits`, and one written with them loads, ignoring both
- S-134-13: the GATE_IDLE row ends with `waits on <owner/repo>#<N>` for an issue, `waits on <owner/repo>#<N> to merge or close` for a pull request, `held by <clause>; handed again when it clears`, or `found nothing to do; waits for a change, or is handed again <time> UTC ...` from the outcome, and keeps spec 092's endings for a hand with none
- S-134-14: dropped in #3048, see D-205: `status --item N` and `queue` place a `held` hand on its clause's holder as spec 130 places a held candidate, never on `needs attention`
- S-134-15: `comments.md`, `needs-decision.md`, `skills/github-pr-triage/SKILL.md` and `landing.md` tell a session that leaves its subject unmoved to end with `--status --outcome` and name the three forms, and no skill tells a session to post a new W13 marker line

## Out of scope

- Labels: shipmill writes and reads no state labels (D-154), so no label write needs excepting
  from a change; this spec writes and reads no label
- Deprecating, then refusing, `[agents] wip`: W-7, shipmill/shipmill#2354. `held wip` is read
  while a repo sets the key; this repo sets none
- The start predicate itself and `held.json`: spec 130. This spec reads `start.holds`, never
  changes a clause
- Where a wait is recorded: spec 126 (blocked-by relation, `text-wait`). The outcome `waits-on`
  says what the hand waits for, not whether the subject may start
- Reading a status comment beyond the 50 newest comments; such a subject falls back to the
  heuristic
- Outcomes written by a session the gate didn't start: they stand on GitHub, but only a hand in
  `handed.json` is read

## Decisions relied on

- D-5: this spec merges before its build
- D-16: the gate reads only digits and names it parsed from a marker into a prompt
- D-61: the status comment mentions nobody, the outcome line included
- D-62: the status comment that carries the outcome is told an agent's by its agent marker; the bot as its author is spec 089's further rule for markers the gate acts on
- D-87: the state directory holds the gate's launches; refined by the `D-n` above, which drops
  `idle` and `waits` from `handed.json` and reads the hand's wait from the outcome
- D-100: the gate records how each handed session ended (`ended`), and the outcome is read only after an `ok` end
- D-111: an idle subject wakes on what it waits on, or once after `idle_days`; refined by the
  `D-n` above, which takes what it waits on from the outcome
- D-154: the list read is unchanged; the outcome rides spec 089's comment read, not the list; no label is written or read, so no label write is excepted from a change
- D-149: `text-wait` is written only with the link change; this spec writes no label

## Issues

## Verification
