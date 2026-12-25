# S-170: v2's domain in areas, and a place for a command's own logic

status: built
serves: G-23, G-15

## Problem

shipmill/shipmill#3431, part of #2646. Section 2 of `docs/v2-architecture.md` says `domain` is the
model and adds nothing the Foundation's inventory doesn't list. D-195 says a concept only one layer
or adapter sees stays inside it. The build does otherwise, because a moved command has nowhere else
to put pure logic of its own:

- `commands.MOVED` is read from the names of the files in `src/shipmill/commands/`, so each of
  them but `__init__.py` and `entry.py` is a command, and a command can't have a helper module
- a command may import of another command only its `read` and result types (S-169-8)

So the pure part of a command goes to `domain`, one flat package. Read on `main` at `f4f4f51f9`:
`src/shipmill/domain/` holds 67 modules and its `__init__.py`. 16 of them no other module of
`domain` imports. Four modules serve one command or one family of commands alone. 19 class
names are declared more than once inside `domain`, among them `Holder` (`holder.py`, `claim.py`),
`State` (`triage_states.py`, `gate_chart.py`) and `Window` (`gate_chart.py`, `measured.py`,
`state_counts.py`). Across the v2 packages 42 class names are declared more than once.

Phase 4.1 still lifts thousands of lines into `domain`: slice 18 (#3435) adds four flat modules,
slices 19 and 20 more. Every module placed later is one more importer to rename. About 170 files
import a module that would move today, 44 of them tests.

## Behaviour

No command, flag, output or config key changes. Modules move, their importers change in the same
pull request, and the import test gains the rules below.

Adds: `src/shipmill/domain/items/`, `src/shipmill/domain/marks/`, `src/shipmill/domain/gate/`, `src/shipmill/domain/measures/`, `src/shipmill/domain/release/`, `domain/items/`, `domain/marks/`, `domain/gate/`, `domain/measures/`, `domain/release/`, `domain/measures/weekly.py`, `domain/measures/drift.py`, `domain/marks/codec.py`, `domain.marks.codec`, `domain/items/item_rules.py`, `domain/gate/gate_records.py`, `src/shipmill/commands/_history/`, `src/shipmill/commands/_states/`, `src/shipmill/commands/_evals/`, `commands/_history/`, `commands/_states/`, `commands/_evals/`, `commands/_history/chart.py`, `commands/_states/counts.py`, `commands/_evals/suite.py`, `commands/_evals/run.py`, `tests/test_v2_names.py`, `BASE`, `AREAS`, `AREA_MAY_IMPORT`, `REPEATED`

### 1. The base and five areas

`src/shipmill/domain/` keeps at its top level only `__init__.py` and the base. Every other module
is in one area, a subpackage one level deep. A module keeps its name when it moves, save
`measures.py`, which would repeat its area's name and becomes `domain/measures/weekly.py`.

| Place | What it holds | Modules |
|---|---|---|
| the base, `domain/` | what every area names: the error base, the short texts' grammar, references, an author | `errors`, `grammar`, `reference`, `author`, `leaks` |
| `domain/marks/` | the marks and their codec: the registry, and each reader of a kind of mark that needs no item | `codec`, `agent_marker`, `thread_marks`, `plan_marks`, `verdicts`, `question_family`, `config_marks` |
| `domain/items/` | the item and its rules: its facts, the read path, its vocabulary, its derived state, the rules over it, goals and the graph | `item`, `state`, `change`, `source`, `listing`, `verdict`, `repo_reads`, `hub`, `clause`, `kind`, `label`, `label_registry`, `link`, `step`, `stage`, `holder`, `fields`, `walk`, `graph`, `graph_filter`, `goal`, `goal_state`, `goal_plan`, `readings`, `item_marks`, `command_marks`, `item_text`, `item_rules`, `plan_rule`, `closed_rules`, `closing`, `plan_section`, `triage_context`, `triage_patch`, `triage_rows`, `triage_states`, `triage_text`, `window` |
| `domain/gate/` | the gate's records and history: its state folder's files, its journals, claims, the start record, the watch's row | `gate_records`, `gate_history`, `host_pauses`, `bucket`, `claim`, `start_record`, `watch_row` |
| `domain/measures/` | the measures: what they read of a repo, the weekly measures, who decided, the drift series | `measured`, `measures` (as `weekly`), `deciders`, `drift` |
| `domain/release/` | the release side: versions and lanes, and later changelog and environment | `version`, `lane` |

That is 5 + 7 + 38 + 7 + 4 + 2 = 63 modules. The other four leave `domain` (section 4).

- `author` is in the base because the codec names it (a marker's spot names its text's author) and
  so does the item; D-223's rule keeps its name, `domain.author.trusted`
- `leaks` stays at the top level: it imports the base alone, `ops`, `forge`, `policy` and two
  commands read it, and no area does. An area of one module would add a level for nothing
- `holder` and `step` are the item's: the gate's records name an item's holder, so the gate imports
  `items` for them
- the three readers of marks that read an item's facts, `readings`, `item_marks` and
  `command_marks`, are the item's, since `marks` imports no area
- a module slice 18 (#3435) adds, `watch_facts`, `watch_tiers`, `watch_expedite` and
  `watch_landing`, goes to `domain/gate/`: the watch's tiers are what `state watch` prints and the
  gate walks (S-169-28)

Each area's `__init__.py` holds its docstring alone, so a name is imported from its module, as
spec 169 section 6 already asks of `domain/__init__.py`. That file still exports `Clause`,
`ShipmillError`, `Hub`, `RepoReads`, `ItemSource` and `VerdictStore` (S-166-10), now from their
areas. No module is left at an old path to re-export a moved name: every importer, old tree and
tests included, imports the new path. `marker_text.py` re-exports `domain.marks.codec`, the module
D-220 (5) calls `domain.codec`; its rule, one `domain` module for the registry and its codec,
holds under the new name, which D-226 (2) records.

Criteria of specs 166 and 169 that name a moved path hold at the module's new path, their text
unchanged:

| Criterion | Names | Holds at |
|---|---|---|
| S-166-9, S-166-29 | `domain.codec` | `domain.marks.codec` |
| S-169-11, S-169-20 | `domain.closing` | `domain.items.closing` |
| S-169-12, S-169-23 | `domain.plan_section` | `domain.items.plan_section` |
| S-169-14 | `domain/item_rules.py`, `domain.triage_states` | `domain/items/item_rules.py`, `domain.items.triage_states` |
| S-169-21 | `domain/gate_records.py` | `domain/gate/gate_records.py` |
| S-169-26 | `domain.plan_section`, `domain.goal_plan` | `domain.items.plan_section`, `domain.items.goal_plan` |
| S-169-27 | `domain.goal_plan` | `domain.items.goal_plan` |

S-166-9's `domain.grammar` stays in the base. S-166-10 and S-166-11 name `domain/` alone and hold
as written.

### 2. The import rule between areas

`tests/test_v2_imports.py` gains `BASE`, the base's module names, and `AREA_MAY_IMPORT`, the areas
each area may import beside itself and the base:

| Area | May import |
|---|---|
| `marks` | the base |
| `items` | the base, `marks` |
| `gate` | the base, `items`, `release` |
| `measures` | the base, `marks`, `items` |
| `release` | the base |

A base module imports the base alone. `domain/__init__.py` may import any area. The table is read
on `main` today: `gate_records` names a holder, a step and a version; `deciders` reads
`label_registry` and `measures` reads `plan_section`. A row grows only in a pull request that says
why, and a row's area that no import uses fails the test, as `ALLOWED`'s entries do. The rest of
section 2 of the page holds for every area as for `domain` now: no shipmill module outside
`domain`, no process, socket, URL, HTTP or database module, no clock and no environment.

### 3. A command's own logic: `commands/_<owner>/`

A command's pure logic that no other command family sees goes to a helper package beside the
commands, `commands/_<owner>/`, where the owner is a command's module name or the first words of
several: `commands/_history/` for `history`, `commands/_evals/` for `evals check`,
`evals compare` and `evals explain`. Its modules are named by what they hold.

- **`MOVED` reads no helper.** `commands.modules` reads the folder's own `*.py` files, so a
  subpackage is never a command. S-169-2 says `MOVED` names exactly the commands whose modules are
  in `src/shipmill/commands/`; this spec reads that as the folder's top-level modules, as the code
  does today. The test fails on a top-level module whose name starts with `_`,
  `__init__.py` aside, and on a subpackage not named `_<owner>` for an owner that begins at least one command's module
  name, word for word
- **Only its owners import a helper.** A module of `commands/_<owner>/` is imported by the
  commands whose module name is the owner or starts with the owner and `_`, and by the modules of
  its own package. No other command, no view and no other helper imports it. The old tree may, as
  it may import any v2 module
- **A helper is pure.** It imports `domain`, `policy` and its own package alone, and keeps
  `domain`'s bans: no process, socket, URL, HTTP or database module, no clock, no environment. A
  command module reads, through `forge` and `store`, and hands the helper what it read
- **S-169-8 keeps its rule for command modules.** Of another command a command still imports
  only `read` and result types. Today the import test applies that rule to every import under
  `shipmill.commands`: `violations` sends each one through `beyond_results` and adds it to the
  cycle edges. Slice 1 changes that check so an import of a `commands/_<owner>/` module, and an
  import a helper makes, goes through neither, and is held by the helper rules above instead. A
  helper imports no command module, so the cycle check over commands loses nothing. A result type
  a helper declares is re-exported by its command's module, where its view imports it as before
- **When two families see it, it is the model's.** Logic one command family needs from another's
  helper is seen by two adapters, so it moves to `domain` (D-195). D-226 (4) reads D-195's "one
  adapter" as one command, or one family that shares a helper package

D-226 (3) adds the helper packages to what D-224 (4) lets a command import; the rest of D-224 (4)
stands.

A skill script's shim is unchanged (D-185): a helper is package code like any other module.

Why helper packages and not commands as packages: a command is found by its file (D-224 (4)), and
11 command modules exist on `main`, 12 with #3440. Commands as packages would make `MOVED` read
folders, move every one of those files, and still give a family such as `evals` no shared place
unless groups nest. Why a package and not top-level files named with a leading `_`: a command's words are joined by
`_`, so a file name can't say where its owner's words end; a folder names its owner once. The
leading `_` keeps `commands/_history/` from shadowing `commands/history.py`.

### 4. Whose module: the six

Placed by D-195 on what reads each on `main`:

| Module | Lines | Read by | Whose | New place |
|---|---|---|---|---|
| `gate_chart.py` | 718 | `commands/history.py` | `history`'s: one command draws the SVG; its `State`, `Lane` and `Window` are a chart's colours and spans, not the model's | `commands/_history/chart.py` |
| `state_counts.py` | 228 | `commands/states.py`, `views/states.py` | `states`': one command and its view | its types in `commands/_states/counts.py`; the sums and labels only the text reads (`summed`, `label`, `sampled`, `rows`, `utc`) in `views/states.py` |
| `eval_suite.py` | 358 | the three `evals` commands | the `evals` family's: nothing else reads an eval case | `commands/_evals/suite.py` |
| `eval_run.py` | 124 | `evals compare`, `evals explain` | the `evals` family's | `commands/_evals/run.py` |
| `measures.py` | 662 | `script metrics`, `script trends`, `scripts/pr_gate.py` | the model's: two families and the merge gate read it, and a goal's `measure:` line names its metrics, which `policy.direction` reads | `domain/measures/weekly.py` |
| `drift.py` | 207 | `script trends`, `policy/trends.py` | the model's: the `[trends]` settings name its `Series`, so `policy` sees it | `domain/measures/drift.py` |

The gate's snapshot keeps state counts through the old `snapshot.py` until phase 4.3. If the
reconciler then reads the counts' types, 4.3's spec moves them to `domain/gate/` by the same rule.

### 5. One class name per area

`tests/test_v2_names.py`, beside the import test, reads every `class` statement at any depth in
each module of `domain` and fails on a name declared twice in one area, the base counting as one
area. `REPEATED` lists the names allowed twice today, each with its area, its modules and why. It
only shrinks: an entry whose name is declared once in its area fails.

After sections 1 and 4, 14 of today's 19 names stay declared twice in `domain`. 12 of them are in
two areas, which this check allows, such as `Holder` (`holder` in `items`, a claim's holder in
`claim` in `gate`). Two are in one area and start `REPEATED`:

| Area | Name | Modules |
|---|---|---|
| `items` | `Answer` | `graph` (whether the gate takes an item), `plan_rule` (a plan's answer) |
| `items` | `Said` | `command_marks` (a comment as the hold read takes it), `plan_rule` (a comment of a plan issue) |

A module that lands flat before the areas are built and repeats a name in its area is added to
`REPEATED` by the pull request that builds the check, with its reason. Like the import test, the
check takes the source tree as an argument, so its own tests build a tree under `tmp_path` and
patch nothing (D-208).

### 6. The slices

Each row is one pull request and one build issue. "Lines" counts lines moved or written, tests
left out; both are rough.

| # | Slice | Main files | Criteria | Lines | After |
|---|---|---|---|---|---|
| 1 | Helper packages, and the four modules out of `domain` | `src/shipmill/commands/__init__.py`, `commands/_history/chart.py`, `commands/_states/counts.py`, `commands/_evals/suite.py`, `commands/_evals/run.py`, `views/states.py`, `tests/test_v2_imports.py` | S-170-5, S-170-6, S-170-7 | 1,430 moved, 150 new | this spec |
| 2 | The base and the five areas | `src/shipmill/domain/`, every importer, `tests/test_v2_imports.py`, `docs/v2-architecture.md`, `docs/domain-inventory.md` | S-170-1 to S-170-4, S-170-8 | 63 modules moved, about 170 files edited, 120 new | 1, #3440, #3435 |
| 3 | One class name per area | `tests/test_v2_names.py` | S-170-9 | 150 new | 2 |

- **Slice 1 runs now.** It touches `commands/history.py`, `commands/states.py`, the three `evals`
  commands and their modules, none of which an open slice of spec 169 edits
- **Slice 2 waits for slice 8 (#3440) and slice 18 (#3435)**, the open pull requests that add or
  rewrite the most in `domain`. It is mechanical: `git mv` and a rewrite of import lines, with no
  other change, so a reviewer reads the moves and the new test rule. An open pull request that
  touches `domain` when it lands, such as #3425, #3427 or #3437 today, rebases by the same rewrite
- **Spec 169 after slice 2.** A slice of spec 169 that merges after slice 2, 19 and 20 among them,
  adds a new `domain` module in its area by section 1's table. One that merges before adds it
  flat, and slice 2 moves it
- **Slice 3 follows slice 2**, since it reads areas

### 7. The choices this spec makes

D-226 records them. Each is the maintainer's to confirm with the spec's approval; the
recommendation is what the spec states above.

1. **Subpackages, not a naming rule in the flat package.** Recommended: subpackages. A prefix rule
   holds nothing the import test can check between areas, and the rename costs the same now
2. **Helper packages `commands/_<owner>/`.** Recommended: yes, for the reasons in section 3
3. **A helper is pure.** Recommended: yes. A command's reads stay in its module, and the helper is
   tested as `domain` is, with no fake
4. **The base holds `author` and `leaks` beyond errors, grammar and references.** Recommended: yes,
   for the reasons in section 1
5. **One class name per area, not once in all `domain`.** Recommended: per area. Once in `domain`
   would rename 12 more names now, most of them different concepts under one word
6. **`measures.py` and `drift.py` stay the model's; the chart, the counts and the eval case are
   their commands'.** Recommended: as section 4 places them

## Acceptance criteria

- S-170-1: the top level of `src/shipmill/domain/` holds `__init__.py` and the five modules of
  `BASE` alone; every other module is in one of `domain/items/`, `domain/marks/`, `domain/gate/`,
  `domain/measures/` and `domain/release/`, none of which holds a subpackage; and
  `tests/test_v2_imports.py` fails on a flat module outside `BASE`, on a package inside an area and
  on an area's `__init__.py` that imports
- S-170-2: `tests/test_v2_imports.py` fails on a base module that imports an area, on an area that
  imports an area its `AREA_MAY_IMPORT` row doesn't name, and on a row's area no import uses; the
  real tree passes with section 2's table
- S-170-3: importing a moved module at its old path, such as `shipmill.domain.codec` or
  `shipmill.domain.item`, raises `ModuleNotFoundError`, `marker_text.py` re-exports
  `domain.marks.codec`, and `domain/__init__.py` exports the six names it exports today
- S-170-4: each module of section 1's table is in its area under its own name, save `measures.py`,
  which is `domain/measures/weekly.py`, and section 2 of `docs/v2-architecture.md` names the base,
  the five areas and `commands/_<owner>/`
- S-170-5: `commands.MOVED` names no module of a subpackage of `src/shipmill/commands/`, and a
  test fails on a top-level module of `src/shipmill/commands/` whose name starts with `_`,
  `__init__.py` aside, and on a subpackage not
  named `_<owner>` for an owner that begins a command's module name
- S-170-6: `tests/test_v2_imports.py` fails on a module of `commands/_<owner>/` imported by a
  command its owner doesn't begin, by a view or by another helper; on a helper that imports a
  command module or a layer other than `domain`, `policy` and its own package; and on a helper
  that breaks one of `domain`'s bans. An owner's import of its helper whole, which
  `beyond_results` refuses for a command module today, passes, and no import of or by a helper is
  among the cycle edges
- S-170-7: `gate_chart.py`, `state_counts.py`, `eval_suite.py` and `eval_run.py` are absent from
  `src/shipmill/domain/`; `commands/_history/chart.py`, `commands/_states/counts.py`,
  `commands/_evals/suite.py` and `commands/_evals/run.py` hold them, what only `views/states.py`
  reads of the counts is in that view, and `history --chart`, `states` and the three `evals`
  commands print what they printed
- S-170-8: `domain/measures/weekly.py` and `domain/measures/drift.py` hold the weekly measures and
  the drift series, and `script metrics`, `script trends` and `policy/trends.py` import them there.
  `scripts/pr_gate.py` took only the path rule `covered`, which is `domain/items/allowed_files.py`'s
  (amended in #3515)
- S-170-9: `tests/test_v2_names.py` fails on a class name declared twice in one area of `domain`,
  the base counting as one, unless `REPEATED` lists it with its area and modules; `REPEATED`
  starts with `Answer` and `Said` in `items`, and fails on an entry whose name is declared once in
  its area

## Out of scope

- Class names repeated across areas or layers (42 across the v2 packages today), and whether two of
  them are one concept: #2735's check
- Splitting `domain/items/` further, such as its rules apart from the record: a later change, which
  the area rule makes cheap
- Splitting a large command module, such as slice 8's `commands/state_triage.py`, into a helper
  package: each command's own change
- The old tree's flat modules: phase 4.6 deletes them
- Any change to a command's output, flags or exit codes

## Decisions relied on

- D-185
- D-195
- D-208
- D-220
- D-223
- D-224
- D-226

## Issues

- shipmill/shipmill#3452: S-170-5, S-170-6, S-170-7
- shipmill/shipmill#3453: S-170-1, S-170-2, S-170-3, S-170-4, S-170-8
- shipmill/shipmill#3454: S-170-9

## Verification

- S-170-1: `git ls-files src/shipmill/domain` lists `__init__.py`, `author`, `errors`, `grammar`, `leaks` and `reference` at the top level and every other module one level down in the five areas; `test_s170_1_*` in `tests/test_v2_imports.py` pass, the real tree among them; holds
- S-170-2: `test_s170_2_*` and `test_s170_1_s170_2_the_real_domain_holds_the_base_and_five_areas` in `tests/test_v2_imports.py` pass with section 2's table as `AREA_MAY_IMPORT`; holds
- S-170-3: `importlib.util.find_spec` finds no `shipmill.domain.codec`, `shipmill.domain.item`, `shipmill.domain.gate_chart` or `shipmill.domain.state_counts`; `marker_text.py` imports its names from `domain.marks.codec`; `domain/__init__.py` exports `Clause`, `Hub`, `ItemSource`, `RepoReads`, `ShipmillError` and `VerdictStore`; `test_s170_3_*` in `tests/test_s170_domain_areas.py` pass; holds
- S-170-4: every module of section 1's table is in its area under its name and `measures.py` is `domain/measures/weekly.py`; section 2 of `docs/v2-architecture.md` names the base, the five areas and `commands/_<owner>/`; `test_s170_4_*` pass; holds
- S-170-5: `test_s170_5_*` in `tests/test_v2_imports.py` pass, `MOVED` read off the real folder with its three helper packages; holds
- S-170-6: `test_s170_6_*` in `tests/test_v2_imports.py` pass, and the real tree breaks no helper rule; holds
- S-170-7: the four modules are absent from `domain/` and in `commands/_history/chart.py`, `commands/_states/counts.py`, `commands/_evals/suite.py` and `commands/_evals/run.py`; `test_s170_7_*` in `tests/test_s170_command_helpers.py`, `tests/test_history_chart.py` and `tests/test_evals_workflow.py` pass on the moved modules; holds
- S-170-8: `script_metrics.py`, `script_trends.py`, `policy/trends.py` and `scripts/pr_gate.py` import `domain.measures.weekly` and `domain.measures.drift`; `test_s170_8_*` in `tests/test_s170_domain_areas.py` pass; holds
- S-170-9: `tests/test_v2_names.py`'s `test_s170_9_*` pass: a name declared twice in one area fails, the base and `domain/__init__.py` one area, a nested class and a second statement in one module included; a `REPEATED`-listed name passes; an entry declared once, in no module, or in other modules fails; one name in two areas passes; the real tree passes with `REPEATED` holding `Answer` and `Said` in `items`, then `DirectionIds`, `Hold`, `Item` and `Listing` in `items`, which landed since the spec was read; holds
