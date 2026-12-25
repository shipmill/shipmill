# S-061: The gate starts a session only when something changed that it can act on

status: built
serves: G-1

## Problem

"The gate keeps starting sessions on items where nothing has changed and nothing can be done"
(shipmill/shipmill#969). Across 14 connected repos, 126 of 595 gate sessions wrote nothing to
GitHub. Three patterns made most of them:

- `VERIFY_DUE` on one issue started 13 sessions in four days: its `## Check` waits on an
  artifact that doesn't exist yet, and each session concluded the same
- `PRS_OPEN` where every open pull request waits on the maintainer: 24 of 59 sessions in one
  repo, 7 of 41 in another
- `HANDOFF_DUE` that no longer held when the session read it: 13 sessions in one repo, one of
  them eight minutes after the hand-off. The cause was not established

Sessions that do write repeat too: "`triage_state.py` raises REVISIT for every postponed issue
on each new stable tag" (shipmill/shipmill#1013). Since 2026-11-01, four postponed issues here
each got 26 comments saying the release didn't touch them, all postponing again; one session
posted eight in 11 minutes. A repo runs one gate session at a time, so an idle one delays real
work, and the repeated comments bury the threads the maintainer reads.

On the default branch today (spec 046, `src/shipmill/walk.py`): a tick hands a session the
first item not handed within `retry_hours` (default 24) with the same fingerprint, and the
fingerprint of a tier 6 item covers every issue in its triage state (`VERIFY_DUE #842 #900`),
so one issue joining or leaving the state hands all of them again. After `retry_hours` an
unchanged item is handed again whatever its last session did. `PRS_OPEN` already leaves out a
pull request whose needs-decision question waits (`watch_state.py`), and a person's pull
request with an assignee (PRS_PARKED), but not one labelled `shipmill-ready` that waits on the
maintainer's merge under `[autonomy] land = "propose"`. `triage_state.py` reads REVISIT
whenever the newest triage comment of a postponed issue is older than the newest stable tag.

The opportunity is shipmill/shipmill#1052.

## Behaviour

This spec extends spec 046 (the walk and `handed.json`), spec 040 (`land = "propose"`), and
spec 048 (`tick.json`), and adds a row to github-ship-watch's report. A tick keeps spec 046's order: hold, busy, still working, the change
check, the walk, the decision, then the prune (D-56).
Spec 103 runs a pre-check before the hold check and the change check, and reuses the hold read
between change checks: a tick that runs no change check reads no hold from GitHub (D-118).

### Subjects

An item of tier 3, 4, or 6 (`PRS_OPEN`, `AGENT_DRAFT`, `VETOED`, and each `ISSUES` row of a
triage state) names issues or pull requests in its detail: `#842 #900`, or `VERIFY_DUE #842
#900`. Those are its **subjects**, read as `#N` with `N` digits only. An item of tier 1, 2, 5,
or 7 has none and is handed by its fingerprint as spec 046 says, unchanged: production and the
release lane keep `retry_hours`.

### Handing by subject

`handed.json` (`src/shipmill/walk.py`, `Handed`) records a handed subject under the key
`<kind> #<N>`, such as `ISSUES VERIFY_DUE #842` or `PRS_OPEN #12`, with `session` and `at` as
today, and for a pull request its `head` (the head SHA) and `rollup` (the head's check rollup
state) from the change check. A kind is the item's kind (`Finding.kind`), so the same issue in
another triage state is another subject: a state change is new work.

A walk takes an item with subjects as the item **cut to its subjects not taken**: its detail
keeps only those `#N`, and its fingerprint is the cut item's. An item whose every subject is
taken is no item, and the walk goes on as it does past a handed item today. A LAUNCH records a
hand for each subject of the cut item.

The prompt (`src/shipmill/gate.py`, `prompt`) names a cut item's subjects after its brief, as
`- ISSUES VERIFY_DUE shipmill/shipmill: #900 (tier 6)`. The numbers are digits the gate parsed,
never the detail's other text (#114), and one line under the list says: `Work on the numbers
named; the others were handed to an earlier session and nothing changed on them since.`

### A subject is taken

A subject is **taken** when its hand is:

- **within `retry_hours`**, as spec 046 holds an item today, or
- **idle**: past `retry_hours`, its session didn't end dead (S-046-15), and nothing changed on
  the subject since the hand: its `updatedAt` on GitHub is earlier than the hand's `at` less
  `CURSOR_OVERLAP` (5 minutes), and for a pull request its head SHA and check rollup state equal
  the hand's

A session that commented on, labelled, or pushed to its subject moved `updatedAt` past the
hand, so its subject is not idle: past `retry_hours` it is handed again, as today. A session
that wrote nothing on it left `updatedAt` where it was, so its subject waits, past
`retry_hours`, until someone or something changes it: a comment, a label, an edit, a close, a
push, or a pull request's checks finishing. The 5 minutes keep a skew between the host's clock
and GitHub's from reading a session's own write as no change; a subject updated just before its
launch costs one more session, never a missed one.

**Where it is read.** A pull request's `updatedAt`, head, and rollup come from the change
check's query (S-046-3), which reads them already. An issue's `updatedAt` comes from one
GraphQL query (`src/shipmill/walk.py`), `issueOrPullRequest(number: N) { ... on Issue {
updatedAt } }` aliased once per issue, at most 100 per query, for every issue subject past
`retry_hours` the walk meets; a walk that meets none runs none.

**What the gate remembers, and where (N-2).** The facts that decide are GitHub's: a subject's
`updatedAt`, head, and rollup. `handed.json` keeps only which subjects the gate handed and
when, as it does under D-58, in the gate's state directory beside `cursor.json`. It is a cache
of the gate's own launches, not state another reader needs: deleted, every subject reads not
taken and is handed once more, never missed. The gate writes nothing new to GitHub for this.

**Dropping a hand.** An idle hand stays in `handed.json` past `retry_hours`. It drops when its
subject changed (the walk then hands the subject again and records the new hand), when a walk
that read every tier no longer finds the subject (#926: the issue closed, or left that triage
state), and when its session ended dead (S-046-15).

**The gate's side of the change check.** A hand past `retry_hours` is a change (S-046-2) on the
first tick after its `retry_hours` runs out, as today. The walk that finds it idle marks it
`idle: true` in `handed.json`, and an idle hand is no change on later ticks: a change to its
subject shows in the change check itself (an updated issue, a pull request's head, labels, or
rollup), so a tick with nothing else new stays QUIET.

**UNCHANGED.** When the walk reaches the end and every item it found is taken, the tick reads
UNCHANGED as S-046-14 says. When the first such item's subject is idle, the reason reads
`every item was handed; the first, <kind> #<N>, went to session <id>, which wrote nothing on
it; it waits for a change`.

### Idle subjects are listed in the watch report

An idle subject waits with no ceiling, so it must not wait unseen: on 2026-11-13, 24 requests
were found waiting since October with nothing reporting them (#1043). The tick line and
`handed.json` alone would hide an idle hold the same way. github-ship-watch's report lists each
one in a row of its own, so a person, a watch loop, and a fleet report read it without opening
the gate host's state directory.

`watch_state.py` gives one **GATE_IDLE** row per hand in `handed.json` marked `idle: true`,
in its Agents section beside LOOP and GATE_SESSIONS_DEAD:

```text
GATE_IDLE      ISSUES VERIFY_DUE #842  idle since 2026-10-02 14:05 UTC (42 d ago): session 5c1e9a7b wrote nothing on it; waits for a change
```

Its subject is the hand's key, `<kind> #<N>`; its detail reads `idle since <YYYY-MM-DD HH:MM>
UTC (<age> ago): session <id> wrote nothing on it; waits for a change`, where the time is the
hand's `at`, the age is worded by `ago` as the other rows word one, and the id is the hand's
session. The rows are ordered oldest first, so the longest wait leads.

Amended by spec 092 (#1659): Spec 092 reads the waited item in the change check and hands an
idle subject that names nothing once after `idle_days`, so an idle subject no longer waits
with no ceiling when it names nothing; the row's end says which (S-092-14), and with
`idle_days = 0` and no waited item it reads as above.

- **Where it reads:** the state directory of the gate's folder (`gate_folder`: launchd's
  working directory, else `tmp/shipmill-gate` beside the main checkout, else the checkout),
  `<git rev-parse --git-common-dir>/shipmill/handed.json`, as JSON with the standard library.
  No file, or no idle hand in it, gives no row; a file that isn't the JSON object the gate
  writes exits 2, as any malformed read does
- **What it is:** reported, never an action by itself and never an agent's row: the subject
  waits on someone or something outside the gate, as decision 1 holds. It changes no exit
  code, and no session starts for it
- **Where it prints:** the full report and `--no-host`, as LOOP does; `--tier`, `--sweep`, and
  `--host` print none, so the gate's own reads and its fingerprint are unchanged. `shipmill
  status` shows it on its "other" line, as it does any row it doesn't place (S-009-13)

The row is read from the host because only the host holds the hand; the deciding facts stay
GitHub's, and the row names the subject so a person can open it there.

### PRS_OPEN leaves out what waits on the maintainer's merge

Under `[autonomy] land = "propose"`, a session reviews a pull request and labels it
`shipmill-ready` for a person to merge (spec 040); after that it waits on the maintainer.
`watch_state.py` lists such a pull request in PRS_PARKED as `TO_MERGE #N`, beside its
`WITH_PERSON` part (`WITH_PERSON #4 (@a); TO_MERGE #12`), not in PRS_OPEN, in tier 3's read
and in the full report. It needs no read beyond the labels tier 3 already has. Under `act` and
`observe` a labelled pull request is listed as today. `shipmill status` already reports these
as waiting on you to merge (S-040-11) and is unchanged.

### A hand-off is read again before its session starts

Before a LAUNCH whose item's kind is `ISSUES HANDOFF_DUE`, after the preflights (spec 035, spec
048, the hooks self-test), the gate runs tier 6's read again (`watch_state.py --json --tier 6`
with the change check's data, S-046-7) and cuts the item to the subjects that still read
HANDOFF_DUE. A dry run reads again too.

