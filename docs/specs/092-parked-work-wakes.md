# S-092: Work the gate parks moves again by itself or reaches the maintainer as one question

status: built
serves: G-1, G-4

## Problem

"Work the gate parks waits until someone reads a report: idle and parked items never wake by
themselves" (shipmill/shipmill#1613, an accepted opportunity). By spec 061 (D-87), a subject
whose last session wrote nothing on it waits until it changes, with no ceiling, and the
GATE_IDLE row only reports it; an issue parked as triaged with nothing pending (TRIAGED) waits
the same way. Nothing in the loop wakes either one, so the gate's outcome depends on the
maintainer reading a report. In one connected repo on 2026-11-25, five open items sat in "needs
attention":

- A pull request labelled `rollout:high`, held for six days by a hold on an upstream report:
  one idle session, then nothing. Spec 061 names this case: a pull request held only by a hold
  comment waits as an idle subject until it changes
- Three issues, one of them a goal plan, wait on that pull request, so one idle pull request
  holds a whole goal
- The real hold is in a component repo, where the fix waits on the maintainer's merge. When it
  lands, nothing writes on the held pull request, so the chain does not wake by itself
- A sev2 incident whose alert recovered 12 days ago, parked as triaged with nothing pending,
  stays open

Spec 089 (S-089-12) wakes an idle subject whose newest waits-on marker by the bot names an item
updated since the hand, but only on a walk that reaches its tier, and the change check that
decides whether a tick walks reads only the gate's own repo: a close in another repo wakes
nothing until some other change or the next sweep makes a walk reach it. A subject with no
marker, and a TRIAGED issue, have no wake at all.

