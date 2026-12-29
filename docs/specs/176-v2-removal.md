# S-176: v2 phase 4.6, removal: the old tree goes in ordinary releases, then 1.0.0 moves the major tag

status: approved
serves: G-23, G-15

## Problem

shipmill/shipmill#3689, part of #2646. When phases 4.4 (spec 174) and 4.5 (spec 175) are done, no command that
stays runs from the old tree, but the tree is still there, and shipmill is still 0.x. `docs/v2-architecture.md`
section 4.6 deletes it in one pull request and releases that as 1.0.0. It leaves three things open:

- The release lane can't reach 1.0.0. Before 1.0 a breaking change moves the minor (`docs/release-lanes.md`,
  Versions), so whatever the changelog says, the version after 0.420.0 is 0.421.0
- A repository whose workflows pin `@v0` stays there until its owner acts, and its own release run can't tell them
- A version on PyPI can't be replaced, and the deletion would be tried for the first time in the one release that
  can't be taken back

## Behaviour

The maintainer's rule for v2 since 2026-12-26 holds: nothing is compared with the old code; it runs live and is
fixed. No feature, flag, command or config key is added.

**The old tree goes first, in ordinary 0.x releases. 1.0.0 follows once they have held, and carries the change of
the major tag and nothing else that runs.** So the deletion can still be reverted by an ordinary release, and 1.0.0
is code that has already been running.

### 1. What is deleted

| What | Lines, about | Slice |
|---|---|---|
| The case lists, `docs/v2-cases/`, and `tests/test_v2_cases.py` that checks them | 8,800 | 1 |
| The flat modules of `src/shipmill/` that only import names back, such as `errors.py` and `model.py`, about 35 | 1,300 | 2 |
| `src/shipmill/cli.py`, `src/shipmill/script_commands.py`, and what 4.4 and 4.5 leave of `src/shipmill/github.py` | 3,000 | 3 |
| The old settings reader: `config.py`, `agents.py`, `refused.py`, and `src/shipmill/policy/legacy.py`; the settings' fields for removed keys that it alone filled | 1,000 | 3 |
| `shipmill deprecations`, with `deprecations.py` and `deprecations_report.py` | 550 | 3 |
| `script gh-call`, with `src/shipmill/scripts/gh_call.py` and `skills/github-ship-watch/scripts/gh_call.py`, which no script loads any more | 70 | 3 |
| `ALLOWED` in `tests/test_v2_imports.py`, and `docs/v2-lift-findings.md` | 900 | 3 |

**Kept:** the rest of `tests/test_v2_imports.py`, which are the layers' rules; tests that hold v2's output by a
recorded answer; `shipmill.cli_command` and `UVX` in the package's `__init__.py` (spec 175); the readers' refusal of
records from before spec 160 (C-9, R-17).

**A module with code of its own that something still calls isn't deleted here.** It was missed by the phase that
owns its last caller, and it moves in a pull request of its own first.

**How a deletion is known to be safe.** CI is green, and that says two things: `mypy` in strict mode finds every
import of a missing module in `src/`, `tests/` and `hooks/`, inside functions too, and the tests pass. `mypy` doesn't
read `skills/`, and nowhere sees a module named in a string. Three such names today:

- `src/shipmill/forge/budget.py` starts `python -m shipmill.github_budget`, a module that only imports names back.
  Without it the wait for GitHub's limit would fail in every session, with CI green
- `python -m shipmill.label_registry docs` is the command that writes the docs' label tables
- `src/shipmill/state/setup.py` imports `shipmill.state.watch` by its name, until spec 175 moves it

So slices 2 and 3 also search for each deleted module's name, dotted and as a path, in `src/`, `skills/`, `hooks/`,
`.github/`, `hatch_build.py` and `pyproject.toml`, and a test holds that every `shipmill.<module>` named in a string
there exists.

### 2. The slices

One row is one pull request and one build issue. "174-n" and "175-n" are slices of those specs, "173-22" is
shipmill/shipmill#3638.

