# S-148: The skill scripts' logic moves into the package, each script a CLI command

status: approved
serves: G-23

## Problem

shipmill/shipmill#2645, the last step of #2646 (one declaration per domain concept). The state
rules live in skill scripts that must run without the package: Python 3.10, no dependencies, run
with `uv run --no-project python` or `python3` (`CLAUDE.md`, `docs/state-model.md` "Where a rule
lives", `docs/flow.md` "One stage at a time"). The package reaches them two ways, and pays for
each:

- **As a subprocess.** The gate's walk runs `watch_state.py <repo> --tier N` for each of tiers 1,
  2, 3, 4 and 6 it reads, and once more for the sweep (`watch_command` and `WatchState.tier` in
  `src/shipmill/gate.py`), then parses the JSON lines back into findings (`parse_findings` in
  `src/shipmill/findings.py`). Each of those runs more scripts as children: `triage_state.py` in
  tiers 4 and 6, `chains.py` in tier 6, `base_red.py` in tier 2. `status`, `queue`,
  `goal-plan`, `link` and the factory line run scripts too (`src/shipmill/cli.py`,
  `src/shipmill/status.py`, `src/shipmill/link.py`, `src/shipmill/factory.py`,
  `src/shipmill/merge_gate.py`, `src/shipmill/item_links.py`, `src/shipmill/spec_open.py`)
- **As a module loaded from a file.** `triage_states.script()` loads the wheel's
  `triage_state.py` with `importlib.util.spec_from_file_location` (S-127-11), and so do
  `src/shipmill/answer.py` (`intake_state.py`), `src/shipmill/doctor.py` (`watch_state.py`),
  `src/shipmill/decide.py` and `src/shipmill/spec_open.py` (`decisions.py`, `specs.py`),
  `src/shipmill/gh_call.py`, `src/shipmill/gate.py` (`precheck.py`), `src/shipmill/revert.py`
  (`base_red.py`) and `src/shipmill/pr_plan.py` (`pr_gate.py`)

The scripts can't import the package, so a rule both need is written in a script and loaded back,
or copied: `TRUSTED` (D-16) is declared in five scripts and seven package modules, and the
question, note and hand-off markers in both. The code lives in two language modes: strict mypy on
3.14 in `src/`, 3.10 with no dependencies and no type check in `skills/*/scripts/` (24 scripts,
about 42,000 lines). Two readers of one state then disagree: `queue` and the walk each build their
own view on top of `triage_state.py`'s states (#2646).

The reason for the split has mostly gone. Every skill already runs the pinned CLI (`uvx
shipmill==<plugin version>`) for its writes, links and decisions, the delivery hook refuses a bare
`shipmill` (D-160), the plugin and the package ship at one version, and the gate's tick runs
on the plugin's version (D-164). What still runs
with no package is the read-only half: `docs/flow.md`'s `python3` commands and a session's state
reads.

The issue left four questions for this spec; Behaviour settles each.

## Behaviour

### Each script a command

Adds: `shipmill state triage --json`, `shipmill script specs check --json`, `src/shipmill/state/`, `src/shipmill/state/triage.py`, `src/shipmill/state/watch.py`, `src/shipmill/state/intake.py`, `src/shipmill/state/setup.py`, `src/shipmill/state/upstream.py`, `src/shipmill/scripts/`, `src/shipmill/scripts/gh_call.py`, `src/shipmill/scripts/pr_gate.py`.

- Each state reader is a subcommand of `shipmill state`: `shipmill state triage <owner/repo>
  [the script's arguments]`, and likewise `state watch`, `state intake`, `state setup` and `state
  upstream` for `watch_state.py`, `intake_state.py`, `setup_state.py` and `upstream_state.py`
- Every other script is a subcommand of `shipmill script`, named after its stem with `-` for
  `_`: `shipmill script pr-gate ...`, `shipmill script chains link ...`,
  `shipmill script specs check`. A command already in the CLI that runs a script today
  (`shipmill link`, `shipmill spec open`, `shipmill decide`) keeps its name
- A command takes its script's arguments unchanged, prints what the script printed, and exits
  with its code. Its `--help` is the script's usage
- The skills' `SKILL.md` and `references/`, the prompt lines the gate writes for a session
  (`StateScripts` in `src/shipmill/gate.py`), `docs/flow.md` and `docs/state-model.md` name the
  command, as `uvx shipmill==<plugin version> state triage ...` (D-160), never a script path run
  with `python3` or `uv run --no-project python`
- shipmill's own checks run the checkout's code, not the pinned release, so a pull request that
  changes a checker is checked by its own change: `CLAUDE.md`'s checks and `.github/workflows/ci.yml`
  run `uv run shipmill script specs check` and `uv run shipmill script specs coverage`, which
  D-160 lets shipmill's own checkout run

### Every script runs with the package

So that a script still to move can import a moved one, every script first runs where the
package is importable:

- Before the first move, each command runs its script in process from the package's own
  `skills/` (`skills_dir()`), as `__main__`, with the command's arguments
- Each script starts with a guard of a few lines. It runs the script with the package beside it:
  the wheel's own (the script inside the wheel's `skills` folder), or the `src/shipmill` of the
  checkout or plugin folder the script sits in, which is the plugin's own release. When the
  interpreter is older than the package needs (3.14) or that package can't be imported, the
  script, run as a program, replaces its process with `uvx shipmill==<the version in the
  .claude-plugin/plugin.json three folders up> <its command> <its arguments>`, passing stdin,
  stdout, stderr and the exit code through. Without `uvx` on PATH it exits 2, naming the command
  to run and how to install uv. Loaded as a module where the package can't be imported, it
  raises `ImportError` naming the command
