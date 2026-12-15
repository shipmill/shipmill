# S-135: Deprecate `[agents] wip` in favour of `[agents] questions` and the gate's start predicate

status: approved
serves: G-23

## Problem

`[agents] wip` (D-32) was the one limit on how much build work agents start, and it lived in
prose: a session ran `triage_state.py --wip N` and started no more than the room it printed,
while the gate parsed the key and read it nowhere. The gate handed rows a session then refused
(shipmill/shipmill#2312), and on 2026-12-05 a full `wip = 8` held eight ready issues for two
days on idle hands (#2336). Spec 130 moves the decision into the gate's start predicate, with a
`wip` clause for repos that keep the key; this is W-7 of the G-23 plan (shipmill/shipmill#2367),
from shipmill/shipmill#2354.

What `wip` was set for is now limited elsewhere: `[agents] questions` (spec 120) stops new build
work while the maintainer has too many answers to give, which is what a full `wip` stood for in
practice, and the maintainer decided on 2026-12-07 that the gate takes every item it can
(#2336). shipmill/shipmill already dropped the key (#2362). A second limit that counts in-progress
work keeps a second answer to "may this start?" alive in prose, in the `--wip` flags of two
skill scripts, and in a goal plan's trigger (PLAN_WAITS), which `docs/state-model.md` 4.2 asks
this spec to replace.

## Behaviour

Adds: `agents-wip`, `drop-agents-wip`

shipmill's deprecation mechanism applies unchanged (D-63, D-64, spec 047): the key keeps
loading and keeps working, `doctor` warns, `shipmill deprecations` lists the repos that rely on
it, and refusing it is a later decision of its own. No repo changes behaviour by upgrading
shipmill alone.

### The deprecation

`src/shipmill/deprecations.py`'s `CATALOGUE` gains an entry:

- id `agents-wip`, subject `[agents] wip`, `since` the release that ships this build, replacement
  `[agents] questions`, upgrade `drop-agents-wip`, doctor row `wip`
- its warning, while the config sets `[agents] wip`:
  `[agents] wip is deprecated (spec 135): the gate's start predicate still honours it until it is refused; [agents] questions limits new build work while answers wait, and without wip the gate takes every item no other clause holds; delete wip, or run `shipmill upgrade --apply drop-agents-wip``

`shipmill doctor` (`src/shipmill/doctor.py`) prints it as a WARN on a new `wip` row, through
`deprecation_checks`, never a FAIL, and prints no `wip` row for a config without the key.
`shipmill deprecations` lists each connected repo whose config sets it under `agents-wip`, as
spec 047 lists every catalogue entry; that list is the evidence the refusal waits on.

`src/shipmill/agents.py` keeps reading `wip` as today, with its range, so a malformed value is
still refused with the config's usual error; `start.py`'s `wip` clause (spec 130) keeps holding
as S-130-9 says. The comment on the field names this spec.

### An upgrade off the key

`src/shipmill/upgrades.py` gains `drop-agents-wip`: on table `[agents]`, `removes = "wip"`, with
the release that ships this build as its version. It deletes the key and nothing else, and its
proposal says what changes: the gate then takes every build row no other clause of the start
predicate holds, and `[agents] questions` is the limit to set instead when answers pile up. A
repo that declines keeps the key, `doctor` keeps warning, and `shipmill deprecations` keeps
listing it (D-63).

### `[roadmap]` stops pointing at `wip`

The `roadmap` deprecation names `[agents] wip` as its replacement and tells the reader to move
`wip` there, and the `drop-roadmap` upgrade moves the `wip` of a `[roadmap]` table into `[agents]` when
`[agents]` sets none. Both would now write or recommend a deprecated key, and the `wip` of `[roadmap]` has
been read by nothing since D-32. So:

- the `roadmap` entry's replacement becomes `[agents] questions`, and its warning says
  `[roadmap]` is read by nothing and to delete it, naming `[agents] questions` for a limit
- `drop-roadmap` drops the `[roadmap]` table and writes no `wip` into `[agents]`: no repo gains a
  limit it never had, since the moved value would turn on a limit nothing read before

### The `--wip` flags name the gate

While the key loads, the flags keep working and print what they print today; each run given
`--wip` also writes one line to stderr:

- `shipmill state triage --wip N` (`skills/github-issue-triage/scripts/triage_state.py`, whose
  logic is `src/shipmill/state/triage.py`, D-185):
  `triage_state.py: --wip is deprecated (spec 135): the gate's start predicate decides whether build work starts; read `shipmill status --item N --json`'s start, and set [agents] questions to limit new work`
- `shipmill state intake --plans --wip N` (`skills/product-intake/scripts/intake_state.py`,
  whose logic is `src/shipmill/state/intake.py`): the same line with its own name, which says a goal plan's trigger waits on the questions limit in the gate instead
- `shipmill plans --wip N` (`src/shipmill/cli.py`) passes the flag on as today, and its stderr
  carries the script's line once

Stdout, `--json` output and exit codes are unchanged, so the gate's own reads and any script that
parses them keep working.

### What holds a goal plan's trigger instead of `wip` (PLAN_WAITS)

A goal plan's `no-work` and `stalled` triggers (spec 028) waited while `[agents] wip` had no
room (`intake_state.py`'s PLAN_WAITS), so a gate with its agents busy proposed no more work. A
plan is a question to the maintainer, who accepts or declines it, so the limit that replaces
`wip` for plans is the one that counts those answers: `[agents] questions`.

- **The walk holds them.** `src/shipmill/walk.py`, once it has read the waiting tier and the
  questions limit is reached (spec 120, from the same count and the same `start.py` function
  the `questions` clause uses for build rows), hands no PLANS row's PLAN_DUE goal whose trigger
  is `no-work` or `stalled`. A PLANS row left with no other goal or state is no item: neither
  handed nor recorded as handed, as S-120-2 has it for build rows. A requested plan
  (`requested in #N`), and the row's other states (PLAN_MALFORMED, PLAN_ANSWERED,
  PLAN_ACCEPTED, PLAN_REPLACED), are handed as today: they are answers to take up or the
  maintainer's own ask, never new questions on the gate's initiative
- **It says so.** The walk's `Questions` record gains `plans`, the goals it held; the tick's
  decision line names them after the held issues (`... the questions limit holds build work on #41 #57 and plans for G-3 G-5: ...`),
  `shipmill gate --json`'s `questions` and the gate's questions.json state file carry `plans`, and
  `shipmill status` and `shipmill queue` name the held goals on their `questions` line, as the
  maintainer's
- **`intake_state.py` reads no room of its own** for a repo without `wip`: the gate's walk is
  the one place the hold is decided (G-23). PLAN_WAITS keeps its other cause, an overdue plan of
  the product (S-106-9), unchanged
- **During the deprecation** `skills/github-ship-watch/scripts/watch_state.py` keeps passing
  `[agents] wip` as `--wip` to `intake_state.py` for a repo that sets it, so that repo keeps
  reading PLAN_WAITS from room as today (D-63); the refusal removes that pass with the flag

### Skills and docs stop telling a session to read room

No file under `skills/` tells a session to run a `--wip` flag or to start no more than a room
under `[agents] wip`; spec 130 already points the build decision to the gate's start predicate
(S-130-19), and this spec removes the rest:

- `skills/github-issue-triage/SKILL.md`: the state table's `With --wip N` sentence says the flag
  is deprecated and names the gate; `skills/github-issue-triage/references/triage-rubric.md`
  says a person's item never counts toward the `wip` clause; `references/spec-gate.md` keeps no
  "WIP limit" item of its own
- `skills/product-intake/SKILL.md`: the `--plans` paragraph and the run line stop passing
  `--wip`; the PLAN_WAITS row reads "a `no-work` or `stalled` goal while a plan of the product
  is overdue, or, in a repo that still sets the deprecated `[agents] wip`, while it has no
  room"; filing says the gate starts the filed items as its start predicate allows
- `skills/product-intake/references/plan.md`: the accepted plan's comment ends
  `The gate starts them as its start predicate allows.` instead of naming `[agents] wip`
- `skills/github-ship-watch/SKILL.md`: the PLANS row says `--wip` is passed only for a repo that
  still sets the deprecated key, and the goal proposal step drops its `wip` sentence
- `skills/shipmill-setup/SKILL.md` and `docs/install.md`: the config template has no `wip` line
- `docs/release-lanes.md`: "Work in progress" says `[agents] wip` is deprecated, still honoured
  by the gate's start predicate until refused, and points to `[agents] questions` and
  `drop-agents-wip`; the `[roadmap]` paragraph names `[agents] questions`; `docs/goals.md` says a
  `no-work` plan waits while the questions limit holds
- `docs/state-model.md` 1.4's `[agents] wip` row and 4.2's table say spec 135 deprecated it

### Refusal is a later decision

This spec refuses nothing. Refusing `[agents] wip` is its own decision under D-63 and D-64, taken
no sooner than 14 days after the release that ships this build, and only once `shipmill
deprecations` over every connected host shows no repo relies on `agents-wip`. When it is taken,
as `docs/state-model.md` 4.2 says: the key is dropped with a `doctor` FAIL and a stderr line from
every command that loads the config, `start.py`'s `wip` clause goes, the `--wip` flags of
`triage_state.py`, `intake_state.py` and `shipmill plans` are removed, and PLAN_WAITS reads only
an overdue plan.

### Decision to record

The build records a new `D-n` (the next free number on its base), once the maintainer approves
this spec:

- **D-n: `[agents] wip` is deprecated; `[agents] questions` and the gate's start predicate limit new work**
- Rule: `[agents] wip` is a deprecated key (D-63): it keeps loading, the gate's start predicate
  keeps its `wip` clause, `doctor` warns naming `[agents] questions`, and the `drop-agents-wip`
  upgrade removes it. `shipmill state triage --wip` and `shipmill state intake --wip` keep their output and
  name the gate on stderr, and no skill tells a session to read room. A goal plan's `no-work` and
  `stalled` triggers are held by the gate's walk while `[agents] questions` is reached, from the
  same count as build rows, and by an overdue plan as before. `[roadmap]` names `[agents]
  questions`, and `drop-roadmap` moves no `wip`. Refusing `wip` is its own decision, under D-63
  and D-64. This departs from D-32's rule that the work-in-progress limit triage reads is
  `[agents] wip`, and from its why that the limit outlives the roadmap; D-32's roadmap and
  milestone rules stand
- Why: the limit lived in prose and the gate handed rows its sessions refused (#2312, #2336);
  spec 130 gave the gate one start predicate, and `[agents] questions` limits what a full `wip`
  stood for, the maintainer's answers, so a second limit on in-progress work only keeps a second
  answer to "may this start?" alive. The maintainer decided on 2026-12-07 that the gate takes
  every item it can
- Applies to: `src/shipmill/deprecations.py`, `src/shipmill/upgrades.py`, `src/shipmill/agents.py`,
  `src/shipmill/doctor.py`, `src/shipmill/walk.py`, `src/shipmill/start.py`, `src/shipmill/cli.py`,
  `skills/github-issue-triage/scripts/triage_state.py`,
  `skills/product-intake/scripts/intake_state.py`,
  `skills/github-ship-watch/scripts/watch_state.py`, the skills' `wip` prose,
  `docs/release-lanes.md`, `docs/goals.md`, `[agents] wip`, `[agents] questions`, `[roadmap]`,
  PLAN_WAITS
- Enforced by: tests of spec 135 (test_s135_*)

## Acceptance criteria

- S-135-1: a config that sets `[agents] wip = N` loads in every command with no new error or stderr line of the config's own, and the start predicate's `wip` clause holds as S-130-9 says
- S-135-2: `deprecations.CATALOGUE` holds `agents-wip` (subject `[agents] wip`, replacement `[agents] questions`, upgrade `drop-agents-wip`, `since` the shipping release); `doctor` prints its warning as a WARN on the `wip` row for a config that sets the key, and no `wip` row for one that doesn't
- S-135-3: `shipmill deprecations` lists a connected repo whose config sets `[agents] wip` under `agents-wip`, and leaves out one whose config doesn't
- S-135-4: the `drop-agents-wip` upgrade removes `wip` from `[agents]` and changes nothing else in the file, and its proposal names `[agents] questions` and says the gate then takes every build row no other clause holds
- S-135-5: the `roadmap` deprecation names `[agents] questions` and no longer tells the reader to move `wip`, and `drop-roadmap` drops `[roadmap]` without writing `wip` into `[agents]`, with or without an `[agents]` table
- S-135-6: `shipmill state triage --wip N` prints the same stdout and exit code as without this change and writes one stderr line naming spec 135, the gate's start predicate and `shipmill status --item N --json`; without `--wip` it writes no such line
- S-135-7: `shipmill state intake --plans --wip N` prints the same rows and exit code as without this change and writes one such stderr line, and `shipmill plans --wip N` carries it once; without `--wip`, neither writes it
- S-135-8: with `[agents] questions = N` reached, the walk hands no PLANS row whose only due goals are `no-work` or `stalled` PLAN_DUE, records no hand for it, and names those goals in its `Questions` record's `plans`, the decision line, `gate --json` and the gate's questions.json state file; a requested plan and PLAN_MALFORMED, PLAN_ANSWERED, PLAN_ACCEPTED and PLAN_REPLACED are handed as before; below the limit or without the key, PLANS rows are handed as before
- S-135-9: `shipmill status` and `shipmill queue` name the goals the questions limit holds on their `questions` line, as the maintainer's
- S-135-10: `watch_state.py` passes `--wip` to `intake_state.py` only for a repo whose config sets `[agents] wip`, which keeps reading PLAN_WAITS from room; a repo without it reads no PLAN_WAITS from room, and PLAN_WAITS from an overdue plan (S-106-9) holds unchanged
- S-135-11: no file under `skills/` tells a session to run a `--wip` flag, to start no more than a room under `[agents] wip`, or that triage takes filed items up within `[agents] wip`; the setup template and `docs/install.md`'s carry no `wip` line
- S-135-12: `docs/release-lanes.md` says `[agents] wip` is deprecated and still honoured until refused, names `[agents] questions` and `drop-agents-wip`, and its `[roadmap]` paragraph names `[agents] questions`; `docs/goals.md` says a `no-work` plan waits while the questions limit holds

## Out of scope

- Refusing `[agents] wip` and removing the `--wip` flags: its own decision under D-63 and D-64, no sooner than 14 days after the release that ships this build, on `shipmill deprecations` evidence that no connected repo relies on it
- The start predicate and its `wip` clause: spec 130 (W-5, shipmill/shipmill#2352)
- The session's outcome marker and waking a held hand: W-6, shipmill/shipmill#2353
- The `blocked` label's deprecation: spec 126
- Renaming `_MAX_WIP`, the ceiling `outcomes`, `projects` and `questions` share: an internal name, no public change
- `[agents] outcomes` and `[agents] projects`: unchanged, as is spec 101's note that a goal plan counts toward neither

## Decisions relied on

- D-5: this spec merges before its build
- D-32: departed from by the `D-n` above for `[agents] wip`; its roadmap and milestone rules stand
- D-63: a deprecated key keeps loading and `doctor` warns; refusal is its own decision, on evidence
- D-64: a refused key stops only its feature, no sooner than 14 days after its deprecation
- D-111: the gate writes nothing to GitHub to hold a plan, as spec 130 holds a build row; the questions count is spec 120's, applied through spec 130's `questions` clause

## Issues

## Verification
