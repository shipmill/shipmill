# S-173: v2 phase 4.3, the gate and its tick: moved in slices the old gate runs on, then switched in one pull request

status: built
serves: G-23, G-15

## Problem

shipmill/shipmill#3605, part of #2646. After phase 4.2 (spec 171) every write of a session runs on
v2, and the gate does not. `src/shipmill/gate.py` (7,697 lines) and `src/shipmill/walk.py` (3,109)
decide on each tick, for every repository with a gate, whether to start a session and on what.
`docs/v2-architecture.md` section 4.3 says where they go. It leaves open how to move them without a
second gate running beside the first, in pieces a person can review.

What makes this phase the riskiest of v2:

- the gate starts work by itself, and a release reaches every repository's gate within a tick or two
- there is no shadow run (the maintainer's answer 5), and the switch deletes the old gate
- one function, `decided`, holds 741 lines, 42 parameters and about 18 early returns, whose order is
  the behaviour
- 140 commits on the two files say `Fixes #N`: that much was learnt on live repositories

The page planned a dry run from a dev release, which can't be done. The repository has no dev lane. A dev
release run by hand would replace itself with the plugin's version (D-164) and so test the old gate.
And `gate` has no `--once`: each run is one tick already.

## Behaviour

The gate keeps its command, flags, decisions, texts, exit codes, state files and what it writes on
GitHub. No feature, flag or config key is added. Section 5 names the only changes, each made after
the switch in a pull request of its own.

Adds: `src/shipmill/reconcile/`, `src/shipmill/reconcile/tick.py`, `src/shipmill/reconcile/walk.py`, `src/shipmill/host/`, `src/shipmill/commands/gate.py`, `src/shipmill/commands/worktrees.py`, `src/shipmill/commands/script_precheck.py`, `src/shipmill/views/gate.py`, `src/shipmill/views/worktrees.py`, `src/shipmill/domain/gate/prompt.py`, `src/shipmill/domain/gate/session_end.py`, `src/shipmill/domain/gate/start.py`, `src/shipmill/ops/upgrade_issue.py`, `src/shipmill/ops/permission_issue.py`, `tests/tick_cases.py`, `tests/golden/gate/`, `docs/v2-cases/gate.md`

### 1. The approach

1. **Record.** Before any part of the gate moves, the old tick's results are recorded as golden files (section 2)
2. **Lift.** Each part of the two files moves to its v2 layer, and the old gate calls it there. It
   ships with the next release, runs on real repositories, and can be reverted alone. By the switch,
   more than two thirds of the two files have been running from v2 for days
3. **Rewrite the rest.** `gate`, `decided`, `tick_walk` and the launch, about 2,700 lines, are the
   order of the steps. They are written anew in `reconcile`, called by tests alone
4. **Switch.** One pull request routes `shipmill gate` to v2 and deletes what is left of the old gate
   (section 3)
5. **Only then change anything.** Until the switch has held, no pull request of this phase changes a
   decision of the tick, so any difference is a fault of the move

The page had v2's tick land in the switch itself. Here it lands before, unused, and the page is
amended with this spec. Nothing runs it, so it is no second gate. Otherwise its 2,200
new lines would be reviewed together with what the switch deletes and the 52 test files it repoints.

The tick's own reads stay as they are: the pre-check, the change check, and the rows of `state watch`
and `state triage`, tier by tier. The tick takes rows through a protocol of `domain`, as it does today,
so the same cases can be put to both.

The layers, by D-237 and the page: `reconcile` decides and orders the steps, calls operations, and
reads through protocols. A session started or stopped, a worktree removed and a branch moved are
operations too, in `ops`. `host` holds git, worktrees, processes, the sandbox and the credential.
`store` holds the state files, `forge` the reads of GitHub, `domain` the rules and types.
`src/shipmill/commands/gate.py` builds the adapters and passes them in: about ten typed ports in place
of 46 parameters.

### 2. The golden files

858 tests (1,118 cases) already run a whole tick, `gate.gate`, against a real checkout and fakes. They
are the inputs. Only what the tick did is recorded.

- `tests/tick_cases.py` exports `gate`, `tick_walk` and `walk` with the old signatures. The 52 test
  files that call one of them, 38 of them a whole tick, import it from there, one import line each. No
  attribute is swapped (D-208)
- For each call it keeps, under the test's id and the call's number: the decision as `--json` prints
  it, the printed lines, the exit code or the refusal with its fix, each state file the call changed,
  and the effects in order: sessions started (arguments, folder, prompt, names of the environment's
  variables) and stopped, claims taken, renewed and released, worktrees made and removed, comments and
  issues written
- What varies between runs is fixed or named: the module passes a clock, ids and a version where the
  test gives none, and writes a temporary path, a commit or a credential's id as a placeholder. A
  token's value is never kept. The slice proves this by recording twice and comparing
- CI compares every run with `tests/golden/gate/`, so each lift is judged by them too
- **They outlive the switch.** It points `tests/tick_cases.py` at v2's tick, and those 52 files' other
  imports at the names' v2 homes. The cases and golden files then judge slices 19 to 21, each of which
  records again only the cases it names. Slice 22 deletes both
- **The tests that stay** are written fresh, as the page asks: 16 and 17 write v2's tick tests from the
  case list, by step, each naming the old cases it holds. That is 5,000 to 7,000 lines of tests, a rough
  guess, on top of section 4's numbers, which leave tests out
- **Each fix has a case.** `docs/v2-cases/gate.md` lists the fixes of the two files' log with the test
  that holds each one. A fix no whole-tick case shows, and no test of a moved function either, gets a
  test on the old gate first
- The other 862 tests call one function. Each goes with its function, as spec 171 section 7 says: a
  case list, fresh tests, the old ones deleted

**How a difference is judged.** The same tests run with v2's tick behind `tests/tick_cases.py`.

| What differs | Verdict |
|---|---|
| A session, claim, worktree, write, action, reason, fix, exit code, printed line or state file | v2 is wrong and is fixed, even where the old decision looks wrong: that gets an issue, and its fix comes after the switch |
| The order of reads, or fewer reads | allowed, and listed in the pull request |
| More reads of GitHub, or a read on a tick that makes none today | v2 is wrong |

This is stricter than the page was, which let the switch explain a difference. An explained difference
is one more thing to judge on the riskiest day, and waiting for its fix costs days at most.

### 3. The switch

**Before it merges**, on its green head:

- the golden cases pass with v2's tick
- the command runs whole ticks in a scratch checkout, on a state folder and a home of their own, with stand-ins for
  `claude` and `gh` on `PATH`, so nothing reaches GitHub. One tick starts a session, the next finds it running,
  and one after its end records it and frees its claim

Neither gate runs on a real repository for this, not even dry, and v2 is not compared with the last release (choice
1). **What no case holds shows only after the switch,** and is fixed then, as it was with the first version.

**The merge** waits for the maintainer's word given for it by name, on a morning they can look at the
gates that day. Nothing else of this phase goes in that release.

**No two versions of the gate work at once.** A merge releases by itself after 30 quiet minutes, a plugin with
`autoUpdate` updates by itself, and a tick follows the plugin's version (D-164). Gates left running would change
one by one, so every gate on the Mac stops first:

1. The claims of the running sessions are listed and renewed for longer than the wait can last, since no gate
   renews them meanwhile
2. Every gate's launchd job is unloaded. A tick that is running is waited for, never killed; when one still runs
   after 30 minutes, the gates start again as they were and the switch is put off
3. The sessions the gates started are waited for, never killed, until none runs. When one still runs 3 hours
   after step 2 began, the gates start again as they were and the switch is put off
4. The switch is merged, and the release started by hand
5. The plugin is updated, and the version every gate would run is checked: the last release's and the plugin's
   are the same
6. shipmill's own gate starts alone and its first tick is read; then the others start

The maintainer runs these commands, but for the merge; the pull request gives each of them, and no session runs
one. The merge waits until they have said that nothing of the gates runs.

**How long the gates stand still** depends on the sessions. Over two weeks of the gates' records on the
maintainer's Mac, the sessions running at a random moment had all ended within 4 minutes half the time, within
90 minutes in 95 of 100, and within 3 hours in 199 of 200. The release, the update and the start take about 15
to 20 minutes more. No work is lost: the first tick after it reads what moved.

**What each part does meanwhile:**

| What | What happens |
|---|---|
| A tick that is running | ends on the version it started with, before the switch is merged |
| A session that is running | ends before the switch is merged, on the version that started it. Its record stays, by pid and start time, and v2 reads the same keys: the first tick records its end, frees its claims and prunes its worktree by the same rules |
| That session's `gh` and git helpers | call the shipmill that started it, so they end with it. `app-token` and `python -m shipmill.github_budget run` keep their names and arguments in this phase |
| The state files | keep names, keys and values. v2 adds no key: all but the records of launches and ticks refuse one they don't know, so a new key would stop the old gate after a revert |
| The pauses of the host, shared by all gates | same files, same form, so the new gates read what the old ones wrote, and the reverse on the way back |
| The launchd job | unloaded and loaded again, its file unchanged. Its arguments stay valid, and nobody reinstalls a job |

**The way back** is for all gates at once and in the same order: every gate stops, the sessions v2 started are
waited for under the same limit, the revert is merged, a release is cut on the hotfix lane, the plugin is
updated, the version is checked, and the gates start again. It is written down and not tried beforehand. The revert brings the old gate back whole; it
reads the files v2 left. The plugin's update is part of it: a tick follows the plugin's version (D-164), so
with the release alone every tick would still run the reverted one. For the same reason one gate alone is
never held on an older version. In an alarm, stopping the gates is enough at first. The switch is one commit,
and no slice after it merges until it has run for two days, so until then one revert is enough. Once 19, 20 or
21 has merged, those are reverted first, and a slice that adds a key to a strict state file says in its pull
request which file the old gate then needs deleted.

**What makes it wrong**, read from the gates' own records on that day: a tick that ends `ERROR` where
the day before had none, a session started on an item that had one, a claim held by no live session, a
worktree left behind, or a repository with work and no launch for longer than its last week shows.

### 4. The slices

One row is one pull request and one build issue. "Moved" counts lines lifted, "new" lines written,
without tests; both are rough. Lines were counted at
`d990c061c` and again at `eaba76a6c`, once phase 4.2 was built: they are the same.

| # | Slice | Takes from | Criteria | Moved | New | After |
|---|---|---|---|---|---|---|
| 1 | Git on the checkout moves to `host` | the 16 modules listed below, `gitrepo.py`'s `Tag`, `tree_kept` of `store/launches.py` | S-173-4 | 2,350 | 100 | this spec |
| 2 | The golden files | tests alone | S-173-1, S-173-2, S-173-3 | 0 | 700 | 1 |
| 3 | Worktrees and the checkout | `worktrees.py`, `catch_up.py`; `gate.py`: session worktrees, refresh | S-173-5 | 1,000 | 250 | 2 |
| 4 | The sandbox | `sandbox.py`, `sandbox_grant.py`; `gate.py`: sandbox | S-173-6 | 930 | 100 | 2 |
| 5 | Claude's credential and its pause | `claude_auth.py`, `claude_token.py`, `claude_pause.py`; `gate.py`: credential pause | S-173-7 | 940 | 100 | 2 |
| 6 | The host's pauses | `host_pause.py`; `gate.py`: host pauses | S-173-8 | 1,010 | 100 | 5 |
| 7 | How a session ended | `gate.py`: session log, dead and stalled rules | S-173-9 | 830 | 100 | 2 |
| 8 | Starting a session, and which ones live | `gate.py`: arguments, prompt, spawn, live sessions, launch preflights | S-173-10, S-173-11 | 1,000 | 150 | 4, 7 |
| 9 | The state files | `walk.py`: records and codecs, snapshot readings; `gate.py`: waiting, question and denied records; `gate_files.py`, `snapshot.py` | S-173-12, S-173-13 | 800 | 150 | 2 |
| 10 | The start predicate | `start.py`, `item_records.py`; `walk.py`: item identity | S-173-14 | 780 | 150 | 2 |
| 11 | The change check | `walk.py`: query, readers, `Changes`; `gate.py`: tier source | S-173-15 | 940 | 150 | 2 |
| 12 | The pre-check and the tick's reads | `scripts/precheck.py`, `tick_read.py`, `item_cache.py`; `gate.py`: pre-check | S-173-16, S-173-17 | 1,270 | 200 | 11 |
| 13 | The two writes with no operation | `permission_notice.py`; `gate.py`: proposals; the issue writes of `upgrades.py` | S-173-18 | 620 | 250 | 2 |
| 14 | The walk | `walk.py`: `walk`, tiers, hands, sweep clock; `findings.py` | S-173-19 | 1,080 | 200 | 9, 10, 11 |
| 15 | The listing | `walk.py`: listing, its rows and tick items | S-173-20 | 560 | 150 | 14 |
| 16 | The tick decides | `decided` without its launch, `tick_walk`, claims, walk to decision; about 1,500 old lines written anew | S-173-21, S-173-22 | 0 | 1,300 | 3, 5, 6, 8, 9, 12 to 15 |
| 17 | The tick launches and records | the launch, `gate`, tick record and journal; about 1,200 old lines written anew | S-173-23, S-173-24, the rest of S-173-21 | 0 | 900 | 16 |
| 18 | The switch | deletes `gate.py` and `walk.py` | S-173-25 | 0 | 500 | 17, and every slice above |
| 19 | A tick the limit stops | section 5 | S-173-29, S-173-30 | 0 | 250 | 18 |
| 20 | What the gate's record says | section 5 | S-173-31 to S-173-33 | 0 | 250 | 18 |
| 21 | The `text-wait` label goes | `label_waits.py`, and its readers and writers | S-173-34 | 0 | 150 | 18 |
| 22 | What is left | `ALLOWED`'s entries for 4.3, the golden files and their cases, the page, the check of the whole | S-173-35 to S-173-37 | 200 | 100 | 19, 20, 21 |

That is 22 pull requests, about 14,300 lines moved and 6,300 new. The page had estimated 8 to 12 pull
requests and 12,000 to 18,000 lines. The size is as estimated; the pull requests are smaller on
purpose, about 900 lines each, since slice 25 of spec 171 was too large to review and had to be split.

- **First, and alone:** 1. It moves files whole and changes import lines alone, in 77 files of `src/` and
  145 of `tests/`, so anything open beside it would conflict. It is built and merged in one go, before
  any other slice starts
- **Then alone:** 2, so that every lift after it is judged by the golden files
- **After 2:** 3, 4, 5, 7, 9, 10, 11 and 13: eight at once
- **The longest chain:** 1, 2, 9 (or 10, or 11), 14, 15, 16, 17, 18, 19 (or 20, or 21), 22: ten pull requests
- **One after another, and why:** 16 to 18 are one flow. 14 and 15 share the walk's types
- **S-173-21 is finished by 17:** eleven tests start no session and still reach the launch, which 17 writes.
  16 names them in `LEFT` of `tests/tick_cases.py`, and 17 closes only once that list is empty or gone

**The 16 modules of slice 1:** `src/shipmill/gitrepo.py`; `src/shipmill/forge/push.py` and
`src/shipmill/forge/gitleaks.py`; and of `src/shipmill/store/`: `area_log.py`, `change_base.py`,
`checkout.py`, `merge_base.py`, `origin_head.py`, `pull_branch.py`, `pull_ci.py`, `release_tree.py`,
`repo_checkout.py`, `revert_tree.py`, `same_change.py`, `spec_tree.py` and `watch_checkout.py`.

#### What a slice may edit

The merge gate lets a build change each file this section names by its full path (S-122-7):

- **Deleted in this phase:** `src/shipmill/gate.py`, `src/shipmill/walk.py`, `src/shipmill/start.py`,
  `src/shipmill/snapshot.py`, `src/shipmill/findings.py`, `src/shipmill/item_records.py`,
  `src/shipmill/item_cache.py`, `src/shipmill/tick_read.py`, `src/shipmill/gate_files.py`,
  `src/shipmill/worktrees.py`, `src/shipmill/catch_up.py`, `src/shipmill/sandbox.py`,
  `src/shipmill/sandbox_grant.py`, `src/shipmill/host_pause.py`, `src/shipmill/claude_auth.py`,
  `src/shipmill/claude_token.py`, `src/shipmill/claude_pause.py`, `src/shipmill/permission_notice.py`,
  `src/shipmill/label_waits.py`, `src/shipmill/scripts/precheck.py`, `src/shipmill/gitrepo.py`
- **Shared, for a narrow edit:** `src/shipmill/cli.py`, `src/shipmill/script_commands.py`,
  `src/shipmill/command_forms.py`, `src/shipmill/deprecations_report.py`, `src/shipmill/doctor.py`,
  `src/shipmill/fragments.py`, `src/shipmill/github.py`, `src/shipmill/github_budget.py`,
  `src/shipmill/history.py`, `src/shipmill/init.py`, `src/shipmill/item_list.py`,
  `src/shipmill/label_registry.py`, `src/shipmill/land.py`, `src/shipmill/launchd.py`,
  `src/shipmill/leaks.py`, `src/shipmill/lineedit.py`, `src/shipmill/milestones.py`,
  `src/shipmill/operate.py`, `src/shipmill/planner.py`, `src/shipmill/plugin.py`,
  `src/shipmill/product.py`, `src/shipmill/product_home.py`, `src/shipmill/propose.py`,
  `src/shipmill/review.py`, `src/shipmill/scripts/specs.py`, `src/shipmill/stamp.py`,
  `src/shipmill/state/setup.py`, `src/shipmill/state/triage.py`, `src/shipmill/state/watch.py`,
  `src/shipmill/upgrades.py`, `src/shipmill/verify.py`, `src/shipmill/veto.py`, `pyproject.toml`
- **Folders every build issue lists in its `Files:` line, each with its slash:** `tests/`, `docs/`,
  `skills/`, `changelog.d/`, and v2's own packages, `src/shipmill/domain/`, `src/shipmill/ops/`,
  `src/shipmill/policy/`, `src/shipmill/forge/`, `src/shipmill/store/`, `src/shipmill/host/`,
  `src/shipmill/reconcile/`, `src/shipmill/present/`, `src/shipmill/commands/` and
  `src/shipmill/views/`

Spec 171 section 6's rules for a shared file hold here: a slice changes its own part and import lines
alone, no old module is left to import names back, and the importers are read again when a build issue
is filed. In `gate.py` and `walk.py` a lift deletes its functions and changes their callers' names,
never the order of a step.

#### What each move owes

Spec 171 section 7's list, but for the replay, whose place the golden files take. Besides:

- **A comparison with the last release** runs its published wheel, never code of this checkout, since the
  old gate here calls the moved code from the first lift on. What the wheel wrote is kept as fixtures. That
  it reads what v2 wrote is run by a developer, and its answer is kept beside the fixture, as spec 171
  section 4 does
- **The spec lines it amends.** Where a criterion of an older spec names a function of the old gate, the
  slice changes the name and nothing else
- `docs/gate-walk.md` is the page on how a tick decides. Each slice changes the module names it moved,
  and 18 checks the page step by step against v2's tick
- **What earlier specs left to this phase.** Spec 166's rows: the holder and the start record to 10,
  `SessionId` to 7 and 9, the text forms of an item in the gate's records and the `handed.json` codec to
  9, `walk.Flight` and `gate.InFlight` to 16, `walk`'s state names to 14, `walk.Pull` to 11. Its findings
  S-4 to 11, R-3 to 16, and R-16 to 17, which writes the tick's record

### 5. What changes after the switch

Each item was approved before, or repairs what the gate's record says. None changes which item the
walk hands. The switch has run for two days before the first one merges.

| Slice | What | Why here |
|---|---|---|
| 19 | A tick whose read the limit refuses ends `PAUSED`, not `ERROR` (#2819, S-155-12) | approved in spec 155, left to this phase |
| 19 | The end of any session that pauses the host frees no claim while the pause holds (#3145, S-157-1) | approved in spec 157; built for the newest session alone |
| 20 | A handed time on another day names its date, and `status` keeps what an idle hand waits on (#2641, S-138-10, S-138-11) | approved in spec 138 |
| 20 | A waiting issue names what clears it, not the pull requests linked to it (#3128, and #3131 for the other two states), and a self-found issue names the maintainer as its holder (#3334) | the record contradicts what `items show` says |
| 20 | The rule that a pull request is handed again once its question was answered gets a decision of its own (#3353) | the rule is in code and in no decision |
| 21 | The `text-wait` label is neither written nor read, and a decision the slice adds supersedes D-149 | v2 reads an issue's waits from its relations and marks in the item cache. The page's ledger retires D-149 and asks the phase to confirm it; this does |

### 6. Every point and issue left to this phase

"Later" needs its own answer or spec, and the issue stays open. "Not here" is no work of the tick.

| Point | Where | Why |
|---|---|---|
| #3433, where git and the host live | slice 1 | D-237 |
| #2819, #3145, #2641, #3128, #3131, #3334, #3353 | slices 19 and 20 | section 5 |
| The merge gate's child process: `gate --dry-run --walk` starts `script pr-gate` for the listing's verdicts | slice 15 | the walk asks for verdicts through a port, and `src/shipmill/commands/gate.py` passes it `script pr-gate`'s `read`, in the same process, with the tick's read identity and no row written. No tick but this dry run asks |
| #2568 | closes with #2641 | its other parts are built |
| `items_show.live` in a place commands share; a project head's holder typed as `Holder`; the pre-check inside `state watch` | slice 22, slice 22, slice 12 | they end `ALLOWED`'s entries for this phase |
| #2735, one declaration per concept | slice 22 runs its check | the last second copies, `TIERS` and `SWEPT`, go in 14 |
| `classify_open` split into facts and rules; #3430; one road for an item's state | 4.5, with `state triage`'s old module | it changes how a row is computed. Done beside the tick, a difference could come from either |
| Reads that stand in `ops` | 4.5 | it changes the page's layers and needs a decision; the tick needs none |
| #3129, two readers of the settings | 4.4 and 4.5 | the old reader's last users are the release commands and setup |
| #3228, #3227, #2862, #3255, #3461, #3312, #2336 | later | each is a new rule for who gets which item or what counts as an answer. After the switch each is a small change to one module |
| #2353 (S-137-15) | later | it needs a mark that section 6 of the page keeps out of the move |
| #3311, #3315, #2874, #2020, #2500, #2496, #2221, #842 | later | what a session does or may do, not the tick |
| #2480, #2481, #1773, #1882, #2185, #2233, #2277, #2614 | later | new features; the freeze holds until v2 is out |
| #1439 with #1536, #1589, #2017, #2036, #2056, #2079, #2080, #2081 | later | the sandbox moves as it is, faults included, and stays experimental |
| #2556 | not here | built by spec 137; its check has an answer |
| #2857, #2814, #2996, #3231; an answer on a spec's table row (`src/shipmill/domain/gate/same_spec.py`); `readings show`, `src/shipmill/veto.py`, `script retro gather` and spec 158's text | not here | the merge gate, setup, intake and reports. Those with no issue get one when this spec merges |

### 7. The choices this spec makes

The first five and the tenth are the maintainer's. The rest are technical, with their reasons above.

1. **No dry run of the old and the new gate on a real repository.** The spec first had one comparison on every
   repository with a gate, in place of a dev release's dry run. The maintainer removed it on 2026-12-25, and on 2026-12-26 every other comparison with the last release too: the
   gates' records read for missing situations, state files handed between the two versions, and the way back tried
   in advance. The new gate runs live and what breaks is fixed. Cost: a fault no test shows meets a real
   repository first, and the way back runs for the first time when it is needed
2. **The switch merges only on the maintainer's word, on a morning.** Recommended: yes, though other green
   reviewed pull requests of v2 merge without asking. Cost: a wait of up to a day or two
3. **No new rule for the gate in this phase.** Recommended: yes. Section 5 holds what was approved
   before; the seven rules marked "later" wait until after the switch. Cost: their known faults, such
   as a draft handed while its session still works on it (#3255), stay some weeks longer
4. **22 smaller pull requests instead of 8 to 12.** Recommended: yes. Cost: about ten more reviews, each
   of about 900 lines
5. **v2's tick lands before the switch, with nothing running it.** Recommended: yes. His answer 5 on the
   page has the old gate switched off as soon as v2's tick lands, to have no second gate. There is none
   here: tests alone call it until the switch. Cost: for some days `main` holds a tick nobody uses
6. The switch explains no difference: v2 repeats the old decision, and the fix comes later (section 2)
7. Two days pass between the switch and the next change to the gate (section 3)
8. `gate` prints its lines off a terminal too, and JSON with `--json` alone, unlike other v2 commands:
   launchd writes them to a log that `status`, `factory` and the watch read. Its view declares it
9. A session's environment and rights stay as they are
10. **All gates stop for the switch and start together, and the same for the way back.** The maintainer's, of
   2026-12-25: no two versions of the gate work at once. So the running sessions are waited for too, as they
   call their own version's helpers. Cost: no gate works while they end, 3 hours at most, and for about 15 to 20
   minutes after

## Acceptance criteria

- S-173-1: dropped in #3638, see S-173-37: `tests/tick_cases.py` runs each whole-tick case of the old tests and compares its decision,
  printed lines, refusal, changed state files and ordered effects with `tests/golden/gate/`, and a run
  that differs fails naming the case and the field
- S-173-2: dropped in #3638, see S-173-37: recording twice gives the same files byte for byte, and no golden file holds a token, a
  temporary path or the host's name
- S-173-3: dropped in #3726, see S-176-1: `docs/v2-cases/gate.md` names, for each commit on `gate.py` and `walk.py` that says
  `Fixes #N`, the test that holds it or why it is struck
- S-173-4: the 16 modules section 4 lists are in `src/shipmill/host/`, `src/shipmill/gitrepo.py` is gone, and
  the import test holds D-237's rules for `host`, `store` and `forge`
- S-173-5: `worktrees` runs from `commands/`, and for each recorded worktree gives the verdict, reason
  and removal it gave
- S-173-6: the sandbox's settings and the grants read from labels are built in `host` and equal the last
  release's for each case
- S-173-7: the credential is read, checked and paused from `host`, `store` and `domain`, and a pause
  written by the last release reads the same
- S-173-8: a host pause written by v2 holds the last release's gate, run from its wheel, and one that
  wheel wrote holds v2's
- S-173-9: for each recorded session log, how the session ended, its denials and its sandbox refusals
  are those the last release read
- S-173-10: a headless session starts with the same arguments, settings, prompt, folder and environment
  as before, in the names and the values, tokens aside
- S-173-11: a live, dead or stalled session is told by its pid and start time as before, and a pid
  another process took is never signalled
- S-173-12: each state file the last release wrote is read, and written back byte for byte, by v2's codec
- S-173-13: no state file gains, loses or renames a key in slices 1 to 18
- S-173-14: one start predicate in `domain` serves the walk, `claim --build` and `items show`, with one
  parse of the start record and a holder typed as `Holder`, and answers each case as before
- S-173-15: the change check reads what it read, in as many calls, and names the same change for each
  case
- S-173-16: `script precheck` runs from `commands/`, and `state watch` and the tick call its `read`
- S-173-17: a tick that finds a session running makes no GitHub read but the renewal of its claims
- S-173-18: the upgrade issue and the permission issue are written, updated and closed by operations,
  with the same titles, bodies and labels
- S-173-19: the walk runs from `reconcile` with its inputs and trace typed, and hands the same item of
  the same tier for each case
- S-173-20: the listing of `gate --dry-run --walk` equals the last release's in both views and in
  JSON, and its verdicts come from `script pr-gate`'s `read`, with no child process
- S-173-21: v2's tick gives the golden decision for each case that starts no session
- S-173-22: `reconcile` imports no adapter and starts no process, and each write of a tick to GitHub or
  effect on the machine is an operation's
- S-173-23: v2's tick gives the golden effects, in their order, for each case that starts a session, a
  start that fails, a claim lost to another holder and `max_sessions` above 1 included
- S-173-24: a tick that fails records `ERROR` with its fix, and a prune, catch-up or journal that fails
  changes neither the decision nor the exit code
- S-173-25: `shipmill gate` runs from `commands/` with its flags, exit codes and lines, on a terminal and
  off one, `src/shipmill/gate.py` and `src/shipmill/walk.py` are gone, and the whole-tick cases run v2's
  tick against the golden files with no import of either
- S-173-26: dropped in #3634, see choice 1: the switch's pull request gives the counts by action of the
  comparison on every repository with a gate, each counted pair with a listing from both runs, with no field
  left that differs but times and ages, and how many were not compared
- S-173-27: dropped in #3634, see choice 1: from state files the last release wrote with a session running, v2's tick reads that session
  as running, then records its end and frees its claims
- S-173-28: dropped in #3634, see choice 1: from state files v2's tick wrote, with a session running and after its end, the last
  release's gate, run from its published wheel, decides without an error
- S-173-29: a tick whose read is refused by the GitHub limit ends `PAUSED` as S-155-12 says, starts no
  session and never ends `ERROR` for it
- S-173-30: with two live sessions, one whose end pauses the host has none of its claims freed while the
  pause holds (S-157-1)
- S-173-31: S-138-10 and S-138-11 hold in v2's records and in `status`
- S-173-32: a waiting NEEDS_PR issue names a pull request that closes it as what clears it, no state's
  list of linked pull requests is named as what clears an item, and a
  self-found issue held by the `found` clause names the maintainer, in the walk's listing and in
  `state triage`
- S-173-33: a decision states when an ended session's pull request is handed again after its question,
  and `docs/gate-walk.md` names both cases
- S-173-34: no command reads or writes the `text-wait` label, and an issue that carries it waits on what
  its relations and marks name
- S-173-35: (since #3729 there is no `ALLOWED`; what this says holds for the starts of a process, `STARTS_ALLOWED`) `ALLOWED` has no entry marked for 4.3
- S-173-36: the modules of section 4's first list are gone
- S-173-37: `tests/tick_cases.py`, `tests/golden/gate/` and the old whole-tick tests are gone, each case
  held by a test `docs/v2-cases/gate.md` names or struck there with a reason, and
  `docs/v2-architecture.md` states the phase's measured pull requests and lines

## Out of scope

- Any change to which item the walk hands, or when a session starts, beyond section 5
- What section 6 marks "later" or "not here"
- `src/shipmill/launchd.py`, `src/shipmill/plugin.py`, `src/shipmill/verify.py`,
  `src/shipmill/doctor.py` and the App's commands but for import lines: 4.5. The tick reaches them
  through ports, by entries of `ALLOWED` marked for 4.5
- The release planner and `operate`, the other two parts of `reconcile`: 4.4
- What a session may do, its environment and its rights
- A lock between two ticks of one repository: none has overlapped in its record, and launchd runs one

## Decisions relied on

- D-5
- D-14
- D-15
- D-17
- D-56
- D-58
- D-87
- D-124
- D-157
- D-164
- D-167
- D-169
- D-188
- D-195
- D-207
- D-208
- D-217
- D-220
- D-224
- D-226
- D-237
- D-242

## Issues

- shipmill/shipmill#3613: S-173-4
- shipmill/shipmill#3614: S-173-1, S-173-2, S-173-3
- shipmill/shipmill#3615: S-173-5
- shipmill/shipmill#3616: S-173-6
- shipmill/shipmill#3620: S-173-7
- shipmill/shipmill#3621: S-173-8
- shipmill/shipmill#3622: S-173-9
- shipmill/shipmill#3623: S-173-10, S-173-11
- shipmill/shipmill#3624: S-173-12, S-173-13
- shipmill/shipmill#3625: S-173-14
- shipmill/shipmill#3626: S-173-15
- shipmill/shipmill#3627: S-173-16, S-173-17
- shipmill/shipmill#3628: S-173-18
- shipmill/shipmill#3629: S-173-19
- shipmill/shipmill#3630: S-173-20
- shipmill/shipmill#3631: S-173-21, S-173-22
- shipmill/shipmill#3633: S-173-23, S-173-24
- shipmill/shipmill#3634: S-173-25, S-173-26, S-173-27, S-173-28
- shipmill/shipmill#3635: S-173-29, S-173-30
- shipmill/shipmill#3636: S-173-31, S-173-32, S-173-33
- shipmill/shipmill#3637: S-173-34
- shipmill/shipmill#3638: S-173-35, S-173-36, S-173-37

## Verification

Checked on `main` with shipmill/shipmill#3730 and the pull request that adds this section: every test that names a criterion
ran and passed (`shipmill script specs coverage --spec 173` lists them), and the code named below was read. Each
line gives the pull request that built it. A comparison with an earlier release was run on that release's
published wheel, whose answers are kept as fixtures. The golden files were compared until the last pull
request, which deletes them.

- S-173-1: dropped in #3638, see S-173-37. shipmill/shipmill#3646 built it, and it held until then
- S-173-2: dropped in #3638, see S-173-37. shipmill/shipmill#3646 built it, and it held until then
- S-173-3: shipmill/shipmill#3646: `docs/v2-cases/gate.md`, its table "Lost fixes": each fix with the test that holds it or
  why it is struck; `tests/test_v2_cases.py` fails on a test that doesn't exist, holds
- S-173-4: shipmill/shipmill#3641: `tests/test_v2_imports.py`: the 16 modules are in `host`, and only the listed starts of a
  process are outside it, holds
- S-173-5: shipmill/shipmill#3649: `tests/test_worktrees.py`: 29 worktrees judged as 0.415.1 judged them, holds
- S-173-6: shipmill/shipmill#3650: `tests/test_s173_sandbox.py`: settings and grants as three releases built them, holds
- S-173-7: shipmill/shipmill#3648: `tests/test_s173_credential.py`: the check, the pause and one an earlier release wrote, holds
- S-173-8: shipmill/shipmill#3660: `tests/test_s173_host_pauses.py`: pauses of all seven causes written by 0.417.0; that the wheel
  is held by v2's was run by hand and is kept beside the fixture, holds
- S-173-9: shipmill/shipmill#3653: `tests/test_s173_session_logs.py`: the end, denials and refusals of each recorded log, holds
- S-173-10: shipmill/shipmill#3663: `tests/test_s173_launch.py`: arguments, settings, prompt, folder and environment of 177 cases as
  0.417.0 gave them, holds
- S-173-11: shipmill/shipmill#3663: `tests/test_s173_launch.py`: a live, dead and stalled session, and a pid another process
  took, holds
- S-173-12: shipmill/shipmill#3651: `tests/test_s173_state_files.py`: each file 0.415.1 wrote is read and written back with the
  same bytes, holds
- S-173-13: shipmill/shipmill#3651: `tests/test_s173_state_files.py`: the keys of each file, holds
- S-173-14: shipmill/shipmill#3656: `tests/test_s173_start.py`: about 500 cases as 0.415.1 answered them, holds
- S-173-15: shipmill/shipmill#3655: `tests/test_s173_change_check.py`: 65 cases, each with its calls in order, as 0.415.1, holds
- S-173-16: shipmill/shipmill#3658: `tests/test_s173_precheck.py`; `commands/state_watch.py` and `commands/gate.py` read: both use the
  command's `read`, holds
- S-173-17: shipmill/shipmill#3658: `tests/test_s173_command.py`: the real command's tick beside its running session calls `gh` not
  once; `tests/test_s173_tick_sessions.py`: only a renewal that is due asks GitHub, holds
- S-173-18: shipmill/shipmill#3652: `tests/test_s173_18_sweep_writes.py`: titles, bodies and labels as the release wrote them, holds
- S-173-19: shipmill/shipmill#3659: `tests/test_s173_walk.py`, holds
- S-173-20: shipmill/shipmill#3664: `tests/test_s173_listing.py` and `tests/test_s141_listing.py`: the JSON and both views as
  0.417.0 printed them, holds
- S-173-21: shipmill/shipmill#3674 and shipmill/shipmill#3680 against the golden files; now each case is held by
  the tests `docs/v2-cases/gate.md` names, or struck there with a reason, holds
- S-173-22: shipmill/shipmill#3674 and shipmill/shipmill#3680: `tests/test_s173_tick_rules.py`, holds
- S-173-23: shipmill/shipmill#3680 against the golden files; now `tests/test_s173_tick_launching.py` and
  `tests/test_s173_tick_launch_many.py`, holds
- S-173-24: shipmill/shipmill#3685: `tests/test_s173_run_recording.py`: `ERROR` with its fix; `tests/test_s173_run_after.py`: a
  prune and a catch-up that fail; `tests/test_s173_run_journal.py`: a journal that fails, holds
- S-173-25: shipmill/shipmill#3692: `tests/test_s173_command.py` runs the command in a process of its own, with stand-ins for
  `claude` and `gh`; the old modules are gone, holds
- S-173-26: dropped in #3634, see choice 1
- S-173-27: dropped in #3634, see choice 1
- S-173-28: dropped in #3634, see choice 1
- S-173-29: shipmill/shipmill#3730: `tests/test_s173_19_limit_pauses.py`, holds
- S-173-30: shipmill/shipmill#3730: `tests/test_s173_19_limit_pauses.py`, holds
- S-173-31: shipmill/shipmill#3722: `tests/test_s173_what_the_record_says.py`, holds
- S-173-32: shipmill/shipmill#3722: `tests/test_s173_what_the_record_says.py`: the walk's listing and `state triage`, holds
- S-173-33: shipmill/shipmill#3722: D-240 and `docs/gate-walk.md`, read by `tests/test_s173_what_the_record_says.py`, holds
- S-173-34: shipmill/shipmill#3723: `tests/test_s173_recorded_waits.py`: no shipped file names the label, holds
- S-173-35: the pull request that adds this section: `tests/test_v2_imports.py`, for imports and for starts of a
  process, holds
- S-173-36: the same: `tests/test_v2_imports.py`, for each module of section 4's first list, holds
- S-173-37: the same: `tests/test_v2_imports.py` for the files and the measures; `docs/v2-cases/gate.md`: each
  case was read against the tests its row names, and is held by them or struck with a reason;
  `tests/test_v2_cases.py`: a named test exists, holds
