# Install shipmill

shipmill has three parts. Each one works without the next, so stop after the part you
need:

| Part | Runs | You get |
|---|---|---|
| 1. The skills | in Claude Code, when you ask | triage, fixes, PR landing, and watch, on demand |
| 2. Release lanes | in the repo's own GitHub Actions | releases cut by policy from the CHANGELOG, no agent needed |
| 3. The agents' schedule | on your machine or in the cloud | triage and landing without you starting them |

The fast path, from the root of your repo:

```bash
claude plugin marketplace add shipmill/shipmill && claude plugin install shipmill@shipmill --scope user && claude "/shipmill:shipmill-setup"
```

It adds the marketplace, installs the plugin (both are safe to rerun), and starts Claude
Code with the `shipmill-setup` skill, which inspects the repo, asks you to choose the
lanes, and does parts 2 and 3 on a branch, ending with a pull request. The rest of this
page is what it does, for doing it by hand or checking its work.

## Before you start

- A GitHub repository with a hand-written `CHANGELOG.md`, or one you're willing to start
- [`gh`](https://cli.github.com/) signed in (`gh auth status`) as someone who can push,
  run workflows, and change the repo's settings
- [`uv`](https://docs.astral.sh/uv/), to install the CLI. Python 3.10 or newer for the
  skills' scripts
- [Claude Code](https://code.claude.com/) for parts 1 and 3

With the plugin there is no global install: run the CLI as `uvx shipmill==<plugin version>
<command>`, with the version `claude plugin list` shows for `shipmill@shipmill`, the form
`shipmill doctor`'s fixes print; uv fetches that release from PyPI once and keeps it in its
cache. In a Claude
session the plugin's delivery hook refuses a bare `shipmill` with that line (D-160), and a
session start says when a `shipmill` on your `PATH` is another version. The commands below
use, with the plugin's version in place of `X.Y.Z`:

```bash
CR="uvx shipmill==X.Y.Z"
```

For a shorter command in your terminal, the [README](../README.md#running-the-cli) has a
small wrapper that runs the plugin's own install, with its caveat: it reads
`~/.claude/plugins/installed_plugins.json`, a Claude Code internal file, not a contract.

Without the plugin (the release lanes alone, or the CLI without agents), install the CLI from
PyPI and upgrade it by hand:

```bash
uv tool install shipmill
uv tool upgrade shipmill
```

That puts `shipmill` on your `PATH` (`uv tool update-shell` adds uv's tool folder if it
isn't there yet), and the commands below run with `CR=shipmill`. With the plugin installed
too, that `shipmill` drifts from the plugin's release until you upgrade: `doctor` and
`status` report a `shipmill` on `PATH` whose version differs from the plugin's, `doctor` as a
WARN, with the fix (`uv tool upgrade shipmill`, or the plugin's update when the CLI is the
newer one). `shipmill --version` prints the version it is.

The plugin pins its CLI (spec 031): its skills, their scripts, and its hooks run `uvx
shipmill==<version>`, the version in the plugin's own `.claude-plugin/plugin.json`, in every
session, a headless gate's included (its allowlist has `Bash(uvx *)`). Whatever release of
the plugin a session loads, the CLI it runs is the same release, so an older install is an
older release that is consistent with itself.

The marketplace serves releases, not `main`: its entry names the latest release tag
(`"source": {"source": "github", "repo": "shipmill/shipmill", "ref": "vX.Y.Z"}`), which each
release's stamp moves with `plugin.json`. Installing or updating the plugin gets that
release; the commits merged since wait for the next one. `doctor`, `status`, and the gate
compare an install against that ref.

shipmill is published to PyPI on each stable and hotfix release, as `shipmill`, the same
releases `@v0` follows. It needs Python 3.14: `uv tool install` and `uvx` fetch that
interpreter when you don't have it, while `pip install shipmill` on an older Python fails
to find a version that fits.

## 1. Install the skills

In Claude Code, run these one at a time. The first adds the marketplace, the second
installs the plugin from it:

```
/plugin marketplace add shipmill/shipmill
```

```
/plugin install shipmill@shipmill
```

In the interactive `/plugin` menu, the marketplace source is only `shipmill/shipmill`.

Or from a shell, at user scope:

```bash
claude plugin marketplace add shipmill/shipmill && claude plugin install shipmill@shipmill --scope user
```

The skills are then `/shipmill:github-issue-triage`, `/shipmill:github-pr-triage`, and so
on; [flow.md](flow.md) shows what to say to each.

The plugin is installed per person by default (spec 033): each person who wants shipmill
installs it on their own host, and nothing in the repo turns it on. A gate session loads the
install that applies to its checkout (D-50), so the maintainer's own install is enough for
the gate. Keep this default for a repo that takes outside contributions: see
[Contributors](#contributors).

### One install, at user scope

Keep one install of `shipmill@shipmill` on a host, at user scope (spec 039). Every folder
loads it, gate checkouts included, and one command, run anywhere, updates it:

```bash
claude plugin marketplace update shipmill && claude plugin update shipmill@shipmill --scope user
```

A repo's `.claude/settings.json` may enable the plugin (`enabledPlugins`, below); that turns
it on for the repo, and the user install supplies it. An install at project or local scope
is keyed on one folder and wins over the user install there, so that folder keeps loading
its own release until someone updates it in that folder: with many of them, sessions run
stale skills. shipmill never creates one or prints a command that does. `doctor`, `status`,
the setup checklist, and the gate's tick report the project- and local-scope installs keyed
on the repo's checkout, its linked worktrees, or its gate checkouts, and `shipmill factory`
every one on the host, as one row, `PLUGIN_SHADOWING`, with their count, versions, folders, and how many
of those are missing, and the fix:

```bash
shipmill plugin-clean          # a dry run: one line per install, deepest folder first
shipmill plugin-clean --apply  # remove them, from your terminal
```

The dry run changes nothing. `--apply` runs only with a terminal on standard input, so no
agent session runs it, and only when the host has a user-scope install (else it names
`claude plugin install shipmill@shipmill --scope user`). For each install it runs `claude
plugin uninstall shipmill@shipmill --scope <scope>` in its folder and writes the folder's
`.claude/settings.json` and `.claude/settings.local.json` back byte for byte, since the
uninstall also drops the plugin from `enabledPlugins`; it then checks `claude plugin list
--json` and stops, exit 2, on any change beyond that install. A folder that no longer
exists is created for the uninstall and removed again. An install keyed on a linked git
worktree is a `manual` line: no `claude plugin` command reaches it, so you delete its entry
in `~/.claude/plugins/installed_plugins.json` by hand, as the line says. The last line is the
user install's update when it lags. Exit 0 when no keyed install is left, 1 when some are.

To turn the plugin on for everyone who opens the repo instead, set `[agents] plugin = "repo"`
in `.github/shipmill.toml` and commit this to its `.claude/settings.json`. Then every
contributor's Claude Code is offered the plugin and its hooks when they open the repo:

```json
{
  "extraKnownMarketplaces": {
    "shipmill": { "source": { "source": "github", "repo": "shipmill/shipmill" }, "autoUpdate": true }
  },
  "enabledPlugins": { "shipmill@shipmill": true }
}
```

The delivery hooks come with the plugin (spec 026): in a repo whose `.github/shipmill.toml`
has an `[agents]` section, they refuse with exit 2 a `gh` write without `shipmill gh` while
`app_id` is set and the App is available to the session (its key at
`~/.config/shipmill/app-<app_id>.pem`, or `SHIPMILL_APP_KEY` set, as in every gate session;
spec 033), a push to the default branch, a rebase merge, a force push without a lease
pinned to a commit, and a copy of a `[hooks] private` path out of the repo, each with the
command to run instead. In a session `shipmill gate` started headless they also refuse a
`uv run` of anything but Python and the project's tools (D-82), which `[hooks] uv_run`
widens; `uv run python -c`, `uvx`, and its long form `uv tool run`
still start any program, a known limit. One rule runs in every repo, with or without a
config (D-160): a bare `shipmill`, by name or a path ending in `/shipmill`, is refused with
`uvx shipmill==<plugin version>` and the same arguments, while `uvx shipmill==...`, `uvx
--from ... shipmill`, and `uv run shipmill` pass. Everywhere
else they allow every command. A SessionStart hook prints, when a `shipmill` on your `PATH`
answers `shipmill --version` with another version than the plugin's, both versions and the
command to run; it installs nothing, reads no network, and says nothing otherwise. A Stop hook checks a headless gate session's end (spec 062):
when its final message addresses the maintainer (names `@<login>`, or starts a line with
`For you`, `Decision needed`, or another of its phrases) and the session filed no issue and
labelled nothing `needs-decision`, it refuses that stop once with exit 2, so the session puts
the request on GitHub; an interactive session or a person's is never checked. They need `uv` on your
`PATH`, which runs them on a Python 3.11 or newer it finds or installs. When a hook can't
start its script (no `uv`, no such Python to be had, offline or with `python-downloads =
"never"`, or the script missing), it prints `shipmill hook: can't start hooks/delivery.py
(<the reason>); this command runs unchecked, see shipmill doctor` and exits 1, so the
command runs unchecked rather than every command being blocked. `$CR doctor` tests them:
for a repo with `[agents]` it prints one line per rule, on or off, and runs a self-test
that FAILs naming the fix when the PreToolUse hook doesn't refuse, or the Stop hook doesn't
refuse a stop that asks the maintainer or doesn't let it end once refused, which keeps a headless gate from
starting a session. The switches are in [the policy](release-lanes.md#delivery-hooks).

For a checkout of shipmill you edit, or for Codex, link the skill folders instead:

```bash
for s in ~/src/shipmill/skills/*/; do ln -sfn "$s" ~/.agents/skills/; done
```

A linked skill answers its name without the plugin's prefix on this machine in place of
the plugin's, so a gate session whose prompt leaves the prefix out runs the checkout,
behind or on a feature branch. Prompts call the plugin's as `/shipmill:<skill>`, and `shipmill factory`
and the setup checklist report each link or copy in `~/.claude/skills` or
`~/.agents/skills` as `SKILL_SHADOWED`, with its fix.

## 2. Set up release lanes

Work on a branch; everything below lands in one pull request.

### Prerequisites

| Needed | Fix |
|---|---|
| `CHANGELOG.md` with an Unreleased section, in keep-a-changelog (`## [Unreleased]`) or dash (`## Unreleased`) style | create it, or rewrite the entries `doctor` names |
| A stable `vX.Y.Z` tag to count from | tag the last release; shipmill never invents one |
| A CI workflow other workflows can call, on the commit they name | add the trigger below and pass `ref: ${{ inputs.ref }}` to `actions/checkout` |
| A publish workflow started by hand with a `tag` input, building that tag | add the input; drop any check that the tag is on main, since rc and stable tags are off it |
| `github-actions[bot]` can push main, `release/*`, and `v*` tags | a rule that blocks its push fails the landing; on an organization repository GitHub can't exempt it (a ruleset refuses it as a bypass actor, classic protection drops it) and the release commit's CI reports as `ci / checks`, not `checks`. To protect the default branch there, opt in to landing as the App: with `[agents] app_id` set, or `[release] app_id` for [an App that only releases](release-lanes.md#a-release-app-of-its-own), the `shipmill-land` environment holding its `SHIPMILL_LAND_KEY`, `land-environment: shipmill-land` on the land job (`shipmill init --caller --land-as-app --force`), and the ruleset `shipmill ruleset` prints, land pushes main and `release/*` as the App, the ruleset's bypass actor; the `v*` tags stay with `github-actions[bot]` ([Protected default branch](release-lanes.md#protected-default-branch)). `shipmill doctor`'s `landing` row checks it |
| No other release automation | remove or disable it in the same pull request, so two tools never tag |

The CI trigger:

```yaml
on:
  workflow_call:
    inputs:
      ref:
        type: string
        required: true
```

Outside a call `inputs.ref` is empty, so pushes and pull requests keep checking out their
own commit.

### Write the files

```bash
$CR init --ci ci.yml
```

This writes `.github/shipmill.toml` in `mode = "dry-run"` and
`.github/workflows/release.yml`, which wires shipmill's reusable workflows to your CI, and
turns on changelog fragments: `fragments = "changelog.d"` in the policy and
`changelog.d/README.md`, so each pull request adds its entry as a file there instead of
editing `CHANGELOG.md` (spec 013). `$CR init --ci ci.yml --no-fragments` writes neither, and
each pull request edits Unreleased. `--runs-on <runner>` puts shipmill's release jobs on a
runner: a label, such as `self-hosted`, or a JSON list of labels. The policy's
`[autonomy]` is written out, with `release` at its default, `act` (spec 040). Then edit the policy: which lanes, when each releases, what each dispatches, and the
gates. The keys are in [The policy](release-lanes.md#the-policy). For a uv
project, add `after_stamp = ["uv lock --check"]`.

`release.yml`'s schedule follows the policy's triggers: an hourly tick when a lane sets
`milestone` or the stable lane promotes with `quiet_minutes`, one cron per window time when
the lanes only use `schedule`, and none when every run starts from a push or by hand. After
editing the policy, rewrite `release.yml` alone with
`$CR init --caller --force --ci ci.yml` (add the same `--runs-on`); `--caller` reads the
policy already there and can't be combined with `--operate` or `--no-fragments`.

### Check

```bash
$CR doctor
$CR plan --lane rc --dry-run
$CR plan --lane stable --dry-run
```

`doctor` must pass every line. It checks:

- A `checkout` row, after the policy and its `refused` rows: whether HEAD contains `origin/<default branch>`
  as last fetched (read from the local `origin/HEAD`, with no fetch). The workflows,
  `.github/shipmill.toml`, and `pyproject.toml` are read from the working tree, so a WARN
  names the branch or a detached HEAD and how many commits it is behind, with the fix:
  `git switch <default> && git pull`, or run doctor from a worktree of `origin/<default>`.
  An unset `origin/HEAD` is a WARN too, fixed by `git remote set-head origin --auto`
- A CHANGELOG with an Unreleased section, in keep-a-changelog or dash style
- A stable `vX.Y.Z` tag to count from
- A CI workflow that runs on `workflow_call` with a `ref` input and checks that ref out
- A `release.yml` schedule holding every cron the policy needs: a WARN names each missing
  line and `init --caller --force` as the fix; an hourly `M * * * *` cron covers every need,
  and extra crons are never warned about
- A workflow for each `dispatch` entry that runs on `workflow_dispatch` with a `tag` input
- For each environment, a workflow that runs on `workflow_dispatch` with `tag` and
  `environment` inputs, and a job that sets `environment:`
- When an environment uses `from`, `health`, or probes, `.github/workflows/operate.yml`
  (which `init --operate` writes) granting `deployments: write` and `actions: write`, and
  `issues: write` once an environment has `health` or probes (for incidents) or a stage
  proposes
- An `[operate]` section with known keys only, `rollback_after` in 1..20 and a non-empty
  `incident_label`
- No `[tool.uv.sources]` entry taken from a local path, which CI and users don't have
- No branch named `shipmill` on origin, which would block the `shipmill/<tag>` work branches
- With an `[agents]` section, a `merge-checks` row: the lines `$CR merge-checks` prints
  (spec 080), each status check a merge to the default branch requires and what its jobs
  run, judged at the configured `[autonomy] land`. Under `land = "act"` it is a WARN when no
  check is required or none that is runs tests, a type check, a lint, or an import-boundary
  check; the row is never a FAIL, and its WARN leaves doctor's exit code as it is
- With an `[agents]` section, a workflow under `.github/workflows/` that runs on
  `pull_request`, `pull_request_target`, or `merge_group` (#2269): without one, the `ci` row
  FAILs, since an agent's pull request then gets no checks and its merge is refused
  (`no checks: none ran on <sha7>`). A `workflow_call`-only workflow doesn't count. Its fix
  asks for a workflow running the repo's tests, type check, or lint on `pull_request`, on a
  self-hosted runner for a private repository
- With `[agents] mode = "headless"`, a `hooks` WARN when a pull-request workflow's test
  command runs a program a headless gate session's `uv run` won't start (D-82), such as
  `node --test` or `npm test`, so the hook refuses the session's `test_proof.py` call; it
  names the line to add, such as `uv_run = ["node"]` under `[hooks]`. The WARN leaves
  doctor's exit code as it is
- The `shipmill@shipmill` plugin installs on this host, as `status` reads them: a WARN with
  the update when the user install is behind the latest release (read with `gh`), and a
  `PLUGIN_SHADOWING` WARN naming `plugin-clean` for the project- and local-scope installs;
  without `claude` on PATH it says they weren't read

Each `plan` prints JSON; its `version` must be the next version you expect. If it isn't,
fix the bump lists or the tags, not the version.

### Go live

1. Open the pull request and merge it
2. Run the Release workflow by hand in dry-run, and read the release commit it would make
   in the run's summary:

   ```bash
   gh workflow run release.yml -f dry-run=true
   ```

3. Create the labels the skills and gates read. These are the ones you'll meet, each with the
   config that wants it and its description; `role:` stands for `role:maintainer` and
   a `role:<name>` label for each role `[agents.roles]` defines, a role's item, and `human` is the
   older label for one:

   <!-- label-table setup -->

   - `blocked`, always: Waits on another issue, here or upstream
   - `postponed`, always: Triage decided not now; revisited after the next stable release
   - `release-blocker` (`[gates] blocker_label`), always: Holds the release lanes the policy names until closed
   - `shipmill-hold`, always: While open, no lane releases except a hotfix started by hand
   - `human`, with [agents]: A person's item: its assignees do it, and a shipmill session hands it off
   - `needs-decision`, with [agents]: A shipmill session asked a question here; waits for a reply
   - `role:`, with [agents]: A step for the {name} role: its people do it
   - `shipmill-permission`, with [agents] app_id: A permission the App's owner grants and accepts on its installation

   <!-- label-table end -->

   The setup checklist reports each label the config wants that the repo lacks, these and the
   others the skills read, and `--fix` creates them:

   ```bash
   $CR state setup <owner/repo> --fix
   ```

   `--fix` creates each label as the identity `[agents]` names, or as you with no `[agents]`
   section; with `identity = "none"`, or none chosen, it writes nothing. `--fix` writes the
   plugin into `.claude/settings.json` only with `plugin = "repo"`; commit that in a follow-up
   pull request. With the default, `plugin = "host"`, it never creates that file: the checklist
   reads `PLUGIN_OK` when an install applies to the repo's folder, `PLUGIN_MISSING` with the
   install command when none does, `PLUGIN_COMMITTED` when the file still enables the
   plugin, which `--fix` removes (with its marketplace when no other plugin uses it, and the
   file when nothing else is left; commit that too) unless you keep it with `plugin =
   "repo"` (D-59), and `PLUGIN_SHADOWING` when
   the host has project- or local-scope installs, which `--fix` leaves. It turns
   on the repo setting that deletes a pull request's branch when it merges, too: stacked
   pull requests are retargeted only when the branch under them is deleted

4. Set `mode = "release"` in `.github/shipmill.toml` and merge it

From here, releases are cut by policy on each push to main, on the lanes' schedules, and
by hand from the Release workflow.

## 3. Choose where the agents run

Releasing needs no agent. Triage and landing do, and run wherever you start them:

| Option | Runs | Stops when |
|---|---|---|
| On demand | in your session, when you invoke a skill | the task is done |
| `/loop 30m /shipmill:github-ship-watch <owner/repo> — watch and triage` | in an open session | the session closes |
| The gate | a new background session on your machine, only when the repo needs one | you remove the job |
| A `/schedule` routine | in the cloud, with your machine off | you delete it |

Start on demand. For anything that runs for days, prefer the gate: each launch is a fresh
session, and a quiet tick makes no model call. A cloud routine may not load the plugin,
so give it the prompt in [flow.md](flow.md#keeping-it-running), which clones shipmill.

### The gate

`shipmill gate` reads the repo's state and starts a Claude Code background session only
when something needs an agent, no session it started is still working or waiting on you,
and the findings changed since its last launch. Something needs an agent when
github-ship-watch's `watch_state.py` marks a row `agent: true`: a failed or stalled release
bot, a release missing from PyPI, issues triage owes, a failed operate
run, or an open incident; open PRs count too unless `[autonomy] land` is `observe`. A
promotion waiting on you or an unhealthy environment starts nothing. [Agent
modes](design/agent-modes.md) has the details.

1. **Say what a session may do**, in `.github/shipmill.toml`, merged before the job
   starts. Start without merges for the first week:

   ```toml
   [agents]
   prompt = "/shipmill:github-issue-triage {repo} triage the new issues; do not merge"
   retry_hours = 24   # an item a session was handed goes to another after this
   prune_hours = 6    # prune the landed worktrees this often, after the tick's decision; 0: every tick
   sweep_hours = 6    # read the timed sections (stalled releases, upgrades, plans) this often; 1..168
   claim_minutes = 60 # a session's claim on an issue or pull request lapses after this; 15..1440
   idle_days = 3      # an idle subject naming nothing to wait on is handed once more after this; 0..90, 0: never
   parked_days = 7    # an issue triaged with nothing new goes back to triage after this; 0..90, 0: never
   cache_days = 7     # an item cache row older than this is read again from GitHub; 1..90
   catch_up = true    # each tick fast-forwards your checkout's default branch when that can't lose work
   max_wait_minutes = 15 # interactive only: stop a session that waited this long; 0: never
   stall_minutes = 30 # stop a headless session whose log was silent this long (STALLED); 0..1440, 0: never
   # app_id = 123456  # sessions write as this GitHub App; unset: as your gh login
   # mode = "headless" # interactive (default): sessions ask you; headless: `claude -p`, they ask on GitHub
   # max_sessions = 1  # the most gate sessions at once, 1..8; headless mode only, interactive reads it as 1
   # wip = 3          # at most 3 issues in progress at once (1..100); unset: no limit
   # projects = 2     # at most 2 projects active at once, set in the product's home; unset: no limit
   # self_found_held_since = 2026-12-12 # needs app_id: an issue the App files itself from this date waits until you accept it; unset: never

   # [agents.roles]   # who receives a step an agent can't do (spec 036); optional
   # maintainer = ["octocat"]        # unset or []: your gh login
   # infra = ["octocat", "hubot"]    # GitHub logins, never an App's [bot]
   # legal = ["@example-org/legal"]  # a team, as @org/team: mentioned, not assigned
   # accounting = []                 # nobody yet: falls back to the maintainer

   # [agents.sandbox]  # what a sandboxed headless session may reach beyond the default (spec 087); optional
   # domains = ["registry.npmjs.org"]  # host names, or *. and a name; no scheme, port or path
   # read = ["~/.config/some-tool"]    # absolute or ~/ paths, without ..: taken out of the deny list
   # write = ["~/.cache/pnpm"]         # absolute or ~/ paths, without ..: extra paths a session may write
   # [[agents.sandbox.tunnels]]        # checked, but opens nothing yet (#1589)
   # ssh = "readonly@db.example.com"   # [user@]host, no options
   # local = 15432                     # 1024..65535, each once
   # remote = "127.0.0.1:5432"         # host:port on the far side
   ```

   A malformed `[agents.sandbox]` key is dropped, so sessions run without it, and named by
   `doctor`, the tick, and every command that loads the config; a key shipmill doesn't know
   there fails the load. A pull request that adds an entry under it asks the maintainer,
   whatever `[decisions] security` sets (D-110).

   `--sandbox is experimental: a session under it can't reach GitHub yet (#2079, #2080)`:
   `gh` is refused its login and `uvx shipmill gh` uv's tool dir, so a gate started with
   `shipmill gate --sandbox` or `shipmill launchd --sandbox` runs sessions that write nothing.
   Its help, a stderr line when the flag is passed, and doctor's `sandbox` row say so; these
   words come off with the pull request that closes the last of the two.

   A session claims an issue or pull request before it works on it (spec 102): a ref on
   GitHub, `refs/shipmill/claims/<N>`, naming its holder, with a lease of `claim_minutes`
   that lapses by itself. The gate claims each subject before it launches and renews the
   claim on its ticks, so `claim_minutes` must outlast the tick interval (`doctor` warns when
   it isn't more than the launchd job's interval, or the `--every` a job written before spec
   138 carries); github-issue-resolve and
   github-issue-triage take theirs with `$CR claim <N>`. The claims are the repo's, so two
   gates on one repo, or a gate and a session you start by hand, share them: an issue
   another holder claims is left alone until its claim is released or lapses. `$CR claim
   --list` prints the live claims with their holders.

   `max_sessions` (default 1, 1 to 8) is the most gate sessions that run at once in the
   repo (spec 116). It applies in headless mode only (`mode = "headless"`), where the gate
   tracks each session by its own process; in interactive mode the gate reads it as 1, and
   `doctor` warns naming the key. At 1 nothing changes. Above 1, a tick under the cap starts
   one session per untaken item, each in its own worktree,
   `.claude/worktrees/gate-<session id>`, so no session runs in the gate's checkout, and the
   gate removes each clean one on the tick that records its session's end. M sessions spend the account's usage
   together, so a usage limit then drains up to M times faster.

   A walk reads tiers 4 and 6 only when the list read shows an item due, in every repo
   (spec 131): it reads one list query of the open items' labels, `updatedAt` and GitHub
   blocked-by relations, and reads tiers 4 and 6 (the comments of the items waiting on a
   decision, and `triage_state.py` over the open issues) only when an item was written on
   since the last walk that read them (`listed.json` in the state directory), an item or a
   blocker of one closed since, a hand of theirs is due again, the last walk handed from
   them, or the tick sweeps. `$CR gate --dry-run --walk` and `$CR status` read the repo's facts;
   `--full` still parses and changes nothing. shipmill writes and reads no state labels:
   `[agents] state_labels` is a removed key, so commands stop on a config that
   sets it; delete the key, or run `$CR upgrade --apply drop-agents-state-labels`.

   Parked work wakes by itself (spec 092). `idle_days` (default 3, 0 never): a subject a
   session wrote nothing on waits for the item its waits-on marker names to change, or, when
   it names none, is handed once more after that many days to act, post its hold, or ask one
   needs-decision question. `parked_days` (default 7, 0 never): an issue triaged with nothing
   pending and nothing new for that long goes back to triage, save a goal plan, an
   opportunity, and a request handed to product intake. Each is an integer from 0 to 90; a
   config without them loads with the defaults.

   Work the agents find themselves waits for you (spec 165, D-262). With `[agents]
   self_found_held_since = <date>` (a TOML date; it needs `app_id`, and without it the config
   refuses the key), an open issue the App filed in a gate session on or after that date,
   outside accepted work (a build of an approved spec, an item of an accepted plan, a
   sub-issue of a focused project, an issue another repo's gate waits on, or one of
   shipmill's own labels), reads BLOCKED, `self-found, held until the maintainer accepts it`,
   and the start predicate's `found` clause holds it. `$CR decision note <n> --by <you>
   --accept` frees it, run in a session of your own or by hand (a gate session is refused); a
   later decision note without `--accept` takes that back, and no reaction counts. `$CR pool review` lists the held issues under `held` and
   proposes `held-stale` for one not updated for 30 days, which `$CR pool take` closes as not
   planned. Without the key nothing changes.

   `shipmill roles` prints each role resolved (`--text`, `--json`, or `--flags` for
   triage_state.py's `--role` arguments); a malformed `[agents.roles]` exits 2 from every command that reads
   the config, `doctor` included.

   Agents that implement work toward the product's direction, `docs/product.md`, which
   setup writes from your answers ([direction.md](direction.md)). How one of its goals
   becomes a plan and projects, what `projects` limits, and how the goal ends met or
   dropped is in [goals.md](goals.md).

   Gate sessions load the installed plugin (spec 031, D-44), as any session on the host
   does: the gate passes no `--plugin-dir` and never changes an install. A session loads the
   most specific scope the plugin is installed at for the checkout's project (local, then
   project, then user, then managed; a linked worktree's project is its main checkout, so an
   install keyed on the worktree itself is never loaded). Before it starts a session the
   gate reads that install and the latest release, and the tick prints one line, with its
   fix, for the user install when it lags, each project- or local-scope install that
   applies, at any version, with `plugin-clean` as its fix, an install keyed on the gate's
   linked worktree, the gate's own CLI when it lags, and a config whose `requires` the
   version sessions load doesn't meet; the session starts all the same. None of it holds a
   session, and no launch reads PyPI. A failed read is printed and the session starts.

   The gate runs on the version sessions load (D-164). Its launchd job starts `uvx --from
   shipmill@latest shipmill`, which a plist can't pin to the plugin's version, so a tick whose
   own version differs from the install a session in its checkout loads re-executes itself
   once, before its first GitHub read, as `uvx shipmill==<plugin version>` with the same
   arguments (about a quarter of a second while uv has that release cached). The tick prints
   `plugin version: the gate re-executed from <old> to <new>, the plugin's`, and `tick.json`
   and the tick's journal line record it under `switched`; the re-executed process carries
   `SHIPMILL_GATE_SWITCHED`, so it never re-executes again. When `uvx` can't run that
   release (the index unreachable, a version it won't resolve) the tick says so and runs on
   its own version. It never re-executes into a release below 0.286.0, the first whose
   `tick.json` read ignores a key it doesn't know: for an older plugin the tick runs on its
   own version and records why under `switched` in its journal line and `gate --json`, not in `tick.json`, which the older plugin would refuse; update the plugin to move the gate onto
   its version. From 0.286.0 on, a `tick.json` key a release doesn't know is ignored, while a
   known key's malformed value still fails the tick. The marketplace's ref moves only once PyPI serves a release (D-50), so
   `uvx` finds the version an updated plugin names. So gate, sessions, the plugin's scripts and
   its hooks run one version per machine, and one switch remains: keep the marketplace's
   `autoUpdate` on, and every gate and session moves to a release together, or leave it off
   and update by hand with `claude plugin marketplace update shipmill && claude plugin update
   shipmill@shipmill --scope user`. `status`, `doctor`, and the setup checklist
   report the user install when it is behind and the keyed installs as one
   `PLUGIN_SHADOWING` row ([One install, at user scope](#one-install-at-user-scope)), and
   name the install a session loads.

   `[agents] plugin_update` was removed (spec 031), whatever its value: a command that reads the
   config stops on it, naming it; `$CR upgrade --apply
   drop-agents-plugin-update` deletes it. To bring
   the install up to date, run the fix `doctor` or `status` prints, `claude plugin
   marketplace update shipmill && claude plugin update shipmill@shipmill --scope user`

   A config may name the oldest shipmill it is written for with a top-level `requires =
   ">=X.Y"` ([the policy](release-lanes.md#the-policy)): an older CLI exits 2 naming the
   bound and the commands that update the plugin and the CLI, instead of failing on a key it
   doesn't know

   Without `app_id`, a session writes as your `gh` login, so its pull requests, merges,
   and commits read as yours. Set it before you schedule the gate, to have them made by a
   GitHub App's bot instead (see
   [Give the sessions their own identity](#give-the-sessions-their-own-identity)): until
   then the setup checklist reads `AGENTS_NO_APP` and github-ship-watch `GATE_NO_APP`,
   both an action for you (D-19)

2. **Give it its own checkout.** A session branches and commits where it starts, so never
   your working copy. From the repo's checkout, make a detached worktree outside the repo,
   where a cleanup of the repo's `tmp/` can't delete it:

   ```bash
   git worktree add --detach ~/.local/share/shipmill/gates/<owner>/<repo> origin/main
   ```

   For an interactive gate, open `claude` in that folder once and accept its trust prompt:
   it is outside the checkout you trusted. If `git check-ignore tmp` prints nothing, add
   `tmp/` to `.git/info/exclude`. A gate set up before #1156 has its checkout at
   `tmp/shipmill-gate` and keeps working there; shipmill-setup offers to move it

3. **Try it once.** This prints the decision and changes nothing:

   ```bash
   $CR --repo ~/.local/share/shipmill/gates/<owner>/<repo> gate <owner/repo> --dry-run
   ```

   Its prune follows the tick's schedule, every `prune_hours`: when one isn't due it
   prints `prune due at <time>` and judges no worktree, else the `would prune` lines.
   `$CR worktrees --prune --dry-run` lists what a prune would remove anytime

   After the prune each tick catches your checkout's default branch up to `origin`'s, by
   fast-forward only (D-66), from `origin/main` as the tick has it (D-158: fetched at most
   once a tick, and not at all when the pre-check saw `main`'s head unmoved): `git update-ref`
   when no worktree has it checked out, and `git merge --ff-only` in your checkout when it
   has it checked out, its tree is clean, and the branch is only behind. It prints `catch-up: main 3 commits → origin/main`,
   a dry run `would catch up: ...`, and a failure `catch-up failed: <error>`, which never
   fails the tick. A dirty tree, a default branch checked out in another worktree, or one
   ahead or diverged is left as it is, and `shipmill status` keeps naming the fix; `catch_up = false` turns it off

4. **Schedule it.** On a Mac:

   ```bash
   $CR --repo ~/.local/share/shipmill/gates/<owner>/<repo> launchd <owner/repo>
   ```

   This writes `~/Library/LaunchAgents/dev.shipmill.gate.<owner>.<repo>.plist`, loads it,
   and runs it once now; the log is under `~/Library/Logs/shipmill/`. The job holds the
   checkout's absolute path, since launchd expands no `~`. On Linux, run
   `$CR --repo ~/.local/share/shipmill/gates/<owner>/<repo> gate <owner/repo> --refresh`
   from a systemd timer, whose interval plays `--interval`'s part below

   The job runs a tick every `--interval` minutes (1 to 1440, default 5; the job's
   `StartInterval`, and `--check-every` is the same option), and the
   tick's first GitHub read is a pre-check (spec 103): a few conditional REST reads (the
   newest updated issue or pull request, the default head, the latest release, the watched
   workflows' runs, and the repo's newest Actions runs) that GitHub answers 304 when nothing
   moved, kept in the state directory's `precheck.json`. The change check, the GraphQL query
   that decides whether to walk, runs on a tick with no session of the gate working when the
   pre-check moved, or when a gate-side change is due: a pre-check move runs the change check on
   the same tick (spec 138). Elapsed time alone
   runs it only through the sweep, every `[agents] sweep_hours` (default 6), save while the last
   change check found a pull request or an idle hand waiting on another repo's item, whose
   close no pre-check read sees: then it also runs 60 minutes after the last one. What the
   pre-check can't see, such as an outside App's check run on a pull request, is read on the
   next change check, up to `sweep_hours` later; if your pull requests wait on such checks,
   lower `sweep_hours`, or ask for a pre-check read of them (one more conditional REST read in
   `precheck.py`). So a change is seen and read within `--interval` minutes, at most one
   change check a tick; a tick whose change check failed, or whose walk stopped before it
   settled, keeps the reads it started with, so the next tick reads the same move again.
   Between change checks a tick reads no hold from GitHub and decides from the one the last
   change check read; a launch always follows a change check, which reads the hold first. The
   gate still accepts `--every`, which a job written before spec 138 passes it, and reads it
   for nothing; running the `launchd` command above again writes the job over without it

   `$CR factory` checks this machine's side, one line per check: the launchd job and its
   log, the gate's sessions, the App, the shipmill installs, the checkout, and the
   worktrees, each read on its own (a JSON object off a terminal or with `--json`, whose
   `passed` says every check did; `--text` for the lines). `$CR status` is the pipeline,
   with the problems and notices those checks find.

5. **Watch a session** with `claude agents` and `claude attach <id>`. A session waiting on
   your answer holds the repo until you give it; on a machine nobody watches,
   [run it headless](#run-it-headless)

### Give the sessions their own identity

Part of setting up the gate (D-19); the gate still runs without one. With a GitHub App, a
session's pull requests, comments, reviews, merges, and commits are made by the App's bot,
`<slug>[bot]`, not by you: you can approve its pull requests, and github-ship-watch's
metrics count its merges as a bot's. The token it uses reaches this one repo only, never
everything your login can.

Whom agents write to GitHub as is chosen once per repo, in `[agents]` of
`.github/shipmill.toml`, and nowhere else (spec 082): the skills read the config for it,
never the prose of an instruction file. It takes one of three values:

| Config | A write through `shipmill gh` |
|---|---|
| `app_id = <id>` (`identity = "app"`, the default) | as the App's bot |
| `identity = "host"` | as your own `gh` login, which on GitHub can't be told from your own writes |
| `identity = "none"` | refused: agents don't write to GitHub here; they draft, and a person posts |

With none of them recorded, a write is refused naming the three choices. When you connect a
repo, `/shipmill:shipmill-setup <owner/repo>` asks "Whom do agents write to GitHub as in this
repo?" once, only while the choice isn't recorded, recommending the App, and writes the
answer in its pull request. Before it writes `app_id` it runs `shipmill app-install
<owner/repo> --app-id <id> --check`, which reads the repo with a token minted for it, and
writes none unless that exits 0. `identity = "none"` refuses every write through `shipmill
gh`, and `--as-host` too: the repo's recorded choice outranks one call's flag. A read still
runs as your `gh` login.

An App installed with access to **All repositories** of an account reaches a new repo there
with no installation step: nothing to click when you connect it. That is also what it
grants: the App can then read and write every repository of the account, private ones
included, with every permission below. Pick **Only select repositories** unless you want
that.

The quick way is one command:

```bash
$CR app-create --dry-run   # print the plan; create nothing
$CR app-create             # create it: one click on GitHub, then pick the repos
```

It finds the accounts your `gh` login administers (it needs the `read:org` scope: `gh auth
refresh -s read:org`) and the repos in them holding `.github/shipmill.toml`, then plans:

| Your gated repos | The App |
|---|---|
| all in your personal account, or none yet | yours, private |
| any in an org | yours, public, so it installs on the org |

It asks who should own it, your personal account first as the default; pick an org you
administer to have the org own it, or pass `--owner`.

A private App can be installed only on the account that owns it; a public one on any
account, but only you hold its key, so nobody else can use it. The App is named
`shipmill-<owner>`, or `shipmill-<login>` when that is taken. `--owner`, `--public`,
`--private`, `--name`, and `--repos` change the plan. The command opens GitHub's create
page with the permissions below filled in and the webhook off; you click **Create GitHub
App**, then pick the repos on the install page it opens. It saves the key to
`~/.config/shipmill/app-<app_id>.pem` with mode `0600`, waits for the installations, and
prints the `app_id = <id>` line for step 4. Then go on at step 4.

For a repo connected later, or in another account:

```bash
$CR app-install                 # the checkout's repo, with [agents] app_id
$CR app-install acme/web beta/x # or name them
```

shipmill never installs the App or adds a repo for you, since which accounts and repos get it
is your choice. For each repo the App doesn't cover yet, it opens the App's **Install App**
page and says per account what to click there: **Install** (then Only select repositories
and the repos) for an account without the App, **Configure** (then add the repos under
Repository access) for one that has it. It then waits until each repo is covered, and exits 1
naming any still missing after 10 minutes.

By hand instead:

1. **Create the App** once, in GitHub's settings (Developer settings, GitHub Apps, New
   GitHub App). Clear Webhook's Active box: it needs no
   webhook. Give it these repository permissions and no others:

   | Permission | Access | Why |
   |---|---|---|
   | Contents | write | push branches, merge |
   | Pull requests | write | open, review, and merge pull requests |
   | Issues | write | comments, labels, closing |
   | Actions | write | rerun a failed release job (github-ship-watch) |
   | Workflows | write | push a change under `.github/workflows/` |
   | Checks | read | CI state |
   | Commit statuses | read | CI state |
   | Discussions | read | product-intake's input |
   | Metadata | read | required by GitHub |
   | Deployments | read | the report's environments, asked for where the installation grants it (D-77) |

   Deployments is optional (D-77): an installation that hasn't accepted it still starts
   sessions, and `shipmill doctor` and the gate warn with what to accept. An App created
   before it was asked for gets it once you add it in the App's permissions and the owner
   accepts it on the App's installation page.

   You are told to (spec 060): when a repo of the installation needs an optional permission
   its installation lacks (Deployments: read, for a config with `[environments]`), the gate
   files one item per installation on a sweep, in one repo of it, the carrier (a product's
   home first, else the first repo by name). The issue is labelled `shipmill-permission` and
   `role:maintainer`, assigned to the maintainer, and gives the two steps with their links;
   once the installation grants the permission, the gate of the repo holding it closes it as
   completed. No second one is filed while one exists in any repo of the installation, open
   or closed, so closing it as not planned declines it for good. To read the installation the
   gate mints a token over all its repos with only metadata, contents, and issues read, which
   it keeps to itself; it writes only in its own repo, with its own token.

2. **Install it** only on the repos the gate works on ("Only select repositories")

3. **Save its private key** where the gate looks for it, readable by you alone. Generate
   one on the App's page, then:

   ```bash
   mkdir -p ~/.config/shipmill
   mv ~/Downloads/<app>.*.private-key.pem ~/.config/shipmill/app-<app_id>.pem
   chmod 600 ~/.config/shipmill/app-<app_id>.pem
   ```

   The gate refuses a key readable by group or others. The key never goes in the repo; a
   key elsewhere goes to `gate --app-key <path>`, and to `launchd --app-key <path>`, which
   puts it in the job's arguments

4. **Set `app_id`** in `[agents]` to the App ID on the App's settings page (not its client
   ID), and merge it

5. **Prove it** with the gate's dry run (step 3 above). When the tick would launch, it
   also checks the key, signs the App's JWT with `openssl`, checks the installation and
   every permission above, and prints `would launch as <slug>[bot]`; anything missing
   exits 2 naming it. It writes nothing. A tick that would launch nothing checks no App

Each launch then runs those checks again, writes a `gh` wrapper and
`git-credential-shipmill` (mode `0700`, holding no token) to
`$(git rev-parse --git-common-dir)/shipmill/bin/`, and starts the session with that folder
first on its `PATH` and `<slug>[bot]` as its git author. Each `gh` or `git push` call mints
or reuses a token through `shipmill app-token`, cached in `shipmill/app-token.json`
(mode `0600`) while it has at least 10 minutes left. A failed check starts no session and
never falls back to your login. With `app_id` set, the gate's own reads go as the App with a
read-only token too (the hold check, the change check, and each tier and sweep of the state),
so they draw on the App's rate limit, not yours; without one, as your `gh` login. That token is
cached apart in `shipmill/app-token-tick.json` (mode `0600`) and never reaches a session; a
tick reuses it while it has at least 30 minutes left, and mints a new one sooner only when
GitHub refuses it, so the pre-check's conditional reads answer 304 when nothing moved. When
it can't be minted, the tick reads as your login, and its line ends `; reads as host: <why>`;
`tick.json` and `shipmill gate --json` record `reads_as` either way (spec 093). The read
commands you run yourself in the checkout read as the App with that same read-only token
too: `shipmill status`, `shipmill gate --dry-run --walk` (the gate's
dry run, spec 141), `shipmill goals report`, and `shipmill product plans`. Each passes the token to
its own reads alone, never to your shell. When the token can't be minted, the command reads as
your `gh` login, prints the same report, and says `reads as host: <why>`: a warning on stderr
(spec 112), or the end of the line the gate's dry run prints (spec 093).
Remove `app_id` and sessions launch as before, as your `gh` login

### Give the sessions a Claude token

Recommended for every gate on launchd (spec 035). Without it, the gate's sessions lean on the
interactive Claude Code login you made by hand, which can expire overnight and leave every
session dead within a second. `claude setup-token` prints a long-lived token for your Claude
subscription instead; save it where the gate looks for it, readable by you alone:

```bash
claude setup-token                      # opens the browser; prints the token
mkdir -p ~/.config/shipmill
install -m 600 /dev/null ~/.config/shipmill/claude-token
$EDITOR ~/.config/shipmill/claude-token # paste the token on one line
```

The gate reads `~/.config/shipmill/claude-token` on each tick; a file elsewhere goes to
`gate --claude-token <path>`, and to `launchd --claude-token <path>`, which puts the path in
the job's arguments. The token never goes in the plist or the repo: only the path does. With
no file at the default path and no `--claude-token`, sessions use the login as before.

The gate refuses, with `CLAUDE_AUTH` and exit 2, starting no session and stopping none, a
file that isn't a regular file, isn't yours, has mode other than `600` or `400`, is empty,
or holds more than one line, whitespace inside the token, a non-ASCII byte, or anything not
starting with `sk-ant-oat` (an API key, `sk-ant-api...`, goes nowhere here); so does a
`--claude-token` path that doesn't exist. It never falls back to the login, and no message
shows the file's bytes.

The token goes only into the environment of the `claude -p` or `claude --bg` process that
starts a session, as `CLAUDE_CODE_OAUTH_TOKEN` with `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1`, so
the session's tools don't see it, and without `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN`,
which would outrank it. Before a launch, `claude auth status --json` runs with it and must
name the token. `shipmill factory` prints a `claude auth` line under the gate's, and `shipmill doctor` warns
when the gate leans on the login, and when the token file is older than 330 days: the token
lasts a year, so run `claude setup-token` again and save it over the old one

### Or bill a headless gate to a Console API key

Max and Ultra plans include a monthly API credit on the Claude Console, which covers
`claude -p` run with a Console API key but not interactive Claude Code (spec 100). A gate in
headless mode can bill its sessions to that credit instead of the subscription's weekly
limit, one gate at a time. Create a key in the Claude Console, then save it with mode `600`
to a path of your choosing; `~/.config/shipmill/anthropic-api-key` is a good one:

```bash
mkdir -p ~/.config/shipmill
install -m 600 /dev/null ~/.config/shipmill/anthropic-api-key
$EDITOR ~/.config/shipmill/anthropic-api-key # paste the key on one line
shipmill launchd <owner/repo> --sandbox --anthropic-api-key ~/.config/shipmill/anthropic-api-key
```

`--sandbox --anthropic-api-key <path>` go together (D-144): only the sandbox keeps the key
file from a session's Bash, whose allowlist (`git`, `gh`, `uv run`) can otherwise read it, so
a gate without the sandbox refuses the key file. Its tick reports `CLAUDE_AUTH` with the fix
`shipmill launchd <owner/repo> --sandbox --anthropic-api-key <path>` and starts no session,
and `launchd` without `--sandbox` exits 2 before it writes the job. `--sandbox` is
experimental (above). The key file has no default, so only the gates you pass it to bill the
credit; it can't go with `--claude-token`. It is for headless gates only: a gate whose
`[agents] mode` is `interactive` refuses it with `CLAUDE_AUTH`. `launchd` checks the file as
the gate would and writes the flag and the path, made absolute with a symlink in it kept, into the job's
arguments: the key
never goes in the plist or the repo, and no message, log, or state file shows it. The file
gets the token file's checks (yours, mode `600` or `400`, one line, no whitespace) and must
start with `sk-ant-api`.

The gate never falls back to the subscription: a refused or rejected key starts no session,
and a key whose credit ran out pauses the gate, which tries again later. Whether use past
the month's credit is charged is up to the Console's own billing settings, not shipmill.
`shipmill factory` prints `claude auth` in the gate's block as `API key file <path>`, or the
refusal with its fix, and `shipmill status` names a refused key with its
fix. `shipmill doctor` passes it as `API key file <path> (--anthropic-api-key)`, or
fails with the refusal and its fix.

The App's identity covers the sessions you start yourself too, not only the gate's. The
shipmill skills run every `gh` call that writes (an issue, a comment, a label, a pull
request, a review, a merge, a release) as `shipmill gh` in every repo, whatever the config
sets, in every session, and stop rather than retry with plain `gh` when it fails. Before its
first write in every repo a skill runs `shipmill app-token --check`, which with `app_id` says
whether the App is available here: its
key at `~/.config/shipmill/app-<app_id>.pem`, or `SHIPMILL_APP_KEY` set, as the gate sets it
on every session it starts (spec 033). Where it isn't, the skill writes nothing and hands you
the text instead ([Contributors](#contributors)). Keep the key at its default path, or set
`SHIPMILL_APP_KEY` to its path in your shell, so your own sessions write as the App too;
`doctor`'s `app-writes:` line says which case your host is in. You can use it by hand the
same way:

```bash
shipmill gh issue comment 250 --body-file tmp/comment.md
shipmill gh issue create -R owner/repo --title "..." --body-file tmp/issue.md
```

Everything after `gh` goes to `gh` unchanged. With `app_id` set in the checkout's
`.github/shipmill.toml`, it mints or reuses a token limited to the `-R` repo, else to
`origin`'s, runs `gh` with it, and exits with `gh`'s code. The key is a leading `--app-key`,
else `SHIPMILL_APP_KEY`, else the default path; a missing key (with a second line saying
the App isn't available here), a key others can read, an App not installed on the repo, or
a missing permission exits 2 naming the fix, and `gh` never runs. What it does when GitHub
fails or limits a call, and what it doesn't do yet, is on the
[retry policy](retry-policy.md) page (D-174).

As the App, `shipmill gh` also refuses, with exit 2 before `gh` runs, a few writes the
agents' protocols forbid: a `pr merge` of a pull request with a `never` zone or still
labelled `needs-decision`, or one `pr_gate.py` doesn't read READY (specs 030 and 055); an `issue close` of an
issue with an open sub-issue labelled `role:<name>` or `human`, a person's step, or whose
sub-issues can't be read (#1313); and an `issue edit` or
`pr edit` that adds `needs-decision` (alone or in a comma list) to an item carrying no
needs-decision question by the App or an OWNER, MEMBER, or COLLABORATOR, or whose newest
question a person's reply, a relay (counted or not), or a withdrawn marker already follows
(#1331), or removes it
before a person's reply, a relay its marker counts (D-93), or a
withdrawn comment (`Question withdrawn.` over `<!-- shipmill:withdrawn -->`) follows the newest question (#1312). Each names what is
missing and what would satisfy it; github-issue-triage's `references/needs-decision.md` has
the protocol.

In every mode, `shipmill gh` opens no pull request: `pr create`, and the `gh api` calls that do the
same, exit 2 with `PULL_REQUEST_BY_OPERATION` before any token or read (S-156-8). Open one with
`shipmill pr open`, which checks its plan and writes its origin lines, a spec's with
`shipmill spec open`, and a revert with `shipmill revert open`.

With no `app_id` (no `.github/shipmill.toml`, no `[agents]` section, or one without
`app_id`, or a folder outside any checkout), `shipmill gh` runs a read (`pr view`,
`issue list`, `api` with `GET`, and the rest spec 037 lists) as your login, untouched, and
refuses a write: exit 2 with lines naming the repo, the missing `[agents] app_id`, the
three choices (the App, `identity = "host"`, `identity = "none"`), the setup that records
one, and the one call that allows it, and `gh` never runs (specs 037 and 082). A command the list doesn't
name counts as a write. To let writes go as your login:

- for the repo: set `identity = "host"` in `[agents]`, so every write through `shipmill gh`
  runs as your `gh` login, as the repo chose; it can't go with `app_id`, and setting both
  exits 2
- for one call: `shipmill gh --as-host <the same arguments>`, before `gh`'s first argument;
  it exits 2 where `app_id` is set, where `identity = "none"`, or with `--app-key`. The skills pass it only for a write
  a person approved in the chat, never on their own and never in a headless session.
  `shipmill link` and `shipmill unlink` take `--as-host` too, by the same rules

`shipmill app-token`
works outside a checkout too: there it caches the token in
`$XDG_CACHE_HOME/shipmill/<owner>/<repo>/app-token.json` (`~/.cache` when
`XDG_CACHE_HOME` is unset), mode `0600`. With `--permission <name>=<read|write>`,
repeatable, it asks GitHub for those permissions alone instead of a session's whole table,
each one the table has at no more than its access there (metadata read comes with every
token), and caches that token apart, in `app-token-<permissions>.json` beside
`app-token.json`; a malformed, unknown, or broader one exits 2 before any request, and the
flag goes with `--git-credential` but never `--check` or `--product` (D-90).
`move-major-tag.yml` mints its marketplace push's token with `--permission contents=write`.
`shipmill status` and `doctor` warn
`AGENT_AS_PERSON` when agent text went out under a person's login in the last 7 days,
naming each record's author (`<url> (by @login)`); a record whose only agent sign is the
`Generated with [Claude Code]` line counts only when your own `gh` login wrote it, so a
collaborator's own Claude Code pull request isn't flagged

### Run it headless

Optional, for a machine nobody watches. By default a session that asks you something
posts the question on GitHub as the protocol below, then waits for your answer in the
session (D-21); the gate starts nothing else for the repo until you answer or
`max_wait_minutes` stops it, and the item then waits on GitHub. With `mode = "headless"` in `[agents]`, merged like the rest
of the section, each launch runs `claude -p` instead: no permission prompts, no
AskUserQuestion, and a fixed list of tools. It can't wait on you, so `max_wait_minutes`
does nothing there (`doctor` warns while a headless config sets it), it ends, and a
decision for you becomes a comment on the issue or pull request plus the `needs-decision`
label ([the protocol](../skills/github-issue-triage/references/needs-decision.md)). The
comment opens with the needs-decision pair that `shipmill decision ask` writes, `Asks @<login> to decide ...` over `<!-- shipmill:needs-decision to=<login> ... -->`, it mentions your `gh` login,
and it gives the options with a recommendation. The item then waits on GitHub, out of the
gate's work, while the rest of the repo keeps moving. Reply on the item (as an owner,
member, or collaborator) and a later tick takes it up again; the session removes the label.
A headless session isn't listed in `claude agents`: follow it with `tail -f` on its log in
`$(git rev-parse --git-common-dir)/shipmill/sessions/`, and `claude --resume <uuid>`
reopens it after it ends. The gate starts it with `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`
in its environment, so Claude Code waits for its background subagents however long they
run instead of stopping them 10 minutes after its last turn (#246); set the variable in
the gate's own environment to choose another ceiling.

A headless session reads the repo's settings alone (`--setting-sources project,local`, spec
139): the project's `.claude/settings.json` and the checkout's `.claude/settings.local.json`.
From your user settings, `~/.claude/settings.json`, the gate carries only your `hooks` and
`permissions.deny` rules, unchanged, your `model`, and the `shipmill@shipmill` entry of
`enabledPlugins`, in its `--settings`; your `env` goes into the session's process environment,
never an argument `ps` shows (D-176), and the gate's own keys win. The rest of your user settings doesn't
reach the session: your allow and ask rules, other plugins, and interface keys. Nor do your
own `CLAUDE.md`, skills, agents, commands, or auto-memory, so no thread spends its context
on them. A file that can't be read, or a malformed carried key in it, stops the launch with exit 2
naming it.

1. **Create the label.** The setup checklist wants `needs-decision` whenever the config
   has an `[agents]` section, in either mode; `$CR state setup <owner/repo> --fix` creates it

2. **Know the allowlist.** A headless session may use `HEADLESS_TOOLS`, defined in
   `src/shipmill/domain/gate/session_launch.py`:

   ```
   Read Edit Write Glob Grep Skill Agent SendMessage ListAgents TodoWrite
   Read(~/.claude/plugins/cache/shipmill/**)
   Bash(gh *) Bash(git *) Bash(uv *) Bash(uvx *)
   ```

   The `Read(...)` rule lets a session read the installed shipmill plugin's skills and
   scripts, with the Read tool or a shell read such as `sed -n` or `grep`, and never write
   them (#2221). A launch in the gate's checkout where setup puts it adds one more read-only
   rule for that checkout alone, `Read(~/.local/share/shipmill/gates/<owner>/<repo>/**)`, so a
   session in its own worktree (`max_sessions` above 1) can run `git -C` on the checkout
   around it; it never names another gate's checkout.

   Beside it, `HEADLESS_DENIED` is always denied, with `--sandbox` too (D-162): the tools an
   unattended session must never call, even when your user settings allow them:

   ```
   AskUserQuestion CronCreate CronDelete ScheduleWakeup RemoteTrigger PushNotification Workflow
   ```

   Any other call is denied without a prompt, and the session posts a `needs-decision`
   comment naming the tool and the command it tried. It is not a sandbox: `git`, `gh`, and
   `uv run` can run code. To widen it, say for a repo whose checks run `npm test`, pass the
   extra tools to the gate (the `=` matters; `--claude-arg --allowedTools` is an argument
   error), and install the job again so it gets them too:

   ```bash
   $CR --repo ~/.local/share/shipmill/gates/<owner>/<repo> gate <owner/repo> --dry-run --claude-arg=--allowedTools --claude-arg "Bash(npm *)"
   $CR --repo ~/.local/share/shipmill/gates/<owner>/<repo> launchd <owner/repo> --claude-arg=--allowedTools --claude-arg "Bash(npm *)"
   ```

   A headless gate refuses a `--claude-arg` of `--permission-mode`, `--permission-prompts`,
   `--dangerously-skip-permissions`, `--allow-dangerously-skip-permissions`, `--bg`,
   `--background`, or `--session-id` with exit 2: each would bring the prompts back or
   break how the gate tracks the session

3. **Know what it skips.** Headless works only on trusted items (D-16): issues opened by
   an owner, member, or collaborator, or by the App's bot, the config upgrade issues the
   release workflow opens as `github-actions[bot]` (with the `shipmill-upgrade` label and
   its first-line marker, D-267), and pull requests whose branch is in the repo rather than
   a fork. A release or a deploy shipmill proposes reads PROPOSED and is yours to start or to
   decline, never a session's. Every other open item reads UNTRUSTED, starts no session, and waits for an
   interactive one; github-ship-watch lists them

4. **Choose how you hear about a question.**
   - **With `app_id`** (recommended): the comment comes from `<slug>[bot]`, so its mention
     notifies you on GitHub like any other
   - **Without it:** the comment is your own, and GitHub doesn't notify you of your own
     mention. The checklist reads `AGENTS_NO_APP` (an action, D-19), and each launch
     prints `no app_id: needs-decision comments post as <login>, so GitHub won't notify
     you`

   The gate sends no desktop notification either way (D-161); `[agents] notify` and
   `remind_hours` are removed keys, and commands stop on a config that sets
   them: delete them, or run `$CR upgrade --apply drop-agents-notify` and
   `drop-agents-remind-hours`. A tick that reads the state records the waiting items in
   `shipmill/needs-decision.json`, and `gate --json` reports `mode` and a `decisions` list
   (`item`, `since`, `waited_hours`). `mode` is null on a HELD,
   WAITING, or RUNNING tick, which reads no config. `loaded` is the install a launch's
   session would load (spec 031: `project`, `scope`, `folder`, `version`, `latest`, `lags`,
   `shadowing` (spec 039), `unloaded`, `cli`, `requires`, and `error`), null on a tick that
   reached no launch, and `switched` the tick's re-exec on the plugin's version (`from`,
   `to`, and `error`, D-164), null when none was due. Releases before D-164 gave `pypi`,
   PyPI's answer for that version, in its place; releases up to 0.59.1 also gave `plugin`,
   the daily update of `plugin_update = true`, which is gone

### Keep private names and secrets off GitHub

When the agents work in your public repos and your private ones from the same machine, list
your private names, and the files that hold your secrets, in
`~/.config/shipmill/private.toml`, outside every repo. shipmill then refuses an agent's
write or push that would send one of them, before it leaves the machine (spec 081, D-94).
[leaks.md](leaks.md) describes the file, the detectors, and the refusals, and
`shipmill doctor`'s `leaks` block shows what is checked.

## Contributors

For you, the maintainer: what shipmill does when someone other than you works in a repo
connected to it (spec 033, D-54). Three kinds of contributor meet the repo:

1. **With Claude Code and the shipmill plugin**, installed on their own host, or offered by
   the repo's `.claude/settings.json` when you set `[agents] plugin = "repo"`
2. **By hand, without Claude.** shipmill changes nothing for them
3. **With Claude Code but without shipmill.** With the default, `plugin = "host"`, nothing
   in the repo offers them the plugin; with `"repo"`, accepting the offer makes them the
   first kind

shipmill writes to GitHub only as the App, a separate identity, never as the person at the
keyboard. The App's key is yours: where it isn't available, such as a contributor's host,
shipmill's skills stop before their first write to GitHub, say the App isn't available
here, and hand the person the text to post (each comment, label, and pull request's title
and body, with its target), and never fetch the key or write as them.

The delivery hooks' `app-writes` rule applies only where the App's key is, or in gate
sessions, which carry `SHIPMILL_APP_KEY`. So what a contributor posts themselves, by hand
or with their own Claude outside shipmill's skills, goes out as them, as it would without
the plugin; the other rules (default-branch push, rebase merge, force push, private paths)
hold for them as for you. Only your host decides: nothing a contributor's pull request adds
turns the rule off in your sessions.

A fork pull request, or an issue from someone outside the repo, waits for an interactive
session and is never landed automatically (D-16). Telling contributors so is your choice:
shipmill writes nothing to the repo's `CONTRIBUTING.md`, `README.md`, or other docs, and
prints no text for them.

Keep the App's key at `~/.config/shipmill/app-<app_id>.pem`, or set `SHIPMILL_APP_KEY` to its
path in your shell: a key elsewhere, without the variable, leaves your own sessions without
the App, so the skills draft there and a `gh` write you run yourself goes out as you.

## Pause or remove it

| To | Do |
|---|---|
| Pause releases and the gate | open an issue labelled `shipmill-hold`; a hotfix started by hand still runs (D-8, D-15) |
| Stop releases | set `mode = "off"` in `.github/shipmill.toml` |
| Stop the gate | `$CR --repo ~/.local/share/shipmill/gates/<owner>/<repo> launchd <owner/repo> --remove` |
| Remove the skills | `/plugin uninstall shipmill@shipmill` |
| Remove the CLI | `uv tool uninstall shipmill` |

Everything shipmill knows lives in the repo and on GitHub, so removing it leaves your
tags, releases, issues, and CHANGELOG as they are.

## Clean up old builds

Each uvx run can leave a build of shipmill in uv's cache, and each plugin update leaves the
previous version on disk:

- **uv's cache:** `uv cache prune` removes dangling entries and the environments uvx
  cached; `uv cache dir` says where the cache is. A `uv tool install` lives outside the
  cache, so pruning leaves the installed CLI alone
- **The plugin's old versions:** Claude Code keeps each version of the plugin in
  `~/.claude/plugins/cache/shipmill/shipmill/<version>/`. It has no command to prune them:
  when a plugin updates or is uninstalled, it marks the previous version with an
  `.orphaned_at` file and deletes it 14 days later. A version folder that holds
  `.orphaned_at` is safe to delete by hand once no running session started before the
  update; leave the version `~/.claude/plugins/installed_plugins.json` records
