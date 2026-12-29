# S-175: v2 phase 4.5, setup and the rest: nine slices, four of them before the gate's switch

status: built
serves: G-23, G-15

## Problem

shipmill/shipmill#3686, part of #2646. When phases 4.3 (spec 173) and 4.4 (spec 174) are done, the old tree
still runs everything that sets a repository up and checks it: `init`, `doctor`, `state setup`, the App's
commands, the gate's launchd job, and the commands that check a repository's own files. That is about 20,000
lines on `main` at `fc5106c89`. `docs/v2-architecture.md` section 4.5 names ten of these commands and leaves
the rest to "whatever the parser still routes to the old cli".

Until they move, the old tree can't be deleted, and 1.0.0 can't be released.

## Behaviour

The maintainer's rule for v2 since 2026-12-26: nothing is compared with the old code or proved compatible with
it; it runs live and is fixed, as the first version was. So no old output is recorded and no list of old cases
is kept. A slice is done with ordinary tests of the new code, green CI, a normal review, and one real run of
each command it moves.

Every command keeps its name and its flags, but for `launchd --every` (section 3), and what it writes on GitHub, on the
machine and in the checkout. No feature, command or config key is added, but for one config upgrade that the page
already asks for (section 3). What a person sees change is in section 3, and nothing else may.

### 1. What is left, and where it goes

| Command | Old home | Lines |
|---|---|---|
| `product check`, and its edits `add`, `edit`, `retire`, `measure`, `goal`, `held`, `serves`, `met`, `drop` | `product.py`, `product_home.py`, `lineedit.py` | 840 |
| `review check`, `show`, `add-rule`, `protect`, `set-cap`, `retire` | `review.py` | 490 |
| `script specs`, `script decisions`, `script test-proof`, `script failed-tests`, `script suite-lock` | `scripts/` | 2,460 |
| `state setup` | `state/setup.py` | 1,680 |
| `upgrade` | `upgrades.py` | 1,080 |
| `merge-checks` | `merge_checks.py`, `landing.py` | 1,260 |
| `app-token`, `app-login`, `app-logout` | `app.py`, `app_login.py`, `github_auth.py` | 2,250 |
| `app-create`, `app-install` | `app_create.py`, `app_install.py` | 710 |
| `launchd` | `launchd.py` | 290 |
| `init` | `init.py`, `land_job.py`, `ticks.py` | 880 |
| `plugin-clean`, and the checks of the plugin and `[agents] verify` that the gate and `doctor` make, with `doctor`'s of the delivery hook | `plugin.py`, `plugin_clean.py`, `hooks.py`, `verify.py` | 2,140 |
| `doctor` | `doctor.py`, `deploy_runner.py`, `agent_as_person.py` | 3,220 |

Their arguments and glue in `src/shipmill/cli.py` are about 1,100 lines more. The page's `check`, `retire` and
`edit` are subcommands of `product` and `review`.

- **Moved:** the rules and tables in these modules, which is most of the lines
- **Written anew:** each command's arguments, result and view; `doctor`, one function with 30 parameters, as a
  list of rows; and the readers `state setup` has of its own for what `doctor` and the gate read by others
- **Deleted, with nothing in their place:** the config readers for Python 3.10 that `state setup` reached
  through `src/shipmill/state/watch.py`, since a skill script has been a guard and a shim since D-185;
  `doctor`'s warnings on deprecated keys (section 3). `queue`'s refusal stays, as D-205 asks: slice 9 moves it to
  the entry, with what the CLI does without a command: `--help`, `--version`, `--repo` before a command and the error
  for an unknown one
- **Moved out of the package:** `src/shipmill/command_forms.py` and `src/shipmill/label_docs.py` go to `tests/`.
  No command reads them: one checks the skills' command lines, the other writes the label tables of the docs

**In no slice of this phase:** `src/shipmill/config.py`, `src/shipmill/agents.py`, `src/shipmill/refused.py`,
`src/shipmill/deprecations.py`, `src/shipmill/deprecations_report.py` and what is then left of
`src/shipmill/github.py`. Slice 9 takes their last v2 caller away, and 4.6 deletes them (specs 166 and 171). The
commands of the release workflows, `milestones`, `ruleset`, `script changelog-guard` and `script release-ready`
are spec 174's.

