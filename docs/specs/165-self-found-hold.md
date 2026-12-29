# S-165: Work an agent finds itself waits until the maintainer accepts it, by a setting the gate reads

status: built
serves: G-15, G-22

## Problem

Since shipmill/shipmill#2684 (2026-12-12), an issue a session finds itself in shipmill's own
code goes under the held project shipmill/shipmill#2683, so it reads BLOCKED
`project #2683 held` (spec 106, S-106-16) and the gate does not work on it
(shipmill/shipmill#3244). The mechanism has three faults:

- **It rests on a prompt sentence.** The `[agents] prompt` line of `.github/shipmill.toml` asks
  the filing session to attach the issue. A session that forgets leaves it loose, and the gate
  takes it up as NEW, then UNBLOCKED
- **It hit GitHub's limit.** #2683 holds 100 sub-issues, GitHub's maximum, so newer self-found
  issues are held by a blocked-by link to #2683 instead. One meaning now has two link kinds, and
  `triage_state.py` reads them differently: `project #2683 held` for a sub-issue,
  `shipmill/shipmill#2683:open(native)` for a linked one
- **Nothing reviews the pool.** #2683 has no result and no end; an issue leaves it only when the
  maintainer removes it by hand, and nothing closes or reviews what lands there

#2684 said a deterministic setting would replace the prompt sentence once a week of numbers
showed the limit works. This spec is that setting: a rule the triage read and the gate's start
predicate (spec 130) read themselves, so no sentence in a prompt and no link holds the work.

## Behaviour

Adds: `[agents] self_found_held_since`, `--self-found-since`, `filed`, `origin=gate`,
`origin=steered`, `found`, `held-stale`, `accepted_by`,
`self-found, held until the maintainer accepts it`

### The setting

`[agents] self_found_held_since = <date>` (a TOML date, `src/shipmill/agents.py`) turns the rule
on for the repository; without the key nothing changes, in this repository or any other. The key
needs `[agents] app_id`: without it the config refuses the key with its name and why (the rule
reads "an issue the App filed", which only an App's author tells), and only this feature stops.
The gate passes the date to the triage read as `--self-found-since <date>` beside
`--parked-days` (`src/shipmill/state/watch.py`, `src/shipmill/walk.py`).
`docs/install.md` names the key with the other `[agents]` keys.

### Filing says where it came from

`shipmill gh issue create` (`src/shipmill/app_gh.py`) opens every body it files with a `filed`
pair (`src/shipmill/model.py`'s `MARKS`), under any `item` pair the body opens with:

- `filed origin=gate` when it runs in a gate session (`SHIPMILL_GATE=1`, as spec 119 tells a gate
  session), its subagents included, since they inherit the environment
- `filed origin=steered` otherwise: a session the maintainer started by hand, as spec 119's
  `Shipmill-Origin: steered` names it

The `filed` kind's writers lack the session, so a body file that carries a `filed` pair is
refused with `WRITER_BY_OPERATION` before gh runs, as spec 160 refuses any kind an operation alone
writes; the operations that file through the GitHub client (the sweep's upgrades, the permission
notice, the pool review's record) write none.

### The hold

`triage_state.py` (`skills/github-issue-triage/scripts/triage_state.py`, its logic in
`src/shipmill/state/triage.py`) and the item cache's derive (`src/shipmill/item_rules.py`, read by
`shipmill items show`, `src/shipmill/items_show.py`) read an open issue as **self-found** when,
with `--self-found-since D` and `--bot-login` given:

1. its author is the `--bot-login` and its body carries the agent marker (D-62)
2. it was created on or after D
3. its body's `filed` pair says `origin=gate`, or it has no `filed` pair: an issue filed past
   `shipmill gh issue create`, or before this build, is held, never freed
4. it is no part of accepted work, none of:
   - its `item builds=` pair names a spec whose status on the default branch is `approved` or
     `built`
   - its `plan-item plan=#P` pair names a plan the intake read (`shipmill state intake`) reads
     PLAN_ACCEPTED or PLAN_FILED (spec 028)
   - it is a sub-issue of a project head labelled `project` and `focus` (spec 108)
   - an open issue of another repository is blocked by it (a connected repository's gate waits on
     it)
   - it is labelled `opportunity`, `goal-plan`, `goal-proposal`, `project`, `shipmill-upgrade`,
     `shipmill-direction`, `shipmill-pool-review`, `shipmill-hold`, `incident`, `upstream`,
     `human`, or `role:<name>`: an item of shipmill's own machinery or a person's step
5. the maintainer has not accepted it: no `+1` reaction on its body by a login the maintainer role
   resolves (`shipmill roles`, spec 036)

A self-found issue reads BLOCKED with the note `self-found, held until the maintainer accepts it`
where it would read NEW, NEEDS_PR, UNBLOCKED, PARKED_DUE, or REVISIT; one already BLOCKED by
another hold keeps that note and adds this one; every other state (IN_PROGRESS, NEEDS_DECISION,
DECIDED, DONE_NOT_CLOSED, and the rest) reads as before, so a pull request already open for it
lands as any other. The reaction is a native field read by the deterministic readers (D-198): no
session reads prose to free an issue, and no write a session makes as the App (a comment, a
reading, a decision note, a marker, a link, a label) counts as the maintainer's `+1`.

The triage read asks GitHub for the `+1` reactions only of the open issues the `--bot-login`
authored on or after D, so a repository without the key sends its query unchanged (G-15); the
item cache keeps the reacting logins as the issue's fact `accepted_by`
(`src/shipmill/item_facts.py`).

**How the gate notices a `+1`.** A reaction is not taken to move an issue's `updatedAt`, so the
pre-check (D-118) and the list read's due test (D-154) may not see it. The gate reads it on the
next tick that reads tier 6 anyway: a sweep tick (every `[agents] sweep_hours`, D-156's floor,
which D-154 makes due), or an earlier change check that reads tier 6 for another change. An
accepted issue is so taken up at most `sweep_hours` after the `+1`, with no new read per tick
(G-15); a comment by the maintainer moves `updatedAt` and is read on the next change check, as
any comment is.

### The start predicate reads it

A candidate (spec 130) that is self-found gets a hold `{"kind": "found", "on": "<owner/repo>#N",
"state": "open", ...}` on itself in its start record, and `start.holds` (`src/shipmill/start.py`)
returns the clause `found`, after `hold`, with the reason `self-found, held until the maintainer
accepts it`, the holder `maintainer`, and what clears it, `the maintainer's +1 on #N`. The walk
hands no row the clause holds and records no hand for it (S-130-12); `shipmill items show N` names
the clause with its holder. The `found` hold is the rule's own, so it needs no link to any issue.

### The held pool is reviewed

`shipmill pool review --json` (`src/shipmill/pool.py`, spec 145) gains `held` in its result: each
open self-found issue with its number, title, creation date, and days since its last update. It
proposes `held-stale` for each one not updated for 30 days.

This changes two rules of spec 145:

- **S-145-13's unchanged short-cut.** A held issue that crosses the 30-day mark changes nothing
  on GitHub, so the short-cut alone would never propose it. Each run comment records the numbers
  of the self-found issues its run listed under `held`. A run whose list read shows nothing
  changed still takes each of those numbers that the list read holds open, with its `updatedAt`,
  which the list read already holds: when one crossed the 30-day mark since the newest run
  comment, the run is not unchanged, and it reads and proposes as a full run; otherwise it prints
  `"unchanged": true` and writes nothing, as before. No read is added for this test
- **S-145-11's caps.** `held-stale` proposals count against the caps like any other kind: at most
  10 new proposals a run and at most 30 open ones. Among the `held-stale` proposals due, the
  issues updated least recently come first, so a large pool (about 100 from #2683) drains over
  several runs, oldest first, and never crowds the record past its caps

`shipmill pool take` of a `held-stale`
proposal closes the issue as not planned, as D-184 closes a duplicate: at `act` with a comment
naming the proposal, at `notify` or `ask` with the decided comment and the `decided` label too, at
`never` nothing. A reopen is the veto: the next run records the proposal declined (undone), and
the reopened issue stays held until the maintainer's `+1`. `skills/github-issue-triage/SKILL.md`'s
"Review the pool" names the new kind.

### Moving off #2683

The build ends the held project's use here, in this order:

1. `.github/shipmill.toml` sets `self_found_held_since = 2026-12-12` (the day #2684 merged) and
   drops the `[agents] prompt` sentence that names #2683 and its sub-issues
2. Before any link is removed, `triage_state.py` is run with the new flag; every open issue #2683
   holds (a sub-issue or a blocked-by link) must read self-found. One that doesn't (filed by a
   person, or accepted work) is listed in the build's pull request for the maintainer
3. The open issues the rule newly holds that #2683 did not (App-filed since 2026-12-12, outside
   accepted work, such as issues filed on the maintainer's word) are listed in the same pull
   request, so the maintainer gives each one they want worked their `+1`
4. Each open sub-issue is removed from #2683 and each blocked-by link to #2683 is unlinked
   (`chains.py unlink`), and #2683 is closed as completed with a comment naming this spec

The skill prose that sends self-found work under a project (`.github/shipmill.toml`'s prompt) and
`docs/state-model.md`'s clause list are updated in the same build.

### Decision to record

The build records a new `D-n` (the next free number on its base), once the maintainer approves
this spec: "In a repository with `[agents] self_found_held_since`, an issue the App filed in a gate
session on or after that date, outside accepted work, is held until a `+1` on its body by a login
the maintainer role resolves; `shipmill gh issue create` writes its `filed origin=` pair, and a
`held-stale` one is closed by the pool review at notify". It names the D-n entries this spec's
"Decisions for you" answers depart from, if any.

## Acceptance criteria

- S-165-1: a config with `[agents] self_found_held_since = 2026-12-12` and `app_id` loads with the date; with the key and no `app_id` the config refuses the key naming it and why, and a config without the key loads as before
- S-165-2: `shipmill gh issue create --body-file F` opens the filed body with the `filed origin=gate` pair when `SHIPMILL_GATE=1` and with `filed origin=steered` otherwise, under any `item` pair F opens with; a body file that holds a `filed` pair exits 2 with `WRITER_BY_OPERATION` and nothing is written
- S-165-3: with `--self-found-since 2026-12-12 --bot-login '<slug>[bot]'`, an open issue the App filed on or after that date with `filed origin=gate`, or with no `filed` pair, and outside accepted work, reads BLOCKED noted `self-found, held until the maintainer accepts it` where it would read NEW, NEEDS_PR, UNBLOCKED, PARKED_DUE or REVISIT, and keeps any other state; without the flag, or created before the date, or authored by a person, it reads as before
- S-165-4: each of `filed origin=steered`, an `item builds=` pair naming a spec `approved` or `built` on the default branch, a `plan-item` pair under a PLAN_ACCEPTED or PLAN_FILED plan, a sub-issue of a head labelled `project` and `focus`, an open issue of another repository blocked by it, and each exempt label listed in Behaviour makes an otherwise self-found issue read as it would without the rule; an `item builds=` pair naming a `draft` spec does not
- S-165-5: a `+1` reaction on the body by a login the maintainer role resolves makes the next read read the issue as it would without the rule; a `+1` by another login or the App, a maintainer's comment, a decision note, a reading, or any other reaction leaves it held
- S-165-6: a self-found candidate's start record carries a `found` hold on itself, and `start.holds` returns the clause `found` last, with holder `maintainer` and clears `the maintainer's +1 on #N`; `shipmill gate --dry-run --walk` hands no row for it, and `shipmill items show N` names the clause and its holder
- S-165-7: the Check of #3244: on a fake hub with the key set and no `[agents] prompt`, an issue filed through `shipmill gh issue create` with `SHIPMILL_GATE=1` and no link to any issue reads BLOCKED with the self-found note and no session is started on it on the next tick; after the session's further writes as the App (a comment, an edit adding an `item` pair, a reading, a decision note, a blocked-by link removed) it still reads BLOCKED, and only the maintainer's `+1` makes it read UNBLOCKED or NEW
- S-165-8: with the key unset, the triage read's GraphQL query text is byte for byte what it is on the base; with it set, the query asks for reactions only on the issues the `--bot-login` authored on or after the date
- S-165-9: `shipmill pool review --json` lists every open self-found issue under `held` with number, title, creation date and days since update, and proposes `held-stale` only for one not updated for 30 days, within S-145-11's caps: with 25 such issues and no open proposal, one run adds 10 `held-stale` proposals, those of the 10 issues updated least recently, and the record never holds more than 30 open proposals
- S-165-10: `shipmill pool take` of a `held-stale` proposal closes the issue as not planned with a comment naming the proposal at `act`, adds the decided comment and the `decided` label at `notify` and `ask`, and writes nothing at `never`; after a reopen, the next run records the proposal declined (undone) and the issue still reads held
- S-165-11: on the default branch after the build, `.github/shipmill.toml` sets `self_found_held_since = 2026-12-12` and its `[agents] prompt` names neither #2683 nor a sub-issue; `triage_state.py` reads no open issue with the note `project #2683 held` or a hold on `shipmill/shipmill#2683`, every open issue #2683 held before the move reads the self-found note or is named in the build's pull request, and #2683 is closed
- S-165-12: `docs/install.md` names `[agents] self_found_held_since`, `skills/github-issue-triage/SKILL.md`'s "Review the pool" names `held-stale`, and `docs/decisions.md` holds the new `D-n` naming spec 165
- S-165-13: a pool run whose list read shows nothing changed since its newest run comment, where a self-found issue that comment listed crossed 30 days without an update since then, is not unchanged: it proposes `held-stale` for that issue; with no such crossing it prints `"unchanged": true` and writes nothing, and in both cases it makes no read beyond the record issue and the list query before deciding
- S-165-14: after a `+1` that leaves the issue's `updatedAt` as it was, the gate's first sweep tick reads the issue as it would without the rule and may hand it, a tick before it that reads no tier 6 hands nothing for it, and a tick adds no GitHub read to notice the reaction

## Out of scope

- The week's numbers #2684 promised (sessions, Claude use and issues filed from 2026-12-12 to
  2026-12-19, against #2684's published baseline): they are reported on #3244 as a comment, not
  here, since this public spec carries no usage figures beyond what #2684 already published, and
  no criterion can be checked from the code
- Holding a pull request a session opens for an issue it found in the same session: a pull
  request already open reads IN_PROGRESS and lands as any other; whether the skills should stop a
  session from fixing what it found is a prose change of its own
- Making held projects (spec 106) other than #2683 behave differently: S-106-16 stands, and the
  maintainer may still hold a project
- Sessions that forge their environment (unsetting `SHIPMILL_GATE`) to write `origin=steered`: the
  same trust spec 119's origin lines rest on
- A self-found issue in a connected product repository: the key is per repository, and none but
  this one sets it in this build

## Decisions relied on

- D-5: this spec merges before its build
- D-16: unattended sessions take only trusted authors' items; the App stays trusted, and the rule
  narrows which of its items start
- D-62: an agent's text is told by its marker; the rule's first condition reads the marker, and the
  acceptance is the maintainer's own reaction, never an App write
- D-242 (supersedes D-63): a new optional key; a config that loaded keeps loading
- D-154: no state label is written or read; the hold is a rule over native facts and markers, with
  no label on the issue
- D-156: the sweep is the change check's floor; a `+1` is read on it at the latest
- D-184: the pool review closes at notify, never asking; `held-stale` follows it
- D-186: the start predicate alone decides whether build work starts; `found` is a clause of it
- D-198: the deterministic readers read only markers and native fields; the reaction is one
- D-211: `items show` reads the item cache, which keeps `accepted_by`

## Issues

- shipmill/shipmill#3322: S-165-1, S-165-2
- shipmill/shipmill#3323: S-165-3, S-165-4, S-165-5, S-165-6, S-165-7, S-165-8, S-165-14
- shipmill/shipmill#3324: S-165-9, S-165-10, S-165-13
- shipmill/shipmill#3325: S-165-11, S-165-12

## Verification

Checked on the default branch plus #3325's build, 2026-12-25. The criteria's tests
(`specs.py coverage --spec 165`) ran: 92 passed.

- S-165-1: `tests/test_s165_filed_pair.py` test_s165_1_*, and `AgentsConfig.load` of this repo's
  own config reads 2026-12-12 with no refusal (`tests/test_s165_move_off_2683.py`); passes
- S-165-2: `tests/test_s165_filed_pair.py` test_s165_2_* run `shipmill gh issue create` on a fake
  gh with and without `SHIPMILL_GATE=1`, and refuse a hand-written `filed` pair; passes
- S-165-3: `tests/test_s165_self_found_hold.py` test_s165_3_*; and read-only on this repo,
  `shipmill state triage shipmill/shipmill --self-found-since 2026-12-12 --bot-login
  'shipmill-romamo[bot]' --role maintainer=romamo --trusted-only --json` read 132 of 221 rows with
  the self-found note, every one BLOCKED; passes
- S-165-4: `tests/test_s165_self_found_hold.py` test_s165_4_* cover each exemption and the draft
  spec that is none; this build's own issue, which builds this approved spec, read UNBLOCKED in the
  repo read above; passes
- S-165-5: `tests/test_s165_self_found_hold.py` test_s165_5_*; passes
- S-165-6: `tests/test_s165_self_found_hold.py` test_s165_6_* read `start.holds`, the walk and
  `items show`; passes
- S-165-7: `tests/test_s165_self_found_hold.py`
  test_s165_7_an_issue_the_gate_filed_stays_held_through_the_apps_writes_until_the_maintainers_plus_one,
  on a fake hub; passes. #3244's own check runs on GitHub after this merges
- S-165-8: `tests/test_s165_self_found_hold.py` test_s165_8_* compare the query text with the
  base's; passes
- S-165-9: `tests/test_pool_held.py` test_s165_9_*; passes
- S-165-10: `tests/test_pool_held.py` test_s165_10_*; passes
- S-165-11: the file half holds: `.github/shipmill.toml` sets `self_found_held_since = 2026-12-12`
  and its prompt names neither #2683 nor a sub-issue (`tests/test_s165_move_off_2683.py`). The repo
  read above, before any link is removed: of the 96 open issues #2683 held (sub-issues and
  blocked-by links), 94 read the self-found note, and the 2 that don't, #3167 (NEEDS_DECISION) and
  #3225 (IN_PROGRESS), keep a state the rule leaves as it is; both are named in #3325's pull
  request. The GitHub half (each sub-issue and blocked-by link removed, so no issue reads
  `project #2683 held` or a hold on `shipmill/shipmill#2683`, and #2683 closed) is step 4 of
  "Moving off #2683", the coordinating session's after this build merges
- S-165-12: `tests/test_s165_move_off_2683.py` test_s165_12_* read `docs/install.md`, the triage
  skill's "Review the pool" and D-236 in `docs/decisions.md`; passes
- S-165-13: `tests/test_pool_held.py` test_s165_13_*; passes
- S-165-14: `tests/test_s165_self_found_hold.py`
  test_s165_14_a_patched_read_notices_a_plus_one_that_left_updated_at_as_it_was; passes
