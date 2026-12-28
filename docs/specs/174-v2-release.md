# S-174: v2 phase 4.4, the release commands: moved in seven pull requests, each proved by the next real release

status: built
serves: G-23, G-15

## Problem

shipmill/shipmill#3669, part of #2646. The commands the release workflows run still live in the old
modules: about 7,000 lines in `src/shipmill/`, with their parts of `src/shipmill/cli.py` and
`src/shipmill/github.py`. `docs/v2-architecture.md` section 4.4 moved them last and asked for a dev-lane
release after each move. shipmill has no dev lane: `.github/shipmill.toml` has `stable` and `hotfix`.

What makes this phase risky:

- `.github/workflows/release.yml` sets `tool: "."`, so shipmill's next release runs whatever `main` holds.
  A broken move stops the releases that would carry its repair
- `land` writes in public and in order: `main`, the tag, the GitHub release, PyPI, `v0`. If it stops
  part way, no later run finishes the release, and a version on PyPI can't be replaced

## Behaviour

The maintainer's rule for v2 since 2026-12-26: nothing is compared with the old code or proved compatible
with it; it runs live and is fixed, as the first version was. So this phase replays no past release, records
no old output, and keeps no list of old cases.

The workflow files don't change, so what they use stays: each command's name, flags, exit codes, the keys it
writes to `--github-output`, and the output they read. No feature, flag, command or config key is added. Two
filed faults are fixed on the way (section 5).

Adds: nothing a user sees.

### 1. What moves

"Path" says whether shipmill's own stable release runs the command.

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

This corrects the page's list: `health` is no command but a part of `operate`; `milestones`, `ruleset` and
the two scripts were missing; and `upgrade` moves in 4.5, since `init`, `doctor` and `status` share its
catalogue and `land.yml` runs it only after the release.

**Where the code goes**, by the page's layers and D-237: the rules for versions, changelog text, notes,
proposals and what a plan decides to `domain/release/`; the plan and a pass of `operate` to `reconcile/`;
each write to `ops/`; git and the files of a checkout to `host/`; the reads and writes of GitHub, PyPI and
a health address to `forge/`; one module a command in `commands/` and `views/`.

**These commands print lines, not v2's JSON, off a terminal too.** `minutes="$(…)"` takes a bare number,
`land.yml` searches `land`'s answer for `"tag": ""`, and `tee` puts the rest in the run's summary. A refusal
is one `shipmill: …` line on stderr with exit 2: on stdout it would end up inside the number or the summary.
The frame has this since #3671.

### 2. How a moved command is proved

1. **Tests of the new code**, written with it, green CI and an ordinary review. The builder reads the old
   tests and the fix commits of a module while writing, and deletes the old tests with the old code
2. **One dry run after each live slice** (3, 4 and 6), before the release that proves it: the stable lane with
   `dry-run: true`, which exists today. It runs `plan` and `prepare` on GitHub's machine, writes nothing, and
   is compared with nothing. It takes minutes and fits in the 30 quiet ones, after which the merge would
   release by itself. Whoever starts the release first reads the lane, the version and the diff it shows
3. **The next real release.** It runs the moved command, since `tool: "."` reads `main`. The slice is done
   when that release is on PyPI and `v0` points to it. Until then no other slice marked "live" in section 4
   merges. `operate` has its next scheduled passes instead, ten minutes apart

**What stops a wrong release before it is public** is the commands' own behaviour, and it all stays:

- `plan` releases nothing with nothing pending, with the mode off, before a trigger is due, under a hold, a
  freeze, an open blocker or incident, or an open veto window where the lane waits for one. A breaking stable
  change is proposed, and only a person's hand start releases it. A lane started by hand needs no trigger, and
  a hotfix started by hand passes a hold (D-8)
- `prepare` refuses a checkout with uncommitted changes, a changelog that already has the version's section
  or has nothing to release, and a version line it can't find exactly once. It runs the policy's
  `after_stamp` commands
- the workflow runs CI on the release commit before `land`
- `land` refuses a work branch that isn't at the commit it was given, a commit that isn't on its base, and a
  tag that exists. It moves `v0` only once the publish run passed and PyPI serves the version (D-50)
- `publish.yml` refuses a tag that differs from the version in `pyproject.toml`, and tries the wheel before
  the upload. This phase doesn't touch it

**A version that is wrong but the same everywhere passes all of that**, since the tag and `pyproject.toml` both
come from `plan`. The tests of `plan` and the reading of the dry run are what catches it.

