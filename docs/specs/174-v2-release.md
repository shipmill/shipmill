# S-174: v2 phase 4.4, the release commands: moved one at a time, each proved on replayed releases and then by a real one

status: approved
serves: G-23, G-15

## Problem

shipmill/shipmill#3669, part of #2646. The commands the release workflows run still live in the old
modules: about 7,000 lines in `src/shipmill/`, with their parts of `src/shipmill/cli.py` and
`src/shipmill/github.py`. `docs/v2-architecture.md` section 4.4 says they move last and that each move is
proved by a dev-lane release. shipmill has no dev lane: `.github/shipmill.toml` has `stable` and `hotfix`.

What makes this phase risky:

- `.github/workflows/release.yml` sets `tool: "."`, so shipmill's next release runs whatever `main` holds.
  A broken move stops the releases that would carry its repair
- `land` writes in public and in order: `main`, the tag, the GitHub release, PyPI, `v0`. If it stops
  part way, no later run finishes the release
- other repositories run the same commands from `@v0`, on lanes shipmill never uses: rc, dev, promotion,
  proposals, veto windows, hotfixes. No release of shipmill shows that those still work

## Behaviour

Every command keeps its name, flags, printed text, exit codes, the keys it writes to `--github-output`,
and what it writes on GitHub and in git. No feature, flag, command or config key is added. Section 5 names
the only two changes of behaviour, both fixes, made after every move.

Adds: nothing a user sees.

### 1. What moves

Measured at `a84ef6a86`. "Path" says whether shipmill's own stable release runs the command.

| Command | Old home | Called by | Writes | Path |
|---|---|---|---|---|
| `settle-minutes` | `cli.py` | `prepare.yml`, job `settle` | nothing | yes |
| `plan` | `planner.py`, `veto.py`, `milestones.py` | `prepare.yml`, job `prepare`; `state watch` | nothing | yes |
| `prepare` | `land.py`, `stamp.py`, `changelog.py`, `fragments.py` | `prepare.yml`, job `prepare` | the work branch | yes |
| `propose` | `propose.py`, `release_marks.py` | `prepare.yml`, job `propose` | one issue a lane | a breaking change only |
| `land` | `land.py`, `stamp.py` | `land.yml`, job `land` | the branch, the tag, the release, workflow starts | yes |
| `close-proposal` | `propose.py` | `land.yml` | closes the proposal | yes |
| `cleanup` | `land.py` | `land.yml` | deletes the work branch | yes |
| `close-milestone` | `land.py` | `land.yml` | milestones and their issues | ends at once: no lane sets it |
| `operate` | `operate.py` | `operate.yml`, every 10 minutes | deployment statuses, incidents, proposals, rollbacks | beside it |
| `downstream start`, `downstream collect` | `downstream.py` | `downstream.yml` | checks, workflow starts | no |
| `sync`, `notes` | `stamp.py` | a person; `land` calls the functions | files of the checkout | the functions |
| `milestones` | `planner.py`, `milestones.py` | `state watch` | nothing | no |
| `ruleset` | `ruleset.py` | a person | nothing | no |
| `script changelog-guard`, `script release-ready` | `scripts/` | the landing skill | `changelog-guard` edits the changelog | no |

This corrects the page's list in three points:

- **`health` is no command.** The health probe is part of `operate`
- **`upgrade` moves in 4.5.** Its catalogue, `src/shipmill/upgrades.py`, is shared with `init`, `doctor`
  and `status`, and `ALLOWED` already marks it for 4.5. `land.yml` runs it in a job of its own after the
  release, so it stops no release. Spec 171's table had it in 4.4
- **`milestones`, `ruleset` and the two scripts were missing.** Specs 169 and 171 left them to this phase

**Where the code goes**, by the page's layers and D-237: the rules for versions, changelog text, notes,
proposals and what a plan decides to `domain/release/`; the plan and a pass of `operate` to `reconcile/`;
each write to `ops/`; git and the files of a checkout to `host/`; the reads and writes of GitHub, PyPI and
a health address to `forge/`; one module a command in `commands/` and `views/`.