**Where the code goes**, by the page's layers and D-237: rules, tables and texts to `domain/`; the readers of the
config, `docs/product.md` and the repository's REVIEW.md to `policy/`; the App's API, its tokens and every read and write
of GitHub to `forge/`; git, launchd, the plugin's installs, Claude and the files setup writes in a checkout to
`host/`; the token caches to `store/`; each write to `ops/`; one module a command in `commands/` and `views/`.

`cli_command` and `UVX`, how a hint names the CLI, stay in the package's `__init__.py`. That file is not part of
the old tree, so the import test lets every layer but `domain` import the two, and their entries of `ALLOWED` go.

### 2. The slices

One row is one pull request and one build issue. "Moved" counts lines lifted, with their parts of `cli.py`;
"new" counts lines written. Both are rough and leave tests out. "174-n" is slice n of spec 174, "the switch" is
shipmill/shipmill#3634.

| # | Slice | Takes from | Criteria | Moved | New | After |
|---|---|---|---|---|---|---|
| 1 | The product and review files | `product.py`, `product_home.py`, `lineedit.py`, `review.py` | S-175-1 to S-175-3 | 1,550 | 250 | this spec |
| 2 | The scripts on a repository's own files | `scripts/`: `specs.py`, `decisions.py`, `test_proof.py`, `failed_tests.py`, `suite_lock.py` | S-175-4 to S-175-6 | 2,450 | 300 | this spec |
| 3 | `state setup` | `state/setup.py`, `label_docs.py` | S-175-7 to S-175-9 | 1,850 | 350 | this spec |
| 4 | `upgrade` and `merge-checks` | `upgrades.py`, `merge_checks.py`, `landing.py`, `deploy_runner.py`; `doctor.py`: the names of the calling workflows | S-175-10 to S-175-13 | 2,650 | 400 | 174-1, 174-2 |
| 5 | The App: its tokens, and a person's login | `app.py`, `app_login.py`, `github_auth.py` | S-175-14 to S-175-16 | 2,550 | 250 | the switch |
| 6 | The plugin, the delivery hook's test and `[agents] verify` | `plugin.py`, `plugin_clean.py`, `hooks.py`, `verify.py`, `command_forms.py` | S-175-17, S-175-18 | 2,550 | 200 | the switch |
| 7 | Connecting a repository | `init.py`, `land_job.py`, `ticks.py`, `app_create.py`, `app_install.py`, `launchd.py` | S-175-19 to S-175-22 | 2,300 | 300 | 4, 5 |
| 8 | `doctor` | `doctor.py`, `agent_as_person.py` | S-175-23 to S-175-25 | 3,100 | 500 | 4, 5, 6, 174-4 |
| 9 | What is left | `ALLOWED`, `config.py`'s and `github.py`'s last v2 callers, `state/triage.py`, `script_commands.py`, `thread_output.py`, `plugin_pin.py`, `bundle.py`; `cli.py`: the CLI without a command | S-175-26 to S-175-30 | 700 | 450 | 7, 8, 174-7 |

That is 9 pull requests, about 19,700 lines moved and 3,000 new, by 9 build sessions, one a slice.

- **At once, before the gate's switch and before 4.4:** 1, 2 and 3, side by side
- **Before the switch too, once 174-1 and 174-2 are in:** 4. It needs the reader of workflow files, and the writer
  that takes a workflow's own token, since `land.yml` runs `upgrade --propose`. It keeps an `ALLOWED` entry for
  `land_job.py` until slice 7
- **What of 1 to 4 the gate runs already:** none of the commands, but some of the code under them. Every tick's
  `state watch` reads specs through `scripts/specs.py` (slice 2), and its sweep proposes upgrades through
  `upgrades.py` (slice 4). The merge gate's `decide classify` calls `review.py` (slice 1), `merge_checks.py` and
  `landing.py` (slice 4). So a fault there reaches every gate with the next release, and the slice is reverted
- **After the switch has held for two days:** 5 and 6, side by side. The switch passes these modules to the new
  tick, and the way back from a wrong gate must not cross them