| # | Slice | Criteria | Deleted | New | After | Sessions |
|---|---|---|---|---|---|---|
| 1 | The case lists | S-176-1 | 8,800 | 0 | 173-22 | under 1 |
| 2 | The modules that import names back: every importer names v2's module | S-176-2, S-176-3 | 1,300, and import lines in about 530 test files | 100 | 174-7, 175-9 | 1 |
| 3 | The old CLI, the old settings reader, `github.py`, the two commands, `ALLOWED`, and the docs that name old modules | S-176-4 to S-176-8 | 5,500, and their tests | 300 | 2 | 1 to 2 |
| 4 | The major tag: `@v1` in the workflows and docs, the changelog's `### Breaking` entry, PyPI's status line | S-176-9, S-176-10 | 0 | 150 | 3 held for two days | under 1 |

That is 4 pull requests and three to four sessions, one after another.

- **Before 4.4 and 4.5 end:** slice 1 alone. 4.4 and 4.5 add no case list, and 4.3's last slice is the last reader
- **Slice 2 is made by a script** that finds where each name is declared, since 532 of the 810 test files import a
  module this phase deletes, nearly all of them the import-back ones. It is run again on a fresh `main` rather than
  rebased, and merges with no other build in flight
- **Slices 1 to 3 release as any change does**, slice 3 under `### Removed`. Slices 2 and 3 each have a real run: the
  next stable release of shipmill, then, on that version, one tick of its gate and one session's comment and push.
  Slice 3 merges only after slice 2's run
- **Last:** slice 4 and the release of 1.0.0, with a hold between them so that nothing else merges (section 3)

**What slice 3 does to the docs.** 181 of the 237 "Applies to" lines in `docs/decisions.md` name a file that is gone
or goes, so the check of a change against the decisions it touches misses them. Each such path becomes the path the
code moved to; the rules' texts stay. One new decision supersedes D-63 and D-64 as a whole, which D-220 superseded
for `policy/` alone. `docs/foundation.md`, `docs/domain-inventory.md`, `docs/state-model.md`,
`docs/structure-reads.md`, `docs/flow.md`, `docs/gate-walk.md`, `docs/retry-policy.md` and `docs/release-lanes.md` name v2's modules, and the
last loses its part on `shipmill deprecations`. Older specs stay as they are (D-226).

#### What a slice may edit

The merge gate lets a build change each file this section names by its full path (S-122-7):

- **Deleted:** the files of section 1, and every flat module that 4.4 and 4.5 leave in `src/shipmill/`,
  `src/shipmill/scripts/` and `src/shipmill/state/`
- **Edited:** `src/shipmill/__init__.py`, `src/shipmill/__main__.py`, `hatch_build.py`, `pyproject.toml`,
  `README.md`, `CLAUDE.md`, `hooks/delivery.py`
- **Under `.github/`, by slice 4 alone:** `.github/workflows/prepare.yml`, `.github/workflows/land.yml`,
  `.github/workflows/operate.yml`, `.github/workflows/downstream.yml` and the comments of
  `.github/workflows/move-major-tag.yml` and `.github/shipmill.toml`
- **Folders every build issue lists in its `Files:` line, each with its slash:** `src/shipmill/`, `tests/`, `docs/`,
  `skills/`, `changelog.d/`

### 3. The release of 1.0.0

**How the lane reaches it.** The planner takes the higher of two versions: the last stable one bumped by the
changelog, and the series of an open pre-release tag. So a tag `v1.0.0rc1` makes the next stable release 1.0.0. No
workflow starts on a tag, so it publishes nothing. This was run against today's planner:

| Pending changelog entries | Tag `v1.0.0rc1` | Who starts the lane | What happens |
|---|---|---|---|
| `### Fixed` only | yes | a merge | **1.0.0 is released at once** |
| with `### Breaking` | no | the maintainer | 0.(N+1).0 is released, with `v0` on it |
| with `### Breaking` | yes | a merge, or the App | nothing: it waits for a person |
| with `### Breaking` | yes | the maintainer | 1.0.0 is released |

