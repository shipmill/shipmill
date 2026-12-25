# S-137: A pull request that waits on another is linked and handed when it clears, and a pushed one is handed for review on the next walk

status: approved
serves: G-23

## Problem

A pull request a gate session pushed to waits `retry_hours` (24 by default) before the gate
hands it again, even when all it waits for is another session's review, and a pull request
that waits on another pull request has no wait the gate reads (shipmill/shipmill#2556, part of
the G-23 plan shipmill/shipmill#2367; it extends spec 126 to pull requests).

- Spec 061 (D-87) counts a hand of tiers 3, 4 and 6 per `<kind> #N` subject, so a new head no
  longer ends the hand's window, and D-132 makes another session review what a session pushed.
  So every revised pull request waits up to a day for its review, and a chain of them up to a
  day per link
- `chains.py link P --blocked-by Q` refuses a pull request Q (S-017-9, S-041-18), so a pull
  request waiting on a pull request can't be linked, and gets no `Depends on` line the walk
  reads (PRS_PARKED, spec 041). It is handed again every `retry_hours` with nothing to do
- Once what a linked pull request waits on closes, its old hand still holds it: within
  `retry_hours` it reads "handed recently", and past them, its head and `updatedAt` unchanged,
  it reads idle (S-061-5) and waits for `idle_days`
- Spec 134's `waits-on` outcome is a second form of the same wait for a pull request subject,
  beside its `Depends on` line, and the two can name different items

On 2026-12-09 session aed303da pushed to #2525, #2526, #2521, #2529 and #2523 and fixed their
merge order. #2521 and #2529 got no wait: CI on #2521 fails until #2525 and #2526 land, yet the
gate would hand it again each day the chain stands, and once the chain moves each link waits up
to a day for its review. #2506 and #2540 were revised, had no blocker, and waited a day for a
review (`UNCHANGED: every item was handed … retried after 2026-12-10T06:08+00:00`).

## Behaviour

Adds: `handed.json` (a state file in the gate's state directory, not in the repo), `shipmill gh issue comment --outcome` and `shipmill gh pr comment --outcome` (spec 134's flag, not built yet)

Three rules decide when a pull request subject's hand stops holding it. Each one ends the
hand whether or not it is within `[agents] retry_hours`:

| The pull request | Its wait's source | The gate hands it |
|---|---|---|
| Waits on another item | its strict `Depends on` line, written by `shipmill link` (spec 041) | never while an item its lines name is open (PRS_PARKED, unchanged); on the first walk after the last of them merges or closes |
| Was pushed to after its hand, no wait | its head, read by the change check | on the first walk after its hand's session ended with the checks on the new head finished |
| Neither: its session left it unchanged | spec 134's outcome, else spec 061's heuristic | as today: after `retry_hours`, then by spec 061, spec 092 and spec 134 |

### A pull request waiting on a pull request: `shipmill link`

`chains.py link P --blocked-by Q` (`skills/github-issue-triage/scripts/chains.py`), and so
`shipmill link` (`src/shipmill/link.py`), accepts a pull request Q when P is a pull request: it
appends the strict `Depends on Q` line to P's body as it does for an issue Q (S-041-18), writes
no relation and no label, and prints `already linked` when a strict line holds on Q. An issue P
waiting on a pull request Q is still refused, naming Q (S-017-9 for an issue P stands: spec 126
keeps its own source, `Spec for #N`, for the one such wait). `chains.py unlink P --blocked-by Q`
removes Q from P's lines as S-041-19 says. A link that would close a cycle through pull requests'
lines (Q's lines already wait on P, directly or through others) exits 2 with `closes a cycle:`
before any write, as S-041-11 says for issues.

No `text-wait` label is written on a pull request. The label (spec 126, D-149) marks the issues
whose bodies the list read must read; a pull request's body is read on every walk already, by
the change check into `--known` (S-041-21) and by the tier 3 read, and the items its lines name
are read in the change check's `waited_query` (S-092-17, D-135). A label there would be a write
no reader needs.

The readers stay as spec 041 has them: `watch_state.py` (`depends_holds`) lists a non-draft
pull request whose lines name an open item, a pull request included, in PRS_PARKED as
`WAITS_ON`, never in PRS_OPEN or the land window's queue, and a merged or closed one holds
nothing; `shipmill status --item` (`src/shipmill/item_status.py`) gives it `waits on
owner/repo#M (open)`, cleared by that item's merge or close; `shipmill queue` lists it in
`waits_on`.

### The wake when the wait clears

`waited_query` (`src/shipmill/gate.py`, `src/shipmill/walk.py`), which reads the items open pull
requests' lines name (S-092-17), reads each one's `closedAt` beside `updatedAt` and its state.
A pull request subject's hand stops holding it on the first walk that reads the subject in a
row (PRS_OPEN, LAND_DUE) when its strict `Depends on` lines name at least one item, every one of
them is merged or closed, and the latest `closedAt` among them is after the hand's `at`. The
walk then hands it as it hands a subject with no hand, whatever `retry_hours`, the idle test of
spec 061, or a spec 134 outcome say; a fork's pull request names no item (D-16), so it gets no
such wake. An item that closed before the hand ends no hand: the subject was not waiting on it
when it was handed. Nothing new is recorded in `handed.json` (D-135): the fact is read from
GitHub on each walk.

### The review after a push

A pull request subject's hand stops holding it on the first walk that reads the subject in a
row when its session ended `ok` (D-100), the change check reads a head other than the hand's
`head`, and that head's check rollup is finished: `SUCCESS`, `FAILURE` or `ERROR`. A rollup of
`PENDING`, `EXPECTED` or none still waits on CI, as `WAITS_ON_CI` (`src/shipmill/walk.py`) reads
it, since right after a push a head has no checks yet; a repo with no checks at all keeps
`retry_hours` for such a hand. The walk hands it to a new session, whose review D-132
counts as independent of the session that pushed. A head pushed while a session still runs is
held by that session (S-116-7) until it ends. A session that ended otherwise keeps spec 089's
backoff, or drops its hand, as today. While the new head's checks run, the hand holds the
subject as before, and the tick's `UNCHANGED` line for it (`src/shipmill/gate.py`) reads as
today with ` (or once the checks on <sha7> finish)` right after `retried after <time>`,
`<sha7>` the new head's first seven hex digits. The time stays the word after `retried after`,
followed by a space, so `shipmill status`'s parse of it (`src/shipmill/status.py`) reads the same
time.

Past `retry_hours`, a new head hands the subject as S-061-5 says, checks finished or not:
this rule only shortens the wait.

### `retry_hours` stays the fallback

A hand that ended with neither a wait nor a push (no head moved, no item its lines name closed
after the hand) holds its subject for `retry_hours`, then is read by spec 061's idle test, spec
092's `idle_days` and spec 134's outcome, unchanged. So a session that left a pull request
alone on purpose, writing `nothing`, still doesn't start a new session every tick.

### github-pr-triage writes the wait

`skills/github-pr-triage/SKILL.md` and `skills/github-pr-triage/references/landing.md` say: a
session that leaves a pull request waiting on another item (a pull request that must land
first, an issue that must close, a merge order it fixed) runs `shipmill link #<pr> --blocked-by
<owner/repo#N>` for each item, before it ends. The link is the wait, and the session writes no
`waits-on` outcome on the pull request; a pull request it leaves unchanged with no wait ends
with spec 134's `nothing`.

### One wait, one form: spec 134 for a pull request subject

Spec 134 (merged in #2381) says the outcome `waits-on` "says what the hand waits for, not
whether the subject may start" (its Out of scope). For a pull request subject both are its
`Depends on` line: the line parks it (PRS_PARKED) and, by the wake above, ends its hand. So this
spec makes the line the one form of a pull request's wait, and amends spec 134 with its build:

- `shipmill gh pr comment N --status --outcome "waits-on ..."` (`src/shipmill/app_gh.py`,
  `src/shipmill/cli.py`) exits 2 before any write, naming `shipmill link #N --blocked-by
  <item>` as the form, as S-134-2 refuses `held` on `pr comment`; `issue comment` keeps
  `waits-on`, with #2558's wake on a pull request's merge or close for an issue that waits on
  one
- S-134-4's `waits-on` wake applies to issue subjects; a pull request subject wakes as this
  spec says
- A link written on a pull request it was handed is a move, like a push: the session writes no
  outcome after it
- S-134-15's `skills/github-pr-triage/SKILL.md` and `landing.md` name `waits-on` for an issue
  subject only, and for a pull request that waits, `shipmill link` (S-137-17)
- A W13 `waits-on` marker by the bot on a pull request still reads as S-134-8 says, for the
  marker lines that stand; no skill writes a new one (S-134-15)

### Decision to record

The build records a new `D-n`, the next free number on its base, once the maintainer approves
this spec:

- **D-n: A pull request's hand ends when what it waited on closes, or when a push to it
  finished its checks**
- Rule: Refines D-87 and D-58 for pull request subjects of tier 3, which stand otherwise. A
  pull request's wait on another item, a pull request included, is its strict Depends on line,
  written by shipmill link, and no label marks it. A pull request subject's hand stops holding
  it, within retry_hours or past them, on the first walk that reads the subject in a row after
  every item its lines name merged or closed with the latest close after the hand, or after
  its session ended ok with the change check reading a new head whose check rollup finished.
  A hand that ended with neither keeps retry_hours and the idle rules of D-87, D-111 and spec
  134. Spec 134's waits-on outcome is refused on a pull request, whose link is its wait
- Why: a revised pull request waited up to a day for another session's review, a chain of them
  a day per link, and a pull request waiting on another had no wait the gate read, so it was
  handed every retry_hours with nothing to do (#2556)
- Applies to: `src/shipmill/walk.py`, `src/shipmill/gate.py`, `src/shipmill/app_gh.py`,
  `src/shipmill/cli.py`, `skills/github-issue-triage/scripts/chains.py`, `src/shipmill/link.py`,
  `skills/github-pr-triage/SKILL.md`, `skills/github-pr-triage/references/landing.md`,
  `docs/gate-walk.md`, `docs/specs/134-session-outcome.md`, `[agents] retry_hours`,
  `handed.json`
- Enforced by: tests of spec 137 (test_s137_*)

### `docs/gate-walk.md`

The "handed recently" row of section 6 names the two ends of a pull request's hand above, and
section 2's list of changes says a pull request whose waited items all closed after its hand,
or whose new head's checks finished after its session ended, is handed on that walk.

### Check

On a chain like the example's (#2521 linked to #2525 and #2526), no session is handed a pull
request whose blocker is still open, and each link is handed on the first walk after its
blocker merges; a pull request a session revised with no blocker is handed for review on the
first walk after its checks finish. `shipmill status --item` names the wait and what clears it.

## Acceptance criteria

- S-137-1: `chains.py link P --blocked-by Q` with P and Q pull requests appends one strict `Depends on Q` line to P's body through the REST edit, writes no relation and no label, and exits 0; run again it prints `already linked` and writes nothing; `shipmill link` passes the same through. Narrowed by S-160-23 (#2960): on shipmill's own pull request P the link is one comment the `waits-on item=Q` pair opens, no body edit, and on a person's it exits 2 and writes nothing (S-041-18)
- S-137-2: `chains.py link I --blocked-by Q` with I an issue and Q a pull request still exits 2 naming Q, before any write
- S-137-3: `chains.py link P --blocked-by Q` exits 2 with `closes a cycle:` and the loop, writing nothing, when Q's strict Depends on lines already wait on P directly or through other open pull requests' lines. Narrowed by S-160-23 (#2960): along what Q and the other open pull requests depend on (a reading's `depends=`, a `waits-on` pair), not their lines
- S-137-4: `chains.py unlink P --blocked-by Q` with P and Q pull requests removes Q from P's strict Depends on lines as S-041-19 says, and prints `not linked` when no line names Q. Narrowed by S-160-23 (#2960): where the newest `waits-on` pair of shipmill's own on P names Q, it deletes each of shipmill's own comments on P a `waits-on` pair opens and posts its note, touching no line; otherwise it prints `not linked` and writes nothing
- S-137-5: `watch_state.py --tier 3` lists a non-draft pull request whose strict line names an open pull request in PRS_PARKED as `WAITS_ON`, never in PRS_OPEN or LAND_DUE, and in PRS_OPEN once that pull request is merged or closed. Narrowed by S-160-23 (#2960): a pull request that depends on an open pull request, by its reading's `depends=` or a `waits-on` pair, not its line
- S-137-6: `waited_query` reads each named item's `closedAt` in the same query per 100 items as its `updatedAt`, with no query added
- S-137-7: a walk hands a PRS_OPEN pull request subject whose hand is within `retry_hours` when its strict lines name items all merged or closed and the latest `closedAt` is after the hand's `at`, and replaces its hand. Narrowed by S-160-23 (#2960): the items it depends on (a reading's `depends=`, a `waits-on` pair), not its lines'
- S-137-8: a walk hands a PRS_OPEN pull request subject whose hand is past `retry_hours`, with head and `updatedAt` unchanged since the hand, when the latest `closedAt` of its lines' items is after the hand's `at`, where without that close the subject reads idle (S-061-5). Narrowed by S-160-23 (#2960): the items it depends on, not its lines'
- S-137-9: a pull request subject whose lines name only items closed before its hand's `at`, and nothing else new, stays held within `retry_hours` and reads idle past them, as today. Narrowed by S-160-23 (#2960): the items it depends on, not its lines'
- S-137-10: a walk hands a PRS_OPEN pull request subject whose hand is within `retry_hours`, whose session ended `ok`, when the change check reads a head other than the hand's with a rollup of `SUCCESS`, `FAILURE` or `ERROR`
- S-137-11: with the new head's rollup `PENDING`, `EXPECTED` or none, the subject stays held within `retry_hours`, and the `UNCHANGED` line has ` (or once the checks on <sha7> finish)` right after `retried after <time>`, from which `shipmill status` reads the same `<time>`
- S-137-12: a pull request subject whose session still runs, or whose session ended `error`, `limit`, `auth`, `github_limit` or `disk`, is not handed by S-137-10 whatever its head
- S-137-13: a pull request subject whose head is its hand's and whose lines name no item closed after its hand is held for `retry_hours`, then read by spec 061's idle test and spec 134's outcome, as before this spec. Narrowed by S-160-23 (#2960): the items it depends on, not its lines'
- S-137-14: no `handed.json` key or field is added, and no label is written on a pull request by `chains.py link`, `unlink` or the gate
- S-137-15: `shipmill gh pr comment N --status --outcome "waits-on o/r#5"` exits 2 before any write, naming `shipmill link`; `shipmill gh issue comment N --status --outcome "waits-on o/r#5"` writes as S-134-1 says
- S-137-16: dropped in #3048, see D-205: `shipmill status --item P` for a pull request whose strict line names an open pull request Q reads `waits on <owner/repo>#Q (open)`, cleared by its merge or close. Narrowed by S-160-23 (#2960): a pull request that depends on Q, by its reading's `depends=` or a `waits-on` pair, not a line
- S-137-17: `skills/github-pr-triage/SKILL.md` and `references/landing.md` tell a session that leaves a pull request waiting on another item to run `shipmill link #<pr> --blocked-by <owner/repo#N>` for each and to write no `waits-on` outcome on it; `docs/gate-walk.md`'s "handed recently" row names the two ends of a pull request's hand

## Out of scope

- A pull request whose rollup turns green with no push waiting `retry_hours`: shipmill/shipmill#2347
- An issue waiting on a pull request: spec 126 keeps the spec gate hold's `Spec for #N` source, and S-017-9 stands for an issue
- `chains.py show` reading CYCLE through pull requests: S-041-20 stands; only `link`'s refusal (S-137-3) walks them
- Folding the `waits-on` outcome of issue subjects into the blocked-by relation, or waking it on its item's close: spec 134 and shipmill/shipmill#2558
- Draft pull requests: their holds stay AGENT_DRAFT_HELD (S-041-21), and the change check reads no draft's lines (S-092-17)
- Changing `[agents] retry_hours` or its default

## Decisions relied on

- D-5: this spec merges before its build
- D-16: a fork's pull request's lines name no item, and the gate reads only digits from them
- D-54: `chains.py link`'s body edit runs through `shipmill gh` as the App
- D-58: the walk stops at the first item not handed within `retry_hours`; refined for pull request subjects by the `D-n` above
- D-87: a hand counts per subject and an idle one waits for a change; refined by the `D-n` above, whose two ends apply within `retry_hours` too
- D-100: the gate records how each session ended; the push rule reads only an `ok` end
- D-111: an idle subject wakes on what it waits on or after `idle_days`; unchanged for a hand that ended with neither a wait nor a push
- D-132: a new session reviews what another pushed, so the push rule hands it to one
- D-135: the change check reads the items open pull requests' lines name, and records nothing in `handed.json`
- D-149: `text-wait` marks issues only, and this spec writes it on no pull request
- D-154: the list read is unchanged; a pull request's body is read by the change check and tier 3, not the list
- D-156: the hourly floor for an outside item's close keeps waking a pull request that waits on another repo's item

## Issues

- shipmill/shipmill#2577: S-137-1, S-137-2, S-137-3, S-137-4
- shipmill/shipmill#2578: S-137-5, S-137-6, S-137-16
- shipmill/shipmill#2579: S-137-7, S-137-8, S-137-9, S-137-10, S-137-11, S-137-12, S-137-13, S-137-14
- shipmill/shipmill#2580: S-137-17
- shipmill/shipmill#2353: S-137-15

## Verification