- So a session, a hook, an old instruction or a copied command line that runs a script keeps
  working, at the plugin's release

### Where the code goes

- A script's logic moves, as it is, into one package module named after it:
  - the five state readers into `src/shipmill/state/`: `triage_state.py` to
    `src/shipmill/state/triage.py`, and `watch_state.py`, `intake_state.py`, `setup_state.py` and
    `upstream_state.py` to `src/shipmill/state/watch.py`, `src/shipmill/state/intake.py`,
    `src/shipmill/state/setup.py` and `src/shipmill/state/upstream.py`
  - every other script into `src/shipmill/scripts/<script stem>.py`, such as
    `src/shipmill/scripts/pr_gate.py` and `src/shipmill/scripts/gh_call.py`
- Its command then calls the module's `main` in process, and the file at the script's path keeps
  only the guard and a shim: loaded as a module, its namespace is the package module's (every
  name, private ones too, as the same objects), and run as a program it calls that `main`. A
  script, test or loader that still loads it by its path gets the package's code, so a slice moves
  one script without touching its readers
- The package's own callers of a moved script import its module: no subprocess, and no load from
  a file. A moved module that needs a script not yet moved loads it as the script's other readers
  do, until that script moves too; when the last one moves, no module under `src/shipmill/` loads
  or runs a skill script
- A move changes no behaviour: the same arguments, the same stdout and stderr, the same exit
  codes, the same reads of GitHub and the checkout. It is reviewed as a move, so it neither
  renames functions nor splits them by layer. Placing the moved code in its layer
  (`docs/domain-inventory.md` "Layers") and folding a concept into the domain module are later
  work under #2646, one concept at a time
- The domain concepts are not this spec's. The open item's record, the one `Holder`, the holder
  rule and the chain are the model module of #2648 (spec 146, shipmill/shipmill#2758);
  `src/shipmill/state/*` imports them from there, never the other way, and declares no second
  one. When `triage_state.py` moves, its `STATES` and `held_by` go to that module as spec 146
  says, and the copy in the moved code goes. Until that module exists the moved code keeps the
  declarations it has
- A moved module is package code: Python 3.14, strict mypy, `ruff`, tested. No
  `[[tool.mypy.overrides]]` entry relaxes it
- A moved module runs on 3.14 only, so a branch a script kept for an older interpreter goes with
  the move. One built criterion says otherwise and is replaced here: S-057-10's clause that
  `decisions.py`'s `policy()` on Python 3.10 raises its "use 3.11+" error for a config holding
  `[decisions.paths.<zone>]`. The 3.11+ half of S-057-10 stands. The slice that moves
  `decisions.py` marks that clause in `docs/specs/057-decision-level-by-path.md` as replaced by
  S-148-8 and drops the test that proves it