- **Some still read HANDOFF_DUE:** the session starts for those alone, and the hands record
  those alone
- **None does:** the tick starts no session and writes no `cursor.json` or `handed.json`, so
  the next tick walks again. Its decision is QUIET, `HANDOFF_DUE #N read again: no longer due;
  the next tick walks again`, and `tick.json` records it, so the next case leaves its evidence
  for the cause #969 couldn't establish

### A postponed issue comes back when what it waits on changed

**The recorded form.** A postpone comment (`skills/github-issue-triage/references/comments.md`,
Postpone and Postpone (no goal)) may carry one line naming the paths the decision depends on,
each in backticks, separated by commas:

```markdown
Revisit on: `src/shipmill/gate.py`, `skills/github-ship-watch/**`
```

A path is relative to the repo's root; `**` matches any run of characters, `/` included, `*`
any run without `/`, and `?` one character other than `/`; anything else matches itself. The
Postpone (no goal) template carries `` Revisit on: `docs/product.md`, `docs/product/**` ``, since
a goal added to the direction is what it waits on. A postpone that waits on another issue or
pull request already has its form: a `Depends on` line in the body, which `triage_state.py`
reads as BLOCKED until it closes and UNBLOCKED then (spec 017); this spec adds no other kind of
condition.

**The reading.** `triage_state.py` (`skills/github-issue-triage/scripts/triage_state.py`) reads
a postponed issue whose newest triage comment has a `Revisit on:` line:

- **REVISIT**, `postponed before <tag>; <path> changed`, when the newest stable tag is newer
  than the comment and a file that changed between the base and the newest stable tag matches
  one of the paths. The base is the newest stable tag created before the comment
- **POSTPONED**, its note `waits on <paths>`, when none matches
- **REVISIT** as today, `postponed before <tag>`, when there is no stable tag before the
  comment, or GitHub's compare can't list every changed file: a missed revisit is worse than
  one more session
- **REVISIT**, `revisit line unreadable: <the line, cut to 100 characters>`, when the line
  names no path in backticks, so a session rewrites it

The changed files come from `gh api repos/<repo>/compare/<base>...<newest>`, paged with
`per_page=100`, read once per base tag in a run whatever the number of issues that share it.

Amended by #3167: they come from git in the checkout the read runs in, once per base tag, when its
`origin` is the repo read and it has both tags; the compare is asked only when the checkout can't
answer. A file changed when it differs between the two tags themselves, so one a hotfix base already
had as the newest tag has it did not change. GitHub's compare lists at most 300 files, so past them every postponed issue read REVISIT
whatever its paths did, while git lists every file and spends no GitHub call.

A postponed issue whose newest triage comment has no `Revisit on:` line reads REVISIT and
POSTPONED as today, so an issue postponed before this spec isn't lost; the session that takes
up its next REVISIT adds the line when it postpones again.

### Docs

- `skills/github-issue-triage/references/comments.md`: the `Revisit on:` line in both postpone
  templates, and when to use a `Depends on` line instead
- `skills/github-issue-triage/SKILL.md` (the REVISIT bullet) and
  `skills/github-issue-triage/references/triage-rubric.md` (the REVISIT row): REVISIT comes
  when a recorded path changed, or on every stable tag without one
- `skills/shipmill-setup/SKILL.md`, The gate: a tick hands an item's issues and pull requests
  one by one, and one whose last session wrote nothing on it waits until it changes
- `skills/github-ship-watch/SKILL.md`: PRS_PARKED's `TO_MERGE` part, and the GATE_IDLE row
  among the reported rows, with what a person does about one (answer or change the subject on
  GitHub, or close it)
- `skills/github-ship-watch/scripts/watch_state.py`'s help text: the GATE_IDLE row in its
  Agents section
- Spec 046, under S-046-2 and S-046-13: a line saying spec 061 hands an item's subjects one by
  one and keeps an idle hand past `retry_hours`

## Acceptance criteria

- S-061-1: A LAUNCH of an item of tier 3, 4, or 6 records in `handed.json` one hand per `#N` its detail names, keyed `<kind> #<N>`, with session and at, and for a pull request its head SHA and check rollup; a LAUNCH of an item of tier 1, 2, 5, or 7 records its fingerprint as before
- S-061-2: With `ISSUES VERIFY_DUE #842 #900` found and `#842` handed within `retry_hours`, the tick launches the item cut to `#900`, its prompt names `#900` and not `#842`, and its new hand is for `#900` alone
- S-061-3: An item whose every subject is handed within `retry_hours` is no item: with no other item the tick reads UNCHANGED naming it, as S-046-14 does
- S-061-4: An issue subject whose hand is past `retry_hours`, whose session didn't end dead, and whose `updatedAt` is earlier than the hand's at less 5 minutes is handed to no session, and its hand stays in `handed.json` marked idle
- S-061-5: A pull request subject whose hand is past `retry_hours`, with the same head and check rollup as the hand and an `updatedAt` earlier than the hand's at less 5 minutes, is handed to no session; with a new head, a new rollup, or a later `updatedAt` it is handed again on that walk and its hand replaced
- S-061-6: An issue subject whose hand is past `retry_hours` and whose `updatedAt` is at or after the hand's at less 5 minutes is handed again on that walk, and its hand replaced
- S-061-7: A walk that meets issue subjects past `retry_hours` reads their `updatedAt` in one GraphQL query per 100 of them; a walk that meets none runs no such query, and a pull request's `updatedAt` comes from the change check alone
- S-061-8: A hand past `retry_hours` makes the first tick after its `retry_hours` runs out walk; once that walk marks it idle, a tick with no other change reads QUIET with no tier read
- S-061-9: An idle hand drops from `handed.json` when a walk that read every tier no longer finds its subject, and when its session ended dead
- S-061-10: An UNCHANGED tick whose first taken item's subject is idle reads `every item was handed; the first, <kind> #<N>, went to session <id>, which wrote nothing on it; it waits for a change`
- S-061-11: Under `land = "propose"`, `watch_state.py --json --tier 3` and the full report list an open pull request labelled `shipmill-ready` in PRS_PARKED as `TO_MERGE #N` and not in PRS_OPEN; under `act` and `observe` they list it as before
- S-061-12: Before starting a session for an `ISSUES HANDOFF_DUE` item, on a real tick and a dry run, the gate runs `watch_state.py --json --tier 6` again and starts the session, and records hands, for the subjects that still read HANDOFF_DUE only
- S-061-13: When no subject still reads HANDOFF_DUE on that read, the tick starts no session, writes no `cursor.json` or `handed.json`, and decides QUIET with `HANDOFF_DUE #N read again: no longer due; the next tick walks again`, which `tick.json` records
- S-061-14: `triage_state.py` reads a postponed issue whose newest triage comment has `` Revisit on: `src/a/**` `` as POSTPONED with the note `waits on src/a/**` when no file under `src/a/` changed between the newest stable tag before the comment and the newest stable tag, and as REVISIT naming the changed path when one did
- S-061-15: The compare is read once per base tag in a run, however many postponed issues share it, and paged with `per_page=100`; a compare that can't list every changed file, and an issue with no stable tag before its comment, read REVISIT as today
  - Amended by #3167: a checkout whose `origin` is the repo and that has both tags lists the changed files itself, every one of them, and no compare is read; the compare, with its cap, answers for any other checkout
- S-061-16: A postponed issue whose newest triage comment has no `Revisit on:` line reads REVISIT and POSTPONED exactly as before this spec
- S-061-17: A `Revisit on:` line that names no path in backticks reads REVISIT with the note `revisit line unreadable: <the line>`
- S-061-18: A `Revisit on:` path matches with `**` across `/`, `*` and `?` within one path segment, and every other character as itself: `src/**` matches `src/a/b.py`, `src/*.py` matches `src/a.py` and not `src/a/b.py`
- S-061-19: `skills/github-issue-triage/references/comments.md`, `skills/github-issue-triage/SKILL.md`, `skills/github-issue-triage/references/triage-rubric.md`, `skills/shipmill-setup/SKILL.md`, `skills/github-ship-watch/SKILL.md`, `watch_state.py`'s help text, and spec 046 say what the Docs list says
- S-061-20: With `handed.json` in the gate folder's state directory holding two idle hands, `ISSUES VERIFY_DUE #842` at 2026-10-02 14:05 UTC and `PRS_OPEN #12` at 2026-10-20 09:00 UTC, and one hand not idle, `watch_state.py`'s full report gives exactly two GATE_IDLE rows, `ISSUES VERIFY_DUE #842` first, each detail reading `idle since <the hand's at, YYYY-MM-DD HH:MM> UTC (<age> ago): session <its session> wrote nothing on it; waits for a change`
- S-061-21: A GATE_IDLE row is reported with `agent` false and changes no exit code; `--no-host` prints it, `--tier N`, `--sweep`, and `--host` print none, and with no `handed.json`, or none marked idle, the report gives no GATE_IDLE row
- S-061-22: A `handed.json` that isn't a JSON object of hands, as the gate writes it, makes `watch_state.py` exit 2 with an error line naming its path

## Out of scope

- Telling every write a session made: whether it wrote is read from the subject's own
  `updatedAt`, so a session that wrote only elsewhere (a new issue that doesn't touch the
  subject) leaves its subject idle. A triage state that such a write changes (a pull request
  that makes an issue IN_PROGRESS) moves the item out anyway
- A ceiling on how long an idle subject waits: it waits until it changes, and the GATE_IDLE
  row lists it meanwhile (Decisions for you)
- A GATE_IDLE row as an action, or a notice on GitHub for an idle subject: the row is
  reported, and a write on the subject would move its `updatedAt` and hand it again
- Idle hands for tiers 1, 2, 5, and 7: production, the release lane, upgrades, and the
  direction keep `retry_hours`; their items have no issue or pull request to read a change from
- A pull request held only by a hold comment: reading every open pull request's comments on
  each tier 3 read costs what S-046-6 keeps out; after one session that finds it held and writes
  nothing, it waits as an idle subject until it changes
- The cause of the stale HANDOFF_DUE sessions: this spec reads the hand-off again and records a
  disagreement in `tick.json`; a fix of the cause, once that evidence names it, is its own issue
- A `Revisit on:` condition other than paths, such as a dependency's release: a postpone that
  waits on another item uses a `Depends on` line; any other condition keeps today's reading
- How QUIET's in-flight part words a `shipmill-ready` pull request (spec 048): it still counts
  as waiting to land
- `shipmill status` and `shipmill factory`: they report as before, save that status shows a
  GATE_IDLE row on its "other" line as it shows any row it doesn't place

## Decisions relied on

- D-16: unattended sessions work only on trusted authors' items; the cut item and its prompt
  name digits the gate parsed, never an issue's text
- D-56: the prune runs after the decision, whatever it is, the re-read QUIET included
- D-58: a tick checks for change first, walks the tiers in order, and keeps its cursor and its
  handed items in the state directory; this spec keeps an idle hand there past `retry_hours`
  (Decisions for you proposes the rule that refines D-58)

## Issues

- shipmill/shipmill#1161: S-061-1, S-061-2, S-061-3, S-061-4, S-061-5, S-061-6, S-061-7, S-061-8, S-061-9, S-061-10, S-061-12, S-061-13
- shipmill/shipmill#1162: S-061-11
- shipmill/shipmill#1163: S-061-14, S-061-15, S-061-16, S-061-17, S-061-18
- shipmill/shipmill#1167: S-061-19, S-061-20, S-061-21, S-061-22

## Verification

Checked against the default branch with #1161, #1162, #1163, and #1167 on it: `uv run pytest
-q tests/test_gate_hands.py tests/test_revisit_on.py tests/test_watch_tiers.py
tests/test_status_autonomy.py tests/test_watch_gate_idle.py` passes, and each criterion's tests
are below; pass for every one.

- S-061-1: verified, `test_s061_1_a_launch_of_tier_3_4_or_6_records_one_hand_per_subject`, `test_s061_1_a_launch_of_tier_1_records_its_fingerprint_as_before`, `test_s061_1_subjects_are_digits_the_gate_parsed`, `test_s061_1_handed_json_round_trips_and_refuses_a_malformed_hand` (`tests/test_gate_hands.py`)
- S-061-2: verified, `test_s061_2_an_item_is_cut_to_its_subjects_not_taken`, `test_s061_2_an_item_with_no_subject_taken_is_handed_whole_and_named_as_before`
- S-061-3: verified, `test_s061_3_an_item_whose_every_subject_is_taken_is_no_item`
- S-061-4: verified, `test_s061_4_an_issue_unchanged_since_its_hand_is_idle`, `test_s061_4_a_subject_whose_session_ended_dead_is_never_idle`
- S-061-5: verified, `test_s061_5_a_pull_request_unchanged_since_its_hand_is_idle`, `test_s061_5_a_pull_request_that_changed_is_handed_again_and_its_hand_replaced`
- S-061-6: verified, `test_s061_6_an_issue_updated_since_its_hand_is_handed_again`, `test_s061_6_an_issue_whose_updated_at_github_doesnt_give_reads_changed`
- S-061-7: verified, `test_s061_7_a_walk_reads_issue_updated_at_once_and_none_without_a_subject_past_retry`, `test_s061_7_issue_updated_at_is_one_graphql_query_per_100`
- S-061-8: verified, `test_s061_8_an_expired_hand_walks_once_then_its_idle_mark_is_quiet`, `test_s061_8_an_idle_subject_updated_on_github_is_handed_again`, `test_s061_8_an_idle_hand_a_launch_above_it_didnt_meet_loses_its_mark_when_it_changed`
- S-061-9: verified, `test_s061_9_an_idle_hand_drops_when_a_full_walk_no_longer_finds_its_subject`, `test_s061_9_an_idle_hand_drops_when_its_session_ended_dead`
- S-061-10: verified, `test_s061_10_an_unchanged_tick_whose_first_subject_is_idle_says_it_waits_for_a_change`
- S-061-11: verified, `test_s061_11_tier_3_parks_a_ready_pull_request_to_merge_under_propose_alone`, `test_s061_11_the_full_report_parks_a_ready_pull_request_to_merge_under_propose_alone` (`tests/test_watch_tiers.py`), `test_s061_11_status_reads_watch_states_to_merge_part_as_before` (`tests/test_status_autonomy.py`)
- S-061-12: verified, `test_s061_12_a_hand_off_is_read_again_and_started_for_what_is_still_due`
- S-061-13: verified, `test_s061_13_a_hand_off_no_longer_due_starts_nothing_and_writes_no_cursor`
- S-061-14: verified, `test_s061_14_a_postpone_whose_paths_did_not_change_waits`, `test_s061_14_a_postpone_whose_path_changed_is_revisited_naming_it`, `test_s061_14_the_script_reads_the_compare_for_a_postponed_issue` and the rest of `tests/test_revisit_on.py`'s S-061-14 tests
- S-061-15: verified, `test_s061_15_the_compare_is_read_once_per_base_tag`, `test_s061_15_a_full_page_of_files_reads_the_next_page`, `test_s061_15_a_compare_at_githubs_cap_of_300_files_reads_revisit`, `test_s061_15_no_stable_tag_before_the_comment_reads_revisit`; as amended by #3167, the `test_3167_*` tests of `tests/test_revisit_on.py`
- S-061-16: verified, `test_s061_16_without_the_line_it_reads_as_before`
- S-061-17: verified, `test_s061_17_an_unreadable_line_reads_revisit_quoting_it`, `test_s061_17_the_unreadable_line_is_cut_to_100_characters`
- S-061-18: verified, `test_s061_18_a_path_matches_by_its_own_glob_rules`
- S-061-19: verified, `test_s061_19_the_docs_say_what_spec_061s_docs_list_says` (`tests/test_watch_gate_idle.py`), which reads each file of the Docs list and `watch_state.py`'s help text
- S-061-20: verified, `test_s061_20_the_idle_hands_are_two_rows_oldest_first`, `test_s061_20_the_rows_read_handed_json_as_the_gate_writes_it` (a `handed.json` written by the gate's own `Handed.save`, at an offset other than UTC), `test_s061_20_the_full_report_gives_the_two_gate_idle_rows` (the full report as a subprocess), `test_s061_20_the_hands_are_read_from_the_gate_folders_state_directory`
- S-061-21: verified, `test_s061_21_a_gate_idle_row_is_no_agents_and_changes_no_exit_code`, `test_s061_21_tier_sweep_and_host_reads_print_no_gate_idle_row`, `test_s061_21_no_handed_json_or_no_idle_hand_gives_no_row`
- S-061-22: verified, `test_s061_22_a_malformed_handed_json_is_refused_naming_its_path`, `test_s061_22_the_watch_exits_2_on_a_malformed_handed_json`
