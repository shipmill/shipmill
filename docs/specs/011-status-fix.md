# S-011: every non-OK status row carries a fix

status: built

## Problem

`shipmill status` (specs 008 and 009) names what is wrong but often not what to do about
it. The update hint from #233 is the model: a `SHIPMILL_OUTDATED` row prints the exact
command, scoped to the folder it must run in (D-23). Most other rows stop at the fact
(`to land #409`, `parked #26`, `WORKTREE_STALE ... 1 commit(s) not landed`, `BOT_FAILED
failure: <url>`), so a person has to work out the fix, and an agent reading `--json` has
nothing to run or propose. Nothing stops the next new check from shipping without a hint
either. Seen on romamo/treaty at 0.33.0; filed as #242.

## Behaviour

Two layers carry a fix: github-ship-watch's rows
(`skills/github-ship-watch/scripts/watch_state.py`), which `shipmill status --rows` and
`--json` print and the gate and `fleet.py` read, and the summary `shipmill status` prints
(`src/shipmill/status.py`). A fix is one line of text: an exact command where one exists,
otherwise the decision to make, naming what it is about. A fix never runs: `status`
writes nothing (spec 008), and the watch's repairs stay its "watch" scope.

### A fix works from any folder

Every command in a fix names its target, so it works wherever the reader runs it (D-23):
a `gh` command names the repo (`-R owner/name`, or the repo as its argument), a `git`
command names its checkout (`git -C <path>`), and a command that only works in one folder
says so (`in <folder>: ...`, as `SHIPMILL_OUTDATED` already does). A fix is built from
trusted values only: the repo, issue and pull request numbers, run ids, tags, paths,
config keys, and states. It never quotes an issue's or a pull request's title, body, or
comments (D-16).

### watch_state.py: the `fix` field

`Row` gains `fix`, a string or None. `--json` prints it on every line as `"fix"`, a string
or `null`, beside `state`, `subject`, `detail`, and `agent`, whose values are unchanged:
the field is additive and no row's detail changes. The table (`--rows`) prints a row with
a fix as today, followed by an indented line `fix: <fix>`, except when the detail already
ends with that fix (the rows that carry it in their detail today print it once).

`FIXED`, a new set in the script, names the states whose every row carries a fix: every
state in `ACTION`, plus `HOLD`, `WORKTREE_STALE` (moved to `shipmill factory` by spec 044), and
`UNTRUSTED`. `Row` refuses to be
built with a `FIXED` state and no fix (a programming error the tests catch). `PRS_OPEN`
carries a fix only when no gate lands pull requests (below); every other state's fix is
null.