- A moved module keeps no state between calls beyond what it kept as a script within one run: no
  module-level cache of a repo's reads, and no change to `os.environ`, `sys.argv` or the current
  directory when called as a function. Its caller passes the environment its `gh` calls run with
  (the tick's read token, S-093-2). A cache of something fixed within a release, such as a parsed
  table of its own, may stay

### The order

One script or a few per slice, each landing green on its own, so a slice can be reverted alone:

1. The commands and the guard, for all 24 scripts (S-148-1 to S-148-3)
2. `gh_call.py`, which nearly every script loads: it proves the shim (S-148-4)
3. `triage_state.py`, which the package already loads as a module (S-148-5)
4. `intake_state.py` and `plans.py` (S-148-6)
5. `watch_state.py` and `precheck.py` (S-148-7)
6. `specs.py` and `decisions.py` (S-148-8)
7. The rest: `pr_gate.py`, `base_red.py`, `changelog_guard.py`, `test_proof.py`, `landed.py`,
   `failed_tests.py`, `release_ready.py`, `shipped.py`, `chains.py`, `upstream_state.py`,
   `suite_lock.py`, `retro.py`, `metrics.py`, `trends.py`, `fleet.py`, `setup_state.py`, in one or
   more slices by skill (S-148-9)
8. The gate reads in process, and the rule is recorded (S-148-10 to S-148-13)

A slice that touches a file another session is changing waits for that one to land.

### The gate reads in process

- `WatchState.tier`, `WatchState.sweep`, `doctor`, `factory` and `status`'s reads call
  `src/shipmill/state/watch.py` in process and take its findings as typed values: no
  `watch_command`, no subprocess per tier, no `parse_findings` of a tier's output, and the change
  check's facts passed as an argument rather than through the state directory's known.json
- `src/shipmill/state/watch.py` calls `src/shipmill/state/triage.py` and the moved `chains.py` and `base_red.py` in
  process, starting no child for them
- A tier read that raises fails the tick as a failed subprocess did: a `ReleaseError` naming the
  tier, kept in the tick record (S-008-11, spec 048)
- Division with #2733 (the gate calls the domain operations, under #2727): this spec moves the
  reads and the package's calls to them. #2733 moves the gate's writes (`shipmill gh`, relays,
  links, claims) to spec 143's operations, called in process and branched on `Refused`'s codes. A
  call that writes stays as it is here, and is #2733's

### The rule

- A skill script holds no logic: it is the guard and a shim. The 3.10, standard-library-only rule
  now holds those few lines alone, and every rule is package code. D-185 records it, replacing
  `CLAUDE.md`'s "Skill scripts run with `uv run --no-project python` and must stay Python 3.10
  compatible", `docs/state-model.md`'s third place for a rule (a script), and `docs/flow.md`'s
  `python3` commands. `docs/state-model.md` keeps two places, code and prose
- The wheel keeps shipping `skills/` and `.claude-plugin/plugin.json` (`pyproject.toml`'s
  force-include): the plugin's skills and the scripts' guards need them

### The four questions

- **Does any script stay runnable with no package? No.** Every one moves, the small ones
  included, so the second language mode goes entirely. A script run with no package still works,
  through the guard, by fetching the pinned release with `uv`, which every skill already needs for
  `shipmill gh` (D-160). A host without the plugin runs `uv tool install shipmill` and the
  same commands
- **The cold start of `uvx`.** A warm `uvx shipmill==0.309.0 --version` takes about 0.27 s,
  against 0.08 s for `python3 triage_state.py --states`. The first command of a new version in a
  session downloads the wheel once, which the session's first `shipmill gh` already pays. The gate
  pays nothing: it reads in process
- **The order:** one script at a time behind its command, starting with the guard, then
  `gh_call.py` and `triage_state.py`, as listed above
- **The skill version check the issue names.** The check it names was replaced since: today the
  plugin pins its release, sessions run the CLI at it (D-160), and the gate's tick runs on the
  plugin's version too (D-164). Nothing in that changes. A session's state read now runs at the
  plugin's pinned release, the release its writes run at, and the gate reads in process at the same
  version. The skills' text and the state logic can no longer run at different releases

## Acceptance criteria

- S-148-1: For each of the 24 scripts in `skills/*/scripts/`, `shipmill state <name>` or
  `shipmill script <name>` with the script's arguments prints the stdout the script prints and
  exits with its code, on the script's existing test fixtures
- S-148-2: Each script, run as a program where the package beside it can't be imported (or on
  an interpreter older than 3.14), with a fake `uvx` on PATH, runs
  `uvx shipmill==<plugin.json version> <its command> <its arguments>`, the version read from
  `.claude-plugin/plugin.json`, and exits with that command's code; with no `uvx` on PATH it
  exits 2 naming the command and uv's install