**What they print stays as it is, off a terminal too.** The workflows read it: `minutes="$(…)"` takes a
bare number, `land.yml` searches `land`'s answer for `"tag": ""`, and `tee` puts the rest in the run's
summary. So these commands don't follow v2's rule of JSON off a terminal, and a refusal stays one
`shipmill: …` line on stderr with exit 2. On stdout it would end up inside the number or the summary. The
frame gets both forms in phase 4.3, for `gate` (#3634); this phase uses them and adds none.

### 2. How a move is proved

Four steps. The first two run in CI before the merge, the last two after it.

1. **Cases and fresh tests**, as in spec 171 section 7: a list in `docs/v2-cases/`, the lost-fixes list,
   and the rules tested on plain data
2. **Replayed releases**, which slice 1 builds. Each command runs against a local copy of a repository as
   `origin`, with a stand-in for `gh` that answers from a recording and keeps each write. Nothing
   reaches GitHub. Two sets of cases:
   - **shipmill's own releases.** The history already holds the right answer: replaying `plan` and `prepare`
     on the commit a release was cut from must give that release's commit. `prepare` was tried by hand for
     this spec with the published 0.417.0 on 13 releases, 0.392.0 to 0.417.0: all 13 trees were identical, in
     under 20 seconds. `plan` and `land` were tried on 0.417.0 alone: the same version, the same tag and the
     five expected calls. Git doesn't hold which holds, blockers and milestones were open on that day, so
     what the stand-in answers `plan` about them is made up to say that none was. The made-up repositories
     below test those rules
   - **the lanes shipmill doesn't use.** Small made-up repositories, with what the last published release
     did recorded as golden files: rc, dev, promotion, both hotfix forms, a proposal, a hold, a blocker, a
     veto window, a breaking change, a milestone, and each way `land` can stop part way
3. **A dry run in Actions**, for `plan` and `prepare`: the Release workflow with `dry-run: true`, which
   exists today. It runs both on GitHub's machine and writes nothing
4. **The next real release.** It runs the moved command, since `tool: "."` reads `main`. The slice is done
   when that release is on PyPI, `v0` points to it, and `main`, the tag and the notes are as expected.
   Until then no other slice marked "live" in section 4 merges

`operate` is on no release's path: in step 4's place it has its next scheduled passes, ten minutes apart.

| What differs in a replay | Verdict |
|---|---|
| A file, commit, tag, note, printed line, output key, exit code or write to GitHub | the move is wrong, even where the old answer looks wrong: that gets an issue |
| Fewer reads of GitHub, or another order of them | allowed, and listed in the pull request |
| More reads of GitHub | the move is wrong |

**What this doesn't prove.** `land` pushes `main` as the release App, past the branch's rules. A local
`origin` has no such rules, so only tests with fakes and the real release cover that push. The other lanes'
first real run is in somebody else's repository (section 6).

**The other ways, and why not:**

| Way | Why not |
|---|---|
| Add a dev lane for this phase | every dev release is public on PyPI, the lane is new config and workflow code, and it still runs neither the stable push to `main` nor the move of `v0` |
| A second repository that only tests releases | a new repository, App installation and secrets to keep, for what the replay shows in seconds |
| Release from the last published version instead of the checkout during the phase | the moved code would run first in other repositories |
| The old and new command side by side in the real workflow | two versions at work at once, and a change to the workflows |

### 3. The way back

A revert is enough to repair shipmill's own releases, and needs no release first: the Release workflow
runs `main`, and the merge gate that lands the revert is the published version.

| Step | Who |
|---|---|
| 1. Stop: cancel the Release run if `land` hasn't started. Open a `shipmill-hold` issue, which stops every release but a hotfix started by hand (D-8). It is always needed where the table below says so, and otherwise when more merges are coming | a session |
| 2. See how far it got, and do what the table below asks for | a session, and the maintainer where it says so |
| 3. Open the revert and wait for its CI. `shipmill revert open <pull request> --run <failed run>` does it only while that run is a failed one on `main`'s current head. In every other case a session makes the revert by hand, opens it as an ordinary pull request, and another session reviews it. Once the version has its tag, the revert needs a changelog fragment under `### Fixed`, in it or in a small pull request beside it: the release deleted the slice's own, and with nothing pending step 5 releases nothing | a session |
| 4. Close the hold, then merge the revert at once. The order matters: an open hold also stops sessions from merging, the revert included (D-8, D-15). With the hold open, only the maintainer can merge it. When the table below has another pull request merged first, the same order holds for it, and the hold is opened again right after that merge, until the revert is ready: the broken code is still on `main`, and a quiet half hour would release with it | a session |
| 5. Start the stable lane by hand. It skips the quiet wait, and takes about five minutes to land | a session, as the App |
| 6. Only if the revert conflicts: a pull request that sets `tool: "shipmill==<last good version>"` in `.github/workflows/release.yml`, taken out later | a session opens it, the maintainer approves it, as for any workflow change |

| Where the release stopped | Hold | What is left to do before step 3 |
|---|---|---|
| `settle-minutes`, `plan` or `prepare` failed | if merges are coming | nothing: no release was made. A work branch left behind is recovered (D-18) |
| `land` failed before its first push, or `main` had moved and the tag was refused | if merges are coming | nothing: nothing is public, and the next run plans again. `cleanup` deletes the work branch |
| The release commit is on `main`, with no tag | always | no later run can finish it, and the next one would plan the same version over a changelog that already has it. **The maintainer** pushes the tag on that commit by hand, and a session then starts what comes after the tag. Or that version is given up, and the release commit is reverted on `main` as well, merged as in step 4. A session writes the exact commands |
| `main` had moved, the tag is out, and the sync commit did not reach `main`, refused or never made | always | `main` still lists the released entries as pending, so a new release would publish them twice. A session runs `sync` of the last published shipmill, with `--version` and with `--date` set to the release's date, and lands its result by a pull request, merged as in step 4. `script changelog-guard check` fails on that pull request, as it adds a released section: that is expected, and its `move` must not be run, since it would undo the repair. Then it starts what comes after the tag, as in the next row |
| The tag is out, and a later step failed | until it is finished | `land` can't run again on that version. A session does by hand what the run's log shows missing, in this order: the GitHub release, `publish.yml`, the deploy, and `move-major-tag.yml` only once PyPI serves the version (D-50) |
| The release is out with a broken release command inside | if merges are coming | nothing: the next release, cut from the revert and its fragment, moves `v0` forward to repaired code |
| Other repositories fail and can't wait for that release | if merges are coming | **the maintainer** moves `v0` back to the last good release by hand. `move-major-tag.yml` refuses to, since it takes only the newest. A repository can also set `tool:` itself |

**Only the maintainer can:** push or move a tag by hand, approve a change to a workflow file, change a rule
of the branch, an environment, a secret or the App.

The hotfix lane is not the way back. No hotfix has ever been released in this repository, and the stable
lane started by hand is as fast.

### 4. The slices

One row is one pull request and one build issue. "Moved" counts lines lifted, with their parts of
`cli.py` and `github.py`; "new" counts lines written. Both are rough and leave tests out, but for slice 1,
which is tests alone. "Live" means shipmill's next release runs the moved code.

| # | Slice | Takes from | Criteria | Moved | New | Live | After |
|---|---|---|---|---|---|---|---|
| 1 | The replayed releases | tests alone | S-174-1 to S-174-3 | 0 | 700 | no | this spec |
| 2 | `ruleset`, and the reader of workflow files | `ruleset.py`, `workflows.py` | S-174-4 | 450 | 100 | no | #3634's frame |
| 3 | The two scripts of the landing skill | `scripts/changelog_guard.py`, `scripts/release_ready.py` | S-174-5 | 870 | 150 | no | this spec |
| 4 | `downstream start` and `collect`, and the writer of section 6 | `downstream.py` | S-174-6 | 1,100 | 300 | no | #3634's frame |
| 5 | Changelog, fragments and stamping, with `notes` and `sync` | `changelog.py`, `fragments.py`, `stamp.py` | S-174-7 | 790 | 150 | yes | 1, the switch |
| 6 | Vetoes and milestones, with `close-milestone` | `veto.py`, `milestones.py`; `land.py`: the milestone | S-174-8 | 760 | 150 | yes | 4, 5 |
| 7 | `propose` and `close-proposal` | `propose.py`, `release_marks.py` | S-174-9 | 470 | 200 | yes | 4, 5 |
| 8 | What `operate` reads and writes down: probes, comparison, the texts | `operate.py` | S-174-10 | 800 | 100 | no | 7 |
| 9 | `operate`, its approvals and rollbacks | `operate.py` | S-174-11, S-174-12 | 1,100 | 350 | no | 8 |
| 10 | `settle-minutes`, `plan` and `milestones` | `planner.py` | S-174-13, S-174-14 | 850 | 350 | yes | 6, 7 |
| 11 | `prepare` and `cleanup` | `land.py` | S-174-15 | 300 | 250 | yes | 10 |
| 12 | `land` | `land.py` | S-174-16 to S-174-18 | 450 | 350 | yes | 11 |
| 13 | The two fixes of section 5 | v2's own modules | S-174-19, S-174-20 | 0 | 100 | yes | 9, 12 |
| 14 | What is left | `ALLOWED`'s entries for 4.4, `github.py`'s methods with no caller, the page | S-174-21, S-174-22 | 200 | 100 | no | 13 |

That is 14 pull requests, about 8,100 lines moved and 3,400 new. The page estimated 10 to 14 pull requests
and 14,000 to 20,000 lines; `upgrade`'s 1,100 lines are out of it.

- **Before the gate's switch (#3634):** 1 to 4. No slice of 4.3 still to build takes from their modules, and
  no release of shipmill runs them. They share `cli.py`, `script_commands.py` and the import test with the
  switch, each a block of its own. None of them merges between the switch and the end of the two days it
  has to hold
- **After the switch has held for two days:** 5 to 14. The way back from a wrong gate is a release, so
  nothing that could break a release lands before then
- **At once:** 1 with 3, then 2 with 4. Later, 8 and 9 beside 6, 10, 11 and 12
- **The longest chain:** 1, 5, 6 (or 7), 10, 11, 12, 13, 14: eight pull requests, with a release out after
  each from 5 to 13
- **One live slice a release.** Before it merges, no Release run may be past its settle job: `prepare` and
  `land` each check out `main` afresh, so a merge between them would have one half of a release run old
  code and the other half new. For the same reason the work branch's name, the output keys and the
  arguments stay as they are
- **Slices 5 and 12 can leave a release half done.** `land` writes the release notes and syncs `main` after
  it has pushed the tag, and both functions move in slice 5; `land` itself moves in 12. So these two merge
  on the maintainer's word (choice 2). A fault in the others stops a release before anything is public, or
  comes after the release is out. The exception is a fault in 10 or 11 that nobody notices, which could put
  out a whole release that is wrong, with a wrong version for example: the replay of section 2 guards that

#### What a slice may edit

The merge gate lets a build change each file this section names by its full path (S-122-7):

- **Deleted in this phase:** `src/shipmill/planner.py`, `src/shipmill/land.py`, `src/shipmill/propose.py`,
  `src/shipmill/stamp.py`, `src/shipmill/changelog.py`, `src/shipmill/fragments.py`,
  `src/shipmill/milestones.py`, `src/shipmill/veto.py`, `src/shipmill/release_marks.py`,
  `src/shipmill/operate.py`, `src/shipmill/downstream.py`, `src/shipmill/ruleset.py`,
  `src/shipmill/workflows.py`, `src/shipmill/scripts/changelog_guard.py`,
  `src/shipmill/scripts/release_ready.py`
- **Shared, for a narrow edit:** `src/shipmill/cli.py`, `src/shipmill/script_commands.py`,
  `src/shipmill/command_forms.py`, `src/shipmill/github.py`, `src/shipmill/config.py`,
  `src/shipmill/environments.py`, `src/shipmill/autonomy.py`, `src/shipmill/doctor.py`,
  `src/shipmill/init.py`, `src/shipmill/upgrades.py`, `src/shipmill/deprecations_report.py`,
  `src/shipmill/merge_checks.py`, `src/shipmill/landing.py`, `src/shipmill/land_job.py`,
  `src/shipmill/deploy_runner.py`, `src/shipmill/plugin.py`, `src/shipmill/state/triage.py`,
  `src/shipmill/state/watch.py`, `src/shipmill/state/setup.py`, `pyproject.toml`
- **Folders every build issue lists in its `Files:` line, each with its slash:** `tests/`, `docs/`,
  `skills/`, `changelog.d/`, and v2's own packages, `src/shipmill/domain/`, `src/shipmill/ops/`,
  `src/shipmill/policy/`, `src/shipmill/forge/`, `src/shipmill/store/`, `src/shipmill/host/`,
  `src/shipmill/reconcile/`, `src/shipmill/present/`, `src/shipmill/commands/` and
  `src/shipmill/views/`
- **Nothing under `.github/`.** The only exception is step 6 of section 3

Spec 171 section 6's rules for a shared file and section 7's list of what a move owes hold here, with the
replay of section 2 in place of that section's own. Besides, slice 4 gives `downstream.Refusal` a name of
its own (finding O-11), and slice 7 ends the copy of its pairs in `src/shipmill/domain/marks/intake_marks.py`.

### 5. Every finding and open issue on releases

"Later" needs its own answer or spec, and the issue stays open. "Not here" is no work of this phase.

| Point | Where | Why |
|---|---|---|
| #3645: with no comment of the App in a thread, the planner can read an agent's line a person pasted as the App's own | slice 13 | the last open part of the quoted-line fault; #3643 fixed the rest. The rule exists, and one more reader follows it |
| #3008: a lane's proposal is found by its marker, whoever wrote the issue | slice 13 | the same rule: only what shipmill wrote counts |
| Frequent merges cancel a release that waits for quiet | as designed | see below |
| #836, test the release rules on plain data | read again after slice 10 | slices 5 to 10 write their fresh tests that way, which may answer it |
| #2393, the watch advises a rerun after the tag was pushed | later, after slice 12 | the watch's row, not `land`. It was postponed until this phase's modules exist |
| #3129, two readers of the settings; #3207's missing test of the upgrade issue | 4.5 | setup and `upgrade` are what is left of both |
| #3057, a closed proposal reads as a suspect close | 4.5 | `state triage`'s old module |
| #3313, the landing step starts a second Release run; #3611, the prose on failed release jobs | not here | the skills' text; neither needs a move |
| #3558, labels written into two reports | not here | the reports |
| #2676, #2677, #2678, #2277, #2278, #2279, #2232, #2273 | later | new features of releases and `operate`; the freeze holds until v2 is out |

**The release that never came.** After 0.417.0 (2026-12-26 02:04 UTC) no release followed for at least three
hours, though pull requests kept merging. This is the rule working as written, not a fault. A release waits
for 30 quiet minutes (`quiet_minutes = 30`), and each merge starts the wait again (D-1). In those hours the
longest gap was 29 minutes. The way out exists: the stable lane started by hand doesn't wait. A longest
wait, after which a release goes out anyway, would be a new config key and a new rule, so it comes after v2
if at all. This phase starts releases by hand anyway, one for each live slice.

### 6. Keys, rights and other repositories

**The move changes no right.** `land` still pushes the release commit as the release App with the key its
workflow passes, and the tag with the workflow's own token (spec 172). No environment, secret name, workflow
input, permission or line of a workflow file changes. A slice that finds it needs one stops, and asks the
maintainer.

v2's writer refuses to write where a session has no App to write as. The release jobs write with the
workflow's own token and hold no session's key, so slice 4, the first that writes, gives v2 a writer that
takes that token as it is. Only this phase's commands use it; slices 6, 7, 9 and 12 do too. It adds no
right: `gh` in those jobs uses the same token today.

**When others get a moved command.** Their workflows call `@v0` and by default run `@v0`'s shipmill, so
they get it on their first run after the release that carries it. `v0` moves only once that release is on
PyPI (D-50), so a move that stops shipmill's own release never reaches them. A move that breaks only a lane
shipmill doesn't use does reach them: that is what the recorded cases of section 2 are for.

- A repository that sets `tool:` gets it when it raises that version
- A repository with its own copy of the land job (spec 121) keeps the old workflow and runs the new command.
  It works because arguments, output and exit codes don't change, and because `land.yml` doesn't, no copy
  becomes stale

### 7. The choices this spec makes

The first five are the maintainer's. The rest are technical, with their reasons above.

1. **Prove each move on replayed past releases and then by the next real release, in place of a dev
   release.** Recommended: yes. Cost: the push to `main` as the release App is first tried for real, and a
   failure there may need the maintainer to push one tag by hand
2. **Slices 5 and 12 merge on the maintainer's word, each on a morning.** Recommended: yes. They are the two
   that can leave a release half done: 5 moves the notes and the sync, which run after the tag is pushed, and
   12 moves `land`. The others merge as reviewed green pull requests of v2 do. Cost: two waits of up to a day
   or two each
3. **The session that lands a live slice starts the stable release that proves it.** Recommended: yes, as
   the App. Without it, a busy day holds the proof and the next slice back for hours. Cost: up to seven
   releases the quiet rule would have cut later
4. **Slices 1 to 4 start before the gate's switch.** Recommended: yes. Cost: a small conflict in `cli.py` is
   possible, and the later one to merge resolves it
5. **No longest wait for a release now.** Recommended: yes, leave it for after v2. Cost: on a busy day
   somebody starts the stable release by hand
6. `upgrade` moves in 4.5 (section 1)
7. The release commands print as today off a terminal, and never JSON for a refusal (section 1)
8. The two fixes come after `land`, not inside a move (section 5)
9. A fix goes out on the stable lane started by hand, not on the hotfix lane (section 3)

## Acceptance criteria

- S-174-1: a test replays `plan` and `prepare` of at least ten past stable releases of this repository on a
  local `origin`, with no hold, blocker or milestone in GitHub's answers, and fails naming the release and
  the file when a version, tree or message differs from the real release commit
- S-174-2: for each lane and stop section 2 names, a made-up repository's commits, tags, printed text, output
  keys, exit code and ordered GitHub writes equal the golden file recorded from the last published release
- S-174-3: a replay reaches neither GitHub nor PyPI, and recording twice gives the same golden files byte for
  byte, with no token and no temporary path in them
- S-174-4: `ruleset` runs from `commands/` and prints the JSON it printed, and one reader of workflow files in
  v2 serves every module that imported `src/shipmill/workflows.py`
- S-174-5: `script changelog-guard` and `script release-ready` run from `commands/`, and the skill's scripts
  answer each case with the same lines and exit codes
- S-174-6: `downstream start` and `downstream collect` run from `commands/` and write the same checks and
  start the same workflows for each case, through v2's writer with the workflow's own token
- S-174-7: `notes` and `sync` run from `commands/`, and changelog text, fragments and the stamped files come
  from v2's modules for `prepare` and `land` too, byte for byte as before
- S-174-8: `close-milestone` runs from `commands/` with its writes, its line and its exit 1 after a failed
  write, and the planner reads vetoes and milestones from v2's modules
- S-174-9: `propose` and `close-proposal` run from `commands/`, and open, update, leave and close the same
  issue with the same text
- S-174-10: a probe, a comparison of two versions, and the title and body of an incident or a deploy
  proposal come from v2's modules and equal the old ones for each case
- S-174-11: `operate` runs from `commands/` with its approvals, report, step summary and exit codes, and
  makes the same writes in the same order for each case, a rollback that did not start included
- S-174-12: every write of `operate` that went through the App's token still does, and every other one goes
  through the workflow's
- S-174-13: `settle-minutes` prints the bare number and nothing else on stdout, and on a refusal prints
  nothing on stdout
- S-174-14: `plan` and `milestones` run from `commands/`, `plan` writes the same keys and values to
  `--github-output` for each case, and neither makes a GitHub read it did not make
- S-174-15: `prepare` and `cleanup` run from `commands/`, and the work branch, its recovery, the annotation,
  the step summary and the `sha` output are as before
- S-174-16: `land` runs from `commands/` and prints the JSON it printed, and `land.yml` and a copy of it made
  by an earlier release read its answer as before
- S-174-17: `land` makes its pushes and calls in the same order, and stopped at each point section 3 names
  it leaves the same state and prints the same error
- S-174-18: with `--app-key`, the release commit and the sync commit are pushed as the App and the tag with
  the workflow's token; without it, all three are pushed with the workflow's token
- S-174-19: a person's comment that holds a pasted agent marker is never read as the App's by the planner,
  with no comment of the App in the thread too (#3645)
- S-174-20: a lane or deploy proposal is found only among issues written by the App or by
  `github-actions[bot]` (#3008)
- S-174-21: `ALLOWED` has no entry marked for 4.4, and the modules of section 4's first list are gone
- S-174-22: no file under `.github/` was changed by this phase's moves, and `docs/v2-architecture.md` states
  its measured pull requests and lines

## Out of scope

- `upgrade`, `doctor`, `init`, `merge-checks`, the checks of a repository's landing setup, and the rest of
  `src/shipmill/github.py`: 4.5
- The release workflows' own jobs, inputs and permissions
- `.github/workflows/publish.yml` and `.github/workflows/move-major-tag.yml`: they run no release command of
  the checkout
- Any new rule on when a release goes out, and what section 5 marks "later" or "not here"
- A first hotfix release of this repository

## Decisions relied on

- D-1
- D-4
- D-8
- D-18
- D-25
- D-39
- D-50
- D-75
- D-95
- D-141
- D-185
- D-208
- D-220
- D-224
- D-226
- D-237

## Issues

## Verification
