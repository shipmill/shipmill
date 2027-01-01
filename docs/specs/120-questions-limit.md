# S-120: Questions limit: no new build work while too many items wait on an answer

status: built
serves: G-1

## Problem

Nothing limits how many items wait on the maintainer's answer (shipmill/shipmill#2181, from
#2137). An issue or pull request held on a `needs-decision` question is no item of the gate's
walk, so the gate walks on and starts new build work, which opens more pull requests with more
questions. On 2026-12-03 seven pull requests of shipmill/shipmill each asked a question the
same day while seven older ones waited on a question asked again, and by the next morning 15
pull requests were held on answers (#2137).

`[agents] wip` (D-32) counts the issues in progress and can't tell work that waits on a person
from the agents' own, and `[agents] outcomes` (spec 101) counts opportunities only. It hits
the maintainer of a repo whose gate opens work faster than they answer: each new pull request
competes for the attention the waiting ones still need, and work that is nearly done stays
unlanded behind work that has just started.

## Behaviour

### The key: `[agents] questions`

Adds: `[agents] questions`, `Questions`, `questions.json`

`.github/shipmill.toml` gains `[agents] questions = N`, a whole number from 1 up to the same
ceiling as `[agents] wip`: with N or more items waiting on the maintainer's answer, the gate
starts no build work. It sits beside `wip`, `outcomes`, and `projects` because all four bound
work in the delivery loop (D-4, D-32). `src/shipmill/agents.py`'s `AgentsConfig` reads it as
`questions: int | None`, None without the key, and refuses 0, a negative number, a number
above the ceiling, and a non-integer with the config's usual error naming the key. Without the
key nothing in this spec runs: every line, prompt, JSON output, and state file is as it is
today.

### What is counted

An item waits on the maintainer's answer when `skills/github-ship-watch/scripts/watch_state.py`
lists it in its NEEDS_DECISION row: an issue or a pull request labelled `needs-decision` whose
question has no reply from an OWNER, MEMBER, or COLLABORATOR, an upgrade proposal's question
included. Issues count beside pull requests because both wait on the same person for the same
kind of answer, and one rule already reads both: the walk's waiting tier (tier 4) prints the
whole row on every walk, so the count costs no read of its own. Each item counts
once, whatever number of issues wait behind it.

The limit is per repo, as `wip` is: a question sits on one item of one repo, the gate that
reads it is that repo's, and the request speaks of a gate at its limit. A product-wide count
(as `outcomes` and `projects` have, since an outcome and a project span repos) would add a
read of every listed repo to each walk.

### What the limit holds

`src/shipmill/walk.py`'s `walk` takes the limit. Once it has read the waiting tier and the
row lists N or more items, an `ISSUES` row whose triage state is NEEDS_PR or UNBLOCKED is no
item for the rest of the walk: it is neither handed nor recorded as handed, an
`expedite` outcome's row included, which takes the next free slot and never one past a limit
(spec 070). Those two states are where a session would dispatch an implementer and open a
pull request. Every other item is handed as today: incidents, the release, landing and
reviewing open pull requests, an answer to take up (DECIDED, a veto), new issues to triage,
spec and plan work, intake, and the sweep's rows. Below the limit the walk is unchanged.

A held issue's earlier hand stays as it is: an idle one (spec 061) keeps its mark, so the
issue isn't handed again unchanged once the limit frees it. One exception: an idle hand due
after `idle_days` (spec 092) would be handed, so its hand drops, as a claimed subject's does
(spec 102). The issue is handed once the limit frees it, and until then its being due is no
change, so no tick walks for it.

A session that is running is never stopped, and a pull request that is open goes on to land:
the limit holds only new starts, so the count falls as the maintainer answers and as answered
work lands. A session started by hand is not held; the limit is the gate's.

### The gate's line

`src/shipmill/gate.py` ends the decision line of a walk at the limit with what the limit holds
and how many answers free it, after `read tiers ...`, whatever the action (QUIET, LAUNCH for
other work, UNCHANGED):

```text
QUIET: nothing needs an agent; read tiers 1-7; the questions limit holds build work on #41 #57: 12 wait on your answer, the limit is 10 ([agents] questions), 3 answers free it
```

`on #41 #57` names the issues of the build rows the walk held back, and is left out when it
met none. The answers that free it are the waiting items less the limit plus one: the
smallest number that brings the count under the limit. Every number is one the gate parsed
(D-16). `shipmill gate --json` gains a `questions` object on such a tick, `limit`, `waiting`
(the items' numbers), `held` (the held issues' numbers), and `free`; a tick below the limit,
or without the key, has no such key. The tick record the gate keeps (spec 048) is unchanged.

### Between walks

A tick that finds no change walks nothing, so it can't count. The gate keeps the limit the
last walk found reached in `questions.json` in its state directory, with the same four keys:
a walk that read the waiting tier writes it at the limit and removes it below, a walk that
stopped before the waiting tier removes it too, and a dry run writes nothing. A walk stops
before the waiting tier for an item of tiers 1 to 3, such as a pull request whose question
was just answered: it counted nothing, so the stored count may no longer hold, and the ticks
after it say nothing of the limit until a walk counts again. A tick with no change since the
cursor repeats the stored line after
`no change since <time>` while the config still sets the same limit, and so does a tick whose
pre-check found nothing moved (spec 103), after `pre-check unchanged`; an answer is a change,
so the next walk counts again. A stored limit the config no longer sets is removed and not
repeated by a tick that reads the config; the pre-check's tick reads none and repeats the line
as stored, and a config change moves the default branch, which the pre-check sees. A
`questions.json` that doesn't read as written fails the tick naming the file, as the gate's
other state files do.

### The session's prompt

A walk at the limit still starts sessions for other work, and a triage pass may reach an
implement verdict in the same session. The prompt of a session the gate starts at the limit
carries one more line after the `Autonomy:` line, built from the digits the gate parsed:

```text
Questions limit: 12 items wait on the maintainer's answer, at the limit of 10 ([agents] questions). Start no new build work in this session: dispatch no implementer and open no pull request for an issue that reads NEEDS_PR or UNBLOCKED, or that this session's triage gives an implement verdict; triage, take up answers, review, and land as usual.
```

The walk is what enforces the limit (D-235): an issue the session leaves at NEEDS_PR is held
by the next walk. The line keeps the session that triaged it from building it at once. A
session started for an item of a tier before the waiting tier carries no line, since its walk
never read the count and its item is no build work.

### `status` and `queue`

With the key set, `shipmill status` (`src/shipmill/status.py`) prints a `questions` line after
its `needs decision` lines, and `shipmill queue` (`src/shipmill/queue.py`) a `questions:` line
under its header, with the same text: the count against the limit, and at the limit what
frees the gate.

```text
  questions      12 wait on your answer, the limit is 10: the gate starts no build work until 3 are answered
  questions      4 wait on your answer, the limit is 10
```

`shipmill queue --json` gains `questions`, an object of `limit`, `waiting` (a count), and
`free` (0 below the limit). Both count the numbers of the NEEDS_DECISION row of the read they
already make, so they agree with the gate's walk when both read with the same trust: a
headless gate reads with `--trusted-only` (D-16), and `status` and `queue`, which read without
it, may count an untrusted author's item the gate doesn't. Without the key neither prints the
line nor the key.

### Docs and skills

`docs/release-lanes.md` describes the key beside `wip` and `outcomes`, `docs/flow.md` lists it
among the safeguards, `skills/shipmill-setup/SKILL.md` names it among the `[agents]` keys,
`skills/github-issue-triage/SKILL.md` and its `references/spec-gate.md` tell a session whose
prompt carries the `Questions limit:` line to dispatch no implementer, and
`skills/github-ship-watch/SKILL.md` names the `questions` line beside the NEEDS_DECISION row.

## Acceptance criteria

- S-120-1: a config with `[agents] questions` set to 0, a negative number, a number above `[agents] wip`'s ceiling, or a non-integer is refused naming the key, and one setting it to 3 loads with `AgentsConfig.questions == 3`; without the key it is None
- S-120-2: with `[agents] questions = N` and N or more items in the NEEDS_DECISION row, the walk hands no `ISSUES` row whose state is NEEDS_PR or UNBLOCKED, an `expedite` one included, and records no hand for it; with fewer than N it hands them as before
- S-120-3: at the limit the walk still hands a pull request to land, an answer to take up (DECIDED), and new issues to triage
- S-120-4: the decision line of a walk at the limit, QUIET, LAUNCH, or UNCHANGED, ends with `the questions limit holds build work[ on #a #b]: <K> wait(s) on your answer, the limit is <N> ([agents] questions), <F> answer(s) free(s) it`, where F is K - N + 1 and the issues are the held build rows'
- S-120-5: without `[agents] questions` the tick's decision, its line, its prompt, `gate --json`, `status`, and `queue` are as before for the same rows, and no `questions.json` is written
- S-120-6: `shipmill gate --json` carries `questions` with `limit`, `waiting`, `held`, and `free` on a tick at the limit and has no such key below it
- S-120-7: a walk at the limit writes `questions.json`; a tick with no change, and one whose pre-check is unchanged, repeat its line; a walk below the limit removes it; a limit the config no longer sets is removed and not repeated; a dry run writes nothing; a malformed file fails the tick naming it
- S-120-8: the prompt of a session started at the limit, interactive or headless, carries the `Questions limit:` line after the `Autonomy:` line, and a prompt below the limit or without the key doesn't
- S-120-9: with the key, `shipmill status` prints a `questions` line with the count against the limit, saying at the limit that the gate starts no build work until F are answered
  - Amended by #3967: `status` has a notice of `machinery` once the limit is reached, and says nothing below it
- S-120-10: dropped in #2851, see D-190: with the key, `shipmill queue` prints the same text on a `questions:` line and `--json` carries `questions` with `limit`, `waiting`, and `free`
- S-120-11: `docs/release-lanes.md`, `docs/flow.md`, and the setup, triage, and ship-watch skills name `[agents] questions`, and the triage skill tells a session whose prompt carries the `Questions limit:` line to dispatch no implementer

## Out of scope

- A product-wide limit: the count is the repo's; a founder with several repos sets the key in each
- Stopping work in flight: a running session and an open pull request go on, and the limit never closes or parks anything
- Sessions started by hand: `triage_state.py --wip` stays the only limit a hand-started pass reads; counting questions there is a change to that script's read
- Spec, split, and plan work (SPEC_UNSPLIT, a spec pull request, PLAN_DUE): they are triage's and intake's own outputs, not builds, and the request keeps triage going
- Fewer questions per pull request, and work started in the files a waiting pull request changes: #2135 and #2138
- Which files a build may change and the `scope` zone: #2183
- Counting `role:maintainer` items or open opportunities: `[agents] outcomes` and the queue (spec 069) cover them
- Setting the key in any repo's config: turning the limit on is each maintainer's call

## Decisions relied on

- D-4
- D-16
- D-32
- D-235

## Issues

- shipmill/shipmill#2181: S-120-1, S-120-2, S-120-3, S-120-4, S-120-5, S-120-6, S-120-7, S-120-8, S-120-9, S-120-10, S-120-11

## Verification

Checked on the pull request's head over main at 854478a4, by reading the code and running
`tests/test_questions_limit.py` and `tests/test_config.py`; `specs.py coverage --spec 120`
exits 0.

- S-120-1: `test_s120_1_*` (tests/test_config.py) loads 1, 3, and 100, reads None without the key, and reads each refusal's words, holds
- S-120-2: `test_s120_2_*` walks a waiting tier of two items over NEEDS_PR, UNBLOCKED, and an expedite NEEDS_PR row at limits 1, 2, and 3, and launches the held row once the questions are answered; a held issue's idle hand keeps its mark, and one due after `idle_days` drops, so the next tick reads no tier, holds
- S-120-3: `test_s120_3_*` launches for PRS_OPEN, DECIDED, and NEW at the limit with a NEEDS_PR row beside each, holds
- S-120-4: `test_s120_4_*` reads the whole line of a QUIET, a LAUNCH, and an UNCHANGED tick, and the counts of 1 and of 4 waiting, holds
- S-120-5: `test_s120_5_*` reads the tick, its line, its prompt, its JSON, `status`, and `queue` without the key, holds
- S-120-6: `test_s120_6_*` reads `tick_record`'s `questions` at the limit and its absence below, holds
- S-120-7: `test_s120_7_*` reads `questions.json` after a walk, the repeated line on a no-change tick and on an unchanged pre-check, its removal below the limit, after a walk that stopped before the waiting tier, and on a changed or removed key, a dry run, and a malformed file, holds
- S-120-8: `test_s120_8_*` reads the launched prompt in both modes and `prompt()`'s last lines, holds
- S-120-9: `test_s120_9_*` reads the `status` line at, below, and with nothing waiting, holds
- S-120-10: `test_s120_10_*` reads `queue`'s second line and its JSON, holds
- S-120-11: `test_s120_11_*` reads the five files for the key and the triage skill for the line's rule, holds
