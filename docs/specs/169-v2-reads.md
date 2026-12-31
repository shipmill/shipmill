# S-169: v2 phase 4.1, the reads: every read command on the core, in slices that run in parallel

status: built
serves: G-23, G-15

## Problem

shipmill/shipmill#3341, part of #2646. Phase 4.0 (spec 166) built v2's core and moved no command:
`commands.MOVED` is empty, so the core serves nobody yet. Phase 4.1 of `docs/v2-architecture.md`
moves the reads. That page gives a list of commands and an order, and it leaves open what a build
needs before it starts: which pieces every move shares, which moves touch the same file and so
can't run at once, what each move must carry over from the old tests and fixes, and how big it is.
Its list is also partly out of date, since D-205 removed `status --item`, `queue` and
`status --summary` after it was written.

Read on `main` at `dc5927af9`: the commands below rest on about 44,000 lines of old modules, against
the page's estimate of 6,000 to 9,000 lines of v2 code for this phase. One session at a time, as on
the core, would make the phase slow; many at once with no agreed slices would collide in
`state/triage.py`, `state/watch.py` and `views.py`.

## Behaviour

Each command named here moves to `src/shipmill/commands/`, keeps its words, flags, exit codes and
the facts it prints, and its old code is deleted in the pull request that moves it. No feature,
command, flag or config key is added beyond what a merged spec already asks for (`shipmill budget
spend`, spec 155) and `--json` and `--text`, which section 2 of the page gives every v2 command.
What changes for a reader is the output's shape: one JSON object with `ok` and `command` where a
command printed a bare list or text of its own (D-201), and each skill line or program that reads
it changes in the same pull request.

Adds: `src/shipmill/commands/entry.py`, `commands/entry.py`, `src/shipmill/views/`, `views/`, `views/base.py`, `domain/closing.py`, `domain/plan_section.py`, `domain/goal_plan.py`, `domain/item_rules.py`, `domain/gate_records.py`, `policy/direction.py`, `src/shipmill/domain/closing.py`, `src/shipmill/domain/plan_section.py`, `src/shipmill/domain/goal_plan.py`, `src/shipmill/domain/item_rules.py`, `src/shipmill/domain/gate_records.py`, `src/shipmill/policy/direction.py`, `docs/v2-cases/`, `tests/test_v2_cases.py`, `View.exits`, `View.bare`, `View.stream`, `View.rows`, `ops.Failure`, `RuleReads`, `shipmill.commands.entry:run`, `_shipmill_guard.command`, `shipmill budget spend`, `budget spend`, `commands/state_triage.py`, `commands/state_watch.py`, `commands/budget_spend.py`, `views/state_triage.py`, D-224

### 1. What moves, and what waits

| Command | Old code, deleted by its move |
|---|---|
| `budget spend` | none: spec 155's S-155-13 and S-155-15, unbuilt |
| `items show` | `items_show.py`, `item_graph.py`, its blocks in `cli.py` |
| `state triage`, `state upstream`, `script shipped` | `state/triage.py`, `state/upstream.py`, `scripts/shipped.py` |
| `state watch` | `state/watch.py` |
| `state intake`, `script plans`, `product plans` | `state/intake.py`, `scripts/plans.py` |
| `product show`, `product ids`, `decide levels`, `autonomy`, `window`, `roles`, `usage` | their blocks in `cli.py`, `roles.py` |
| `status`, `script fleet`, `factory` | `status.py`, `triage_line.py`, `scripts/fleet.py`, `factory.py` |
| `history`, `states` | `history.py`, `history_chart.py`, `state_counts.py` |
| `script metrics`, `script trends`, `script retro`, `goals report`, `review history` | `scripts/metrics.py`, `scripts/trends.py`, `scripts/retro.py`, `review_history.py` |
| `evals check`, `evals compare`, `evals explain` (removed since, D-235) | `evals.py` |
| `leaks check`, `leaks push` | `leaks.py`, `leak_push.py` |

An old module that code of a later phase still imports keeps only the lines that import the moved
names from their new place, as in 4.0, and goes with its last importer. A moved command that still
needs a function of a module no slice has moved imports it through an `ALLOWED` entry naming the
phase that removes it.

Left for a later phase, each because its code belongs to that phase's work:

| Command | Phase | Why |
|---|---|---|
| `doctor`, `state setup` | 4.5 | `doctor` checks what setup writes and imports about 30 old modules, most of them setup's; `state setup --fix` writes labels and repository settings. This departs from the page, which lists `doctor` here (choice 2) |
| `decide classify`, `decide record`, `readings show`, `claim --list`, `script chains`, `script pr-gate`, `script base-red`, `script landed` | 4.2 | each shares its module with a write |
| `worktrees`, `script precheck`, S-155-12 | 4.3 | the tick's own reads |
| `milestones`, `script changelog-guard`, `script release-ready` | 4.4 | the release workflows run them |
| `merge-checks`, `review show`, `review check`, `product check`, `script specs`, `script decisions`, `script test-proof`, `script suite-lock`, `script failed-tests` | 4.5 | they check files of the repo, with the edits of the same files |
| `deprecations` | 4.6 | D-220 (2) |