| State | Fix |
|---|---|
| `BOT_FAILED`, `OPERATE_FAILED` | `gh run rerun <id> --failed -R <repo>`, the id from the row's run URL (ship-watch's rule to rerun only a flaky failure, once, stays the skill's) |
| `BOT_STALLED` | `gh workflow run <workflow> -R <repo> -f lane=<lane> -f dry-run=false` with the lane the plan's decision names; for a non-shipmill bot, `gh workflow run <workflow> -R <repo>` |
| `WORK_BRANCH_STALE` | `/shipmill:github-ship-watch <repo>`, whose repair checks that no run owns the branch before it deletes it; no bare delete command |
| `NOT_PUBLISHED` | `gh run rerun <id> --failed -R <repo>` when the newest finished run on the tag (`gh run list -R <repo> --branch <tag>`) failed; otherwise `find the publish run for <tag>: gh run list -R <repo> --branch <tag>` |
| `UNANNOUNCED` | `/shipmill:github-ship-watch <repo>`, which posts the notices with `shipped.py` |
| `ISSUES` | `/shipmill:github-issue-triage <repo>` |
| `UNHEALTHY` | the decision: operate rolls `<env>` back after `[operate] rollback_after` failures; check its health check if it persists |
| `PROMOTION_DUE` | the approve or run command the row's detail already names |
| `INCIDENT_OPEN` | land the hotfix pull request linked to it (`#N`), or `/shipmill:github-issue-resolve <repo>#<issue>` when none is linked |
| `POSTMORTEM_DUE` | `/shipmill:github-ship-watch <repo>`, which drafts the postmortem with its `Incident: <repo>#<issue>` line |
| `NEEDS_DECISION` | answer the needs-decision question on each item named |
| `BRANCH_DELETE_OFF`, `SHIPMILL_OUTDATED`, `GATE_NO_APP`, `SKILL_SHADOWED` | the fix the detail already carries, unchanged |
| `HOLD` | the decision: close `#N` when the factory may go on (`gh issue close <N> -R <repo>`) |
| `WORKTREE_STALE` | `git -C <path> log origin/<branch>..HEAD` to see the unlanded work, then push it and open a pull request, or `git worktree remove <path>` |
| `UNTRUSTED` | review them in an interactive session: `/shipmill:github-issue-triage <repo>` for issues, `/shipmill:github-pr-triage <repo>` for pull requests |
| `PRS_OPEN`, by the effective `[autonomy] land` (S-040-9, S-040-11; it replaced the deprecated `[agents] prs`) | with no `[agents]`: `add [agents] to .github/shipmill.toml for a gate to land them, or land them by hand: /shipmill:github-pr-triage <repo>`; under `observe`: `set land = "propose" or "act" in [autonomy], or land them by hand: /shipmill:github-pr-triage <repo>`; under `propose`: `merge each pull request labelled shipmill-ready once you have read it, or set land = "act" in [autonomy] in .github/shipmill.toml`; under `act`, none |