- S-148-3: No `SKILL.md` or `references/` file under `skills/`, no prompt line the gate writes,
  and neither `docs/flow.md` nor `docs/state-model.md` runs a skill script with `python3` or
  `uv run --no-project python`; each names its `uvx shipmill==<version>` command. `CLAUDE.md`'s
  checks and `.github/workflows/ci.yml` run `uv run shipmill script specs check` and
  `uv run shipmill script specs coverage`
- S-148-4: (since #3729 both files this names are gone, the skill's script and `src/shipmill/scripts/gh_call.py`: the logic is in `src/shipmill/forge/gh_call.py`) `gh_call.py`'s logic is in `src/shipmill/scripts/gh_call.py`; the script holds only the
  guard and the shim, and a script that loads it by its path gets the package module's names as
  the same objects, private ones included
- S-148-5: `triage_state.py` moves to `src/shipmill/state/triage.py` as S-148-4 says;
  `triage_states.script()` is gone, and `decision_label.py`, `answer.py` and
  `status.py` reach it by importing the package, with no load from a file and no subprocess
- S-148-6: `intake_state.py` and `plans.py` move as S-148-4 says, and `answer.py` and `cli.py`
  call `src/shipmill/state/intake.py` in process
- S-148-7: `watch_state.py` and `precheck.py` move as S-148-4 says; `src/shipmill/state/watch.py` starts
  no `triage_state.py` process, and `doctor.py` and `gate.py` reach both by importing the package
- S-148-8: `specs.py` and `decisions.py` move as S-148-4 says, and `decide.py` and `spec_open.py`
  reach them by importing the package; S-057-10's Python 3.10 clause is marked replaced in spec
  057, and its 3.11+ half still holds
- S-148-9: Every other script moves as S-148-4 says, and then each file in `skills/*/scripts/`
  holds only the guard and the shim, under 40 lines and Python 3.10 compatible, and no module
  under `src/shipmill/` names `spec_from_file_location` for a skill script or runs one. A script whose
  command runs from `commands/` holds the guard and the call of that command, with no package module's
  names in it: `base_red.py` and `pr_gate.py` since spec 171 (amended in #3517 and #3518)
- S-148-10: A gate tick's walk starts no process for a tier read or the sweep: with a runner that
  fails on any command naming a skill script or `shipmill state`, the tick's tier reads and sweep
  succeed, and their findings come as typed values with no `parse_findings` of their output
- S-148-11: A tier read that raises fails the tick with a `ReleaseError` naming the tier, and the
  tick record keeps its message
- S-148-12: An in-process tier read runs its `gh` calls with the environment the gate passes (the
  tick's read token), and leaves `os.environ`, `sys.argv` and the current directory as they were
- S-148-13: (since #3729 `CLAUDE.md` says guard and command, as no script is a shim any more; the rest holds) `docs/decisions.md` holds D-185, `docs/state-model.md` names two places for a rule,
  code and prose, and `CLAUDE.md` names the 3.10 rule for the scripts' guards and shims alone

## Out of scope

- Placing each moved module in its layer, and merging its declarations into the domain module:
  #2646's later steps, one concept at a time (#2648 for the record and the holder)
- `queue` and the walk reading one record: #2649 and #2667
- The gate's writes through the domain operations: #2733 under #2727
- Compact script output for sessions: #2532, which now targets the commands
- An MCP adapter: spec 143 declined it for now

## Decisions relied on

- D-160
- D-164
- D-174
- D-185

## Issues

- shipmill/shipmill#2765: S-148-1, S-148-2, S-148-3
- shipmill/shipmill#2766: S-148-4
- shipmill/shipmill#2767: S-148-5
- shipmill/shipmill#2768: S-148-6
- shipmill/shipmill#2769: S-148-7
- shipmill/shipmill#2770: S-148-8
- shipmill/shipmill#2771: S-148-9
- shipmill/shipmill#2772: S-148-10, S-148-11, S-148-12, S-148-13

## Verification