**What nothing proves before it is used:** `land`'s push to `main` as the release App, and the lanes
shipmill doesn't have (rc, dev, promotion, veto windows, and a hotfix, which was never released here). Tests
hold their rules; their first real run is live, for the lanes in somebody else's repository.

### 3. When a release breaks

The repair needs no release first: the Release workflow runs `main`, and the merge gate that lands the repair
is the published version.

1. Cancel the Release run if `land` hasn't started. Open a `shipmill-hold` issue where the table says so, or
   when more merges are coming: it stops every release but a hotfix started by hand (D-8)
2. Finish what the release left, by the table
3. Open a pull request that fixes the command, or reverts its move when the fix isn't plain. `shipmill revert
   open` works only while the failed run is on `main`'s current head; otherwise the revert is made by hand.
   Once the version has its tag, the pull request needs a changelog fragment, or nothing would be released
4. Close the hold, then merge at once: an open hold also stops sessions from merging (D-8, D-15). If step 2
   had a pull request of its own, open the hold again after it until this one is ready
5. Start the stable lane by hand. It skips the quiet wait and lands in about five minutes

| Where the release stopped | Hold | What is left to finish |
|---|---|---|
| Before `land`'s first push, or at the tag after `main` had moved | no | nothing: nothing is public, and the next run plans again |
| The release commit is on `main`, with no tag | yes | **the maintainer** pushes the tag on that commit by hand, and a session does the last row. Or the version is given up and the release commit is reverted on `main` |
| `main` had moved, the tag is out, and the sync commit did not reach `main` | yes | `main` still lists the released entries as pending and would release them twice. A session runs `sync --version <version> --date <the release's date>` of the last published shipmill and lands the result by a pull request. `script changelog-guard check` fails on it, as it adds a released section: that is expected, and its `move` must not be run. Then the last row |
| Other repositories fail and can't wait for the next release | no | **the maintainer** moves `v0` back to the last good release by hand, or a repository sets `tool:` itself |
| The tag is out, and a later step failed | yes | `land` can't run again on that version. A session does by hand what the log shows missing, in this order: the GitHub release, `publish.yml`, the deploy, and `move-major-tag.yml` once PyPI serves the version. A failed `close-proposal` or `cleanup` leaves only an open issue or a spare branch |

Only the maintainer can push or move a tag by hand, approve a change to a workflow file, or change a rule of
the branch, an environment, a secret or the App. If a fix and a revert both fail, a pull request that sets
`tool: "shipmill==<last good version>"` in `.github/workflows/release.yml` restores releases, with their
approval.

### 4. The slices

One row is one pull request and one build issue. "Moved" counts lines lifted, with their parts of `cli.py`
and `github.py`; "new" counts lines written; both are rough and leave tests out. "Live" means shipmill's next
release runs the moved code.

| # | Slice | Takes from | Criteria | Moved | New | Live | After |
|---|---|---|---|---|---|---|---|
| 1 | `ruleset`, the reader of workflow files, and the landing skill's two scripts | `ruleset.py`, `workflows.py`, `scripts/changelog_guard.py`, `scripts/release_ready.py` | S-174-1, S-174-2 | 1,320 | 250 | no | this spec |
| 2 | `downstream start` and `collect`, and the writer of section 6 | `downstream.py` | S-174-3 | 1,100 | 300 | no | this spec |
| 3 | Changelog, fragments and stamping, with `notes` and `sync` | `changelog.py`, `fragments.py`, `stamp.py` | S-174-4, S-174-5 | 790 | 150 | yes | the switch |
| 4 | What is released and when: `settle-minutes`, `plan`, `milestones`, `propose`, `close-proposal`, `close-milestone`, and the two fixes of section 5 | `planner.py`, `veto.py`, `milestones.py`, `propose.py`, `release_marks.py`; `land.py`: the milestone | S-174-6 to S-174-11 | 2,080 | 800 | yes | 2, 3 |
| 5 | `operate`, its approvals and rollbacks | `operate.py` | S-174-12, S-174-13 | 1,900 | 450 | no | 4 |
| 6 | `prepare`, `land` and `cleanup` | `land.py` | S-174-14 to S-174-18 | 750 | 600 | yes | 4 |
| 7 | What is left | `ALLOWED`'s entries for 4.4, `github.py`'s methods with no caller, the page | S-174-19 | 200 | 100 | no | 5, 6 |

That is 7 pull requests, about 8,100 lines moved and 2,700 new.

- **Before the gate's switch (#3634):** 1 and 2, side by side. No release of shipmill runs them. Neither
  merges between the switch and the end of the two days it has to hold
- **After those two days:** 3 to 7. The way back from a wrong gate is a release, so nothing that could break
  a release lands before then. 5 and 6 go side by side
