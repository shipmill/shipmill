# Release lanes

The reference for shipmill's release side: lanes, the policy file, environments, operate,
autonomy, versions, and the CLI. To set it up, start with [install.md](install.md).


Release lanes for projects that keep a hand-written CHANGELOG. Every pull request adds its
own entry under Unreleased; a policy file decides when each lane releases, and shipmill's
reusable GitHub Actions workflows cut the release, run your CI on it, tag it, and publish
it.

| Lane | Version | Released from | Typical trigger |
|---|---|---|---|
| `dev` | `1.5.0.dev412` | main's head | after every batch of merges |
| `rc` | `1.5.0rc2` | main's head | each workday morning |
| `stable` | `1.5.0` | main's head after every green batch, or an rc with `promote_from` | after every batch of merges, a milestone, or by hand |
| `hotfix` | `1.4.1` | `release/1.4` plus the pull requests you name | by hand only |

Installers skip `dev` and `rc` versions unless asked, so a client who wants to try a change
first pins the pre-release, and everyone else gets each stable release, whose CI passed on
the exact release commit. A breaking change waits for the maintainer.

## How a release works

Every release is a **stamp commit**: a base commit plus the version files, the policy's
`version_lines`, and, for a stable release, the CHANGELOG section. CI runs on that commit
before anything is tagged.

- **Pre-releases (`dev`, `rc`) never touch main.** Their commit is reachable only from the
  tag, and their entries stay under Unreleased until a stable release
