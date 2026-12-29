# S-128: One registry defines every label shipmill reads or writes

status: approved
serves: G-23

## Problem

shipmill reads or writes about forty labels (`docs/state-model.md` 1.3), but only the state
labels (`holder:`, `step:`, `zone:`) have a registry in code, `src/shipmill/state_labels.py`
with `src/shipmill/label_reconcile.py`. Every other name is a constant repeated where it is
used: `needs-decision` is spelled in `src/shipmill/answer.py`, `src/shipmill/app_gh.py`,
`triage_state.py`, `retro.py` and `setup_state.py`; `shipmill-hold` in `autonomy.py`,
`pr_gate.py`, `watch_state.py` and `setup_state.py`. Colors and descriptions live in four
places that already disagree: `revert` is described one way by `src/shipmill/revert.py` and
another by `setup_state.py`, and `src/shipmill/github.py` describes any label it doesn't know
as "Opened by shipmill; holds releases while open". A label's meaning, its writer and its
readers are known only by searching the code and the skills, so nothing notices a label a
repository lacks, a writer that spells a name its readers don't, or an open item still carrying
a label shipmill is retiring. This is #2355, item W-3 of goal G-23's plan #2367, from
`docs/state-model.md` 1.3.

## Behaviour

### What is on main today

The survey this spec rests on, of `src/`, `skills/*/scripts/` and the skills' prose on
`origin/main` at 6c0df490. Writer is code (C), a session by prose (S), or a person (P).