### 2. The frame, before any move

One pull request builds what every move needs, and proves it on `budget spend`, which has no old
code and reads no config:

- **A command is found by its file.** `commands/<words joined by _>.py`, such as
  `commands/state_triage.py`, holds `read(...)`, which returns the typed result, and
  `run(argv)`, which parses the arguments and calls it. `commands.MOVED` is derived from the names
  of these files, `commands/entry.py` left out, so no two moves edit one table
- **The runner prints, a command never does.** It takes the result `run` returns, finds its view
  and writes the output
- **`views.py` becomes the package `views/`**, one module per command (`views/state_triage.py`)
  and `views/base.py` with `View`. The runner imports only the module of the command it runs. A
  result type with no view still fails a test
- **`View` gains the four forms it lacks**, each declared and none computed in `present`:
  `exits`, the outcome field and the exit code of each of its values, where a value with no code
  is an error at import; `bare`, a shell value or a document, printed as it is unless `--json` is
  given; `stream`, one JSON line per result off a terminal; `rows`, the field that holds a list and
  the columns its text shows, one line per row, since a list of rows as one labelled JSON line
  can't be read on a terminal (choice 3)
- **`ok` is a field.** `ops.Result` declares `ok`, always true, beside `command`, and a refusal
  is a type of its own, `ops.Failure`, with `ok` false and `refusals`. The refusal object's four
  keys don't change. `items show` keeps its graph's keys at the top level and gains `ok` and
  `command`
- **The entry point routes before it imports the old CLI.** `pyproject.toml` names
  `shipmill.commands.entry:run`, which runs a moved command and hands any other to `cli.run`. It
  reads a `--repo PATH` before the command, which `commands.find` misses today, and `--help`
  lists moved commands beside old ones, inside a group that is half moved too. Spec 166 section 2
  says the entry point never changes; D-224 rewords it (choice 4)
- **A skill script's shim** calls `_shipmill_guard.command` with its command's words, so a moved
  command runs the same way from the script and from the CLI. The guard stays Python 3.10
  compatible and standard library only (D-185)

The import test gives `commands` its rule: a command module imports `domain`, `ops`, `policy`,
`forge`, `store` and another command's `read` and result types, with no cycle; never `views`,
`present`, `cli` or `gate`. `views/` may import `commands`' result types.

### 3. Exit codes

Each command keeps the codes it has. A code other than 0, 1 for a failure and 2 for a refusal is
declared in its view's `exits`:

| Command | Declared |
|---|---|
| `state triage`, `state upstream`, `state watch`, `state intake` | 1 when a row needs action |
| `script fleet` | 1 when a row needs action; 2 when a repo's check failed, with the other repos reported (S-001-5) |
| `script plans` | 2 when the plan breaks a rule |
| `script retro` | 1 when a proposal or a finding is already filed or was declined, or too many wait on an answer (S-077-8) |
| `status`, `factory` | 1 when a row or a check needs action |
| `leaks check`, `leaks push` | 2 when a term or a secret is found |

An unexpected failure exits 1 too (section 2 of the page). A reader tells the two apart by `ok`:
each skill line and program that branches on exit 1 of a moved command reads `ok` as well, in the
pull request that moves it.

### 4. Settings, and the upgrades that come first

A moved command reads `.github/shipmill.toml` once, through `policy.load`, which refuses a key it
doesn't know. No command calls it yet. Spec 166 section 6 names six old keys no upgrade removes,
and requires those upgrades in a release before the first command that reads strictly:
`[notices]` and, under `[agents]`, `plugin_update`, `credit`, `notify`, `remind_hours` and
`state_labels`. None is built. They are this phase's second piece, and a move that reads settings
merges only after the release that ships them. `budget spend` and `leaks` read no settings
and don't wait.

A repo that still sets such a key then gets exit 2 with a refusal naming the key. `shipmill upgrade`
reads the raw table, so it still runs there.

### 5. One reader where copies disagree

Run on the same texts, today's copies give different answers:

| Text | Copies | Where they disagree | Reader | Rule taken |
|---|---|---|---|---|
| Closing keywords | `credit.py`, `scripts/pr_gate.py`, `state/triage.py`, `scripts/shipped.py` | `owner/repo#9` and a URL: read by `credit` and the gate's commit reader, not by `shipped` or the title reader. A keyword in backticks: read by the commit reader alone. A keyword in the middle of a commit message's line: read by the gate's commit reader, not by `state triage`, `shipped` or `credit`, which read one at the start of a line. `#0`: refused by `credit` alone | `domain/closing.py` | Three readings in one module, none taking `#0` and each else as D-79 leaves it: a commit message as GitHub closes by it, a keyword anywhere, in backticks too, with all three reference forms (the gate's); a commit message by a keyword at the start of a line, after a list bullet or none, with `#N` alone (`state triage` and `script shipped`); a title, a keyword anywhere outside code, with `#N` alone |
| `## Plan` section | `scripts/pr_gate.py`, `scripts/metrics.py`, `scripts/retro.py`, `state/intake.py`, `scripts/test_proof.py` | `## Plan ##`: `metrics` finds no plan. Two plans: `intake` and `test_proof` read both, the rest none. A fence inside a longer fence: `metrics` reads a quoted plan | `domain/plan_section.py` | the gate's: CommonMark's headings and fences, and two plans are none |
| `docs/product.md` | `product.py`, `scripts/plans.py`, `scripts/pr_gate.py`, `scripts/specs.py` | A stray line under Goals: refused by `plans` and the gate, passed by `specs`. A wrong prefix: `specs` drops the item. An id used twice: only `product check` refuses | `policy/direction.py` | `product check`'s: strict, every break named |

In 4.1 the readers that belong to a moved command switch: `state triage`, `script shipped`,
`script metrics`, `script retro`, `state intake`, `script plans`, `product show` and `product ids`.
`credit.py`, `scripts/pr_gate.py` and `scripts/chains.py` switch in 4.2, whose spec says which reading
`credit.py` takes, `scripts/specs.py` and
`scripts/test_proof.py` in 4.5. A repo's text read differently because of the rule taken is a
changed case, named in the slice's case list.

### 6. The slices

Each row is one pull request and one build issue. "Moved" counts lines lifted, "new" lines written,
tests left out; both are rough. Two rows run at once when neither is in the other's "After", for
they share no source file but the exceptions below the table.

| # | Slice | Main files | Criteria | Moved | New | After |
|---|---|---|---|---|---|---|
| 1 | The frame and `budget spend` | `src/shipmill/commands/`, `src/shipmill/views/`, `ops/result.py`, `present/`, `pyproject.toml`, `skills/_shipmill_guard.py` | S-169-1 to S-169-9 | 100 | 1,100 | this spec |
| 2 | The six upgrades | `upgrades.py` | S-169-10 | 0 | 350 | this spec |
| 3 | The three text readers | `domain/closing.py`, `domain/plan_section.py`, `policy/direction.py` | S-169-11 to S-169-13 | 400 | 500 | this spec |
| 4a | The mark readers into `domain` | `command_marks.py`, `item_marks.py`, `thread_marks.py`, `readings.py`, `verdicts.py`, `question_family.py`, `agent_marker.py`, `plan_marks.py`, `plan_rule.py` | S-169-37 | 2,350 | 200 | this spec |
| 4 | `item_rules` into `domain` | `item_rules.py`, `domain/triage_states.py`, `forge/item_facts.py` | S-169-14 | 3,800 | 300 | 4a, #3336, #3333 |
| 5 | `RepoReads` implemented | `domain/repo_reads.py`, `forge/`, `store/answers.py`, `state/triage.py` | S-169-15 | 250 | 500 | 4 |
| 6 | `items show` | `items_show.py`, `item_graph.py` | S-169-16, S-169-17 | 800 | 500 | 1, 2, 5 |
| 7 | The triage read's rules into `domain` and `forge` | `state/triage.py` | S-169-18 | 2,000 | 300 | 3, 5 |
| 8 | `state triage` | `state/triage.py`, `commands/state_triage.py` | S-169-19 | 700 | 900 | 1, 2, 7 |
| 9 | `state upstream`, `script shipped` | `state/upstream.py`, `scripts/shipped.py` | S-169-20 | 350 | 350 | 8 |
| 10 | The gate's records | `domain/gate_records.py`, `gate_files.py`, `gate.py`, `store/` | S-169-21 | 700 | 250 | this spec |
| 11 | `history`, `states` | `history.py`, `history_chart.py`, `state_counts.py` | S-169-22 | 1,500 | 450 | 1, 2, 10 |
| 12 | `script metrics`, `script trends` | `scripts/metrics.py`, `scripts/trends.py` | S-169-23 | 1,100 | 600 | 1, 2, 3, 4a |
| 13 | `script retro gather`, `goals report` | `scripts/retro.py` | S-169-24 | 1,400 | 700 | 12 |
| 13a | `review history` | `review_history.py` | S-169-38 | 850 | 250 | 1, 2, 4a |
| 14 | The rest of `script retro` | `scripts/retro.py` | S-169-25 | 600 | 400 | 13 |
| 15 | `state intake`, `product plans` | `state/intake.py` | S-169-26 | 1,900 | 900 | 8, 13, 16 |
| 16 | `script plans` | `scripts/plans.py`, `domain/goal_plan.py` | S-169-27 | 350 | 250 | 1, 3, 4a |
| 17 | The watch's row and the gate's read of it | `state/watch.py`, `gate.py` | S-169-28 | 1,200 | 500 | 10 |
| 18 | The watch's tiers 1 to 3 | `state/watch.py` | S-169-29 | 1,600 | 700 | 2, 5, 17 |
| 19 | The watch's other tiers and `state watch` | `state/watch.py`, `commands/state_watch.py` | S-169-30 | 1,500 | 900 | 9, 12, 15, 18 |
| 20 | `status` | `status.py`, `triage_line.py` | S-169-31 | 800 | 600 | 10, 19 |
| 21 | `script fleet` | `scripts/fleet.py` | S-169-32 | 500 | 400 | 19 |
| 22 | `factory` | `factory.py` | S-169-33 | 100 | 150 | 20 |
| 23 | The settings and direction readers: `decide levels`, `autonomy`, `window`, `roles`, `usage`, `product show`, `product ids` | `roles.py`, `cli.py` | S-169-34 | 300 | 450 | 1, 2, 3 |
| 24 | `evals` | `evals.py` | S-169-35 | 800 | 250 | 1 |
| 25 | `leaks` | `leaks.py`, `leak_push.py` | S-169-36 | 800 | 250 | 1 |