The first two rows are the traps. The tag must come after slice 4's `### Breaking` entry is on `main`, and the start
after the tag.

**The steps.** The stable lane releases `main`'s head as it is when the lane starts, and the gate goes on merging
by itself. So an open `shipmill-hold` issue keeps `main` still while the checks run: under it no session merges and
no lane releases (D-8, D-15), a hand start and its dry run included.

1. **The maintainer gives the word for 1.0.0.** Approving this spec isn't that word
2. Slice 4 merges, with his approval of its workflow files. The Release run it starts proposes 0.(N+1).0 and
   releases nothing
3. A session opens the hold at once, and not before, since it would stop slice 4 too. Then it checks `main`'s head
   by section 4, and writes the commit and the result on the slice's issue
4. The maintainer pushes the tag on that commit: `git tag v1.0.0rc1 <commit> && git push origin v1.0.0rc1`
5. The session closes the hold, and the maintainer starts the Release workflow with lane `stable` and
   `dry-run: true`. The session reads the lane, the version, the base commit and the diff it shows
6. If `main`'s head is still the checked commit, the maintainer starts the workflow again with `dry-run: false`. It
   cuts 1.0.0, runs CI on that commit, tags it, publishes to PyPI, and then `move-major-tag.yml` creates `v1` and
   points the marketplace at `v1.0.0`. While its CI runs, the session reads the base commit once more, and the run is
   cancelled if it isn't the checked one

If anything else reached `main` after slice 4, the release waits: go back as section 4 says, let an ordinary 0.x
release carry the rest, and begin again at step 2. Only a person can do 4 to 6: the App can't start a breaking
release (D-39).

**What the version changes in the policy.** Nothing in `.github/shipmill.toml`. But from 1.0.0 on a `### Breaking`
entry gives 2.0.0 and a new tag `v2`, and every caller has to move again. Until now it cost a minor version. A
hotfix is a patch on its series, as before.

**What an owner notices:**

| Who | What happens at 1.0.0 | What they do |
|---|---|---|
| Uses the plugin, a gate or both | the plugin updates itself to 1.0.0, or by hand where `autoUpdate` is off; its skills, hooks and gate run 1.0.0 | nothing |
| Workflows pin `@v0` | nothing. `v0` stays on the last 0.x release for good, a later hotfix of 0.x included, since `move-major-tag.yml` moves nothing for an older series | change `@v0` to `@v1`. The gate offers it as the upgrade issue `workflows-major`, and `doctor` names it (spec 175). With neither, the release's notes are all they get: their own release run stays on 0.x and can't know |
| Has a local copy of `land.yml` (spec 121) | the same; the copy's `tool` default names `@v0` too | refresh the copy together with the pins, which `workflows-major` does. With the pins alone, `prepare` would run 1.x and `land` 0.x |
| Has a gate's launchd job installed long ago to run from `@v0` | the job starts from the last 0.x for good, and each tick still switches to the plugin's version (D-164) | nothing at once; `doctor` names the job, and `shipmill launchd` writes it anew |
| Sets `tool:` to a version | nothing | raise it together with the pins |
| Still has a removed config key | nothing new: it is an error since the 0.x release that moved the command (spec 175, section 3), with the key and its upgrade named | `shipmill upgrade --apply <id>`, or delete the key |
| Runs `shipmill deprecations` or `script gh-call` | an unknown command since slice 3's release | nothing: no key is deprecated any more |

The `### Breaking` entry says the second to fourth rows, and the removals since the last look at them, in one place.

**The gates on the maintainer's Mac need no stop.** The rule from the switch (spec 173) is that no two gates work at
once. There the two versions were two programs. Here the gate's code, its state files and what it writes are the same
in the last 0.x release and in 1.0.0. The plugin is one install for the whole Mac, and each tick runs the installed
version (D-164), so the gates change over at their next tick, as at every release. The same holds for slice 3: it
deletes nothing the gate runs. If slice 3 or 4 turns out to change a file of the gate's tick, the stop of spec 173
section 3 applies to its release.

