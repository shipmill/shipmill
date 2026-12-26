# S-129: How often each triage state is read and handed

status: built
serves: G-23

## Problem

`triage_state.py` reports 36 triage states and the walk's tier 6 hands about 20 kinds of them
(`docs/state-model.md` 1.2), but nobody knows which ones occur. On this repo the gate's log since
early November shows hands of 9 kinds only: NEW 259, UNBLOCKED 98, REVISIT 57, NEEDS_PR 55,
DECIDED 40, VERIFY_DUE 14, SUSPECT_CLOSE 2, OPPORTUNITY_CLOSED 1, HANDOFF_DUE 1. This repo has
no person-held items and no milestones, so ASSIGN_DUE, NO_ASSIGNEE and OFF_MILESTONE could not
occur here; removing a state because one repo never saw it would break another
(shipmill/shipmill#2356).

This is W-4 of G-23's plan (shipmill/shipmill#2367): before any state is merged into a
neighbour by the one state table (shipmill/shipmill#2350), count how often each occurs across
the connected repos' gates, from records each gate already keeps on its host, and record a
verdict for every state no gate handed.

What the gate records today, on `main`, in its state directory on its host (`<state>` below,
not a path of this repo):

- `<state>/ticks.jsonl` (spec 113) gets one line per real tick, kept for `RETENTION`, 30 days
  (`src/shipmill/history.py`). Its `findings` are `noted(decision.work)`: on a LAUNCH line the
  handed row, cut to the subjects the gate claimed, as its kind (`ISSUES <STATE>` for a tier 6
  row) and the numbers it names; on an UNCHANGED line only the first item the walk found taken,
  which no session was handed; on QUIET and every other line none. Above `max_sessions` 1 a
  LAUNCH line's `launches` lists each session the tick started with its item (S-116-18), and a
  line written before that key (#2340) names only the tick's first session
- `<state>/sessions.jsonl` (spec 113) gets one line per ended session the gate launched, with the
  item it was handed, kept for the same 30 days
- `<state>/snapshot.json`'s `triage` key (spec 103, Part 3) holds each open issue's tier 6 reading at
  the last walk that read tier 6, full or patched: its number, state, title, note, links, due
  and updated. Each walk overwrites it, so it is one sample, not a history

So hands can be counted from the journals over a 30-day window, but how often a state is read
can't: nothing keeps tier 6's readings past the next walk.

## Behaviour

Adds: `shipmill states`, `src/shipmill/state_counts.py`, `tests/test_state_counts.py`, `states`, `--add`

**The gate keeps a count of what each walk read.** A tick whose walk read tier 6, in full or
patched, adds a `states` key to its `<state>/ticks.jsonl` line: each triage state its readings in
`<state>/snapshot.json` put at least one open issue in, with the number of open issues in it, such as
`{"NEW": 3, "BLOCKED": 12}`. It writes counts only, never a number, title or note. The line is
written by `history_step` in `src/shipmill/gate.py` and read by `src/shipmill/history.py`, which
already keeps keys it doesn't name; a line without the key reads as before. The journal's
retention is unchanged (D-122's 30 days).

**`shipmill states` counts.** A new read-only command in `src/shipmill/cli.py`, built in
`src/shipmill/state_counts.py`:

```
shipmill states [--since 30d] [--repo owner/name ...] [--fleet FILE] [--host] [--add FILE ...] [--json]
```

- **Repos.** As `shipmill deprecations` reaches them: this host's gate jobs (the launchd jobs
  `shipmill factory` reads), or those `--repo` and `--fleet` name, with the host's too under
  `--host`. A repo's records are its gate's state directory on this host. A named repo with no
  gate state directory on this host (its gate runs elsewhere, or it has none) is listed under
  "no records on this host" and never counted as zero
- **Window.** `--since` takes `<n>d` or `<n>h`, from 1 hour to 30 days, default 30 days, ending
  now. A window beyond 30 days exits 2 naming the journals' retention, since the records it
  asks for are gone. The report names, for each repo, the first and last record it counted, so
  a gate that started inside the window is not read as quiet before it
- **Records a gate may read**, all on its own host and all read-only:
  - `<state>/ticks.jsonl`: a hand is a session a LAUNCH line started, its `session` and each of its
    `launches`; its kind is the handed item's kind, as `brief()` journals it (`ISSUES NEW
    owner/repo` is a NEW hand). Its subjects are the numbers the line's `findings` name, and only
    for the line's own `session`: a `launches` entry beyond it names no numbers anywhere in the
    line, so it is a hand without subjects. An UNCHANGED, QUIET or any other line counts no hand,
    though its `findings` name an item. A read is a line's `states` key
  - `<state>/sessions.jsonl`: a session it holds that no tick line in the window started (a line
    written before the `launches` key, #2340) is a hand without subjects, its kind from its
    item. Its end, cost and subtype are not read
  - `<state>/snapshot.json`: only each reading's `state`, and only when no line in the window has a
    `states` key: then the current readings count as one sample, marked `(one sample at <read>)`
    in the table
  - nothing else: not `<state>/handed.json`, `<state>/known.json`, `<state>/sweep.json`, the session logs, or GitHub
- **The table.** One row per triage state of `triage_state.py` (all 36, action and report-only)
  and per tier 6 kind of `src/shipmill/walk.py`'s `TIERS` with any kind that fell to tier 6
  unplaced, in that order: hands (sessions), subjects (issues those sessions named), reads (the
  walks whose `states` had it) with the most open issues one walk read in it, and the repos that
  had it. A state no repo read or handed shows `0`, never left out. Subjects undercount hands
  without them, so the table also says how many hands of each kind had none
- **Across hosts.** `--json` prints the counts: for each repo its owner/name, host name and
  window, each kind's hands and subjects, and each state's reads and peak. Nothing else leaves
  the host: no issue number, title, note, item text, session id or path. `--add FILE`, repeated,
  adds another host's `--json` output to this host's counts; a repo in two files (its gate moved
  host inside the window) is summed, and the table names both hosts
- **Exit codes.** 0 with the table; 2 with no table when a journal line is malformed (naming the
  file and line, as `shipmill history` does), an `--add` file isn't `--json` output, the window
  is out of range, or there is no repo to read

**The outcome in `docs/state-model.md`.** Section 1.2 gains the frequency table `shipmill states`
printed, with its window and repo set stated. A public repo is named; private repos (those the
private terms file lists, or the token reads as private, D-107) are summed into one
`private repos (N)` column, so the public document names none. Every triage state and tier 6
kind with zero hands in it gets a verdict line: `merge into <STATE>` naming a neighbour it
differs from only in the prompt it gives the session, or `keep: <the case it covers>`. A test
reads the section and checks that each zero-hand row has a verdict naming an existing state.

## Acceptance criteria

- S-129-1: A tick whose walk read tier 6 writes `states` in its `<state>/ticks.jsonl` line, mapping each triage state with at least one open issue to that count, and writes no issue number, title or note into it; a tick that didn't read tier 6 writes no `states` key
- S-129-2: `shipmill states` counts one hand per session a LAUNCH line started, its `session` and each of its `launches`, of the kind its item names (the triage state for an ISSUES row); the line's own `session` takes as subjects the numbers its `findings` name, and each other hand counts as one without subjects
- S-129-3: An UNCHANGED or QUIET line, and every line other than LAUNCH, adds no hand and no subject, though its `findings` name an item
- S-129-4: A session in `<state>/sessions.jsonl` that no tick line in the window started counts as one hand of its item's kind without subjects; one a tick line started counts once
- S-129-5: Reads count, per state, the lines in the window whose `states` has it, with the largest count one line gave; with no `states` line in the window, the current `<state>/snapshot.json` readings count as one sample and the table marks it so
- S-129-6: `--since` above 30 days exits 2 naming the journals' 30-day retention, and the default window is 30 days; the report names each repo's first and last counted record
- S-129-7: A repo `--repo` or `--fleet` names that has no gate state directory on this host is listed under "no records on this host" and appears in no count, zero included
- S-129-8: The table has a row for every triage state of `triage_state.py` and every tier 6 kind of `walk_order.py`'s `KINDS`, a state no repo had showing 0
- S-129-9: `--json` output holds only repo names, host names, windows, and per-kind hand, subject, read and peak counts: no issue number, title, note, item text, session id or path
- S-129-10: `--add FILE` sums another host's `--json` output into the table, and a repo in two sources is summed with both hosts named; a file that isn't `--json` output exits 2
- S-129-11: A malformed `<state>/ticks.jsonl` or `<state>/sessions.jsonl` line exits 2 naming its file and line and prints no table; the command writes no file and makes no GitHub request
- S-129-12: `docs/state-model.md` section 1.2 holds the frequency table with its window and repo set, names no private repository, and gives every row with zero hands a verdict, `merge into <STATE>` naming an existing state or `keep: <case>`

## Out of scope

- Merging or removing a state: its own change, after the one state table of
  shipmill/shipmill#2350 exists, which these verdicts feed
- Counting a repo whose gate runs nowhere: its reads would come from a sampled
  `triage_state.py --json`, which reads GitHub and hands nothing; the table lists such a repo
  under "no records on this host"
- The kinds of tiers 1 to 5 and 7 (watch rows, intake, upstream): G-23's check names triage
  states only
- A window longer than 30 days: the journals' retention stays D-122's; a longer history needs
  its own decision
- Sending counts anywhere: the `--json` output stays with the person who ran it, and
  `--add` reads a file they carried

## Decisions relied on

- D-55
- D-100
- D-107
- D-122
- D-154

## Issues

- shipmill/shipmill#2651: S-129-1
- shipmill/shipmill#2652: S-129-2, S-129-3, S-129-4, S-129-5, S-129-6, S-129-7, S-129-8, S-129-11
- shipmill/shipmill#2653: S-129-9, S-129-10
- shipmill/shipmill#2654: S-129-12

## Verification

- S-129-1: tests/test_gate_states.py's `test_s129_1_*`; on 2026-12-12 `shipmill states` read `states` keys from the real ticks of the gates on one host as counts per state, and parses a key holding anything else as a malformed line; holds
- S-129-2: tests/test_state_counts.py's `test_s129_2_*`; the real run on 2026-12-12 counted hands per kind, subjects only for a line's own session (DIRECTION_DUE and SPEC_UNSPLIT hands have none); holds
- S-129-3: `test_s129_3_lines_other_than_launch_add_no_hand_though_their_findings_name_an_item`; holds
- S-129-4: `test_s129_4_a_session_no_launch_line_started_is_one_hand_without_subjects_and_a_started_one_counts_once`; holds
- S-129-5: `test_s129_5_*`; the real run marked three repos' reads `one sample at <time>`, as no tick line in their window kept `states`; holds
- S-129-6: `test_s129_6_*`; `shipmill states --since 31d` exited 2 naming the journals' 30-day retention (D-122), and the default run reported 30d with each repo's first and last record; holds
- S-129-7: `test_s129_7_*`; `shipmill states --repo shipmill/no-such-repo` listed it under "no records on this host" and counted it in no row; holds
- S-129-8: `test_s129_8_*`; the real run printed all 36 triage states, SPEC_UNSPLIT and the unplaced DIRECTION_DUE, zero rows showing 0; holds
- S-129-9: `test_s129_9_*`; the real `--json` output held only repo and host names, windows and counts, no issue number, session id or path; holds
- S-129-10: `test_s129_10_*`; `shipmill states --add <a markdown file>` exited 2 naming it as not `--json` output; holds
- S-129-11: `test_s129_11_*`; holds
- S-129-12: tests/test_state_model_frequency.py's `test_s129_12_*`; `docs/state-model.md` 1.2 holds the table of 2026-12-12 with its window, host and repo set, the 20 private repos summed into one column, and a verdict for each of the 21 rows with no hand; holds