| Label | Writer | Readers | Created by setup |
|---|---|---|---|
| `postponed` | S | `triage_state.py` (`--postponed-label`), `chains.py`, `intake_state.py`, `item_status.py` | always |
| `blocked` | P, S | `triage_state.py` (BLOCKED) | always |
| `shipmill-hold` | P | `autonomy.py`, the planner, `operate.py`, `milestones.py`, `pr_gate.py`, `watch_state.py`, `doctor.py` | always |
| `release-blocker`, or `[gates] blocker_label` | P | the planner, `triage_state.py --hold-label`, `metrics.py`, `intake_state.py` (skip) | always |
| `needs-decision` | S; `moves.py` and `decision_label.py` remove or guard it | `answer.py`, `app_gh.py`, `decision_label.py`, `triage_state.py`, `pr_gate.py`, `retro.py`, `queue`, `status` | with `[agents]` |
| `decided` | S | `triage_state.py`, `watch_state.py`, `doctor.py` | with `[agents]` |
| `human` (legacy, spec 036) | none; read as `role:maintainer` | `walk.py`, `chains.py`, `triage_state.py`, `intake_state.py` | with `[agents]` |
| `role:<name>`, a prefix, names from `[agents.roles]` | S; `permission_notice.py` writes `role:maintainer` | `walk.py`, `handoff_close.py`, `chains.py`, `triage_state.py`, `intake_state.py` | with `[agents]`, one per role |
| `upstream` | S | `triage_state.py`, `upstream_state.py`, `chains.py`, `fleet.py`, `item_status.py` | with `[agents]` |
| `shipmill-upgrade` | C (the upgrade workflow, `github.py`) | `triage_state.py`, `doctor.py` | by its writer |
| `shipmill-upgrade-later` | S | `github.py`, `watch_state.py` | with `[agents]` |
| `shipmill-direction` | S | `triage_state.py` | with `[agents]` |
| `shipmill-proposal` | C (`propose.py` through `github.py`) | `watch_state.py`, `intake_state.py` (skip) | by its writer |
| `shipmill-permission` | C (`permission_notice.py`) | `permission_notice.py` | with `[agents] app_id` |
| `shipmill-ready` | S, under `land = "propose"` | `status.py`, `item_status.py`, `watch_state.py`, `fleet.py` | no |
| `expedite`, `fixed-date` | P | `github.py`, the walk's order, `triage_state.py`, `watch_state.py` | with `[agents]` |
| `opportunity` | S (product intake) | `answer.py`, `moves.py`, `github.py`, `triage_state.py`, `watch_state.py` | with `[agents]` |
| `planned` | P; `moves.py` | `answer.py`, `github.py`, `triage_state.py`, `watch_state.py` | with `[agents]` |
| `goal-plan` | S (product intake) | `answer.py`, `chains.py`, `triage_state.py`, `intake_state.py`, `watch_state.py` | no |
| `goal-proposal`, `goal-review` | S (product intake) | `triage_state.py`, `intake_state.py`, `watch_state.py`, `item_status.py` | no |
| `project`, `focus`, `held` | C (`moves.py`) | `answer.py`, `triage_state.py`, `intake_state.py` | by its move |
| `rule-proposal` | S (the weekly retro) | `retro.py` | with `[agents]` |
| `incident`, or `[operate] incident_label` | C (`operate.py`), P | `gate.py`, `pr_gate.py`, `triage_state.py`, `watch_state.py`, `intake_state.py` (skip) | no |
| `land-queued`, or `[land.window] queued_label` | C (`pr_gate.py` QUEUED) | `land_window.py`, `watch_state.py` | with `[land.window]` |
| `revert` | C (`revert.py`) | `revert.py` | with `[autonomy] revert` above `observe` |
| `holder:`, `step:`, `zone:`, prefixes (dropped in #2395, see S-131-4: spec 131 leaves no record of them) | C (`state_labels.py`) | `queue`, `status --summary`, `item_list.py` | by `shipmill labels` |
| `bug`, `duplicate` | S (product intake), P | `intake_state.py` (`bug` skips feedback) | no, GitHub's defaults |
| `roadmap`, `milestone-proposal` | none today | `intake_state.py` (skip) | no |
| `[land.window] labels`, `bypass_labels` | P, a repo's own names | `land_window.py`, `pr_gate.py` | no |

The skills' prose also names `rollout:high` and `full-ci` as a repository's own labels, by
example: they are no shipmill label.

### The registry

Adds: `src/shipmill/label_registry.py`, `tests/test_label_registry.py`

`src/shipmill/label_registry.py` holds one `Label` record per row above, and one per example
name. A record has:

- **name**: the label's name; or a **prefix** (`role:`, `holder:`, `step:`, `zone:`) whose
  names it covers; or a **config key** that names it, with its default (`[gates]
  blocker_label`, `[operate] incident_label`, `[land.window] queued_label`), or with no
  default for a repository's own names (`[land.window] labels`, `bypass_labels`)
- **meaning**: one sentence, what an item carrying it is
- **writer**: code, a session by prose, or a person, with the module or skill that writes it
- **readers**: the modules and scripts that read it
- **public**: whether `docs/install.md` names it to users
- **color** and **description**: what setup and shipmill's writers create it with, the
  description at most GitHub's 100 characters; for a prefix, the color and the description's
  pattern
- **former descriptions**: every description a released shipmill wrote for it and the registry
  no longer gives, so `doctor` can tell shipmill's stale description from a person's own
- **wanted when**: always, with `[agents]`, with `[agents] app_id`, with `[land.window]`, with
  `[autonomy] revert` above `observe`, by its writer, or never (GitHub's defaults, example names, and
  `roadmap` and `milestone-proposal`, which nothing writes today). `human` stays wanted with
  `[agents]`, as setup creates it today (S-017-21), though it is legacy and only read
- **deprecated**: none, or the spec and issue that deprecated it (D-63)
- **example**: true for a name the prose uses as a repository's own (`rollout:high`,
  `full-ci`), which setup never creates and `doctor` never checks