### 4. What is checked before 1.0.0, and the way back

Once step 6 has pushed the tag `v1.0.0` nothing can be taken back whole, and `publish.yml` tries the wheel only after
that. So step 3 checks, on `main`'s head under the hold:

- CI is green on it, and slice 3's release has held for two days: a stable release after it, the gates ticking, and
  no open `release-blocker` issue but the one opened before slice 4 merged, which closes once `v1.0.0rc1` is pushed and
  before the dry run, and no open `shipmill-hold` issue but the one of step 3
- the wheel built from it, installed in an empty environment, answers `--version` and `--help`, loads every command,
  and runs `status` and `items show` on shipmill/shipmill
- outside `docs/`, `tests/` and `changelog.d/`, the commit differs from the last release only in what slice 4 changed
  and the marketplace's `ref`. Workflows, hooks, skills and `.claude-plugin` are checked: the plugin installs the
  repository at the tag, and callers run its workflows
- PyPI has no 1.0.0 (it had none of 1.x on 2026-12-26), and there is no tag `v1.0.0` or `v1`

| What goes wrong | The way back |
|---|---|
| Before step 6 | **first** delete the tag `v1.0.0rc1`, then close the hold, which would stop the revert too, and revert slice 4. With the tag still there the revert takes the `### Breaking` entry away, and the next merge releases 1.0.0 at once |
| The release stops part way | spec 174 section 3 |
| 1.0.0 is out and has a fault | fix it and release 1.0.1, which `v1` and the marketplace follow. There is no going back to 0.x on the lane, since the next version counts from 1.0.0 |
| The fault can't wait for 1.0.1 | the marketplace's `ref` goes back to the last 0.x tag by a pull request, and the maintainer updates the plugin, with all gates stopped meanwhile. A repository on `@v1` pins `@v0` again. The maintainer may yank 1.0.0 on PyPI, which hides it from new installs and leaves the exact pin working |

Since 1.0.0 runs the code of the last 0.x release, a fault that is new in it can only be in the tag and the workflows'
defaults.

### 5. What closes v2

After 1.0.0 is out, one session that built none of it checks, by reading and by running, and files what fails:

1. `src/shipmill/` holds v2's packages, `__init__.py` and `__main__.py`, and no other module
2. #2735, the check of #2646: one declaration for each concept, and one answer from `items show` and the gate
3. The page's table of decisions: each kept rule names a place in v2 that exists
4. One repository moved from `@v0` to `@v1` and released

Then `docs/v2-architecture.md` keeps sections 2, 3 and the appendix as the description of shipmill's architecture, with
the measured size; its migration parts go, and stay in git. #2646 closes. The freeze on new features ends.

**Promised by the page and not done**, each an issue of its own, none in the way of 1.0.0:

| Promise | What is left |
|---|---|
| The v2 tree is about half the old one | not reached: a moved command came out as long as before. The final measure is stated, and nothing is cut for it |
| `domain` reads no GitHub shapes | #3430: `item_rules.py` reads raw GraphQL nodes |
| An operation only reads through protocols | reads that stand in `ops`; 175-9 files the issue |
| `re` only in a short list, processes only in `host` | the two lists in `tests/test_v2_imports.py` remain and only shrink |
| The redesign of the release workflows' own jobs | "a later spec, if any"; no issue until someone needs it |

### 6. The choices this spec makes

The first five are the maintainer's. The rest are technical.

1. **The old tree goes in an ordinary 0.x release, and 1.0.0 follows two days later at the earliest.** This changes the
   page's answer 7, which had the deletion itself be 1.0.0. Recommended: yes. A release that can't be replaced should
   hold nothing new. Cost: two or more days