- **A stable release ships every green batch.** Once its trigger is due (`quiet_minutes =
  30` after the last merge, say), it stamps main's head, and the release is tagged only
  after CI passes on that commit. With `promote_from = "rc"` it stamps the commit the newest
  rc was built from instead, so it ships exactly the code the rc did (see
  [Stable releases](#stable-releases)). If main has not moved, main fast-forwards to the
  release; otherwise the release is tagged and a sync commit on main moves the released
  entries into the new section and points main's version at it
- **A breaking change waits for the maintainer.** A stable candidate with an entry under a
  `major` heading is proposed, never released by a trigger (below)
- **A hotfix** starts from `release/X.Y` (or the last `X.Y.Z` tag), applies each named pull
  request's change, takes their CHANGELOG entries, releases `X.Y.(Z+1)`, and syncs main the
  same way

### When something is wrong in a batch

The proof goes before the merge: CI and the review. After a release, escalate
in this order:

1. **Fix forward**: merge the fix; the next batch releases it
2. **Revert**: someone files a `release-blocker` issue, which holds `rc` and `stable`; the
   revert pull request removes the bad change and its CHANGELOG entry, and the next batch
   releases without it
3. **Hotfix**: when the fix can't wait for main, ship it alone from `release/X.Y`
4. **Rollback**: a deploy that fails its health checks rolls back to the previous release
   (see [Operate](#operate-health-bake-promotion-and-rollback))

## Stable releases

**A breaking change waits for the maintainer** (spec 029). A stable candidate is breaking
when its pending entries (at the rc's base, for a promotion) hold one under a `major`
heading in `[bump]`, `Breaking` by default; before 1.0 it moves the minor and is still
breaking. When a trigger makes the stable lane due, shipmill proposes it under `act` too,
with the cause "a breaking change waits for the maintainer's decision", in one "Ready to
release" issue that lists the breaking entries first. rc and dev still release beside it,
so the people who asked for the change can try it. The maintainer releases it by starting
the lane by hand, `gh workflow run release.yml -f lane=stable -f dry-run=false`; a run
started by a bot login skips it. A fix that can't wait goes out as a hotfix.

**`promote_from = "rc"`** makes the stable lane promote the newest rc after the last stable
release, whatever its age, once a stable trigger is due, stamped on the rc's base. It is the
choice for a repository that wants every stable release to be bit for bit a pre-release
people already installed (an app store build, say); it adds lead time without adding a
check unless someone runs the rc. When `.github/workflows/` changed between the rc and
main, stable skips, since the release's CI would run main's workflows on the rc's code; the
same run cuts the next rc, which carries the new CI, and the stable lane promotes that one
(D-28). A breaking promotion waits for the maintainer like any breaking candidate.

**`min_soak_days` was deprecated in 0.53.0**: a time soak checks nothing, since nobody runs
the rc in those days and shipmill reads no telemetry. 0.53.0 to 0.55.0 still honour it,
with a `doctor` warning; later releases refuse it, which turns off the stable lane alone
([Retired keys](#retired-keys)): the config loads without the key, `shipmill plan` says
`stable: off: <message>`, no run releases on stable, and the other lanes plan as they would.
`shipmill upgrade --apply stable-every-batch` migrates: it removes the line, keeps
`promote_from`, and adds `quiet_minutes = 30` only to a table with no trigger. A soak stays
only where something is observed during it, as `bake_minutes` does for
[environments](#environments).

## The policy

`.github/shipmill.toml`, read on every run. The shipmill CLI your Release workflow runs
comes from the `tool` input of `prepare.yml` and `land.yml` (default
`git+https://github.com/shipmill/shipmill@v0`), not from the `uses:` ref, so pinning
shipmill means setting both the `uses:` refs and `tool:`.

A caller on `@v0` takes each stable release on purpose: `@v0` and the default `tool` float
together, and `@v0` only ever names a version PyPI serves (D-50). The `uv` those workflows
run is not left floating: every `astral-sh/setup-uv` step pins one exact uv version, and this
repo bumps it in a reviewed pull request (D-80), so a broken uv release doesn't stop the
releases of every repo on `@v0` at once.

The keys:

```toml
requires = ">=0.57"               # optional: the oldest shipmill this file is written for (spec 031)
name = "demo"
mode = "release"                  # off | dry-run | release
branch = "main"
version_files = "pyproject"       # pyproject.toml + uv.lock, or "none" (tags and CHANGELOG only)
after_stamp = ["uv lock --check"] # run after the version is written; a failure stops the release

[changelog]
style = "keep-a-changelog"        # "## [1.2.0] - date" + compare links; or "dash": "## 1.2.0 — date"
fragments = "changelog.d"         # optional: one <name>.md per PR, pending with Unreleased (spec 013)

[bump]                            # how far the next version moves from the last stable one
from = "headings"                 # the pending entries' ### headings...
major = ["Breaking"]
minor = ["Added", "Changed", "Deprecated", "Removed"]
patch = ["Fixed", "Security"]
# from = "paths"                  # ...or whether files under these changed since the last stable tag
# minor_paths = ["schemas/*"]

[gates]
blocker_label = "release-blocker" # an open issue with it holds blocker_lanes
blocker_lanes = ["rc", "stable"]
freeze = ["2026-12-24..2027-01-02"]
freeze_lanes = ["dev", "rc", "stable"]
# veto_lanes = ["rc", "stable"]   # optional: a release waits for the veto window of each notify decision it ships (below)

[lanes.dev]
quiet_minutes = 30                # due once main has been quiet this long
dispatch = ["publish.yml"]        # workflows started with -f tag=v<version>

[lanes.rc]
schedule = ["Mon-Fri 07:00 Europe/Kyiv"]
github_release = true             # a GitHub release, marked pre-release

[lanes.stable]
quiet_minutes = 30                # main's head after every batch of merges
# promote_from = "rc"             # or: the newest rc's code, whatever its age
# milestone = true                # or: due once the milestone named "1.5.0" is done (below)
# close_milestone = true          # with milestone: the release closes its milestone (spec 068)
github_release = true
dispatch = ["publish.yml"]
# after_publish = ["move-major-tag.yml"]  # optional: started once each dispatch run passed (below)

[lanes.hotfix]                    # by hand only
github_release = true

[[version_lines]]                 # other lines a release rewrites; each matches exactly once
file = "README.md"
pattern = 'demo v\d+\.\d+\.\d+'
replace = "demo v{version}"       # also {name}, {semver}, {minor} (X.Y), {date}

[release]                         # optional: who a release lands as
app_id = 234567                   # the GitHub App; unset: the one in [agents] app_id (spec 172)

[bot]                             # optional: the git author of the commits shipmill makes
name = "github-actions[bot]"      # the default
email = "41898282+github-actions[bot]@users.noreply.github.com"
```

`[release] app_id` names the GitHub App a release pushes protected branches as, when the
repository [lands as an App](#protected-default-branch); without that opt-in it changes
nothing. It needs no `[agents]` section. `[bot]` sets only the name and email git records as
the author of the release commit, whichever identity pushes it.

With `mode = "release"` or `"dry-run"`, `version_files`, `[changelog]` (and its `style`),
`[bump]` (and its `from`), and at least one `[lanes.*]` are required. With `mode = "off"`,
such as a repo that uses only the agent side, each may be left out (#856): a table that is
there is still checked as above, and a command that releases (`prepare`, `land`, `notes`,
`sync`, `init --caller`) exits 2 naming the table it needs. `doctor` passes the checks of a
table left out with a note, such as `releases off (mode = "off"): no [changelog]`.

`requires` takes `">=X.Y"` or `">=X.Y.Z"`. A shipmill older than it exits 2 before it reads
any other key, naming the bound, its own version, and the commands that update the plugin and
the CLI, so a config that uses a newer key says "update" rather than "unknown keys".
`shipmill init` writes it at its own `X.Y`; `shipmill upgrade --apply <id>` raises a lower
one to the upgrade's version.

A lane's `dispatch` workflows all start at once, right after the tag is pushed, and land
waits on none of them. `after_publish` is for what must not run before the release is
published, such as moving a floating major tag or another reference consumers follow
(D-50): land starts those workflows, the same way, only once every `dispatch` run of the
release has succeeded and, under `version_files = "pyproject"`, PyPI serves
`pyproject.toml`'s `[project] name` at the version. It waits up to 30 minutes in all,
reading each run GitHub named when it was dispatched; a run that fails, or doesn't finish in
time, or a version PyPI doesn't serve by then, fails the land job, names the run or the
URL, and leaves the `after_publish` workflows unstarted, with the `gh workflow run`
commands that start them once the release is out. `after_publish` needs a `dispatch` to
wait on and names no workflow `dispatch` also names. A lane without it lands as before.

A lane releases when one of its **triggers** is due (quiet time, a schedule window that
opened after its last release, a finished milestone) and no **gate** holds it. Any lane can
also be started by hand from the Release workflow, which skips the triggers but not the
gates. One run releases one lane, in the order hotfix, stable, rc, dev; GitHub's cron only
starts a run, and the policy decides whether a window is open. When the stable lane can't
work out what it would promote (an rc section it can't fold, say), the run goes on to rc and
dev and names the stable lane's error in its reason; it fails with that error only when no
other lane releases or proposes.

A milestone is done when it has no open issues and at least one closed, and, when specs in
`docs/specs/` belong to it, when its goal is built (spec 022). A spec belongs to the
milestone when its Issues section names an issue of the milestone, or an issue of the
milestone links the spec's file. Then each such spec must say `status: built` at main's head,
and each build issue it names in this repository must be closed as not planned, or closed
by a merged pull request whose merge commit is in the candidate's base (the rc's base, for
a promotion), or carry a trusted comment opening with the `close-confirmed` pair (D-29, agent-marked text alone since spec 160). Until
then the plan names what holds it, the first reason per spec, such as
`milestone 1.5.0: S-021's #40 is not in v1.5.0rc3`; once done, its reason names the specs,
`milestone 1.5.0 built: S-021, S-023`. A milestone no spec belongs to is done as before.

With `[agents]`, a merge that completes an **expedite outcome** is a trigger too (spec 070):
an accepted opportunity (`opportunity` and `planned`) whose `expedite` label a person added
is complete once every sub-issue is closed, and its completing merge is that of the pull
request that closed the last of them (or, with no sub-issue, the opportunity itself). When
the candidate holds that merge and the lane's newest tag doesn't, the stable lane is due with
the reason `expedite #N complete`, or, when stable promotes, the rc lane is, and the
promotion keeps its own triggers. It is read only when quiet time, the windows, and a
milestone made nothing due, in one GraphQL query of the issues labelled `expedite`; a
milestone still waiting, on its open issues or its goal, doesn't stop it, as it doesn't stop
quiet time, and every gate still applies. A config without `[agents]` reads nothing new.

`shipmill milestones` prints the same reasons as a MILESTONE_WAITING row. A stable release
made by another trigger ships what is merged and keeps its bump, so it can take an
unfinished goal's version: the open milestone, with issues still open, is then overtaken, and
`shipmill milestones` prints MILESTONE_OVERTAKEN with the milestone's number, the version the
lane cuts next, and the `shipmill gh api` command that renames the milestone to it. The
command only reads (`--json` prints one object, `{"milestones": [...], "error": null}`) and
reads nothing without a lane that sets `milestone = true`. github-ship-watch's
`watch_state.py` runs it, so `shipmill status`, its `--rows` and `--json`, and a watch pass
show both rows, and under "watch" the pass renames an overtaken milestone.

Spec 068 adds three readings. An open milestone titled a stable version whose tag exists,
with no open issues, prints MILESTONE_RELEASED with the `shipmill gh api` command that closes
it. When no open milestone is titled a stable version above the newest stable tag,
MILESTONE_MISSING names the version the lane cuts next and the command that creates its
milestone; creating it is the maintainer's step (D-32). A milestone whose open issues each
carry `shipmill-hold` or `needs-decision` is a hold, not unfinished work: it prints
MILESTONE_WAITING with one reason per issue, `milestone 1.5.0: #12 holds it (shipmill-hold):
<title>` or `milestone 1.5.0: #12 waits on a decision: <title>`, and `shipmill plan` names
the same reasons; a milestone with any other open issue waits with no row. A watch pass
reads both new rows: under "watch" it closes a released milestone once, as the App, and it
never creates a missing one, which it reports with the create for the maintainer.

A lane that also sets `close_milestone = true` closes the milestone itself (D-95). Once its
stable release X is tagged and published, after the `after_publish` workflows (D-50), the
`milestone` job of `land.yml` (`shipmill close-milestone`), which runs once the land job
succeeded, closes the open milestone titled X when it has no open issues. With open issues it
moves each to the open milestone titled the lowest stable version above X, then closes X;
closed issues stay in X. With open issues and no such milestone it writes nothing, and X
reads MILESTONE_OVERTAKEN as above. A pre-release, or no milestone titled X, reads and writes
no milestone. The Release run's summary says `milestone 1.5.0 closed`, or
`milestone 1.5.0 closed; #12, #14 moved to 1.6.0`. The `milestone` job sets no permissions,
so it runs with the caller's grant, like `close-proposal`: the writes need `issues: write` on
the caller's land job, which `shipmill doctor` warns about. A lane without the key calls
GitHub for nothing there, so a caller without that grant keeps working. A write that fails
fails the `milestone` job after the release, naming the `shipmill gh api` command that does
it, and MILESTONE_RELEASED carries the close until then; the release and the other jobs stand.

`[gates] veto_lanes`, empty by default, makes a lane wait for the veto window of each
`notify` decision it would ship (spec 059), since a published version can only be yanked.
**What a release ships** is read from GitHub alone: the merged pull requests whose merge
commit is in the candidate's base and not in the lane's newest tag (for a stable promotion,
from the newest stable tag to the rc's base), and the issues each closes; a lane with no tag
yet reads the pull requests merged in the last 168 hours. On each item, a comment carrying
a decided marker, `<!-- shipmill:decided zone=<id> until=<UTC time> -->` under its visible line, by the App
of `[agents] app_id` or by an OWNER, MEMBER, or COLLABORATOR (D-29), opens a window until its
`until`. A veto after the marker (an OWNER, MEMBER, or COLLABORATOR's comment whose first
word is `veto`, without the agent marker) keeps it open past `until`, until a newer trusted
comment opening with the `veto-handled` pair answers it. A trusted marker whose `until` isn't a
UTC time, or lies more than 168 hours after its comment, fails the plan with exit 2 naming
the item.

**The wait.** A lane in `veto_lanes` that a trigger made due and no gate holds skips while any
window it would ship is open, naming each item, its zone, and when its window ends, oldest
first, and the plan goes on to the next lane:

```
rc: 0.8.0rc17 waits for veto windows: #196 security until 2026-11-10 14:00 UTC
rc: 0.8.0rc17 waits for veto windows: #196 security vetoed, until the veto is handled
```

The trigger stays due, so the first run after every window has ended and every veto is
handled releases. A lane not in `veto_lanes` reads nothing new. The wait is a trigger's, not
a gate: **a person's hand start** (`gh workflow run release.yml -f lane=<lane>`, whose
triggering actor the workflow passes to `shipmill plan --actor`) reads no decisions and
releases inside a window, the way to ship an urgent fix. A hand start by a `<name>[bot]`
login, or one that names no actor, waits as a trigger does, so an agent that starts a lane
can't skip the window; `lane=policy` waits like a scheduled run. `hotfix` can't be in
`veto_lanes` (exit 2): a hotfix is started by hand, which never waits. A window ends on the
clock, not with a push, so a policy whose `veto_lanes` names an enabled lane needs **the
hourly tick** in `release.yml` (below), and `doctor` warns when it is missing. `doctor` also
prints a `gates` line naming the lanes, a WARN without `[agents] app_id`, since only a
person's own decided marker can then hold a release.

### Retired keys

A config that loaded keeps loading (D-63). A key shipmill retires is first deprecated: it
still loads, shipmill ignores it or reads it as its replacement, and `doctor` warns, naming
the replacement. A key no release of shipmill ever knew is still an error, so a typo fails
with exit 2, naming the key.

Refusing a deprecated key is the maintainer's decision under D-63, made on evidence that no
connected repo still relies on it, never on a release count, and no sooner than 14 days after the release that deprecated it (D-64). A refused key
turns off only its feature: the config still loads without the key, every other lane and
agent runs as it would, each command that loads the config prints
`shipmill: refused: <message>` once on stderr, and on a gate tick that reads the `[agents]`
config, the tick's line ends with `; refused: <key> (spec NNN)` (spec 052); since the gate
reads `[agents]` alone, `[agents] plugin_update` is the key a tick names. The refusal is an entry in `src/shipmill/refused.py`,
which names the key, the spec that removed it, what it turns off, and the fix, not a load
that raises. The commands that load the config strictly (spec 166, R-4) exit 2 on it instead,
and on a deprecated key, as on a key shipmill never knew: the refusal names the key and says to
take it out, and points to `shipmill upgrade`, which still runs there and lists the edit.
They are `autonomy`, `decide levels`, `window`, `roles`, `usage`, `product show` for goals and
non-goals without `--local`, and the release's own `settle-minutes`, `plan`, `milestones`,
`propose`, `prepare`, `land`, `close-proposal`, `close-milestone`, `notes` and `sync` (spec 174): a
repository whose config still holds such a key releases nothing until the key is taken out. The keys refused today:

| Key | Spec | Turns off | Fix |
|---|---|---|---|
| `[lanes.stable] min_soak_days` | 029 | the stable lane | delete it, or run `shipmill upgrade --apply stable-every-batch` |
| `[agents] plugin_update` | 031 | nothing: gate sessions load the installed plugin | delete it |

Each deprecated key or reading is an entry in `src/shipmill/deprecations.py`, which `doctor`'s
warnings come from, and `shipmill deprecations` reads it across the connected repos (spec 047):
for each entry, the repos whose `.github/shipmill.toml` on the default branch still relies on
it, each with its migrating upgrade's state there (`issue #N open`, `asked, waiting`, `not now`,
`declined`, `pull request #N open`, or `not proposed`), or `none of N repos`. It reads the repos
of this host's gate jobs, or those `--repo owner/name` and `--fleet <file>` (github-ship-watch's
fleet file) name, with `--host` adding the gate jobs' back; `--json` prints one object. It exits 0
when no repo relies on the deprecations asked about, 1 when one does, and 2, printing no report,
when a repo can't be read (no access, no config on the default branch, a config that fails to
parse) or there are no repos to read: an unread repo never counts as relying on nothing.

These upgrades retire old keys outright, keeping every other line of the config:
`shipmill upgrade --apply drop-agents-prs` deletes `[agents] prs` and adds nothing, and
`shipmill upgrade --apply drop-roadmap` deletes the `[roadmap]` table, from its header to the
next table's header, moving its `wip` to `[agents]` when `[agents]` exists and sets none (which
turns that limit on, as nothing reads `[roadmap]`). Six more take out the keys that had no
upgrade (spec 169), and none of them changes what shipmill does in the repo:

| Upgrade | Takes out | Puts in its place |
|---|---|---|
| `drop-notices` | the `[notices]` table; a comment after its last key stays | nothing |
| `drop-agents-plugin-update` | `[agents] plugin_update`, whatever its value | nothing |
| `drop-agents-credit` | `[agents] credit` | `author = "app"` for `credit = "decider"` with `app_id` set and no `author`; else nothing |
| `drop-agents-notify` | `[agents] notify` | nothing |
| `drop-agents-remind-hours` | `[agents] remind_hours` | nothing |
| `drop-agents-state-labels` | `[agents] state_labels` | nothing |

A comment at the end of a removed key's line goes with it. Each is its deprecation's migrating
upgrade, save `drop-agents-plugin-update`, whose key is refused, so the sweeps propose it wherever
a config sets the key. Accept them: a coming release's commands read the config strictly and exit 2
on any of these keys (spec 169 section 4). `shipmill upgrade` still runs on such a config.

One upgrade edits workflows instead of the config. A shipmill whose major version is above the one a
workflow pins (`uses: shipmill/shipmill/.github/workflows/land.yml@v0`) offers `workflows-major`:
`shipmill upgrade --apply workflows-major` moves those `uses:` lines to its own major version, writes
`.github/workflows/shipmill-land.yml` anew where a workflow calls it, and changes nothing else. No
0.x release offers it, and an exact tag, a commit or a branch after the `@` is left alone.

To retire a key:

1. Release the upgrade that migrates a config off it, an entry in `src/shipmill/policy/upgrade_catalogue.py`
   that the deprecation names
2. Let the gates' sweeps propose it: each opens the upgrade's `shipmill-upgrade` issue in its
   repo within `[agents] sweep_hours`, and the maintainer of each repo accepts or declines
3. Run `uvx shipmill==<plugin version> deprecations <id>` until it reads `none of N repos` for the
   key
4. Then decide: the decision that refuses the key (D-63, D-64) cites that output in its Why,
   with the date it was run and the repos it read

### The schedule in `release.yml`

`shipmill init` derives `release.yml`'s cron from the policy it writes, and
`shipmill init --caller --force` rewrites `release.yml` alone from the policy already in
`.github/shipmill.toml`, so run it after editing the lanes (with the same `--ci` and
`--runs-on`):

- **The hourly tick** (`7 * * * *`) when any lane sets `milestone = true`, the stable
  lane sets both `promote_from` and `quiet_minutes`, or `[gates] veto_lanes` names an
  enabled lane: a milestone empties when an issue closes, an rc to promote is tagged off
  main, and a veto window ends on the clock, and none of them starts a run
- **One cron per window time** when the lanes trigger on `schedule` (and on `quiet_minutes`
  without a promoting stable lane): each window's starts over the next year, in UTC, so a
  time zone with daylight saving time gets a line for each of its offsets
  (`Mon-Fri 07:00 Europe/Kyiv` gives `0 4 * * 1,2,3,4,5` and `0 5 * * 1,2,3,4,5`)
- **No schedule** when no lane has a `schedule` and none needs the hourly tick: every run
  starts from a push or by hand

`push` and `workflow_dispatch` stay in every `release.yml`, and a push run plans every lane.
Under a narrowed schedule, a lane that was held (a blocker, a freeze, a hold) or had nothing
pending when its window opened releases on the next push or the next window tick, not
within the hour as with the hourly tick. `shipmill doctor` warns when the policy needs a
tick `release.yml` lacks, and never about an extra one.

### Cost on private repositories

GitHub bills a private repository for the time its jobs spend on GitHub-hosted runners;
public repositories aren't billed. Two parts of the default setup run there:

- **The quiet wait.** After a push, the `settle` job of `prepare.yml` sleeps
  `shipmill settle-minutes` minutes (the longest `quiet_minutes`) on `ubuntu-latest`, so
  each push that a newer one doesn't cancel costs about `quiet_minutes` billed minutes
- **The hourly tick.** When the policy needs it (above), the cron in `release.yml` starts
  at least two jobs an hour, each rounded up to a whole minute: about 1,400 job-minutes a
  month even when nothing releases

With `mode = "off"`, `settle-minutes` prints 0 and the wait doesn't sleep. To pay less,
release by hand only (drop `push` and `schedule` from `release.yml`), use lanes that only
trigger on `schedule`, so `init --caller --force` writes one cron per window instead of the
hourly tick, set `quiet_minutes = 0`, which releases on every push, or run the jobs on a
self-hosted runner (below), which GitHub doesn't bill.

### Self-hosted runners

`prepare.yml` and `land.yml` take a `runs-on` input, the runner for every one of their jobs:
a label (`self-hosted`), or a JSON list of labels a runner must all carry
(`'["self-hosted", "linux"]'`). Without it every job runs on `ubuntu-latest`.
`shipmill init --runs-on <runner>` (or `init --caller --force --runs-on <runner>`) writes it
under `with:` in both the `prepare` and the `land` job of `release.yml`:

```yaml
  prepare:
    uses: shipmill/shipmill/.github/workflows/prepare.yml@v0
    with:
      runs-on: '["self-hosted","linux"]'
```

The runner needs:

- `bash`, `git`, `curl`, and GitHub's CLI `gh` on the path (GitHub-hosted runners have
  `gh`; a self-hosted one may not, and shipmill then exits with `gh not found on PATH`)
- network access to `github.com`, `api.github.com`, and the package index `uvx` installs
  shipmill's dependencies from (`pypi.org`, `files.pythonhosted.org`)
- nothing else: `uv` itself comes from the workflows' `astral-sh/setup-uv` step, at the
  exact version those steps pin

Your own CI workflow, which `release.yml`'s `ci` job calls, picks its runner itself.

`operate.yml` takes the same `runs-on` input for its one job, with the same default.
`shipmill init --operate --runs-on <runner>` writes it under `with:` in the `operate` job of
`.github/workflows/operate.yml`; without `--runs-on` that file is the one it wrote before.
The runner needs what the list above names; when the caller passes `SHIPMILL_OPERATE_KEY`
([Operate](#operate-health-bake-promotion-and-rollback)), also `python3` 3.11 or newer on
the path, which reads `[agents] app_id` before the App's token is minted.

A runner takes one job at a time. After each push the `settle` job holds the runner for up
to `quiet_minutes` while it waits, so a deploy started on the same runner meanwhile queues
behind it. Give shipmill a runner of its own (another label, or another instance), or drop
`quiet_minutes` for a `schedule`. `shipmill state setup` reports `RUNNER_SHARED`
when a deploy workflow named by an environment's `workflow` or a lane's `dispatch` runs on
the same runner labels.

### Environments

An optional `[environments]` section names where releases deploy, each through a deploy
workflow of your own:

```toml
[environments.staging]
lane = "rc"                       # deploy every release of this lane when it lands
workflow = "deploy.yml"
health = "https://staging.example.com/health"

[environments.production]
from = "staging"                  # promoted from staging instead of from a lane
workflow = "deploy.yml"
health = "https://example.com/health"
bake_minutes = 60                 # how long staging stays healthy before promotion
```

An environment sets exactly one of `lane` (a lane the policy enables) or `from` (another
environment, in a chain that ends at a `lane` one, with no cycle). After `land` publishes a
release, it starts the workflow of every environment whose `lane` is the release's, on the
tag, with `-f tag=v<version> -f environment=<name>`, and lists it as `deploy.yml@staging`.
The workflow's job sets `environment: ${{ inputs.environment }}`, so GitHub records a
deployment for each run, whose ref is the tag: those deployments, not shipmill, say what
runs where.

The deployment's ref is the run's, not the tag it checks out, so a run started by hand
without `--ref <tag>` would record a branch that names no release. The `ref` job fails such
a run before the deploy job starts (and makes its deployment), with the command to run
instead; `doctor` warns about a deploy workflow without that guard:

```yaml
on:
  workflow_dispatch:
    inputs:
      tag:
        type: string
        required: true
      environment:
        type: string
        required: true
jobs:
  ref:
    runs-on: ubuntu-latest
    steps:
      - name: Fail a run that isn't on the tag it deploys
        env:
          TAG: ${{ inputs.tag }}
          ENVIRONMENT: ${{ inputs.environment }}
        run: |
          if [ "$GITHUB_REF" != "refs/tags/$TAG" ]; then
            echo "::error::run it on the tag: gh workflow run deploy.yml --ref $TAG -f tag=$TAG -f environment=$ENVIRONMENT"
            exit 1
          fi
  deploy:
    needs: ref
    runs-on: ubuntu-latest
    environment: ${{ inputs.environment }}
    steps:
      - uses: actions/checkout@v7
        with:
          ref: refs/tags/${{ inputs.tag }}
  operate: # with from or health: the first health check, right after the deploy
    needs: deploy
    runs-on: ubuntu-latest
    permissions:
      actions: write
    steps:
      - env:
          GH_TOKEN: ${{ github.token }}
          GH_REPO: ${{ github.repository }}
        run: gh workflow run operate.yml -f dry-run=false
```

A GitHub environment with deployment protection must allow the release tags, since `land`
starts the workflow on the tag: enabling GitHub Pages, for one, creates `github-pages`
allowing only `main`, and rejects a run on `v1.2.0`. Add a tag rule `v*` under Settings →
Environments → `<environment>` → Deployment branches and tags, or run
`gh api -X POST repos/<owner>/<repo>/environments/<environment>/deployment-branch-policies -f name='v*' -f type=tag`.

**Push environments.** A service whose deploy workflow deploys each push to the default
branch, rather than a release tag, declares it with `deploy = "push"` (spec 125):

```toml
[environments.production]
deploy = "push"                       # its workflow deploys each push to the default branch
workflow = "deploy.yml"
health = "https://example.com/health"
```

`deploy` is `"tag"` (the default, everything above) or `"push"`. A push environment sets
neither `lane` nor `from`, and no `bake_minutes` or probes, and no `from` may name it: it has
no release to take, promote, or compare. Its deployments are commits on the branch, so
`shipmill operate` names its current one `<ref>@<first 7 of sha>` (`main@1a2b3c4`), checks
its `health` without comparing a `version` in the body, and promotes and catches up nothing.

Its workflow runs on `push` to the default branch, for the deploys, and on
`workflow_dispatch` with an `environment` input, for the rollback, and a job sets
`environment:` so GitHub records a deployment. It takes no `tag` input and needs no ref
guard:

```yaml
on:
  push:
    branches: [main]
  workflow_dispatch:
    inputs:
      environment:
        type: string
        required: true
jobs:
  deploy:
    runs-on: ubuntu-latest
    environment: ${{ inputs.environment || 'production' }}
    steps:
      - uses: actions/checkout@v7   # the commit the run is on: the push, or the rollback's
```

A rollback redeploys an earlier commit through the same workflow: operate moves the branch
`shipmill/rollback/<env>`, shipmill's own, to the commit to redeploy (creating it the first
time) and runs the workflow there with `gh workflow run deploy.yml --ref
shipmill/rollback/<env> -f environment=<env>`. The workflow file that runs is that commit's,
so it must already declare `workflow_dispatch` with the `environment` input there. A GitHub
environment with deployment protection must allow that branch: add the deployment branch
rule `shipmill/rollback/*` under Settings → Environments → `<environment>` → Deployment
branches and tags, or run
`gh api -X POST repos/<owner>/<repo>/environments/<environment>/deployment-branch-policies -f name='shipmill/rollback/*' -f type=branch`.
An unfiltered `on: push` deploys the rollback branch's push as well, so filter it to the
default branch (`branches: [main]`) as above, or the branch move starts a second deploy of
the same commit.

`doctor` FAILs a push environment's `environment` row when no job sets `environment:`, and
WARNs when its workflow has no `push` trigger or no `workflow_dispatch` with an
`environment` input, since a rollback can't start then; it asks for no `tag` input and no
ref guard.

**Probes.** An environment may declare probes: requests `shipmill operate` sends to the new
release and to the release before it after a deploy, to compare their answers (spec 084,
[Comparing answers](#operate-health-bake-promotion-and-rollback) below):

```toml
[[environments.production.probes]]
name = "items"                       # letters, digits, '.', '_', '-'; unique in the environment
path = "/api/items?limit=100"        # starts with '/', holds no whitespace; may hold a query
ignore = ["/generated_at", "/items/*/updated_at"]   # JSON pointers; '*' matches any one segment
```

`name` and `path` are required, `ignore` defaults to none. An `ignore` pointer starts with
`/` and writes `~` as `~0` and `/` as `~1` (RFC 6901). Any other key, a duplicate name, a
path or pointer that breaks those rules, or more than 20 probes in one environment fails the
config, naming the table. A probe is a `GET` with no body, cookie, or credential, the
`User-Agent` `shipmill-operate`, a 10-second timeout, and its answer read up to 1 MiB, so
declare only idempotent, public reads. An environment without probes compares nothing and
gets no request beyond its health check.

A probe goes to the address where each release answers, which the deploy job says by
setting `environment: { name, url }`; GitHub Actions writes the `url` as the deployment
status's `environment_url`:

```yaml
  deploy:
    needs: ref
    runs-on: ubuntu-latest
    environment:
      name: ${{ inputs.environment }}
      url: ${{ steps.deploy.outputs.url }}   # where this release answers
```

A deployment's address is the newest non-empty `environment_url` among its statuses, and a
probe's URL is that address with the probe's `path` appended. The platform keeps the
previous release addressable at its own URL (a Cloud Run revision tag, a Vercel deployment
URL); shipmill never redeploys it to compare.

### Operate: health, bake, promotion, and rollback

With `from` or `health` in use, run `shipmill init --operate` (the CLI as `uvx
shipmill==<plugin version>`, D-160;
see [install.md](install.md#before-you-start)). It writes
`.github/workflows/operate.yml`, which runs `shipmill operate` every 10 minutes, one run at
a time, and adds to the policy's `[autonomy]` each operate stage it doesn't set yet:
`rollback` and `deploy.<env>` for each environment, at their default, `act` (spec 040),
leaving every other line as it was. The deploy workflow's `operate` job above also starts it once a deploy succeeds, so
the first health check runs right after the deploy rather than at the next scheduled run;
the schedule stays the backstop and runs the checks after it. It is a job of its own, so a
failure to start operate leaves the deployment's success alone, and it needs
`actions: write`; `doctor` warns when an environment with `from` or `health` has a deploy
workflow that doesn't start it. It can't deploy twice: operate deploys a tag to an
environment at most once (below), and a run it starts finds the environment on the tag just
deployed. Each run, for every environment:

- **Current deployment**: the newest GitHub deployment there that reached `success`, and
  its tag (the deployment's ref)
- **Health**: a GET of `health` that answers 2xx within 10 s. When the body is a JSON
  object with a string `version`, it must name the deployed release (`1.2.0` or `v1.2.0`),
  so a stale instance answering 200 isn't counted healthy; any other body isn't read. An
  environment without `health` is reported as such and bakes on time alone
- **Health history**: recorded as statuses on that deployment, written only when the state
  changes: `in_progress` while it bakes, `success` once baked. A failed check writes
  `failure` each time until `rollback_after` stand in a row, so those statuses are the
  count of checks failed in a row and a failing stretch writes at most that many. Nothing
  is kept outside GitHub
- **Bake and promotion**: an environment with `from` gets the source's tag once the source
  has been healthy on it for `bake_minutes`, counted from the source deployment's success,
  every check since passing. A failed check restarts the bake from the next passing one
- **A missed deploy**: an environment with `lane` that is behind its lane's newest tag
  (land's dispatch failed, say) gets that tag, 30 minutes after it was tagged. Hotfix
  tags look like stable ones, so a `hotfix` environment isn't checked

Either deploy follows `deploy.<environment>` in `[autonomy]` under the hold: `act` (the
default) starts the environment's workflow on the tag; `propose`, or `act` while a
`shipmill-hold` issue is open, opens one "Ready to promote vX to `<environment>`" issue and
keeps it up to date; `observe` only reports. shipmill deploys a tag to an environment at
most once: a deployment of that tag there, in any state, means it was tried, and so does a
run of its workflow on the tag (still queued, or failed before its deploy job made a
deployment); a failed one is not retried. Approve a proposal with `gh workflow run operate.yml -f
approve=<environment> -f dry-run=false`: it deploys the proposed tag once and closes the
issue, under `propose` or `observe`, but not while a hold is open. A proposal also closes,
with a comment, once the environment runs its tag (or a later one), whoever deployed it.

The workflow token opens the proposal, as `github-actions[bot]`, which the maintainer queue
(`fleet.py queue`, spec 069) doesn't trust. With `[agents] app_id` set, pass the App's
private key to operate.yml as its optional `SHIPMILL_OPERATE_KEY` secret (`secrets:
SHIPMILL_OPERATE_KEY: ${{ secrets.SHIPMILL_OPERATE_KEY }}` on the job that calls it) and the
proposal is opened and updated as the App, so the queue shows it as a `PROMOTION` row, and
every deploy and rollback operate starts (a promotion, a missed deploy, a rollback, an
approve, an approved rollback) is dispatched as the App. The token is limited to the
repository with `issues: write` and `actions: write`, so the App needs both on it, and with
`contents: write` too where a [push environment](#environments) sets `health`, whose
rollback moves `shipmill/rollback/<env>`.
Everything else (the reads, the statuses, the incidents, the proposal's closing) stays with
the workflow token; a key without `[agents] app_id`, or one that mints no token, fails the
run. Without the secret every dispatch goes with the workflow token, as
`github-actions[bot]`, which any workflow in the repository holding `github.token` is too.

A deploy workflow that guards production by who started it can then admit operate and no
other workflow: a run operate dispatches as the App has `<app-slug>[bot]` as its
`GITHUB_TRIGGERING_ACTOR` (the App's slug as in its URL, `github.com/apps/<app-slug>`). For
example, a guard that admits the maintainer and the App:

```yaml
- name: Admit the maintainer and shipmill operate
  if: inputs.environment == 'production'
  env:
    ACTOR: ${{ github.triggering_actor }}
  run: |
    case "$ACTOR" in
      <maintainer> | "<app-slug>[bot]") ;;
      *) echo "::error::$ACTOR may not deploy production"; exit 1 ;;
    esac
```

The run summary lists
each environment's tag, health, and what the run did; `shipmill operate --dry-run` shows the
same and changes nothing. Only the dry run works outside operate.yml's job: a pass and an
approval write with the job's own tokens, so start operate.yml for them.

**Rollback and incidents.** An environment that fails `rollback_after` health checks in a
row (3 by default: 10 to 20 minutes after the deploy when the deploy workflow starts
operate, 20 to 30 on the schedule alone) is rolled back to the
previous tag that reached `success` there, skipping one whose last check failed:

```toml
[operate]
rollback_after = 3                # failed health checks in a row before a rollback
incident_label = "incident"       # the label of the incident issue, which holds releases
```

- **The rollback** follows `rollback` in `[autonomy]` under the hold: `act` (the default)
  starts the environment's workflow on that tag; `propose`, or `act` while a
  `shipmill-hold` issue is open, has the incident say which rollback it would start, and
  `gh workflow run operate.yml -f approve-rollback=<environment> -f dry-run=false` starts
  it once (not while a hold is open); `observe` only says so. A rollback is the one deploy
  exempt from "at most once per tag": its tag ran there before by definition. It is still
  started once: a deployment of that tag after the bad one, or a run of the workflow on it
  since the checks began failing (still queued, say), means it was
- **The incident** is one issue per environment and bad tag, labelled `incident_label`: the
  environment, the tag, the failing check's status, the start of its body (capped, on one
  line, with secret-looking values redacted), the health URL without its query string or credentials, and the rollback's run or
  why there was none. It opens under every autonomy level and under the hold. Later runs
  don't open another: they comment when the environment is healthy again, and when the
  rollback's tag fails its checks too, where shipmill stops instead of rolling back a
  second time. Closing an incident while its checks still fail silences that stretch of
  failures; failing again after the close (on either tag) opens a new incident
- **An open incident holds releases**: the planner treats `incident_label` like
  `blocker_label`, for the lanes in `[gates] blocker_lanes`. Close it by hand, or let a
  hotfix pull request's "Fixes #N" close it, and releases flow again

**Comparing answers.** An environment with [probes](#environments) compares its current
deployment with the previous release, the one a rollback would deploy, once: at the first
run where it passes its health check (or, without `health`, once it reached `success`),
while it carries no `shipmill compare:` status and the previous release's tag is lower, so a
rollback is never compared with the release it replaced. Each probe goes twice to the
previous release and once to the new one. Two answers are the same when their HTTP statuses
match and, for JSON, their values match once the `ignore` pointers and every pointer where
the previous release's two answers differ are removed; any other body must be the same
text. A probe the previous release answers inconsistently is `unstable`, one it gives no
HTTP answer is `unchecked`, and neither counts. A difference is sent once more to both and
counts only when it holds; no HTTP answer from the new release is a difference.

A difference a change meant to make is explained by a pull request merged between the two
tags (a first-parent commit `<title> (#N)` or `Merge pull request #N`) whose body holds a
line naming the probes it changes:

```markdown
Changes answers: items, orders
```

shipmill reads those bodies only when a difference holds, and a failed read stops the run
with nothing written for that environment. The outcome is one status on the current
deployment:

| Outcome | State | Description |
|---|---|---|
| Every counted probe the same | `success` | `shipmill compare: same answers as <previous tag> on <n> probes` |
| Every difference explained | `success` | `shipmill compare: differs from <previous tag> on <names>, explained by #N` |
| A difference unexplained | `failure` | `shipmill compare: answers differ from <previous tag> on <names>` |

A `shipmill compare:` status is no health check: it doesn't count among the failed checks in
a row, and it doesn't restart a bake. An unexplained difference:

- **Opens the incident at once**, without waiting for `rollback_after`: one per environment
  and bad tag as above, titled `Incident: <env> answers differently on <tag> than <previous
  tag>`, its hidden line holding `cause=compare`. It lists each differing probe's name, its
  path without the query, both HTTP statuses, and at most ten JSON pointers that differ,
  with an array's length on each side (`/items`: 100 vs 50 items); it quotes no value of
  either answer. On a tag whose incident is open already, it comments there instead
- **Rolls back** as a failed check does, under `rollback` in `[autonomy]` and the hold:
  `act` starts the environment's workflow on the previous tag, `propose` (or `act` under a
  `shipmill-hold` issue) has the incident say so for `approve-rollback`, `observe` only says
  so
- **Holds the deployment back**: an environment promoted `from` it reports `<source>
  answers differently on <tag>` and waits, and a rollback never targets it. Its incident
  isn't commented healthy while the bad tag still runs and passes its health check, only
  once the environment runs another tag that passes; in an environment without `health`,
  once another tag's deployment reaches `success`

The run summary's action names the outcome: `compared with <tag>: same on <n> probes`,
`... differs on <names>, explained by #N`, `... differs on <names>`, or `not compared:
<reason>` (`no previous release`, `<tag> has no environment_url`, `<tag>'s environment_url
<url> is not an http(s) URL`, `<tag> at <address> unreachable`, `no probe answered steadily
on <tag>`), with `(unstable: <names>)` and `(unchecked: <names>)` after it. A `not compared`
writes no status and opens no incident, and the next run tries again. `--dry-run` sends the
probes and says what it would write (`would mark` the status, `would open an incident`, the
rollback it would start), writing nothing.

The operate job needs `deployments: write` (statuses) and `actions: write` (deploys), and
`issues: write` to open a proposal or an incident; `init --operate` grants them, and
`doctor` warns when one is missing, only once an environment uses `from`, `health`, or
probes (`issues: write` once one has `health` or probes, or a stage proposes). A push
environment that sets `health` needs `contents: write` instead of `contents: read` on that
job, since its rollback moves the branch `shipmill/rollback/<env>` before running the
workflow there; `init --operate` writes `contents: write` on that job itself where such an
environment exists, and `doctor` asks for the grant only there:

```yaml
    permissions:
      contents: write # moves shipmill/rollback/<env> for a push environment's rollback
      deployments: write
      actions: write
      issues: write
```

## Autonomy and the stop switch

`[autonomy]` in the same file sets how far shipmill goes by itself at each stage: `observe`
reports only, `propose` opens an issue saying what it would do, and `act` does it. The
agents' own decisions have levels too, in `[decisions]`; `shipmill decide levels` shows
these stages beside them, mapped as [Who decides](flow.md#who-decides) says. Every
stage defaults to `act`, which is how shipmill has always released:

```toml
[autonomy]
release = "propose"               # observe | propose | act
deploy.production = "act"         # per deploy environment; an unlisted one acts
rollback = "act"
intake = "propose"                # observe | propose: the product-intake skill
upgrade = "propose"               # observe | propose | act: config upgrades
```

- **`release = "observe"`**: a due lane is reported in the run summary ("is due, but release
  autonomy is observe") and nothing is pushed
- **`release = "propose"`**: shipmill opens one issue per due lane, "Ready to release vX on
  `<lane>`", with the version and its entries, and updates that same issue on later runs. A
  person releases by starting the lane by hand: `gh workflow run release.yml -f lane=<lane>
  -f dry-run=false`. A lane started by hand is a person acting, so it releases under
  `observe` and `propose`; `lane=policy` follows the policy like a scheduled run. Once the
  release is tagged, the land workflow closes the lane's issue with a comment naming the tag
  and the run, and says so when the issue proposed another version
- **A breaking stable candidate** (an entry under a `major` heading, spec 029) is proposed
  this way under `act` too, and the run that releases rc or dev beside it opens or updates
  the same issue, which lists the breaking entries first. Only a person's hand start of the
  stable lane releases it: the workflow passes `$GITHUB_TRIGGERING_ACTOR` to `shipmill plan
  --actor`, a `<name>[bot]` login skips stable with "a breaking release is started by a
  person", and so does a run that names no actor. The land workflow closes the issue
  once the release is tagged
- **`intake`** (the product-intake skill) defaults to `propose`: it opens and updates
  opportunity issues, and only the maintainer accepts or declines one, so `act` is refused.
  `observe` reports the groups it would make
- **`upgrade`** (config upgrades, spec 014) defaults to `propose`: a feature a shipmill
  release adds that needs an opt-in in this file, such as `[changelog] fragments`, is the
  maintainer's to accept. `shipmill upgrade` lists the upgrades the config hasn't decided
  (writing the key by hand, with any value, decides it), and `shipmill upgrade --apply <id>`
  adds the upgrade's line at the end of its table, keeping the rest of the file byte for
  byte, creates the files it owns, and commits nothing. An open hold turns `act` into
  `propose`. After a release lands, `upgrade`, its own job in shipmill's `land.yml`, runs
  `shipmill upgrade --propose` with the `issues: write` the caller's land job already
  grants, so no caller workflow changes: one issue per
  pending upgrade, labelled `shipmill-upgrade` and opened by its `upgrade id=<id> version=<version>`
  pair (spec 160), opened once and kept up to date, none under
  `observe`. Closing that issue while the config lacks the key declines the upgrade: it is
  never proposed again, nor listed. A config that sets the key closes its open issue as
  completed on the next run. A failure there fails that job only, naming the upgrade, never
  the release. An agent session (github-ship-watch, its `UPGRADE_PENDING` row) asks the
  maintainer on the issue through the needs-decision protocol under `propose`, and opens
  the pull request as the App on `shipmill/upgrade-<id>` once the answer accepts it, or at
  once under `act`; github-pr-triage merges it on green CI only on an accepting answer from
  an owner, member, or collaborator, or under `act`, and never during a hold. "Not now"
  labels the issue `shipmill-upgrade-later`, which `shipmill upgrade --propose` takes off
  only when a newer shipmill release changes the upgrade (the version in the pair
  says which one it was asked about); a pull request closed unmerged declines it like
  closing the issue. `shipmill doctor` and `shipmill status` list each pending upgrade with its
  issue's link, or the `--apply` command, as its fix; doctor warns about a land job
  without `issues: write` only under `propose` or `act` with an upgrade pending, and a
  pending upgrade never fails it
- **The stop switch**: any open issue labelled `shipmill-hold` turns every `act` into
  `propose` for the repository. One label, no commit, so it works from a phone. While it is
  open no release happens by itself, the run summary names the hold, and a lane started by
  hand is refused too: close the hold to release. The one exception is a hotfix started by
  hand, since a hold usually means an incident and a hotfix is its cure

Every proposal issue, for a release or a deploy, carries the `shipmill-proposal` label
(created on first use), and shipmill finds it again by that label, however many issues the
repository has, among the issues `github-actions[bot]` or the App (`[agents] app_id`, `[release]
app_id`) opened. An issue a person opens is never taken for one, whatever its text. A proposal opened before the label is found once by scanning the newest
500 open issues and gets the label on that update.

Opening the proposal issue needs `issues: write` on the prepare job in your
`.github/workflows/release.yml`; `shipmill init` writes it. A repository set up earlier
grants `issues: read`, which is enough until a stage is set to `propose` or a hold is
opened; from then on `doctor` warns until the prepare job grants `issues: write`. Under
`release = "propose"` closing the issue once released needs `issues: write` on the land job
too; `doctor` warns until it has it. `doctor`
prints the effective autonomy per stage, the agent stages (`triage`, `fix`, `land`) too, and
warns while a hold is open, and when an agent stage is set in a config without `[agents]`,
since nothing reads it then. `shipmill autonomy` prints every stage with its configured
level, its level under the hold, and where it comes from (`default`, `config`, or
`hold`, which wins over the others for a stage the hold lowers),
read from the config at `origin/HEAD` (or `--ref`), so a pull request that raises a level
is read by the level it would replace; `--json` lists the open hold issues too.

A config with `[agents]` that sets none of `triage`, `fix`, and `land` gives each its
default, so `land` is `propose`. The words of `[agents] prompt` set no level (D-232): "merge
when green" there merges nothing. `doctor` warns while such a prompt says "merge when green",
or "land" as a word, naming the line to add for the gate to merge, and `shipmill upgrade
--apply agent-autonomy` writes the three keys at their defaults, at the end of `[autonomy]`
(or as a new `[autonomy]` table at the end of the file), keeping every other byte. Each `deploy.<name>`
must name an environment in `[environments]`. `deploy` and `rollback` take effect in
`shipmill operate` (see Operate above).

## Protected default branch

Land pushes the release commit to the default branch, a hotfix to `release/X.Y`, and a
stable release made off a moved branch back into it as a `Sync X.Y.Z into <branch>` commit.
By default it pushes them with the workflow token, as `github-actions[bot]`, which an
organization repository can't let past a rule requiring a pull request or a status check
(see [Limits](#limits)). A repository that names an App, in `[release] app_id` or else
`[agents] app_id`, can opt in to landing those three
pushes as that App instead, which a ruleset accepts as a bypass actor (spec 054). The rule
then reads "pull request and `checks` required; bypass: the App", and the App is the one
identity that writes the default branch without a pull request. A repository that doesn't
opt in lands exactly as before. GitHub passes `secrets: inherit` only to a reusable workflow
in the caller's own organization or enterprise, so another owner's release workflow can't
hand `SHIPMILL_LAND_KEY` to `shipmill/shipmill`'s `land.yml`. A repository whose owner isn't
`shipmill` lands as the App through the local land job instead (spec 121; see [The local
land job](#the-local-land-job)).

| Push | Without the opt-in | With it |
|---|---|---|
| The release commit to the default branch | workflow token | the App |
| A hotfix's release commit to `release/X.Y` | workflow token | the App |
| The sync commit into the default branch | workflow token | the App |
| The release tag `vX.Y.Z` | workflow token | workflow token |
| The work branch `shipmill/<tag>`, its push and its delete | workflow token | workflow token |
| The GitHub release and the lane's dispatches | workflow token | workflow token |

### The opt-in

1. Install the App on the repository, its id in `[release] app_id` or `[agents] app_id`, with Contents: read and write and
   Workflows: read and write (a hotfix's cherry-picked merges may touch
   `.github/workflows/`)
2. Create a GitHub environment, `shipmill-land`, whose deployment branches are limited to
   the default branch, and add the App's private key to it as the secret
   `SHIPMILL_LAND_KEY`: `gh secret set SHIPMILL_LAND_KEY --env shipmill-land < app.pem`.
   Give it no required reviewers, or every landing waits for one
3. Add `land-environment: shipmill-land` to the `with:` of the `land` job in
   `.github/workflows/release.yml`, and `secrets: inherit` to that job: a called workflow
   reads no secret, its environment's included, unless the caller passes it.
   `shipmill init --caller --land-as-app --force` rewrites the calling workflow with both,
   and exits 2 naming both keys when the config sets neither, writing nothing. It keeps the
   `land-environment` the workflow already names, and writes `shipmill-land` when it names
   none. When
   origin's owner isn't `shipmill` it also writes the local land job,
   `.github/workflows/shipmill-land.yml`, and points the `land` job at it
4. Create the ruleset: `uvx shipmill==<plugin version> ruleset | gh api -X POST repos/<owner>/<repo>/rulesets
   --input -`, with a login that has admin rights on the repository
5. Run `shipmill doctor`: its `landing` row passes once every rule that refuses land's push
   lists the App as a bypass actor

An environment's secret reaches only a job that names the environment, and its deployment
branch policy refuses a job from any other branch. So a collaborator who pushes a workflow to
another branch can't read the key and push the default branch as the App, which a repository
secret would allow. With `land-environment` set, `land.yml`'s `land` job runs in that
environment, masks the key, writes it to a mode 0600 file under `$RUNNER_TEMP`, and runs
`shipmill land --app-key <file>`. An empty `SHIPMILL_LAND_KEY`, from an environment without
the secret or a caller without `secrets: inherit`, fails that step before `shipmill land`
runs, naming the secret and the environment, so a half-done opt-in never lands as the
workflow token. `secrets: inherit` hands `land.yml` the caller's repository secrets too; only
its key step reads one.

`shipmill land --app-key` mints one installation token limited to the repository with
`contents: write` and `workflows: write`, before its first push. A missing or unreadable
key, an App not installed on the repository, or an installation without those permissions
exits 2 naming the problem and its fix, having pushed nothing: it never falls back to the
workflow token. The token reaches git through its environment, never a process argument or
a line of output.

### A release App of its own

With `[agents] app_id` alone, one App has two roles: agents write issues, comments and pull
requests as it, and the ruleset lets it past for the release commit. `[release] app_id` gives
releases an App of their own (spec 172), so the ruleset names an App that does nothing but
release. `shipmill land`, `shipmill ruleset`, `init --land-as-app` and `doctor`'s `landing`
row then take that App; agents go on writing as the one in `[agents] app_id`.

To move a repository over with no release failing in between, take the steps in this order.
The new key goes into a second environment, so one commit switches the App's id and its key
together:

1. Update shipmill everywhere the config is read, each host's plugin included: a shipmill
   that doesn't know `[release]` refuses it. Set `requires` to that version in the commit of
   step 5
2. Create the App with Contents: read and write and Workflows: read and write, and install it
   on this repository alone
3. Create a second environment, `shipmill-release`, whose deployment branches are limited to
   the default branch, and add the release App's private key to it as `SHIPMILL_LAND_KEY`
4. Add the release App to the ruleset's bypass list with `bypass_mode` `always`, beside the
   agents' App
5. While no Release run is in progress, merge one pull request that sets `[release] app_id`
   and changes `land-environment` to `shipmill-release` in `.github/workflows/release.yml`,
   and in any other workflow that names it. A run started before the merge reads the old key
   and the new id: it stops before its first push, and the next run plans the release again
6. Let one release land, and check on the default branch's activity page that the release App
   pushed its commit
7. Take the agents' App off the bypass list. Until then `doctor`'s `landing` row warns that
   it is still there
8. Delete the `SHIPMILL_LAND_KEY` of the old environment

The way back: before step 7, revert the pull request of step 5; the old key and the old bypass
are still in place. After it, first put the agents' App back on the bypass list, and its key
back in the old environment if step 8 deleted it, then revert.

A key that isn't the named App's fails before the first push: `shipmill land` exits 2 with
`land can't push as the App <id>, so it pushed nothing`, and never tries another App.

### The local land job

A repository whose owner isn't `shipmill` lands as the App through a local copy of
`land.yml`, `.github/workflows/shipmill-land.yml`, which its release workflow's `land` job
calls as `uses: ./.github/workflows/shipmill-land.yml` with `land-environment:
shipmill-land` and `secrets: inherit`. GitHub passes the caller's secrets to a reusable
workflow of the same repository, so the copy's `land` job reads `SHIPMILL_LAND_KEY` from the
environment, which still admits only the default branch. With an App to land as set,
`shipmill init --caller --land-as-app --force` writes both files when origin's owner isn't
`shipmill`; without `--force`, either file already there exits 2 naming it, and nothing is
written. A repository owned by `shipmill`, or a checkout with no known origin, keeps calling
`shipmill/shipmill`'s `land.yml`.

shipmill generates the copy from the `land.yml` its wheel ships: the line `name: shipmill
land`, a marker line naming the shipmill that wrote it and the SHA-256 of that `land.yml`,
comment lines saying not to edit it by hand, then `land.yml` from its `on:` line to its end,
byte for byte. Its `tool` input floats on `@v0` as `land.yml`'s does, so a change to the CLI
alone reaches it without a refresh. Nothing rewrites the copy behind your back: when a
shipmill release changes `land.yml`, `shipmill doctor`'s `landing` row fails on the stale
copy, and you refresh it with `shipmill init --caller --land-as-app --force` on a branch,
landed by pull request. A release that leaves `land.yml` as it was asks for no refresh.
`shipmill init --caller` without `--land-as-app` points the `land` job back at
`shipmill/shipmill`'s `land.yml` and leaves the copy as it is, saying it can be deleted.

### `shipmill ruleset`

`shipmill ruleset` prints, on stdout, the JSON body of a branch ruleset for GitHub's
create-ruleset API; it writes nothing and calls no API. The ruleset is active and covers the
default branch (`~DEFAULT_BRANCH`), plus `refs/heads/release/*` when the policy has a hotfix
lane. Its rules refuse a deletion and a force push, require a pull request (with 0 approving
reviews; raise it to taste), and require one status check per job of the CI workflow
`.github/workflows/release.yml` calls, by the name a pull request reports. Its one bypass
actor is the App in `[release] app_id`, else `[agents] app_id`, as an `Integration` with
`bypass_mode` `always`. With neither it exits 2: a protected branch on an organization repository
lands unattended only through an App. A CI job whose check name its text doesn't tell (a
matrix, a reusable workflow's call, a name with an expression) exits 2 too, naming the job:
give it a plain `name:`, or add its checks to the printed body by hand.

### What an App push starts

A push made with the workflow token starts no workflow; one made with an App's token does.
After the opt-in:

- The release commit and the sync commit start the repository's `on: push` workflows on the
  default branch: CI runs on them, so the default branch's head carries its checks, and the
  sync commit, which ran no CI before, now does
- The Release workflow starts on that push too, and plans no release when nothing was merged
  since: the release commit leaves no pending changelog entry
- Every other `on: push` workflow on the default branch (a docs deploy, say) runs on the
  release commit and the sync commit
- The tag stays with the workflow token, so it starts no `on: push: tags` workflow, and
  publishing still goes through the lane's `dispatch` in the order D-50 sets

### `doctor`'s `landing` row

`shipmill doctor` reads, with your `gh` login, the rules every active ruleset applies to the
default branch (and to `release/<series>` of the newest stable tag with a hotfix lane), each
of those rulesets' bypass list, and the branch's classic protection. It names the landing
identity, the App under the opt-in and `github-actions[bot]` without it, and:

- PASS when no rule refuses land's push, or when every refusing ruleset lists the landing
  identity as a bypass actor with `bypass_mode` `always`
- FAIL per ruleset whose `pull_request`, `required_status_checks`, `required_signatures`,
  `required_deployments`, or `update` rule (or `creation`, for a new `release/X.Y`) refuses
  that identity, and for classic protection whose required reviews (unless their bypass
  allowances name the App), required status checks, required signatures, or push
  restrictions (unless they name the App) refuse it, with the fix: without the opt-in, the
  steps above; with it, adding the App to the named ruleset's bypass list, or replacing the
  classic protection with the ruleset `shipmill ruleset` prints
- FAIL when the release workflow sets `land-environment` and the config sets neither
  `[release] app_id` nor `[agents] app_id`
- WARN when `[release] app_id` is set and a ruleset, or classic protection, still names the
  agents' App, in any `bypass_mode`: take it off once a release has landed as the release App
- FAIL when the release workflow sets `land-environment` on a job calling
  `shipmill/shipmill/.github/workflows/land.yml` and the repository's owner isn't
  `shipmill` (compared without case): the key can't reach the called workflow across owners,
  and land pushes with the workflow token once `land-environment` is dropped. Its fix names
  `shipmill init --caller --land-as-app --force`, which writes the local land job. A land job
  calling a local `./.github/workflows/land.yml` isn't affected
- For a land job calling the local land job, `.github/workflows/shipmill-land.yml`, a row
  on the copy before the branch rules: PASS when its marker's `land.yml` digest and its text
  without the marker line equal the running shipmill's, whatever version the marker names;
  WARN when the marker names a newer shipmill and its digest differs; FAIL, which stops the
  row, when the file is missing, has no marker, or its digest or text differs, naming
  `shipmill init --caller --land-as-app --force`
- WARN when it can't read the rules or a bypass list (no `gh`, or a 403 or 404 for a login
  without admin rights), and for an active tag ruleset that matches the next release tag and
  doesn't let the GitHub Actions integration (15368) bypass it: the tag is pushed as
  `github-actions[bot]`

When a push is refused anyway and git's error carries GitHub's rule refusal (`GH013`, or
`protected branch`), land's error names the branch and the identity it refused and adds
`run shipmill doctor, and see Protected default branch in docs/release-lanes.md`. The work
branch is cleaned up as on any failed landing, so the next run plans the release again.

### Limits of the opt-in

- The tag is pushed with the workflow token: a branch ruleset doesn't cover tags, and a tag
  ruleset must let the GitHub Actions integration bypass it; shipmill doesn't create one
- The opt-in needs an App: a repository where shipmill only cuts releases, with no `[agents]`
  section, names it in `[release] app_id`
- A repository whose owner isn't `shipmill` can't opt in on a job calling
  `shipmill/shipmill`'s `land.yml`: GitHub passes `secrets: inherit` only to a reusable
  workflow in the caller's own organization or enterprise, so `SHIPMILL_LAND_KEY` reaches
  `land.yml` empty and land pushes nothing. `shipmill doctor` fails such a setup; the local
  land job is the way there ([The local land job](#the-local-land-job))
- The local land job is a second copy of `land.yml` that a change to `land.yml` asks the
  repository to refresh by pull request; nothing refreshes it without a person
- `shipmill sync`, a person's recovery of a failed sync, only edits their checkout: on a
  protected branch they land its commit through a pull request, as any other change
- Signed release commits are not made; the App's bypass covers a `required_signatures` rule
- The ruleset is printed, never applied: creating it takes admin rights on the repository

## Land window

Where a merge to the default branch deploys, `[land.window]` holds the pull requests of
labelled classes to configured hours, so a risky change lands only while someone can watch
(spec 056). shipmill reads the section from the default branch, never from a pull request. A
repo without it sees no change: every merge is judged as before.

```toml
[land.window]
timezone = "Asia/Nicosia"                      # required: an IANA zone, the one every entry is read in
open = ["Mon-Thu 10:00-18:00", "Fri 10:00-14:00"]
closed = ["08:00-08:30"]                       # a daily restart
labels = ["rollout:normal", "rollout:high"]    # required: the held classes
queued_label = "rollout:queued"                # default "land-queued"
spacing_minutes = 30                           # default 0: no spacing
bypass_labels = ["revert", "incident"]         # default none
```

- An `open` or `closed` entry is `[<days> ]HH:MM-HH:MM`, its days as a lane's `schedule`
  writes them (`daily`, `Mon`, `Mon-Fri`, `Mon,Wed`), and no days meaning daily. The end is
  after the start on the same day, up to `24:00`: a window across midnight is two entries,
  such as `Fri 22:00-24:00` and `Sat 00:00-02:00`
- The window is open at a moment when the moment, on the wall clock of `timezone`, falls
  inside an `open` entry (any moment, without `open`) and inside no `closed` entry; the start
  is inside, the end is not. Days and hours are the zone's, daylight saving time included
- A pull request is held when it carries one of `labels` and none of `bypass_labels`; any
  other merges at any time
- An unknown key, a missing `timezone` or `labels`, an unknown zone, a malformed entry, a
  negative `spacing_minutes`, or a label in both `labels` and `bypass_labels` exits 2 naming
  the key, from every command that reads the config, and `doctor` fails on it with the same
  message. shipmill-setup's checklist wants the `queued_label` label on GitHub

`uvx shipmill==<plugin version> window --json` prints the window at `--ref` (default `origin/HEAD`): `open`
now, `opens` (the next opening, when closed) or `closes` (when open), the labels, the
spacing, `last_held_merge` (the newest merge into the default branch of a pull request
carrying one of `labels`, read from GitHub), and `next_merge` (that time plus
`spacing_minutes`, or now when it has passed or the spacing is 0). Times are in `timezone`.
Without the section its `configured` is false and it reads nothing on GitHub.

## Downstream tests

A library's change can break the repositories that depend on it. With `[downstream]`,
shipmill starts each named downstream's own test workflow, in the downstream's repository
and on its runners, against a pull request's head, and reads the result back as a check on
the pull request, before it merges (spec 032). shipmill never runs a downstream's tests
itself and never updates a downstream's dependency (D-31). A repo without the section sees
no change anywhere: no workflow, no check, no `doctor` line.

```toml
[downstream]
app_id = 123456           # the App installed on each downstream with Actions: read and write
timeout_minutes = 30      # how long a downstream run may take, for every downstream (default 30)

[downstream.consumer-app]                   # the check is named "downstream: consumer-app"
repo = "example-org/consumer-app"           # owner/name
workflow = "library-tests.yml"              # a file in that repo's .github/workflows/
ref = "main"                                # the branch to run on (default: its default branch)
report_only = false                         # true: report the result, never hold the merge (default false)
timeout_minutes = 45                        # overrides the section's (optional)
```

`app_id` is required; `timeout_minutes` is 1 to 300. A downstream's name matches
`[a-z0-9][a-z0-9-]{0,38}`, since it becomes a check's name. `repo` and `workflow` are
required, `workflow` is a file name ending in `.yml` or `.yaml`, and the same `repo` and
`workflow` may be named once. Any other key, a wrong type, or a section with no downstream
fails with exit 2, naming the key.

### What a downstream offers

A downstream takes part by keeping one workflow with this interface; how it installs the
library and which tests it runs are its own:

```yaml
name: Tests against the library
run-name: library ${{ inputs.library-ref }} (${{ inputs.shipmill-id }})
on:
  workflow_dispatch:
    inputs:
      library-repo: {required: true, type: string}   # owner/name of the library
      library-ref: {required: true, type: string}    # the full commit SHA to test
      shipmill-id: {required: true, type: string}    # the id shipmill finds the run by
```

`library-ref` is the pull request's head commit, installed as any git dependency (for a
Python downstream, `uv add git+https://github.com/<library-repo>@<library-ref>`); a fork's
head is reachable through the library's `refs/pull/<N>/head`. The `run-name` must contain
`inputs.shipmill-id`: GitHub's dispatch returns no run, so shipmill finds the run it started
by that id. The run's conclusion is the result: `success` passes, anything else fails.

### The check

One check per downstream, `downstream: <name>`, on the pull request's head:

| Downstream | While it runs | Passed | Failed | Timed out | Couldn't start |
|---|---|---|---|---|---|
| Required (default) | `in_progress` | `success` | `failure` | `timed_out` | `failure` |
| Report-only | `completed`, `neutral` | `neutral` | `neutral` | `neutral` | `neutral` |

The title says what happened (`passed`, `failed: <conclusion>`, `timed out after <M>
minutes`, `report-only: running`); the summary names the library SHA tested, links the
downstream run, and lists its failed jobs' names, never a line of its logs. A run that
couldn't start names the HTTP status and the fix: the App missing on the repo, the workflow
missing on the ref, or a run-name without the id. At the timeout the downstream run is left
running.

`report_only = true` is for a private downstream, whose failure the library's contributors
can't read, or a slow one: its check is `neutral` from the start, and its title carries the
result, so it shows on the pull request and holds nothing. The merge gate reads a required
downstream's check like any other check: red holds the merge, `in_progress` is pending.

### Forks

A fork's head is code no maintainer has read, and a downstream's workflow would run it with
the downstream's secrets. On a fork's pull request shipmill dispatches nothing: a required
check is `action_required` (a report-only one `neutral`), titled `a fork's pull request runs
downstream tests only by hand`, with the command a maintainer runs once they have read the
change: `gh workflow run downstream.yml -f pr=<N> -f sha=<head SHA>`, the head SHA it read
filled in. A bot can't start a fork's run.

A person's start is pinned to the commit they read. The caller's `workflow_dispatch` has a
required `sha` input, and when the pull request's head is no longer that SHA the run exits 1
before the App's key reaches the disk, writing no check and starting no downstream: `the head
of #<N> is <current SHA>, not <sha>; read the new commits and start again with -f
sha=<current SHA>`. A caller written before the `sha` input keeps working unpinned: its pull
requests' downstream runs start and are collected (shipmill sends `sha` on the collect
dispatch only to a caller that declares it), but a person's start on it is refused, naming
`shipmill init --downstream --force`, which rewrites it; `shipmill doctor` WARNs on it.

### The App, the secret, and the workflow

1. Create or reuse a GitHub App with Actions: read and write, install it on each downstream
   repository, and set its id as `[downstream] app_id`
2. Add its private key to the library as the repository secret `SHIPMILL_DOWNSTREAM_KEY`:
   `gh secret set SHIPMILL_DOWNSTREAM_KEY < app.pem`
3. Run `shipmill init --downstream`, which writes `.github/workflows/downstream.yml` (only
   that file; `--force` overwrites it). It runs on `pull_request_target` and
   `workflow_dispatch` with `actions: write` and `checks: write`, and calls shipmill's
   reusable `downstream.yml`, which checks out the default branch, never the pull request's
   code, so a pull request can't switch off its own downstream run
4. Run `shipmill doctor`. Its `downstream` lines FAIL on a caller missing a trigger, the
   call, or a permission (the fix is `shipmill init --downstream --force`), and on a missing
   secret; per downstream, they check through your own `gh` that the workflow is on its ref
   with the three inputs and the run-name, and WARN when your login can't read the repo.
   With the App's key on the host (`--app-key`, or `~/.config/shipmill/app-<app_id>.pem`)
   they FAIL for a downstream the App isn't installed on or lacks Actions: read and write;
   without it one WARN says the installation is unchecked

## A product across repos

A product made of several repos names them in `[product]` ([spec
038](specs/038-product-coordinator.md), D-47). A component repo names its home, and the
home repo, whose gate is the product's coordinator, names its components:

```toml
[product]
home = "acme/product"            # in a component
# repos = ["acme/api", "acme/web"]  # or, in the home repo; needs [agents] app_id
```

A table sets one of the two keys. Each repo is `owner/name`; `repos` is non-empty and lists
no repo twice. In a component, `shipmill gh -R` and `shipmill app-token` for any repo but the
checkout's origin exit 2 naming D-47, before a token is minted. Without `[product]` nothing
changes.

A repo that stands alone records it with a third form, so setup doesn't ask again ([spec
043](specs/043-setup-product-mode.md)):

```toml
[product]
standalone = true
```

Every reader treats it as no `[product]` table. `standalone` takes only `true`, needs no
`[agents] app_id`, and is never set beside `home` or `repos`: `false`, another value, or a
second key exits 2 naming the key. To join a product later, replace the table with `home` or
`repos`.

A repo never names itself: `shipmill gate`, `shipmill gh`, and `shipmill app-token
--product` exit 2 when `home` is the checkout's repo or `repos` lists it.

The home repo's gate, the coordinator, gets a second token over the listed repos, one per
owner, with contents read, issues write, pull requests read, and metadata read:

```bash
shipmill app-token acme/api --app-id 123456 --product   # every listed repo of acme
shipmill gh --product acme/api issue create -t "..."    # gh on acme/api, as the coordinator
```

The token is refused, never printed or cached, when GitHub's answer covers other repos or
grants more than it asked. It is cached in `app-token-product-<owner>.json`, apart from the
session's `app-token.json`, and never reaches git, so a push still reaches only the home
repo. `gh --product` refuses `-R` naming a repo not listed or of another owner, and the
commands that write code or pull requests (`pr` other than list, view, diff, checks, and
status; `release` other than list and view; `repo` other than view and list; `workflow run`;
`run rerun` and `run cancel`). The gate in the home repo checks the App's installation on
every listed repo, with those permissions, before it starts a session.

## Work in progress

`[agents] wip` caps how many issues the agents have in progress at once (an open PR or a
running implementer): `github-issue-triage` runs `triage_state.py --wip N` and starts no
more than the room it reports. It is an `[agents]` key, since it governs agents' work in
the delivery loop (D-32); without it there is no limit:

```toml
[agents]
prompt = "/shipmill:github-issue-triage {repo} triage the new issues"
wip = 3       # at most 3 issues in progress at once (1..100)
outcomes = 5  # at most 5 outcomes in flight at once for the product (1..100)
questions = 10  # no new build work while 10 or more items wait on your answer (1..100)
```

`[agents] outcomes` caps how many outcomes product intake keeps in front of the maintainer
at once (spec 101): every open opportunity issue counts, waiting for an answer or accepted
and still being built. It takes the same range as `wip`, and without it there is no limit.
A product's limit is set once, in its home: a component (`[product] home`) that sets it is
refused, naming the home whose config holds it.

`[agents] questions` caps how many items may wait on the maintainer's answer before the gate
stops starting build work (spec 120). What counts is what `watch_state.py`'s NEEDS_DECISION
row lists for the repo: the issues and pull requests labelled `needs-decision` whose question
has no reply. With N or more of them, the gate's walk hands no issue that reads NEEDS_PR or
UNBLOCKED, an `expedite` one included; it goes on with everything else (incidents, releases,
landing, taking up answers, triage, intake), and a running session is never stopped. Its line
says so, with how many answers free it:

```text
QUIET: nothing needs an agent; read tiers 1-7; the questions limit holds build work on #41 #57: 12 wait on your answer, the limit is 10 ([agents] questions), 3 answers free it
```

A session the gate starts at the limit carries a `Questions limit:` line in its prompt, which
tells it to dispatch no implementer; `shipmill gate --json` gains `questions` (`limit`,
`waiting`, `held`, `free`), and `shipmill status` and `shipmill gate --dry-run --walk` show a `questions` line
whenever the key is set. The limit is per repo, like `wip`, and takes the same range; without
the key there is no limit and nothing changes. A session started by hand is not held by it.

`[roadmap]` is deprecated (D-32): shipmill no longer plans milestones, so nothing reads it.
A config with it still loads and `doctor` warns, naming `[agents] wip`; move `wip` there
and delete the section. It is never refused on a release count (D-63). A milestone
is the maintainer's own list of what a version must hold, and `milestone = true` keeps
making a lane due by it.

`[agents] plugin_update` was removed (spec 031, D-44): gate sessions load the installed
plugin, which runs the CLI release it pins, and the gate reports an install that lags the
latest release instead of updating it. 0.60.0 accepted the key and ignored it; 0.61.0
refused it, and since spec 052 the refusal turns off nothing ([Retired keys](#retired-keys)):
a config with it, whatever its value, loads as without it, and each command says
`shipmill: refused: [agents] plugin_update was removed (spec 031); delete it` on stderr.
`shipmill upgrade` no longer offers `plugin-update`, which turned the key on, and offers
`drop-agents-plugin-update`, which takes it out.

## Where the plugin loads

`[agents] plugin` says who turns the shipmill plugin on (spec 033). With `"host"`, the
default, each person installs it on their own host and nothing in the repo turns it on; with
`plugin = "repo"`, `.claude/settings.json` enables it, so every session in the repo loads it,
a contributor's too. Any other value, or one that isn't a string, exits 2. It changes nothing
the gate loads: a gate session loads the install that applies to its checkout, at any scope
(D-50). The setup checklist reads it: `PLUGIN_COMMITTED` says the repo still commits the
plugin while the key is `"host"`, and setup's `--fix` removes it (D-59).

```toml
[agents]
prompt = "/shipmill:github-issue-triage {repo} triage the new issues"
plugin = "host"   # the default; "repo" enables it in .claude/settings.json for everyone
```

## Who `shipmill gh` writes as without an App

`[agents] identity` says whom a write through `shipmill gh` goes as in a repo without
`[agents] app_id` (spec 037). With `"app"`, the default, such a write exits 2 and `gh` never
runs, while a read runs as the host's `gh` login; with `"host"`, writes run as the host's
`gh` login too, as the repo chose. Any other value, or one that isn't a string, exits 2, and
so does `identity = "host"` with `app_id`, since a repo with an App writes as the App or not
at all (D-14). One call can allow it instead with `shipmill gh --as-host <args>`. The key
changes no delivery hook, and setup still reads an `[agents]` prompt without `app_id` as
unfinished (D-19).

```toml
[agents]
prompt = "/shipmill:github-issue-triage {repo} triage the new issues"
identity = "host"   # agent writes through shipmill gh run as the host's gh login; default "app"
```

## Delivery hooks

In a repo whose config has `[agents]`, the shipmill plugin's delivery hooks
(`hooks/delivery.py`, spec 026) refuse with exit 2 the writes the delivery rules forbid: a
`gh` write without `shipmill gh` while `[agents] app_id` is set and the App is available
to the session, its key at `~/.config/shipmill/app-<app_id>.pem` or `SHIPMILL_APP_KEY` set
(D-14, D-54), a push to the
default branch, a rebase merge (D-96), a merge with the method `[agents] merge` doesn't
name (`--squash` under `merge = "merge"`, the `merge-method` rule, D-96), a force push
without a lease pinned to a commit, and a copy of a private path out of the repo. In a session `shipmill gate` started headless
(its `--settings` env sets `SHIPMILL_GATE=1`, which the hook reads from its own environment
alone), it also refuses a `uv run` of anything but `python`, `pytest`, `ruff`, `mypy`, an
entry of the checkout's `[project.scripts]`, or a path to a `.py` file (D-82): `uv run env`,
`uv run sh`, and a `NAME=value` word where the program goes are refused, while `uv sync` and
uv's own options, such as `--with` and `--no-project`, pass. A session sets a variable in a
file under `tmp/` and runs `uv run --env-file tmp/<name>.env <command>`. Its known limit: `uv run python
-c`, the allowlist's `Bash(uvx *)`, and `uv tool run`, the long form of `uvx`, still start
any program, so the rule narrows the
routing around a denied command without closing it. A person's own session runs `uv` as
before. `[hooks]` holds what a repo may change; the other rules have no switch:

```toml
[hooks]
default_branch = true      # refuse a push to the default branch (the default)
private = ["owner/**"]     # globs, relative to the repo root, whose files never leave it (default: none)
uv_run = ["treaty"]        # programs a gate session's uv run may start besides the built-in ones (default: none)
```

`default_branch` is a boolean, default true; `false` lets a session push the default
branch. `private` is a list of globs, default empty, and the copy rule is on only when it
lists one. `uv_run` is a list of program names, default empty, for a repo whose checks run
another tool through `uv run`. An unknown key or a wrong type fails with exit 2, naming the key. No
environment variable or session setting turns a rule off: change the config through a
pull request, or run the command in your own terminal.

## Notices on fixed issues

shipmill posts no notice on a fixed issue (D-69, #921): no pre-release or stable release
notice and no deployment notice. The person who filed an issue keeps GitHub's own channels:
the issue's subscription, which tells its close and the fixing pull request, Watch →
Releases, a dependency bot for the package, and the release notes.

`github-pr-triage`'s `shipped.py <repo> <prev-tag> <tag>` reports which closed issues a
release fixed, and `--json` prints one object whose `fixed` lists each with its `number`, `tag`,
`stage`, and `source`, so a layer outside shipmill's core can connect a request to its release and tell
whoever asked, by whatever channel it chooses. The stage is `pre-release` for a dev or rc
tag and `stable` for any other; a stable release that promotes an rc reports every issue
that rc fixed, even when the newest tag before it is a later rc. With `--environment
<name>`, `<tag>` is what that environment now runs and `<prev-tag>` what it ran before, and
the stage is the environment's name.

`[notices]` is deprecated (D-69): nothing reads it, the commands that load the config
strictly refuse it ([Retired keys](#retired-keys)), and
`shipmill doctor` warns until it is deleted, by hand or with `shipmill upgrade --apply
drop-notices`. The comments shipmill posted before stay, and
nothing reads them: spec 160 retired their `available` marker and the watch's REQUESTER_REPORT
row that read it. A stable release's plan reason counts no requesters.

## Versions

- The next stable version is the last stable tag bumped by the pending entries, or the open
  pre-release series if that is higher, so `1.0.0rc9` leads to `1.0.0` even when the
  entries alone would give `0.2.0`
- Before 1.0, a major bump moves the minor
- A `dev` build after `1.5.0rc2` is `1.5.0rc3.devN`, so it sorts between the two rcs; `N`
  counts main's first-parent commits
- A hotfix is always a patch on its `X.Y` series

## CLI

The workflows call these; you can run them locally too.

| Command | What it does |
|---|---|
| `init` | Write the policy and the calling workflow; `--caller` rewrites the calling workflow alone from the policy, `--runs-on` names the runner (the operate job's with `--operate`), `--operate` writes the operate one and adds `rollback` and each `deploy.<env>` to `[autonomy]`, `init --downstream` the downstream tests one, `--land-as-app` sets the land job's `land-environment`, and for an origin outside the `shipmill` owner writes the local land job it calls ([Protected default branch](#protected-default-branch)) |
| `ruleset` | Print a branch ruleset that protects the default branch and lets the App land, for `gh api -X POST repos/<owner>/<repo>/rulesets --input -` |
| `operate` | Check environment health, promote after the bake, roll back; `--approve <env>`, `--approve-rollback <env>`, `--dry-run` |
| `doctor` | Check the repository is ready; exit 1 on a failure; `--app-key` checks the `[downstream]` App's installations |
| `downstream start`, `downstream collect` | Start each downstream's tests on a pull request and write their checks; run by the reusable `downstream.yml` |
| `plan` | Decide whether a lane releases now; JSON on stdout |
| `propose` | Open or update the issue for each release a plan proposed |
| `prepare` | Stamp a planned release; `--commit`, `--push` |
| `land` | Push, tag, sync main, and publish a release commit that passed CI; only in a GitHub Actions job, with its token |
| `close-proposal` | Close the lane's proposal issue once its release landed, under `release = "propose"` or on a stable lane that can hold a breaking change |
| `close-milestone` | Close the milestone titled a stable release once it landed, first moving its open issues to the next stable milestone, on a lane with `close_milestone`; exit 1 naming the command of a write left undone |
| `cleanup` | Delete a release commit's work branch |
| `sync` | Bring a stable release made off main into main, to recover a failed sync |
| `notes` | Print a release's notes |
| `settle-minutes` | Print how long to wait after a push: the longest `quiet_minutes`, 0 when `mode = "off"` |
| `autonomy` | Print every stage's `[autonomy]` level, configured and under the hold, with its source (`default`, `config`, or `hold`) and the open hold issues, from the config at `--ref` (default `origin/HEAD`); JSON off a terminal, `--text` for the table |
| `window` | Print the land window, `[land.window]`, at `--ref` (default `origin/HEAD`): open or closed now, when that changes, the last held merge and when the spacing allows the next; JSON off a terminal, `--text` for lines |
| `upgrade` | List the config upgrades this repo hasn't decided; `--apply <id>` makes one's edit in the checkout, `--json` |
| `gate` | Start a Claude Code session for a repo only when its state needs one, with the config's `[agents]` prompt ([agent modes](design/agent-modes.md)) |
| `launchd` | Run `gate` for a dedicated checkout every few minutes on a Mac |

Exit codes: `0` done, a plan may decide to skip; `1` doctor found a failure; `2` bad input
or a state shipmill refuses to act on.

## Limits

- Without the opt-in, landing pushes the release commit, the tag, and the sync to main and
  `release/*` with the workflow token, as `github-actions[bot]`, so a branch rule that
  blocks that push fails the landing. On an organization repository the workflow token
  can't pass branch rules: a ruleset refuses the GitHub Actions integration as a bypass
  actor, and classic branch protection accepts it in the pull request bypass list but
  stores an empty list. A required status check blocks the push too, since the release
  commit's CI reports as `ci / checks` rather than `checks`. To protect the default branch
  there, land as the App ([Protected default branch](#protected-default-branch))
- A run cancelled before its cleanup job gets a runner leaves its `shipmill/<tag>` work
  branch on origin. The next run's prepare deletes it and pushes its own when no other run
  of your Release workflow is queued or in progress, which takes `actions: read` on the
  prepare job in `.github/workflows/release.yml` (`shipmill init` writes it). Without that
  permission the run stops at the branch, stays green, and says so in a "Work branch held"
  warning and the run summary; delete the branch by hand, or add the permission
- A push made with the workflow token starts no workflow: that is why publishing goes
  through `dispatch`, and why, without the opt-in, the sync commit on main runs no CI of
  its own
- A publish workflow must accept a tag whose commit is not on main: pre-releases and
  promoted stable releases are tagged off main
- The version comes from `pyproject.toml` or from tags; other version files are covered by
  `version_lines`