Where two writers disagree today, the registry keeps one description and lists the other under
former descriptions: `revert`'s is `src/shipmill/revert.py`'s, and `setup_state.py`'s becomes a
former one. The descriptions `github.py`'s `_LABEL_DESCRIPTIONS` gives today (`shipmill-proposal`,
`shipmill-upgrade`, `shipmill-permission`, `role:maintainer`) become the registry's, and its
fallback "Opened by shipmill; holds releases while open", for a label it has no description
for, goes: every label `github.py` creates has a record.
No label is renamed or removed, and no label's meaning, writer or reader changes. This spec
marks no label deprecated: spec 126 deprecates `blocked` (#2351) by setting its record's
deprecated field, and the checks below then apply to it.

### Writers take their names from it

Every module in `src/shipmill/` that names a label takes the name, color and description from
the registry instead of a constant of its own: `answer.py`, `app_gh.py`, `autonomy.py`,
`doctor.py`, `github.py` (`_LABEL_DESCRIPTIONS` goes), `land_window.py`, `moves.py`,
`permission_notice.py`, `revert.py`, `status.py`, `walk.py`, and `state_labels.py` with
`label_reconcile.py` for the prefixes, colors and descriptions of the state labels (the
registry holds `HOLDER_SAYS` and `STEP_SAYS`, keyed by the holder and step values
`src/shipmill/item_status.py` defines). A config key's label
keeps its default in the registry, and `src/shipmill/policy.py` and `src/shipmill/init.py`
read that default from it.

### Skill scripts are checked against it

Skill scripts run with `uv run --no-project python` on Python 3.10 with no dependencies and
can't import the package, so they keep their own constants, and `tests/test_label_registry.py`
loads each script under `skills/*/scripts/` and checks those constants against the registry:
every module-level string assigned to a name ending in `_LABEL`, every string in a tuple,
frozenset or dict key of a name ending in `_LABELS` or `_LABEL` (such as `SKIP_LABELS`,
`CLASS_LABELS`, `PROPOSAL_LABELS`, setup's `LABELS`), and every `--…-label` argument's default.
`skills/shipmill-setup/scripts/setup_state.py`, which creates the labels a repo needs with
`--fix`, keeps its table too: the test checks that every `(name, color, description)` its
`wanted_labels` returns, for a config with and without `[agents]`, `app_id`, `[land.window]`,
`[autonomy] revert`, `[agents.roles]` and a `blocker_label`, is the registry's record, and that
it returns every label the registry wants under that config. A checked copy rather than a
generated file keeps the plugin's scripts free of a file they would all have to find.

### Every name in the code and the prose is in it

The same test reads every label name in `src/`, `skills/*/scripts/` and the skills' prose
(`skills/*/SKILL.md`, `skills/*/references/`, `skills/*/agents/`) and fails naming each one the
registry has no record for, with its file and line. A label name is:

- in Python: the constants above; a string passed after `--label`, `--add-label` or
  `--remove-label`; a `label:` search qualifier; a name in a GraphQL `labels: [...]` filter
- in prose: a code span next to the word label, labels, labelled or labeled (`` the `postponed`
  label ``, `` labelled `held` ``, `` label `bug` ``)

A name the registry covers by prefix (`role:<name>`, `holder:agent`) or by example
(`rollout:high`) passes. A config key's name (`queued_label`, `bypass_labels`) in such a span is
no label and passes.

### `shipmill doctor`'s labels row

`src/shipmill/doctor.py` gains a `labels` section, read with one `gh label list` of names and
descriptions and one search of open issues and pull requests per deprecated label. The `decisions`
section keeps its WARN for a missing `decided` label (S-030-19), and the `labels` row leaves
`decided` to it, so one missing label is never warned twice; it reads its name, color and
description from the registry:

- a label the registry wants under the repository's config and the repository lacks: WARN,
  naming the label and the command that creates it with the registry's color and description
  (`shipmill gh label create …` with `[agents] app_id`, `gh label create …` without, D-54)
- a label whose description is one of its record's former descriptions: WARN, naming the
  label, its description and the registry's, with the `label edit` command. A description that
  is neither the registry's nor a former one is a person's own and passes
- an open issue or pull request carrying a deprecated label: WARN, naming the label, its
  deprecating spec, and up to ten items as `#N`, with the count of the rest
- otherwise PASS, `labels: all N wanted labels exist`
- a read GitHub refuses: WARN that it can't read the labels, as the decided check does today

`doctor` writes nothing to GitHub.

### The docs' label table is generated from it

`docs/state-model.md` 1.3's two label tables and `docs/install.md`'s list of the labels setup
creates sit between `<!-- shipmill:labels <kind> -->` and `<!-- shipmill:labels end -->`
lines. `uv run python -m shipmill.label_registry docs` rewrites each such block from the
registry, and the test fails when a block differs from what that command would write, naming
the file and the command.

## Acceptance criteria

- S-128-1: `src/shipmill/label_registry.py` has a record for every label in this spec's survey table, each prefix and config-key label included, and for `rollout:high` and `full-ci` as examples, each with a meaning, a writer, its readers, whether it is public, a color, and a description of at most 100 characters
- S-128-2: No module in `src/shipmill/` other than `src/shipmill/label_registry.py` assigns a label's name, color or description to a constant of its own: the test finds none, and `github.py` has no `_LABEL_DESCRIPTIONS`
- S-128-3: For every module-level `*_LABEL` or `*_LABELS` constant and every `--…-label` default in `skills/*/scripts/`, the test fails, naming the script and the constant, when a name in it has no registry record
- S-128-4: For each test config (no `[agents]`; `[agents]` with `app_id` and two `[agents.roles]`; `[land.window]` with a `queued_label`; `[autonomy] revert = "propose"`; a `[gates] blocker_label`), `setup_state.py`'s `wanted_labels` returns exactly the labels the registry wants under it, each with the registry's color and description
- S-128-5: The test fails, naming the file and line, for a label name in `src/`, `skills/*/scripts/` or the skills' prose that no registry record covers by name, prefix or example; on main after the build it passes
- S-128-6: `shipmill doctor` on a repository lacking a label the registry wants under its config prints a WARN in the `labels` section naming the label and the create command with the registry's color and description
- S-128-7: `shipmill doctor` prints a WARN naming a label whose description is one of its record's former descriptions, and none for a label whose description is neither the registry's nor a former one
- S-128-8: With a registry record marked deprecated, `shipmill doctor` on a repository where an open issue or pull request carries that label prints a WARN naming the label, its deprecating spec, and the item's number; with no such open item it prints none
- S-128-9: Each `<!-- shipmill:labels … -->` block in `docs/state-model.md` and `docs/install.md` equals what `python -m shipmill.label_registry docs` writes, and the test fails, naming the file and the command, when one differs
- S-128-10: No label shipmill creates, writes or reads on main before the build is renamed or dropped: every name in the survey table is still created, written and read where it was, which the test checks by the registry holding each of them

## Out of scope

- Deprecating `blocked`, and what triage reads it as: spec 126 (#2351) sets its record's deprecated field, after which S-128-8 warns on it
- Renaming, merging or removing any label, the state labels' groups included (D-87, D-142 stand)
- Creating a missing label from `doctor`: setup's `--fix` and the writers create them, as today
- One table of triage states, holders and steps: spec 127 (#2350)
- A generated Python file the skill scripts import: the test-checked constants replace it

## Decisions relied on

- D-3
- D-4
- D-54
- D-249 (supersedes D-63)
- D-87
- D-130
- D-154

## Issues

- shipmill/shipmill#2439: S-128-1, S-128-10
- shipmill/shipmill#2440: S-128-2
- shipmill/shipmill#2441: S-128-3, S-128-4
- shipmill/shipmill#2444: S-128-5
- shipmill/shipmill#2442: S-128-6, S-128-7, S-128-8
- shipmill/shipmill#2443: S-128-9

## Verification