- **On the maintainer's word:** 3 and 6. `land` writes the notes and syncs `main` after it has pushed the
  tag, and 3 moves both functions; 6 moves `land` itself. These two can leave a release half done. 4 can't,
  but it could publish a whole wrong one, which the reading of its dry run is for
- **One live slice a release.** Before it merges, no Release run may be past its settle job: `prepare` and
  `land` each check out `main` afresh, so a merge between them would run half a release on each version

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
- **Nothing under `.github/`**, but for the last resort of section 3

Spec 171 section 6's rules for a shared file hold here. Of its section 7, this phase drops the case list, the
list of fixes with a holder each, and the replay. Slice 2 gives `downstream.Refusal` a name of its own
(finding O-11), and slice 4 ends the copy of its pairs in `src/shipmill/domain/marks/intake_marks.py`.

### 5. Every finding and open issue on releases

| Point | Where | Why |
|---|---|---|
| #3645: with no comment of the App in a thread, the planner can read an agent's line a person pasted as the App's own | slice 4 | the last open part of the quoted-line fault; #3643 fixed the rest |
| #3008: a lane's proposal is found by its marker, whoever wrote the issue | slice 4 | only what shipmill wrote counts |
| Frequent merges cancel a release that waits for quiet | as designed | see below |
| #836, test the release rules on plain data | read again after slice 6 | the new tests are written that way, which may answer it |
| #2393, the watch advises a rerun after the tag was pushed | later, after slice 6 | the watch's row, postponed until this phase's modules exist |
| #3129, two readers of the settings; #3207's missing test of the upgrade issue; #3057, a closed proposal reads as a suspect close | 4.5 | setup, `upgrade` and `state triage` |
| #3313, #3611, #3558 | not here | the skills' text and two reports |
| #2676, #2677, #2678, #2277, #2278, #2279, #2232, #2273 | later | new features; the freeze holds until v2 is out |

**The release that never came.** After 0.417.0 (2026-12-26 02:04 UTC) no release followed for at least three
hours, though pull requests kept merging. That is the rule as written: a release waits for 30 quiet minutes
and each merge starts the wait again (D-1); the longest gap was 29. The stable lane started by hand doesn't
wait. A longest wait would be a new config key and a new rule, so it comes after v2 if at all.

### 6. Keys, rights and other repositories

**The move changes no right.** `land` still pushes the release commit as the release App with the key its
workflow passes, and the tag with the workflow's own token (spec 172). No environment, secret name, workflow
input, permission or line of a workflow file changes. A slice that finds it needs one stops, and asks the
maintainer.

v2's writer refuses to write where a session has no App to write as. The release jobs write with the
workflow's own token and hold no session's key, so slice 2, the first that writes, gives v2 a writer that
takes that token as it is, for this phase's commands alone. It adds no right: `gh` in those jobs uses the same
token today.

**Other repositories** call `@v0` and by default run `@v0`'s shipmill, so they get a moved command on their
first run after the release that carries it. `v0` moves only once that release is on PyPI, so a move that stops
shipmill's own release never reaches them; a fault in a lane shipmill doesn't use does, and is fixed when it
shows. A repository that sets `tool:` gets a moved command when it raises that version.

### 7. The choices this spec makes

The maintainer decided the first on 2026-12-26. The next four are theirs. The rest are technical.

1. **Decided: no replay of past releases and no comparison with the old commands.** The next real release
   proves them. Cost: a fault the tests miss shows in a live release, or in another repository's lane, and a
   half-landed release may need one tag pushed by the maintainer
2. **Slices 3 and 6 merge on the maintainer's word, each on a morning.** Recommended: yes. They are the two
   that can leave a release half done. Cost: two waits of up to a day or two
3. **The session that lands a live slice starts the stable release that proves it, as the App.** Recommended:
   yes. Without it, a busy day holds the proof and the next slice back for hours. Cost: up to three releases
   the quiet rule would have cut later
4. **Slices 1 and 2 start before the gate's switch.** Recommended: yes. Cost: a small conflict in `cli.py` is
   possible, and the later one to merge resolves it
5. **No longest wait for a release now.** Recommended: yes, leave it for after v2. Cost: on a busy day
   somebody starts the stable release by hand
6. Seven pull requests, not the 14 the replay asked for: without it, small steps prove nothing more. `prepare`
   and `land` share a module and a release run, so they move together
7. `upgrade` moves in 4.5 (section 1)
8. The release commands print lines off a terminal, and never JSON for a refusal (section 1)

## Acceptance criteria

