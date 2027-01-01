# shipmill

**The open-source AI software factory for GitHub.** Agents triage your issues, fix them,
and land the pull requests; release lanes cut, publish, deploy, and roll back by a policy
you write. Everything runs on GitHub, and you stay in charge.

[![PyPI](https://img.shields.io/pypi/v/shipmill)](https://pypi.org/project/shipmill/)
[![Python](https://img.shields.io/pypi/pyversions/shipmill)](https://pypi.org/project/shipmill/)
[![CI](https://github.com/shipmill/shipmill/actions/workflows/ci.yml/badge.svg)](https://github.com/shipmill/shipmill/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/shipmill/shipmill/blob/main/LICENSE)

```
issue ─▶ triage ─▶ fix ─▶ review & land ─▶ release ─▶ deploy ─▶ watch
          agent     agent      agent         policy     policy    agent
```

## Why shipmill

Coding agents can write a fix. Getting that fix to users is the rest of the work: deciding
which issues deserve one, reviewing the pull request, waiting for green CI, cutting a
release, publishing it, telling the reporter, and noticing when production breaks.
shipmill does that rest, end to end, on any GitHub repository.

- **Issue to release, not just issue to PR.** One pipeline from a new issue to a published,
  deployed, and announced release
- **Policy, not prompts, decides what ships.** A single file, `.github/shipmill.toml`, says
  which lanes release and when (`dev`, `rc`, `stable`, `hotfix`), what gates hold them, and
  how far automation may go
- **You stay in control.** Each stage runs at `observe`, `propose`, or `act`; the decision
  policy (`[decisions]`) says which of the agents' decisions they take, tell you about, ask
  you, or leave to your hand ([Who decides](docs/flow.md#who-decides)); one `shipmill-hold`
  issue, opened from your phone, stops everything
- **No server, no state of its own.** GitHub is the database: issues, labels, pull requests,
  tags, deployments; nothing lives outside your repository
- **Releases you can trust.** CI runs on the exact release commit before it is tagged; a
  breaking change reaches a stable release only after your decision; a failing deploy rolls
  back and opens an incident

## How it works

| Stage | Done by | What happens |
|---|---|---|
| Intake | `product-intake` skill | Feature requests and discussions grouped into opportunities you accept or decline |
| Triage | `github-issue-triage` skill | A verdict on every issue (implement, feature, postpone, clarify), a comment, labels, one PR per fix; a feature gets a spec first |
| Fix | `github-issue-resolve` skill | One issue verified against main, fixed with a regression test, opened as a PR |
| Land | `github-pr-triage` skill | Each PR reviewed in its own worktree, small problems fixed, merged only on green CI |
| Release | shipmill workflows | The release cut on its lane when the policy says one is due, CI run on it, tagged, published |
| Deploy | `shipmill operate` | Health checks, bake time, promotion between environments, automatic rollback |
| Watch | `github-ship-watch` skill | A stalled release, a missing upload, an unannounced fix, an untriaged issue: reported and finished |

The skills run in [Claude Code](https://claude.com/claude-code), on demand or unattended on
a schedule. The release side is plain GitHub Actions plus the `shipmill` CLI, and works
without the agents.

## Quickstart

You need a GitHub repository with a `CHANGELOG.md` that has an `## [Unreleased]` section,
the [`gh`](https://cli.github.com/) CLI signed in, [`uv`](https://docs.astral.sh/uv/), and
Claude Code. From the root of your repository:

```bash
claude plugin marketplace add shipmill/shipmill && claude plugin install shipmill@shipmill && claude "/shipmill:shipmill-setup"
```

The `shipmill-setup` skill inspects the repository, asks which lanes to run, and wires
everything on a branch, ending with a pull request. Releases start in dry-run mode until you
switch them on.

Then ask what needs you:

```bash
uvx shipmill==<plugin version> status
```

### Running the CLI

1. **With the plugin, no global install.** The plugin pins its CLI: its skills and hooks run
   `uvx shipmill==<plugin version> <command>`, the version in its `.claude-plugin/plugin.json`,
   and in a terminal you run it the same way: `uvx shipmill==<plugin version> <command>`, the
   form `shipmill doctor`'s fixes print (`claude plugin list` shows the version). In a Claude
   session the plugin's delivery hook refuses a bare `shipmill` and gives that line instead,
   and a session start says when a `shipmill` on your `PATH` is another version
2. **A wrapper for the terminal, by hand.** For a shorter command, put a small script named
   `shipmill` on your `PATH` that runs the plugin's own install. Its caveat: it reads
   `~/.claude/plugins/installed_plugins.json`, a Claude Code internal file, not a contract,
   so a Claude Code update may change its shape. In a Claude session the hook's refusal still
   stands, so a session always names its version:

   ```sh
   #!/bin/sh
   # shipmill: the CLI of the shipmill plugin installed at user scope
   root=$(uv run --no-project python -c 'import json, pathlib
   d = json.loads((pathlib.Path.home() / ".claude/plugins/installed_plugins.json").read_text())
   print(next(e["installPath"] for e in d["plugins"]["shipmill@shipmill"] if e["scope"] == "user"))') || exit 1
   exec uvx --from "$root" shipmill "$@"
   ```

3. **Without the plugin.** For the release lanes alone, or the CLI without agents,
   `uv tool install shipmill` puts it on your `PATH` (`uv tool upgrade shipmill` updates it).
   With the plugin installed too, `shipmill doctor` and `shipmill status` warn when that
   `shipmill`'s version differs from the plugin's

It answers STUCK, WAITS ON YOU, WORKING, READY, IDLE, or UNKNOWN (a part was never read here),
then what runs, what waits on you with the
step to take, what waits on others, and what comes next (`--limit all` lists every item). A script
reads the same as JSON, described by `shipmill status --schema`. `shipmill factory` prints the
machinery on this machine a line per check: the gate's launchd job, its sessions, the GitHub App, the shipmill installs, the
checkout, and the worktrees.

Prefer to set it up by hand, or want only the release lanes without agents? Follow
[docs/install.md](https://github.com/shipmill/shipmill/blob/main/docs/install.md).

## Release lanes at a glance

| Lane | Version | Released from | Typical trigger |
|---|---|---|---|
| `dev` | `1.5.0.dev412` | main's head | after every batch of merges |
| `rc` | `1.5.0rc2` | main's head | each workday morning |
| `stable` | `1.5.0` | main's head after every green batch, or an rc | after every batch of merges, a milestone, or by hand |
| `hotfix` | `1.4.1` | `release/1.4` plus the pull requests you name | by hand only |

Every pull request adds its own CHANGELOG entry, as a fragment file by default so pull
requests don't conflict on it; the entries decide the next version.
Installers skip `dev` and `rc` unless asked, so a user who wants to try a change first pins
the pre-release while everyone else gets each stable release; a breaking change waits for
you.

## Who the work is credited to

Agents write to GitHub through the repo's GitHub App, so by default the App's bot authors
the issues, pull requests, and merges they make. `[agents] author` in
`.github/shipmill.toml` picks one of three modes:

- **Autonomous** (`[agents] author = "app"`): the App authors them, and each merge commit
  names its decider in a `Co-authored-by` trailer
- **Assisted** (`[agents] author = "decider"`): an agent's issue, pull request, and merge
  commit go out as their decider, through the App, once that person has run
  `shipmill app-login`; for anyone else, the App writes them. Comments, labels, and reviews
  stay the App's
- **Operator** (no App, `[agents] identity = "host"`): the host's `gh` login writes, as
  before

Each person opts in by running `shipmill app-login` themselves; the owner turning assisted
mode on authorizes no one. The decider is who assigned or approved the work, never an
outside author of a request, and a record an agent wrote keeps its agent marker whoever
authors it. [Flow](https://github.com/shipmill/shipmill/blob/main/docs/flow.md#who-the-work-is-credited-to)
has the details.

## Documentation

| Read | For |
|---|---|
| [Install](https://github.com/shipmill/shipmill/blob/main/docs/install.md) | Prerequisites, every setup step, and how to pause or remove shipmill |
| [Flow](https://github.com/shipmill/shipmill/blob/main/docs/flow.md) | What to say to run each stage, alone or all at once |
| [Gate walk](https://github.com/shipmill/shipmill/blob/main/docs/gate-walk.md) | How a gate tick picks the next item: the checks before the walk, the change check, the tiers and their order, why a row is skipped, and the decision |
| [Retry policy](https://github.com/shipmill/shipmill/blob/main/docs/retry-policy.md) | What every command, tick, and session does when a call fails: which failures run again, the waits, and what follows when they run out |
| [Direction](https://github.com/shipmill/shipmill/blob/main/docs/direction.md) | The `docs/product.md` you write when agents implement: what it holds, what the agents do with it, and how you change it |
| [Goals](https://github.com/shipmill/shipmill/blob/main/docs/goals.md) | One goal from written to met: the plan intake proposes, your answers, the projects it files, the `[agents] projects` limit, and how a goal is met or dropped |
| [Release lanes](https://github.com/shipmill/shipmill/blob/main/docs/release-lanes.md) | The policy file, environments, operate, autonomy, versions, the CLI, and limits |
| [Decisions](https://github.com/shipmill/shipmill/blob/main/docs/decisions.md) | The rules shipmill follows and why |
| [Software factory](https://github.com/shipmill/shipmill/blob/main/docs/software-factory.md) | shipmill mapped to the terms of the `software-factory` skill: which part fills each slot and task, and the three brakes |
| [Changelog](https://github.com/shipmill/shipmill/blob/main/CHANGELOG.md) | What changed in each release |

## Status

shipmill is alpha and releases itself with its own workflows, so every release you see on
[PyPI](https://pypi.org/project/shipmill/) went through the pipeline described above. Expect
the policy keys to change between minor versions; the CHANGELOG says how.

## Contributing

Issues and pull requests are welcome. A new feature starts as a spec in
[`docs/specs/`](https://github.com/shipmill/shipmill/tree/main/docs/specs); every pull
request adds its own changelog entry as a new file in
[`changelog.d/`](https://github.com/shipmill/shipmill/tree/main/changelog.d). The checks CI runs are
listed in [CLAUDE.md](https://github.com/shipmill/shipmill/blob/main/CLAUDE.md).

## License

[MIT](https://github.com/shipmill/shipmill/blob/main/LICENSE)