2. **The version is 1.0.0, cut by hand through the tag `v1.0.0rc1`.** Recommended: yes. The alternative is a rule or key
   in the planner for one use. PyPI's page then says `Production/Stable` in place of `Alpha`. Cost: the maintainer
   pushes one tag and starts two runs, and from then on every breaking change is a new major version
3. **`v0` stays on the last 0.x release for good, and `v1` is new.** Recommended: yes. Moving `v0` to 1.x would change
   other repositories' releases without their owners. Cost: whoever stays on `@v0` gets no fix any more, and an owner
   with no gate and no `doctor` run learns of it from the release's notes alone
4. **`shipmill deprecations` goes, and with it the promise that a config that loaded keeps loading (D-63, D-64).**
   Recommended: yes, as the page's answer 6 says. Cost: from here on a removed key needs a new major version
5. **The gates aren't stopped for 1.0.0** (section 3). Recommended: yes. Cost: for a few minutes some gates run the last
   0.x version and others 1.0.0, both with the same gate code
6. Four pull requests: slice 2 is wide and dull, slice 3 is small and needs reading, and 1.0.0 stands alone

## Acceptance criteria

- S-176-1: `docs/v2-cases/` and `tests/test_v2_cases.py` are gone, and nothing in `src/`, `tests/` or `skills/` names
  them
- S-176-2: no module of `src/shipmill/` outside v2's packages only imports names back, and every importer, tests
  included, names the module that declares the name
- S-176-3: a test fails when a string in `src/`, `skills/`, `hooks/`, `.github/`, `hatch_build.py` or `pyproject.toml`
  names a module `shipmill.<module>` that doesn't exist, and the wait for GitHub's limit starts v2's module
- S-176-4: `src/shipmill/` holds v2's packages, `__init__.py`, `__main__.py` and `py.typed`, and a test fails on any
  other module there
- S-176-5: `commands/entry.py` hands nothing on, and `deprecations` and `script gh-call` are refused as unknown commands,
  with exit 2 and no write
- S-176-6: the import test holds the layers' rules with no list of allowed old modules
- S-176-7: a config key no parser of `policy/` declares is an error or is dropped and named, as D-234 says for each
  command, and no code reads a removed key but the upgrades that take it out
- S-176-8: a decision supersedes D-63 and D-64, and a test fails when an "Applies to" line of a decision that stands
  names a file under `src/shipmill/` that doesn't exist
- S-176-9: the `tool` defaults of `prepare.yml`, `land.yml`, `operate.yml` and `downstream.yml` name `@v1`, and no page
  of `docs/` outside the specs, decisions, design notes and postmortems tells a reader to pin `@v0`, but to say that it
  stays on 0.x
- S-176-10: the changelog's `### Breaking` entry names the move from `@v0` to `@v1`, the local land job, the removed
  config keys and the removed commands
- S-176-11: PyPI serves 1.0.0, `v1` and the marketplace name it, and `v0` names the last 0.x release
- S-176-12: section 5's check has run, each failure has an issue, and `docs/v2-architecture.md` states v2's measured size
  and names no phase as still to come

## Out of scope

- Moving anything that must live on: 4.4 and 4.5
- The golden files and the old gate's tests: spec 173, slice 22
- The upgrade `workflows-major`, the pin `init` writes, and `doctor`'s row on an old pin: spec 175
- A long-lived 0.x line with fixes of its own
- Everything the freeze held back, which starts after 1.0.0

## Decisions relied on

- D-5
- D-8
- D-15
- D-39
- D-50
- D-249 (supersedes D-63)
- D-250 (supersedes D-64)
- D-78
- D-164
- D-220
- D-226
- D-234

## Issues

- shipmill/shipmill#3726: S-176-1
- shipmill/shipmill#3727: S-176-2, S-176-3
- shipmill/shipmill#3729: S-176-4, S-176-5, S-176-6, S-176-7, S-176-8
- shipmill/shipmill#3731: S-176-9, S-176-10, S-176-11, S-176-12

## Verification