- S-174-1: `ruleset` runs from `commands/`, and one reader of workflow files in v2 serves every module that
  imported `src/shipmill/workflows.py`
- S-174-2: `script changelog-guard` and `script release-ready` run from `commands/`, and the landing skill's
  scripts and texts call them
- S-174-3: `downstream start` and `downstream collect` run from `commands/`, and write their checks through
  v2's writer with the workflow's own token
- S-174-4: `notes` and `sync` run from `commands/`, and the old `prepare` and `land` take changelog text,
  fragments and stamping from v2's modules
- S-174-5: stamping refuses a changelog that has the version's section already, a release with no entry, and a
  version line it doesn't find exactly once
- S-174-6: `settle-minutes` prints the bare number and nothing else on stdout, and on a refusal prints
  nothing on stdout
- S-174-7: `plan` and `milestones` run from `commands/`, and `plan` writes to `--github-output` every key
  `prepare.yml` reads
- S-174-8: `plan` takes the version from the headings of what is pending, or from the changed paths where the
  policy says so, releases nothing in each case section 2 names, proposes a breaking stable change, and
  releases one only when a person started the lane by hand
- S-174-9: `propose`, `close-proposal` and `close-milestone` run from `commands/`, and `close-milestone` exits
  1 after a failed write
- S-174-10: a person's comment that holds a pasted agent marker is never read as the App's by the planner,
  with no comment of the App in the thread too (#3645)
- S-174-11: a lane or deploy proposal is found only among issues written by the App or by
  `github-actions[bot]` (#3008)
- S-174-12: `operate` runs from `commands/` with its approvals, report and step summary, and exits 2 when a
  rollback did not start, after every environment is reported
- S-174-13: `operate` starts deploys, moves a rollback's branch and opens proposals as the App when the caller
  passes its tokens, and makes every other write with the workflow's
- S-174-14: `prepare` and `cleanup` run from `commands/`, and `prepare` refuses a checkout with uncommitted
  changes and recovers an orphaned work branch as D-18 says
- S-174-15: `land` runs from `commands/`, prints the JSON `land.yml` reads, and pushes nothing when the work
  branch is at another commit, the commit is not on its base, or the tag exists
- S-174-16: `land` pushes the release commit to `main` and then the tag or, when `main` has moved, the tag and
  then a sync commit, and only after those makes the GitHub release and starts the publish. It tries a refused
  tag push again, and the sync push when `main` moves meanwhile. With the work branch gone it lands nothing and
  says so, or refuses when the tag is at this run's own release commit (#3600, #3721)
- S-174-17: `land` starts the `after_publish` workflows only once the publish run passed and PyPI serves the
  version, and when that wait fails the error names the workflows still to start
- S-174-18: with `--app-key`, the release commit and the sync commit are pushed as the App and the tag with
  the workflow's token; without it, all three are pushed with the workflow's token
- S-174-19: `ALLOWED` has no entry marked for 4.4, one that a command of 4.5 still needs being marked for 4.5
  instead, the modules of section 4's first list are gone, and `docs/v2-architecture.md` states the phase's
  measured pull requests and lines

## Out of scope

- `upgrade`, `doctor`, `init`, `merge-checks`, the checks of a repository's landing setup, and the rest of
  `src/shipmill/github.py`: 4.5
- The release workflows' own jobs, inputs and permissions, `.github/workflows/publish.yml` and
  `.github/workflows/move-major-tag.yml` included
- Any new rule on when a release goes out, and what section 5 marks "later" or "not here"
- A first hotfix release of this repository

## Decisions relied on

- D-1
- D-4
- D-8
- D-15
- D-18
- D-25
- D-39
- D-50
- D-95
- D-141
- D-185
- D-208
- D-220
- D-224
- D-226
- D-237

## Issues

- shipmill/shipmill#3694: S-174-1, S-174-2
- shipmill/shipmill#3695: S-174-3
- shipmill/shipmill#3696: S-174-4, S-174-5
- shipmill/shipmill#3697: S-174-6, S-174-7, S-174-8, S-174-9, S-174-10, S-174-11
- shipmill/shipmill#3698: S-174-12, S-174-13
- shipmill/shipmill#3699: S-174-14, S-174-15, S-174-16, S-174-17, S-174-18
- shipmill/shipmill#3700: S-174-19

## Verification

Checked on the head of shipmill/shipmill#3752 with the pull request that adds this section on top: every
test that names a criterion ran and passed (`shipmill script specs coverage --spec 174` lists them), and the
code named below was read. Each line gives the pull request that built it.

The real runs of section 2, on 2026-12-28, after each slice merged:

- Slice 4: [the dry run](https://github.com/shipmill/shipmill/actions/runs/52327941669), then
  [the release of 0.437.0](https://github.com/shipmill/shipmill/actions/runs/52328194825)
- Slice 5: [`operate`'s dry pass](https://github.com/shipmill/shipmill/actions/runs/52336005291), then
  [its own pass on 0.438.0](https://github.com/shipmill/shipmill/actions/runs/52337585998), which found
  `github-pages` healthy and up to date
- Slice 6: [the dry run](https://github.com/shipmill/shipmill/actions/runs/52344248575), then
  [the release of 0.439.0](https://github.com/shipmill/shipmill/actions/runs/52344493617), whose
  commit `land` pushed to `main` with the release App's key. It reached PyPI, and `v0` moved to it

No real run has reached these since they moved, so tests alone hold them: `propose`, `operate`'s deploys,
rollbacks and approvals, and `land`'s sync of a `main` that moved.

- S-174-1: shipmill/shipmill#3705: `tests/test_s174_slice_1.py`: `ruleset` answers from `commands/ruleset.py`,
  and the old reader of workflow files is gone with its importers on v2's, holds
- S-174-2: shipmill/shipmill#3705: `tests/test_s174_slice_1.py` and `tests/test_release_ready.py`: both
  scripts run from `commands/`, and the landing skill calls them, holds
- S-174-3: shipmill/shipmill#3702: `tests/test_downstream_start.py`, `tests/test_downstream_collect.py` and
  `tests/test_workflow_writer.py`: the checks go out with the workflow's own token, and a session or a job
  that passes none is refused, holds
- S-174-4: shipmill/shipmill#3724: `tests/test_s174_slice_3.py`: both commands run from v2 and the old
  modules are gone. The old `prepare` and `land` took the text from v2 until shipmill/shipmill#3750 moved
  them, holds
- S-174-5: shipmill/shipmill#3724: `tests/test_s174_slice_3.py`: the three refusals, holds
- S-174-6: shipmill/shipmill#3747: `tests/test_s174_slice_4.py`: the bare number, and an empty stdout on a
  refusal, holds
- S-174-7: shipmill/shipmill#3747: `tests/test_s174_slice_4.py`: the keys written are the ones read out of
  `prepare.yml` itself, holds
- S-174-8: shipmill/shipmill#3747: `tests/test_s174_slice_4.py`: the version by heading and by path, nothing
  released in each case of section 2, and a breaking change released by a person's start alone, holds
- S-174-9: shipmill/shipmill#3747: `tests/test_s174_slice_4.py`: the job's own token, a session refused before
  any call, and exit 1 after a failed write, holds
- S-174-10: shipmill/shipmill#3747: `tests/test_s174_slice_4.py`: a pasted marker stays the person's, in a
  thread with no comment of the App too, holds
- S-174-11: shipmill/shipmill#3747: `tests/test_s174_slice_4.py` and `ops/release_proposal.py`: anybody else's
  issue with the marker is no proposal and is left open, holds. The Apps are the ones of `[agents] app_id`
  and `[release] app_id`
- S-174-12: shipmill/shipmill#3749: `tests/test_s174_slice_5.py`: the report on stdout and in the step
  summary, and exit 2 after it when a rollback did not start, holds
- S-174-13: shipmill/shipmill#3749: `tests/test_s174_slice_5.py` and `commands/operate.py`: which token makes
  each write, and no fallback from a refused App to the workflow's token, holds
- S-174-14: shipmill/shipmill#3750: `tests/test_s174_slice_6.py`: uncommitted changes refused, an orphaned
  work branch replaced, and one that may be in use left alone, holds
- S-174-15: shipmill/shipmill#3750: `tests/test_s174_slice_6.py` and `ops/release_land.py`: every refusal comes
  before the first push, holds
- S-174-16: shipmill/shipmill#3750: `tests/test_s174_slice_6.py` and `ops/release_land.py`: the order of the
  pushes, the tries again, and the two answers with the work branch gone, holds
- S-174-17: shipmill/shipmill#3750: `tests/test_s174_slice_6.py`: nothing starts before the run passed and
  PyPI serves the version, and a failed wait names what is left, holds
- S-174-18: shipmill/shipmill#3750: `tests/test_s174_slice_6.py` and `ops/release_land.py`: the App's settings
  go with the branch pushes alone, the tag's push never has them, holds
- S-174-19: shipmill/shipmill#3700: `tests/test_v2_imports.py`: no entry of 4.4, the 15 modules gone, and the
  page's row. The two entries for `agents.app_id_of` are marked for 4.5, holds