- **Then:** 7 and 8, side by side; `doctor` keeps an `ALLOWED` entry for what 7 and 174-6 have not moved yet. Last, 9
- **The longest chain** after the switch: 5, 8, 9
- **What they share:** `src/shipmill/cli.py`, `src/shipmill/script_commands.py` and `tests/test_v2_imports.py`, each
  slice its own block. Besides, slice 1 and the switch both change import lines of `product_home.py`. The later
  to merge resolves it. None of 1 to 4 merges between the switch and the end of its two days
- **Slice 5 is on the path of shipmill's own release:** `land` makes its token with that code, and `operate.yml` and
  `move-major-tag.yml` run `app-token`. So it follows spec 174's rule for a live slice: it merges alone, with no
  Release run past its settle job, and the next stable release proves it before another live slice merges. It goes
  before 174-6, which edits `land.py` too

**The real run of each slice:**

| Slice | Run |
|---|---|
| 1 | CI's `product check` and `review check`; an edit of each file in a scratch checkout; one `script pr-gate` |
| 2 | CI's `specs check` and `specs coverage`; `test-proof` on the slice's own pull request; one tick of shipmill's own gate |
| 3 | `state setup` on shipmill/shipmill without `--fix`, and with `--fix` on a repository that lacks a label, once one is being set up |
| 4 | `merge-checks` here; `upgrade --propose` in the next Release run; one `script pr-gate` and one tick of shipmill's own gate |
| 5 | a session's comment and push as the App, the next release's push, and one `app-login` by the maintainer |
| 6 | one tick of shipmill's own gate; `plugin-clean` without `--apply` |
| 7 | `init` in a scratch checkout, linted by CI; `launchd` for shipmill's own gate; `app-create --dry-run` |
| 8 | `doctor` here, and on one repository with releases off |

**What no run proves first:** the click that creates an App, and `init` in a repository with a layout nobody has
tried. A fault there shows when the next repository is connected, and is fixed then.

#### What a slice may edit

The merge gate lets a build change each file this section names by its full path (S-122-7):

- **Deleted in this phase:** `src/shipmill/product.py`, `src/shipmill/product_home.py`, `src/shipmill/lineedit.py`,
  `src/shipmill/review.py`, `src/shipmill/scripts/specs.py`, `src/shipmill/scripts/decisions.py`,
  `src/shipmill/scripts/test_proof.py`, `src/shipmill/scripts/failed_tests.py`, `src/shipmill/scripts/suite_lock.py`,
  `src/shipmill/state/setup.py`, `src/shipmill/label_docs.py`, `src/shipmill/upgrades.py`,
  `src/shipmill/merge_checks.py`, `src/shipmill/landing.py`, `src/shipmill/land_job.py`, `src/shipmill/ticks.py`,
  `src/shipmill/deploy_runner.py`, `src/shipmill/app.py`, `src/shipmill/app_login.py`, `src/shipmill/github_auth.py`,
  `src/shipmill/plugin.py`, `src/shipmill/plugin_clean.py`, `src/shipmill/hooks.py`, `src/shipmill/verify.py`,
  `src/shipmill/command_forms.py`, `src/shipmill/init.py`, `src/shipmill/app_create.py`,
  `src/shipmill/app_install.py`, `src/shipmill/launchd.py`, `src/shipmill/doctor.py`,
  `src/shipmill/agent_as_person.py`, `src/shipmill/state/triage.py`, `src/shipmill/plugin_pin.py`,
  `src/shipmill/bundle.py`, `src/shipmill/thread_output.py`
- **Shared, for a narrow edit:** `src/shipmill/cli.py`, `src/shipmill/script_commands.py`, `src/shipmill/config.py`,
  `src/shipmill/agents.py`, `src/shipmill/github.py`, `src/shipmill/deprecations.py`,
  `src/shipmill/deprecations_report.py`, `src/shipmill/refused.py`, `src/shipmill/label_registry.py`,
  `src/shipmill/item_rules.py`, `src/shipmill/item_facts.py`,
  `src/shipmill/state/watch.py`, `src/shipmill/land.py`, `src/shipmill/operate.py`, `src/shipmill/propose.py`,
  `src/shipmill/downstream.py`, `src/shipmill/scripts/release_ready.py`, `src/shipmill/__init__.py`,
  `src/shipmill/__main__.py`,
  `hooks/delivery.py`, `pyproject.toml`