- **At once from the start:** 1, 2, 3, 4a and 10
- **At once after those:** 4 (once 4a, #3336 and #3333 merge), then 5, then 6 and 7; 11, 12, 13a, 16, 17, 23, 24 and 25 beside them
- **Sequential, and why:** 4, 5, 7 and 8 all rewrite the triage read and its rules. 17, 18 and 19
  share `state/watch.py`, one file of 8,662 lines. 13 and 14 share `scripts/retro.py`. 15 reads the
  output of 8 and 13 and imports 16's plan reader, and 19 that of 8, 9, 12 and 15, so each waits for the shape it reads
- **Why 4a is apart:** the rules import nine modules that read shipmill's marks, about 2,600 lines
  still outside `domain`, and `domain` may import none of them there. 4a moves them and touches no
  file of #3333, so it runs while 4 waits for that one. 4 then takes from `forge/item_facts.py` only
  the types and helpers the rules use, about 400 lines that read no GitHub
- **The longest chain** is 4a, 4, 5, 7, 8, 15, 19, 20, 22: nine pull requests, the first of which
  runs while #3333 is open

Three places are shared, each with one narrow edit, and a conflict there is settled by a rebase. In
`cli.py` a slice only deletes its own parser and dispatch blocks. In `tests/test_v2_imports.py` it
only adds or drops its own entries. In an old program that parses the output of a command the slice
moves, such as `state/watch.py` or `scripts/fleet.py` reading `state triage`, it changes only the
function that parses it. A new `domain` module is imported by its own name and not re-exported in
`domain/__init__.py`, so that file isn't shared too.

### 7. What each move owes

- **The case list.** `docs/v2-cases/<command>.md`, written before the move: each old test of the
  command as a case, with the v2 test that holds it or the reason it is struck. v2's tests are
  written from it, and the old ones go with the old code. `tests/test_v2_cases.py` fails on a
  named test that doesn't exist and on a struck case with no reason. The folder goes in 4.6
- **The lost-fixes list**, in the same file: each `fix:` or `Fixes #N` commit in `git log` over the
  command's modules, with the v2 test or line that holds it, or why it no longer applies. The
  longest logs are `status.py` (119 commits), `state/triage.py` (57), `items_show.py` with
  `item_graph.py` (29) and `state/watch.py` (26)
- **The postmortem's actions.** `docs/postmortems/` has one, on a Pages rollback drill; none of its
  actions concerns a read
- **The lines** the pull request deleted and added, in its body
- **The skills.** Every line under `skills/` and `docs/` that reads the command's output, and every
  old program that parses it, changed in the same pull request
- **Open bugs of the command.** An open issue on the old code is fixed by its move, with
  `Fixes #N` and a case in the list, or its body is changed to name the new file. A wish found on
  the way becomes an issue for after 4.6
- **A changelog entry under Changed**, naming the new JSON shape (choice 5)

What spec 166 left to 4.1 goes to: S-4, S-5, R-7 and R-11, and Part 5 steps 3 to 6 and 8, to the slice
of the state reader they name (5, 8, 15, 17); S-7 and step 4 to 6; step 7 to 17 and 20; step 10 to
20; C-5 to 13a; R-12 to 12; O-6 to 21; R-16 to 20, 22 and 23. C-3 goes to 4.5, with `doctor`.
The `ALLOWED` entries from `forge.item_facts` to `readings` and the other mark readers go with 4,
once 4a has moved those readers into `domain`; `readings show` and `readings record` wait for 4.2. The watch's use of R-1's
readers goes with 18 and 19, and so do R-10's regex readers in `state/watch.py`: those that
`state/setup.py` and `scripts/pr_gate.py` still call move to `config.py` until 4.5 and 4.2. R-10's
in `scripts/trends.py` go with 12, and in `scripts/changelog_guard.py` in 4.4.

The `text-wait` label (D-149): a v2 read takes an item's waits from `ItemSource` and never reads the
label. The label and its writer stay for the old readers until 4.2 and 4.3. Where the two answers
differ, the one without the label wins (S-160-23): a `waits-on` comment the readers trust holds its
issue, labelled or not. So from slice 7 on, an issue such a comment holds with no label reads as it
would with the label today. That changes four rows: `HOLD_UNLINKED` becomes BLOCKED (amends
S-041-23, since the comment is itself the record of the wait), each issue on a loop that such a
comment closes reads CYCLE, a project's check issue is BLOCKED where the facts gave `VERIFY_DUE`,
and an upstream issue that waits on another repo's item is `UPSTREAM`, not `UPSTREAM_UNOWNED`.

Of the repo reads (S-5), the store keeps GitHub's answers alone. The direction is a read of the
checkout, so it is read each time and never kept (D-196). What the rules derive from the answers
(the newest stable tag, the `Revisit on:` reader, the decided pull requests and the direction's ids)
belongs to `RuleReads` in `domain/item_rules.py`, which slice 5 builds over `domain.RepoReads` in
place of the rules' own protocol of that name.

### 8. Start time

Measured on 2026-12-23 with Python 3.15.2, medians, on one Mac:

| What runs | Time |
|---|---|
| An old command, `product ids`, from the installed wheel | 341 ms |
| The same through `uvx` | 343 ms |
| `import shipmill.cli` alone, in the development environment | 614 ms |
| Routing alone, `from shipmill import commands` | 49 to 55 ms |
| Routing, `policy.load` of this repo's config, `store`, `present` and `forge` | 125 ms |

So a moved command can start in about 0.13 s instead of 0.34 s, before its own work, if it imports
neither `cli.py` nor `gate.py`. The import rule in section 2 holds that; the test checks the
imports, not a time, which would fail on a slow machine.

### 9. The choices this spec makes

Each is the maintainer's to confirm with the spec's approval; the recommendation is what the spec
states above.

1. **The size.** Recommended: 27 pull requests, about 27,000 lines lifted and 13,000 new, instead
   of the page's 12 to 16 and 6,000 to 9,000. The page counted commands; the state readers and their
   rules are most of the code, already typed and tested, so they are lifted, and only arguments,
   output and calls between commands are written fresh. 4.0 landed 11 pull requests and 20,800
   added lines in under three days with one session. Rewriting everything to reach the page's
   number would lose fixes this phase must keep
2. **`doctor` and `state setup` wait for 4.5.** Recommended: yes, for the reasons in section 1. Moving
   `doctor` now would lift setup's checks twice
3. **A `rows` text form.** Recommended: yes, a declared form like the graph's trees. It adds no
   field to `present`, and lists stay readable
4. **The entry point and `views/`.** Recommended: both change now. Without the first, a moved
   command stays as slow as an old one; without the second, every parallel slice edits `views.py`
5. **Changed, not Breaking, for new JSON shapes.** Recommended: yes. A Breaking heading would cut a
   major release in the middle of the move (D-39, D-78), and the readers shipmill ships change in
   the same release. An outside script that parses `--json` must follow the entry
6. **The six upgrades ship in a release first.** Recommended: yes, as spec 166 already says; it is
   asked again because it holds every move that reads settings

## Acceptance criteria

- S-169-1: (since #3729 `cli.py` is gone, so every command runs through the entry alone, S-176-5) a moved command run through `shipmill.commands.entry:run` leaves `shipmill.cli` and
  `shipmill.gate` out of `sys.modules`, and a command that hasn't moved runs through `cli.run`
  with the output and exit code it had
- S-169-2: (since #3729 the old parser and `script_commands` are gone, S-176-4; what this says of `commands.MOVED` holds) `commands.MOVED` names exactly the commands whose modules are in
  `src/shipmill/commands/`, and neither the old parser nor `script_commands` accepts the words of
  any of them
- S-169-3: `views/` holds one module per moved command, a result type with no view fails a test,
  and running one command imports no other command's view
- S-169-4: a `View` whose `exits` leaves out a value of its outcome field raises at import, and a
  declared outcome sets the exit code
- S-169-5: `bare` prints the value alone unless `--json` is given, `stream` prints one JSON line per
  result off a terminal, and `rows` prints one text line per row with the declared columns
- S-169-6: a result's JSON has `ok` true and `command`; a refusal's has exactly `ok` false,
  `command` and `refusals`, with exit 2, or 1 for `INTERNAL`
- S-169-7: `--repo PATH` before a moved command reaches it, and `shipmill --help` and a half-moved
  group's `--help` list moved and unmoved commands
- S-169-8: `tests/test_v2_imports.py` holds section 2's rule for `commands` and `views/`, and,
  dropped in #3726, see S-176-1: `tests/test_v2_cases.py` fails on a case that names a missing test and on a struck case with
  no reason
- S-169-9: `shipmill budget spend` prints what S-155-13 says, and `docs/retry-policy.md` states what
  S-155-15 says
- S-169-10: for each of the six keys section 4 names, an upgrade takes it out of a config that sets
  it, and `policy.load` reads the result
- S-169-11: `domain.closing` has three readings, none taking `#0`: a commit message's keyword
  anywhere, in backticks too, with the three reference forms; a commit message's keyword at the
  start of a line, with `#N` alone; and a title's keyword outside code, with `#N` alone (D-79)
- S-169-12: `domain.plan_section` reads `## Plan ##`, reads no plan quoted in a fence, and returns
  none for a body with two plans
- S-169-13: `policy.direction` refuses a stray line, a wrong prefix and an id used twice, naming
  the line and the rule
- S-169-14: `domain/item_rules.py` holds the triage rules and the state table, and `ALLOWED` has no
  entry for `domain.triage_states`
- S-169-15: `domain.RepoReads` is the one protocol of that name, `forge` reads each of GitHub's
  answers live and `store` keeps it for the `max_age` asked for; the direction is read from the
  checkout each time and never kept (D-196); `RuleReads` derives what the rules ask from them, each
  only when an issue needs it
- S-169-16: `items show` runs from `commands/`, its JSON is today's graph with `ok` and `command`
  added (amends S-162-16), its text is unchanged, save the states section 7 changes for a wait with
  no `text-wait` label, and its help and docs say the hold is read live
  only before a write and with `--fresh` (S-7, S-161-40)
- S-169-17: section 5 of `docs/v2-architecture.md` states the pull requests and lines 4.0 and the
  first two reads took, with the later phases' estimates revised from them
- S-169-18: the triage read derives its states in `domain` and reads GitHub in `forge`, and
  `state triage` prints what it printed, save the rows section 7 changes for a wait with no
  `text-wait` label
- S-169-19: `state triage` runs from `commands/`; for one set of facts its rows equal the old
  reader's in item, state and note, save the rows section 7 changes for a wait with no `text-wait`
  label, and its programs and skill lines read the new shape;
  an issue closed by a commit that names it only mid-line, with no merged pull request closing it,
  still reads `SUSPECT_CLOSE`
- S-169-20: `state upstream` and `script shipped` run from `commands/`, and `script shipped` reads
  a commit message through `domain.closing`'s line-start reading, so a keyword mid-line counts for
  nothing there, as today
- S-169-21: the types of the gate's records (the tick, the ticks, the sessions, the handed list) are in
  `domain/gate_records.py`, their codec is in `store`, and files the previous release wrote read
  the same
- S-169-22: `history` and `states` run from `commands/` and import nothing of `gate`
- S-169-23: `script metrics` and `script trends` run from `commands/`, and `script metrics` reads a
  plan through `domain.plan_section`
- S-169-24: `script retro gather` and `goals report` run from `commands/` on one `read`
- S-169-25: the other subcommands of `script retro` run from `commands/`, and `scripts/retro.py` is
  left with import lines alone until `scripts/pr_gate.py` moves in 4.2
- S-169-26: `state intake` and `product plans` run from `commands/` on one `read` (S-112-23), which
  calls the triage and retro reads in process, reads a pull request's plan through
  `domain.plan_section` and a goal's plan through `domain.goal_plan`
- S-169-27: `script plans` runs from `commands/`, reads a goal's plan, the body of its plan issue,
  through `domain.goal_plan`, the one reader of that text, and the direction through
  `policy.direction`
- S-169-28: the watch's row is one type, which the gate reads from its new place with the rows it
  had
- S-169-29: tiers 1 to 3 give the rows they gave for the same facts, with settings read once
  through `policy.load`
- S-169-30: `state watch` runs from `commands/`, starts no child process for a moved read, and
  `state/watch.py` holds only import lines, or is deleted
- S-169-31: `status` runs from `commands/`, imports nothing of `gate`, and exits 1 exactly when a row
  needs action
  - Amended by #3967: the answer exits 1 when its `action` is true (S-009-39); `--rows` still exits by the rows
- S-169-32: `script fleet` runs from `commands/`, its refusals are `ops.Refused` (O-6)
- S-169-33: `factory` runs from `commands/` and exits 1 exactly when a check fails
- S-169-34: the seven commands of slice 23 run from `commands/`, and `roles --flags` and
  `product ids` print their bare text off a terminal unless `--json` is given
- S-169-35: dropped in #3488, see D-235: `evals check`, `evals compare` and `evals explain` run from `commands/`, and
  `evals explain` prints its Markdown unless `--json` is given
- S-169-36: `leaks check` and `leaks push` run from `commands/`, exit 2 on a finding, and print no
  found secret
- S-169-37: the mark readers slice 4a names are in `domain`, each old module holds import lines
  alone, save the part of `readings.py` that records and shows, and every command prints what it
  printed
- S-169-38: `review history` runs from `commands/` and lists the items it listed, and a question's
  sentence is read past its opening pairs with no pattern of its own (C-5)

## Out of scope

- `doctor`, `state setup` and every other command section 1 leaves: its phase there
- Any write, the tick, and the gate's own reading of settings: 4.2 and 4.3
- Deleting `cli.py`, the old config reader or `docs/v2-cases/`: 4.6
- Any new feature, flag or config key; a second kept judgment in `store`
- The estimates of 4.2 to 4.6, which slice 6 revises from what the first moves took

## Decisions relied on

- D-5
- D-39
- D-78
- D-79
- D-185
- D-195
- D-196
- D-201
- D-205
- D-216
- D-220
- D-224
- D-242

## Issues

- shipmill/shipmill#3355: S-169-1, S-169-2, S-169-3, S-169-4, S-169-5, S-169-6, S-169-7, S-169-8, S-169-9
- shipmill/shipmill#3356: S-169-10
- shipmill/shipmill#3357: S-169-11, S-169-12, S-169-13
- shipmill/shipmill#3403: S-169-37
- shipmill/shipmill#3359: S-169-14
- shipmill/shipmill#3360: S-169-15
- shipmill/shipmill#3361: S-169-16, S-169-17
- shipmill/shipmill#3362: S-169-18
- shipmill/shipmill#3363: S-169-19
- shipmill/shipmill#3364: S-169-20
- shipmill/shipmill#3358: S-169-21
- shipmill/shipmill#3365: S-169-22
- shipmill/shipmill#3366: S-169-23
- shipmill/shipmill#3367: S-169-24
- shipmill/shipmill#3418: S-169-38
- shipmill/shipmill#3368: S-169-25
- shipmill/shipmill#3370: S-169-26
- shipmill/shipmill#3369: S-169-27
- shipmill/shipmill#3371: S-169-28
- shipmill/shipmill#3372: S-169-29
- shipmill/shipmill#3373: S-169-30
- shipmill/shipmill#3374: S-169-31
- shipmill/shipmill#3375: S-169-32
- shipmill/shipmill#3376: S-169-33
- shipmill/shipmill#3377: S-169-34
- shipmill/shipmill#3378: S-169-35
- shipmill/shipmill#3379: S-169-36

## Verification

Checked on `main` at 32e5871fd, after the last slice merged: every test that names a criterion ran and
passed (`shipmill script specs coverage --spec 169` lists them), and the code named below was read. Each
line gives the pull request that built it. An old-against-new comparison is the one that pull request
records; it can't be run again, since the old code is gone.

- S-169-1: shipmill/shipmill#3396: `tests/test_v2_routing.py`; each of the 36 commands of `MOVED`, run with `--help` through the entry in a process of its own, loads neither `shipmill.cli` nor `shipmill.gate`, holds
- S-169-2: shipmill/shipmill#3396: `tests/test_v2_routing.py`: `MOVED` equals the 36 command modules, and neither the old parser nor `script_commands` knows their words, holds
- S-169-3: shipmill/shipmill#3396: `tests/test_s169_frame.py` (one view module per command, a result type with none fails) and `tests/test_v2_routing.py` (a run loads its own view alone), holds
- S-169-4: shipmill/shipmill#3396: `tests/test_s169_frame.py`: a missing outcome raises at import, and a declared one sets the exit code, holds
- S-169-5: shipmill/shipmill#3396: `tests/test_s169_frame.py`: the `bare`, `stream` and `rows` forms, holds
- S-169-6: shipmill/shipmill#3396: `tests/test_s169_frame.py` and `tests/test_s166_ops.py`: both objects' keys, and exits 2 and 1, holds
- S-169-7: shipmill/shipmill#3396: `tests/test_v2_routing.py`: `--repo` before a moved command, and the help of the CLI, of a half-moved group and of a wholly moved one, holds
- S-169-8: shipmill/shipmill#3396: `tests/test_v2_imports.py` and `tests/test_v2_cases.py` pass on the tree and fail on each breach they are given; spec 170 since lets a command import its own helper package `commands/_<owner>/`, holds
- S-169-9: shipmill/shipmill#3396: `tests/test_budget_spend.py`: the rows, the refusals, and `docs/retry-policy.md` against the constants, holds
- S-169-10: shipmill/shipmill#3389: `tests/test_s169_upgrades.py`: each key alone, all six in any order, and `policy.load` on the result, holds
- S-169-11: shipmill/shipmill#3390: `tests/test_s169_closing.py`; the module is `domain.items.closing` since spec 170, holds
- S-169-12: shipmill/shipmill#3390: `tests/test_s169_plan_section.py`; `domain.items.plan_section` since spec 170, holds
- S-169-13: shipmill/shipmill#3390: `tests/test_s169_direction.py`: each break named with its line and its rule, holds
- S-169-14: shipmill/shipmill#3423: `tests/test_s169_item_rules.py`; `domain/items/item_rules.py` since spec 170, and `ALLOWED` has no entry for `domain.items.triage_states`, holds
- S-169-15: shipmill/shipmill#3428: `tests/test_s169_repo_reads.py`: one protocol, live in `forge`, kept by age in `store`, the direction read each time, and each read asked once and only when needed, holds
- S-169-16: shipmill/shipmill#3437: `tests/test_s169_items_show.py`, and `tests/test_s166_domain_concepts_two.py` for the text and the graph against the output saved before 4.0; the pull request compared 45 runs, old against new: the same but for the two new keys and the time, holds
- S-169-17: shipmill/shipmill#3437: `tests/test_s169_items_show.py`; section 5 read: 4.0, #3408 and #3411 measured, and 4.1 to 4.6 revised, holds
- S-169-18: shipmill/shipmill#3436: `tests/test_s169_triage_read.py`; the pull request compared a live read of 239 lines and 160 altered copies of one recording: only the changes it lists differ, holds
- S-169-19: shipmill/shipmill#3440: `tests/test_state_triage.py` and `tests/test_triage_state_in_package.py`, the mid-line commit's `SUSPECT_CLOSE` among them; the pull request compared four sets of flags on one recording: byte for byte the same as the old readers take it, holds
- S-169-20: shipmill/shipmill#3459: `tests/test_upstream_state.py` and `tests/test_shipped.py`, a keyword mid-line among them, holds
- S-169-21: shipmill/shipmill#3393: `tests/test_s169_gate_records.py`, on files the previous release wrote; the types are in `domain/gate/gate_records.py` since spec 170, the codec in `store/gate_records.py`, holds
- S-169-22: shipmill/shipmill#3408: `tests/test_s169_history_states.py`: neither imports the gate, and a process that loaded both has loaded none of it, holds
- S-169-23: shipmill/shipmill#3411: `tests/test_metrics.py` and `tests/test_trends.py`; `domain/measures/weekly.py` reads the plan through `domain.items.plan_section`, holds
- S-169-24: shipmill/shipmill#3425: `tests/test_retro_gather.py` and `tests/test_goals_report.py`; `goals_report.py` calls `script_retro_gather.read`, holds
- S-169-25: shipmill/shipmill#3448: `tests/test_retro_findings.py`; `scripts/retro.py` read: a docstring and import lines, holds
- S-169-26: shipmill/shipmill#3468 and shipmill/shipmill#3471: `tests/test_state_intake.py` and `tests/test_intake_plans_in_package.py`; `state_intake.py` calls the `read` of `state_triage` and of `script_retro_gather`, `product_plans.py` calls `state_intake`'s, and `domain/items/plan_rows.py` reads through `domain.items.plan_section` and `domain.items.goal_plan`, holds
- S-169-27: shipmill/shipmill#3426: `tests/test_plans.py`, `tests/test_s169_goal_plan.py` and `tests/test_intake_plans_in_package.py`; the pull request compared the readers on 56 test bodies and 20,000 generated plans: no difference, holds
- S-169-28: shipmill/shipmill#3405: `tests/test_s169_watch_row.py`: 176 rows, 11 start records and 138 hands against the output saved from the code before it, but for the six reworded refusals it names, holds
- S-169-29: shipmill/shipmill#3435: `tests/test_s169_watch_tiers.py` and `tests/test_watch_tiers.py`; the pull request compared 18,000 whole reads of tiers 1 to 3 on made-up repositories: no difference, holds
- S-169-30: shipmill/shipmill#3469 and shipmill/shipmill#3475: `tests/test_state_watch.py`; `state/watch.py` read: a docstring, import lines and `__all__`; the pull request compared a full report of 64 rows on one recording: equal, holds
- S-169-31: shipmill/shipmill#3478: `tests/test_s169_status.py`: a process that ran it loaded no gate, and it exits 1 exactly when a row needs action, holds
- S-169-32: shipmill/shipmill#3477: `tests/test_script_fleet.py`; the three modules read: they refuse through `ops.refuse`, holds
- S-169-33: shipmill/shipmill#3480: `tests/test_s169_factory.py`; the pull request compared old and new on three public repositories: the same but for a config with a removed key, which now fails the checks that need it, holds
- S-169-34: shipmill/shipmill#3413: `tests/test_s169_settings_readers.py`; `roles --flags` and `product ids` run off a terminal: bare text, and the object with `--json`, holds
- S-169-35: dropped in #3488; before it, shipmill/shipmill#3406: `tests/test_evals_check.py`, `tests/test_evals_compare.py`, `tests/test_evals_explain.py` and `tests/test_evals_workflow.py`, holds
- S-169-36: shipmill/shipmill#3420: `tests/test_leaks_commands.py`, `tests/test_leaks_places.py` and `tests/test_leaks_hook.py`: exit 2 on a finding, and no secret in any place a refusal names, holds
- S-169-37: shipmill/shipmill#3404: `tests/test_s169_mark_readers.py`; the nine modules read: import lines alone, but for the part of `readings.py` that records and shows; the pull request compared the code with `main`'s statement by statement, holds
- S-169-38: shipmill/shipmill#3427: `tests/test_review_history.py`; the pull request compared eight pull requests read live: the same items and text, holds