Since #1647, a pull request whose body's `Depends on` line names an item still open is parked
(`watch_state.py`'s PRS_PARKED row, `WAITS_ON`) and never handed, so it never becomes an idle
hand with `waits`, and the wake above never sees it. When the item it names is in another repo,
its close changes nothing the change check reads, and the pull request wakes only when a walk
reaches tier 3 for another reason, at the latest on the sweep (every `sweep_hours`, default 6).
This is the Problem's own case, a held pull request whose real hold is in a component repo. The
maintainer chose on #1613 (2026-12-01) that the change check read those items too (#2244).

## Behaviour

This amends spec 046 (the change check), spec 061 (idle subjects and GATE_IDLE), spec 088
(`shipmill status --item`) and spec 089 (the waits-on marker) in `src/shipmill/walk.py`,
`src/shipmill/gate.py`, `src/shipmill/agents.py`, `src/shipmill/item_status.py`,
`skills/github-ship-watch/scripts/watch_state.py` and
`skills/github-issue-triage/scripts/triage_state.py`. Spec 061's saving stays: a subject wakes on
a real change of what it waits on, never on time alone, save once per idle stretch when it names
nothing to wait on; and the gate itself writes nothing on GitHub to wake anything, so no wake can
show in its own change check.

### Two `[agents]` keys

`src/shipmill/agents.py` reads two new integer keys in `[agents]` of `.github/shipmill.toml`,
each from 0 to 90, one value per repo:

- `idle_days`, default 3: how long an idle subject that names nothing to wait on waits before it
  is handed once more to say what it waits on. 0 never hands it on time
- `parked_days`, default 7: how long a TRIAGED issue with nothing new on it waits before it goes
  back to triage. 0 never returns it

A value outside 0 to 90, or not an integer, fails to load naming the key, as `retry_hours` does.
A config without the keys loads with the defaults (D-63).

### An idle subject records what it waits on

A pull request whose mergeable state is `CONFLICTING` is never an idle subject (D-168): its hand
holds it for `retry_hours` and it is then handed again, whatever happened on it.

When a walk marks a hand idle (S-061-4, S-061-5) and the subject's newest waits-on marker by the
bot (spec 089) names an item, the hand records it in `handed.json` as `"waits":
"<owner/repo>#<N>"`, beside `idle`. The marker is the subject's fact on GitHub; `waits` is a cache
of it, as `handed.json` is of the gate's launches (D-87): deleted, the next walk past
`retry_hours` reads the marker again. A hand without `idle` never carries `waits`, and a
`handed.json` whose `waits` isn't `<owner/repo>#<N>` is malformed, exit 2 naming its path, as
any malformed hand is.

### The change check reads what idle subjects wait on

The change check (S-046-2, `tick_walk` in `src/shipmill/gate.py`) reads the `updatedAt` and
`closed` of every item an idle hand's `waits` names, in one GraphQL query per 100 items by URL
(`resource(url: ...)`, as `waited_query` reads them today), only when at least one idle hand
names one; a tick with none runs no such query. An item updated after its hand's `at` is a
change: the hand's idle mark and `waits` come off, so the walk reads the subject past
`retry_hours`, re-reads its marker, and hands it again by S-089-12. An item GitHub answers null
for (gone, or a repo the token can't read) is no change, as in `waited_items`. The cursor and
signature are unchanged, so this read wakes a subject only once per change of the item it waits
on.

So the held pull request of the Problem wakes on the first tick after its upstream report in the
component repo closes, without anyone writing on the pull request, and the issues that depend on
it move once it merges, as spec 017's UNBLOCKED reads them.

### The change check reads what parked pull requests wait on

The change check already reads each open pull request's body (spec 041, `src/shipmill/walk.py`).
From the body of each open non-draft pull request that is not from a fork, it takes the items its
`Depends on` lines name, read as spec 041's strict shape reads them (`Depends on owner/repo#N,
...`), in any repo, the gate's own included: its own query reads only open issues, so a hold of
its own repo closed by hand is no change it sees today. It leaves out an item that is itself an
open pull request the same query lists, whose state the signature already carries. A line outside
the strict shape names nothing here, and a fork's pull request names nothing, since its body is an
outsider's text (D-16). It reads the items' `updatedAt` and `closed` in the same GraphQL queries
per 100 items as the items idle hands' `waits` name (`waited_query`), one set of items for both,
so a run with both adds no query when they are 100 or fewer together, and a run with neither runs
none.

Such an item updated after the cursor's `at` is a change (S-046-2), as an item of the gate's own
repo updated since the cursor is, so the walk runs and reads tier 3 as it reads it on any change;
an item GitHub answers null for (gone, or a repo the token can't read) is no change, as in
`waited_items`. The walk moves the cursor, so one update of the item wakes the pull request once.
The gate records no hand for it: the pull request's body is the fact, read again on every change
check.

The read rides the change check, which runs as D-118 and D-156 say: when the pre-check moved, or
a gate-side change is due, the sweep among them (amended in #2483). A close in another repo moves
no pre-check of the gate's repo, so a change check that finds an open pull request's `Depends on`
line or an idle hand's `waits` naming another repo's item records it (`outside` in
`precheck.json`, spec 103), and while it is recorded the change check also runs 60 minutes after
the last one. So a parked pull request whose cross-repo hold closes leaves PRS_PARKED on the
first change check after the close, within 60 minutes, not on the next sweep (every
`sweep_hours`, default 6), and is handed from PRS_OPEN as any pull request is; an idle hand whose
other repo's item changes is handed again as soon. The pre-check itself reads nothing more.

### The change check reads what parked issues wait on

Amended by #2457. An open issue parked on another issue of its repo (a `Depends on` line, the
native blocked-by relation, a hold comment) has the same gap: closing that issue doesn't touch
the parked issue's `updatedAt`, and the change check lists only open issues, so the tick read
QUIET until the sweep. Tier 6's patched read (spec 103) already reads a dependent again when an
item its kept reading links changed; what was missing is a walk to run it.

The change check's one query also lists the repo's issues closed, or touched while closed, since
the cursor (`issues(states: CLOSED, filterBy: {since})`, its number alone, a page of
`CHANGE_PAGE`), so it adds no request but a page past that many. When it lists one, the gate
reads the links of the open issues' kept tier 6 readings in `snapshot.json` (spec 103, Part 3,
`triage_state.py`'s `links`), and a listed issue one of them links is a change: the walk runs,
reads tier 6, whatever spec 123's list read names due, and its patched read reads the parked
issue again, UNBLOCKED once its holds closed.
A listed issue no reading links is no change, and a `snapshot.json` that is missing, holds no
tier 6 readings, or holds one of another shape links nothing, as a cache of the forge (N-2). A
closed pull request needs no clause: it leaves the open pull requests the signature carries.

### An idle subject that names nothing to wait on is handed once to say what it waits on

An idle hand is **due** when `idle_days` is not 0, it has no `waits` naming an open item (no
`waits`, or one whose item the change check or the walk read as closed), it has no `wake`, and
its `at` is `idle_days` or more ago. A due hand is a change on the gate's side (S-046-2), once:
the walk that meets it treats its subject as not taken, cuts the item to it as spec 061 cuts one,
and records the new hand with `"wake": "idle"`. A hand with `wake` is never due, so a subject is
handed on time at most once per idle stretch; a change on the subject (or on what it waits on)
replaces the hand with one without `wake`, which starts a new stretch.

The prompt (`src/shipmill/domain/gate/prompt.py`, `prompt`) names a due subject as spec 061 names a cut one,
followed by `, idle <n> d`, and adds one line under the list: `#<N> waited <n> d with nothing
changed since a session wrote nothing on it: act on it if you can; else post its hold with the
waits-on marker naming the open item it waits on, or ask the maintainer one needs-decision
question naming the one step that clears it.` The numbers are digits the gate parsed (D-16).

The session's write is an ordinary session write: it moves the subject's `updatedAt`, so the
subject is not idle. A needs-decision question makes it an item that waits on a reply, which is
never an item (S-005-9), and the maintainer queue lists it (spec 069). A waits-on marker naming an
open item makes the next idle mark record `waits`, and the subject wakes when that item changes.
A due session that writes nothing leaves a hand with `wake` that turns idle and is never due
again until the subject changes.

`skills/github-issue-triage/references/needs-decision.md` and `skills/github-pr-triage/SKILL.md`
say what such a session does: act when it can; else the hold with the marker when the subject
waits on another item; else one needs-decision question whose recommended option is the one step
that clears it.

### A TRIAGED issue goes back to triage after `parked_days`

`triage_state.py` takes `--parked-days N` (default 0, none) and reads a TRIAGED issue as
**PARKED_DUE** when N is not 0 and the issue's `updatedAt` is N days or more ago, its note
`triaged <YYYY-MM-DD>, nothing since (<age>): plan, postpone, or close`, the date that of its
newest triage comment. A goal plan (labelled `goal-plan`), an opportunity (labelled
`opportunity`), and a user's request triage handed to product intake (its newest trusted triage
comment's verdict `opportunity`) wait on the maintainer's answer and keep reading TRIAGED; the
request waits on the accept or decline of the opportunity intake groups it into. PARKED_DUE is an action
state of tier 6 (`agent: true`), handed by its subjects as any tier 6 state is; `watch_state.py`
passes `[agents] parked_days` from the config it reads.

The session decides again by the rubric (`skills/github-issue-triage/references/triage-rubric.md`,
the PARKED_DUE row): plan it, postpone it with a `Revisit on:` line, or close it with its
evidence, such as an incident whose alert recovered, closed naming the recovery. Its triage
comment moves `updatedAt`, so the issue waits another `parked_days` at most before it returns.

### What reports say

- `watch_state.py`'s GATE_IDLE row keeps spec 061's detail, save its end: `waits on
  <owner/repo>#<N>` in place of `waits for a change` for a hand with `waits`; for a hand that will
  be due, `waits for a change, or is handed again <YYYY-MM-DD HH:MM> UTC to name what it waits
  on`; and for a hand with `wake`, `session <id>, handed it after <n> d idle, wrote nothing on it;
  waits for a change`. With `idle_days = 0` and no `waits`, the row reads as spec 061 words it
- `shipmill status --item N` (`src/shipmill/item_status.py`) says for an idle subject what it
  waits on (`<owner/repo>#<N>` changing, or a change on it) and, when one is coming, when the gate
  hands it again; for a TRIAGED issue, `it goes back to triage on <YYYY-MM-DD>` when `parked_days`
  is not 0, else as today

### Docs

- `skills/shipmill-setup/SKILL.md` and `docs/install.md`: the two keys, their defaults, and 0
- `skills/github-ship-watch/SKILL.md` and `watch_state.py`'s help text: GATE_IDLE's three endings
- `skills/github-issue-triage/SKILL.md`, `references/triage-rubric.md`, and `triage_state.py`'s
  help text: PARKED_DUE and what a session does with it
- `skills/github-issue-triage/references/needs-decision.md` and `skills/github-pr-triage/SKILL.md`:
  what a session handed a due idle subject does
- Spec 061, under its GATE_IDLE section, and spec 089, under S-089-12: a line saying spec 092
  reads the waited item in the change check and hands an idle subject that names nothing once
  after `idle_days`

## Acceptance criteria

- S-092-1: `[agents] idle_days` and `parked_days` load as integers from 0 to 90, default 3 and 7 without the key; a value outside that range or not an integer fails to load naming the key
- S-092-2: A walk that marks a hand idle whose subject's newest waits-on marker by the bot names `o/r#5` records `"waits": "o/r#5"` on that hand; a hand without `idle` never carries `waits`, and a `waits` not of the form `<owner/repo>#<N>` makes `handed.json` fail to load naming its path
- S-092-3: A tick with an idle hand whose `waits` names an item updated after the hand's `at`, and nothing else new, walks, takes the idle mark and `waits` off that hand, and hands its subject again; with the item not updated since the hand, the tick reads QUIET
- S-092-4: The change check reads the items idle hands' `waits` name in one GraphQL query per 100 of them, and runs no such query when no idle hand has `waits`; an item GitHub answers null for is no change
- S-092-5: With `idle_days = 3`, an idle hand with no `waits`, no `wake`, and an `at` 3 days ago is a change, the walk hands its subject cut as spec 061 cuts it, and the new hand records `"wake": "idle"`; at 2 days it is no change and stays idle
- S-092-6: An idle hand whose `waits` names an open item is never due, whatever its age; one whose `waits` names a closed item is due as one without `waits`
- S-092-7: A hand with `wake` that turns idle is never due again, and the next tick with nothing else new reads QUIET; a change on its subject replaces it with a hand without `wake`
- S-092-8: With `idle_days = 0`, no idle hand is ever due, and the gate hands idle subjects exactly as spec 061 and spec 089 say
- S-092-9: The prompt of a launch for a due subject names it with `, idle <n> d` and carries the line `#<N> waited <n> d with nothing changed since a session wrote nothing on it: ...` naming only digits the gate parsed
- S-092-10: The gate makes no write to GitHub to wake a subject or to return a TRIAGED issue: a tick that hands a due subject or a PARKED_DUE issue writes only through the session it starts
- S-092-11: `triage_state.py --parked-days 7` reads a TRIAGED issue whose `updatedAt` is 7 days or more ago as PARKED_DUE with the note `triaged <YYYY-MM-DD>, nothing since (<age>): plan, postpone, or close`, and one updated 6 days ago as TRIAGED; without the flag, or with 0, every such issue reads TRIAGED as before
- S-092-12: Under `--parked-days 7`, an issue labelled `goal-plan` or `opportunity`, or a request handed to product intake (its newest trusted triage comment's verdict `opportunity`), that reads TRIAGED keeps reading TRIAGED whatever its age
- S-092-13: PARKED_DUE is a tier 6 row with `agent` true, and `watch_state.py --json --tier 6` passes `[agents] parked_days` to the triage read
- S-092-14: `watch_state.py`'s GATE_IDLE row ends `waits on <owner/repo>#<N>` for a hand with `waits`, `waits for a change, or is handed again <YYYY-MM-DD HH:MM> UTC to name what it waits on` for a hand that will be due, and `session <id>, handed it after <n> d idle, wrote nothing on it; waits for a change` for a hand with `wake`; with `idle_days = 0` and no `waits` it reads exactly as S-061-20 says
- S-092-15: dropped in #3048, see D-205: `shipmill status --item N` names the item an idle subject waits on, or when the gate hands it again, and for a TRIAGED issue under a non-zero `parked_days` the date it goes back to triage
- S-092-16: The files the Docs list names say what it says
- S-092-17: The change check reads the items that open non-draft pull requests' `Depends on` lines name, in any repo, in the same GraphQL queries per 100 items as idle hands' `waits`, one query for both when the two together are 100 or fewer; it runs no such query when no idle hand has `waits` and no such pull request names an item; a fork's pull request, a line outside spec 041's strict shape, and an open pull request the change check's own query lists add no item to it. Narrowed by S-160-23 (#2960): the items open non-draft pull requests depend on, by a reading's `depends=` or a `waits-on` pair, not their `Depends on` lines, so a line's shape adds or leaves out nothing
- S-092-18: A change check where such an item (in another repo, or an issue of the gate's own repo closed by hand) was updated after the cursor's `at`, and nothing else new, walks and reads tier 3, and a pull request whose only open hold was that item, now closed, is in PRS_OPEN; with the item not updated since the cursor, or answered null, the tick reads QUIET
- S-092-19: The change check's one query lists the repo's issues closed, or touched while closed, since the cursor, and none without a cursor; a change check that lists one that an open issue's kept tier 6 reading in `snapshot.json` links, and nothing else new, walks and reads tier 6, with `[agents] state_labels` too
- S-092-20: A change check that lists only closed issues no kept reading links, or runs with a `snapshot.json` missing, without tier 6 readings, or holding one of another shape, reads QUIET

## Out of scope

- A ceiling on a subject that waits on an open item: it waits on that item, which moves by its
  own repo's work, and spec 086's chain impact shows what it holds back
- A cross-repo `Depends on` line of an issue: triage reads it on any walk that reaches tier 6,
  and at least once per sweep, as today; tier 6's links name only the repo's own items, so a
  hold in another repo closing doesn't wake a parked issue either (#2457)
- A parked pull request's hold comment without a `Depends on` line: since #1645 a hold is
  recorded only as a link, and a pull request's link is its `Depends on` line
- Ages per tier: only tiers 3, 4, and 6 have subjects, and one value per repo is what the issue's
  case needs (Decisions for you)
- The pin bump a woken chain may need after its upstream fix lands: the session handed the woken
  subject does it as any other work
- Closing an incident from its alert's recovery by itself: the PARKED_DUE session decides, with
  the recovery as its evidence

## Decisions relied on

- D-4: the two keys live in `.github/shipmill.toml`
- D-16: a due subject's prompt names only digits the gate parsed, and a fork's pull request
  names no item for the change check to read
- D-58: the change check, which this spec gives one more read under D-111
- D-249 (supersedes D-63): a config without the new keys keeps loading
- D-87: idle subjects; D-111 refines it with the read of what they wait on and the one hand
  after `idle_days`
- D-100: the waits-on marker this spec records and reads in the change check
- D-111: added with this spec (Decisions for you)
- D-118: the pre-check and when the change check runs, unchanged here
- D-135: the change check's read of parked pull requests' `Depends on` targets, refining
  D-111, decided on #1613
- D-168: a pull request whose mergeable state is `CONFLICTING` is never read idle, so this
  spec's idle rules don't apply to it: it is handed again once `retry_hours` pass after its
  hand, refining D-87 and D-111, decided on #2590

## Issues

- shipmill/shipmill#1656: S-092-1, S-092-2, S-092-3, S-092-4, S-092-6
- shipmill/shipmill#1657: S-092-5, S-092-7, S-092-8, S-092-9, S-092-10
- shipmill/shipmill#1658: S-092-11, S-092-12, S-092-13
- shipmill/shipmill#1659: S-092-14, S-092-15, S-092-16
- shipmill/shipmill#2244: S-092-17, S-092-18
- shipmill/shipmill#2457: S-092-19, S-092-20

## Verification

Checked against the default branch with the build's pull requests (#1656, #1657, #1658, and
this one for #1659) merged, besides the tests `specs.py coverage --spec 092` lists, each test
file run on this branch and passing.

- S-092-1: the defaults 3 and 7 without the keys, 0 to 90 read, and 91, -1, and a string refused naming the key, in `tests/test_parked_wakes.py`
- S-092-2: a walk marking a hand idle records the marker's `o/r#5` as `waits`, none without a marker or on a hand not idle, and a malformed `waits` refused by shipmill and by watch_state.py naming the path, in `tests/test_parked_wakes.py`
- S-092-3: a tick whose waited item was updated after the hand walks, takes the mark and `waits` off, and hands the subject again; one not updated reads QUIET, in `tests/test_parked_wakes.py`
- S-092-4: one query per 100 waited items, none without an idle hand with `waits`, and a null answer no change, in `tests/test_parked_wakes.py`
- S-092-5: an idle hand 3 days old handed cut to its subject with `"wake": "idle"`, one 2 days old QUIET and idle, `idle_days` setting the age, and a `waits` naming a closed item due, in `tests/test_idle_wake.py`
- S-092-6: a `waits` naming an open item never due at any age, one naming a closed item due, in `tests/test_parked_wakes.py`
- S-092-7: a hand with `wake` that turns idle never due again, the next tick QUIET, and a change on the subject replacing it with a hand without `wake`, in `tests/test_idle_wake.py`
- S-092-8: under `idle_days = 0` no idle hand due and an old hand marked idle as spec 061 says, in `tests/test_idle_wake.py`
- S-092-9: the prompt's `, idle <n> d` and its line, its numbers the gate's own, in `tests/test_idle_wake.py`
- S-092-10: a tick handing a due subject and a PARKED_DUE issue makes no GitHub write of its own, in `tests/test_idle_wake.py`
- S-092-11: `--parked-days 7` reading 7 and 18 days PARKED_DUE with its note, 6 days and a second short TRIAGED, and no flag or 0 TRIAGED, in `tests/test_parked_due.py`
- S-092-12: `goal-plan`, `opportunity`, and a request a trusted triage comment handed to intake kept TRIAGED at any age, an outsider's verdict sparing nothing, in `tests/test_parked_due.py`
- S-092-13: PARKED_DUE a tier 6 action with `agent` true, and `--tier 6` passing `[agents] parked_days`, the default 7, and 0 passing none, in `tests/test_parked_due.py`
- S-092-14: the gate's own `Handed.save` of four idle hands read by `idle_rows` under `idle_days = 3` gives the three endings (`waits on o/lib#12`; `handed again 2026-11-13 09:30 UTC`, 3 days after the hand, in UTC from a hand at another offset too; `handed it after 3 d idle`), and under `idle_days = 0` S-061-20's exact detail; S-061-20's own tests pass unchanged; in `tests/test_parked_reports.py`
- S-092-15: dropped in #3048, see D-205: `status --item` on an idle subject due again names `the gate hands it again <YYYY-MM-DD HH:MM> UTC`, and on a TRIAGED issue, with the default `parked_days` read from `[agents]` and passed to triage_state.py, `it goes back to triage on <YYYY-MM-DD>`, the day triage_state.py prints from the issue's `updatedAt`; the item an idle subject waits on is named by #1992 (#1981), which reads the row's `waits on <owner/repo>#<N>` end this spec's watch row gives; in `tests/test_parked_reports.py`
- S-092-16: the setup skill and `docs/install.md` name both keys, their defaults, and 0; the watch skill and `watch_state.py`'s help the three endings; triage's skill, rubric, and `triage_state.py`'s help PARKED_DUE; `needs-decision.md` and the pr-triage skill what a session handed a due subject does; specs 061 and 089 the amendment line, in `tests/test_parked_reports.py`
- S-092-17: the items open non-draft pull requests' strict `Depends on` lines name, in another repo and the gate's own, each once, with a draft's, a fork's, a malformed or fenced line's, an open pull request the change check lists, and a name no repo can have or a #0 left out; one `waited_items` read for an idle hand's `waits` and a pull request's item together, none with neither, and the gate's read of 100 items in one GraphQL query and of 101 in two, in `tests/test_gate_parked_holds.py` (#2244)
- S-092-18: an item in another repo, and an issue of the gate's own repo, closed after the cursor walks, reads tier 3, and hands the pull request PRS_OPEN; one not updated since the cursor, or answered null, reads QUIET; and watch_state.py's tier 3 reading the pull request PRS_PARKED while its only hold is open and PRS_OPEN once it closed, in `tests/test_gate_parked_holds.py` (#2244)
- S-092-19: the change check's query carrying the closed issues since `$since` and listing them, none without a cursor, in `tests/test_gate_walk.py`; an issue closed after the cursor that a kept BLOCKED reading links walks, reads tier 6, and hands the issue UNBLOCKED, and under `state_labels` reads tier 6 though the list read names no item due, in `tests/test_gate_parked_holds.py` (#2457)
- S-092-20: a closed issue no reading links, none listed, a snapshot without readings or with a malformed one, and no snapshot each read QUIET, in `tests/test_gate_parked_holds.py` (#2457)