- **Folders every build issue lists in its `Files:` line, each with its slash:** `tests/`, `docs/`, `skills/`,
  `changelog.d/`, and v2's own packages, `src/shipmill/domain/`, `src/shipmill/ops/`, `src/shipmill/policy/`,
  `src/shipmill/forge/`, `src/shipmill/store/`, `src/shipmill/host/`, `src/shipmill/reconcile/`,
  `src/shipmill/present/`, `src/shipmill/commands/` and `src/shipmill/views/`
- **Under `.github/`, one file:** `.github/workflows/ci.yml`, by slice 7. Its lint step
  imports what `init` writes from three of the old modules. Those import lines change and nothing else (choice 3)

Spec 171 section 6's rules for a shared file hold here. Of its section 7, this phase drops the case list, the list
of fixes with a holder each, and the replay, as spec 174 does.

### 3. What a person or an owner notices

| What | Who notices | Slice |
|---|---|---|
| Off a terminal these commands print v2's JSON, and a refusal as an object, as every moved command does since 4.1. On a terminal they print text | whoever parses their lines in a script of their own. The skills and `hooks/delivery.py` change with the command | all |
| As before: `app-token` prints the bare token, or git's credential lines; `launchd --print` the plist; `review show` Markdown unless `--json` is given; `upgrade --propose` lines, which `land.yml` puts in the run's summary; `test-proof` and `suite-lock` run the command given to them with its own output | nobody | 1, 2, 4, 5, 7 |
| A config that still sets a key shipmill removed (`[notices]`, `[roadmap]`, or `prs`, `notify`, `remind_hours`, `credit`, `state_labels` or `plugin_update` of `[agents]`, or `min_soak_days`) stops the command with the key and the upgrade that takes it out. Today some commands still read past it. The maintainer decided this on 2026-12-16 (the page's answer 6). `shipmill gh`, `pr open` and the merge gate go on reading past it (D-234, spec 171), and `upgrade` and `doctor` run on such a config, to repair it and to name it | an owner who declined those upgrades | each command as it moves, the last ones in 9 |
| `launchd --every`, ignored since spec 138, is refused as an unknown flag. `gate` goes on accepting and ignoring it (D-179, S-138-15), so a job installed before spec 138 keeps running | whoever types it to install a job | 7 |
| In a repository whose workflows pin `@v0`, a shipmill of 1.0.0 or later offers the upgrade `workflows-major`, whose edit turns the pin into `@v1` and writes its local copy of the land job anew where it has one, and `doctor` names the old pin. No release before 1.0.0 offers it | owners, after 4.6 | 4, 8 |

**What doesn't change, and no slice may change:**

- **Rights.** The App's permissions, what a token asks for, the fallback that never happens (D-14), and who may
  write: `state setup --fix` creates labels as the App or as the identity the owner chose, and as the person's own
  login only where the config has no `[agents]`; it turns on deleting merged branches as the person's login, since
  the App has no right to
- **Secrets.** Where keys and tokens lie, their file modes and the names of the environment's variables. shipmill
  still never reads a key's bytes, and prints a token only from `app-token`. Nobody has to log in or create an App
  again
- **Other repositories.** No workflow, label or setting of theirs changes because a slice merges. They get a moved
  command with the release that carries it. `init` writes the same files; which major tag it pins follows the
  running version, so `@v0` until 1.0.0

### 4. Findings and open issues left to this phase

A known fault in a moved command is fixed on the way where that is cheap.

| Point | Where | Why |
|---|---|---|
| #3541, `review check` reads sections by its own rule | 1 | the merge gate's reader exists |
| #2916, `decisions check` passes conflict markers; #3063, `decisions find` misses a path in backticks; the part of #3231 on `decisions find` with no log | 2 | a few lines each |
| #2814, #2905, #2763: `specs contradictions` reads a gate's state file, a shim's flag and a quoted word wrongly; #3263, `test-proof` takes a module named `test_*.py` for a test | 2 | the same function each; the commands are listed by `commands.MOVED` now |
| #3250, setup misses an inline `[changelog]`; C-4, the label blocks' marker | 3 | the one settings reader; the block gets a fence outside `shipmill:` |
| N-2 of #3207, no test that an upgrade issue is written through the cache; R-14, the raw reads of a config | 4 | the move writes that test; `policy.raw` exists |
| O-12, `verify.py`'s `Refusal` | 6 | renamed `HookRefusal` |
| #2717, setup drops the runner chosen for `operate` | 7 | a line of the skill |
| C-3, `agent_as_person.py`'s own regex for a verdict | 8 | the codec says which mark a line claims |
| #3129, two readers of the settings; F-8, the last hand-made `gh` argument lists; #3057, a closed proposal reads as a suspect close | 9 | the last callers go here |
| The part of #3231 on a missing `[changelog] path` at the gate's start | later | a new rule of the gate; `doctor` reports it already |
| #3430, `item_rules.py` reads raw GraphQL nodes, with `classify_open` split into facts and rules; the reads that stand in `ops` | after 1.0.0 | spec 173 left them here. Neither keeps an old module alive or breaks the import test, and the first can change which item the gate hands. #3430 stays open; slice 9 files an issue for the second |
| #3000, #2944, #3083, #2902, #3599 and #3472 | not here | new behaviour, docs, or code that has moved already |

### 5. What is left for 4.6

After slice 9 no command but `deprecations` and `script gh-call` runs from the old tree, and no v2 module imports it
but the entry's fallback for those two. So 4.6 only deletes and releases, by spec 176, which decides how 1.0.0 is cut
and what `v0` and `v1` point at. What this phase leaves it to delete: `src/shipmill/cli.py`,
`src/shipmill/script_commands.py`, the old settings reader with `src/shipmill/policy/legacy.py`, the two commands,
`skills/github-ship-watch/scripts/gh_call.py`, which no other script loads, `src/shipmill/github.py`, about 35 flat
modules that only import names back (1,500 lines), which most old tests still import, `docs/v2-cases/`, and what is
left of `ALLOWED`.

`workflows-major` is built here, since a shipmill of 1.0.0 has to know it. A repository on `@v0` gets the offer from
its gate or from `doctor`: its own release run stays on the last 0.x release, which doesn't have it on offer.

### 6. The choices this spec makes

The first three are the maintainer's. The rest are technical.

1. **Slices 1 to 4 start before the gate's switch, beside 4.4.** Recommended: yes. They wait on nothing the switch
   changes, and the phase ends sooner. Cost: the gate runs some code of 1, 2 and 4 (section 2), so a fault in it
   reaches every gate with the next release, just before the switch, and is reverted. Also up to four more sessions
   at work, and small conflicts in `cli.py`
2. **Slice 5, the App's tokens, merges on the maintainer's word, on a morning.** Recommended: yes. Every gate, every
   session and shipmill's own release write with this code, so a fault stops them all at once. Cost: a wait of up to
   a day or two
3. **Slice 7 changes import lines in `.github/workflows/ci.yml`.** Recommended: yes. The alternative is to keep
   `init.py` alive for CI alone. Cost: this pull request needs the approval any workflow change does
4. Nine pull requests of about 2,500 lines: each is one area with its own files, and most of the lines are lifted
5. `doctor` reads the config as `policy.judged` does (D-234), dropping an unknown key and naming it, so that key is
   one `FAIL` row and every other row still runs
6. `gate` keeps `--every`, where the page's ledger had it removed: an owner's old job would fail on every tick, with
   the reason only in its own log. S-175-22 replaces the half of S-138-15 on `launchd`, and slice 7 changes the setup
   skill's line that says `launchd` accepts the flag

## Acceptance criteria

- S-175-1: `product check` and its nine edits run from `commands/`; an edit leaves every other line of the file as it
  was, and an id once retired is never handed out again
- S-175-2: `review check`, `show`, `add-rule`, `protect`, `set-cap` and `retire` run from `commands/`, and `check`
  reads REVIEW.md's sections by the reader the merge gate uses (#3541)
- S-175-3: after an edit that breaks either file `hooks/delivery.py` exits 2 naming each problem, and a check that
  didn't run, a crash included, is no finding: it exits 1
- S-175-4: `script specs` and `script decisions` run from `commands/` with their exit codes, for CI and for the
  skills' scripts, and `state watch`, the merge gate and `spec open` call their functions in v2's modules
- S-175-5: `decisions check` fails on a git conflict marker, `decisions find` finds a path written in backticks and
  exits 0 with no log, and `specs contradictions` reports none of the inputs of #2814, #2905 and #2763
- S-175-6: `script test-proof`, `script failed-tests` and `script suite-lock` run from `commands/`; `suite-lock` exits
  with its command's code, and `test-proof` reads a module of the package named `test_*.py` as no test (#3263)
- S-175-7: `state setup` runs from `commands/` and reads the config through `policy` alone, an inline `[changelog]`
  table included (#3250)
- S-175-8: `state setup` without `--fix` writes nothing, and with it writes the missing labels, the plugin's lines of
  the repository's Claude settings file and the branch setting, and nothing else
- S-175-9: `state setup --fix` creates labels as the identity `[agents]` names, as the person's login only with no
  `[agents]`, and writes nothing when `[agents]` names no identity
- S-175-10: `upgrade` runs from `commands/`; its list, `--apply` and `--propose` work on a config that `policy.load`
  refuses for a removed key, and `--propose` prints lines
- S-175-11: an upgrade issue that `upgrade --propose` writes shows in the item cache's rows (#3207, N-2)
- S-175-12: `workflows-major` is offered only by a shipmill whose major version is above the one a caller workflow
  pins; its edit changes the `uses:` lines of shipmill's own workflows, writes the local copy of the land job
  (spec 121) anew from the running version's `land.yml` where the repository calls it, and changes nothing else
- S-175-13: `merge-checks` runs from `commands/`, and one module of v2 reads the rules of a branch for it, for
  `decide classify` and for `doctor`
- S-175-14: `app-token` runs from `commands/` and prints the token alone, or git's credential lines, on stdout; every
  failure exits 2 with nothing on stdout, and none falls back to another identity (D-14)
- S-175-15: no output, error text, ledger line or argument of a process holds a token or a key, and each file that
  holds a token is made with mode 0600
- S-175-16: the `gh` helper that `app.py` writes starts the budget from `shipmill.forge.budget`, not from the old
  `shipmill.github_budget`, and a test that starts the helper as a process sees the stand-in `gh` called; `app-login` and `app-logout` run from `commands/`, and a login
  stored before the move is still read
- S-175-17: the checks of the plugin and `[agents] verify` run from v2's modules for the gate's tick and for
  `doctor`, and the delivery hook's for `doctor` alone, since the gate runs none (D-244)
- S-175-18: `plugin-clean` runs from `commands/`, and changes nothing without `--apply`, off a terminal, or with no
  user-scope install
- S-175-19: `init`, with `--caller`, `--operate` and `--downstream`, runs from `commands/`, overwrites no file without
  `--force`, and CI lints every workflow it writes
- S-175-20: the workflows `init` writes pin the major tag of the running version: `@v0` for any 0.x, `@v1` for 1.x
- S-175-21: `app-create` and `app-install` run from `commands/`; the key is saved with mode 0600 before anything else
  is asked, `--dry-run` creates nothing, and off a terminal a missing answer is a refusal that names its flag
- S-175-22: `launchd` runs from `commands/`, writes, prints or removes one repository's job through an operation; it
  refuses `--every`, which `gate` still accepts and ignores
- S-175-23: `doctor` runs from `commands/`; its result is a list of rows, each with a status, a name and a detail, and
  it exits 1 exactly when a row is `FAIL`
- S-175-24: a removed key in the config is one `FAIL` row that names its upgrade, and the other rows are still there
- S-175-25: `doctor` writes nothing on GitHub, in the checkout or in the gate's state folder
- S-175-26: (since #3729 `deprecations`, `script gh-call` and `ALLOWED` are gone, S-176-5 and S-176-6) `commands.MOVED` holds every command but `deprecations` and `script gh-call`, and `ALLOWED` has no entry
  but those of `commands/entry.py` and `policy/legacy.py`
- S-175-27: no v2 module calls the old settings reader, and each command reads the config through `policy.load`,
  `policy.judged` or `policy.raw`. `shipmill gh`, the writes' identity and the reads' come from the
  `[agents]` table, by one function of `policy` over `policy.raw`, and `[product]`, and from no other: a removed key of
  `[agents]` is read past and named; a key no release knew, a malformed value of a known key, or a file that isn't
  valid TOML refuses the write with exit 2. A read goes on past an unknown key of `[agents]` and says so (D-247). A gate with `--refresh` whose
  config can't be read refreshes its checkout once and reads it again, unless a session is live or the checkout can't
  be moved, which it says, so the first tick after the fix is merged runs
- S-175-28: a release proposal that shipmill's own workflow closed reads as no suspect close (#3057)
- S-175-29: `shipmill` with `--help`, `--version`, `--repo PATH` before a command, no command, an unknown command and
  the dropped `queue` is answered by `commands/entry.py`, as is `python -m shipmill`, without importing `cli.py`
- S-175-30: `docs/v2-architecture.md` states the phase's measured pull requests and lines

## Out of scope

- The release workflows' commands (spec 174), the gate's tick (spec 173), and 4.6 (spec 176), the release of 1.0.0
  included
- The delivery hook's own rules, `hooks/delivery.py`, but for how it reads the two checks
- The setup skill's steps and questions, but for the lines that call a moved command
- Any new check of `doctor` or `state setup`, and joining the two into one command
- What section 4 marks "later", "after 1.0.0" or "not here"

## Decisions relied on

- D-4
- D-5
- D-14
- D-39
- D-50
- D-54
- D-90
- D-98
- D-179
- D-185
- D-205
- D-208
- D-220
- D-224
- D-226
- D-234
- D-237
- D-247

## Issues

- shipmill/shipmill#3703: S-175-1, S-175-2, S-175-3
- shipmill/shipmill#3704: S-175-4, S-175-5, S-175-6
- shipmill/shipmill#3706: S-175-7, S-175-8, S-175-9
- shipmill/shipmill#3707: S-175-10, S-175-11, S-175-12, S-175-13
- shipmill/shipmill#3708: S-175-14, S-175-15, S-175-16
- shipmill/shipmill#3709: S-175-17, S-175-18
- shipmill/shipmill#3710: S-175-19, S-175-20, S-175-21, S-175-22
- shipmill/shipmill#3711: S-175-23, S-175-24, S-175-25
- shipmill/shipmill#3712: S-175-26, S-175-27, S-175-28, S-175-29, S-175-30

## Verification

Checked on the head of shipmill/shipmill#3752 with the pull request that adds this section on top: every
test file named below ran and passed. Each line gives the pull request that built it, and shipmill/shipmill#3712 is the
last slice's issue, whose pull request holds this section.

- S-175-1: shipmill/shipmill#3715: `tests/test_s175_line_files.py`: every edit leaves the other lines as they were,
  and a retired id is not handed out again, holds
- S-175-2: shipmill/shipmill#3715: `tests/test_s175_line_files.py`: `review check`, the merge gate and `decide
  classify` read the same areas, holds
- S-175-3: shipmill/shipmill#3715: `tests/test_s175_line_files.py` and `tests/test_delivery_hooks.py`: a broken file
  exits 2 naming each problem, a crash exits 1, holds
- S-175-4: shipmill/shipmill#3713: `tests/test_s175_repo_scripts.py`: both scripts exit by their answer, and `spec
  open` and `state watch` read the checks in their own process, holds
- S-175-5: shipmill/shipmill#3713: `tests/test_s175_repo_scripts.py`: a conflict marker fails, a path in backticks
  is found, no log exits 0, and the three inputs give no finding, holds
- S-175-6: shipmill/shipmill#3713: `tests/test_s175_repo_scripts.py`: `suite-lock` exits with its command's code,
  and a package module named `test_*.py` is no test, holds
- S-175-7: shipmill/shipmill#3717: `tests/test_s175_setup.py`: every form of the `[changelog]` table is read, and a
  config `policy` refuses stops the command before a write, holds
- S-175-8: shipmill/shipmill#3717: `tests/test_s175_setup.py`: nothing is written without `--fix`, and with it the
  three things alone, holds
- S-175-9: shipmill/shipmill#3717: `tests/test_s175_setup.py`: an App without its key never falls back to the
  person, and no identity means no write, holds
- S-175-10: shipmill/shipmill#3736: `tests/test_s175_upgrade.py`: a config with a removed key is listed and edited,
  and `--propose` prints lines, holds
- S-175-11: shipmill/shipmill#3736: `tests/test_s175_upgrade.py`: the proposed issue is in the item cache's rows,
  holds
- S-175-12: shipmill/shipmill#3736: `tests/test_s175_upgrade.py`: only a major above the pin offers it, and the edit
  changes shipmill's `uses:` lines and the local land job alone, holds
- S-175-13: shipmill/shipmill#3736: `tests/test_s175_merge_checks.py`: the one reader of a branch's rules has the
  three callers, holds
- S-175-14: shipmill/shipmill#3735: `tests/test_s175_app.py`: the token alone or git's lines on stdout, and nothing
  on stdout at a failure, holds
- S-175-15: shipmill/shipmill#3735: `tests/test_s175_app.py`: no token in an output, an argument, a ledger line or a
  result's repr, and each file made 0600, holds
- S-175-16: shipmill/shipmill#3735: `tests/test_s175_app.py`: the helper, started as a process, calls the stand-in
  `gh` through `shipmill.forge.budget`, and an older login is still read, holds
- S-175-17: shipmill/shipmill#3728: `tests/test_s175_plugin_checks.py`: the tick and `doctor` take the checks from
  v2, and the old modules are gone, holds
- S-175-18: shipmill/shipmill#3728: `tests/test_plugin_clean.py`: nothing changes without `--apply`, off a terminal,
  or with no user-scope install, holds
- S-175-19: shipmill/shipmill#3746: `tests/test_s175_connect.py`: no form overwrites a file without `--force`, and
  actionlint accepts every workflow written, holds
- S-175-20: shipmill/shipmill#3746: `tests/test_s175_connect.py`: every workflow pins the running version's major
  tag, holds
- S-175-21: shipmill/shipmill#3746: `tests/test_s175_connect.py`: the key is on disk with mode 0600 before the
  install is asked for, and a missing answer names its flag, holds
- S-175-22: shipmill/shipmill#3746: `tests/test_s175_connect.py` and `tests/test_launchd_precheck.py`: one
  repository's job is written, printed or removed, and `--every` is refused, holds
- S-175-23: shipmill/shipmill#3752: `tests/test_s175_doctor.py`: every row has its three fields, and exit 1 comes
  from a `FAIL` alone, holds
- S-175-24: shipmill/shipmill#3752: `tests/test_s175_doctor.py`: the removed key is one `FAIL` row beside every
  other row, holds
- S-175-25: shipmill/shipmill#3752: `tests/test_s175_doctor.py` and `tests/test_doctor_product.py`: nothing is
  written in the three places, holds
- S-175-26: shipmill/shipmill#3712: `tests/test_v2_imports.py`: `commands.MOVED` lacks the two commands alone, and
  `ALLOWED` holds two entries, holds
- S-175-27: shipmill/shipmill#3712: `tests/test_v2_imports.py`: no v2 module calls a settings type's own `load` or
  `parse`. `shipmill gh` and the writes read `[agents]` and `[product]` alone, removed keys read past and unknown ones refused by a write, so a
  broken table elsewhere stops no write (`tests/test_agents_alone.py`) and changes no reads' identity
  (`tests/test_gate_reads_as.py`); the merge gate they ask reads `policy.judged`. `tests/test_s173_command.py` runs
  a refreshing gate whose config's fix is merged: the next tick launches, and none moves a checkout under a live
  session, holds
- S-175-28: shipmill/shipmill#3712: `tests/test_triage_state.py`: a proposal the release workflow closed is no
  suspect close, holds
- S-175-29: shipmill/shipmill#3712: `tests/test_v2_routing.py`: the console script and `python -m shipmill` give the
  same answers, `shipmill.cli` never loaded, holds
- S-175-30: shipmill/shipmill#3712: `tests/test_v2_imports.py` and section 5 of `docs/v2-architecture.md`: the row
  of the eight pull requests, holds
