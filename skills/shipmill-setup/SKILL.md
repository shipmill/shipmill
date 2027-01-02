---
name: shipmill-setup
description: Set up shipmill in a repository so releases are cut by policy on lanes (dev, rc, stable, hotfix) from its hand-written CHANGELOG. Use when the user asks to add a release bot, automate releases, set up release lanes, scheduled or nightly releases, release candidates, or hotfix releases, or to move a repo onto release lanes. Also connects the agent side, so the repo triages, fixes, and lands on its own: where the plugin loads (per person, or in the repo's settings), the labels the skills read, the config's [agents] section, and where the agents run, including `shipmill gate` on launchd. Use too when the user asks to "connect a repo to shipmill" or to make it "ship by itself", or to connect several repos as one product (a home repo and its components). Covers prerequisites, choosing lanes with the user, writing the policy, wiring CI and publishing, a dry run, and migration from hand-made or scripted releases.
---

# Set up shipmill

shipmill cuts releases from a hand-written CHANGELOG on lanes the project's policy
defines. Read [How a release works](https://github.com/shipmill/shipmill/blob/main/docs/release-lanes.md#how-a-release-works) once before starting:
pre-releases are tagged off main, stable releases ship every batch of merges whose CI
passed, and a breaking change waits for the maintainer's hand start.

Run the tool with:

```bash
CR="uvx shipmill==0.474.1"
```

the release this plugin pins, from PyPI (spec 031), in every session, a headless gate's
included, whose allowlist has `Bash(uvx *)`: the commands below are the ones this release
runs. uv keeps the release in its cache ([install.md](https://github.com/shipmill/shipmill/blob/main/docs/install.md#clean-up-old-builds)
says how to clean up old ones). For the user's own shell, recommend the same form, `uvx
shipmill==<plugin version> <command>`, with no global install (the README's "Running the CLI"
also has a wrapper for the terminal); `uv tool install shipmill` (upgraded with `uv tool
upgrade shipmill`), which puts a bare `shipmill` on PATH, is for use without the plugin. In a
session the plugin's delivery hook refuses a bare `shipmill` in every repo (D-160).

Work on a branch and finish with a pull request. Never set `mode = "release"` in the
first change: the bot starts in `dry-run`.

## 1. Inspect the repository

Collect these facts before asking the user anything; each one has a fixed answer in the
repo:

| Fact | Where to look | What the bot needs |
|---|---|---|
| Visibility | `gh repo view --json visibility` | `PRIVATE` or `INTERNAL`: GitHub bills its Actions minutes, so step 3 starts with [the cost](#on-a-private-repository) |
| Default branch | `git symbolic-ref refs/remotes/origin/HEAD` | the policy's `branch` |
| CHANGELOG style | `CHANGELOG.md` headings | `## [Unreleased]` with `## [X.Y.Z] - YYYY-MM-DD` and compare links (keep-a-changelog), or `## Unreleased` with `## X.Y.Z — YYYY-MM-DD` (dash) |
| Entry shape | the Unreleased section | keep-a-changelog: `- ` bullets under `### Category` headings, continuation lines indented; dash: one `### Title` block per entry |
| Version source | `pyproject.toml` `[project] version` | `version_files = "pyproject"`; a dynamic version or a non-Python project uses `"none"` plus `version_lines` |
| Other version strings | `git grep -n "<current version>"` | one `[[version_lines]]` entry each, a pattern matching exactly once |
| Stable tags | `git tag -l 'v*'` | at least one `vX.Y.Z`; the bot counts from the newest |
| CI workflow | `.github/workflows/*.yml` with the test jobs | must run on `workflow_call` with a `ref` input and check out `${{ inputs.ref }}` |
| Publish workflow | the one that uploads to PyPI, npm, or similar | must run on `workflow_dispatch` with a `tag` input and build `refs/tags/<tag>` |
| Existing release automation | release scripts, a release bot, tag-triggered workflows | replaced or disabled in the same pull request, so two tools never tag |
| Branch protection | `gh api repos/{owner}/{repo}/rules/branches/<branch>`, `.../branches/<branch>/protection`; once the release workflow exists, `shipmill doctor`'s `landing` row, which reads those, each ruleset's bypass list, and `release/<series>` with a hotfix lane | the landing identity must be able to push main and `release/*`, and `github-actions[bot]` the `v*` tags; on an organization repository GitHub can't exempt `github-actions[bot]` from a rule, so a rule on main requiring a pull request or a status check (the release commit's CI reports as `ci / checks`, not `checks`) blocks landing. When the default branch has such rules, or the user wants them, offer the opt-in to land as the App, to a repository of any owner ([Protected default branch](https://github.com/shipmill/shipmill/blob/main/docs/release-lanes.md#protected-default-branch)): `[agents] app_id`, or `[release] app_id` for [an App that only releases](https://github.com/shipmill/shipmill/blob/main/docs/release-lanes.md#a-release-app-of-its-own), the `shipmill-land` environment limited to the default branch with its `SHIPMILL_LAND_KEY` secret, `shipmill init --caller --land-as-app --force` (for an owner other than `shipmill` it also writes the local land job, `.github/workflows/shipmill-land.yml`, which the same command refreshes when doctor's `landing` row asks), and the ruleset `shipmill ruleset` prints, which the user creates with admin rights; without it, protect main only against force pushes and deletion |
| Python package basics | `pyproject.toml`, `src/`, the repo root | see [Python packages](#python-packages); a release ships whatever the build picks up |

## 2. Fix the prerequisites

Make each change the inspection showed missing, in the same branch:

- **No CHANGELOG**: create one in keep-a-changelog style with an empty `## [Unreleased]`
  and an `[Unreleased]: https://github.com/<owner>/<repo>/compare/v<latest>...HEAD` link
- **Entries the parser rejects**: `doctor` names the line; rewrite it into the entry shape,
  never loosen the policy around it
- **No stable tag**: ask the user which commit and version to tag; don't invent one
- **CI not callable**: add to its `on:`

  ```yaml
  workflow_call:
    inputs:
      ref:
        type: string
        required: true
  ```

  and pass `ref: ${{ inputs.ref }}` to its `actions/checkout` steps (empty outside a
  call, so pushes and pull requests keep checking out their own commit)
- **Publish workflow**: give it a `workflow_dispatch` `tag` input and build that tag. Remove
  any check that the tagged commit is on main: rc and promoted stable tags are off main
- **Tag-triggered publish** (`on: push: tags`): keep it only if it does not also run for
  the bot's tags; a workflow-token push starts no workflow, so the bot always dispatches
- **Python package**: make the fixes in [Python packages](#python-packages)

### Python packages

The bot publishes what `uv build` makes from the tag, so check the package once here.
`doctor` fails a `[tool.uv.sources]` entry with a `path` or `editable`: CI and users don't
have that checkout. Fix the rest by hand:

- `[project]` has a one-line `description`, `license`, `authors`, `requires-python`, and
  `[project.urls]` with `Repository` and `Issues` from `git remote get-url origin`. Take
  the author and license from the user's memory or earlier packages; never write a
  placeholder
- `LICENSE` and `README.md` exist; a typed package ships `src/<pkg>/py.typed`. A missing
  `README.md` is the user's to write (D-42): report it, never draft one
- `.gitignore` covers `.env`, `__pycache__`, `*.pyc`, and `.DS_Store`, and `git ls-files`
  lists none of them
- The sdist leaves out tooling: with hatchling, an explicit
  `[tool.hatch.build.targets.sdist]` `include` (`/src`, `/tests`, `/CHANGELOG.md`) or an
  `exclude` covering `/.github`, `/.agents`, `/.claude`, and `/uv.lock`
- The publish workflow builds the tag, checks the artifacts, and smoke-tests them before
  uploading. Add these steps after its checkout of the tag:

  ```yaml
  - run: uv build --out-dir dist
  - name: Check the sdist leaves out tooling
    run: |
      if tar -tzf dist/*.tar.gz | grep -E '^[^/]+/(\.github|\.agents?|\.claude|uv\.lock)(/|$)'; then
        exit 1
      fi
  - name: Smoke-test the wheel and the sdist
    run: |
      for dist in dist/*.whl dist/*.tar.gz; do
        uv run --isolated --no-project --with "$dist" python -c "import <pkg>"
      done
  ```

  A CLI checks its entry point too (`--with "$dist" <cli> --version`); a
  `tests/smoke_test.py` that calls one public function replaces the `import` line

## 3. Choose the lanes with the user

### On a private repository

Skip this for a public repo, which GitHub doesn't bill. On a private one, before proposing
lanes, tell the user what the default costs in billed Actions minutes on GitHub-hosted
runners ([Cost on private repositories](https://github.com/shipmill/shipmill/blob/main/docs/release-lanes.md#cost-on-private-repositories)),
and offer these setups, each with its rough figure. List them cheapest first, starting
from the cheapest that still gives what the user asked for:

| Setup | What to change | Rough cost |
|---|---|---|
| By hand only | remove `push` and `schedule` from `release.yml`'s `on:`, keep `workflow_dispatch` | nothing while idle; a few minutes per release |
| A fixed schedule, no quiet wait | lanes with `schedule` only, no `milestone`; `init --caller --force` in step 4 writes one cron per window time instead of the hourly tick | about 2 job-minutes per push and per tick; a lane held at its window releases on the next push or window tick |
| Release on every push | `quiet_minutes = 0`, the hourly cron | about 2 to 3 minutes per push, plus about 1,400 a month for the cron; a burst of merges cuts several releases |
| The default | `quiet_minutes = 30`, the hourly cron | about 30 minutes per push, plus about 1,400 a month |

`mode = "off"` sleeps no minutes, but releases nothing. Carry the user's choice into the
decisions below, and make any `release.yml` edit in step 4, after `init` writes the file.

**The runner.** On a private repo, ask with the decisions below where shipmill's release
jobs run: GitHub-hosted (the default, billed as above) or a self-hosted runner, named by
its labels (`self-hosted`, or a JSON list such as `["self-hosted", "linux"]`), which GitHub
doesn't bill. The runner needs `bash`, `git`, `curl`, and GitHub's CLI `gh` (a
self-hosted runner may lack it: install it, https://cli.github.com), and network access to
`github.com`, `api.github.com`, `pypi.org`, and `files.pythonhosted.org`; `uv` comes from
the workflows' `astral-sh/setup-uv` step
([Self-hosted runners](https://github.com/shipmill/shipmill/blob/main/docs/release-lanes.md#self-hosted-runners)).
When the user picks a self-hosted runner and a lane uses `quiet_minutes`, ask whether that
runner also runs deploys. If it does, warn: a runner takes one job at a time, so the settle
wait holds it for up to `quiet_minutes` after each push, and a deploy started meanwhile
queues behind it. Offer the two fixes: give shipmill a runner of its own (another label or
another instance), or drop `quiet_minutes` for a `schedule`. Carry the labels into step 4's
`--runs-on`.

### The decisions

These are the user's decisions. Ask them together, with the defaults below as the
recommendation:

| Decision | Default | Notes |
|---|---|---|
| Lanes | `stable`, `hotfix` | add `rc` (and `dev`) only for people who try pre-releases |
| rc cadence | by hand, or `schedule = ["Mon-Fri 07:00 <their zone>"]` | the zone is an IANA name |
| Stable | `quiet_minutes = 30`, no `promote_from`, no soak | releases main's head after every batch of merges; a breaking change waits for the maintainer's hand start. `promote_from = "rc"` only when every stable release must be a pre-release people installed; it promotes the newest rc at any age |
| Milestones | `milestone = true` and `close_milestone = true` on stable | due once the milestone titled with the version has no open issues. `close_milestone` is the key a lane sets so its release closes that milestone (spec 068); the release reads it only once #1335 lands, and until then `shipmill milestones` reports MILESTONE_RELEASED with the close. `shipmill milestones` also reports MILESTONE_MISSING when no milestone is open for the next version, with the fix that creates it: run it once the user names the first milestone |
| Bump rule | `from = "headings"` for keep-a-changelog | `from = "paths"` when headings are topics, such as a spec |
| Where releases go | `github_release = true`; `dispatch = ["publish.yml"]` | per lane; pre-releases are marked pre-release |
| Holds | `release-blocker` holding `rc` and `stable` | create the label; add `freeze` ranges for holidays |
| Changelog fragments | on: `[changelog] fragments = "changelog.d"` | each PR adds its entry as a file `changelog.d/<issue>-<slug>.md` instead of editing `CHANGELOG.md`, so PRs stop conflicting on it; a stable release writes them into its section and deletes them. Off (`init --no-fragments`): each PR edits Unreleased |

This is what `shipmill init` writes. A policy whose `[lanes.stable]` sets the removed
`min_soak_days`, which shipmill refuses, migrates with `shipmill upgrade --apply stable-every-batch`.

### Environments

Ask whether releases deploy somewhere (a staging or production service), and skip this
for a library that only publishes. For each environment the user names, add a table to the
policy with exactly one of `lane` (deploy every release of that lane when it lands) or
`from` (promoted from another environment once it baked there), plus the
`workflow` that deploys and an optional `health` URL:

```toml
[environments.staging]
lane = "rc"
workflow = "deploy.yml"
health = "https://staging.example.com/health"
```

The deploy workflow is the repo's own. `land` starts it with `tag` and `environment`
inputs; it deploys that tag, and its job sets `environment:` so GitHub records a
deployment, the record of what runs where:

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

Turn an existing deploy workflow into this shape rather than writing a second one, and
remove its own trigger on tags or pushes, so one release deploys once. shipmill starts it on
the tag, so the deployment GitHub records names the tag as its ref. Keep the `ref` job: GitHub
records the run's ref, not the checked-out tag, so a run started by hand without `--ref <tag>`
would record a branch, and the job fails it first with the command to run instead (`doctor`
warns when a deploy workflow lacks it). The `operate` job matters once an environment has
`health` or `from` (and `init --operate` has written `operate.yml`): it starts operate as
soon as the deploy succeeds, so a bad deploy gets its first health check right away instead
of at the next 10-minute run. Keep it a separate job that needs the deploy job, so a failure
to start operate doesn't mark the deployment failed; drop it for an environment without
either.

If the environment already exists on GitHub with deployment protection, it must also allow
the release tags, since `land` starts the workflow on the tag (enabling GitHub Pages creates
`github-pages` allowing only `main`). Add a tag rule `v*` under Settings → Environments →
`<environment>` → Deployment branches and tags, or run
`gh api -X POST repos/<owner>/<repo>/environments/<environment>/deployment-branch-policies -f name='v*' -f type=tag`.

When an environment has `health` or `from`, also run `$CR init --operate` in step 4, with step 3's `--runs-on` for a self-hosted runner. It
writes `.github/workflows/operate.yml` and adds `rollback` and each `deploy.<env>` the
policy's `[autonomy]` doesn't set, at their default, `act`. operate.yml runs `shipmill operate` every 10 minutes:
it checks each `health` URL (2xx within 10 s; a JSON body's `version` must name the
deployed release), records the result as deployment statuses, and promotes a `from`
environment once its source stayed healthy for `bake_minutes`. An environment failing
`[operate] rollback_after` checks in a row (default 3) is rolled back to its last good tag
and gets an `incident` issue, which holds the rc and stable lanes until closed. Ask whether
production should deploy by itself after the bake (the default) or wait for approval
(`deploy.production = "propose"` in `[autonomy]`, approved with `gh workflow run
operate.yml -f approve=production -f dry-run=false`), and the same for rollbacks
(`rollback = "propose"`, approved with `-f approve-rollback=production`). Under `propose`,
with `[agents] app_id` set, offer to add the App's private key as the repository secret
`SHIPMILL_OPERATE_KEY` and pass it on the job that calls operate.yml (`secrets:
SHIPMILL_OPERATE_KEY: ${{ secrets.SHIPMILL_OPERATE_KEY }}`): the proposal is then opened as
the App, so the maintainer queue shows it, and every deploy and rollback operate starts is
dispatched as the App (it needs Issues: write and Actions: write on the repository), so a
production guard can admit `<app-slug>[bot]` and no other workflow; without it, the
workflow token does both as `github-actions[bot]`, which the queue leaves out. Point the user at
`.github/workflows/operate.yml` as an extra scheduled workflow, and skip it for a
library with no environments.

### Land window

Ask whether a merge to the default branch deploys and some changes should land only while
someone can watch; skip this when not. For hours that hold merges of labelled classes, write
`[land.window]` into the policy (spec 056), never a line in `[agents] prompt`, which a
session can misread: `timezone` and `labels` (the held classes, such as `rollout:high`), and
as needed `open` and `closed` entries (`Mon-Thu 10:00-18:00`, `08:00-08:30` for a daily
restart), `queued_label` (default `land-queued`), `spacing_minutes`, and `bypass_labels`
(`revert`, `incident`); the keys are in
[release-lanes.md](https://github.com/shipmill/shipmill/blob/main/docs/release-lanes.md#land-window).
Outside the window `pr_gate.py` reads a held pull request QUEUED and the merge labels it
`queued_label`; when the window opens the gate lands the queue oldest first. The repo needs
the `queued_label` label: step 6's checklist wants it and `--fix` creates it. In step 5,
`$CR window --json` shows the window and `$CR doctor` fails on a malformed section.

### Downstream tests

For a library, ask whether other repositories depend on it and which of them the maintainer
promises not to break; skip this when none do. For each one, ask for its `owner/name`, the
workflow file in it that tests against the library, and whether it is report-only (private,
so contributors can't read why it failed, or slower than the library's own CI). Then:

1. Write `[downstream]` into the policy: `app_id` (the App below), and one
   `[downstream.<name>]` table per repository with `repo`, `workflow`, and, as needed,
   `ref`, `report_only = true`, and `timeout_minutes`; the keys are in
   [release-lanes.md](https://github.com/shipmill/shipmill/blob/main/docs/release-lanes.md#downstream-tests)
2. Point the maintainer at the interface the downstream's workflow must offer: a
   `workflow_dispatch` with the inputs `library-repo`, `library-ref`, and `shipmill-id`,
   and a `run-name` containing `${{ inputs.shipmill-id }}`. The downstream's workflow is its
   maintainer's; never edit it
3. Have the maintainer install the App on each downstream with Actions: read and write, and
   add its private key to the library as the repository secret `SHIPMILL_DOWNSTREAM_KEY`
   (`gh secret set SHIPMILL_DOWNSTREAM_KEY < <key file>`); the key never passes through you
4. Run `$CR init --downstream` in step 4, which writes only `.github/workflows/downstream.yml`
5. In step 5, read every `downstream` line of `$CR doctor` (with `--app-key <key file>` when
   the key is on this host) before reporting done: a FAIL names its fix, and a WARN that the
   maintainer's login can't read a downstream means the first pull request's check
   `downstream: <name>` shows the result

## 4. Write the files

```bash
$CR init --ci <ci-file>.yml
```

This writes `.github/shipmill.toml` (dry-run) and `.github/workflows/release.yml`, and,
for changelog fragments, `fragments = "changelog.d"` in the policy's `[changelog]` table
and `changelog.d/README.md`, which keeps the folder in git and is never read as a fragment.
When the user turned fragments off, run `$CR init --ci <ci-file>.yml --no-fragments`, which
writes neither. Tell the user that once fragments are on, every PR adds its entry as a new
fragment and leaves `CHANGELOG.md` alone. The repo's own docs are the maintainer's (D-42):
never edit CLAUDE.md, AGENTS.md, or CONTRIBUTING.md, nor draft text for them. Pass on each
`CHANGELOG_RULES` row of `scripts/setup_state.py` as its file and line
(`CONTRIBUTING.md:42 mentions Unreleased`), and leave the change to the user. Edit the
policy to the user's choices from step 3, then add `version_lines` and
`after_stamp` (for uv projects `["uv lock --check"]`; for a project with a docs check that
reads the version, that command too).

`init` wrote `release.yml`'s schedule from its starting policy, so once the policy is
edited, rewrite `release.yml` from it:

```bash
$CR init --caller --force --ci <ci-file>.yml
```

It writes only `release.yml`, with the schedule the edited policy needs (the hourly tick,
one cron per window time, or none). For a self-hosted runner chosen in step 3, add
`--runs-on <label>` or `--runs-on '<JSON list>'`, which puts every job of shipmill's
release workflows on it. `--force` replaces any hand edit, so make the private repo's
remaining `release.yml` edits (removing `push` and `schedule` for by hand only, per
[the setup chosen](#on-a-private-repository)) after it.

## 5. Verify

```bash
$CR doctor
```

Every line must be PASS; a WARN about the version is fine when the project is mid-series
(an rc on main). Then preview each lane locally (needs `gh auth status`):

```bash
$CR plan --lane rc --dry-run
$CR plan --lane stable --dry-run
```

Read the JSON: `version` must be what the user expects next. If it is not, the bump lists
or the tags are wrong; fix those, not the version.

## 6. Hand over

1. Open the pull request with the policy, the workflow, and the prerequisite changes:
   `$CR pr open --title '<title>' --body-file <file> --session ${CLAUDE_SESSION_ID}` (D-189)
2. After it merges: run the Release workflow by hand (lane empty, dry-run on) and read the
   release commit in the run summary
3. Run the checklist, setup_state.py as its CLI command: `$CR state setup <owner/repo>`.
   It reports releases, the `[agents]` section, where the plugin loads, and
   the labels (`postponed`, `blocked`, `shipmill-hold`, the blocker label, and with an
   `[agents]` section, in either mode, `needs-decision`, `role:maintainer` and
   `role:<name>` for each role `[agents.roles]` defines, a role's item (spec 036), `human`,
   the older label for a person's item in a chain (spec 017), `shipmill-upgrade-later`, a config upgrade's "not now",
   `upstream`, a report for another repo, spec 038, `decided`, a notify decision the
   maintainer may veto, spec 030, `opportunity` and `planned`, product intake's
   opportunity and the maintainer's accept of it, spec 068, and `expedite` and `fixed-date`,
   the classes of service the maintainer adds to an accepted opportunity, spec 070, and
   `rule-proposal`, the weekly retro's proposed rule for a recurring finding, spec 077; with
   `[land.window]`, with or without `[agents]`, its
   `queued_label`, spec 056), and
   whether GitHub deletes a pull request's branch when it merges (`BRANCH_DELETE_ON` or
   `BRANCH_DELETE_OFF`, the repo setting `delete_branch_on_merge`). That setting matters
   because github-pr-triage's stacked merges rely on GitHub retargeting a stacked PR when
   the branch under it is deleted, and without it merged branches pile up. `--fix`
   creates the missing labels and turns the setting on, all on GitHub at once, and with
   `[agents] plugin = "repo"` enables the plugin in `.claude/settings.json`, keeping every
   other key (with `host` it removes a committed one, below); commit the settings change in
   a follow-up PR. With
   `[agents] app_id` set it creates the labels as the App, through `shipmill gh` run by
   uvx at the version in the plugin's `plugin.json` (spec 012, spec 031); the setting stays on the host's `gh`, since the App has no
   Administration permission. A `shipmill gh` exit 2 stops `--fix`: report it, and never
   create the labels with plain `gh` instead.

   **Ask where the plugin loads** (spec 033): per person, the default `[agents] plugin =
   "host"` and the one to keep for a repo that takes outside contributions, or for
   everyone who opens the repo, `plugin = "repo"`, which commits it to
   `.claude/settings.json` so every contributor's Claude Code is offered it and its hooks.
   Write `plugin = "repo"` only when the user chooses it. With `host` the Plugin rows read
   the installs on this host: `PLUGIN_OK` names the install that applies to the repo's
   folder (user scope, or local or project scope keyed on its main checkout), and
   `PLUGIN_MISSING` gives the command, `claude plugin marketplace add shipmill/shipmill &&
   claude plugin install shipmill@shipmill --scope user`: run it on the maintainer's host
   after asking, since it changes their host, never with `--fix`. `PLUGIN_COMMITTED` (not
   done) says `.claude/settings.json` still enables the plugin while the key is `host`, as
   in a repo connected before spec 033. shipmill is each person's choice, not the repo's
   (D-59): `--fix` deletes `shipmill@shipmill` from `enabledPlugins`, and the `shipmill`
   entry from `extraKnownMarketplaces` when no other enabled `<name>@shipmill` uses it,
   keeping every other key; it drops an object left empty and deletes the file when no key
   is left; commit that change in the follow-up PR, as above. Only a maintainer who wants it for
   everyone sets `plugin = "repo"` instead. With `host`, `--fix` never creates
   `.claude/settings.json` and changes it only for that removal. A plugin turned off on
   purpose
   (`PLUGIN_DISABLED`) is the user's call; ask before changing it. A host keeps one install,
   at user scope (spec 039): never install at project or local scope. In either mode, in
   place of a `PLUGIN_OK`, a user install behind the latest release reads `PLUGIN_OUTDATED`
   with its one update, run anywhere, `claude plugin marketplace update shipmill && claude
   plugin update shipmill@shipmill --scope user`, and the project- and local-scope installs
   keyed on the repo's checkout, its linked worktrees, or its gate checkouts (`shipmill
   factory` counts every one on the host) read as one `PLUGIN_SHADOWING` row whose fix is
   `uvx shipmill==<version> plugin-clean`, a dry run; the user removes them with `plugin-clean --apply` from their
   own terminal (both not done; `--fix` leaves them). Give the user the fixes. A link or
   copy of a shipmill skill in `~/.claude/skills` or `~/.agents/skills` reads
   `SKILL_SHADOWED`, one row each with its fix (not done; `--fix` leaves it): a prompt's
   bare `/<skill>` loads it in place of the plugin's. Give the user the fix (remove it, or
   call the skill as `/shipmill:<skill>`); never delete anything in their home folder
   yourself. A link into the plugin's cache is the plugin's own and isn't reported

   With an `[agents]` section, `AUTONOMY_IMPLICIT` follows the agents rows when the
   config's `[autonomy]` sets none of `triage`, `fix`, and `land` (spec 040): how far a
   gate session goes was never chosen, so it comes from the defaults or the prompt's
   words. Not done; `--fix` leaves it. Its fix is the Autonomy step, which writes all
   three keys, `land` among them: whether the gate works on open pull requests

   One Product row follows (spec 043). With `[agents] app_id` and no `[product]` table, the
   script lists the owner's unarchived repos with the host's `gh` and reads each one's
   `.github/shipmill.toml` from its default branch; a repo whose config sets the same
   `app_id` is a sibling. `PRODUCT_LISTED` (not done) names a sibling whose `[product]
   repos` lists this repo and the `[product] home = "<sibling>"` line to write;
   `PRODUCT_SIBLINGS` (not done) names the siblings, for the maintainer to say whether the
   repos make up one product, written as `home`, `repos`, or `standalone = true`;
   `PRODUCT_OK` is done: `[product]` is set in any form, there is no `app_id`, or no
   sibling exists. `--fix` leaves the row: each answer is a config change in a pull
   request. A sibling config the script can't read is named in the detail and skipped;
   it is that repo's to fix. The Product step under [The gate](#the-gate) answers both
   rows

   A warning row may follow: `RUNNER_SHARED` when `release.yml` passes a `runs-on` other
   than `ubuntu-latest`, a lane sets `quiet_minutes` above 0, and a workflow an
   environment's `workflow` or a lane's `dispatch` names has a job on the same runner
   labels (the same set, a subset, or a superset). It names the workflow and the fixes from
   step 3; it doesn't change the exit code, and `--fix` leaves it. Tell the user and let
   them choose

   Another warning row, `CHANGELOG_RULES`, follows once `[changelog]` sets `fragments`:
   one per line that mentions Unreleased in the root's CLAUDE.md, AGENTS.md, or
   CONTRIBUTING.md, or in `.github/CONTRIBUTING.md` or `docs/CONTRIBUTING.md`, as file and
   line. It doesn't change the exit code, and `--fix` leaves it: those files are the
   maintainer's (D-42). Pass each one on to the user

   A third warning row, `GATE_IN_TMP`, reads on a Mac when the repo's gate job runs in a
   folder under the main checkout's `tmp/`, where setup put the gate's checkout before
   #1156: a cleanup of `tmp/` deletes it. It doesn't change the exit code, and `--fix`
   leaves it. Offer the move, [Move the gate](#move-the-gate), and make it only once the
   person agrees

   The checklist reads the setup, not the factory. When checking an existing setup, also
   run `$CR status <owner/repo> --json` in the repo's checkout and report its `verdict` with its
   `summary`, each of `machinery`'s `problems` with its `fix`, and each item of `waits_on_you`
   with its `step`; `--text` prints the same answer a person reads, and `--schema` describes
   each field. Call the setup healthy only when the checklist exits 0 and the verdict is
   `IDLE`, `READY` or `WORKING`; `UNKNOWN` names in `unread` what no read here covers, which
   `--fresh` reads. status's exit 1 says something waits to be done and an unexpected failure
   exits 1 too, so read `ok`: false is a refusal or a crash, never a verdict
4. Ask the user to switch `mode = "release"` once the dry run looks right
5. Ask where the agents will run: releasing needs none of them, but triage and landing
   do. Recommend on demand to start, and offer the other two:

   | Option | Runs | Stops when |
   |---|---|---|
   | On demand | in the user's session, when they invoke a skill | the task is done |
   | `/loop 30m /shipmill:github-ship-watch <owner/repo> — watch and triage` | in this session | the session closes |
   | The gate (`shipmill gate` on launchd) | a new background session on this machine, only when the repo needs one, with its memory and repos | the job is removed |
   | A `/schedule` routine | in the cloud, with the user's computer off | the user deletes it |

   Recommend the gate over `/loop` for anything that runs for days: each pass is a fresh
   session, and a quiet tick makes no model call (see [The gate](#the-gate))

   A routine goes no further than `[autonomy]`, whatever its prompt says: it merges only
   under `land = "act"`, which the Autonomy step (in [The gate](#the-gate)) asks. Write the prompt so it clones shipmill rather than relying on the
   plugin, which a cloud routine may not load (docs/flow.md, Keeping it running), and offer
   to create it with `/schedule`

## The gate

`shipmill gate` is code that reads the repo's state and starts a Claude Code background
session (`claude --bg`) only when something needs an agent and no session it started is still
working or waiting on the user. Something needs an agent when github-ship-watch's
`watch_state.py` marks a row `agent: true` (github-ship-watch's SKILL.md lists them), plus
open PRs unless `[autonomy] land` is `observe` (spec 040; `[agents] prs` is a removed key,
which doctor names). docs/design/agent-modes.md has the details.

A tick pre-checks first (spec 103): conditional REST reads (`If-None-Match`) of the
newest updated issue or pull request, the default head, the latest release, each watched
workflow's 10 newest runs, and the repo's 10 newest Actions runs, each kept as a digest in
`precheck.json` in the state directory; a 304, or a 200 with the kept digest, is no move. The
launchd job runs a tick every `--interval` minutes (default 5), and a tick with no session of
the gate working runs the change check below when the pre-check moved or a gate-side change is
due: a pre-check move runs the change check on the same tick, with no window between two change
checks (spec 138, D-179). The sweep is the floor, every `[agents] sweep_hours`
(default 6), save while the last change check found a pull request or an idle hand waiting on
another repo's item, whose close no pre-check read sees: then it also runs 60 minutes after the
last one (D-156). A tick that runs no change check reads nothing else from GitHub: it decides
HELD from the hold `precheck.json` keeps, or QUIET, `no change since <cursor>; pre-check unchanged`.
A tick whose change check failed, or whose walk stopped before it settled (a preflight stop, or a
launch withdrawn), keeps in `precheck.json` the reads it started with, so the next tick reads the
same move and runs the change check again. A launch only
ever follows a change check, which reads the hold first. `tick.json` and `--json`'s `walk`
record `precheck`: the reads that moved, the requests, how many answered 304, and why the change
check ran. `shipmill gate --every` is still accepted, so a job written before spec 138 keeps
running, and is read by nothing; `$CR launchd` writes a job without it (step 7 below).

The change check (spec 046, D-58) is one GraphQL query and one read of each
watched workflow's 10 newest runs (the release workflow and each `[operate]` workflow),
against the cursor of its last walk (`cursor.json` in the state directory). With nothing changed it reads nothing more and prints `QUIET: no change since
<cursor>`, a few seconds. Both QUIET lines end with what is in flight, from that query and the state directory alone (spec 048): the open PRs waiting on CI, waiting to land, and failing CI, the last landed PR, and the last session that ended with a result (`last-result.json`). On a change, or when a handed item's `retry_hours` ran out or the
last session ended dead, it walks the work tiers in order and stops at the first item no
session was handed within `retry_hours` (`handed.json`): 1 production (INCIDENT_OPEN,
OPERATE_FAILED), 2 the release lane, 3 open PRs to land, 4 vetoes and decided items, 5
upgrades and upstream reports, 6 the other issues triage owes, one item per triage state, and 7
direction, plans, accepted opportunities, and handed-over requests (D-69 retired tier 8, notices). It reads a tier only when every tier above it is empty or
handed, and hands the session that one item, with its tier and its fix line, so a stuck
item never holds back the next. The timed sections (BOT_STALLED, UPGRADE_PENDING,
UPSTREAM_DUE, DIRECTION_PENDING, PLANS, SPEC_DUE, FEEDBACK_DUE) come from a sweep every
`[agents] sweep_hours` (default 6, `sweep.json`). The sweep builds no goal report (D-165):
Direction proposals and goals' plan proposals come from github-ship-watch's weekly retro,
which a repo whose direction lists goals schedules. The
decision line says how far the walk went (`read tiers 1-3`), and `--json` adds `walk` and
`item`. `--walk` walks and `--sweep` sweeps whether or not they are due, for a run by hand;
`--dry-run` writes none of these files. `shipmill status --fresh` reads the full report, the
goals whole included; plain `shipmill status` answers from what the gate keeps on this host and
shows the goals, the plans and the stalled chains as the last full read recorded them, with the
time of the oldest fact (D-261, D-263).

A tick hands the items of tiers 3, 4, and 6 (open PRs, vetoes and decided items, and the
issues triage owes) by their issues and pull requests, one by one (spec 061, D-87): each
`#N` an item names is a subject, recorded in `handed.json` as `<kind> #<N>` (`ISSUES
VERIFY_DUE #842`, `PRS_OPEN #12`), and the walk hands an item cut to its subjects not taken,
so one issue joining a triage state hands only that one. A subject whose last session wrote
nothing on it (its `updatedAt` on GitHub, and a pull request's head and checks, unchanged
since the hand) is idle: past `retry_hours` it is handed to no session and waits until it
changes, by a comment, a label, an edit, a close, a push, or its checks finishing.
github-ship-watch lists each one as a GATE_IDLE row, so it never waits unseen. Before
starting a session for HANDOFF_DUE the gate reads tier 6 again and hands only the issues
that still read so. Tiers 1, 2, 5, and 7 keep `retry_hours`.

Before it works an issue or pull request, a session claims it (spec 102): a ref on GitHub,
`refs/shipmill/claims/<N>`, holding its holder and a lease that lapses by itself after
`[agents] claim_minutes` (default 60, 15 to 1440). The gate claims each subject before it
launches and renews the claim on its ticks while the session works, so `claim_minutes` must
outlast the tick interval (`shipmill doctor` warns when it isn't more than the launchd job's
interval, or the `--every` a job written before spec 138 carries); github-issue-resolve and github-issue-triage take theirs with `$CR claim <N>`.
The claims are the repo's, not a gate's: two gates on one repo, or a gate and a session
started by hand, share them, and a subject another holder claims is taken until its claim is
released or lapses. `$CR claim --list` prints the live claims of open items with their holders, under `claims`.

A gate runs up to `[agents] max_sessions` sessions at once (spec 116; default 1, 1 to 8).
It applies in headless mode only (`mode = "headless"`), where the gate tracks each session
by its own process; in interactive mode the gate reads it as 1, and `shipmill doctor` warns
naming the key. At 1 nothing changes. Above 1, a tick under the cap starts one session per
untaken item, each in its own worktree, `.claude/worktrees/gate-<session id>`, so no session
runs in the gate's checkout, and the gate removes each clean one on the tick that records
its session's end. M sessions spend the account's usage together, so a usage limit then
drains up to M times faster.

Parked work wakes by itself (spec 092, D-111), by two `[agents]` keys, each an integer from
0 to 90, one value per repo. `idle_days` (default 3, 0 never): an idle subject whose newest
waits-on marker by the bot names an item wakes when that item changes, read in the change
check; one that names nothing is handed once more after `idle_days`, to act, post its hold
with the marker, or ask one needs-decision question, and is never handed on time again
until it changes. `parked_days` (default 7, 0 never): an issue triaged with nothing pending
and nothing new on it for that long reads PARKED_DUE and goes back to triage, save a goal
plan, an opportunity, and a request handed to product intake. A config without the keys
loads with the defaults; the gate writes nothing on GitHub to wake anything.

The sweep also proposes config upgrades, as the App (spec 047): before its read it runs
`shipmill upgrade --propose` for the config at the default branch's head, at `[autonomy]
upgrade`, so a repo that releases rarely still hears of one; the release workflow's
`upgrade` job writes the same one issue per upgrade. Without `[agents] app_id` it writes
nothing, and `shipmill status` lists the pending upgrades with their `--apply` command. The
decision line names what it did (`upgrades: 1 opened`); a failure fails no tick, is kept in
`sweep.json`, and `shipmill factory`'s `gate` line shows it with its fix, the App's
`issues: write`. `--dry-run` says what it would propose and writes nothing.

Once a tick has its decision, held or not, it also prunes landed worktrees, every
`[agents] prune_hours` (default 6; 0: every tick; the last attempt is the state directory's
`prune.json`): it removes a worktree under `.claude/worktrees/` or `tmp/wt-*` and its local branch
once its commits landed on the default branch, it is clean and over a day old, and no
open PR or live Claude Code session holds it, and prints a `pruned <path> (<branch>)` line
for each, after the decision's lines (`would prune` under `--dry-run`, which judges every
time). A prune that fails prints `prune failed: <first line>` and fails no tick: the
decision and any launch stand, and `shipmill factory`'s `prune` line shows it failing since
when, with its fix, `shipmill worktrees --prune`, which `shipmill status` has as a
notice (spec 045). The worktrees a session leaves behind once it
exits are the gate's prune's to remove (D-12); never the main checkout, the gate's own
checkout, or a worktree elsewhere. `$CR --repo ~/.local/share/shipmill/gates/<owner>/<repo> worktrees` lists every
worktree as REMOVABLE or KEPT with why it is kept (`--json` for a record, `--prune
--dry-run` for what a prune would remove); `shipmill factory` lists a kept one older than 7
days with its fix, for a person to finish or remove.

`$CR factory` checks the gate's host for the repo, one line per check: the gate's launchd job
and log, its live sessions, the GitHub App, the shipmill installs, the local checkout, the
worktrees, and the gate's last prune, each run on its own (spec 044). Off a terminal it is a JSON
object: `passed`, and `checks`, each with its `ok`, `value` and `fixes`; `--text` prints the lines. `shipmill status` is the pipeline: what waits
on whom, from GitHub, with the problems and notices those checks find under `machinery`.

1. **Autonomy.** Ask once how far shipmill goes by itself, with AskUserQuestion (in a gate
   session through the needs-decision protocol), before you report the agent side
   connected (spec 040, D-51). Offer the profiles; each writes every stage key, so no level
   hides in a default:

   | Profile | triage | fix | land | release | deploy (production) | rollback |
   |---|---|---|---|---|---|---|
   | Watch first | propose | observe | observe | propose | propose | propose |
   | Recommended for the first weeks | act | act | propose | act | propose | act |
   | Ship by itself | act | act | act | act | act | act |
   | Custom | asked one stage at a time | | | | | |

   Before you ask, run `$CR merge-checks --land act --text` (spec 080): it reads the status checks
   a merge to the default branch requires and what each one's jobs run, and judges them as
   if land were `act`: whether the green CI `act` merges on proves anything. Show its lines with
   the `land` lines below, in a gate session inside the needs-decision question. When its
   last line is a WARN, put that warning beside every option that sets `land = "act"`: the
   "Ship by itself" profile and Custom's `land = "act"`. The recommendation stays as it is;
   the maintainer decides, and shipmill changes no check, ruleset, or workflow.

   Recommend "Recommended for the first weeks". Under the question, show what each level
   means for each stage:

   - **triage:** `observe` reports the verdicts in the session and the gate log and writes
     nothing to GitHub; `propose` posts each verdict as a comment headed `Proposed verdict`,
     with no label, close, or dispatch, which you apply by hand or by replying `apply`;
     `act` posts the verdict, labels, closes, and dispatches
   - **fix:** `observe` writes no plan and no code; `propose` posts the implementation plan
     on the issue and opens no branch; `act` opens a branch and a pull request per implement
   - **land:** `observe` reviews in the session only, with no push and no comment; `propose`
     reviews, pushes small fixes with regression tests, posts the review, and labels a pull
     request that passes every check `shipmill-ready`, for a person to merge; `act` merges on
     green CI. Under these lines, show the output of `$CR merge-checks --land act --text` (above)
   - **release, deploy, rollback:** `observe` reports only; `propose` opens an issue saying
     what it would do, and a person does it; `act` does it
   - **revert** (spec 079, default `observe`): how far shipmill backs out the merge that
     turned the default branch red. `observe` reports it, and landing waits for a repair
     (D-75); `propose` re-runs the failed run once, finds the merge, opens the revert pull
     request (labelled `revert`, which the checklist then wants), and reopens its issues, for
     a person to merge; `act` does the same, and the revert lands through `pr_gate.py` like
     any pull request. A config without the key reads `observe`

   And the stop switch: one open issue labelled `shipmill-hold` turns every `act` into
   `propose`, for these stages and the release side alike, until it is closed; the gate
   starts nothing while it is open (D-15). Inside a stage at `act`, `[decisions]` still
   decides each decision by its zone.

   Write the answer into `[autonomy]` in the setup's PR, editing the section `shipmill
   init` wrote rather than adding a second one. Write `deploy.<env>` for each environment
   the config declares (the profile's production level for each; Custom asks per
   environment), and leave it out when there are none:

   ```toml
   [autonomy]
   triage = "act"
   fix = "act"
   land = "propose"
   release = "act"
   deploy.production = "propose"
   rollback = "act"
   ```

   Once that PR merges, run `$CR autonomy --text` and show the user its table. The prompt holds
   the task only, never the scope: `/shipmill:github-issue-triage {repo} triage the new
   issues`. Its words can lower a stage ("do not merge") but never raise one, so "merge
   when green" under `land = "propose"` merges nothing. Open PRs count as work unless
   `land` is `observe`. Name every shipmill skill with the plugin's prefix
   (`/shipmill:<skill>`): a skill of the same name in `~/.claude/skills` or
   `~/.agents/skills`, such as a link to a working copy, answers a bare `/<skill>` in place
   of the released plugin (#236). The checklist reads a bare one as `AGENTS_UNPREFIXED`
2. **Config.** Add the section to `.github/shipmill.toml` in a PR, and merge it before the
   job starts:

   ```toml
   [agents]
   prompt = "/shipmill:github-issue-triage {repo} triage the new issues"
   retry_hours = 24   # unchanged findings start a new session after this
   idle_days = 3      # an idle subject naming nothing to wait on is handed once more after this; 0..90, 0: never
   parked_days = 7    # an issue triaged with nothing new goes back to triage after this; 0..90, 0: never
   max_wait_minutes = 15 # interactive only: stop a session that waited this long; 0: never
   app_id = 123456    # replace with the App ID step 3 prints; sessions write as its bot
   mode = "interactive" # step 4's answer: sessions ask you; "headless": they ask on GitHub
   # wip = 3          # at most 3 issues in progress at once (1..100); unset: no limit
   # outcomes = 5     # at most 5 open opportunities at once for the product (1..100, spec 101); set in the home only
   # projects = 2     # at most 2 projects active or in focus at once for the product (1..100, spec 106); set in the home only
   # questions = 10   # no new build work while 10 or more items wait on your answer (1..100, spec 120); unset: no limit
   # author = "app"   # whose account agents' issues, PRs, merges go out as (spec 051); unset: the App's, no trailer
   # merge = "merge"  # land with a merge commit, each commit of a branch kept (spec 072, D-96); unset: "squash"
   ```

   Gate sessions load the installed plugin, which runs the CLI release it pins (spec 031,
   D-44); the gate never changes an install. When the user install is older than the
   latest release, or a project- or local-scope install applies to its checkout, the tick
   reports it with its fix and the session still starts; with no install that applies, a
   headless gate starts none (`PLUGIN_MISSING`). The setup checklist's
   `PLUGIN_OUTDATED` rows name the install a session loads with a `gate:` row when it lags. `[agents] plugin_update` was removed: never write it; in a config
   that has it, delete it: a shipmill command that reads the config stops on it, naming it

   The delivery hooks come with the plugin (spec 026), and need `uv` on PATH. In a repo
   whose config has `[agents]`, they refuse with exit 2 a plain `gh` write while `app_id`
   is set, a push to the default branch, a rebase merge, a force push without a lease
   pinned to a commit, and a copy of a `[hooks] private` path out of the repo. Ask whether
   the repo has paths whose files must never leave it (an `owner/` folder, for example),
   and list them as globs in `[hooks] private` in the same PR; `[hooks] default_branch =
   false` switches off the default-branch rule. Before you report the agent side
   connected, run `$CR doctor` and read its `hooks` block: one line per rule, on or off,
   and a passing self-test

   **Pull-request CI** (#2269, Q-3). Agents land a pull request only on CI that proves it:
   `pr_gate.py` reads one with no checks as PENDING, and the App can't set a commit status,
   so its first merge would be refused (`no checks: none ran on <sha7>`). In a repo with
   `[agents]`, `$CR doctor`'s `ci` line FAILs when no workflow under `.github/workflows/`
   runs on `pull_request`, `pull_request_target`, or `merge_group` (a `workflow_call`-only
   workflow doesn't count). When it fails, name the missing step to the user: a workflow
   that runs the repo's tests, type check, or lint on `pull_request`, on a self-hosted runner
   for a private repository (`runs-on: [self-hosted, ...]`, step 3's runner question), never
   a GitHub-hosted one there. Write it with them in the setup's PR when they agree, running
   the checks the repo already uses; never write text into the repo's own docs for it
   (D-42). The agent side isn't connected until that `ci` line passes: report
   it as the step left, not as done

   Every time you set up the gate, ask two questions together, before writing the
   section: who should own the gate's GitHub App (step 3), and whether anyone watches
   this machine, which picks `mode` (step 4); the Product step's question below joins
   that round, and so does step 3's identity question when the checklist reads
   `IDENTITY_UNCHOSEN`. Write both answers into `[agents]`: `app_id`
   and `mode = "interactive"` or `mode = "headless"`, never left to the default (D-20).
   In interactive mode a session that waits on a question holds the repo, so by default
   the gate stops it after 15 minutes. Ask whether the user answers questions sooner or
   later than that; set `max_wait_minutes` (0..10080) to match, or 0 to never stop one. A
   headless section writes none of `max_wait_minutes`, `notify`, and `remind_hours`: a
   headless session never waits on the user, so `doctor` warns that `max_wait_minutes`
   does nothing there, and `notify` and `remind_hours` are removed keys, as the gate
   sends no desktop notification (D-161); in a config that has them, delete them. `app_id`
   is a placeholder until step 3 replaces it; never merge `123456` itself

   **Authoring (spec 051).** A merge the App makes is authored by its bot, so the
   maintainer's contribution graph loses the changes they decided to land. `[agents]
   author` picks whose account an agent's issue, pull request, and merge commit go out as.
   Every write still goes through the App (D-54): only those three commands change author,
   and comments, labels, reviews, edits, closes, and `shipmill gh api` stay the App's:

   | Mode | Config | Author of the issue, pull request, and merge commit | `Co-authored-by` on the merge commit |
   |---|---|---|---|
   | **Autonomous** | `app_id` with `[agents] author = "app"` | The App | The decider |
   | **Assisted** | `app_id` with `[agents] author = "decider"` | The decider, when they ran `shipmill app-login`; else the App | The App's bot, or the decider when the App wrote it |
   | **Operator** | no `app_id`, `identity = "host"` (spec 037) | The host's `gh` login | Unchanged |

   - The decider is who assigned or approved the work, never an outside author of a
     request: the first trusted person spec 049's records name (an approving review, a
     needs-decision answer, the issue the change closes, the `planned` label on its
     opportunity), never a bot, the App, an untrusted account, or a record carrying the
     agent marker. A merge takes the pull request's decider, `pr open` the deciders of the
     issues its body closes, and `issue create` those of the record its `--decided-in <n>`
     names (shipmill's flag, never passed to gh)
   - Each person opts in by running `shipmill app-login` themselves (`$CR app-login`), on the
     host that runs the gate: GitHub's device flow prints a URL and a code, the person enters
     the code on github.com signed in as themselves, and their token is stored in
     `~/.config/shipmill/user-<app_id>-<login>.json` with mode `0600`. The owner setting
     `author = "decider"` is no one's consent. The App needs "Enable Device Flow" on in its
     settings, and its client secret in `~/.config/shipmill/app-<app_id>-client-secret`
     (mode `0600`, put there by the maintainer) to refresh an expired token. `$CR
     app-logout <login>` deletes the token and revokes it
   - In assisted mode, a write with no decider, or a decider without a stored token, goes as
     the App, after one stderr line saying why. An issue or pull request written as a person
     keeps the agent marker and ends with ``Opened by an agent through shipmill, on
     `@<login>`'s decision.``; a merge written as a person has them as its author, through
     their token, and ends with a `Co-authored-by` trailer for the App's bot. No mode approves a pull
     request on a person's behalf
   - `[agents] credit` is a removed key (spec 051): write `[agents] author = "app"` instead,
     the same as `[agents] credit = "decider"` (spec 049), whose `Co-authored-by` trailer
     names each trusted person a record shows decided the change; the trailer means the
     person decided the change, not that they wrote it. A config without `author` writes
     every merge as GitHub does, with no trailer. `$CR
     doctor` FAILs while `credit` is set, naming the upgrade:
     `$CR upgrade --apply drop-agents-credit` makes the move

   Write `author` only when the user asks for it; `$CR doctor` shows the mode in its
   `author` row, with the logins that ran `app-login` in assisted mode

   **Roles (spec 036).** A step an agent can't do (a DNS record, a new repository, a
   provider key, a sign-off) goes to a role, and the session files it labelled
   `role:<name>` and assigned that role's users at once, without asking who does it. Ask
   the user who receives such steps, and whether some go to someone else; write the answer
   as `[agents.roles]` in the same PR:

   ```toml
   [agents.roles]
   maintainer = ["octocat"]           # the default for every step an agent can't do
   infra = ["octocat", "hubot"]       # DNS, secrets, new repositories
   legal = ["@example-org/legal"]     # a team: mentioned, since a team can't be assigned
   accounting = []                    # nobody yet: falls back to the maintainer
   ```

   - Each key is a role name, `[a-z0-9][a-z0-9-]{0,44}`, and each value an array of
     GitHub logins and teams as `@<org>/<team-slug>`. The table is optional; with none,
     the only role is `maintainer`
   - With `maintainer` unset or `[]`, the maintainer is the host's `gh` login (`gh api
     user`), the person a needs-decision question mentions, never the repo's owner. A role
     set to `[]`, or a `role:<name>` label no role defines, falls back to the maintainer
   - A team is mentioned in the hand-off, never assigned, so `maintainer` must name at
     least one user when it is set
   - Every reader of the config (`$CR doctor`, the gate's tick, `$CR roles`) exits 2
     naming `[agents.roles]` and the key for a table that isn't one, a name outside the
     pattern, a value that isn't an array of strings (an inline table such as
     `{ agent = "..." }` too: agent-filled roles aren't supported yet), a filler that is
     neither a login nor `@org/team`, a login ending `[bot]`, a filler listed twice in one
     role, or a `maintainer` that lists only teams
   - `$CR roles --text` prints each role resolved, `maintainer` first, with `(fallback)` on
     one that resolved to the maintainer; `--json` prints them as one object, and `--flags`
     as the `--role` flags `triage_state.py` takes. The gate, `shipmill status`, and
     `watch_state.py` pass those flags on every state read. Show the user `$CR roles
     --config .github/shipmill.toml --text` before you call the section done: without
     `--config` it reads the config the default branch has, not the one you just wrote
   - Labels: `setup_state.py --fix` creates `role:maintainer` and a `role:<name>` label
     for each role the table defines; a role added later needs `--fix` again. Existing
     `human` items keep their label and read as `role:maintainer`

   **The product's direction (D-34, spec 024).** A repo whose agents implement keeps its
   direction in `docs/product.md`, and the agents work toward it: triage names the goal an
   issue serves, implementers plan against it, and reviewers check the diff against it.
   When you connect `[agents]` and the default branch has no `docs/product.md`, ask the
   maintainer for its content, section by section: the mission (what the product is for),
   its users, the goals it works toward now, its non-goals, and its quality bar (what
   every change must hold). Point them to
   https://github.com/shipmill/shipmill/blob/main/docs/direction.md, which explains the
   file for people. Write their words into the file's fixed structure, each item
   one line with its id from 1 (`- U-1: ...`, `- G-1: ...`, `- N-1: ...`, `- Q-1: ...`),
   run `$CR product check` until it exits 0, and commit the file in the same pull request
   as the `[agents]` section.

   Each goal is one of two kinds (spec 105), and you ask the maintainer which, goal by
   goal: a **goal** ends when its check passes, so it needs the check (what shows it is
   met, one line) and a horizon (a date `YYYY-MM-DD` or a release `X.Y.Z`); a **standing
   measure** is held for good, so it needs its threshold (the level it is held at) and its
   source (where its value is read). Write the goal's line with its words (`- G-n:
   <outcome>`), then give it its kind with `$CR product goal G-n --check "<check>" --by
   <horizon>` or `$CR product held G-n --threshold "<threshold>" --source "<source>"`,
   never by hand. Never pick the kind, the check, the horizon, the threshold, or the
   source for the maintainer: a goal they can't place yet is a question for them, as a
   missing section is. `$CR product met` and `$CR product drop` refuse a goal written
   without a kind, and product intake proposes a plan for a goal from its check
   ([goals.md](https://github.com/shipmill/shipmill/blob/main/docs/goals.md) walks one
   goal from written to met). For each goal you write, offer a measure from the registry
   of spec 027 only once it is a standing measure, since a goal ends on its check and
   `$CR product goal` refuses one with a measure line, while `$CR product held` keeps it:
   `<metric> <comparison> <target>` with a comparison of `<`, `<=`, `>`, or
   `>=`: `deploy_frequency` (`<n>/week`), `lead_time_median`, `lead_time_p90`,
   `time_to_restore_median`, `issue_to_release_median`, `issue_to_release_p90`, and issue to
   release by stage (spec 066) `issue_to_agent_comment_median`, `issue_to_agent_comment_p90`,
   `issue_to_pr_median`, `issue_to_pr_p90`, `issue_to_pr_person_median`,
   `issue_to_pr_person_p90`, `issue_to_pr_agent_median`, `issue_to_pr_agent_p90`,
   `pr_to_merge_median`, `pr_to_merge_p90`, `merge_to_release_median`,
   `merge_to_release_p90`, and the agent quality measures (spec 078) `review_time_median`,
   `review_time_p90` (`<n>h` or `<n>d`), `change_failure_rate`, `human_touch`, `agent_share`,
   `first_pass_merge_rate`, `plan_match`, and the decided work GitHub credits (spec 109)
   `decided_credited`, `decided_written_as_decider` (`<n>%`), such as
   `issue_to_release_median < 2d`. Write only the measures the maintainer gives, each with
   `$CR product measure G-n "<metric> <comparison> <target>"`, never by hand; a goal they
   give no measure gets none, and you never pick the metric or the target for them. Never invent a goal, a user, a non-goal, or a quality-bar
   item, and never fill one in from the README: what the maintainer didn't say stays out,
   and a section they can't answer yet (Users, Goals, and Quality bar each need at least
   one item; Non-goals may stay empty) is a question for them, not a guess. Show them the
   file before the pull request opens. Only the maintainer changes it later: the agents
   never merge an edit to it on their own. A repo without `[agents]`, where shipmill only
   cuts releases, needs none. Offer a starter `REVIEW.md` at the root too (Important
   rules, a `cap:` under Nits, Protected areas; `$CR review check`); it is optional

   **Product (spec 043).** A product may span several repos: a home, which holds planning
   and cross-repo work, and its components; the home's gate is their coordinator (D-47).
   Skip the question only when `.github/shipmill.toml` already has a `[product]` table in
   any form, `standalone = true` included. A first setup asks it too, though its config has
   no `[agents] app_id` yet: a product's repos meet through the App, so read the
   checklist's Product row (`setup_state.py <owner/repo>`, step 6's item 3) once the App's
   id is in this checkout's config, which the script reads; before that the row reads
   `PRODUCT_OK` with no sibling read. Then:

   - **`PRODUCT_LISTED`:** a sibling's `[product] repos` already lists this repo, so the
     maintainer answered in the home. Write the `[product] home = "<that sibling>"` line
     the row names, with no question. When two siblings list it, the row names both: ask
     which one is the home
   - **Otherwise ask, once,** in the same round as the App and mode questions (D-20), with
     AskUserQuestion, or through the needs-decision protocol in a gate session (D-21): "Is
     `<owner/repo>` one of several repos that make up one product?" On
     `PRODUCT_SIBLINGS`, list the siblings the row names as the likely other repos.
     Options: "No, it stands alone" (recommended when no sibling was found) and "Yes"
     (recommended when one was)
   - **On yes, ask for the home and the components.** The home is the repo whose
     `docs/product.md` describes the product as a whole (D-46); the components are the
     other repos. Offer the siblings found; the maintainer may name other repos, of any
     owner
   - **Write this repo's half** into `.github/shipmill.toml` (D-4), in the same pull
     request as the `[agents]` section:
     - In the home: `[product] repos = ["<owner/component>", ...]`, the components, which
       needs `[agents] app_id` in the same file
     - In a component: `[product] home = "<owner/home>"`
     - On "No, it stands alone": `[product] standalone = true`, alone in the table, so the
       question is not asked again. Joining a product later replaces it with `home` or
       `repos`
   - **Write only this checkout's config** (D-14): never another repo's config, its pull
     request, or a `$CR gh -R <other repo>` write. For each other repo of the product,
     print one line naming the table that repo needs and `/shipmill:shipmill-setup <repo>`
     to run in its checkout, and show the list to the maintainer before the pull request
     opens:

     ```
     acme/api: [product] home = "acme/product"  run /shipmill:shipmill-setup acme/api in its checkout
     acme/product: [product] repos = ["acme/api", "acme/web"]  run /shipmill:shipmill-setup acme/product in its checkout
     ```

     Run in a component once the home's `repos` has merged, the checklist reads
     `PRODUCT_LISTED` and this step writes its `home` with no question
   - **The App on every repo:** for each component the App doesn't cover yet, run `$CR
     app-install <owner/component>`, as for any repo connected later (step 3). The
     coordinator's product permissions (contents, issues, and pull requests read, issues
     write, metadata read) are a subset of a session's, so an installation made for
     sessions covers them
   - **In a component, the product goals each goal serves (spec 071).** Once the
     component's goals are written (the direction above), its `docs/product.md` passes `$CR
     product check --local`, and its `[product] home` is set, run `$CR product show
     --section goals --text` and show the maintainer the home's goals, which it prints under `##
     Product goals (<owner/home>)`. For each component goal, ask which
     of those goals it serves: one or several, or none. Write each answer with `$CR product
     serves G-n <the home's G-n ids>`, never by hand, and a goal they link to none gets no
     serves line. Never choose a product goal for a component goal yourself, not even the
     one that looks obvious: the maintainer's answer is the link. When `product show` exits
     2 (the App's key isn't on this host, or the home doesn't list this repo yet), relay its
     message and its fix, and leave the serves lines for a later run rather than guessing

   Then tell the maintainer what works today and what doesn't yet:

   - **Works today:** the home's gate is the coordinator, with a token over the listed
     repos (`shipmill app-token --product`, `shipmill gh --product`); a component's agent
     reports a fault in another repo as an `upstream` issue in its own repo, and the
     coordinator routes it (`upstream_state.py`, `chains.py link --product --child`) and
     closes it. `doctor` checks the product's repos and their links back
     (shipmill/shipmill#604, closed), and the coordinator routes a report filed in the
     home repo itself (shipmill/shipmill#596, closed). A component's `$CR product show`
     adds the home's goals and non-goals, and `$CR product check` refuses a serves line
     naming a goal the home doesn't list (spec 071)
   - **Not yet:** a plan across repos (D-46, on hold); the maintainer's queue across
     repos; triage, intake, and review in a component citing the product's non-goals
     (shipmill/shipmill#579). Each line goes when its issue closes

   **With `[product]` set, the links back are doctor's.** Run no check of the links back
   of your own. The `$CR doctor` run before you report the agent side connected prints a
   `product` block: relay each of its lines with its fix.

   - In the home, per repo `[product] repos` lists (S-038-27): a FAIL `<repo>: ...; the
     coordinator can't reach it: run $CR app-install <repo>` when the App isn't installed
     there or lacks a product permission; run it, as above
   - In the home, per listed repo (S-038-28): a WARN `<repo>'s .github/shipmill.toml has
     no [product] home`, `<repo> has no .github/shipmill.toml`, or `<repo>'s [product]
     home names <other>, not this home <home>`, each with the fix `set [product] home =
     "<home>" in <repo>'s .github/shipmill.toml`: give the maintainer that repo's line
     above, to run in its checkout
   - In a component (S-038-30): a WARN `<home>'s [product] repos doesn't list <repo>`,
     with the fix `add "<repo>" to [product] repos in <home>'s .github/shipmill.toml`:
     give the maintainer the home's line, to run in its checkout
   - A WARN that the App's key isn't on this host, or that a config can't be read, names
     what was left unchecked: pass it on as it is
3. **Its own identity (required for the gate, D-19).** Every gate gets a GitHub App, so its
   sessions' pull requests, comments, merges, and commits are made by the App's bot
   (D-14). Without `app_id`, a session writes as the host's `gh` login: its work reads as
   the user's own, the user can't approve its pull requests, and GitHub doesn't notify
   them of its mentions. Until `app_id` is set, `setup_state.py` reads `AGENTS_NO_APP` and
   github-ship-watch reads `GATE_NO_APP`, both an action for the user (exit 1), unless the
   owner recorded another choice (D-98): with `identity = "host"` neither asks for an App,
   and `AGENTS_OK` (after the mode check) names the host's login the sessions write as;
   with `identity = "none"` and a gate prompt, `setup_state.py` reads `AGENTS_NO_WRITE`
   and the watch's `GATE_NO_APP` says the same, an action: the gate's sessions stop at
   their first write, so remove the `[agents]` prompt, or choose an App or
   `identity = "host"`. Ask the
   user who should own the App (below), then create it with `$CR app-create` (spec 006),
   or for a repo added to an existing App, run `$CR app-install`:
   - **Plan it:** `$CR app-create --dry-run` finds the accounts the user's `gh` login
     administers and the repos in them holding `.github/shipmill.toml`, and prints the
     plan: the App is the user's own (personal account) by default, **private** when every
     gated repo is in it and **public** when any is in an org (a private App installs only
     on its owner; a public one on any account, but only the key's holder can mint its
     tokens). Ask the user who should own it, their personal account first as the default
     or an org they administer, then show the plan and ask whether to create it; `--owner`,
     `--public`, `--private`, and `--name` change it. It needs the `read:org` scope, and
     it names the App `shipmill-<owner>`, or `shipmill-<login>` when that is taken, saying so
   - **Create it:** once the user agrees, run it yourself with their `--owner` and without
     `--dry-run`, in the
     background: it waits up to 10 minutes for the click. It opens a local page showing
     the plan and the permissions; the user clicks **Create on GitHub**, then **Create
     GitHub App** on GitHub's page, where every field is filled in. If GitHub asks them to
     sign in first it shows *We didn't find an App Manifest*: they go back to the local
     page and click again. Then they pick the repos on the install page it opens next. It saves the key to `~/.config/shipmill/app-<app_id>.pem`
     (mode `0600`), prints `installed on <owner/repo>` on stderr as each appears, and ends with
     one JSON object: `app_id` is the id to commit, and on exit 1 `missing` names the repos
     still without the App, to install at `page`
   - **Set `app_id`** in `[agents]` through a PR, in each gated repo: the printed id in
     place of the placeholder
   - **A repo connected later, or in another account:** run `$CR app-install <owner/repo>`.
     It never installs or adds anything itself: for a repo the App doesn't cover it opens
     the App's **Install App** page and says what to click there (Install for a new account,
     Configure to add a repo to an existing installation). Relay those steps, ask the user
     to click, and wait for its JSON, where the repo's row in `repos` has `installed: true`

   **Whom agents write as, asked once per repo (spec 082).** The checklist's Identity row
   (`setup_state.py <owner/repo>`) reads the choice from `[agents]`: `IDENTITY_APP` (`app_id`
   set), `IDENTITY_HOST`, `IDENTITY_NONE`, or `IDENTITY_UNCHOSEN`. Ask only when it reads
   `IDENTITY_UNCHOSEN`; a repo whose row reads a recorded value is not asked. Ask in the
   round of the other questions (D-20), with AskUserQuestion, or through the needs-decision
   protocol in a gate session (D-21): "Whom do agents write to GitHub as in this repo?"
   Offer these options, in this order:

   1. **The App (recommended).** When the row names an App (`<app_id> (<where>)`: a key on
      this host, or a sibling checkout's `app_id`), offer it, so the usual answer is a
      confirmation; when it names none, offer to create one with `$CR app-create` (above).
      Before you write `app_id`, run `$CR app-install <owner/repo> --app-id <id> --check`.
      On exit 0 (its JSON has `reads: true`), write `app_id = <id>`. On any other exit write
      no `app_id`: pass on its `summary`, or a refusal's `message`; on exit 1 it names the
      App's installation settings page. Stop the identity step there; the user installs the
      App (`$CR app-install <owner/repo>`) and runs setup again
   2. **The owner's login** (`identity = "host"`). Before you write it, warn plainly: on
      GitHub, these writes can't be told from the owner's own
   3. **Nobody** (`identity = "none"`): agents don't write to GitHub here; they draft, and a
      person posts

   Write the answer to `[agents]` of `.github/shipmill.toml` in the setup's pull request.
   With `host` or `none` chosen, install no gate (D-19): say that the gate needs the App,
   and stop the gate's steps there

   By hand instead, in GitHub's settings (Developer settings, GitHub Apps, New GitHub App):
   - **No webhook:** clear Webhook's Active box; the App needs no callback URL either
   - **These repository permissions, and no others:**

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

     Deployments is optional (D-77): an installation without it still starts sessions, and
     `shipmill doctor` and the gate warn naming it. For an App made before shipmill asked for
     it, the user adds it in the App's permissions and the owner accepts it on the App's
     installation page
   - **Install it only on the repos the gate works on** ("Only select repositories")
   - **The private key:** generate one on the App's page, move the download to
     `~/.config/shipmill/app-<app_id>.pem`, and `chmod 600` it. The key is a host secret
     and never goes in the repo; a key elsewhere goes to `gate --app-key <path>`
   - **`app_id`:** the App ID from its settings page (not the client ID), set in
     `[agents]` in the same PR as the rest of the section

   With `app_id` set, each launch reads the key (missing, or readable by group or others:
   exit 2 naming its path), signs the App's JWT with `openssl dgst -sha256 -sign`, checks
   that the App is installed on the repo with every permission above, and starts the
   session as `<slug>[bot]`, with `<id>+<slug>[bot]@users.noreply.github.com` as its git
   author and committer. The session holds no token: the gate writes two helpers, mode
   `0700`, to `$(git rev-parse --git-common-dir)/shipmill/bin/` (a `gh` wrapper and
   `git-credential-shipmill`), puts that folder first on the session's `PATH`, and sends
   `git@github.com:` remotes over https so a push goes through the helper too. Each call
   runs `shipmill app-token`, which mints an installation token limited to this one repo
   and caches it in `shipmill/app-token.json` (mode `0600`) next to them while it has at
   least 10 minutes left. Any failure exits 2 and starts no session; it never falls back
   to the user's login. The gate's own reads keep the host's `gh` login. A session that
   works on other repos (fleet mode) fails there, since the token is limited to this one.
   A gate without `app_id` (one set up before D-19) still runs: its sessions launch as
   before, as the host's `gh` login, and the two reports above flag it until it is set

   The App's identity covers the sessions a person starts too, not only the gate's (spec
   012). `$CR gh <gh's arguments>` runs `gh` as the App when the checkout's config sets
   `app_id`: it mints or reuses the same token, limited to the `-R` repo or else `origin`'s,
   and exits with `gh`'s code; any failure to get the token exits 2 naming the fix and never
   runs `gh`. With no `app_id` it runs a read as the host's login and refuses a write with
   exit 2 (spec 037). `$CR app-token` works with
   no checkout too, caching under `$XDG_CACHE_HOME/shipmill/<owner>/<repo>/app-token.json`
   (`~/.cache` when `XDG_CACHE_HOME` is unset), mode `0600`. **Write as the App, as the
   repo's config chooses:** every `gh` call that writes (an issue, a comment, a label, a
   pull request, a review, a merge, a release) runs as `shipmill gh <the same arguments>`
   (`$CR gh`) from the repo's checkout, in every repo, whatever `.github/shipmill.toml`
   sets, in every session, gated or started by hand, this skill's own included; with
   `[agents] app_id` its author is the App's bot (spec 082). Reads may keep plain `gh`. A
   `shipmill gh` that exits 2 is a stop: report its message and never retry the write with
   plain `gh`. Whom agents write as is the config's choice alone: no instruction file's
   prose (a `CLAUDE.md`, an `AGENTS.md`, a note on which repos have an App) decides the
   identity, and the skill never reads one for it. The skill runs `shipmill app-token
   --check` before its first write to GitHub, a push included, in every repo, whatever the
   config sets, from the repo's checkout and through the same pinned `uvx` as `shipmill
   gh`; reading, and local work in the checkout (the config, the workflow, a branch, a
   commit), come before it as they are. Exit 0 (the App, or `identity = "host"`): go on.
   With `[agents] identity = "none"` the repo's owner chose that agents don't write to
   GitHub here: on that exit 2, from the check or from `shipmill gh`, the skill stops, its
   report's first line says the owner chose that agents don't write here and that
   shipmill wrote nothing to GitHub, and it hands over the text of each write it would
   have made, each with its target, as below; it never offers or passes `--as-host` there.
   Without `app_id`, `shipmill gh` refuses a write with exit 2 unless the config sets
   `[agents] identity = "host"` (spec 037); with no recorded choice the message names the
   three choices and `/shipmill:shipmill-setup <owner/repo>`: that exit 2 is a stop too,
   never retried with plain `gh`, and a session passes `--as-host` only for a write a
   person approved in the chat, never on its own judgment or in a headless session, and
   says so in its report. Without the App, shipmill drafts and the person posts (spec 033,
   D-54): on the check's exit 2 with `app_id` set, or a `shipmill gh` exit 2 naming the
   missing key, it stops there: its report's first
   line says the App isn't available here, quoting the check's reason, and that shipmill
   wrote nothing to GitHub, and it hands over the text of each write it would have made,
   in order, each with its target and the exact text (the repo; each label's name, color,
   and description; a pull request's base, the local branch holding the commits, its title
   and body), final and ready to paste or to post with the person's own `gh`, a command it
   may print and never runs. It never writes with plain `gh`, `GH_TOKEN`, or a push as the
   person, and never asks for or fetches the key. `shipmill status` and `doctor` flag agent text a person's login
   posted in the last 7 days as `AGENT_AS_PERSON`
4. **Interactive or headless (asked every time, D-20).** On a machine nobody watches, a
   session that asks a question holds the repo until someone attaches. Ask whether anyone
   watches this one, with step 3's App question, and write the answer in `[agents]`:
   - **`mode = "interactive"`:** someone attaches to a session (`claude attach <id>`) and
     answers its questions on this machine. Each question goes to GitHub first anyway, as
     the needs-decision protocol below, and then to the session (D-21): the prompt ends with
     the gate's `Gate session:` paragraph, naming the host's `gh` login. An answer in the
     session is posted on the item, the label comes off, and the session goes on; with no
     answer the item waits on GitHub, out of the gate's work, and `max_wait_minutes` stops
     the session
   - **`mode = "headless"`** (spec 005, D-17): questions go to GitHub only

   The config's default is interactive, so a gate set up before D-20 keeps working, but
   never rely on it: with no `mode` key `setup_state.py` reads `AGENTS_NO_MODE`, an
   action (exit 1) that `--fix` leaves to the user. In headless mode each launch runs
   `claude -p` with no prompts, AskUserQuestion removed, and an allowlist of tools; it
   can't wait on anyone, so it ends, and a decision for the user
   becomes the needs-decision protocol
   ([needs-decision.md](../github-issue-triage/references/needs-decision.md)): a comment
   opening with the needs-decision pair, `<!-- shipmill:needs-decision to=<login> ... -->` under its visible line, mentioning the host's `gh`
   login, and the `needs-decision` label, both written by `shipmill decision ask`. The item waits on GitHub, out of the gate's work,
   until an OWNER, MEMBER, or COLLABORATOR replies; the rest of the repo keeps moving. Tell
   the user:
   - **The settings it loads** (spec 139): the repo's settings alone
     (`--setting-sources project,local`). From the user's `~/.claude/settings.json` the gate
     carries only `hooks` and `permissions.deny` unchanged, `model`, and the
     `shipmill@shipmill` entry of `enabledPlugins`, and puts `env` into the session's process
     environment, never an argument (D-176). The user's allow rules, other plugins,
     own `CLAUDE.md`, skills, agents, commands, and auto-memory don't reach the session
   - **The allowlist** is `HEADLESS_TOOLS` in `src/shipmill/domain/gate/session_launch.py`: `Read Edit Write
     Glob Grep Skill Agent SendMessage ListAgents TodoWrite
     Read(~/.claude/plugins/cache/shipmill/**) Bash(gh *) Bash(git *) Bash(uv *) Bash(uvx
     *)`, the `Read(...)` rule a read-only grant on the installed plugin's files; a launch in
     the gate's checkout adds a read of that checkout alone. Beside it, `HEADLESS_DENIED` is always denied, sandboxed or not
     (D-162): `AskUserQuestion CronCreate CronDelete ScheduleWakeup RemoteTrigger
     PushNotification Workflow`. A call outside the allowlist is denied, and the session
     posts a needs-decision comment naming the tool. To widen it, pass
     `--claude-arg=--allowedTools --claude-arg "Bash(npm *)"` (the `=` matters:
     `--claude-arg --allowedTools` is an argument error)
     to `gate`, and to `launchd` again so the job gets it. It is not a sandbox: `git`, `gh`,
     and `uv run` run code. `--sandbox` (spec 087) runs each session in Claude Code's
     sandbox, and when offering it say: `--sandbox is experimental: a session under it can't
     reach GitHub yet (#2079, #2080)`; these words come off with the pull request that
     closes the last of the two. Headless refuses a `--claude-arg` of `--permission-mode`,
     `--permission-prompts`, `--dangerously-skip-permissions`,
     `--allow-dangerously-skip-permissions`, `--bg`, `--background`, or `--session-id`
     with exit 2
   - **The trust filter** (D-16): headless works only on issues opened by an OWNER,
     MEMBER, or COLLABORATOR or by the App's bot, on the release workflow's config upgrade
     issues (`github-actions[bot]` with the `shipmill-upgrade` label and its `upgrade`
     pair, D-267), and on pull requests whose branch is in the repo. The rest read
     UNTRUSTED (`watch_state.py --trusted-only`), start no session, and wait for an
     interactive one; github-ship-watch reports them
   - **The label:** `setup_state.py --fix` creates `needs-decision` whenever the config
     has an `[agents]` section, interactive or headless (D-21), and with it
     `role:maintainer` and `role:<name>` for each role `[agents.roles]` defines (a role's
     item, spec 036), `human` (the older label for a person's item, spec 017), `upstream` (a report for another repo, spec 038), and
     `decided` (a notify decision, spec 030), `opportunity` and `planned` (an
     opportunity and its accept, spec 068), `expedite` and `fixed-date` (an accepted
     opportunity's classes of service, spec 070), and `rule-proposal` (the weekly retro's
     proposed rule for a recurring finding, spec 077); it
     reads `LABELS_MISSING` until then. Without `[agents]` none is wanted
   - **Notifications:** with `app_id`, the question is `<slug>[bot]`'s, so its mention
     notifies the user on GitHub. Without it, the comment is the user's own and GitHub
     doesn't notify anyone of their own mention: `setup_state.py` reads `AGENTS_NO_APP` (an
     action, D-98; with `identity = "host"` it reads `AGENTS_OK` naming the host's login),
     and a launch prints `no app_id: needs-decision comments post as <login>, so GitHub
     won't notify you`. The gate sends no desktop notification (D-161). Either way it
     records waiting items in `shipmill/needs-decision.json`, and `gate --json` reports
     `mode` (null on a HELD, WAITING, RUNNING, or STALLED tick) and `decisions`
   - **A silent session** (spec 048): a headless session whose log hasn't grown for
     `[agents] stall_minutes` (30 by default, 0..1440; 0 never) is hung. The tick reads
     `STALLED`, sends SIGTERM to the session's process group while its start time still
     matches `gate.json`, starts nothing, and exits 0; its item is retried after
     `retry_hours`. `gate --json` names the session in `running` on RUNNING and STALLED
   - **A failing tick** (spec 048): `CLAUDE_AUTH` (a login's or a token file's),
     `GITHUB_AUTH`, `PLUGIN_MISSING` (a headless gate with no install of the plugin that
     applies), or a shipmill error exits 2; every other tick exits 0.
     Each real tick writes `shipmill/tick.json` beside `gate.json`: its decision, or `ERROR`
     with the error's first line, its fix, and since when and how many ticks in a row failed,
     and appends it to `ticks.jsonl` with each launched session's end in `sessions.jsonl`
     (30 days kept); `$CR history --since today` prints the day, one line per tick (spec 113)
   - **GITHUB_AUTH** (spec 048): before a launch, after the Claude Code preflight, the gate
     reads the repo as its sessions will write: with `app_id` a token it mints and caches
     nowhere, else the host's gh login. A failure, or a failed App check before the state
     read, is `GITHUB_AUTH` with the fix (the key, the clock, `$CR app-install`, or `gh auth
     login`); a 5xx from GitHub reads `GitHub is unavailable`, whose fix is to wait for
     https://www.githubstatus.com, since the next tick tries again. `$CR factory`'s gate line reads `tick.json`: a failing tick's cause and fix,
     STALLED, RUNNING's session, and QUIET's in-flight part
5. **A dedicated checkout.** The session branches and commits where it starts, so never
   use the user's working copy. From the user's checkout, `git worktree add --detach
   ~/.local/share/shipmill/gates/<owner>/<repo> origin/<default>` makes a detached
   worktree outside the repo, so a cleanup of the repo's `tmp/` can't delete it (#1155,
   #1156). A folder outside the trusted checkout needs its own trust: for an interactive
   gate, have the person open `claude` in it once and accept the trust prompt (a headless
   session, `claude -p`, shows none). If `git check-ignore tmp` prints nothing, add `tmp/`
   to `.git/info/exclude`, which stays local and holds for every worktree. The gate moves
   the checkout to the default branch's head before each launch
6. **Try it once.** `$CR --repo ~/.local/share/shipmill/gates/<owner>/<repo> gate <owner/repo> --dry-run` prints the
   decision and changes nothing. With `app_id` set, a tick that would launch also checks
   the key, the installation, and the permissions, writes no helpers and no token cache,
   and prints `would launch as <slug>[bot]`: that line proves the App's setup. A tick
   that would launch nothing checks no App; then `$CR app-install <owner/repo>` answering
   `installed: true` with `action: none` for the repo confirms at least the installation. Don't go on to
   step 7 until `app_id` is set and one of the two has passed. For the prune it follows
   the tick's schedule: `prune due at <time>` when not due, else the `would prune` lines;
   `$CR worktrees --prune --dry-run` lists them anytime
7. **Schedule it.** `$CR --repo ~/.local/share/shipmill/gates/<owner>/<repo> launchd <owner/repo>` writes
   `~/Library/LaunchAgents/dev.shipmill.gate.<owner>.<repo>.plist`, loads it, and runs
   it once now. The job pre-checks every `--interval` minutes (1 to 1440, default 5;
   its `StartInterval`; `--check-every`, its old name, is still accepted), and its gate runs
   the change check on the tick that sees a move (spec 138). The job passes the gate no
   `--every`, and `launchd` refuses one of its own. Running it again writes an
   existing job over with these, dropping the `--every` a job written before spec 138 carries. Leave `~` unquoted so the shell expands it: launchd expands no `~`, and
   shipmill writes the absolute path as the job's `WorkingDirectory`. Its log is under `~/Library/Logs/shipmill/`. `--remove` unloads it; on
   Linux, run the same `gate` command from a systemd timer. With an App whose key isn't at
   the default path, add `--app-key <path>`: the job's gate gets it, made absolute, and
   install refuses it when `app_id` is unset or the key is missing or readable by others.
   Recommend the Claude token for every gate on launchd, in either mode (spec 035): the
   interactive login can expire overnight and leave every session dead. Tell the person to
   run `claude setup-token` themselves and save the token it prints to
   `~/.config/shipmill/claude-token` with mode `600` (`install -m 600 /dev/null <path>`,
   then paste it on one line). Never run `claude setup-token` yourself, never read the file,
   and never ask for the token in the chat. A file elsewhere goes to `--claude-token
   <path>` on `launchd`, which writes the path, never the token, into the job: the token
   never goes in the plist or the repo. Then `$CR doctor`'s `claude auth` line should read
   `token file`.
   For headless gates only, offer the Console API key instead (spec 100): the plan's monthly
   API credit covers `claude -p` with a key, not interactive Claude Code, so a gate on it
   leaves the subscription's weekly limit to the person. Tell the person to create the key
   in the Claude Console themselves and save it with mode `600` to a path of their choosing,
   suggesting `~/.config/shipmill/anthropic-api-key` (`install -m 600 /dev/null <path>`, then
   paste it on one line). Never create the key, never read the file, and never ask for the
   key in the chat. Then add `--sandbox --anthropic-api-key <path>` to `launchd` for each gate
   that should bill the credit (not with `--claude-token`); it writes the path, never the key,
   into the job: the key never goes in the plist or the repo. The two flags go together: a gate
   without the sandbox refuses the key file, since its sessions' Bash could read it (D-144), and
   `launchd` without `--sandbox` exits 2. Say `--sandbox` is experimental, as above. Tell them the gate never falls back
   to the subscription (a refused key or a used-up credit stops its sessions) and that the
   Console's own billing settings decide whether use past the credit is charged. Then `$CR
   doctor`'s `claude auth` line should read `API key file <path> (--anthropic-api-key)`
8. **Hand over.** Tell the user how to see a session (`claude agents`, `claude attach
   <id>`), that a session waiting on a question holds the repo until they answer, that
   the gate sends no notification for it (`claude agents` and `shipmill/waiting.json` show
   it, D-161), that `max_wait_minutes` (15 by
   default; 0 never stops) stops it with `claude stop` so the repo moves again (`claude attach <id>` still
   shows its question), that with an App a session's work is `<slug>[bot]`'s, which they
   can approve and github-ship-watch's metrics count as a bot, that an open `shipmill-hold` issue stops every launch as well as
   every release but not that stop (D-15), and how to remove the job (`launchd
   <owner/repo> --remove`). In headless mode, tell them instead that a session never
   waits: `tail -f` its log under `shipmill/sessions/`, `claude --resume <uuid>` reopens
   it, and they answer a `needs-decision` item by replying on GitHub

### Move the gate

A gate set up before #1156 has its checkout at `<repo>/tmp/shipmill-gate`, where a cleanup
of the repo's `tmp/` deletes it; launchd then fails every tick with exit 78, which
github-ship-watch reports as `GATE_CHECKOUT_MISSING`. Such a gate keeps working where it
is, and nothing moves it unasked. When `setup_state.py` reads `GATE_IN_TMP` (its job's
`WorkingDirectory` is under the main checkout's `tmp/`), offer the move as one step, with
AskUserQuestion, and run it only once the person agrees:

1. **A new checkout.** From the main checkout, `git worktree add --detach
   ~/.local/share/shipmill/gates/<owner>/<repo> origin/<default>`; for an interactive gate,
   the person opens `claude` in it once and accepts the trust prompt
2. **The job again.** Read the job's options from its plist, `plutil -p
   ~/Library/LaunchAgents/dev.shipmill.gate.<owner>.<repo>.plist`: `StartInterval` (seconds,
   so `--interval` is it divided by 60), and in `ProgramArguments` any `--app-key <path>`,
   `--claude-token <path>` or `--sandbox --anthropic-api-key <path>`, any other `--sandbox`,
   and each `--claude-arg=<flag>`; a gate's `--every` there is read by nothing and is left out
   (spec 138). Then `$CR --repo ~/.local/share/shipmill/gates/<owner>/<repo>
   launchd <owner/repo> --interval <minutes>` with each of those kept,
   which writes the job over the old one, loads it, and runs it once now
3. **The old checkout, last.** Once the new job ticks with exit 0 (`launchctl print
   gui/$(id -u)/dev.shipmill.gate.<owner>.<repo>` reads `last exit code = 0`, and its log
   shows the tick's decision), `git worktree remove tmp/shipmill-gate` in the main checkout.
   Until then the old checkout stays, so a failed move leaves the person a gate to go back
   to: the same `launchd` command with `--repo tmp/shipmill-gate`

## Migrating from hand-made or scripted releases

- Releases made by commits on main (`Release X` commits tagged on main) keep working as
  history: the bot reads their tags. Delete the old scripts and workflows in the same pull
  request
- A package from the retired oss-package-engineer skill (its `publish.yml` runs on
  `push: tags: v*`, installs Python 3.11, and has "Smoke test (wheel)" and "Smoke test
  (source distribution)" steps): keep its smoke-test steps and `tests/smoke_test.py`, give
  it the `workflow_dispatch` `tag` input, and drop the tag trigger. Its `chore: release vX`
  commits are history like any other; their CHANGELOG sections stay as written
- Under the bot, rc releases do not write CHANGELOG sections; their entries stay under
  Unreleased until the stable release. Existing rc sections stay until the stable release
  of their version, which folds their entries into its own section and removes them (D-25);
  the prose before an rc section's first `### ` heading is dropped, and any other text
  outside an entry fails the fold (D-26)
- A repo already on shipmill moves onto changelog fragments by setting `fragments =
  "changelog.d"` in `[changelog]` and adding the folder with a `README.md`, nothing else:
  `$CR upgrade --apply changelog-fragments` does both. Entries already under Unreleased stay
  there and release alongside the fragments, and a tag or an rc cut before the folder
  existed reads as having no fragments (D-27)
- A project in an rc series (`1.0.0rc9`) continues it: the next rc is `1.0.0rc10`, and the
  stable lane promotes to `1.0.0`. If the user wants 1.0.0 to be a deliberate step, leave
  stable without triggers so it only runs by hand

## Improve the skill

When a setup goes wrong (a prerequisite missed, a lane the user didn't choose, a gate that
never started), add the lesson to the matching step, or a check to `state setup` with a
test in shipmill's `tests/test_state_setup.py`. When a rule must hold, put it in code too
(a script with its test, a hook, or the gate), since a skill's prose only makes it likely.