Amended by #2393: a `BOT_FAILED` row for a failed release run whose version tag already
landed no longer gets `gh run rerun <id> --failed -R <repo>`, which land refuses with
`<tag> exists on origin already`. The tag is the run's when land made its release commit on
the run's head commit: the tag's commit's first parent, read from the checkout, is the head SHA
the run's jobs carry. Never the order runs started in or their clocks: a run a merge started
during the run's CI, or land's own push started seconds after the tag, has another head, and
so does a newer run that failed in its CI without tagging, which keeps its rerun. Only a tag
created since the run started (a minute early, for the runner's clock) can be its, so a run with
none reads nothing more; a run whose jobs can't be read, or a tag whose parent can't, gets the
landed fix. Its fix reads `<tag> is on origin already, so land refuses a rerun of run <id>;
finish the release instead: ` and then what is left, in land's order, from the policy's rule
for the lanes that cut the tag (the stable lane and hotfix for a stable version, rc for a
pre-release, dev for a `.devN`) and their `[environments]`: the GitHub release when the lane
makes one and the tag has none (`shipmill notes --version <v> > <tag>-notes.md, then gh
release create <tag> -R <repo> --verify-tag --title <title> --notes-file <tag>-notes.md`,
`--prerelease` for a pre-release), then the lane's `dispatch` workflows started (`gh workflow
run <workflow> --ref <branch> -f tag=<tag> -R <repo>`) and each environment's deploy started
on the tag (`gh workflow run <workflow> --ref <tag> -f tag=<tag> -f environment=<name> -R
<repo>`); with the release there, the tag's publish: nothing once PyPI lists it, `wait for its
<workflow> run to finish` while its `PUBLISHING` row's grace period lasts, the rerun of the
failed run on the tag the `NOT_PUBLISHED` row's lookup finds, else the `dispatch` workflows
started again; then each deploy, `unless a <workflow> run on <tag> deployed <name> already, `;
then `once <tag> is published, ` the lane's `after_publish` workflows started on the branch;
and last `gh run view <id> --log-failed -R <repo> shows where land stopped`. When the run's
only failed jobs are land.yml's jobs after land (`close-proposal`, `cleanup`, `upgrade`,
`milestone`), the rerun reruns them alone and stays the fix. A release run that failed before
its tag reached origin keeps the rerun, and so does `OPERATE_FAILED`.

The other consumers of the rows:

- `src/shipmill/gate.py` keeps its fingerprint (state, subject, detail) and its session
  prompt (state and subject only, #114) as they are: `fix` enters neither, so adding it
  changes no gate decision
- `skills/github-ship-watch/scripts/fleet.py` accepts a row with the `fix` key (its
  `ROW_KEYS` check is exact today, so it would refuse every line); its own report is
  unchanged
- `skills/github-ship-watch/SKILL.md` says each row's `fix` is what to give the user, and
  its repair table stays the agent's procedure

### watch_state.py: a transient GitHub error

A `gh` read in `watch_state.py` (the script reads and never writes GitHub) that exits
non-zero with a server or network error on its stderr (`HTTP 5xx`, a timeout, a reset or
refused connection, an unexpected EOF) is retried once after a short pause. When the retry
fails too, the script exits 2 as today, and its error line ends `transient GitHub API
error: rerun`. Any other failure (auth, not found, a bad query) fails at once, as today.
`status`'s own `gh` reads (`gh pr list`, `gh repo view` in `src/shipmill/status.py`)
follow the same rule.

### Every script: a rate limit, read from GitHub's headers

Added by #2119. Every script and the package run `gh` through
`skills/github-ship-watch/scripts/gh_call.py` (#2117), which reads a rate limit from
GitHub's answer rather than from gh's stderr:

- A single-page `gh api` read runs with `--include` after `api`: a GET, by default or by an
  explicit `-X GET` beside its fields, never with `--paginate`, `-i`/`--include`, `--silent`
  or `--verbose`, never a GraphQL query, and never a mutation (`-X`/`--method` other than
  GET, or `-f`/`-F`/`--field`/`--raw-field`/`--input` without an explicit GET). The status
  line and the header block, up to the first empty line, come off its stdout onto the
  result (`status`, `headers` by lower-case name), so the caller reads the body as gh prints
  it without `--include`
- A read GitHub refused with a 403 or 429 for a rate limit waits as `Retry-After` says (its
  seconds or its date), or until `X-RateLimit-Reset` once `X-RateLimit-Remaining` is `0`,
  when that wait is 60 seconds or less, and runs once more. A longer wait, or a second
  refusal, fails at once, its stderr on one line ending `rate limited: resets in <n> s`. A
  403 without those headers (a permission) fails as gh gave it, and a mutation is never run
  twice
- The wait applies once, in one place: `metrics.py` and `retro.py` back off a secondary
  limit 60, 120, then 240 seconds (S-112-10) around GraphQL, `--paginate`, and list reads,
  which run without `--include`, so `gh_call.py` adds no wait to theirs; a refusal the gh
  budget shim (spec 114) already ran again after its own wait, or one a runner `gh_call.py`
  wraps already named, is not waited on again

### status: the summary's fixes

Every reason the verdict has, STUCK or WAITS ON YOU, carries a fix: in `status.py` a
reason is a value with its text and a required fix, so a reason without one doesn't type
check, and a test builds every reason the report can give and fails on an empty fix.
WORKING and IDLE reasons need none.

The summary shows a fix as an indented line `fix: <fix>` under the line it clears, aligned
with the values. A group whose items share one fix (`needs decision`, say) shows it once,
after its last item; an item with its own fix shows it after that item. A row placed under
`other` shows its row's fix the same way.

Lines whose fix `status.py` builds itself:

- **landing**: when `PRS_OPEN` lists pull requests and no gate lands them, the landing line
  (and the `to land` reason) is followed by `fix: set prs = true under [agents] in
  .github/shipmill.toml, or land them by hand: /shipmill:github-pr-triage <repo>`. With
  `[agents] prs = true`, or no pull request waiting, there is no fix
- **gate**, by its problem: not loaded, no fix, since a job installed but not loaded is off,
  the maintainer's choice, and no problem (#2592, the maintainer's answer of 2026-12-10,
  option 1 `off`; `launchctl bootstrap gui/<uid> <plist>` before it); stale,
  `launchctl kickstart gui/<uid>/<label>`; a failed run or tick, `tail -n 50 <log>` to read
  the error; `WAITING`, `claude attach <id>`; no job on this Mac, `<cli> launchd <repo>` (as
  today). A wait for a retry, such as an `UNCHANGED` tick's, is a wait and no problem, so it
  has no fix (#4028, the maintainer's answer of 2027-01-01): the notice names the items and
  what the gate waits for, such as a time (S-009-63). It was a problem here, whose fix was to read the
  last session
- **github app**: a failed App check, `<cli> app-install <repo>` to check the App's
  install; no App, shipmill-setup's App step (`<cli> app-create`, then `app_id` in
  `[agents]`), as D-19 says; under `identity = "none"` the identity choice the watch names
  (remove the `[agents]` prompt, or choose an App or `identity = "host"`), and under
  `identity = "host"` no fix, as D-98 says (#3979)
- **shipmill**: an outdated CLI's fix names the form actually installed (#238): `uv tool
  upgrade shipmill` when the CLI running is a `uv tool install` (`cli_command()` returns
  the bare `shipmill`), else `uv tool install shipmill`
- **repo**: `N behind` reads `N behind: git -C <checkout> pull --ff-only` in place of `(git
  pull)`, naming the checkout `--repo` points at

`<cli>` is `cli_command()`'s form, as the hints print it today.

### status: the item lines say more

These lines aren't reasons, but they gain what the person needs to act on them, from data
the report already reads or one more field of a read it makes:

- **to land**: each pull request GitHub reports `BEHIND` its base (`mergeStateStatus`, added
  to the `gh pr list` fields `status.py` reads) reads `#N <link> behind <branch>: gh pr
  update-branch N -R <repo>`; one reported `DIRTY` reads `#N <link> conflicts with
  <branch>: needs a rebase`. Any other state, `UNKNOWN` included (GitHub computes it
  lazily), adds nothing
- **in progress**: each issue names the open pull requests that cover it, from
  `triage_state.py --json`'s `note` (the `#M:open` entries): `#389 <link> → #409 <link>`
- **parked**: a `BLOCKED` issue names what it waits on from the same `note` (`waits on
  owner/repo#N (open)`) and that it unblocks when those close or merge; one only
  `labelled blocked` reads `labelled blocked: gh issue edit N -R <repo> --remove-label
  blocked once it can go on`. `POSTPONED` reads `postponed` and `TRIAGED` reads `triaged`
- **drafts**: each draft reads `#N <link>: gh pr ready N -R <repo> once it is ready`

### The gate's QUIET line

When the gate finds no work but `PRS_OPEN` lists pull requests it doesn't land (`[agents]
prs` not true), its decision line in `src/shipmill/gate.py` reads `QUIET: nothing needs an
agent; N pull request(s) wait to land, landing off ([agents] prs = false)`. It still
starts with `QUIET: `, which `status` and the log readers match. With no pull request
waiting it is unchanged.

## Acceptance criteria

- S-011-1: every line `watch_state.py --json` prints has a `fix` key, a string or `null`,
  and its `state`, `subject`, `detail`, and `agent` are the same as before for the same
  inputs
- S-011-2: `watch_state.py`'s `FIXED` holds every state in `ACTION` plus `HOLD`,
  `WORKTREE_STALE` (moved to `shipmill factory` by spec 044, #731), and `UNTRUSTED`; building a `Row` with a `FIXED` state and no fix
  raises; and a test fails when a state is in `ACTION` but not in `FIXED`
- S-011-3: for each state in `FIXED`, a test builds its row through the script's own row
  code and finds the fix the table under Behaviour names
- S-011-4: a `BOT_FAILED` or `OPERATE_FAILED` row's fix is `gh run rerun <id> --failed -R
  <repo>` with the id of the run its detail links
  - Amended by #2393: a failed release run whose version tag landed (the tag's commit's first parent is the run's head commit, never matched by start order or clocks) gets the landed-tag fix the Behaviour table's amendment names (the GitHub release, the publish, the lane's environment deploys, then the after_publish workflows, from the policy's lanes and `[environments]`), never a rerun land refuses, unless its only failed jobs come after land (`close-proposal`, `cleanup`, `upgrade`, `milestone`), read from the run's jobs only when a tag was created since it started, which keep the rerun
- S-011-5: a `NOT_PUBLISHED` row's fix is `gh run rerun <id> --failed -R <repo>` when the
  newest finished run on the tag failed, and the `gh run list -R <repo> --branch <tag>`
  decision otherwise
- S-011-6: dropped in #731, see S-044-7 (the fix moved to `shipmill factory`'s worktrees line)
- S-011-7: a `PRS_OPEN` row's fix follows the effective `[autonomy] land` (S-040-9,
  S-040-11), whatever `[agents] prs` says: with no `[agents]` it names adding `[agents]` and
  `/shipmill:github-pr-triage <repo>`; under `observe`, `[autonomy] land` and
  `/shipmill:github-pr-triage <repo>`; under `propose`, merging the pull requests labelled
  `shipmill-ready`; and it is null under `act`
- S-011-8: every `gh` command in a fix names the repo, every `git` command names `-C
  <path>`, and no fix contains an issue's or pull request's title (a test with titles
  holding a marker string finds it in no fix)
- S-011-9: the table (`--rows`) prints `fix: <fix>` on an indented line after a row with a
  fix, and doesn't when the row's detail already ends with that fix
- S-011-10: `fleet.py` reads `watch_state.py --json` lines with the `fix` key, and the
  gate's fingerprint and session prompt are the same with or without a `fix` on the rows
  - Amended by spec 046 (D-57): the prompt names its one item with the item's fix line, built from trusted values only (S-046-13); the fingerprint is still the same with or without a fix
- S-011-11: a `gh` read in `watch_state.py` that fails with an `HTTP 5xx`, timeout, or
  connection error on stderr is run once more; a second failure exits 2 with an error line
  ending `transient GitHub API error: rerun`; an auth or not-found failure is not retried.
  `status.py`'s `gh pr list` and `gh repo view` reads do the same
- S-011-12: every STUCK and WAITS ON YOU reason `status.py` gives has a non-empty fix, a
  test that builds each kind of reason fails when one has none, and the summary shows each
  fix on an indented `fix:` line after the line it clears, once per group sharing it
  - Amended by #3967: the fix of a problem and of a notice is a field of its own, and a `waits_on_you` item's is its `step`
- S-011-13: with pull requests in `PRS_OPEN` and no gate landing them, the landing line is
  followed by a `fix:` line naming `prs = true` under `[agents]` in `.github/shipmill.toml`
  and `/shipmill:github-pr-triage <repo>`; with `prs = true` no fix follows it
- S-011-14: each gate problem's fix is the one Behaviour names: `launchctl bootstrap` when
  not loaded, `launchctl kickstart` when stale, `tail -n 50 <log>` after a failed run or
  tick, `claude --resume <id>` in an `UNCHANGED` cooldown, `claude attach <id>` when
  `WAITING`, and `<cli> launchd <repo>` with no job on this Mac; a failed App check's fix
  is `<cli> app-install <repo>` and a missing App's names `app-create`
  - Amended by #2592 (the maintainer's answer of 2026-12-10, option 1 `off`): a job that isn't loaded is no gate problem and has no fix, in place of `launchctl bootstrap`
  - Amended by #3979 (D-98): a missing App has no fix under `identity = "host"`, and under `identity = "none"` its fix is the identity choice the watch and setup name, in place of `app-create`
  - Amended by #4028 (the maintainer's answer of 2027-01-01: a wait for a retry is a wait, not a problem): an `UNCHANGED` tick is no gate problem and has no fix, in place of `claude --resume <id>`
- S-011-15: an outdated CLI's fix is `uv tool upgrade shipmill` when `cli_command()` returns
  `shipmill`, and `uv tool install shipmill` when it returns the uvx form
- S-011-16: the repo line reads `N behind: git -C <checkout> pull --ff-only` with the
  checkout `--repo` names
- S-011-17: dropped in #3967: a pull request's merge state is the merge gate's to say, and `status` gives its step (S-009-37)
- S-011-18: each `in progress` issue names its open pull requests from `triage_state.py`'s
  note as `→ #M <link>`, and each `parked` `BLOCKED` issue names what it waits on, or the
  `gh issue edit N -R <repo> --remove-label blocked` command when it is only labelled
  blocked
  - Amended by #3967: each is in `waits_on_others` with the item it waits on in `waits_for` (S-009-37), its first open
    pull request for one in progress, in place of the `→ #M <link>` line. One only labelled blocked waits on `person_takes_up`,
    with no `--remove-label blocked` command: no fact says that it can go on, so it is no step the maintainer can take now
- S-011-19: dropped in #3967: a draft in no row waits on the person who opened it (S-009-37)
- S-011-20: the gate's decision with no work and pull requests in `PRS_OPEN` it doesn't land
  reads `QUIET: nothing needs an agent; N pull request(s) wait to land, landing off
  ([agents] prs = false)`, and with none waiting reads `QUIET: nothing needs an agent` as
  before
  - Amended by spec 046 (D-57): the line ends with how far the walk went, `; read tiers 1-8` (S-046-18)
  - Amended by D-69 (#921): no tier 8, so a walk that read every tier ends `; read tiers 1-7`
- S-011-21: `gh_call.py` runs a single-page `gh api` read with `--include` after `api`, and
  no mutation, GraphQL query, `--paginate` read, or read already given `-i`, `--include`,
  `--silent`, or `--verbose`; the status and headers come off its stdout, CRLF or LF, from
  an `HTTP/2.0` or `HTTP/1.1` status line, up to the first empty line, so the caller's
  stdout is the body as gh prints it without `--include`, a body that looks like a header
  block included
- S-011-22: a read refused with a 403 or 429 waits as `Retry-After` says, or until
  `X-RateLimit-Reset` once `X-RateLimit-Remaining` is `0`, when that is 60 seconds or less,
  and runs once more; a longer wait or a second refusal fails at once, its stderr ending
  `rate limited: resets in <n> s`; a 403 or 429 without a wait in its headers is not run
  again, nor is a mutation
- S-011-23: the reads `metrics.py` and `retro.py` back off (S-112-10) run without
  `--include` and get no wait from `gh_call.py`, so their waits are the only ones; a refusal
  the gh budget shim already ran again, or one a wrapped runner already named, is not waited
  on again; no wait is longer than 60 seconds

## Out of scope

- A stable lane with `milestone = true` and no milestone for its next version: a new
  finding, not a fix for a row that exists. Telling it needs the version the planner would
  cut, which `watch_state.py` doesn't read; it goes to its own issue, for `shipmill plan`
  or `doctor` to report
- Unprefixed skills shadowed by a link (#236): main already reports them as
  `SKILL_SHADOWED` with their fix (#241); this spec only copies that fix into `fix`
- Why a pull request is a draft: GitHub records no reason, so the drafts line gives only
  the command that ends it
- A JSON form of `status`'s own reasons (the gate's job, the App check, the CLI's
  version): `--json` stays `watch_state.py`'s lines (S-009-14), now with `fix`; a summary
  in JSON is its own change
- Moving the fixes that five rows carry in their detail (`BRANCH_DELETE_OFF`,
  `SHIPMILL_OUTDATED`, `GATE_NO_APP`, `SKILL_SHADOWED`, `PROMOTION_DUE`) into `fix` alone: the details stay
  as they are, so nothing that reads them changes
- `fleet.py report` printing the fixes, and a retry in `triage_state.py` or other scripts:
  each is a change of its own
- Running a fix: `status` writes nothing (spec 008), and the watch's repairs stay under the
  user's words

## Decisions relied on

- D-3: prose calls the release automation shipmill
- D-4: the fixes name `.github/shipmill.toml` as the one config file
- D-212 (supersedes D-91): a stale worktree is the person's to finish or remove; the fix says how, never does it
- D-14: `status` writes nothing, so it still runs as the user's `gh`
- D-15: a hold is the person's to lift; its fix is the decision and the close command
- D-16: a fix never quotes untrusted issue or pull request text, and untrusted items go to
  an interactive session
- D-98 (supersedes D-19): a gate without an App is unfinished setup; its fix is the App step
- D-50 (superseding D-44, which superseded D-43, which superseded D-35): each fix works when run where it says, as the plugin update's already does
- D-124: the gh budget's entry point waits out a reset up to 5 minutes before a call; `gh_call.py`'s wait, after a refusal, stays within a minute and adds none to the shim's secondary-limit waits (S-011-23)

## Issues

- shipmill/shipmill#258: S-011-1, S-011-2, S-011-3, S-011-4, S-011-5, S-011-6, S-011-7, S-011-8, S-011-9
- shipmill/shipmill#259: S-011-12, S-011-13, S-011-14, S-011-15, S-011-16, S-011-17, S-011-18, S-011-19
- shipmill/shipmill#260: S-011-10, S-011-20
- shipmill/shipmill#261: S-011-11
- shipmill/shipmill#2119: S-011-21, S-011-22, S-011-23

## Verification

Checked on main after #271, #270, #284, and #287 merged (0.37.0): `uv run pytest -q -k
s011` passes all 131 selected tests, and the code each criterion names was read on main
(`skills/github-ship-watch/scripts/watch_state.py`, `skills/github-ship-watch/scripts/fleet.py`,
`src/shipmill/status.py`, `src/shipmill/gate.py`). `specs.py coverage --spec 011` lists a
test for every criterion.

- S-011-1: `test_s011_1_every_json_line_adds_a_fix_and_keeps_the_rest`, passing; `Row.json()` adds `fix` beside the four keys
- S-011-2: `test_s011_2_every_action_state_is_fixed_and_a_fixed_row_needs_its_fix`, passing; `FIXED = ACTION | {"HOLD", "WORKTREE_STALE", "UNTRUSTED"}` and `Row.__post_init__` raises without a fix
- S-011-3: `test_s011_3_each_fixed_state_carries_the_fix_behaviour_names`, passing
- S-011-4: `test_s011_4_a_failed_runs_fix_reruns_the_run_its_detail_links`, passing; `rerun_fix` reads the id from the run URL. Amended by #2393: `tests/test_s011_4_landed_tag.py`'s `test_s011_4_a_failed_release_run_whose_tag_landed_names_what_is_left`, `test_s011_4_a_landed_run_without_its_github_release_names_the_release_first`, `test_s011_4_a_landed_runs_fix_waits_while_its_publish_may_still_run`, `test_s011_4_a_landed_run_whose_only_failed_jobs_follow_land_keeps_the_rerun`, `test_s011_4_a_run_that_failed_before_its_tag_reached_origin_keeps_the_rerun`, `test_s011_4_the_landed_steps_come_from_the_policy_lanes_that_cut_the_tag` and `test_s011_4_the_landed_reads_go_through_the_forge` prove the landed-tag fix; `tests/test_s011_4_landed_tag_run.py`'s `test_s011_4_a_tag_is_the_runs_whose_head_its_release_commit_was_made_on`, `test_s011_4_clock_skew_never_moves_a_tag_to_the_run_lands_push_started`, `test_s011_4_a_newer_run_that_failed_in_ci_keeps_its_own_rerun`, `test_s011_4_a_run_whose_land_never_ran_keeps_its_rerun_on_a_shared_head`, `test_s011_4_a_tag_older_than_the_run_reads_nothing`, `test_s011_4_a_tag_naming_no_version_land_cuts_is_never_the_runs`, `test_s011_4_unreadable_linkage_names_the_steps_as_unreadable_jobs_do`, `test_s011_4_the_landed_fix_names_the_lanes_environment_deploys_in_lands_order`, `test_s011_4_the_deploys_come_from_the_policys_environments_for_the_tags_lane` and `test_s011_4_the_linkage_reads_the_jobs_head_and_the_tags_parent` prove the tag is matched by head commit and the deploys are named
- S-011-5: `test_s011_5_a_missing_releases_fix_reruns_a_failed_publish_or_says_where_to_look`, passing
- S-011-6: dropped in #731; `test_s044_12_the_worktrees_line_counts_kept_shipmill_ones_with_one_fix` checks the fix that replaced it in #1674, one pointing at `shipmill worktrees`
- S-011-7: `test_s011_7_open_prs_carry_a_fix_by_the_land_level`, passing (amended by #693 after #691 moved the fix to `[autonomy] land`)
- S-011-8: `test_s011_8_every_fix_names_its_target_and_quotes_no_title` and `test_s011_8_a_proposals_fix_never_copies_a_shell_word_from_its_body`, passing
- S-011-9: `test_s011_9_the_table_prints_a_fix_line_unless_the_detail_ends_with_it`, passing; `Row.text()` skips the line when the detail ends with the fix
- S-011-10: `test_s011_10_fleet_reads_the_lines_watch_state_prints_with_their_fix` and `test_s011_10_a_fix_changes_neither_the_fingerprint_nor_the_prompt`, passing; `gate.fingerprint` hashes state, subject, and detail only
- S-011-11: the `test_s011_11_*` tests in `tests/test_gh_call.py` (moved there from `tests/test_ship_watch.py` by #2117, which runs every script's gh through `gh_call.py`) and `tests/test_ship_watch.py`, and the three in `tests/test_status_fix.py`, passing
- S-011-12: the six `test_s011_12_*` tests in `tests/test_status_fix.py`, passing; `status.Reason` requires a non-empty `fix`
- S-011-13: `test_s011_13_a_pull_request_carries_the_landing_fix_only_when_no_gate_lands`, passing
- S-011-14: `test_s011_14_each_gate_problem_has_its_fix` and `test_s011_14_a_job_without_a_log_points_at_launchd`, passing
- S-011-15: `test_s011_15_an_outdated_cli_names_the_form_installed`, passing
- S-011-16: `test_s011_16_the_repo_line_pulls_in_the_checkout_named` and `test_s011_16_the_repo_lines_fix_catches_up_off_the_default_branch_too`, passing; with another branch checked out the line reads `git -C <checkout> fetch origin <branch>:<branch>`, since a pull there would pull the wrong branch
- S-011-17: dropped in #3967
- S-011-18: `test_s011_18_in_progress_names_its_pull_requests_and_parked_says_why` and `test_s011_18_no_title_reaches_the_summary`, passing, as #3967 amended it: the first asserts the `waits_on_others` entry of each, `person_takes_up` for the one only labelled blocked
- S-011-19: dropped in #3967
- S-011-20: `test_s011_20_quiet_names_the_pull_requests_no_gate_lands` and `test_s011_20_quiet_with_no_pull_request_waiting_reads_as_before`, passing
- S-011-21: the `test_s011_21_*` tests in `tests/test_gh_call_limit.py`, passing; checked by hand against gh 2.106.0 too, where `spawn`'s stdout equals plain `gh api`'s for a 200, a 404, and a `-X GET` search
- S-011-22: the `test_s011_22_*` tests in `tests/test_gh_call_limit.py`, passing, with the pause and the clock injected
- S-011-23: the `test_s011_23_*` tests in `tests/test_gh_call_limit.py`, passing; the S-011-23 test runs `metrics.patient` around a refused GraphQL read and finds its 60, 120, 240 s waits alone
