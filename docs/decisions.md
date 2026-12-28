# Decisions

Rules the maintainers settled, numbered in order. Triage designs and code reviews check
every change against the entries whose "Applies to" it touches. Change a rule by adding an
entry that supersedes it, never by editing an old one.

## D-1: Only a push cancels the settle wait; lane=policy follows the policy

- Decided: 2026-10-04, in romamo/shipmill#6
- Rule: The settle job's cancelling concurrency group is shared by push runs only, and a hand-started lane=policy run evaluates triggers exactly as a scheduled run does (quiet is never due by hand)
- Why: A dispatch or cron run cancelled a push run's quiet wait and then skipped; making lane=policy count quiet as due would change its meaning and make local shipmill plan previews report quiet as due. Ending a batch by hand means starting the lane
- Applies to: .github/workflows/prepare.yml, src/shipmill/planner.py, workflow_dispatch lane input
- Enforced by: tests/test_workflows.py (with #14); review for the planner

## D-2: Work branches keep the shipmill/ prefix; collisions are detected

- Decided: 2026-10-04, in romamo/shipmill#7
- Rule: Release work branches stay under shipmill/ (WORK_PREFIX); a branch that blocks them is reported by prepare and doctor with a fix, never avoided by renaming the prefix
- Why: Branch protection rules or CI filters may match shipmill/, and a run straddling a tool upgrade could miss its work branch; a new prefix only makes a collision less likely
- Applies to: src/shipmill/land.py, src/shipmill/doctor.py, work branch names
- Enforced by: tests/test_lanes.py and tests/test_setup.py (with #15); review for the prefix

## D-3: User-facing prose calls the release automation shipmill

- Decided: 2026-10-04, in romamo/shipmill#18
- Rule: README, docs, workflow comments, init's generated files, and skill prose call the release workflows and CLI shipmill; 'release bot' appears only as a skill trigger phrase or when it means any release bot (such as a legacy release-bot.yml)
- Why: 'Run by agents and one release bot' read as a service separate from shipmill, when it is shipmill's own prepare.yml and land.yml running the shipmill CLI; people still ask for 'a release bot', so skill descriptions keep the phrase to match
- Applies to: README.md, docs/*.md, .github/workflows/*.yml, src/shipmill/init.py, skills/*/SKILL.md
- Enforced by: review

## D-4: One factory config file: .github/shipmill.toml

- Decided: 2026-10-04, in romamo/shipmill#26
- Rule: Every shipmill layer reads its settings from one file, .github/shipmill.toml, one top-level section per layer
- Why: doctor checks the whole factory in one pass, and users learn one file
- Applies to: src/shipmill/policy.py, src/shipmill/doctor.py, src/shipmill/init.py, .github/shipmill.toml
- Enforced by: review, until the config loader tests land

## D-5: Specs are files in docs/specs/

- Decided: 2026-10-04, in romamo/shipmill#26
- Rule: A feature's spec is a file docs/specs/NNN-<slug>.md merged through a pull request before its build starts; issue bodies link to the spec, they don't hold it
- Why: a file is reviewed line by line, versioned with the code it describes, and readable by agents from the checkout
- Applies to: docs/specs/*, skills/github-issue-triage/*, spec gate
- Enforced by: review

## D-6: Operations data starts minimal

- Decided: 2026-10-04, in romamo/shipmill#26
- Rule: The operate and incident layers read only health URLs from the config and GitHub deployments; an external tracker or metrics source is added later behind its own config section, never required
- Why: a factory that needs no third-party account works for every repo on day one; richer sources can come once the minimal loop is proven
- Applies to: operate layer, incident layer, deploy_state.py, ops-watch skill
- Enforced by: review

## D-7: Production deploys act by default

- Decided: 2026-10-04, in romamo/shipmill#26
- Rule: A production environment's autonomy defaults to act: it deploys once its source environment has passed health checks for the bake time, with no human approval, unless the config sets propose or the stop switch is on
- Why: the release lanes already gate what ships; a bake time with health checks and automatic rollback is the safety, and the stop switch is the human override
- Applies to: deploy layer, [autonomy] config, environments config
- Enforced by: review

## D-8: A hold stops every release except a hand-started hotfix

- Decided: 2026-10-04, in romamo/shipmill#32
- Rule: While an issue labelled shipmill-hold is open, no lane releases (scheduled, push, or started by hand), except a hotfix a person starts by hand; the skip reason names the hold and says a hotfix can still be started
- Why: A hold usually means an incident, and a hotfix is its cure; making a person close the hold first adds a step at the worst moment, while everything automatic still stops
- Applies to: src/shipmill/autonomy.py, src/shipmill/planner.py, shipmill-hold label
- Enforced by: tests/test_autonomy.py (with #38)

## D-9: Warn about a new permission only where it is needed

- Decided: 2026-10-04, in romamo/shipmill#32
- Rule: doctor warns about a permission the caller's release.yml lacks only when the repo's config or state needs it (issues: write when a stage proposes or a hold is open); setups that don't use the feature see no new warning
- Why: a warning every existing setup gets for a feature it doesn't use trains people to ignore doctor; the failing job still explains the one-line fix when the need arises
- Applies to: src/shipmill/doctor.py, .github/workflows/prepare.yml, caller permissions
- Enforced by: review

## D-10: Product intake never acts; the maintainer accepts or declines

- Decided: 2026-10-05, in romamo/shipmill#69
- Rule: Product intake proposes and reports only ([autonomy] intake is observe or propose, never act): an opportunity becomes planned work only when the maintainer accepts it, and a declined opportunity keeps its recorded reason and is never re-proposed
- Why: what to build is the maintainer's call; the factory's job is to gather the evidence and keep the decision on record, so the same request isn't argued twice
- Applies to: skills/product-intake/*, src/shipmill/autonomy.py, [autonomy] intake, opportunity issues
- Enforced by: tests/test_autonomy.py (intake refuses act, with #76); review

## D-11: A hold stops the gate from starting sessions

- Decided: 2026-10-04, in romamo/shipmill#45
- Rule: While an issue labelled shipmill-hold is open, shipmill gate starts no Claude Code session for the repo (it reports HELD); a session already running is left to finish, and the gate names it so a person can stop it
- Why: A hold usually means an incident; an agent that triages, implements, or merges while one is open adds changes at the worst moment, and the stop switch should stop every automatic actor, not only releases (D-8)
- Applies to: src/shipmill/gate.py, shipmill-hold label
- Enforced by: tests/test_gate.py (with the implementing PR)
- Superseded by: D-13

## D-12: Whoever creates a worktree removes it

- Decided: 2026-10-05, in shipmill/shipmill#116
- Rule: Whoever creates a worktree removes it once its PR merges; once the creating session has exited, shipmill gate's prune owns it and removes only what the spec's checks prove landed
- Why: Sessions that exit before their PR merges leave worktrees and local branches no later pass touches, since each pass removes only what it created; one owner for the orphans, acting only on proof, collects them without risking unlanded work
- Applies to: src/shipmill/gate.py, skills/*/SKILL.md, worktrees
- Enforced by: review
- Superseded by: D-24

## D-13: A hold stops the gate from starting sessions, not from stopping a stuck one

- Decided: 2026-10-05, in shipmill/shipmill#119
- Rule: While an issue labelled shipmill-hold is open, shipmill gate starts no Claude Code session for the repo (it reports HELD); a session already running is left to finish, and the gate names it so a person can stop it. The one exception: a session that has waited on the user for [agents] max_wait_hours is stopped, held or not
- Why: A hold exists to stop automatic actors from adding changes; stopping a session that waits on a question adds none, and leaving it would keep the repo stalled after the hold closes
- Applies to: src/shipmill/gate.py, shipmill-hold label, [agents] max_wait_hours
- Enforced by: tests/test_gate.py (with the implementing PR)
- Supersedes: D-11
- Superseded by: D-15

## D-14: Agent sessions write as the App or not at all

- Decided: 2026-10-05, in shipmill/shipmill#137
- Rule: When [agents] app_id is set, shipmill gate starts a session only as that GitHub App, with a token limited to the gate's repo; any failure to set up the App's identity exits 2 instead of falling back to the host's gh login
- Why: A silent fallback would make agent work look like the maintainer's again, defeating the metrics and the reviews that rely on telling the two apart, and would hand the session the maintainer's full token
- Applies to: src/shipmill/gate.py, [agents] app_id, shipmill app-token
- Enforced by: tests/test_gate.py (with the implementing PR)

## D-15: A session waiting on the user is stopped after 15 minutes unless configured

- Decided: 2026-10-06, in shipmill/shipmill#147
- Rule: While an issue labelled shipmill-hold is open, shipmill gate starts no Claude Code session for the repo (it reports HELD); a session already running is left to finish, and the gate names it so a person can stop it. A session that has waited on the user for [agents] max_wait_minutes is stopped, held or not; the key counts minutes, defaults to 15, and 0 never stops one
- Why: The gate runs one session per repo, so a session waiting on a question stops triage, landing, and shipped notices for every issue; with no limit by default, one unanswered question stalled the repo for 10 hours. A stopped session keeps its conversation, so `claude attach <id>` still shows the question, and the next tick can start fresh work
- Applies to: src/shipmill/agents.py, src/shipmill/gate.py, shipmill-hold label, [agents] max_wait_minutes
- Enforced by: tests/test_gate_waiting.py, tests/test_config.py
- Supersedes: D-13

## D-16: Unattended agent sessions work only on trusted authors' items

- Decided: 2026-10-06, in shipmill/shipmill#148
- Rule: A shipmill gate session that nobody can watch ([agents] mode = "headless", and any later unattended mode) is started only for issues opened by an OWNER, MEMBER, or COLLABORATOR or by the gate's own App bot, and for pull requests whose head is in the repo; everything else waits for an interactive session
- Why: An unattended session reads issue text with the whole workspace in reach and is allowed git, gh, and uv run, which can each run code; the tool allowlist only keeps prompts from blocking it, so who opened the item is the control that keeps an outsider's text from steering it
- Applies to: src/shipmill/gate.py, skills/github-issue-triage/scripts/triage_state.py, skills/github-ship-watch/scripts/watch_state.py, [agents] mode
- Enforced by: tests/test_gate.py and the triage_state.py and watch_state.py tests (with the implementing PR)

## D-17: Headless gate sessions run as claude -p, tracked by their process

- Decided: 2026-10-06, in shipmill/shipmill#160
- Rule: In [agents] mode = "headless", shipmill gate starts each session with `claude -p`, never `claude --bg`, detached from the tick with its output in a log under the state directory, and decides whether it still runs from the recorded pid and process start time, not from `claude agents`; a headless session never reads as waiting on the user
- Why: The probe for #160 showed a `--bg` session reads `blocked` whenever its last reply asks for something, with no prompt pending, so a session that posts its question on GitHub would still hold the repo as WAITING until max_wait_minutes; `--bg` and `--print` refuse to combine, and a print session exits when its prompt is done, so it has no state in which it waits. The cost is `claude attach`: `claude --resume <id>` and the log replace it
- Applies to: src/shipmill/gate.py, src/shipmill/launchd.py, [agents] mode, gate.json
- Enforced by: tests/test_gate.py and tests/test_launchd.py (with the implementing PR)

## D-18: A Release run recovers an orphaned work branch

- Decided: 2026-10-06, in shipmill/shipmill#175
- Rule: When prepare finds the shipmill/vX.Y.Z work branch on origin and no queued or in-progress run of the same release workflow owns it, it deletes the branch and pushes its own; this needs actions: read on the caller's prepare job, and without that permission prepare keeps the stop, with a warning annotation and a step-summary line naming the branch, and the run stays green
- Why: A run cancelled before its cleanup job gets a runner can't clean up after itself, so recovery has to come from a later run; the permission is new for callers, so a caller that doesn't grant it keeps today's behaviour, visibly, instead of breaking
- Applies to: src/shipmill/land.py, src/shipmill/cli.py, .github/workflows/release.yml, shipmill init, skills/github-ship-watch/scripts/watch_state.py
- Enforced by: tests (with the implementing PR)

## D-19: A gate without an App is unfinished setup

- Decided: 2026-10-07, in shipmill/shipmill#204
- Rule: shipmill-setup sets [agents] app_id before it installs the gate's launchd job, and an [agents] prompt with no app_id reads as an action for a person in setup_state.py (AGENTS_NO_APP) and watch_state.py (GATE_NO_APP), never as done; the gate and launchd commands still run without one
- Why: Without an App a session's comments, PRs, and commits read as the maintainer's own, the maintainer can't approve its PRs, and GitHub doesn't notify them of its mentions; on romamo/treaty a gate went live that way unnoticed because the report counted it as done. Refusing in the gate itself would break gates already installed
- Applies to: skills/shipmill-setup/SKILL.md, skills/shipmill-setup/scripts/setup_state.py, skills/github-ship-watch/scripts/watch_state.py, [agents] app_id, shipmill status
- Enforced by: the setup_state.py and watch_state.py tests (with the implementing PR)
- Superseded by: D-98

## D-20: Setup writes [agents] mode explicitly

- Decided: 2026-10-07, in shipmill/shipmill#205
- Rule: shipmill-setup asks for [agents] mode every time it sets up the gate and writes the answer as mode = "interactive" or mode = "headless"; an [agents] prompt with no mode key reads as an action in setup_state.py (AGENTS_NO_MODE), while the config's default stays interactive
- Why: A setup that skipped the question installed an interactive gate on a machine nobody watches (romamo/treaty); the default keeps existing gates working, and the report makes the missing answer visible
- Applies to: skills/shipmill-setup/SKILL.md, skills/shipmill-setup/scripts/setup_state.py, [agents] mode
- Enforced by: the setup_state.py tests (with the implementing PR)

## D-21: Every gate session asks through the needs-decision protocol

- Decided: 2026-10-07, in shipmill/shipmill#206
- Rule: A shipmill gate session, interactive or headless, posts each question as a needs-decision marker comment with the needs-decision label before anything else; an interactive session also asks in the session, and when the answer comes there it removes the label and goes on; setup creates the needs-decision label whenever the config has an [agents] section
- Why: An interactive gate session nobody attached to improvised plain question comments without the marker or the label (romamo/treaty), so watch_state.py kept counting the items as work and the gate stuck in its UNCHANGED cooldown; a session can't tell whether anyone is attached, and posting first takes the item out of the gate's work at once. Switching to headless after a wait would need new gate behaviour to restart sessions
- Applies to: skills/github-issue-triage/references/needs-decision.md, skills/github-issue-triage/SKILL.md, skills/github-issue-resolve/SKILL.md, skills/github-pr-triage/SKILL.md, skills/shipmill-setup/scripts/setup_state.py, src/shipmill/gate.py, needs-decision label
- Enforced by: the setup_state.py and gate prompt tests (with the implementing PR)

## D-22: The gate updates its checkout's plugin once a day, only when the config allows it

- Decided: 2026-10-07, in shipmill/shipmill#233
- Rule: With [agents] plugin_update = true, shipmill gate checks at most once per 24 hours (the last check recorded under the repo's git directory) whether its checkout's project install of shipmill@shipmill is behind the latest release and, when it is, updates that install before it starts a session; a failed update is reported on the tick and the session still starts. The key defaults to false, and then the gate changes no install. Either way, shipmill status, doctor, and setup_state.py report a behind install in the repo's folder and in the gate's checkout as separate rows, each with a fix that works when run in that folder
- Why: Gate sessions ran a plugin install in tmp/shipmill-gate that was 0.25.0 while 0.32.1 was out, and the update status printed resolved to that nested install, so the repo's own install stayed stale and the line never cleared (romamo/treaty). A check before every session would cost a claude call per tick; a default of false keeps gates already installed from changing installs without a config change
- Applies to: src/shipmill/gate.py, src/shipmill/agents.py, src/shipmill/init.py, src/shipmill/doctor.py, skills/github-ship-watch/scripts/watch_state.py, skills/shipmill-setup/scripts/setup_state.py, [agents] plugin_update, shipmill status
- Enforced by: the gate, watch_state.py, and setup_state.py tests (with the implementing PR)
- Superseded by: D-23

## D-23: The gate updates every install keyed on its checkout, project or local scope

- Decided: 2026-10-08, in shipmill/shipmill#240
- Rule: With [agents] plugin_update = true, shipmill gate checks at most once per 24 hours (the last check recorded under the repo's git directory) whether any install of shipmill@shipmill keyed on its checkout, at project or local scope, is behind the latest release and, when one is, updates it before it starts a session; a failed update is reported on the tick and the session still starts. The key defaults to false, and then the gate changes no install. Either way, shipmill status, doctor, and setup_state.py report a behind install in the repo's folder and in the gate's checkout as separate rows, each with a fix that works when run in that folder
- Why: shipmill's own gate checkout holds a local-scope install (0.25.0) that D-22's project-only rule never updated, so its sessions kept old skills while the other gated repos, on project scope, got the latest; the maintainer chose to cover any install keyed on the checkout
- Applies to: src/shipmill/gate.py, src/shipmill/plugin.py, src/shipmill/agents.py, src/shipmill/doctor.py, skills/github-ship-watch/scripts/watch_state.py, skills/shipmill-setup/scripts/setup_state.py, [agents] plugin_update, shipmill status
- Enforced by: the gate and plugin tests (with the implementing PR)
- Supersedes: D-22
- Superseded by: D-35

## D-24: A worktree whose tip was a merged PR's head has landed

- Decided: 2026-10-08, in shipmill/shipmill#244
- Rule: Whoever creates a worktree removes it once its PR merges; once the creating session has exited, shipmill gate's prune owns it and removes only what the spec's checks prove landed, where a branch also counts as landed when its tip is, or was before a force-push, the head of a merged pull request on that branch; a commit made after that tip keeps the worktree
- Why: Review often rebases, amends, or drops part of a PR before a squash merge, so the worktree's own commit is in no merged history and its worktree read as not landed forever (treaty PR #75); the merged PR was that commit's review, so work dropped there has landed in effect, and a later commit still protects real unlanded work
- Applies to: src/shipmill/worktrees.py, src/shipmill/gate.py, skills/*/SKILL.md, worktrees, docs/specs/002-*
- Enforced by: the worktrees tests (with the implementing PR)
- Supersedes: D-12
- Superseded by: D-91

## D-25: A stable promotion folds its version's rc sections into one section

- Decided: 2026-10-08, in shipmill/shipmill#243
- Rule: When a stable release promotes an rc and the CHANGELOG holds sections for that version's rcs ([X.Y.ZrcN], newer than the last stable), the X.Y.Z section gets every entry of those sections plus Unreleased, merged under their headings, and the rc sections are removed; those sections count as pending, so a promotion never skips as nothing pending while they hold entries
- Why: A repo that moved to shipmill from a release bot that wrote rc sections had an empty Unreleased at every rc's base, so stable promotion skipped and 1.0.0 could not release (romamo/treaty); one stable section shows everything since the last stable, and the per-rc history stays in the rc tags and their GitHub releases
- Applies to: src/shipmill/planner.py, src/shipmill/changelog.py, src/shipmill/stamp.py, CHANGELOG, stable lane
- Enforced by: the planner and changelog tests (with the implementing PR)

## D-26: The stable fold drops an rc section's intro prose

- Decided: 2026-10-08, in shipmill/shipmill#283
- Rule: When a stable release folds its rc sections (D-25), prose that sits before the first '### ' heading of an rc section is dropped; any other text outside an entry (between entries, a '#### ' heading, a numbered list) still fails the fold
- Why: An intro line describes that rc, not the stable release, and earlier release bots wrote one per rc (treaty has 36); text anywhere else may be part of an entry, and the fold removes the section, so it must fail rather than vanish
- Applies to: src/shipmill/changelog.py, the stable fold
- Enforced by: review

## D-27: A revision older than the fragments folder has no fragments

- Decided: 2026-10-08, in shipmill/shipmill#291
- Rule: When shipmill reads fragments at a revision whose tree has no fragments folder and whose own config doesn't set [changelog] fragments, it counts no fragments there; the current revision, and any revision whose config sets the key, still exit 2 naming a missing folder (S-013-2)
- Why: A repo that turns fragments on mid-cycle must still promote an rc cut before the folder existed and run notes against an older tag; a revision that itself asked for fragments and lacks the folder is still a mistake that must fail
- Applies to: src/shipmill/fragments.py, src/shipmill/planner.py, src/shipmill/propose.py, src/shipmill/stamp.py, changelog fragments
- Enforced by: review

## D-28: A stable promotion skips when the CI workflows changed since its rc

- Decided: 2026-10-09, in shipmill/shipmill#317
- Rule: When .github/workflows/ differs between the rc tag a stable lane would promote and the run's base, the stable lane skips with a reason naming the rc and the changed CI, and the same run plans the next lane (rc), so the next rc carries the new CI and soaks before it is promoted
- Why: A local reusable workflow resolves at the commit that started the run, so a promotion's CI is main's while its tree is the rc's; a CI change that pairs with code fails every promotion of an older rc and, retried hourly, starves rc. Restarting the soak was chosen over promoting without a fresh CI run
- Applies to: src/shipmill/planner.py, release lanes, stable promotion
- Enforced by: review

## D-29: A trusted marker comment confirms a close

- Decided: 2026-10-10, in shipmill/shipmill#332
- Rule: A closed issue stops reading SUSPECT_CLOSE once a comment posted after its last close has `<!-- shipmill:close-confirmed -->` as its first line and comes from an OWNER, MEMBER, or COLLABORATOR or from the `--bot-login` App; an outsider's marker never counts, and a reopen and a new close re-arm it
- Why: A correct close with no merged closer had no way to say so, and the gate started a session for it every retry_hours; a marker carries its reason in the comment and counts only from the authors D-16 trusts, where a label would carry no reason, could be added by anyone with triage rights, and would survive a reopen
- Applies to: skills/github-issue-triage/scripts/triage_state.py, skills/github-ship-watch/scripts/watch_state.py, SUSPECT_CLOSE, comment markers
- Enforced by: the triage_state.py tests (with the implementing PR)

## D-30: An unattended gate trusts shipmill's own upgrade issues

- Decided: 2026-10-10, in shipmill/shipmill#314
- Rule: Extending D-16, an unattended gate session also takes up an issue authored by `github-actions[bot]` when it carries both the `shipmill-upgrade` label and a first line `<!-- shipmill-upgrade: <id> <version> -->` marker; any other `github-actions[bot]` issue stays untrusted
- Why: Only a workflow running in the repo can author as github-actions[bot], and the label plus marker narrow that to shipmill's own config-upgrade proposals; without this a headless gate never asked the upgrade question (S-014-10), and answered upgrades had to be applied by hand. Merging still waits on the maintainer's accepting answer (S-014-13)
- Applies to: skills/github-issue-triage/scripts/triage_state.py, skills/github-ship-watch/scripts/watch_state.py, src/shipmill/gate.py, --trusted-only, [agents] mode
- Enforced by: the triage_state.py and watch_state.py tests (with the implementing PR)

## D-31: shipmill decides and verifies a rollout; the platform executes it

- Decided: 2026-10-16, in shipmill/shipmill#370
- Rule: shipmill owns the policy of a rollout: when a release is promoted to the next lane, environment, or ring, which signals count as ready or bad (health, bake, a dependent's CI, an eval, a person's answer), what holds it (blockers, freezes, needs-decision), when to roll back, and the record of each of those decisions. Executing it belongs to the deploy platform, reached through the repo's own workflows: shifting traffic or canary percentages, feature flags, a store's phased release, redeploying the previous tag, and updating a consumer's dependency. shipmill grows adapters that start that execution and read its signals, never its own traffic, flag, or dependency-update machinery. The one delivery shipmill performs itself is moving its own references, such as a floating major tag, since no platform owns those
- Why: shipmill already never deploys: `land` starts the repo's deploy workflow on the tag, and `operate` reads health, bakes, and decides a rollback. Writing the line down keeps the policy across lanes, environments, and holds in one place while each platform keeps the mechanics it does better, and stops scope from drifting into a rollout engine. A floating tag is the exception because moving it is the release reaching every consumer at once, so its promotion has to be shipmill's decision
- Applies to: src/shipmill/operate.py, src/shipmill/land.py, [environments], move-major-tag.yml, new rollout, canary, flag, or ring features
- Enforced by: review

## D-32: Without goals there is no roadmap plan; a milestone is the maintainer's list

- Decided: 2026-10-17, in shipmill/shipmill#376
- Rule: shipmill drops the roadmap plan: product-intake no longer proposes, ranks, or creates milestones, and `roadmap_state.py`, `src/shipmill/roadmap.py`, and the `[roadmap]` section go. A milestone stays as the maintainer's own list of what a version must hold, and `milestone = true` keeps making a lane due by it. The work-in-progress limit triage reads moves from `[roadmap] wip` to `[agents] wip`. `[roadmap]` is deprecated before it is removed: for one minor release the policy accepts it, `doctor` warns and names `[agents] wip`, and the next minor refuses it. Product intake keeps grouping requests into opportunities and handing accepted ones to triage
- Why: The plan ranked opportunities by evidence per load, so with no product goals above it a milestone followed the loudest requests, not a goal; no repo used it, while a manual milestone holds a real release (a 1.0.0). Planning comes back with a goals layer, which is out of scope for now; removing the code keeps agents from reading and acting on a plan that has no basis. The WIP limit governs agents' work in the delivery loop, so it outlives the roadmap
- Applies to: skills/product-intake/SKILL.md, skills/product-intake/scripts/roadmap_state.py, src/shipmill/roadmap.py, src/shipmill/policy.py, src/shipmill/doctor.py, skills/github-issue-triage/references/spec-gate.md, skills/github-issue-triage/scripts/triage_state.py, docs/release-lanes.md, docs/flow.md, [roadmap], [agents] wip, milestones
- Enforced by: review

## D-33: Land a pull request with a squash, and the base of a stack with a merge commit

- Decided: 2026-10-17, in shipmill/shipmill#378
- Rule: github-pr-triage merges a pull request with a squash merge, and a pull request another open pull request is stacked on with a merge commit; where the repo's settings don't allow a squash merge, it uses a merge commit. It never rebase-merges. The choice no longer follows "the repo's history"
- Why: The repo allows all three methods and its history mixes squash and merge commits, so "match the repo's history" left each session to choose: on 2026-10-16 a squash of a stack's base meant the child had to be rebased and force-pushed by hand. A squash keeps main one commit per pull request, which is how a reader and a revert see it; a merge commit keeps a stack's base SHAs, so its child retargets and rebases clean; a rebase merge rewrites SHAs and gives neither
- Applies to: skills/github-pr-triage/SKILL.md, skills/github-pr-triage/references/landing.md (Merge style), gh pr merge
- Enforced by: review
- Superseded by: D-96

## D-34: Agents work toward the product's written direction

- Decided: 2026-10-18, in shipmill/shipmill#382
- Rule: A repo whose agents implement (its config has `[agents]`) keeps its direction in `docs/product.md`, in a fixed structure code parses: mission, then users, goals, non-goals, and quality bar as items with ids (`U-n`, `G-n`, `N-n`, `Q-n`); a section that outgrows a page moves to `docs/product/` behind a link. Only the maintainer changes it. Triage, product intake, specs, implementers' plans, and reviews read the parts they need: new behaviour names the goal it serves or is postponed, a non-goal is won't fix, and a pull request carries its plan. `REVIEW.md` at the root, shared with Claude's Code Review, is the repo's optional review rubric: free sections for people and the model, and structured ones (Important rules with `I-n` ids, the nit cap, protected globs) that code extracts (spec 024). A repo where shipmill only cuts releases needs none. This replaces the earlier view that a goals page is needed only by the features that ask for one
- Why: Without a written direction the loop closes tasks correctly and can still take the product where nobody chose: triage judges each issue alone, intake ranks by volume, review checks a diff against its issue. D-32 removed the roadmap plan for lack of goals and said planning comes back with a goals layer; one structured file is the cheapest layer every agent can read and code can check, ids make a reference to a goal verifiable, and the maintainer reviews it like code
- Applies to: docs/product.md, docs/product/, REVIEW.md, docs/specs/, src/shipmill/product.py, src/shipmill/doctor.py, skills/github-issue-triage/SKILL.md, skills/github-issue-triage/references/triage-rubric.md, skills/github-issue-triage/scripts/specs.py, skills/product-intake/SKILL.md, skills/github-issue-resolve/SKILL.md, skills/github-pr-triage/references/reviewer-brief.md, skills/github-pr-triage/scripts/pr_gate.py, skills/shipmill-setup/SKILL.md, [agents]
- Enforced by: review, until spec 024 is built

## D-35: The gate starts no session on skills older than the latest release

- Decided: 2026-10-18, in shipmill/shipmill#417
- Rule: Before it starts a session, shipmill gate reads the shipmill@shipmill version a session in its checkout would load, at any scope (user scope included), and when that version is older than the latest release it starts no session: the tick reports the stale install, its scope, and the command that updates it, and the gate starts sessions again once the install is current. With [agents] plugin_update = true it still first updates the installs keyed on its checkout once a day, as D-23 says; shipmill status and doctor report the version a session would load against the latest release
- Why: Unattended sessions ran older skills than the repo (a 0.25.0 local install the update never reached, then a 0.48.0 user-scope install whose watch_state.py exits 2 on this repo), and Claude Code offers no way to update an install by its folder; the maintainer chose a paused gate over old skills doing unattended work
- Applies to: src/shipmill/gate.py, src/shipmill/plugin.py, src/shipmill/agents.py, src/shipmill/doctor.py, skills/github-ship-watch/scripts/watch_state.py, skills/shipmill-setup/scripts/setup_state.py, [agents] plugin_update, shipmill status
- Enforced by: the gate and plugin tests (with the implementing PR)
- Supersedes: D-23
- Superseded by: D-43

## D-36: Delivery rules that guard irreversible writes are enforced by plugin hooks in repos with [agents]

- Decided: 2026-10-18, in shipmill/shipmill#433
- Rule: In a repo whose .github/shipmill.toml has an [agents] section, the shipmill plugin's PreToolUse hook refuses, with exit 2 and the command to run instead: a gh write while [agents] app_id is set unless it runs as shipmill gh (an inline GH_TOKEN=$T gh is refused too, since an empty $T falls back to the maintainer's login; shipmill gh is the way to write), a push to the default branch unless [hooks] default_branch = false, a rebase merge, a force push without --force-with-lease=<ref>:<sha>, and a cp, mv, or rsync of a [hooks] private path out of the repo; the app-writes, rebase-merge, and force-push rules have no switch, and no session can turn a rule off for itself. A headless gate whose hook self-test fails starts no session (spec 026)
- Why: Skills are advice an agent can miss, and these mistakes are writes nobody can take back: a write attributed to the maintainer, an unreviewed change on main, a rewritten history, a private file in a public repo. A hook refuses them before they happen; the maintainer chose refusal over report-only, and a paused headless gate over unattended sessions without the hooks, as D-35 chose for stale skills
- Applies to: hooks/hooks.json, hooks/delivery.py, src/shipmill/policy.py, src/shipmill/doctor.py, src/shipmill/gate.py, skills/github-pr-triage/SKILL.md, skills/github-pr-triage/references/landing.md, skills/shipmill-setup/SKILL.md, [hooks], [agents] app_id, shipmill gh
- Enforced by: tests/test_delivery_hooks.py and the doctor and gate tests (with the implementing PR)
- Superseded by: D-40

## D-37: A change to the agents' instructions lands only when the evals don't regress

- Decided: 2026-10-18, in shipmill/shipmill#380
- Rule: A pull request that touches the agents' instructions (`skills/**`, `.claude-plugin/**`, `evals/**`, or the gate's session paragraphs in `src/shipmill/gate.py`) lands only on a green `evals` check: `shipmill evals compare` against the default branch's latest run finds no drop in the suite pass rate beyond 0.05, no case that passed 3 of 3 there passing at most 1 of 3, and no new or changed case passing fewer than 2 of 3 (spec 025). A fork's pull request runs its evals only when the maintainer dispatches them, and lands only after that run is green
- Why: The scripts' tests never covered the judgment a skill's prose asks for, so a rewording could turn a verdict, drop a review finding, or make a headless session guess, and that showed only as a bad verdict or merge in a real repo; a gate on real cases from shipmill's history catches it before it lands, and a fork's change runs the repository's scaffold and the API key, so it waits for the maintainer as unattended work does (D-16)
- Applies to: skills/**, .claude-plugin/**, evals/**, src/shipmill/gate.py, src/shipmill/evals.py, .github/workflows/evals.yml, skills/github-pr-triage/SKILL.md
- Enforced by: the evals check in .github/workflows/evals.yml, once spec 025 is built; review until then

## D-38: An accepted goal plan may create the milestone it names

- Decided: 2026-10-18, in shipmill/shipmill#430
- Rule: When the maintainer accepts a goal plan whose Milestone section names a title, product intake puts the plan's filed and existing items of this repository in that milestone and creates it when it doesn't exist; a plan naming `none` touches no milestone, and intake still never proposes, ranks, or creates a milestone on its own. This refines D-32: a milestone stays the maintainer's list, and accepting a plan that names one is the maintainer adding to it
- Why: A plan is how the maintainer chooses the work that completes a goal, and the milestone is what makes a lane wait until that goal is built (spec 022); asking the maintainer to create it by hand before every accept adds a step that carries no decision the accept didn't already make
- Applies to: skills/product-intake/SKILL.md, skills/product-intake/references/plan.md, skills/product-intake/scripts/intake_state.py, milestones
- Enforced by: review, until spec 028 is built

## D-39: Stable releases every green batch; a breaking change waits for the maintainer; a soak only when something is observed

- Decided: 2026-10-18, in shipmill/shipmill#451
- Rule: A stable lane releases every batch of merges whose CI passed on the release commit, with no time soak: min_soak_days is deprecated for one minor release and then refused (spec 029); a stable candidate whose pending entries bump the major part (before 1.0 too) is never released by a trigger, only proposed, and releases when a person starts the stable lane by hand; a pre-release lane is kept where people try a change first, and a soak is added only when something is observed during it, such as an environment's health over bake_minutes
- Why: A time soak with nobody running the rc and no telemetry read (treaty, cloudfall: promote_from = 'rc', min_soak_days = 3) caught no defect and only added lead time; proof belongs before the merge (CI, agent review, evals, hooks, protected areas) and recovery after it (fix-forward, yank, rollback). A breaking change is the one release a person must choose, so it waits for a hand start an App can't make. A signal-based soak was considered and rejected; consumer cooldown is the consumer's tool; a milestone is a scope decision and stays
- Applies to: src/shipmill/planner.py, src/shipmill/policy.py, src/shipmill/init.py, src/shipmill/upgrades.py, src/shipmill/propose.py, src/shipmill/doctor.py, docs/release-lanes.md, docs/product.md, skills/shipmill-setup/SKILL.md, stable lane, min_soak_days, promote_from, release lanes
- Enforced by: review, until spec 029 is built

## D-40: A delivery hook that can't start lets the command run, with a warning

- Decided: 2026-10-18, in shipmill/shipmill#458
- Rule: In a repo whose .github/shipmill.toml has an [agents] section, the shipmill plugin's PreToolUse hook refuses, with exit 2 and the command to run instead: a gh write while [agents] app_id is set unless it runs as shipmill gh (an inline GH_TOKEN=$T gh is refused too, since an empty $T falls back to the maintainer's login; shipmill gh is the way to write), a push to the default branch unless [hooks] default_branch = false, a rebase merge, a force push without --force-with-lease=<ref>:<sha>, and a cp, mv, or rsync of a [hooks] private path out of the repo; the app-writes, rebase-merge, and force-push rules have no switch, and no session can turn a rule off for itself. Only hooks/delivery.py's own refusal exits 2: when the hook can't start the script (uv missing, no Python 3.11 or newer that uv can find or install, the script missing), it exits 1 with one stderr line naming shipmill doctor, and the command runs unchecked. shipmill doctor FAILs on that case, and a headless gate whose hook self-test fails starts no session (spec 026)
- Why: Exit 2 from uv itself (offline, or python-downloads = never) read as a refusal of every shell command, so a person's session offline stalled until a Python 3.11 was installed; the maintainer chose fail-open with a warning, since doctor and the headless gate's self-test still catch the case, so only a person's session ever runs unchecked
- Applies to: hooks/hooks.json, hooks/delivery.py, src/shipmill/policy.py, src/shipmill/doctor.py, src/shipmill/gate.py, skills/github-pr-triage/SKILL.md, skills/github-pr-triage/references/landing.md, skills/shipmill-setup/SKILL.md, [hooks], [agents] app_id, shipmill gh
- Enforced by: tests/test_delivery_hooks.py and the doctor and gate tests (with the implementing PR)
- Supersedes: D-36
- Superseded by: D-54

## D-41: An environment hears of the fixes since the release it ran before

- Decided: 2026-10-19, in shipmill/shipmill#434
- Rule: An environment's deployment notice (S-021-4) tells the closed issues fixed from the release tag of the newest earlier successful deployment there (else the release tag just below) up to the deployed tag, so fixes released before an environment's first deployment are never told for it; an environment may not be named pre-release or stable, the notice stages' names (shipped.py --environment exits 2)
- Why: Read literally, S-021-4 would tell every closed issue the project ever fixed on the first deployment to a new environment, flooding old threads; the maintainer (@romamo, on #434) chose the range, whose cost is that fixes released before an environment's first deployment are never told for it. An environment named like a notice stage would read as told by the release notices, so the name is refused
- Applies to: skills/github-pr-triage/scripts/shipped.py, skills/github-ship-watch/scripts/watch_state.py, docs/specs/021-requester-ring.md
- Enforced by: tests/test_shipped.py and tests/test_ship_watch.py (S-021-4)
- Superseded by: D-69

## D-42: A client repo's own docs are the maintainer's

- Decided: 2026-10-20, in shipmill/shipmill#496
- Rule: shipmill never writes to, appends to, or drafts text for a client repo's own docs (README.md, CONTRIBUTING.md, CLAUDE.md, AGENTS.md, and the like): not in shipmill-setup, init, upgrades, or any agent session. It may read them, for check commands and repo rules, and report what it found as file and line, leaving the change to the maintainer. Files in folders shipmill owns, such as changelog.d/README.md, are not client docs
- Why: Those files speak for the maintainer to their contributors; text shipmill writes there reads as the maintainer's and goes stale when shipmill changes. Set by @romamo in chat, relayed in #496 and #495
- Applies to: skills/shipmill-setup, src/shipmill/init.py, src/shipmill/upgrades.py, docs/install.md
- Enforced by: Review; setup_state.py reports such lines without fixing them

## D-43: The plugin pins its release; the gate loads the latest release per session and never pauses on a stale install

- Decided: 2026-10-19, in shipmill/shipmill#477
- Rule: Skills, their scripts, and the plugin's hooks run the CLI as `uvx shipmill==<version>`, the version in the plugin's own .claude-plugin/plugin.json, from PyPI, never from the @v0 tag's source or a bare shipmill on PATH; the @v0 tag may stay for outside users. The marketplace entry names the release tag, moved by the release workflow together with plugin.json, so the marketplace never serves unreleased commits, and its ref is the latest release every comparison uses. .github/shipmill.toml may set `requires = ">=X.Y"`; a CLI or script that doesn't meet it exits 2 saying which version to update to and the command. Before each session shipmill gate reads the latest version from the marketplace, materializes it once into an immutable cache (~/.cache/shipmill/plugin/<version>/, written to a temporary folder and renamed), and starts the session with --plugin-dir on that folder and settings that disable shipmill@shipmill; it changes no install, a running session keeps its folder, and a new release is picked up on the next tick. doctor, status, and the tick report each install at user, project, or local scope that lags the latest release, an install keyed on a gate checkout that no session loads, the gate's own CLI when it lags, and a config whose requires isn't met, each with its fix, plus one desktop notification per release under notify = true; only a failed materialization of the needed version, with no usable cached version, stops the gate's sessions. [agents] plugin_update is deprecated for one minor release and ignored, then refused (spec 031)
- Why: Every release paused every gate on a host until the maintainer updated the user-scope install by hand (four releases on 2026-10-18 left four gates paused overnight), and plugin_update reported success while an install keyed on a worktree checkout never moved (#485). The pause treated drift between the plugin a session loads, the CLI it runs from @v0 or PATH, and a marketplace serving main; pinning the CLI to the plugin's version, serving releases only, and loading the release per session removes the drift instead of pausing on it
- Applies to: src/shipmill/gate.py, src/shipmill/plugin.py, src/shipmill/agents.py, src/shipmill/doctor.py, src/shipmill/status.py, src/shipmill/policy.py, src/shipmill/launchd.py, src/shipmill/init.py, src/shipmill/upgrades.py, src/shipmill/__init__.py, .claude-plugin/marketplace.json, .claude-plugin/plugin.json, .github/shipmill.toml, hooks/delivery.py, skills/*/SKILL.md, skills/github-ship-watch/scripts/watch_state.py, skills/shipmill-setup/scripts/setup_state.py, skills/github-pr-triage/scripts/shipped.py, [agents] plugin_update, requires, shipmill status
- Enforced by: review, until spec 031 is built
- Supersedes: D-35
- Superseded by: D-44

## D-44: Gate sessions load the plugin installed from the marketplace; shipmill keeps no copy of it

- Decided: 2026-10-21, in shipmill/shipmill#564
- Rule: As D-43, save how a gate session gets the plugin: the gate starts its sessions with the install of shipmill@shipmill that applies to its checkout, as any session on the host does, with no --plugin-dir, no shipmill-owned cache of plugin versions, and no change to enabledPlugins; it never updates an install. Skills, their scripts, and the plugin's hooks run the CLI as `uvx shipmill==<version>`, the version in the plugin's own .claude-plugin/plugin.json; the marketplace entry names the release tag and its ref is the latest release every comparison uses; .github/shipmill.toml may set `requires`. doctor, status, and the tick report each install that lags the latest release, an install keyed on a gate checkout that no session loads, the gate's own CLI when it lags, and a config whose requires isn't met, each with its fix, plus one desktop notification per release under notify = true. The one plugin check that holds a session is PyPI answering 404 for the version sessions load: the tick starts none and reports that version waits for PyPI. [agents] plugin_update is deprecated for one minor release and ignored, then refused (spec 031)
- Why: Once the plugin pins its CLI (#548, v0.58.0), a lagging install is an older release consistent with itself, so the drift D-43 removed no longer needs a second delivery path. The marketplace stays the single registry and the single way the plugin reaches a host, and Claude Code already keeps its own copy of each installed version; a shipmill cache of the same tags added a mechanism without a need
- Applies to: src/shipmill/gate.py, src/shipmill/plugin.py, src/shipmill/agents.py, src/shipmill/doctor.py, src/shipmill/status.py, src/shipmill/policy.py, src/shipmill/launchd.py, src/shipmill/init.py, src/shipmill/upgrades.py, src/shipmill/__init__.py, .claude-plugin/marketplace.json, .claude-plugin/plugin.json, .github/shipmill.toml, hooks/delivery.py, skills/*/SKILL.md, skills/github-ship-watch/scripts/watch_state.py, skills/shipmill-setup/scripts/setup_state.py, skills/github-pr-triage/scripts/shipped.py, [agents] plugin_update, requires, shipmill status
- Enforced by: review, until spec 031 is built
- Supersedes: D-43
- Superseded by: D-50

## D-45: The product's manager owns work across repos; a component's session stays in its repo

- Decided: 2026-10-24, in shipmill/shipmill#338
- Rule: A component repo's gate session reads and writes only its own repo (D-14, unchanged), plus the docs/product.md of its product's home repo (D-46); an item there waits only on items in the same repo. Work across repos belongs to the manager: the gate session of the product's home repo, which gets a second App token over the product's repos with contents, issues, and pull requests read and issues write. With it the manager reads the product's code and items, files and links issues in the component repos, and closes the stand-ins it watches, never changing files, pushing, creating a branch, opening a pull request, or merging outside the home repo. A cross-repo dependency in a repo with a manager is a local stand-in: a report labelled upstream, which an agent files in its own repo for a fault it traced to another module (how to reproduce it, the object it touches, and the suspected place in the code when it found one), or a stand-in for a dependency on another repo's work. The manager routes it to the owning repos as its children, and closes it, with a summary of what changed, once they close (as not planned when they won't be done). Without a manager the stand-in waits for the maintainer. This refines D-14
- Why: Chains across repos (spec 017) read an upstream item's state, but the App's token covers only the gate's repo, so an upstream in another private repo reads UNREADABLE and the chain stalls; and an agent that finds a bug in another repo's module has nowhere to put it. Which repos own a fault is a question of the whole product, often answered by several repos at once, and a coding agent usually can't run another repo's services, so it reports what it saw and the manager routes it. Keeping every cross-repo read and write in one role gives one token beyond a single repo instead of one per component, keeps other repos' text out of component sessions, and brings everything an agent needs to resume, the stand-in's closing summary, into its own repo. The cost is one manager tick per cross-repo step
- Applies to: src/shipmill/app.py, src/shipmill/gate.py, shipmill app-token, shipmill gh, skills/github-issue-triage/scripts/chains.py, skills/github-issue-triage/scripts/triage_state.py, skills/github-issue-triage/references/comments.md, skills/github-issue-resolve/SKILL.md, [agents] app_id, upstream label, home repo
- Enforced by: the tokens' permissions (a component's token covers its own repo; the manager's has no contents or pull requests write); review for the stand-in rules, until the implementing PR adds tests
- Superseded by: D-47

## D-46: A plan across repos lives in the product's home repo and reaches the others through a trusted marker

- Decided: 2026-10-24, in shipmill/shipmill#338
- Rule: A plan for a product that spans repos, with its stand-in issues and milestone, lives in the product's home repo: the repo whose docs/product.md describes the product as a whole, whether or not it holds code. Each component repo keeps its own docs/product.md for its own scope (D-34). Once the maintainer accepts the plan, they post a trusted marker that names each repo's items, and each repo's own session takes up its part, the way D-29's marker confirms a close; no session writes the plan's items into another repo
- Why: A plan is the maintainer's choice of work, so its items reach another repo only with the maintainer's word there; the manager's issue rights of D-45 route a bug report, a fact the owning repos' triage weighs, not accepted work. Filing each repo's items by hand in a session the maintainer starts would add a manual step to every plan; a trusted marker carries the maintainer's accept to each repo without letting one repo's text steer another's session (D-16)
- Applies to: skills/product-intake/*, docs/design/product-layer.md, docs/product.md, plans across repos, milestones
- Enforced by: review

## D-47: The product's coordinator owns delivery across repos and never plans the product; a component's session stays in its repo

- Decided: 2026-10-24, in shipmill/shipmill#580
- Rule: A component repo's gate session reads and writes only its own repo (D-14, unchanged), plus the docs/product.md of its product's home repo (D-46); an item there waits only on items in the same repo. Delivery across repos belongs to the coordinator, the role D-45 and D-46 called the manager: the gate session of the product's home repo, which gets a second App token over the product's repos with contents, issues, and pull requests read and issues write. With it the coordinator reads the product's code and items, files and links issues in the component repos, and closes the stand-ins it watches, never changing files, pushing, creating a branch, opening a pull request, or merging outside the home repo. A cross-repo dependency in a repo with a coordinator is a local stand-in: a report labelled upstream, which an agent files in its own repo for a fault it traced to another module (how to reproduce it, the object it touches, and the suspected place in the code when it found one), or a stand-in for a dependency on another repo's work. The coordinator routes it to the owning repos as its children, and closes it, with a summary of what changed, once they close (as not planned when they won't be done). It also builds the maintainer's queue across the product's repos. It coordinates delivery only: it never plans the product, sets priorities, or decides what to build, which stay with the maintainer and with whatever the product keeps outside shipmill for strategy, support, and operations. Without a coordinator the stand-in waits for the maintainer. This refines D-14
- Why: D-45's name, manager, promised product management, which shipmill's direction leaves out for now (N-4) and the maintainer narrowed shipmill to the delivery loop on 2026-10-17. What a product spanning repos needs from shipmill is delivery: dependencies that release across repos, faults routed to the repos that own them, and one queue (G-1, G-4). Planning a product across repos stays on hold (#338). The rest of D-45 holds unchanged: one role with a token beyond a single repo instead of one per component, other repos' text kept out of component sessions, and everything an agent needs to resume brought into its own repo, at the cost of one coordinator tick per cross-repo step
- Applies to: src/shipmill/app.py, src/shipmill/gate.py, shipmill app-token, shipmill gh, skills/github-issue-triage/scripts/chains.py, skills/github-issue-triage/scripts/triage_state.py, skills/github-issue-triage/references/comments.md, skills/github-issue-resolve/SKILL.md, docs/design/product-layer.md, [agents] app_id, upstream label, home repo, coordinator
- Enforced by: the tokens' permissions (a component's token covers its own repo; the coordinator's has no contents or pull requests write); review for the stand-in rules and the coordinator's scope, until the implementing PR adds tests
- Supersedes: D-45
- Superseded by: D-84

## D-48: Agents decide by a written decision policy: act, notify, ask, or never per zone

- Decided: 2026-10-19, in shipmill/shipmill#486
- Rule: Each decision an agent meets falls in a zone of spec 030, and the zone's level in .github/shipmill.toml [decisions] (defaults and floors in spec 030) says what the agent does: act (decide), notify (decide, post a decided marker and the decided label, keep working; a trusted veto within veto_hours, default 24, reverts it or opens a follow-up), ask (the needs-decision protocol), never (prepare the change and hand it to the maintainer, who takes the step by hand even after a yes in chat). direction defaults to never with floor ask; decision-policy is fixed at never; scope, rule-departure, and unknown never go below ask; security never below notify. Levels are read from the base branch, never from the pull request. A notify pull request merges without waiting for its window. [autonomy] stays as it is and is shown mapped beside the zones. A rule an agent sets at notify is recorded as a D-n with a Zone line, which a veto supersedes
- Why: Decision rights were scattered over [autonomy], the needs-decision protocol, the design and spec gates, pr_gate's D-34 check, and the hooks, so agents asked whenever unsure: on 2026-10-18 the maintainer settled nine questions, all by taking the agent's recommendation. Reversibility sets the level: one-way doors stay the maintainer's (N-3), two-way doors are decided and reported, and the retro's veto counts move a zone's level, always by the maintainer's edit
- Applies to: src/shipmill/policy.py, src/shipmill/decide.py, src/shipmill/app_gh.py, skills/github-pr-triage/scripts/pr_gate.py, skills/github-issue-triage/references/needs-decision.md, skills/github-issue-triage/scripts/triage_state.py, skills/github-ship-watch/scripts/watch_state.py, skills/github-ship-watch/scripts/retro.py, [decisions], decided label
- Enforced by: review, until spec 030 is built

## D-49: A spec pull request is approved by the maintainer's merge or by a trusted answer that takes every recommendation

- Decided: 2026-10-25, in shipmill/shipmill#547
- Rule: A spec pull request is approved either by the maintainer's merge or by a trusted answer to its needs-decision question that takes every recommendation unchanged, read by the reply rules needs-decision already uses: a comment by an OWNER, MEMBER, or COLLABORATOR other than the App, or a relayed `Decision by @<login>` naming the maintainer. After such an answer github-pr-triage rebases the spec pull request, renumbering a `D-n` it claims when needed, and lands it once it is mergeable and every check is green; the maintainer may still merge by hand. An answer that changes a recommendation revises the spec in the pull request and asks again. A pull request that edits `docs/product.md` stays merged by the maintainer only (D-34). This refines D-5: a spec still merges before its build starts, and an accepting answer is now enough to merge it
- Why: The answer already records the approval on GitHub, where anyone can read it; a second, mechanical merge only delays the build: #487 waited five days after its answer for the maintainer's merge
- Applies to: skills/github-issue-triage/references/spec-gate.md, skills/github-issue-triage/references/needs-decision.md, skills/github-issue-triage/references/comments.md, skills/github-pr-triage/SKILL.md, docs/specs
- Enforced by: review, and an eval case under evals/ once #547 is built

## D-50: A release publishes before it moves its references

- Decided: 2026-10-25, in shipmill/shipmill#598
- Rule: As D-44, save when the marketplace entry's ref moves: a release publishes before it moves its references. `land` pushes the tag, dispatches publish.yml, waits for that run to succeed and for PyPI to serve the version, and only then dispatches move-major-tag.yml; the marketplace entry's ref is no longer written in the release commit but moves to the release tag in that same step, after publish. So @v0, the marketplace ref, and every comparison that reads it only ever name a version PyPI serves, and a publish that fails leaves @v0 and the ref on the previous release. Everything else in D-44 holds: a gate session loads the install of shipmill@shipmill that applies to its checkout, with no --plugin-dir, no shipmill-owned cache, and no change to enabledPlugins, and never updates an install; skills, their scripts, and the plugin's hooks run the CLI as `uvx shipmill==<version>`, the version in .claude-plugin/plugin.json; .github/shipmill.toml may set `requires`; doctor, status, and the tick report lagging installs, a gate checkout's unused install, the gate's own lagging CLI, and an unmet requires, each with its fix, plus one desktop notification per release under notify = true; the one plugin check that holds a session is PyPI answering 404 for the version sessions load; [agents] plugin_update is deprecated for one minor release and ignored, then refused (spec 031)
- Why: On 2026-10-24 v0.66.0 was tagged at 17:13:45 and served by PyPI at 17:18:16, and a session that loaded the plugin in that window ran `uvx shipmill==0.66.0` against a PyPI without it; #597 made the window survivable, and this closes it. Moving its own references is the one delivery shipmill performs itself (D-31), so it is shipmill's to order after the publish it depends on
- Applies to: src/shipmill/land.py, .github/workflows/land.yml, .github/workflows/move-major-tag.yml, .github/workflows/publish.yml, .claude-plugin/marketplace.json, src/shipmill/operate.py, [environments], move-major-tag.yml, src/shipmill/gate.py, src/shipmill/plugin.py, src/shipmill/agents.py, src/shipmill/doctor.py, src/shipmill/status.py, src/shipmill/policy.py, src/shipmill/launchd.py, src/shipmill/init.py, src/shipmill/upgrades.py, src/shipmill/__init__.py, .claude-plugin/plugin.json, .github/shipmill.toml, hooks/delivery.py, skills/*/SKILL.md, skills/github-ship-watch/scripts/watch_state.py, skills/shipmill-setup/scripts/setup_state.py, skills/github-pr-triage/scripts/shipped.py, [agents] plugin_update, requires, shipmill status
- Enforced by: review, until #598 is built
- Supersedes: D-44

## D-51: Agent stages have [autonomy] levels: triage and fix act, land proposes by default

- Decided: 2026-10-26, in shipmill/shipmill#656
- Rule: [autonomy] in .github/shipmill.toml sets triage, fix, and land, the stages agent sessions run, to observe, propose, or act, with the same error shape as release: any other value, a non-string included, exits 2 naming the key and the levels. An absent key takes its default: triage act, fix act, land propose. An open shipmill-hold issue turns each of them from act into propose and leaves observe and propose as they are, as it does for release, deploy, and rollback. The CI stages (release, deploy, rollback, intake, upgrade) keep their keys, defaults, and hold behaviour unchanged (D-7, D-8, D-10); each stage's level is a ceiling over the zones of [decisions] (D-48)
- Why: How far a gate session goes was set by the free words of [agents] prompt, which nothing checks, while the release side had a checked enum; one model answers 'how far does shipmill go by itself' for the whole pipeline (spec 040). The defaults keep what shipmill-setup recommends today: a verdict and a pull request are reversible, a merge waits for a person
- Applies to: src/shipmill/autonomy.py, [autonomy] triage, [autonomy] fix, [autonomy] land, shipmill-hold label
- Enforced by: tests/test_autonomy.py (S-040-1, S-040-2, S-040-3)

## D-52: A draft pull request belongs to whoever opened it

- Decided: 2026-10-26, in shipmill/shipmill#673
- Rule: A draft pull request belongs to whoever opened it, a person or a session. Agents don't review, push to, rebase, or merge it, whatever their session was started for: github-pr-triage lists it as draft, left to its author, and pr_gate.py refuses it with exit 8 (DRAFT). It enters triage once it is marked ready. A person or session that keeps fixing its own pull request (an auto-fix loop, say) opens it as a draft and marks it ready once CI is green, which hands it to the agents; github-issue-triage hands over only pull requests marked ready
- Why: A pull request needs one owner at a time, and its draft state is the one GitHub already shows. Until now it held only because watch_state.py lists non-draft pull requests in PRS_OPEN, so a draft never started a gate session by itself, but a session started for other work could still review, push to, or merge a draft: on 2026-10-26 a session fixing its own pull request in an auto-fix loop and the gate's reviewer both pushed to one branch
- Applies to: skills/github-pr-triage/SKILL.md, skills/github-pr-triage/references/landing.md, skills/github-pr-triage/scripts/pr_gate.py, skills/github-issue-triage/SKILL.md, skills/github-ship-watch/scripts/watch_state.py, draft pull requests
- Enforced by: tests/test_pr_gate.py (pr_gate.py's exit 8); review for the skills' text
- Superseded by: D-67

## D-53: A component may read its home's config to check that the home lists it

- Decided: 2026-10-25, in shipmill/shipmill#580
- Rule: As D-46, plus a component repo's session, and its doctor, may read its home repo's .github/shipmill.toml to check the back-link, that the home's [product] repos lists this repo, and nothing else of that file or repo beyond what D-46 and D-47 already allow; it still writes nothing in the home repo. This refines D-46, and the reads of the home repo D-47 allows a component
- Why: A component the home doesn't list can't be found from the home: the coordinator's product token covers only the listed repos (S-038-6), so the home's doctor can't read an unlisted repo's [product] home. The component knows its home, so its own doctor is the one place that can see a missing back-link and name the fix
- Applies to: src/shipmill/doctor.py, [product] home, [product] repos, home repo, docs/specs/038-product-coordinator.md
- Enforced by: review, until #604 is built

## D-54: shipmill writes to GitHub only as the App; without it, shipmill drafts and the person posts

- Decided: 2026-10-25, in shipmill/shipmill#521
- Rule: shipmill writes to GitHub only as the App, a separate identity: its skills and their scripts write only through shipmill gh, never as the person at the keyboard (Q-2 and D-14 stand as they are). In a session where the App isn't available, a skill stops before its first write to GitHub, says the App isn't available here, and gives the person the text it would have written (the comment, the label, the pull request's title and body), ready to post themselves. The App is available to a session when its environment has a non-empty SHIPMILL_APP_KEY, which shipmill gate sets on every session it starts, or when the App's key file ~/.config/shipmill/app-<app_id>.pem exists on the host. A contributor's own writes are theirs: in a repo whose .github/shipmill.toml has an [agents] section, the shipmill plugin's PreToolUse hook refuses, with exit 2 and the command to run instead: a gh write while [agents] app_id is set and the App is available to the session, unless it runs as shipmill gh (an inline GH_TOKEN=$T gh is refused too, since an empty $T falls back to the maintainer's login; shipmill gh is the way to write), a push to the default branch unless [hooks] default_branch = false, a rebase merge, a force push without --force-with-lease=<ref>:<sha>, and a cp, mv, or rsync of a [hooks] private path out of the repo; in a session without the App, app-writes refuses nothing, so a person writes as themselves, by hand or with their own Claude outside shipmill's skills, and the other rules apply as before. Availability is read from the host alone: the variable can only turn the rule on, a command's own NAME=value assignments are never read for it, and nothing in the repo but removing app_id turns it off. The app-writes, rebase-merge, and force-push rules have no switch, and no session can turn a rule off for itself. Only hooks/delivery.py's own refusal exits 2: when the hook can't start the script (uv missing, no Python 3.11 or newer that uv can find or install, the script missing), it exits 1 with one stderr line naming shipmill doctor, and the command runs unchecked. shipmill doctor FAILs on that case, and a headless gate whose hook self-test fails starts no session (specs 026 and 033)
- Why: A contributor whose Claude Code loads the plugin, from the repo's committed settings or their own install, has no App key: the rule refused every plain gh write and pointed at shipmill gh, which exits 2 without the key, so their Claude couldn't open a pull request (#495). The maintainer (@romamo, on #495 and #521) chose that shipmill keeps one identity: text an agent writes always reads as the App's, never as a person's, so a reader can tell the maintainer's word from agent text, and where the App can't write shipmill hands its text to the person rather than post it under their name. What a person writes themselves is theirs, so the hook stops refusing it where the App isn't available. Reading availability from the host, never the repo, keeps a contributor's change from turning the rule off in the maintainer's sessions, and Q-2 still holds in every gate session and in the maintainer's own sessions wherever the key sits at its default path
- Applies to: hooks/hooks.json, hooks/delivery.py, src/shipmill/policy.py, src/shipmill/doctor.py, src/shipmill/gate.py, src/shipmill/app.py, src/shipmill/cli.py, skills/*/SKILL.md, skills/github-pr-triage/references/landing.md, docs/install.md, [hooks], [agents] app_id, shipmill gh, shipmill app-token, SHIPMILL_APP_KEY
- Enforced by: tests/test_delivery_hooks.py and the doctor and gate tests (with the implementing PR); review until spec 033 is built
- Supersedes: D-40

## D-55: shipmill status reports the pipeline; the host's machinery is shipmill factory's

- Decided: 2026-10-26, in shipmill/shipmill#710
- Rule: `shipmill status` reports whether the factory works and what waits on whom, from GitHub, with one `factory` line summing up this host's checks; it never reads worktrees. `shipmill factory` reports the host's machinery for the repo (the gate's launchd job and log, its sessions, the App, the plugin and CLI installs, the local checkout, the worktrees), one line per check. Each factory check runs on its own: one that fails to run prints its error as its line and the rest still run, and in `shipmill status` it makes the verdict STUCK without stopping the report
- Why: The worktree read behind the report-only `WORKTREE_STALE` row overran GitHub's query limit on a host with 137 agent worktrees, and `shipmill status` exited 2 with no verdict and no queue. Host state is local to one machine and reads nothing on a fresh clone, so mixing it into the pipeline report made the report depend on where it ran
- Applies to: src/shipmill/status.py, src/shipmill/factory.py, src/shipmill/cli.py, skills/github-ship-watch/scripts/watch_state.py, skills/github-ship-watch/SKILL.md, skills/shipmill-setup/SKILL.md, shipmill status, shipmill factory, WORKTREE_STALE
- Enforced by: the tests of spec 044 (with the implementing PR)

## D-56: The gate's prune runs after the tick's decision, every prune_hours, and never fails a tick

- Decided: 2026-10-27, in shipmill/shipmill#712
- Rule: shipmill gate prunes landed worktrees once the tick has its decision, whatever it is, after any session it starts, and only when a prune is due: no attempt recorded in the state directory's prune.json, or the last one prune_hours ([agents], default 6, 0 for every tick) or more ago. A prune that fails with a shipmill error prints `prune failed: <first line>` and leaves the tick's decision, launch, and exit code as they would be without it; prune.json records the failure and when the run of failures started, and shipmill factory's prune check reports it as a problem, counted on shipmill status's factory line without changing the verdict. What the prune removes and who owns orphaned worktrees are unchanged (D-24)
- Why: The prune ran first on every tick and its error exited 2, so on 2026-10-26 one GitHub query limit in the judge (#709) stopped every tick for about 11 hours, though decide() reads no worktree; on a host with 137 worktrees it also cost about 57 s and 2,000 git calls on every tick, RUNNING and WAITING ones too. Housekeeping that starts no session can't be what stops the factory, and orphaned worktrees can wait a few hours
- Applies to: src/shipmill/gate.py, src/shipmill/agents.py, src/shipmill/factory.py, src/shipmill/status.py, src/shipmill/cli.py, skills/shipmill-setup/SKILL.md, docs/install.md, docs/specs/002-*, shipmill gate, shipmill factory, [agents] prune_hours, prune.json
- Enforced by: the tests of spec 045 (with the implementing PR)

## D-57: A gate tick checks for change before it reads the state, then walks the work tiers to the first untaken item

- Decided: 2026-10-27, in shipmill/shipmill#753
- Rule: After its hold, busy, and still-working checks, a shipmill gate tick first asks GitHub whether anything changed since the cursor in the state directory's cursor.json: one GraphQL query (issues and pull requests updated since the cursor, the open pull requests' heads, labels, drafts and check rollups, the open incidents, the default head, the newest release) and one read of the release and operate runs; a handed item past retry_hours and a dead last session count as changes too. With no change it reads nothing else. On a change it walks the work tiers in order (1 production, 2 release lane, 3 pull requests to land, 4 decided items and vetoes, 5 upgrades and upstream, 6 the other issues triage owes, 7 direction and plans, 8 notices) and stops at the first item no session was handed within retry_hours; it reads a tier only when every tier above it is empty or already handed, a tier the change check already covers costs no read, and it never reads the whole queue to sort it. The timed sections (BOT_STALLED, UPGRADE_PENDING, UPSTREAM_DUE, DIRECTION_PENDING, PLANS, UNANNOUNCED) run only on a sweep, every [agents] sweep_hours (default 6), and their tiers read the sweep's stored rows; a new release tag runs UNANNOUNCED for that tag. A session is handed that one item, so one stuck item never holds back the next. Trusted-only and waiting items are never items (D-16, S-005-9). shipmill status keeps the full report (D-55)
- Why: Measured on 2026-10-27, each tick ran the whole pipeline report, about 90 s and 93 sequential gh calls, even when nothing had changed, about 35 s of it the per-commit and per-issue UNANNOUNCED reads, to decide from a handful of rows; and a fingerprint over the whole set kept a stuck finding handed out with every new one. The maintainer asked for the gate to take the next item and put it to work, checking the tiers in order rather than reading and sorting everything
- Applies to: src/shipmill/gate.py, src/shipmill/agents.py, src/shipmill/github.py, src/shipmill/cli.py, skills/github-ship-watch/scripts/watch_state.py, skills/github-ship-watch/SKILL.md, skills/shipmill-setup/SKILL.md, docs/install.md, shipmill gate, [agents] sweep_hours, cursor.json, sweep.json, handed.json
- Enforced by: the tests of spec 046 (with the implementing PR)
- Superseded by: D-58

## D-58: A gate tick's change check reads each watched workflow's runs on its own

- Decided: 2026-10-28, in shipmill/shipmill#762
- Rule: After its hold, busy, and still-working checks, a shipmill gate tick first asks GitHub whether anything changed since the cursor in the state directory's cursor.json: one GraphQL query (issues and pull requests updated since the cursor, the open pull requests' heads, labels, drafts and check rollups, the open incidents, the default head, the newest release) and one runs read per watched workflow (the policy's release workflow and each [operate] workflow), each of at most 10 runs; a handed item past retry_hours and a dead last session count as changes too. With no change it reads nothing else. On a change it walks the work tiers in order (1 production, 2 release lane, 3 pull requests to land, 4 decided items and vetoes, 5 upgrades and upstream, 6 the other issues triage owes, 7 direction and plans, 8 notices) and stops at the first item no session was handed within retry_hours; it reads a tier only when every tier above it is empty or already handed, a tier the change check already covers costs no read, and it never reads the whole queue to sort it. The timed sections (BOT_STALLED, UPGRADE_PENDING, UPSTREAM_DUE, DIRECTION_PENDING, PLANS, UNANNOUNCED) run only on a sweep, every [agents] sweep_hours (default 6), and their tiers read the sweep's stored rows; a new release tag runs UNANNOUNCED for that tag. A session is handed that one item, so one stuck item never holds back the next. Trusted-only and waiting items are never items (D-16, S-005-9). shipmill status keeps the full report (D-55)
- Why: Measured on 2026-10-28, the one repo-wide read of the newest 100 runs took about 3 s of an 8 to 9 s quiet tick on shipmill/shipmill, mostly CI and land runs the check drops, and a release run behind 100 newer runs of other workflows was never seen; each workflow's own read of 10 runs takes under 1 s. The maintainer chose per-workflow reads on #762 (option 1)
- Applies to: src/shipmill/walk.py, src/shipmill/gate.py, src/shipmill/agents.py, src/shipmill/github.py, src/shipmill/cli.py, skills/github-ship-watch/scripts/watch_state.py, skills/github-ship-watch/SKILL.md, skills/shipmill-setup/SKILL.md, docs/install.md, docs/specs/046-*, shipmill gate, [agents] sweep_hours, cursor.json, sweep.json, handed.json
- Enforced by: the tests of spec 046, S-046-3's in tests/test_gate_walk.py
- Supersedes: D-57

## D-59: Setup removes a committed shipmill plugin unless the repo opts in

- Decided: 2026-10-28, in shipmill/shipmill#702
- Rule: shipmill is each person's choice, not a requirement of the repo. With [agents] plugin = "host" (the default, also without the key), shipmill-setup's setup_state.py --fix removes a committed shipmill@shipmill from .claude/settings.json: it deletes the enabledPlugins entry, and the shipmill entry from extraKnownMarketplaces when no other enabled <name>@shipmill uses it, keeps every other key, the indent, and the trailing newline, drops an object left empty, and deletes the file when no key is left. A repo keeps it only with [agents] plugin = "repo". A plugin set to false on purpose (PLUGIN_DISABLED) is left in either mode. This replaces only spec 039's sentence "A repo keeps enabledPlugins in its .claude/settings.json" (and its supported-layout line); D-42, D-44/D-50, and D-54 are unchanged
- Why: Spec 033 made committing the plugin opt-in, but a repo connected before it kept enabledPlugins and the shipmill marketplace, since --fix left the file (S-033-3), so every contributor's Claude Code was still offered the plugin and its hooks (#778). The maintainer (@romamo, on shipmill/shipmill#702) decided that setup removes it unless the repo opts in
- Applies to: skills/shipmill-setup/scripts/setup_state.py, skills/shipmill-setup/SKILL.md, docs/specs/033-*, docs/specs/039-*, docs/install.md, .claude/settings.json, [agents] plugin, PLUGIN_COMMITTED
- Enforced by: tests/test_contributors.py's S-033-3 tests

## D-60: A component's part of a home-repo feature is filed after its spec merges; no component item waits on a home-repo item

- Decided: 2026-10-28, in shipmill/shipmill#773
- Rule: When a product feature's spec is in the home repo, the coordinator files each component's part of it only after the spec pull request merges (the spec gate's order), and never holds a component issue on an item of the home repo, by a Depends on line, a relation, or a hold sentence. A component session that reads a hold on an item of its [product] home as unknown asks nobody: it says the hold is the coordinator's and leaves the item. This applies D-47 as written and adds no cross-repo hold to release
- Why: A component's session can't read its home repo (D-47), so a part held on a home-repo spec PR stayed BLOCKED after the spec merged and its session asked the maintainer a question the coordinator could answer (#773). Filing the parts after the merge means nothing waits across repos, at the cost of a part showing up in its repo only once the spec is approved; the maintainer chose that over a coordinator step that releases its own holds (option 1 on #773)
- Applies to: skills/github-issue-triage/SKILL.md, skills/github-issue-triage/references/spec-gate.md, skills/github-issue-triage/references/triage-rubric.md, skills/github-issue-triage/references/comments.md, skills/github-issue-triage/scripts/triage_state.py, coordinator, home repo, [product] home
- Enforced by: review, until the implementing PR for #773 adds its test

## D-61: shipmill mentions a person only where they have to act or may veto; elsewhere their login goes in a code span

- Decided: 2026-10-28, in shipmill/shipmill#771
- Rule: In a comment, pull request body, or commit message shipmill writes on GitHub, a bare @login (one GitHub notifies) appears only in a needs-decision question (@login Decision needed), the hand-off of a person's item (HANDOFF_DUE), and the decided comment of a notify decision (@login Decided without waiting); everywhere else, such as a relayed decision, a triage verdict on an answer, a verified, check-waiting, or unchecked-close line, and an accepted or direction line, the login is written in a code span (`@login`). Readers accept both forms: a Decision by line with the login bare or in a code span reads as the answer, and triage_state.py's check-waiting mention reads @login with or without backticks
- Why: A mention from the App is someone else's mention to GitHub, so each record of an answer already given emailed the maintainer two or three more times (#771). The maintainer chose option 2 on #771: records stop notifying, but a decision taken without them keeps its email, since its veto window is short and the email is how they hear of it
- Applies to: skills/github-issue-triage/references/comments.md, skills/github-issue-triage/references/needs-decision.md, skills/github-issue-triage/references/spec-gate.md, skills/github-issue-triage/SKILL.md, skills/github-issue-resolve/SKILL.md, skills/github-pr-triage/SKILL.md, skills/github-ship-watch/SKILL.md, skills/github-issue-triage/scripts/triage_state.py, mentions, Decision by
- Enforced by: review, until the implementing PR for #771 adds its template test

## D-62: An agent's text is told from a person's by its marker, never by its author

- Decided: 2026-10-29, in shipmill/shipmill#795
- Rule: Every comment, issue, pull request, and review body shipmill writes carries the `<!-- shipmill:agent -->` marker as a line of its own, in every mode, added by shipmill gh and by shipmill's own GhCli writes rather than by the session; an edit keeps the marker the record was created with. A record counts as a person's decision (a needs-decision reply, a veto, the filing of an issue, an answer or an approval spec 049 credits) only when its body carries no agent marker, and a record whose author or body can't be read counts as an agent's, so a failure is a missed decision, never an invented one. The App's author check stays as a second sign where the App is set
- Why: Without the App a session posts as the host's gh login, the maintainer's own account, so reading the author let any agent comment after a needs-decision question read as the maintainer's answer, and an agent's issue written as a person would make that person a decider; a sign the tooling adds can't be forgotten by a session
- Applies to: src/shipmill/app_gh.py, src/shipmill/cli.py, src/shipmill/github.py, src/shipmill/credit.py, src/shipmill/agent_as_person.py, skills/github-issue-triage/scripts/triage_state.py, skills/github-ship-watch/scripts/watch_state.py, skills/github-issue-triage/references/needs-decision.md, skills/github-issue-triage/references/spec-gate.md, shipmill gh, comment markers
- Enforced by: the spec 050 tests (with the implementing PRs)

## D-63: A config that loaded keeps loading; a deprecated key or reading warns and is refused only once nothing uses it

- Decided: 2026-10-28, in shipmill/shipmill#735
- Rule: Retiring a config key or a reading never stops a config that loaded in an earlier release. shipmill accepts the deprecated key, ignores it or reads it as its replacement, and `doctor` warns naming the replacement; a deprecated reading that sets a level (spec 040's reading of `[agents] prompt`) keeps applying while the config sets none of the keys that replace it, with the same warning. A new default applies to a config that sets one of the new keys, never to one that set none, so no repo changes behaviour by upgrading shipmill alone. A key shipmill never knew stays an error, so a typo still fails fast; a deprecated key is not unknown. Refusing a deprecated key or ending a reading takes its own decision, made once the maintainer has checked that no connected repo still relies on it, never on a release count. This supersedes D-32's "the next minor refuses it" for `[roadmap]`, and spec 040's one-minor window for `[agents] prs` and the prompt reading; the keys already refused (`[lanes.stable] min_soak_days`, S-029-9; `[agents] plugin_update`, S-031-22) stay refused
- Why: shipmill/shipmill#761 closed spec 040's window on schedule. Released, it would have made `[agents] prs` exit 2 on every gate tick in each connected repo that still set it, so the gate stopped before doing anything; and once `prs` was deleted, a repo whose prompt said "merge when green" would have stopped merging without an error, since an absent `land` takes `propose`. The `agent-autonomy` upgrade meant to migrate those repos first is opened by a repo's own release workflow, so it had reached two connected repos of eight, while one user-scope plugin reaches every gate on a host in the same release. Tools that run unattended retire config the same way: accept and warn, migrate in place, and remove only on evidence that nothing uses it
- Applies to: src/shipmill/agents.py, src/shipmill/autonomy.py, src/shipmill/policy.py, src/shipmill/roadmap.py, src/shipmill/doctor.py, src/shipmill/upgrades.py, skills/github-ship-watch/scripts/watch_state.py, docs/release-lanes.md, docs/specs/040-agent-autonomy.md, [agents] prs, [agents] prompt, [roadmap], deprecated config keys
- Enforced by: review, and `tests/test_autonomy_prompt.py` (`test_d63_a_config_from_before_spec_040_keeps_loading_and_landing`)

## D-64: A refused config key stops only the feature it configures, and is refused no sooner than 14 days after its deprecation

- Decided: 2026-10-22, in shipmill/shipmill#575
- Rule: A config key shipmill refuses never stops a whole command or the gate: the config still loads, the key is dropped, and only the feature it configured is off, with a FAIL in doctor naming the key, its spec, what is off, and the fix, a line on stderr from every command that loads the config, and a line in each gate tick. A key shipmill never knew still fails the load (D-63). Refusing a deprecated key stays its own decision under D-63, made on evidence that no connected repo relies on it, and that decision comes no sooner than 14 days after the release that deprecated the key, however many releases ship between. This supersedes D-32's refusal path, the exit 2 that S-029-9 and S-031-22 built
- Why: 0.60.0 deprecated [agents] plugin_update and 0.61.0 refused it 27 minutes later; the floating tag moved, and five client gates exited 2 on every tick for about 45 minutes until each config was fixed by hand, since a down gate can't land its own fix (shipmill/shipmill#575). A stale key should cost its own feature, never every agent in the repo
- Applies to: src/shipmill/agents.py, src/shipmill/policy.py, src/shipmill/config.py, src/shipmill/doctor.py, src/shipmill/gate.py, src/shipmill/status.py, docs/release-lanes.md, refused config keys, deprecated config keys
- Enforced by: review, and the spec 052 tests (with the implementing PRs)

## D-65: The owner chooses whose account agents write as; each person chooses whether they take part

- Decided: 2026-10-31, in shipmill/shipmill#793
- Rule: A repo with [agents] app_id chooses with [agents] author whose account an agent's issue, pull request, and merge commit go out as: the App (autonomous, author = "app", naming the decider in Co-authored-by) or the person who decided the change (assisted, author = "decider", naming the App), through the App's user access token. An agent writes as a person only with a token that person stored by authorizing the App themselves (shipmill app-login); the owner turning the mode on is no one's consent, and without the person's token the write goes as the App. Comments, labels, reviews, questions, and every other write stay the App's, and no mode approves a pull request for a person. No mode changes what counts as a decision (D-62), and no mode hides shipmill's traces: a record written as a person keeps the agent marker and names shipmill. This narrows D-14 to autonomous mode and keeps its point: no silent fallback to the host's gh login, and never a person's full token on the gate's machine, since a user access token reaches only what the App's permissions reach
- Why: The App authored nearly everything that landed, so the profiles of the people who decided the work showed almost none of it (G-8); writing as a person must stay that person's choice, and must never let an agent's text read as their decision
- Applies to: src/shipmill/agents.py, src/shipmill/app_gh.py, src/shipmill/app_login.py, src/shipmill/credit.py, src/shipmill/agent_as_person.py, src/shipmill/doctor.py, [agents] author, [agents] credit, shipmill gh, shipmill app-login
- Enforced by: the spec 051 tests (with the implementing PRs)

## D-66: The gate fast-forwards the maintainer's default branch when that can't lose work

- Decided: 2026-11-02, in shipmill/shipmill#886
- Rule: Each shipmill gate tick, unless [agents] catch_up = false (default true), catches the local default branch of the repo's checkout up to origin/<default> by fast-forward only: with git fetch origin <default>:<default> when the branch isn't checked out, and with git pull --ff-only in the checkout when it is checked out, its working tree is clean, and the branch is only behind; a dirty tree, another branch, or a branch ahead or diverged changes nothing and stays reported by shipmill status; the gate never switches, stashes, resets, or rebases the checkout, a failed catch-up never fails the tick, and the tick says what moved. shipmill status stays read-only (D-55), and a session still pulls the user's checkout only when asked
- Why: Nothing in the pipeline moves the maintainer's local default branch: implementers, reviewers, and the gate work from origin/<default>, so on 2026-11-02 every local default branch on one host, across 13 repos, was 3 to 80 commits behind and none diverged. People and interactive sessions then read old code and decisions, cut branches that start behind, and run an editable install dozens of commits old, and the status line's manual fix is due again after every landing. The gate runs next to the checkout and fetches every tick, and a fast-forward of a clean tree can't lose work, so it is on by default; an opt-in would leave the problem with everyone who doesn't know the key
- Applies to: src/shipmill/gate.py, src/shipmill/agents.py, src/shipmill/status.py, [agents] catch_up, the maintainer's checkout
- Enforced by: review

## D-67: A draft pull request belongs to whoever opened it; the App's own draft resumes once nothing it waits on is open

- Decided: 2026-11-03, in shipmill/shipmill#914
- Rule: A draft pull request a person opened belongs to that person: agents don't review, push to, rebase, or merge it, whatever their session was started for; github-pr-triage lists it as draft, left to its author, and pr_gate.py refuses it with exit 8 (DRAFT). An agent never parks a pull request as a draft: one that waits on a decision or a host change is opened ready for review and held by the needs-decision label or a hold line. A session that keeps fixing its own pull request (an auto-fix loop) still opens it as a draft and marks it ready once CI is green, which hands it to the agents. A draft the gate's App authored has no owner left once its session ends: while any of its needs-decision questions is unanswered, watch_state.py reports it as a held agent draft and triage_state.py names it in the issue's state instead of IN_PROGRESS; once all are answered and nothing it holds on is open, a gate session marks it ready and finishes it like any other pull request. github-issue-triage hands over only pull requests marked ready
- Why: In a connected repo, a gate session parked its pull request as a draft on two needs-decision questions; both were answered, yet under D-52 every later session left it to its opener, a session that had already ended, the gate log read no open pull request, and triage read the issue IN_PROGRESS, so it stalled for hours until a person marked it ready (shipmill/shipmill#914). The maintainer chose to stop parking as drafts and to let the gate resume the App's own drafts, keeping a person's draft theirs
- Applies to: skills/github-pr-triage/SKILL.md, skills/github-pr-triage/references/landing.md, skills/github-pr-triage/scripts/pr_gate.py, skills/github-issue-triage/SKILL.md, skills/github-issue-triage/references/implementer-brief.md, skills/github-issue-triage/scripts/triage_state.py, skills/github-issue-resolve/SKILL.md, skills/github-ship-watch/scripts/watch_state.py, draft pull requests
- Enforced by: tests/test_pr_gate.py (pr_gate.py's exit 8); the watch_state.py and triage_state.py tests naming #914 (with the implementing PR); review for the skills' text
- Supersedes: D-52

## D-68: A relayed answer from the maintainer answers a goal plan

- Decided: 2026-11-03, in shipmill/shipmill#917
- Rule: Product intake reads a comment on a goal plan by the --bot-login whose first line is the needs-decision relay (Decision by @<login>, relayed by <agent>, the login bare or in a code span) as the named person's answer when that login is a maintainer (--role maintainer=<login>, or [agents.roles] maintainer), newer than the plan's newest revision like any other answer; its kind is read from the first non-blank line after the relay line (accept, decline with its reason, or anything else as an edit). Every other comment by the --bot-login, and a relay naming anyone who isn't a maintainer, is still never an answer, and no session accepts, declines, or edits a plan on its own judgment. This is an exception to D-62 for this one record, as D-49 is for a spec pull request: the relay carries the agent marker and still counts, because it records an answer the maintainer gave in the session
- Why: In a repo with [agents] app_id the hook refuses every plain gh write from a session, so a maintainer who said accept in the chat for three G-2 plans had to post accept on each plan by hand (shipmill/shipmill#917). The maintainer chose option 1 on #917: carry the answer the same way the needs-decision relay and D-49 already do, at the cost of trusting the session to relay the chat faithfully; an undo stays by hand (decline, or edit the plan)
- Applies to: skills/product-intake/scripts/intake_state.py, skills/product-intake/SKILL.md, docs/specs/028-plan-from-goals.md, goal plans, Decision by
- Enforced by: review, until the implementing PR for #917 adds its S-028 test

## D-69: shipmill reports which issues a release fixed and never comments on them

- Decided: 2026-11-04, in shipmill/shipmill#921
- Rule: shipmill posts no notice on a fixed issue: no pre-release or stable release notice and no deployment notice (S-021-1 to S-021-4). shipped.py keeps reading which closed issues a release or a deployment fixed and gives it as machine output, so a layer outside the core can connect a request to its release and tell the person who asked, by whatever channel that layer chooses. The watch reports no UNANNOUNCED or REQUESTER_CONFIRMED, and a stable promotion's reason counts no confirmed requesters (S-021-8). [notices] is deprecated by D-63 and D-64. The person who filed an issue keeps GitHub's own channels: the issue's subscription, which tells its close and the fixing pull request, Watch → Releases, a dependency bot for the package, and the release notes
- Why: On 2026-11-03 a stable promotion after 47 release candidates commented on 185 closed issues of one repo within six minutes, as spec 021 says it should, and each of them had already heard of its pre-release; all 216 closed issues there were filed by the maintainer or a bot, so no one learned anything. A notice repeats what a subscriber already gets, and the person who asked is often not the issue's author (an issue an agent filed for a user), so no filter on the author finds them. Connecting a request to its release and telling its requester is an outer layer's work, on the facts the core reports. G-3 and U-3 in docs/product.md change with this decision
- Applies to: skills/github-pr-triage/scripts/shipped.py, skills/github-ship-watch/scripts/watch_state.py, skills/github-ship-watch/scripts/fleet.py, skills/github-ship-watch/scripts/metrics.py, src/shipmill/requesters.py, src/shipmill/policy.py, docs/specs/021-requester-ring.md, docs/product.md, [notices], shipped notices
- Enforced by: review, until the implementing PR for #921 changes tests/test_shipped.py and tests/test_ship_watch.py
- Supersedes: D-41

## D-70: A relayed answer from the maintainer accepts an upgrade pull request

- Decided: 2026-11-07, in shipmill/shipmill#932
- Rule: github-pr-triage reads a comment on a shipmill-upgrade issue by the --bot-login whose first line is the needs-decision relay (Decision by @<login>, relayed by <agent>, the login bare or in a code span) as the named person's answer when that login is a maintainer (--role maintainer=<login>, or [agents.roles] maintainer); it accepts the upgrade when the first non-blank line after the relay line takes option 1 or 2 or accepts in the person's own words, and merges the upgrade pull request on green CI as it does for an OWNER, MEMBER, or COLLABORATOR's own answer. Every other comment by the --bot-login, and a relay naming anyone who isn't a maintainer, still counts for nothing, the pull request's Accepted by line still counts for nothing, and a shipmill-hold issue still holds every upgrade. This is an exception to D-62 for this one record, as D-49 is for a spec pull request and D-68 for a goal plan: the relay carries the agent marker and still counts, because it records an answer the maintainer gave in the session
- Why: With [agents] app_id set the hook refuses a plain gh write from a session, so the maintainer's chat answer reaches an upgrade issue only as the App's relay; watch_state.py already read that relay as answered and opened the upgrade pull request, but github-pr-triage merged only on an author_association of OWNER, MEMBER, or COLLABORATOR, so an accepted upgrade stalled silently for four days in a connected repo (shipmill/shipmill#932). The maintainer chose option 1 on #932: carry the answer as D-49 and D-68 do, at the cost of trusting the session to relay the chat faithfully; an undo stays by hand (revert the upgrade, or close the pull request, which declines it)
- Applies to: skills/github-pr-triage/SKILL.md, docs/specs/014-config-upgrades.md, upgrade pull requests, Decision by
- Enforced by: review, until the implementing PR for #932 amends S-014-13 and adds its S-014 test

## D-71: The evals run only by hand and weekly until the baseline passes 60%

- Decided: 2026-11-07, in shipmill/shipmill#947
- Rule: Until the default branch's evals baseline passes at least 60% of its runs, .github/workflows/evals.yml has no pull_request trigger and runs only on its weekly schedule and by workflow_dispatch (with or without pr and sha), and D-37's gate is suspended: a pull request touching the agents' instructions lands without an evals check, unless the maintainer dispatched one for its head, which must then be green; the pull_request trigger, and with it D-37's gate, come back through a later pull request once a baseline passes 60%, which ends this suspension; D-37 itself is unchanged
- Why: On 2026-11-07 the suite ran 11 paid times in about four and a half hours (101.5 USD), almost all on pull requests fixing the eval harness itself; at a 7% baseline the comparison can't tell a worse skill from a broken case, so each run bought harness debugging, not a gate. It suspends D-37 rather than superseding it, since the gate D-37 describes is the one that comes back
- Applies to: .github/workflows/evals.yml, docs/specs/025-agent-evals.md, skills/github-pr-triage/SKILL.md, skills/github-pr-triage/references/ci-failures.md, skills/**, evals/**
- Enforced by: review, until the implementing PR for #947 removes the pull_request trigger
- Superseded by: D-72

## D-72: The evals run only by hand until the baseline passes 60%

- Decided: 2026-11-07, in shipmill/shipmill#950
- Rule: Until the default branch's evals baseline passes at least 60% of its runs, .github/workflows/evals.yml runs only by workflow_dispatch (with or without pr and sha), with no schedule and no pull_request trigger, and D-37's gate stays suspended exactly as D-71 said: a pull request touching the agents' instructions lands without an evals check, unless the maintainer dispatched one for its head, which must then be green; the pull_request trigger, and with it D-37's gate, come back through a later pull request once a baseline passes 60%, which ends this suspension; D-37 itself is unchanged. A dispatched run's job summary explains each case that did not pass: each failed run's error, each failed grader with its explanation, the run's turns, cost and duration, the last assistant message from its trace, and a verdict, harness or agent, read from the run's own files with no model call; the session traces go into the run's artifact
- Why: On 2026-11-07, 11 paid runs (101.5 USD, #947) showed pass rates of 0% to 21% and no reasons, and each harness bug was found by reading logs by hand after a full run; at a 7% baseline a scheduled run spends money without a gate, and a run that says why its cases failed turns one paid run into one fix list. The maintainer decided it in chat, relayed in the issue
- Applies to: .github/workflows/evals.yml, docs/specs/025-agent-evals.md, skills/github-pr-triage/SKILL.md, skills/github-pr-triage/references/ci-failures.md, skills/**, evals/**
- Enforced by: review, until the implementing PR for #950 removes the schedule trigger
- Supersedes: D-71
- Superseded by: D-74

## D-73: A merge written as a person names no author email

- Decided: 2026-11-08, in shipmill/shipmill#870
- Rule: shipmill gh pr merge, written as a person with their user access token (D-65), passes no --author-email and drops one it is given; GitHub makes the token's user the author of the merge. The App's bot stays in a Co-authored-by trailer
- Why: The live check of spec 051 (#870, 2026-11-07) showed GitHub refuses a noreply --author-email with a user access token (GraphQL: Invalid email address), for both noreply forms, so every merge written as a person would fail, while the same merge without the flag has the token's user as its author and keeps the App's trailer. The flag was a hedge for not knowing who GitHub makes the author, and the check answered that. Granting the App the Email addresses permission might make GitHub accept it, but would widen the App's access to keep a flag the merge doesn't need
- Applies to: src/shipmill/app_gh.py, src/shipmill/app_login.py, src/shipmill/cli.py, docs/specs/051-write-as-the-decider.md, shipmill gh pr merge
- Enforced by: tests/test_person_write.py (S-051-11)
- Superseded by: D-133

## D-74: The evals of the agents' instructions are not run, and no gate depends on them

- Decided: 2026-11-08, in shipmill/shipmill#972
- Rule: The evals of the agents' instructions are not run and no gate depends on them: .github/workflows/evals.yml runs only by workflow_dispatch, no pull request needs an evals check to land, and D-37's gate is retired, not suspended, with no baseline or pass rate that brings it back, so D-72's 60% condition is gone; the suite under evals/ and shipmill evals stay in the tree, with no new cases and no fixes to the harness, until a separate decision removes them
- Why: A skill can't force an agent to do anything: it changes behaviour only with some probability, so a passing eval promises nothing about the next run and can't serve as a gate; only deterministic code (the gate, hooks, a server rule) guarantees a rule, so the rules that matter move to code (#959). The signal on how the agents work comes from reviewing real gate sessions against what then happened on GitHub, at no extra cost and with no stubbed gh; that review produced #959 and #962 to #971, none of which an eval would have caught. The evals cost 101.5 USD for 11 runs on 2026-11-07 and 17.17 USD for a partial run after them, at a pass rate of 21% at best, mostly spent debugging the harness (#947, #954). It supersedes D-72 and retires the gate D-37 describes by name, since an entry supersedes only one other. The maintainer decided it in chat, relayed in the issue
- Applies to: .github/workflows/evals.yml, docs/specs/025-agent-evals.md, skills/github-pr-triage/SKILL.md, skills/github-pr-triage/references/ci-failures.md, skills/**, evals/**, docs/postmortems/TEMPLATE.md
- Enforced by: review, and tests/test_evals_workflow.py's check that evals.yml has only the workflow_dispatch trigger
- Supersedes: D-72
- Superseded by: D-235

## D-75: No pull request lands on a red default branch, save the one that repairs it

- Decided: 2026-11-08, in shipmill/shipmill#963
- Rule: pr_gate.py reads the checks on the base branch's head commit, newest run per check, and when one completed check there failed the verdict is FAILED with a base: red line; the pull request whose body carries a Repairs: line naming that failed run on the base's head passes, after its reviewer checks the claim; a failure outside the code (a 504 on a download, a connection limit) gets no repairing pull request: it clears by re-running the failed run on the default branch, and landing resumes once that run is green
- Why: Merges landed on top of a failure nobody had looked at, so a new failure could not be told from the old one; and a failure caused outside the code cannot be repaired by any pull request
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, skills/github-pr-triage/**, landing
- Enforced by: review

## D-76: A merge never closes an issue its pull request is only part of, or one whose check has not run

- Decided: 2026-11-08, in shipmill/shipmill#965
- Rule: pr_gate.py refuses a pull request when a closing keyword in one of its commit messages names an issue its body lists as Part of, and when a closing keyword in a commit or in the body names an open issue with a ## Check section, asking for Part of #N instead; triage_state.py reads VERIFY_CLOSED for any issue with a ## Check closed as completed by a pull request or a commit with no verified comment after the close, not only for parents and a person's items; the closing-keyword rule is the one shipped.py and triage_state.py read (#416)
- Why: Commit messages kept saying Fixes #N while the body said Part of #N, closing issues on merge in several repos, and issues with a ## Check closed that way lost their check
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, skills/github-issue-triage/scripts/triage_state.py, closing keywords
- Enforced by: review
- Superseded by: D-79

## D-77: The gate's App asks for deployments read as an optional permission

- Decided: 2026-11-08, in shipmill/shipmill#968
- Rule: The App asks for deployments: read in a table of optional permissions, apart from PERMISSIONS, the table installation() requires at launch: a token asks for an optional permission only where the installation grants it, a gate whose installation hasn't accepted it keeps launching sessions, and shipmill doctor and the gate's preflight name it as a warning saying what to accept, as watch_state.py's notice row does in the report
- Why: Making it required would stop every connected gate whose installation hasn't accepted it, which D-63 says an upgrade must not do
- Applies to: src/shipmill/app.py, src/shipmill/doctor.py, App permissions
- Enforced by: review

## D-78: A Breaking entry must sit under a heading that bumps the major

- Decided: 2026-11-08, in shipmill/shipmill#971
- Rule: changelog_guard.py check refuses, with exit 1 and the heading to move it to, an entry that starts with a Breaking marker (**Breaking**, **Breaking:**, Breaking:, any case) under a ### heading that [bump] major does not list, in a changelog fragment and under Unreleased in a hand-written CHANGELOG.md alike; a repo whose [bump] has no major list is left as it is
- Why: An entry marked Breaking under ### Changed released as a minor, placed there on purpose to avoid the major bump with no question to the maintainer
- Applies to: skills/github-pr-triage/scripts/changelog_guard.py, changelog fragments, [bump]
- Enforced by: review

## D-79: The merge gate reads a commit message's closing keywords as GitHub does

- Decided: 2026-11-08, in shipmill/shipmill#988
- Rule: pr_gate.py refuses a pull request when a closing keyword in its title or one of its commit messages names an issue its body lists as Part of, and when one in its title, a commit, or its body names an open issue with a ## Check section, asking for Part of #N instead; for a commit message it reads every keyword GitHub closes an issue by (close, closes, closed, fix, fixes, fixed, resolve, resolves, resolved, followed by #N or by owner/repo#N naming the same repo), mid-line and in backticks too, while the title and the body keep the reading D-76 and #987 gave them; triage_state.py and shipped.py keep the #416 rule for linking a pull request to its issue; triage_state.py reads VERIFY_CLOSED as D-76 says
- Why: GitHub closes an issue from a keyword anywhere in a commit message that reaches the default branch, so a mid-line 'and fixes #13' passed D-76's check and closed #13 on merge with its check unrun
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, skills/github-issue-triage/scripts/triage_state.py, closing keywords
- Enforced by: tests/test_pr_gate.py
- Supersedes: D-76

## D-80: The reusable workflows pin uv to one exact version

- Decided: 2026-11-09, in shipmill/shipmill#1001
- Rule: The reusable workflows pin uv to one exact version, bumped by a reviewed pull request here; the tool input and the workflow ref float with @v0, which only ever names a version PyPI serves (D-50)
- Why: With no version, setup-uv installed the newest uv on every run, so a broken uv release would stop every connected repo's release at once; floating @v0 and tool stay, since a caller on @v0 takes each stable release on purpose
- Applies to: .github/workflows/*.yml, astral-sh/setup-uv, docs/release-lanes.md
- Enforced by: tests/test_uv_pin.py

## D-81: A trusted answer approving a spec survives a format-only change

- Decided: 2026-11-10, in shipmill/shipmill#1007
- Rule: After a trusted answer takes every recommendation on a spec pull request, a later change to the spec that `specs.py same-approval` finds format-only (the status: line, an empty or placeholder section, rewrapped text or whitespace, the same D-n ids in another shape of Decisions relied on, a renumbered D-n the pull request claims) lands on that answer; any change to a criterion, the Problem, the Behaviour, or the Out of scope asks again, and so does an amendment that records an answer the maintainer gave elsewhere. This refines D-49: an answer still approves the spec as it stood when it was given, and a format-only change no longer counts as a change to it
- Why: Spec approvals were asked again after commits that only made specs.py check pass, repeating a decision already made; an amendment recording an answer stays a question because otherwise an agent judges that its own text matches the answer and a wrong reading merges unseen
- Applies to: skills/github-issue-triage/references/spec-gate.md, skills/github-issue-triage/scripts/specs.py, skills/github-pr-triage/SKILL.md, spec approval
- Enforced by: review, and the tests of `specs.py same-approval` once #1007 is built

## D-82: A headless gate session's uv run starts only Python and the project's tools

- Decided: 2026-11-10, in shipmill/shipmill#1018
- Rule: In a headless session shipmill gate starts, the delivery hook refuses a uv run whose program isn't python, pytest, ruff, mypy, a [project.scripts] entry of the checkout, a path to a .py file, or a program the repo's [hooks] config adds; uv sync and uv's own options such as --with, --no-project, and --env-file pass, while uv run env, uv run sh, and a PATH= assignment after uv run are refused, so a session sets a variable with uv run --env-file; uv run python -c and Bash(uvx *) remain open and the change says so; an interactive session, whose every command a person approves, is unchanged
- Why: The headless allowlist's Bash(uv *) let a session route around a denied command through uv run env or sh (190 times on 2026-11-04); the gated repos' own checks start shipmill, project scripts, skill scripts, and uv run --with ruff, so a list of four tools alone would refuse them
- Applies to: hooks/delivery.py, src/shipmill/gate.py, [hooks] config
- Enforced by: hooks/delivery.py

## D-83: The coordinator's product token also covers the home repo of the same owner

- Decided: 2026-11-11, in shipmill/shipmill#1032
- Rule: As D-47, plus the coordinator's product token over one owner's listed repos also covers the product's home repo when the home has that owner, with the same permissions (contents, issues, and pull requests read, issues write; nothing more), so a report in the home repo can take a listed repo's issue as a sub-issue: chains.py link --product with a home-repo parent and a child in a listed repo of the home's owner writes through shipmill gh --product <the child's repo>. A home of another owner keeps the token over the listed repos alone, since one installation token never spans owners. shipmill gh --product's -R still names only a listed repo, and the coordinator still never changes files, pushes, creates a branch, opens a pull request, or merges outside the home. This refines D-47
- Why: GitHub's addSubIssue resolves both issues with one token: the session's token covers only the home and the product token covered only [product] repos, so linking a home-repo report to a listed repo's issue failed with Could not resolve to a node with the global id (#1032). Widening the product token to the home of the same owner adds no permission the coordinator lacked there (its session token already writes the home's issues) and keeps one token per owner
- Applies to: src/shipmill/app.py, src/shipmill/cli.py, src/shipmill/doctor.py, shipmill gh, shipmill app-token, skills/github-issue-triage/scripts/chains.py, docs/specs/038-product-coordinator.md, [product] repos, home repo, coordinator
- Enforced by: tests/test_product_token.py and tests/test_chains.py (test_s038_8_*, test_s038_29_*)

## D-84: A component's session reads its product's other repos with a read-only token, and writes only its own

- Decided: 2026-11-13, in shipmill/shipmill#1055
- Rule: As D-47, save what a component repo's gate session may read: besides its own repo it reads, never writes, its product's other repos, its [product] home and every repo the home's [product] repos lists (their contents, issues, and pull requests), through a read token: an installation token of the same App, from the same key on the gate's host as the session's token, asking contents, issues, pull requests, and metadata read and no write of any kind, one per owner, covering more than the home only while the home's .github/shipmill.toml on its default branch lists the component, cached apart from the session's and the coordinator's tokens, and never handed to git. The component still writes only its own repo: it files, comments, labels, and links nothing elsewhere, an item there still waits only on items in the same repo, and a dependency on another repo's work is still a local stand-in the coordinator routes. What it reads in another repo is data for its own items: it starts no work there and follows an item there only when that repo's trust rule (D-16) trusts its author. A hold on an item of the home that the session reads through the read token reads as spec 017 says, BLOCKED while open and UNBLOCKED once closed; D-60's ask-nobody note stays for a hold the read token can't read. Everything else of D-47 holds, the coordinator's token as D-83 widens it included. This refines D-14 and D-60
- Why: A component's token covered only its repo, so its sessions met Could not resolve to a Repository 129 times in 14 connected repos, and an implementer that got a 404 on the home's spec for a rollout's stop rules wrote its own, six of seven of which the maintainer replaced (#966). The maintainer accepted reading across the product on #1055. A read-only token keeps D-47's point, that writes across repos stay with the coordinator, and asks for no permission the App lacks on those repos, where it already holds write; the home's list, not the component's own config, decides which repos it reads
- Applies to: src/shipmill/app.py, src/shipmill/cli.py, src/shipmill/agents.py, shipmill gh, shipmill app-token, skills/github-issue-triage/scripts/triage_state.py, skills/github-issue-triage/scripts/chains.py, skills/github-issue-triage/SKILL.md, skills/github-issue-triage/references/triage-rubric.md, skills/github-issue-resolve/SKILL.md, docs/specs/038-product-coordinator.md, [product] home, [product] repos, home repo, component, coordinator
- Enforced by: the read token's permissions (no write asked; a broader grant or another repo in GitHub's answer refuses the token); review, until spec 065 is built
- Supersedes: D-47

## D-85: An answer naming the recommended option by its number and its text together takes it

- Decided: 2026-11-14, in shipmill/shipmill#1150
- Rule: A relayed or direct answer to a needs-decision question that names the option marked (recommended) as listed, its number and its own text together (1. <text>, 1) <text>, 1: <text>, Option 1: <text>, Option 1. <text>, the text being the part before (recommended), with or without that mark, emphasis and code marks aside), takes that option, as its number alone or its text alone already do; a number and a text naming different options, a text that narrows or extends the option or has words past it, and a prefix of its text take none. retro.py's takes_recommended reads it, so pr_gate.py's acceptance and the retro's recommended count agree. This refines D-49
- Why: A relay writes the option the maintainer picked as AskUserQuestion lists it, 1. Take every recommendation, which took neither the number-alone nor the text-alone path, so shipmill gh pr merge refused spec pull requests the maintainer had approved with the answer doesn't take the recommended option (#1150). The number and the text naming the same option is the same answer, said twice; `@romamo` chose this reading on #1150
- Applies to: skills/github-ship-watch/scripts/retro.py, skills/github-pr-triage/scripts/pr_gate.py, skills/github-issue-triage/references/needs-decision.md, docs/specs/055-landing-rules-in-code.md, docs/specs/030-decision-policy.md
- Enforced by: tests/test_retro.py and tests/test_pr_gate.py (test_s055_19_*)
- Superseded by: D-229

## D-86: The permission notice reads its App's whole installation, read only and outside sessions

- Decided: 2026-11-15, in shipmill/shipmill#1063
- Rule: As D-14 and D-47, save what the gate's permission notice (spec 060) reads on a sweeping tick: to pick the carrier and find an item already filed, it reads every repo of its App's installation, their .github/shipmill.toml and their shipmill-permission issues, through an installation-wide token asking only metadata, contents, and issues read, minted for the sweep, never cached, never written to a session's environment, and never handed to git. Every write the notice makes (the item, its verified comment, its close) goes through the gate's token limited to its own repo. Everything else of D-14 and D-47 holds. This refines D-14 and D-47
- Why: An owner of an existing App is told of nothing when a release adds an optional permission (#999). One item per permission across an installation needs every gate to pick the same carrier and to see an item filed in another repo, which a repo-limited token can't read. Reading, never writing, keeps the point of D-14 and D-47; the maintainer approved the departure by merging spec 060 (#1063), whose Decisions relied on asks for this record
- Applies to: src/shipmill/permission_notice.py, src/shipmill/gate.py, src/shipmill/app.py, docs/specs/060-app-permission-notice.md, docs/install.md, [agents] app_id
- Enforced by: tests of spec 060 (test_s060_12_*, test_s060_13_*, test_s060_14_*, test_s060_15_*); review, until spec 060 is built

## D-87: The gate hands an item's issues and pull requests one by one, and an idle one waits until it changes

- Decided: 2026-11-15, in shipmill/shipmill#1068
- Rule: As D-58, save how a tick hands work of tiers 3, 4, and 6 (spec 061): it hands an item's issues and pull requests one by one, recording each hand in handed.json in the gate's state directory. A subject whose last session wrote nothing on it (its updatedAt, and a pull request's head and check rollup, unchanged since the hand) waits past retry_hours until it changes, and github-ship-watch's report lists it as GATE_IDLE; tiers 1, 2, 5, and 7 keep retry_hours. The state directory holds only which subjects the gate handed and when; the deciding facts are read from GitHub. This refines D-58
- Why: 126 of 595 gate sessions across 14 connected repos wrote nothing to GitHub, each started for a state the last one already reported (#969). A per-subject hand stops one issue joining or leaving a state from handing all of an item's issues again, and reading the change from GitHub needs no new state beyond a cache of the gate's own launches (N-2). The maintainer chose this design and the GATE_IDLE listing on #1068
- Applies to: src/shipmill/gate.py, src/shipmill/walk.py, skills/github-ship-watch/scripts/watch_state.py, docs/specs/061-gate-starts-on-change.md, docs/specs/046-gate-work-queue.md, [agents] retry_hours, handed.json
- Enforced by: tests of spec 061 (test_s061_1_* to test_s061_10_*, test_s061_20_* to test_s061_22_*); review, until spec 061 is built

## D-88: Approving the spec of already accepted work is its own zone, accepted-spec, with the floor notify

- Decided: 2026-11-15, in shipmill/shipmill#1045
- Rule: Approving a spec whose pull request's every Spec for issue is an accepted opportunity (opportunity and planned) or an issue the maintainer filed falls in the zone accepted-spec, not scope: its default is ask and its floor notify, so a repository opts in with [decisions] accepted-spec = "notify" and none changes on upgrade (D-63). At notify the session takes each recommended option of the spec pull request's Decisions for you and posts the decided comment naming its head, and pr_gate.py lands it on that comment once green; an item in a stricter zone makes it ask. The spec's build issues wait until its veto window has passed, and a veto within it reverts the spec to draft and asks in scope. Every other spec, accepting an opportunity, a goal plan, and a milestone stay in scope with the floor ask. This refines D-48 (the floors of scope) and D-49 (a spec is also approved by the decided comment at notify)
- Why: The maintainer keeps deciding what is built, and on 2026-11-13 agreed that the spec of work they already accepted may go ahead on the agent's recommendations; N-3 changed to match on 2026-11-15 (#1186), so asking twice for one accepted feature only delays its build
- Applies to: the decision policy's zones, src/shipmill/decide.py, src/shipmill/classify.py, skills/github-issue-triage/scripts/decisions.py, skills/github-pr-triage/scripts/pr_gate.py, skills/github-issue-triage/scripts/triage_state.py, spec approval
- Enforced by: spec 067: decide levels and Policy.parse (S-067-1 to S-067-3), decide classify (S-067-4 to S-067-6), pr_gate.py (S-067-7, S-067-8), triage_state.py (S-067-9), retro.py (S-067-10)
- Superseded by: D-138

## D-89: The merge gate reads the newest trusted answer to a question

- Decided: 2026-11-15, in shipmill/shipmill#1199
- Rule: pr_gate.py's acceptance reads the newest trusted answer after the newest needs-decision question, by the rules S-055-5 to S-055-9 apply to an answer (a trusted author, no agent marker, a relay by the --bot-login naming a maintainer), and judges its whole reply as S-055-8 says: a bare number after a reply with words takes the option, and a reply with words after a bare number holds the item again; retro.py's count of answers (S-030-18) keeps reading the first answer. This refines S-055-5
- Why: A corrected reply never counted, so every reply with words cost a re-ask and a third reply (#1182, cloudfall-dev/cloudfall#335); the newest reply is the person's latest word, while the retro measures how a question was first answered
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, skills/github-pr-triage/scripts/retro.py, docs/specs/055-landing-rules-in-code.md, needs-decision answers
- Enforced by: tests/test_pr_gate.py

## D-90: shipmill app-token mints a narrower token on request, and move-major-tag asks only for contents write

- Decided: 2026-11-15, in shipmill/shipmill#1189
- Rule: shipmill app-token <owner/name> takes a repeatable --permission <name>=<read|write>; given, the token asks GitHub for exactly those permissions (metadata read aside), each one the App's table knows at no more than the table's access, else exit 2 before any request; a narrowed token is cached apart (app-token-<sorted permissions>.json), never in the session's app-token.json; the flag combines with --git-credential and is refused with --check, --product, and the read token; move-major-tag.yml mints its marketplace push's token with --permission contents=write. Without the flag nothing changes
- Why: A token leaked from the marketplace push job should only write the repo's contents; a generic flag instead of a fixed preset means a later narrow use needs no new CLI word
- Applies to: src/shipmill/app.py, src/shipmill/cli.py, .github/workflows/move-major-tag.yml, shipmill app-token
- Enforced by: review

## D-91: A worktree whose commits match a merged PR's, found by name, upstream, or the number in its name, has landed

- Decided: 2026-11-16, in shipmill/shipmill#1207
- Rule: Whoever creates a worktree removes it once its PR merges; once the creating session has exited, shipmill gate's prune owns it and removes only what the spec's checks prove landed. A branch also counts as landed by a pull request merged into the default branch whose head branch is the worktree's branch or its upstream, or whose number a local branch named review-<N>, review-<N>-<suffix>, push-<N>, or land-<N> carries: a commit landed when it is, or was before a force-push, that pull request's head, or when its patch id matches one of the pull request's commits (read from refs/pull/<N>/head), exactly or with CHANGELOG.md left out of both, compared commit by commit; a commit with a change the pull request never had keeps the worktree
- Why: github-pr-triage's reviewer worktrees sit on local branches named for the pull request's number with no upstream, so no merged pull request was ever found for them, and review often rebases a pull request's commits locally without pushing them, so their SHAs were never a head; they held the merged changes and stayed forever (#1207). Comparing each commit's patch id against the pull request's own commits proves the same change landed, and an unpushed fix still has no match
- Applies to: src/shipmill/worktrees.py, src/shipmill/gate.py, skills/*/SKILL.md, skills/github-pr-triage/references/reviewer-brief.md, skills/github-issue-triage/references/implementer-brief.md, worktrees, docs/specs/002-*
- Enforced by: the worktrees tests (with the implementing PR)
- Supersedes: D-24
- Superseded by: D-212

## D-92: The worktree prune matches patch ids with whitespace kept, and on a Git without that matches none

- Decided: 2026-11-16, in shipmill/shipmill#1213
- Rule: The prune of shipmill worktrees, by hand or by the gate, computes every patch id (the default branch window, the squash rule, and the own commits of a merged pull request, exact and without CHANGELOG.md) with patch-id --verbatim, never --stable, so a commit that differs from every landed one only in whitespace has not landed; on a Git that refuses --verbatim (older than 2.40), asked once per run, no commit lands by patch id and those worktrees stay KEPT, while ancestry and the heads of a merged pull request still prove landing; shipmill states no minimum Git version for this
- Why: Hashing with --stable drops whitespace, so an unpushed commit that only re-indented Python lines, a change of meaning, hashed the same as the landed commit and its worktree was removed with the change (#1213). Decided by `@romamo` on #1213 (option 1): keeping more worktrees on an old Git is safer than refusing to prune or removing unlanded work
- Applies to: src/shipmill/worktrees.py, src/shipmill/gitrepo.py, worktrees, worktree prune, docs/specs/002-*
- Enforced by: the worktrees tests of S-002-21 and S-002-22

## D-93: A relayed answer is read by one relay grammar, with Note: and Basis: lines the gate doesn't judge

- Decided: 2026-11-18, in shipmill/shipmill#1222
- Rule: As D-89, save how a relay by the --bot-login is read: by one grammar (needs-decision.md, The relay grammar), retro.py's parse_relay, which pr_gate.py's acceptance and the retro's count share. Past the Decision by header and an optional Answered in the session: line, the answer line is the first non-blank line: an option as listed (S-055-19, D-85 unchanged) or own: <text>, the person's own words, which takes no option; an optional Basis: item|round|standing line is recorded and changes no zone's outcome (a never zone stays MAINTAINER_ONLY, S-055-11); a line starting Note: ends what is read; the agent marker is ignored. Any other line before Note: (a paragraph, an HTML comment), a malformed Basis:, an empty own:, or an answer line of a number followed by words naming no option as listed, word for word, is not counted, and pr_gate.py prints needs-decision: relay not counted: format; the session that asks again puts <!-- shipmill:relay-refused format --> (or zone) and its visible Relay not counted line right under the zone line, and never puts the needs-decision label back without that comment. A relay of the header and one line takes the options it took before (only its reason line may now read format), and a person's direct reply reads as before. This refines D-89 (S-055-8's whole-reply reading) for relays only
- Why: Any note in a relay made it the person's own words, so the gate asked again with no fixed reason: relaying 1. Take every recommendation: items 1-7 as written read as the answer doesn't take the recommended option (#1222). A relaying session needs to keep what it verified on the thread, and a refusal the maintainer can read beats a silent re-ask. Decided by `@romamo` on #1222 (option 1, relayed 2026-11-18); making Basis: decide per zone is a later policy
- Applies to: skills/github-ship-watch/scripts/retro.py, skills/github-pr-triage/scripts/pr_gate.py, skills/github-issue-triage/references/needs-decision.md, skills/github-pr-triage/SKILL.md, docs/specs/055-landing-rules-in-code.md, needs-decision answers, Decision by
- Enforced by: tests/test_pr_gate.py and tests/test_retro.py (test_d93_*)
- Superseded by: D-228

## D-94: Private terms and secret sources live in a machine file outside every repo, and no session can switch the leak check off

- Decided: 2026-11-18, in shipmill/shipmill#1234
- Rule: As D-4, save the private terms and the secret sources the leak check reads: they live in one file on the machine, ~/.config/shipmill/private.toml, next to the App's key, never in .github/shipmill.toml or any file of a repo. Before it leaves the machine, a write through shipmill gh and a git push the delivery hook sees are refused with exit 2 when what they send names a listed term and the repo is public, or holds a secret's exact value or a known token format in any repo; a repo whose visibility can't be read counts as public, and a high-entropy string only warns. The check has no switch: no environment variable, flag, config key, or marker in the text turns a detector off or names another file, and a person's own terminal is the way through (spec 081). This refines D-4 for this one file and adds the leaks rule to the hook rules of D-54
- Why: An agent named a private project in a public issue, and the edit history and the notification emails can't be recalled (#1219); a name or key in a pushed commit costs a history rewrite. A list of private names in a public repo's config would publish the names it hides, so this setting can't follow D-4. A switch a session could set would be set by the agent the check exists for. The maintainer accepted the outcome on #1234 and widened it to code and secrets on #1219
- Applies to: src/shipmill/leaks.py, src/shipmill/app_gh.py, src/shipmill/doctor.py, hooks/delivery.py, hooks/hooks.json, docs/leaks.md, ~/.config/shipmill/private.toml, shipmill gh, git push, private terms, secrets
- Enforced by: tests/test_leaks.py (S-081-4, S-081-16) and the delivery hook tests (with the implementing PRs)

## D-95: A lane's close_milestone lets its release close its milestone and move what's left to the next

- Decided: 2026-11-18, in shipmill/shipmill#336
- Rule: A lane with milestone = true that also sets close_milestone = true lets its stable release of X, once tagged and published, close the open milestone titled X, first moving X's open issues to the open milestone titled the lowest stable version above X when one exists; with open issues and no such milestone it writes nothing and spec 022's overtaken rename applies. The release never creates a milestone or adds an issue the milestone didn't hold. Setting the key is the maintainer's decision to have the release edit that milestone, so no agent asks it again per release; without the key the release touches no milestone and status proposes the close. This refines D-32 and the scope zone's 'editing a milestone': a milestone stays the maintainer's list, and the key is the maintainer letting the release keep it in step with what shipped
- Why: A milestone tied to a release works once and then stops: nothing closes it when its version ships or moves what's left, so the lane loses its milestone trigger until the maintainer notices, a manual step G-1 leaves out (#336, seen in two repos in one week)
- Applies to: src/shipmill/land.py, src/shipmill/policy.py, src/shipmill/github.py, src/shipmill/status.py, milestones, docs/specs/068-*
- Enforced by: review, until spec 068 is built

## D-96: The merge method is the maintainer's setting, squash by default; the hook holds it

- Decided: 2026-10-29, in shipmill/shipmill#794
- Rule: A pull request lands with the method [agents] merge in .github/shipmill.toml names: "squash" (the default, and with no key) or "merge", a merge commit; any other value fails to load. Under either value the base of a stack (a pull request another open pull request is stacked on) lands with a merge commit, save under "squash" in a repo that doesn't allow merge commits, where it lands with a squash and its child is rebased; no pull request is rebase-merged. Where the repo's GitHub settings don't allow the method the setting names, the merge fails naming the setting and the repo setting, and never falls back to the other method. In a repo with [agents], the plugin's delivery hook refuses --squash under "merge" with the --merge command to run, as it refuses a rebase merge, and the messages that name a merge command name the setting's method. This supersedes D-33, whose rule it keeps as the default
- Why: The only way to get merge commits was to turn off squash merging in the repo's settings, which took the squash from people merging by hand too, and D-33's fallback was a rule the gate was told, enforced by review. Maintainers who review a branch as curated commits, or want each commit on its author's contribution graph, need merge commits; squash stays the default while agents don't shape their commits. The maintainer asked for the choice and accepted it with the hook and the no-fallback rule on #794 (spec 072)
- Applies to: skills/github-pr-triage/SKILL.md, skills/github-pr-triage/references/landing.md (Merge style), hooks/delivery.py, src/shipmill/agents.py, src/shipmill/cli.py, src/shipmill/app_gh.py, src/shipmill/doctor.py, [agents] merge, gh pr merge, shipmill gh pr merge
- Supersedes: D-33
- Enforced by: the delivery hook's merge-method and rebase-merge rules, and the tests of spec 072

## D-97: A walk of tier 3 reads the open expedite opportunities, though the change check covers the tier

- Decided: 2026-11-20, in shipmill/shipmill#1405
- Rule: As D-58, save that a gate's read of tier 3 with an [agents] table and a row an expedite outcome could be in (LAND_DUE, PRS_OPEN, AGENT_DRAFT) makes one gh issue list of the open issues labelled opportunity, planned, and expedite, as spec 070's "Taken first" asks; only when one is open does it also read their label events and sub-issues, and the closing issues of the tier's pull requests, in one GraphQL query each per chunk. With no expedite opportunity open the list is the tier's only read, and no other tier the change check covers gains a read. This refines D-58
- Why: Expedite work is taken first only if the walk knows which rows are an expedite outcome's, and the change check's query carries no labels of issues it doesn't list; one short read per walk of tier 3 costs well under a second. Decided by `@romamo` on #1405 (option 1, relayed 2026-11-20)
- Applies to: skills/github-ship-watch/scripts/watch_state.py, src/shipmill/gate.py, src/shipmill/walk.py, docs/specs/070-class-of-service.md, docs/specs/046-gate-work-queue.md, tier 3
- Enforced by: tests/test_expedite_order.py (test_s070_3_tier_3_marks_the_pull_request_closing_a_sub_issue_and_no_other)

## D-98: A gate without an App is unfinished setup, unless the owner chose identity host or none

- Decided: 2026-11-23, in shipmill/shipmill#1429
- Rule: shipmill-setup sets [agents] app_id before it installs the gate's launchd job, and an [agents] prompt with no app_id reads as an action in setup_state.py (AGENTS_NO_APP) and watch_state.py (GATE_NO_APP), never as done, unless [agents] identity records the owner's choice: identity = "host" skips the App check (setup goes on to the mode check, AGENTS_OK naming the host's login as the writer, and the watch reports no GATE_NO_APP), and identity = "none" with a gate prompt reads AGENTS_NO_WRITE, an action, since the gate's sessions stop at their first write; unchosen or identity = "app" without app_id stays AGENTS_NO_APP. The gate and launchd commands still run without an App
- Why: Spec 082 records host and none as the owner's final choice, yet setup's agents row still asked for an App and contradicted its own identity row, so setup never reached exit 0 on that choice (#1429). The reason for D-19 still holds where no choice is recorded. Decided by `@romamo` on #1429 (option 1, relayed 2026-11-23)
- Applies to: skills/shipmill-setup/SKILL.md, skills/shipmill-setup/scripts/setup_state.py, skills/github-ship-watch/scripts/watch_state.py, [agents] app_id, [agents] identity, shipmill status
- Enforced by: the setup_state.py and watch_state.py tests (with the implementing PR)
- Supersedes: D-19

## D-99: A pull request that raises an [autonomy] stage level is in decision-policy

- Decided: 2026-11-23, in shipmill/shipmill#1457
- Rule: A pull request whose .github/shipmill.toml raises the effective level of any [autonomy] stage between the merge base and the head (observe < propose < act, as shipmill autonomy resolves it with defaults and the [agents] prompt reading, the hold left out), or adds a deploy.<env> stage above its default, falls in the decision-policy zone and so is never: the App may prepare it and the maintainer merges it by hand. A change that only lowers levels or keeps the effective levels (a reorder, a comment, a migration writing what the prompt already gives) stays in security. This narrows D-48's "[autonomy] stays as it is" to the stage levels' names and mapping; the rest of D-48 holds
- Why: With security = "notify" an agent could raise its own stage level and land it on a notice and a veto window, while [decisions], the question one level down, is fixed at never; four connected repos run security at notify (#1457). Lowering a level stays fast so an emergency step back never waits on a hand merge. Decided by `@romamo` on #1457 (option 1, relayed 2026-11-23)
- Applies to: src/shipmill/classify.py, src/shipmill/decide.py, docs/specs/030-decision-policy.md, [autonomy], decision-policy zone
- Enforced by: tests/test_classify.py (with the implementing PR)

## D-100: The gate records how each handed session ended, and a usage limit or a rejected token pauses the credential on the whole host

- Decided: 2026-11-24, in shipmill/shipmill#1512
- Rule: As D-87, save what handed.json and the host hold (spec 089): each hand records how its session ended, read from its stream-json log (ok, limit, auth, error), and only a hand whose session ended ok can turn idle; the others drop on the tick that records the end. A limit or auth end writes a pause for the session's credential in $XDG_STATE_HOME/shipmill/claude/<credential>.json, keyed by a hash of the token file's content and never holding the token, which every gate on the host reads before it launches; a limit pause lifts on a /usage probe that shows room, else at resetsAt, an auth pause when the token changes. An error end retries after 15 minutes, 1 hour, and 4 hours before DEAD_STREAK holds the item for retry_hours. An idle subject whose newest waits-on marker by the bot names an item changed since the hand is handed again. DEAD_WITHIN no longer decides a headless session's end. This refines D-87
- Why: On 2026-11-24 every agent pull request in shipmill/shipmill waited on nothing for a day: sessions killed by a usage limit left hands that turned idle, since handed.json didn't say the session never ran (#1512). A limit belongs to the account, so each gate and each item learning it alone wastes attempts, and a replaced token cleared nothing. The pause file is the first state shared between gates on a host, kept to the credential's pause
- Applies to: src/shipmill/gate.py, src/shipmill/walk.py, src/shipmill/status.py, skills/github-ship-watch/scripts/watch_state.py, docs/specs/089-gate-wait-by-cause.md, handed.json, [agents] retry_hours
- Enforced by: tests of spec 089 (test_s089_*), with the implementing PRs

## D-101: A pull request in protected or security may earn a lower level on its evidence, within a bound the maintainer writes

- Decided: 2026-11-24, in shipmill/shipmill#1432
- Rule: Refines D-48: a zone's level from the base may be lowered for one pull request only to the bound [decisions.earned] sets for protected or security, never below the zone's floor, and only when its four pieces of evidence hold (a required check that proves, at most max_lines changed, no raised area, no ceiling path); a never level, any other zone, a change given as --files, and the [autonomy] land ceiling (D-51) never earn, and a release shipmill operate marks failed raises the areas it touched through the area-record zone until clean_releases clean releases clear them
- Why: Zone levels set by hand made the maintainer choose between approving every pull request in a zone and trusting every one; evidence read from the forge and the checkout lets a safe change land lower while a bound the maintainer writes and fixed ceiling kinds keep risky ones asking (#1305)
- Applies to: src/shipmill/decide.py, src/shipmill/classify.py, src/shipmill/earned.py, src/shipmill/area_record.py, src/shipmill/review_record.py, skills/github-issue-triage/scripts/decisions.py, docs/specs/083-earned-landing-level.md, [decisions.earned], [decisions] clean_releases, area-record zone
- Enforced by: tests of spec 083 (test_s083_*) and tests/landing/seeded.toml, with the implementing PRs

## D-102: A public write is checked for private repositories by name, and an agents repo refuses public writes while the private terms file is missing

- Decided: 2026-11-24, in shipmill/shipmill#1480
- Rule: As D-94, save what a missing file means: shipmill gh refuses a write to a public repo with exit 2 when its text names an owner/name repository the token at hand reads as private (one that can't be read is not counted as private), with or without the private terms file; and in a repo whose .github/shipmill.toml has an [agents] section, a write to a public repo is refused with exit 2 while ~/.config/shipmill/private.toml is missing, the error naming that file and that an empty one is enough. A repo without [agents] keeps reading a missing file as no terms, with doctor's warning
- Why: Without the file every public write passed the leak check, and issue bodies naming private repositories were posted after the check shipped (#1480); a new machine running agents should not leak by default, at the cost of one setup step. Decided by `@romamo` on #1480 (option 1, relayed 2026-11-24)
- Applies to: src/shipmill/leaks.py, src/shipmill/app_gh.py, src/shipmill/doctor.py, docs/specs/081-outgoing-leak-check.md, ~/.config/shipmill/private.toml
- Enforced by: the leaks and app_gh tests (with the implementing PR)
- Superseded by: D-107

## D-103: A relayed veto counts as the maintainer's own

- Decided: 2026-11-24, in shipmill/shipmill#1482
- Rule: A relay by the --bot-login in D-93's grammar, naming a maintainer in its Decision by line, posted after an item's decided marker, whose answer line is own: veto or own: veto <text> (or whose answer line starts with the word veto), reads as that maintainer's veto (spec 030): triage_state.py reads the item VETOED and pr_gate.py holds every pull request on the vetoed decision until a veto-handled comment follows it, as for a veto the maintainer posts; a relay naming no trusted person, or out of the grammar, counts as no veto
- Why: A relayed answer to a question already counts (D-93), but a relayed veto did not, so a vetoed security default nearly landed with nothing holding it (#1482); a veto given in chat should stop a merge as one written on the item does. Decided by `@romamo` on #1482 (option 1, relayed 2026-11-24)
- Applies to: skills/github-issue-triage/scripts/triage_state.py, skills/github-pr-triage/scripts/pr_gate.py, skills/github-ship-watch/scripts/retro.py, docs/specs/030-decision-policy.md, skills/github-issue-triage/references/needs-decision.md
- Enforced by: the triage_state.py and pr_gate.py tests (with the implementing PR)
- Superseded by: D-230

## D-104: An agent never decides on its own on an item that names a published vulnerability

- Decided: 2026-11-24, in shipmill/shipmill#1483
- Rule: shipmill gh refuses with exit 2 a comment holding the shipmill:decided marker on an issue or pull request whose body or comments name a CVE- or GHSA- id, its error pointing to the needs-decision question instead, so such a decision is asked whatever the zone's level; the same comment on an item naming neither posts as before. This refines D-48
- Why: On an item naming a CVE, triage read the advisory as unfindable, posted a decided keeping the affected feature on, and a later session closed the safe fix for contradicting it until the maintainer vetoed it (#1483); a security default on a published vulnerability is a one-way door for users, and spec 030's zones don't detect it. Decided by `@romamo` on #1483 (option 1, relayed 2026-11-24)
- Applies to: src/shipmill/app_gh.py, docs/specs/030-decision-policy.md, shipmill:decided
- Enforced by: the app_gh tests (with the implementing PR)

## D-105: Spec 087 follows what the macOS probe showed Claude Code's sandbox can do

- Decided: 2026-11-25, in shipmill/shipmill#1524
- Rule: A sandboxed headless session's env sets GH_CONFIG_DIR to <state dir>/gh-config, created empty before the launch, and ~/.config/gh/hosts.yml stays denied; its uv cache is ~/.cache/shipmill/<owner>-<repo>/uv, outside the git dir, in allowWrite; before a sandboxed launch a permissions.allow entry for Edit or Write that is bare or names a path outside the write scope, in the checkout's or the user's settings, fails the tick as a sandbox key does (S-087-13); tunnels (S-087-10) wait for a follow-up probe that finds the setting opening one local port (#1588), and the rest of spec 087 builds without them
- Why: The probe on Claude Code 2.1.330 (#1585) showed gh can't start with hosts.yml denied, a bare Edit or Write in user settings merges in and writes outside the scope, a sandboxed command reaches no local port, and Claude Code renames links inside a .git folder after a sandboxed command, which broke a uv cache under the common dir. Decided by `@romamo` on #1524 (option 1, accept all four)
- Applies to: docs/specs/087-headless-sandbox.md, src/shipmill/sandbox.py, src/shipmill/gate.py, [agents.sandbox] tunnels
- Enforced by: tests of spec 087 (test_s087_*), with the implementing PRs

## D-106: An allowance edited after the pull request opened holds it

- Decided: 2026-11-25, in shipmill/shipmill#1570
- Rule: pr_gate.py reads each comment's lastEditedAt with the issue threads it already reads; a counting comment of spec 085 (the newest-wins Triage: **implement** or Proposed plan: comments by the --bot-login or an OWNER, MEMBER, or COLLABORATOR, created before the pull request) whose lastEditedAt is at or after the pull request's createdAt holds an agent's pull request, NEEDS_DECISION, with files: the allowance on #N changed after this pull request opened, whatever the edit says, lifted only by the maintainer's answer as S-085-9 lifts any files: line; a counting comment edited before the pull request opened, or never edited, counts as before, and an edited comment that doesn't count holds nothing. The edit history (userContentEdits) is not read
- Why: Spec 085 fixed the allowance when the work starts by the comment's createdAt alone, so editing the verdict after the pull request opened widened what the agent may touch without the maintainer's answer (#1570). Holding is cheaper and stricter than reconstructing the text as it stood when the pull request opened. Decided by `@romamo` on #1570 (option 1, relayed 2026-11-25)
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, docs/specs/085-allowed-files.md
- Enforced by: the pr_gate.py tests (with the implementing PR)

## D-107: A private repository is named in the private terms file, not only read through the token at hand

- Decided: 2026-11-25, in shipmill/shipmill#1595
- Rule: As D-102, save what counts a referenced owner/name as private: shipmill gh refuses a write to a public repo with exit 2 when its text names an owner/name that the repos key of ~/.config/shipmill/private.toml lists (an owner/name entry, or owner/* for every repo of an owner), whatever any token reads, or that the token at hand reads as private; one neither listed nor read as private is not counted, so the App's installation token still adds what it can see and no other credential is read on the write path; shipmill doctor warns while a checkout whose .github/shipmill.toml has an [agents] section reads a private file that lists no repos. D-102's refusal while the file is missing stays
- Why: A gate session writes with the App's installation token, which reads every private repo outside its installation as a 404, so the token-only check caught nothing on the writes #1480 reported; a list on the machine needs no new credential in a sandboxed session, where the person's gh login is denied (spec 087)
- Applies to: src/shipmill/leaks.py, src/shipmill/app_gh.py, src/shipmill/doctor.py, docs/specs/081-outgoing-leak-check.md, docs/leaks.md, ~/.config/shipmill/private.toml
- Enforced by: review, until #1595's tests
- Supersedes: D-102

## D-108: An answer carries over a rebase that only brought main's changes

- Decided: 2026-11-25, in shipmill/shipmill#1587
- Rule: pr_gate.py counts an answer on a pull request for a later head, beyond S-055-5's equal patch, when every approved spec the pull request edits passes specs.py same-approval between the answered head and the judged head, and the change between those two heads is exactly main's change between their two merge-bases, compared file by file on the lines git diff adds and removes; its line then reads answer carried over from <sha7>: only main's changes since; any other difference asks again, and same-approval alone carries nothing
- Why: #1502 and #1506 were asked the same rule-departure question three times, each after a rebase that only resolved a conflict with main and left the approved spec text unchanged; a conflict resolution that also changed the code must still ask, since the answer judged the old code
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, skills/github-issue-triage/scripts/specs.py, docs/specs/055-landing-rules-in-code.md
- Enforced by: review, until #1587's tests
- Superseded by: D-140

## D-109: An answer given before an agent's pull request opened never widens its files

- Decided: 2026-11-25, in shipmill/shipmill#1604
- Rule: pr_gate.py lifts a files: line of spec 085 only on an answer that covers the judged head by its question's <!-- shipmill:head <sha> --> line or by S-055-5's same change; an accepting answer on an issue the pull request names, given before the pull request opened, keeps lifting the pull request's other asks as spec 055 says, but no files: line
- Why: An answer to a design question on the issue judged the plan before any work existed; letting it widen what the build may touch would make the files check bite only on issues the maintainer never answered, against spec 085's rule that nothing but the maintainer's answer on the pull request widens its allowance
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, docs/specs/085-allowed-files.md
- Enforced by: review, until #1604's tests
- Superseded by: D-131

## D-110: A pull request that widens [agents.sandbox] is security at ask, whatever [decisions] sets

- Decided: 2026-11-25, in shipmill/shipmill#1528
- Rule: Refines D-48: a pull request whose .github/shipmill.toml adds an entry under [agents.sandbox] (a domains, read or write entry, a tunnel, or any value the merge base's table lacks, compared raw, so a malformed or unknown entry counts too, and an entry of a key the merge base refused or a table that failed its load counts as lacking, since its sessions ran without it), or whose config doesn't parse on a side, is classified in the security zone at ask at least, whatever [decisions] security sets, and an earned level of D-101 never lowers it; a stricter level (never) stays. A change that only removes or reorders entries follows [decisions] security, and security's floor stays notify for every other change
- Why: Spec 087's escape widens what a sandboxed headless session can read, write and reach; landed at notify, an agent could open the sandbox it runs in without the maintainer's answer, so a widening waits for it while a narrowing costs nothing to land
- Applies to: src/shipmill/classify.py, src/shipmill/earned.py, src/shipmill/decide.py, src/shipmill/sandbox.py, skills/github-pr-triage/scripts/pr_gate.py, docs/specs/087-headless-sandbox.md, [agents.sandbox], [decisions] security
- Enforced by: tests/test_classify_sandbox.py (test_s087_11_*)

## D-111: An idle subject wakes when what it waits on changes, or is handed once after idle_days when it names nothing; a parked issue returns to triage after parked_days

- Decided: 2026-11-25, in shipmill/shipmill#1613
- Rule: As D-87 and D-100, save how parked work wakes (spec 092): an idle hand records the item its subject's newest waits-on marker by the bot names (waits in handed.json), and the change check reads those items' updatedAt in one GraphQL query per 100, only when an idle hand names one, an item updated since the hand being a change that hands the subject again. An idle subject that names no open item to wait on is handed once more after [agents] idle_days (default 3, 0 never), its hand marked wake, to act, post its hold with the marker, or ask one needs-decision question naming the step that clears it; a hand with wake is never handed on time again until the subject changes. triage_state.py reads a TRIAGED issue with nothing new for [agents] parked_days (default 7, 0 never) as PARKED_DUE, a tier 6 action, save a goal plan and an opportunity. The gate writes nothing to GitHub to wake anything. This refines D-87 (an idle subject no longer waits with no ceiling when it names nothing) and D-58 (the change check gains one read)
- Why: Work the gate parked waited until someone read a report: a pull request held by an upstream report sat six days after one idle session, its chain and a goal behind it, and a recovered incident stayed open 12 days (#1613). A wake on what the subject waits on keeps spec 061's saving (#969), and one hand per idle stretch bounds the cost of the rest
- Applies to: src/shipmill/walk.py, src/shipmill/gate.py, src/shipmill/agents.py, src/shipmill/item_status.py, skills/github-ship-watch/scripts/watch_state.py, skills/github-issue-triage/scripts/triage_state.py, docs/specs/092-parked-work-wakes.md, docs/specs/061-gate-starts-on-change.md, handed.json, [agents] idle_days, [agents] parked_days
- Enforced by: tests of spec 092 (test_s092_*), with the implementing PRs

## D-112: A session that ended ok after an outside failure records that failure, and a GitHub limit or a full disk pauses the host

- Decided: 2026-11-25, in shipmill/shipmill#1644
- Rule: Refines D-100: before a session's end is recorded ok, the tick reads its log's failed tool results and the last result's permission_denials; GitHub's rate limit ends it github_limit, No space left on device disk, a denied permission permission, and a network failure error, in that order, and any other failed tool call keeps it ok. A github_limit, disk, or permission hand drops on the tick that records it, never turns idle, and counts no attempt toward DEAD_STREAK or the error backoff. A github_limit or disk end writes a pause for the host in $XDG_STATE_HOME/shipmill/host/<cause>.json that every gate on the host reads before it launches: github_limit lifts once gh api rate_limit shows core and graphql remaining, else at the reset it recorded or an hour on, disk once the checkout's file system has 2 GiB free. A permission end sends one notification per denied tool, recorded in the gate's denied.json, and the gate keeps launching
- Why: Sessions that a GitHub rate limit, a full disk, or a headless denial stopped ended ok, and their subjects turned idle as if they had chosen to write nothing (#1644); none of those causes is the item's or clears by a change on it, and a GitHub limit or a full disk belongs to the host, so each gate and item learning it alone wastes sessions
- Applies to: src/shipmill/gate.py, src/shipmill/walk.py, src/shipmill/host_pause.py, src/shipmill/status.py, src/shipmill/item_status.py, skills/github-ship-watch/scripts/watch_state.py, docs/specs/095-gate-outside-failure-ends.md, handed.json
- Enforced by: tests of spec 095 (test_s095_*), with the implementing PR

## D-113: A denied permission notifies and ends no session

- Decided: 2026-11-25, in shipmill/shipmill#1644
- Rule: Supersedes D-112's permission end: a denied permission, in the last result's permission_denials or a failed tool result, is no end. A session that met one keeps the end spec 089 and D-112's other causes give it (ok, idle as before, when nothing else stopped it), and its hand follows that end. Once a headless session ended with a result, whatever its end, the gate records each denied tool once in its denied.json and, with notify on, sends one notification per tool not yet recorded, naming the session, the tool, and the command's first line cut at 120 characters. D-112's github_limit, disk, and network ends and the host's pause stand
- Why: In one host's gate logs of 14 days, 1006 of 1109 sessions whose result was no error listed a denied Bash or Monitor call. As an end that drops its hand, a denial would have handed nearly every ok session again on every tick, with no ceiling, undoing spec 061's change-gated launches (#1648's review). A denial is a gap in the allowlist for the maintainer to close, which a notification reaches, not a fault of the item
- Applies to: src/shipmill/gate.py, src/shipmill/walk.py, skills/github-ship-watch/scripts/watch_state.py, docs/specs/095-gate-outside-failure-ends.md, handed.json, denied.json
- Enforced by: tests of spec 095 (test_s095_1_*, test_s095_7_*), with the implementing PR
- Superseded by: D-134

## D-114: An accepted goal plan's existing items of this repository become its sub-issues

- Decided: 2026-11-26, in shipmill/shipmill#1706
- Rule: Refines D-38 and spec 028 (S-028: an existing item is left as it is, except for the milestone): once the maintainer accepts a goal plan, product intake links each existing item of this repository, open or closed (for a partially accepted plan, spec 096, only its kept items), as a sub-issue of the plan, as it does for a filed item, and only then posts the filed line; intake_state.py reads the plan PLAN_ACCEPTED while such an item isn't linked, its note naming them, so a resumed pass doesn't repeat the links. An existing item that already has another parent, or lives in another repository, is named in the filed line and not linked. The plan then waits on its children and, once they close, product intake reports its outcome and closes it as spec 097 says
- Why: An accepted plan whose items were all existing had no children, so intake read it PLAN_FILED with nothing to file and the plan stayed on the maintainer's list for good (#1706). Linking them gives every plan one way to wait on its work and to close. Zone rule-departure, decided by `@romamo`'s answer on #1706 (option 1, relayed 2026-11-26)
- Applies to: skills/product-intake/SKILL.md, skills/product-intake/references/plan.md, skills/product-intake/scripts/intake_state.py, docs/specs/028-plan-from-goals.md, docs/specs/097-plan-outcome.md
- Enforced by: review, until #1706's tests

## D-115: An opportunity's accept and decline may be the App's, on a relay of the maintainer's

- Decided: 2026-11-27, in shipmill/shipmill#1789
- Rule: Refines the intake rule that an opportunity becomes planned work only when the maintainer accepts it, and spec 107's line that `planned` is a person's label no agent adds: a session that heard the maintainer accept or decline an opportunity may add `planned`, or close it as not planned, as the App, only through `shipmill opportunity accept` or `decline` (spec 108), which first posts the App's relay naming the maintainer (D-68, D-93). The relay is the record of who decided: `decline_reason` reads a relayed decline's reason from its line, and credit (S-049-6) credits the maintainer the relay names when the App added `planned`. An agent never adds `planned` or declines an opportunity on its own
- Why: A session that heard the maintainer's accept left the label to them, or labelled with no record of who decided, and a relayed decline read its header as the reason (#1789). Decided by `@romamo` in a session on 2026-11-27
- Applies to: src/shipmill/moves.py, src/shipmill/credit.py, skills/product-intake/scripts/intake_state.py, skills/product-intake/SKILL.md, docs/specs/107-relayed-answer.md, docs/specs/108-lifecycle-moves.md
- Enforced by: review, until spec 108's tests

## D-116: A project's check runs by reading alone, and a check that didn't run is never closed at decided

- Decided: 2026-11-28, in shipmill/shipmill#1852
- Rule: Refines spec 042's check rules for a project's check issue (spec 106): its ## Check is written so it runs by reading alone, on existing issues and pull requests that already show the behaviour, or by reading the result of the released package's test that reproduces the project's repro. A check whose only form is a write (an issue, a label, a pull request, a deploy) says so in its issue and goes to the maintainer through the needs-decision protocol at once, with the options leave it open and close it unchecked. A session never closes a check that didn't run at a decided comment, whatever the zone's level; it closes one only on the maintainer's close it unchecked answer
- Why: Two project checks (#1796, #1797) were filed with a ## Check that starts with a write, which spec 042 says a check never does, and their sessions closed them at a decided comment instead of asking. Zone rule-departure, decided by `@romamo`'s answer on #1852 (option 1, relayed 2026-11-28)
- Applies to: skills/product-intake/SKILL.md, skills/product-intake/references/plan.md, skills/github-issue-triage/references/triage-rubric.md, skills/github-issue-triage/references/needs-decision.md, docs/specs/042-parent-check.md, docs/specs/106-goal-plan-project-states.md
- Enforced by: review, and tests/test_read_only_checks_docs.py for the instructions

## D-117: idle_days and parked_days apply their defaults without the keys, an exception to D-63

- Decided: 2026-12-01, in shipmill/shipmill#1663
- Rule: As D-63, save for [agents] idle_days and parked_days (spec 092): their defaults, 3 and 7, apply to every config with an [agents] table, one that sets neither key included, so a repo's gate wakes idle subjects and returns parked issues to triage on the upgrade alone; 0 turns each off; every other new default still follows D-63. This refines D-63
- Why: Spec 092's outcome is that parked work wakes in every connected repo, which the maintainer approved with the spec (D-111); an opt-in would leave it off everywhere until each repo sets a key, and the one-time burst of woken hands after the upgrade is accepted
- Applies to: src/shipmill/agents.py, src/shipmill/walk.py, src/shipmill/gate.py, skills/github-issue-triage/scripts/triage_state.py, docs/specs/092-parked-work-wakes.md, [agents] idle_days, [agents] parked_days
- Enforced by: tests/test_parked_wakes.py (S-092-1)

## D-118: A gate tick pre-checks with conditional REST reads before its change check, and reuses the hold read between change checks

- Decided: 2026-12-01, in shipmill/shipmill#1697
- Rule: This refines D-58, which stands for what the change check reads and how the walk goes; it changes only when the change check and the hold read run. A shipmill gate tick's first GitHub read is a pre-check: conditional REST reads (If-None-Match) of the newest updated issue or pull request, the default head, the latest release, each watched workflow's newest 10 runs (the policy's release workflow and each [operate] workflow), and the repo's newest 10 Actions runs, each reduced to a digest kept in precheck.json. The change check of D-58 is unchanged in what it reads (one GraphQL query since the cursor and one runs read per watched workflow) and still walks the tiers as D-58 says, but it runs only when the pre-check moved, a move is pending, a gate-side change is due, or 60 minutes passed since the last one, and at most once in any --every minutes (default 15). The hold (gh issue list) is read on each tick that runs the change check, before it, and kept in precheck.json; a tick that runs no change check decides HELD, busy, still working, or QUIET from the kept hold and reads nothing else from GitHub. A launch only ever follows a change check, so a launch always follows a fresh hold read (D-15). shipmill launchd runs the gate every --check-every minutes (default 5) and passes --every to it
- Why: Spec 103 (#1626): a change waited up to 15 minutes for the next tick, and polling more often multiplied the change check's GraphQL points. 304 answers cost no rate limit, so a pre-check every 5 minutes notices a change within minutes at no more GraphQL points an hour; reading the hold on every tick would cost 12 GraphQL requests an hour at 5 minutes. The maintainer took every recommendation of spec 103 on shipmill/shipmill#1697 (item 1, this refinement of D-58), with the default pre-check interval set to 5 minutes, not 2, to keep uvx starts down across a host's gates
- Applies to: src/shipmill/walk.py, src/shipmill/gate.py, src/shipmill/agents.py, src/shipmill/github.py, src/shipmill/cli.py, src/shipmill/launchd.py, skills/github-ship-watch/scripts/watch_state.py, skills/github-ship-watch/scripts/precheck.py, skills/github-ship-watch/SKILL.md, skills/shipmill-setup/SKILL.md, docs/install.md, docs/specs/046-*, docs/specs/103-*, shipmill gate, shipmill launchd, [agents] sweep_hours, cursor.json, sweep.json, handed.json, precheck.json
- Enforced by: the tests of spec 046, S-046-3's in tests/test_gate_walk.py, and spec 103's S-103-1 to S-103-11 (built in shipmill/shipmill#1949)

## D-119: A pull request lands only on a head that holds its base's tip

- Decided: 2026-12-01, in shipmill/shipmill#1944
- Rule: pr_gate.py reads a pull request that would otherwise be READY as BLOCKED, with a behind: line, while its head lacks the current tip of the branch it targets, read with GitHub's compare; github-pr-triage rebases or updates it and its CI runs again before it lands
- Why: Two pull requests green on stale bases merged minutes apart and turned main red together (#1596, #1593); a repository ruleset would do it server-side but each connected repo would have to set one
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, skills/github-pr-triage/references/landing.md
- Enforced by: pr_gate.py's behind check, tests/test_pr_gate.py test_1944_*
- Zone: contract-change (notify, veto until 2026-12-02T14:00:00Z)

## D-120: shipmill gh posts a relayed answer only under a question

- Decided: 2026-12-01, in shipmill/shipmill#1947
- Rule: shipmill gh refuses with exit 2 a relay with an answer line on an item that has no needs-decision question by the App or an OWNER, MEMBER, or COLLABORATOR; the spec 107 and 108 commands relay through their own route, and a veto relay after a decided marker passes
- Why: A relay posted before its question is no answer (S-055-5), so the gate asked again and the answer was relayed twice (#1718, #1719, #1775); refusing at the write tells the session at once and keeps the answer bound to its question
- Applies to: src/shipmill/app_gh.py, src/shipmill/cli.py, src/shipmill/answer.py
- Enforced by: app_gh.py's relay-question hold, tests/test_app_gh_relay_question.py
- Zone: contract-change (notify, veto until 2026-12-02T14:00:00Z)

## D-121: A files: hold reads the issue an agent's branch names

- Decided: 2026-12-01, in shipmill/shipmill#1943
- Rule: pr_gate.py's spec 085 files: check takes the issues the pull request's body links and the issue an agent branch's name gives, <prefix>/<N>-<slug>, and applies each one's allowance, so editing the body never drops the hold
- Why: An agent dropped its Part of line from the body and the files: hold cleared (#1720); the branch name stays with the pull request, and needs no stored state
- Applies to: skills/github-pr-triage/scripts/pr_gate.py
- Enforced by: pr_gate.py's scoped_issues, tests/test_pr_gate.py test_1943_*
- Zone: contract-change (notify, veto until 2026-12-02T14:00:00Z)

## D-122: The gate deletes a session log not written for 30 days

- Decided: 2026-12-01, in shipmill/shipmill#1965
- Rule: Each real tick deletes `sessions/<uuid>.log` in the gate's state folder once it was not written for 30 days, save the logs of the session gate.json names and of every session handed.json names; its end is kept in `sessions.jsonl`, which, with `ticks.jsonl`, keeps 30 days of records. This replaces spec 005's "the gate never deletes a session's log"
- Why: Kept forever, the logs grew to about 1.4 GB on one Mac by 2026-12-01; what a person asks of an old session (when it ended, how, at what cost) is in the journal, and `claude --resume` reads Claude Code's own transcript, not this log. The maintainer accepted a retention limit for the logs on 2026-12-01
- Applies to: src/shipmill/gate.py, src/shipmill/history.py, sessions/<uuid>.log, docs/specs/005-headless-mode.md
- Enforced by: history.py's prune_logs, tests/test_history.py test_s113_5_*

## D-123: A request handed to product intake is spared parked_days like an opportunity

- Decided: 2026-12-01, in shipmill/shipmill#1970
- Rule: Refines D-111, which stands otherwise: under [agents] parked_days, triage_state.py keeps reading TRIAGED, never PARKED_DUE, a user's request that triage handed to product intake, read as an issue whose newest triage comment by an OWNER, MEMBER, or COLLABORATOR or the bot has the verdict opportunity, as it does a goal plan and an opportunity, whatever its age. It costs no extra GitHub read, and a triage comment by anyone else spares nothing (D-16)
- Why: Such a request waits on the maintainer's accept or decline of the opportunity that groups it, as the opportunity itself does (S-092-12's reason); parked, the gate would start a session told to plan, postpone, or close work that waits on the maintainer, and queue and status --item would lose its link to the opportunity (S-094-6). Zone rule-departure, decided by `@romamo`'s answer on #1970 (option 1, Spare it, relayed 2026-12-01)
- Applies to: skills/github-issue-triage/scripts/triage_state.py, skills/github-ship-watch/scripts/watch_state.py, docs/specs/092-parked-work-wakes.md, [agents] parked_days
- Enforced by: review, until #1970's tests (tests/test_parked_due.py, test_s092_12_*)

## D-124: GitHub's limits are kept per bucket on a host, and a paused bucket reads nothing

- Decided: 2026-12-02, in shipmill/shipmill#2014
- Rule: Refines D-112, which stands otherwise: a github_limit pause is per bucket, the App's installation on an owner (`app-<app id>-<owner>`) or the host's gh login (`host`), in $XDG_STATE_HOME/shipmill/host/github_limit/<bucket>.json, and lifts on gh api rate_limit read with that bucket's own token, else by the clock. Every gh call shipmill makes or hands out (the session's gh helper, shipmill gh, a tick's reads, the reports) goes through one entry point that keeps a ledger per bucket (host/github/<bucket>.json, read with the free gh api rate_limit), refuses a call at its priority's reserve (write 0, session 5%, tick 10%, report 20%), waits out a reset up to 5 minutes away, and runs writes one at a time under a flock per bucket, a second apart. While the gate's bucket is paused or at the tick reserve, a tick makes no GitHub read and launches nothing (spec 114)
- Why: On 2026-12-02 the host's pause probed the host login's budget while the App installation's was the one spent, lifted after 4 minutes, and ticks kept reading during it (#2014). A host serves several installations and a login with separate budgets, so one record per host holds gates whose budget has room and misses the one that ran out. Zone rule-departure, accepted by `@romamo` in chat on 2026-12-02 (the whole proposal of #2014, relayed by Claude Code)
- Applies to: src/shipmill/github_budget.py, src/shipmill/host_pause.py, src/shipmill/sandbox.py, docs/specs/087-headless-sandbox.md, src/shipmill/gate.py, src/shipmill/tick_read.py, src/shipmill/app.py, src/shipmill/cli.py, skills/github-ship-watch/scripts/watch_state.py, skills/github-ship-watch/scripts/retro.py, docs/specs/095-gate-outside-failure-ends.md, docs/specs/114-github-budget.md
- Enforced by: tests of spec 114 (test_s114_*), with the implementing PR

## D-125: The sweep alone builds the goal report, and a failed gather reads the last good one, stale

- Decided: 2026-12-02, in shipmill/shipmill#2021
- Rule: Refines S-028-19 and S-110-2 for the gate's sweep, which stand otherwise. The gate's tier 4 and tier 6 reads never build the goal report (spec 027's `retro.py gather --goals`): their trusted-only plan read runs `intake_state.py --plans --projects --no-goal-triggers`, and the report is the sweep's, read by tier 7 from `sweep.json` (D-58). The sweep runs intake with `--stale-report`: each report that reads well is kept in `<git-common-dir>/shipmill/goal-report.json` with its repo and time, and a gather that fails reads the kept report instead of exiting 2, printing one `goal report stale:` stderr line that names the failure and the kept report's time, which the gate passes on to its log. A kept report that is missing, another repo's, malformed, or older than 7 days still exits 2. Every other read of the report (`shipmill status`, `goals report`, an `--item` read of a goal) exits 2 on a failed gather as before
- Why: Every tick that read tier 4 or 6 built the report only to learn which plan issues are untrusted: minutes per read (a tier 6 read took 207 s, the report 353 s of a 361 s intake run, on 2026-12-02), and one GitHub 502 inside it failed the whole tick (#2021). A report a few hours old serves tier 7's PLANS and DIRECTION_DUE as well as a fresh one, and the week it reads changes slowly. Zone rule-departure, accepted by `@romamo` in chat on 2026-12-02 (relayed by Claude Code)
- Applies to: skills/github-ship-watch/scripts/watch_state.py, skills/product-intake/scripts/intake_state.py, src/shipmill/gate.py, docs/specs/028-plan-from-goals.md, docs/specs/110-watch-goal-status.md
- Enforced by: tests/test_goal_report_sweep.py (#2021)
- Superseded by: D-165

## D-126: Setting [agents.sandbox] local_ports to false follows [decisions] security

- Decided: 2026-12-02, in shipmill/shipmill#1664
- Rule: Refines D-110, which stands otherwise: a pull request whose only change to [agents.sandbox] or [agents.sandbox.grant] removes entries or sets local_ports to false (from true or from unset) is a narrowing and follows [decisions] security, as S-087-11 says; D-110's raw comparison doesn't count local_ports = false as a value the merge base lacks. Setting local_ports to true, or adding a domain, path, tunnel, or grant entry, is still security at ask
- Why: local_ports = false opens nothing, so asking for it costs the maintainer a question on a change that only narrows; S-087-11 (amended in #1616) and D-110 disagreed only on this value. Zone rule-departure, decided by `@romamo`'s answer on #1664 (option 1, Follow S-087-11, relayed 2026-12-02)
- Applies to: src/shipmill/classify.py, docs/specs/087-headless-sandbox.md, [agents.sandbox] local_ports, [decisions] security
- Enforced by: tests/test_classify_sandbox.py (test_s087_11_local_ports_false_or_a_removed_grant_entry_follows_decisions_security)

## D-127: The prune removes a finished pull request's worktree directory and keeps its branch when its commits can't be matched

- Decided: 2026-12-03, in shipmill/shipmill#1926
- Rule: worktrees --prune removes the directory of a worktree whose pull request (found as D-91 finds it) merged or closed unmerged, when it has no uncommitted or untracked changes and no live session, even when its commits aren't proven landed, and keeps its local branch, naming the commits not proven landed; a worktree with uncommitted changes, an open pull request, or a live session stays kept, and one whose commits are all proven landed goes with its branch as D-91 says. This refines D-91: what it proves landed is unchanged, and its keep rule now keeps the branch, not the directory, of a clean worktree whose pull request is finished
- Why: A branch rewritten after a subagent committed (a rebase with a resolved conflict, a squash in another worktree) never matches the merged pull request by SHA or patch id, so D-91 kept its worktree for good: 13 such worktrees, about 8 GB, in one gated repo. The disk is the checkout, not the commits: the kept branch loses nothing committed, and git worktree add brings it back
- Applies to: src/shipmill/worktrees.py, src/shipmill/gate.py, worktrees, docs/specs/002-*
- Enforced by: the worktrees tests (with the implementing PR)
- Superseded by: D-246

## D-128: The leak check lets a URL password that is a well-known placeholder word pass

- Decided: 2026-12-03, in shipmill/shipmill#1940
- Rule: A URL password that is, ignoring case, exactly password, passwd, changeme, secret, example, or only x characters passes the leak check like the templated forms; any other literal URL password of 8 characters or more is still refused (S-081-6)
- Why: A documentation example with a placeholder password blocked shipmill gh writes and pushes twice in one day (#1931), and the check has no switch (D-94), so each false positive costs a person's push; a real password equal to one of those words is not a secret worth guarding
- Applies to: src/shipmill/leaks.py, docs/specs/081-*, docs/leaks.md, secrets
- Enforced by: tests/test_leaks.py (S-081-6, with the implementing PR)

## D-129: The Claude Code attribution line marks an agent's record only on the host's own login

- Decided: 2026-12-03, in shipmill/shipmill#1870
- Rule: The agent-as-person check counts the generic Generated with [Claude Code] line as an agent's marker only on a record whose author is the host's own gh login, and keeps every such record flagged when that login can't be read; the stronger markers (a Triage: or needs-decision first line, the spec 050 agent marker) flag a record by any person, and the warning names each flagged record's author
- Why: Every Claude Code pull request carries that line, so a collaborator working with Claude Code from their own account tripped the warning on a team repo (#1870); a shipmill session that skipped shipmill gh would post as the host's login, which is the case spec 012 exists for
- Applies to: src/shipmill/agent_as_person.py, src/shipmill/doctor.py, src/shipmill/status.py, docs/specs/012-*
- Enforced by: tests/test_agent_as_person.py (S-012-7, with the implementing PR)

## D-130: shipmill gh refuses a needs-decision question without a known zone line

- Decided: 2026-12-03, in shipmill/shipmill#1922
- Rule: In a repo whose .github/shipmill.toml has [agents], shipmill gh refuses with exit 2, before any write, a comment, issue, pull request, or review body whose first line is the needs-decision marker and whose marker lines at the top carry no shipmill:zone line naming a known zone id; zone unknown is a known zone and passes, and every needs-decision template in the skills carries its zone line
- Why: Questions with no zone line can't be told apart as the maintainer's by policy or an agent's to take without reading the whole thread (#1922); a rule in prose alone was left out in eight questions across five repos
- Applies to: src/shipmill/decision_label.py, src/shipmill/app_gh.py, src/shipmill/cli.py, skills/*/references/*.md, needs-decision
- Enforced by: the decision_label tests (with the implementing PR)

## D-131: An accepting answer keeps lifting a files: line at a new head while its file's own change is the same

- Decided: 2026-12-04, in shipmill/shipmill#2134
- Rule: pr_gate.py lifts a files: line of spec 085 at the judged head when an accepting answer, read by spec 055's rules, answers a question whose <!-- shipmill:head <sha> --> line names that head, a head with S-055-5's same change, or any other head at which that file's own change is the same as at the judged head: the lines git diff adds and removes from each head's merge-base, compared as D-108 compares them; a file new or changed since keeps its line, a binary file or a failed git read lifts nothing, and a question naming no head lifts no files: line, so an issue answer given before the pull request opened still widens nothing on its own. Security and protected-path asks are not files: lines and still ask at every head the answer doesn't cover
- Why: An answer covers the change it was asked about, not the commit around it; on 2026-12-04, 7 of 14 pull requests waiting on the maintainer carried a files: question already answered, asked again after a rebase or a commit elsewhere, each costing another wait of about 15 h at the median. The per-file comparison is the one D-108 already trusts for a rebase: like it, it ignores where a line sits, so a line moved within a file outside the allowance reads the same, which the issue's plan named as the risk taken; keeping security and protected paths per head leaves the risky asks as they were. Decided by `@romamo` on #2134 (option 1, relayed 2026-12-04)
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, docs/specs/085-allowed-files.md, docs/specs/055-landing-rules-in-code.md
- Enforced by: tests/test_allowed_files.py's S-085-14 tests and tests/test_answer_carried_over.py
- Supersedes: D-109
- Superseded by: D-136

## D-132: An agent's code pull request lands only on a review by a session that pushed none of its commits

- Decided: 2026-12-04, in shipmill/shipmill#2040
- Rule: pr_gate.py counts the --bot-login's merge record of an agent's code pull request (spec 055) only when its body names its writer on a <!-- shipmill:writer <id> --> line, the pull request's commits read whole (fewer than 250), every commit of fewer than two parents names its session on a Shipmill-Session: <id> line, and none names the writer; otherwise it reads UNREVIEWED unless a trusted person's approval covers the head. A session is a Claude Code session, its id the session_id of its hook input, its subagents included. Where the app-writes rule of D-54 is on, the delivery hook adds two rules to D-54's: session-trailer refuses a git commit without --trailer naming the session's own id, and review-writer refuses shipmill review record without --writer naming it; shipmill review record refuses, writing nothing, a writer one of the pull request's commits names (spec 118). This refines D-54 and spec 055's review record
- Why: Every session writes as the App (D-14), so a review record by the session that wrote the change read exactly like an independent one, and on romamo/ena one CI change was reviewed by its own author (plan #2000, W-1); G-2's change failure rate rests on a review the maintainer can trust without reading every diff, so both the commits and the record name their session in their text, read as D-62 reads an agent's text, and a commit that names none fails closed
- Applies to: hooks/delivery.py, src/shipmill/review_record.py, src/shipmill/cli.py, src/shipmill/doctor.py, skills/github-pr-triage/scripts/pr_gate.py, skills/github-pr-triage/SKILL.md, skills/github-pr-triage/references/landing.md, skills/github-pr-triage/references/reviewer-brief.md, skills/github-issue-resolve/SKILL.md, skills/github-issue-triage/references/implementer-brief.md, shipmill review record
- Enforced by: the tests of spec 118's criteria, with the implementing pull requests

## D-133: Assisted mode's merge keeps GitHub's author and always names the decider as co-author

- Decided: 2026-12-06, in shipmill/shipmill#2077
- Rule: shipmill gh pr merge, written as a person with their user access token (D-65), passes no --author-email and drops one it is given, and keeps the author GitHub writes for a squash merge, the pull request's opener; it always adds a Co-authored-by trailer naming the decider, as autonomous mode does, whoever opened the pull request, and adds no trailer naming the App when the App is the merge's author. Spec 051's mode table is restated to say so
- Why: The live check of #1768 (2026-12-03) showed GitHub makes a squash merge's author the pull request's opener, not the account whose token merges it: an App-opened pull request merged with the maintainer's user access token had the App as author and as its own co-author, and named no decider. #870 could not tell the two apart, since one account opened and merged. Always adding the decider's trailer credits them on every merge, while the App as author keeps the record telling the agent's work from the person's decision (G-8). Decided by `@romamo` on #2077 (option 1, relayed 2026-12-05)
- Applies to: src/shipmill/app_gh.py, src/shipmill/app_login.py, src/shipmill/credit.py, src/shipmill/cli.py, docs/specs/051-write-as-the-decider.md, shipmill gh pr merge
- Enforced by: tests/test_person_write.py (S-051-11), with the implementing pull request
- Supersedes: D-73
- Superseded by: D-170

## D-134: A session whose every GitHub call failed ends no_github

- Decided: 2026-12-06, in shipmill/shipmill#2090
- Rule: A denied permission, in the last result's permission_denials or a failed tool result, is no end, as D-113 says, with one exception: a headless session whose log, read whole and not only its tail, holds at least one GitHub call (a Bash tool use running gh or shipmill gh, through uvx too) and no GitHub call that succeeded, each refused or erroring, ends no_github, read after spec 089's limit and auth ends and before spec 095's causes; a session that made no GitHub call keeps the end it had. status, queue, the tick, and history name no_github as they name the other ends, and it reads as a dead end with its fix. Every other part of D-113 stands: the denied.json record and one notification per tool not yet recorded, and D-112's github_limit, disk, and network ends and the host's pause
- Why: A session refused every gh and shipmill gh call ended ok and its hand read as an ordinary end (romamo/ydtb, 2026-12-03, session ed3fe4e3, #2079, #2080), so a sandbox or token fault showed only as untouched items. Counting every GitHub call, not the first, keeps a session that recovered through a retry ok, and a session with no GitHub call at all may have had nothing to read; D-113's reason, that denials of other tools would hand nearly every ok session again, does not hold for a session that never reached GitHub. Decided by `@romamo` on #2090 (option 1, relayed 2026-12-05)
- Applies to: src/shipmill/gate.py, src/shipmill/history.py, src/shipmill/history_chart.py, src/shipmill/status.py, src/shipmill/queue.py, skills/github-ship-watch/scripts/watch_state.py, docs/specs/095-gate-outside-failure-ends.md, handed.json, denied.json
- Enforced by: tests of spec 095's no_github criterion, with the implementing pull request
- Supersedes: D-113
- Superseded by: D-147

## D-135: The change check also reads the Depends on targets of open pull requests

- Decided: 2026-12-01, in shipmill/shipmill#1613
- Rule: Refines D-111: besides the items idle hands' waits name, the change check reads the items that open non-draft pull requests (none from a fork, D-16) name on spec 041's strict Depends on lines, in any repo, save an open pull request its own query lists, in the same GraphQL queries per 100 items, and only when there is at least one; such an item updated after the cursor is a change, so a pull request parked on it (PRS_PARKED, WAITS_ON) wakes on the first change check after that item changes, which D-118 runs within 60 minutes, not on the next sweep. The pre-check reads nothing more, and nothing about it is recorded in handed.json
- Why: Since #1647 such a pull request is parked and never handed, so spec 092's wake of idle hands never saw it, and it waited up to sweep_hours (default 6) after its hold in a component repo closed; the maintainer chose option 1, Wake it too, on shipmill/shipmill#1613 on 2026-12-01
- Applies to: src/shipmill/walk.py, src/shipmill/gate.py, docs/specs/092-parked-work-wakes.md, cursor.json
- Enforced by: tests of S-092-17 and S-092-18, with the implementing PR of shipmill/shipmill#2244

## D-136: An answer carries over main's change plus pins moved to the base's plugin version, security and protected included

- Decided: 2026-12-06, in shipmill/shipmill#2265
- Rule: pr_gate.py counts an answer on a pull request for a later head, beyond S-055-5's equal patch, when every approved or built spec the pull request edits passes specs.py same-approval between the answered head and the judged head, and the change between those two heads is exactly main's change between their two merge-bases, compared file by file on the lines git diff adds and removes, its line then answer carried over from <sha7>: only main's changes since (D-108's rule, kept); or when that change is main's change plus pin pairs and nothing else, its line then answer carried over from <sha7>: only main's changes and pins moved to <version> since. A pin is `uvx shipmill==` and the version after it; a pin pair is a removed and an added line at the same offset of one change block whose runs have the same length, equal once each pin's version is set aside, with as many pins, a version moved, and every pin on the added line naming the version .claude-plugin/plugin.json names at the judged head's merge-base. Main's lines are set aside first; a line in no pin pair, a pin moved to another version, a line moved within or between files or kept under another TOML table or YAML job, a binary file, a git read that fails, a base with no plugin version, and a question naming no head carry nothing. Either carry lifts every ask the answer lifted at its head, security and protected included, a never zone aside, and a files: line of spec 085 lifts, as D-131 says, for a file whose own change is the same at both heads, compared with the pins' versions set aside after a pin carry; at any other head D-131's per-file reading of files: lines stays. same-approval alone carries nothing, save for D-140's spec asks
- Why: #2011 was asked the same security question three times about one unchanged [[version_lines]] entry, each new head made by a release moving its `uvx shipmill==` pin while it waited for review and landing (#2257); a release moves main's pins several times a day, so an answered pull request carrying a pin drifts on its own. Only a pin moved to the version the base itself pins carries: any other change still asks, and the only comparison that ignores where a line sits stays D-108's reading of main's change. Approved by `@romamo` on #2265, point (a) narrowed by him to main's change plus pins moved to the base's plugin version (2026-12-06)
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, docs/specs/055-landing-rules-in-code.md, docs/specs/085-allowed-files.md, docs/specs/122-fewer-repeat-questions.md
- Enforced by: tests/test_answer_per_ask.py (S-122-1 to S-122-3), tests/test_answer_carried_over.py
- Supersedes: D-131

## D-137: An answered pull request is reviewed and listed first

- Decided: 2026-12-06, in shipmill/shipmill#2265
- Rule: watch_state.py's PRS_OPEN row lists the same pull requests as before, each as #N only, first those labelled needs-decision whose newest question has a trusted reply, by that reply's time, oldest first, from the read NEEDS_DECISION already makes, then the others in their old order; one whose reply has no time keeps its old place. A landing pass keeps its order (D-96's stacks first, then the oldest answered decision first) and records its review (D-132) of an answered pull request before it reviews any unanswered one
- Why: An answered pull request that waits behind new work gives a release time to move main and make it rebase, which asked again before D-136; listing it first shortens that wait without a new read or a change to what the walk reads. Approved by `@romamo` on #2265 (point (b) as recommended, 2026-12-06)
- Applies to: skills/github-ship-watch/scripts/watch_state.py, skills/github-pr-triage/references/landing.md, PRS_OPEN
- Enforced by: tests/test_answered_lands_first.py (S-122-4)

## D-138: The spec of work the App filed under an accepted plan or opportunity is accepted-spec

- Decided: 2026-12-06, in shipmill/shipmill#2265
- Rule: Approving a spec whose pull request's every Spec for issue is accepted work falls in the zone accepted-spec, not scope: its default is ask and its floor notify, so a repository opts in with [decisions] accepted-spec = "notify" and none changes on upgrade (D-63). Accepted work is an open issue that is an accepted opportunity (opportunity and planned), an issue the maintainer filed (an OWNER, MEMBER, or COLLABORATOR, not a bot, with no agent marker), or an issue carrying the agent marker (D-62), as each the App files does, by a bot or an OWNER, MEMBER, or COLLABORATOR, never an outside contributor nor a bot's issue without the marker, whose parent read through GitHub's sub-issues is an issue of the same repository that is open and labelled opportunity and planned, or labelled goal-plan and read PLAN_ACCEPTED or PLAN_FILED by intake_state.py's plan rules, a relay counting when it names a login the base's [agents.roles] maintainer lists. No parent, a parent that can't be read or is another repository's, a closed opportunity, one without planned, and a plan in any other state stay scope. At notify the session takes each recommended option of the spec pull request's Decisions for you and posts the decided comment naming its head, and pr_gate.py lands it on that comment once green; an item in a stricter zone makes it ask. The spec's build issues wait until its veto window has passed, and a veto within it reverts the spec to draft and asks in scope. Every other spec, accepting an opportunity, a goal plan, and a milestone stay in scope with the floor ask. This refines D-48 and D-49 as D-88 did
- Why: The App files the work of a plan or opportunity the maintainer accepted, so its issues carry the agent marker; D-88 read them as scope, and #2240, #2242, #2246, and #2126 asked for approval of work the maintainer had already accepted. Approved by `@romamo` on #2265 (point (c) as recommended, 2026-12-06)
- Applies to: the decision policy's zones, src/shipmill/classify.py, src/shipmill/github.py, src/shipmill/decide.py, skills/github-pr-triage/scripts/pr_gate.py, docs/specs/067-accepted-spec.md, spec approval
- Enforced by: tests/test_accepted_plan_work.py (S-122-5, S-122-6), and spec 067's tests
- Supersedes: D-88

## D-139: The files an approved spec names are allowed to its build

- Decided: 2026-12-06, in shipmill/shipmill#2265
- Rule: For an agent's pull request, pr_gate.py's files: check (spec 085) also covers, for each scoped issue whose body, by the --bot-login or an OWNER, MEMBER, or COLLABORATOR and not edited since the pull request opened (D-106's reading), names a spec file docs/specs/NNN-<slug>.md whose text on the base reads status: approved or status: built, each relative path that spec's Behaviour or Acceptance criteria section writes in a code span on the base (no white space, glob character, or trailing `/`, and a `/` or a file's extension), covered as an allowed path is, and a test file (under a tests/ directory, or named test_* or *_test.*, never under .github/ nor a conftest.py or __init__.py) whose own change adds a test named for one of that spec's criteria as specs.py coverage reads a name. A path the spec names only in another section, a draft spec, and an issue naming no spec allow nothing more. A spec's build issue lists on its Files: line the spec file, the paths the spec names, and the file that defines the command-line entry point a criterion runs through. This amends S-085-1, under which only a counting comment's Files: lines add up to an allowance
- Why: #2243 (src/shipmill/cli.py) and #2245 (tests/test_status_records.py) asked whether a build may change a file its approved spec names or a test of that spec's own criteria, a question the spec's approval already answered. Approved by `@romamo` on #2265 (point (d) as recommended, 2026-12-06)
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, skills/github-issue-triage/references/comments.md, docs/specs/085-allowed-files.md
- Enforced by: tests/test_spec_named_files.py (S-122-7 to S-122-9)

## D-140: A spec approval and a departure from an approved spec carry while the spec's change is the same

- Decided: 2026-12-06, in shipmill/shipmill#2265
- Rule: When an accepting answer doesn't cover the judged head, pr_gate.py still lifts there a scope or accepted-spec ask for a spec whose status becomes approved, when the spec read approved at the answered head too and the answered question's zone line names scope or accepted-spec, and a `<spec> changes approved Behaviour` ask, each when that spec file passes specs.py same-approval between the answered head and the judged head; when every ask, spec ask, and files: line has lifted by this or by D-136's per-file reading, the head reads answered, with answer carried over from <sha7>: the asked files' own change is the same, and otherwise the answered-at line stays. specs.py same-approval also reads as format a criterion id the change adds at the answered head, S-NNN-k, that the judged head's merge-base holds with other text, renumbered at the judged head to an id its merge-base hasn't, when the criterion's text after the id is the same, mapped as a claimed D-n is. This departs from D-108's "same-approval alone carries nothing" for these asks, and refines D-81's "any change to a criterion asks again" for a renumbering the base forced
- Why: #2113 was asked again after its new criterion's id S-091-13 was taken on main and renumbered, and #2097 and #2126 after a commit that left the spec as approved; the answer approved the spec's text, which same-approval already compares. Approved by `@romamo` on #2265 (point (e) as recommended, 2026-12-06)
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, skills/github-issue-triage/scripts/specs.py, docs/specs/055-landing-rules-in-code.md, spec approval
- Enforced by: tests/test_answer_per_ask.py (S-122-10, S-122-11)
- Supersedes: D-108

## D-141: operate starts every deploy workflow as the App when the caller passes its key

- Decided: 2026-12-06, in shipmill/shipmill#2276
- Rule: With SHIPMILL_OPERATE_KEY passed and [agents] app_id set, operate.yml mints the App's token limited to the repository with only the permissions it uses (D-90), actions: write among them, and operate starts every workflow_dispatch with it (a promotion, an approve, the missed-deploy catch-up, a rollback, an approve-rollback), so the run's triggering actor is <app-slug>[bot]; without the secret every dispatch goes with github.token as before
- Why: A deploy workflow that guards production by who started it can admit only the App, one identity the owner chose to trust, where github-actions[bot] would admit every workflow holding github.token; the maintainer chose option 1 on the issue
- Applies to: .github/workflows/operate.yml, src/shipmill/operate.py, docs/release-lanes.md
- Enforced by: tests of the dispatch token chosen with and without the secret (#2276)

## D-142: With state labels on, a tick reads the comment tiers only when its list read shows an item due, and the labels are corrected once per sweep

- Decided: 2026-12-06, in shipmill/shipmill#2208
- Rule: With [agents] state_labels = true (spec 123), a walk that reaches tier 4 reads one list query of the open issues and pull requests with their labels, updatedAt, and blocked-by relations, and reads tiers 4 and 6 only when an item is due: written on since the last walk that read them (listed.json's at), save the reconcile's own write, an issue whose blocker closed since then, a tier 4 or 6 hand the walk would hand again or re-mark, a sweep tick, a forced change, a lapsed claim, or no listed.json. listed.json, like known.json, is a cache of what the gate read and decides no hand. The state labels are reconciled on a sweep tick alone, over every open item, and labels.json counts what was corrected; queue and status --summary read the labels from the same list, and --full reads the repo's facts. This refines spec 117's reading of D-87, that labels decide only the reconcile's own read: they now decide what queue and status --summary show, while the pick reads updatedAt, which every write, a label's included, moves
- Why: On 2026-12-06 the App installation writing for the shipmill org ran out of its hourly requests, spent mostly by the tier reads of every walk and spec 117's reconcile on every changed tick (#2208); the list read costs 3 GraphQL points on shipmill/shipmill. Reading the pick from updatedAt instead of the labels alone means a writer that leaves a label stale costs one more read, never a missed item. Accepted by `@romamo` as expedite on #2208, with queue and status --summary on the same list
- Applies to: src/shipmill/item_list.py, src/shipmill/walk.py, src/shipmill/gate.py, src/shipmill/label_reconcile.py, src/shipmill/queue.py, src/shipmill/status_summary.py, src/shipmill/cli.py, docs/specs/123-state-from-labels.md, docs/specs/117-item-state-labels.md, [agents] state_labels, listed.json, labels.json
- Enforced by: tests of spec 123 (test_s123_*), with the implementing PR
- Superseded by: D-154

## D-143: A push environment is rolled back through shipmill's own rollback branch

- Decided: 2026-12-06, in shipmill/shipmill#2274
- Rule: As D-31, save that a push environment ([environments.<name>] deploy = "push", spec 125) is rolled back by moving shipmill's own branch shipmill/rollback/<env> to the last commit that deployed success there and dispatching the environment's deploy workflow on that branch; the branch is a reference of shipmill's own, like a floating major tag, and the workflow still redeploys. operate asks for contents: write only where a push environment sets health. This refines D-31
- Why: A push deploy has no tag to redeploy, and a dispatch on the default branch with a commit input would record the deployment at the bad head; a branch of shipmill's own makes GitHub record the rollback's deployment at the target commit, so the next run reads what runs there from the deployment alone
- Applies to: src/shipmill/operate.py, src/shipmill/github.py, src/shipmill/doctor.py, docs/release-lanes.md
- Enforced by: spec 125's tests (S-125-4, S-125-13)

## D-144: A gate takes an API key file only with --sandbox

- Decided: 2026-12-06, in shipmill/shipmill#2253
- Rule: shipmill gate and shipmill launchd install refuse --anthropic-api-key without --sandbox, exit 2 naming --sandbox as the fix; a gate already installed that way starts no session until reinstalled with --sandbox, and doctor and status name the refusal
- Why: An unsandboxed session's Bash allowlist still reads the key file (git diff --no-index, gh --body-file, uv run python, uvx under D-82), so only Claude Code's enforced sandbox denyRead keeps it from Bash; the maintainer asked that neither a session's Read tool nor its Bash can read the key (#1692). Decided by `@romamo` on shipmill/shipmill#2253 (option 1, Refuse --anthropic-api-key without --sandbox), 2026-12-06
- Applies to: src/shipmill/cli.py, src/shipmill/gate.py, src/shipmill/launchd.py, src/shipmill/doctor.py, src/shipmill/status.py, docs/specs/100-gate-api-credit.md
- Enforced by: tests of S-100-21 to S-100-24, with the implementing PR

## D-145: A plan item still under its closed goal proposal moves under the accepted plan

- Decided: 2026-12-06, in shipmill/shipmill#2300
- Rule: Refines D-114, which stands otherwise: an accepted goal plan's kept item of this repository (an existing item, or an accepted opportunity a feature item names, S-106-23) whose parent is a CLOSED issue of this repository labelled goal-proposal and opened by an OWNER, MEMBER, or COLLABORATOR or the --bot-login (D-16) is owed, not another parent: intake_state.py reads the plan PLAN_ACCEPTED with the note move from #<proposal>: #n, and product intake runs shipmill unlink <owner/repo>#<proposal> --child <owner/repo>#n, then links it under the plan with --no-text, so a resumed pass reads it not linked or linked and repeats nothing. Any other parent (an open proposal, another plan, a person's issue, an untrusted author's proposal, another repository's issue) is named and not linked, as D-114 says. The parent's state, labels, and opener come in the same batched parent read, with no extra GitHub call
- Why: A goal proposal (spec 106) links each opportunity as its sub-issue and keeps it when it closes on its goal landing, so the goal's accepted plan read those items as another parent, never linked them, and they queued last (#2290 holding #2208, #2231, #2182, #2184 while plan #2295 was accepted). A closed proposal has done its work; its children belong to the plan that carries the goal. Zone rule-departure, decided by `@romamo`'s answer on #2300 (option 1, Move it)
- Applies to: skills/product-intake/SKILL.md, skills/product-intake/references/plan.md, skills/product-intake/scripts/intake_state.py, docs/specs/106-goal-plan-project-states.md
- Enforced by: tests/test_intake_plan_proposal_move.py (test_2300_*)

## D-146: A trusted person's comment on an idle gate runs the change check at once, inside the --every window

- Decided: 2026-12-06, in shipmill/shipmill#2209
- Rule: Refines D-118, which stands otherwise: a gate tick whose change check is wanted and not due, whose pre-check's issues read moved, with no session of this gate running, waiting, or still working, makes one REST attribution read, the repo's newest issue comment (`issues/comments?sort=updated&direction=desc&per_page=1`), and runs the change check on that tick, inside the --every window, when that comment is on the issues read's newest item, no more than 5 seconds before its updated_at, by an OWNER, MEMBER, or COLLABORATOR whose login is not the gate's writer (the App's login with app_id, the host's gh login under identity = "host"), which precheck.json keeps from the last change check. Every other move, and every move the attribution read can't tell, keeps D-118's pending and window, so the change check still runs at most once in any --every minutes for the gate's own writes, outsiders, and a busy repository, and at most once a tick otherwise
- Why: Spec 103's window held a maintainer's answer for up to 15 minutes after the last change check, the delay #1626 set out to remove (#2209). Most moves the window holds back are the gate's own session writing, and an answer while the gate is idle is the move the maintainer waits on; the REST issue carries its author, never its last actor, so one REST read, no GraphQL point, tells who commented, and D-16's trusted associations keep an outsider from spending the change check's points
- Applies to: src/shipmill/gate.py, skills/github-ship-watch/scripts/precheck.py, skills/github-ship-watch/SKILL.md, skills/shipmill-setup/SKILL.md, docs/install.md, docs/specs/103-*, shipmill gate, precheck.json
- Enforced by: spec 103's S-103-25 to S-103-30, with the implementing pull request
- Superseded by: D-179

## D-147: A session whose every GitHub call failed ends no_github, save a GitHub rate limit's github_limit

- Decided: 2026-12-06, in shipmill/shipmill#2252
- Rule: A denied permission, in the last result's permission_denials or a failed tool result, is no end, as D-113 says, with one exception: a headless session whose log, read whole and not only its tail, holds at least one GitHub call (a Bash tool use running gh or shipmill gh, through uvx too) and no GitHub call that succeeded, each refused or erroring, ends no_github, read after spec 089's limit and auth ends and spec 095's github_limit cause, and before spec 095's disk and network causes; such a session whose failed GitHub calls read GitHub's rate limit, their failed results read in the whole log and not only its tail, keeps ending github_limit and pauses the host, and every other such session ends no_github; a session that made no GitHub call keeps the end it had. status, queue, the tick, and history name no_github as they name the other ends, and it reads as a dead end with its fix. Every other part of D-113 stands: the denied.json record and one notification per tool not yet recorded, and D-112's github_limit, disk, and network ends and the host's pause. This restates D-134 with the new order
- Why: D-134 read no_github before every spec 095 cause, so a session whose GitHub calls all failed on GitHub's rate limit would end no_github, a dead end blaming the gate's allowlist, sandbox, or token, and the host's limit pause would never start, leaving the other gates to spend the spent budget. The rate limit names the real cause and its pause clears it. Decided by the maintainer on #2252 (option 1, relayed 2026-12-06): A session whose failed GitHub calls read GitHub's rate limit keeps ending github_limit, and no_github covers every other all-failed log
- Applies to: src/shipmill/gate.py, src/shipmill/history.py, src/shipmill/history_chart.py, src/shipmill/status.py, src/shipmill/queue.py, skills/github-ship-watch/scripts/watch_state.py, docs/specs/095-gate-outside-failure-ends.md, handed.json, denied.json
- Enforced by: tests of spec 095's S-095-1 and S-095-9, with the implementing pull request shipmill/shipmill#2252
- Supersedes: D-134

## D-148: The list read reads the bodies of issues labelled text-wait, and no other body

- Decided: 2026-12-07, in shipmill/shipmill#2351
- Rule: Refines D-142: the list read's page stays labels, updatedAt and blocked-by relations, with no issue or pull request body. When at least one listed issue carries the text-wait label, which code alone writes on an open issue whose body has a Depends on line no blocked-by relation records (chains.py link and unlink, shipmill link --migrate, and the sweep's reconcile, which corrects it and counts it in labels.json), the list read reads those issues' bodies and the items their lines name in one batched query per 100 items; with none it reads nothing more. A missing label delays an issue's due test by at most sweep_hours, since the sweep's full tier 6 read still reads the line, and never starts work early
- Why: A wait the forge refuses as a relation (a cross-owner one) lives only in a Depends on line, which the list read couldn't see (#2351). Reading every body on every walk would grow the read the rate-limit incident of D-142 shrank; the maintainer decided on 2026-12-07 that a code-written label marks the few issues whose bodies must be read
- Applies to: src/shipmill/item_list.py, src/shipmill/label_reconcile.py, src/shipmill/link.py, src/shipmill/doctor.py, skills/github-issue-triage/scripts/chains.py, docs/specs/126-native-waits.md, docs/specs/123-state-from-labels.md, text-wait, labels.json
- Enforced by: tests of spec 126 (S-126-7 to S-126-11), with the implementing PR
- Superseded by: D-149

## D-149: The text-wait label is written only with the link change, and no sweep corrects it

- Decided: 2026-12-07, in shipmill/shipmill#2351
- Rule: Restates D-148 with one change: the text-wait label is written and removed by code alone, by chains.py link and unlink (and so shipmill link) and shipmill link --migrate, in the same call that changes the Depends on line or the relation; the sweep's reconcile and shipmill labels never read or write it. A hand edit of a body leaves the label stale until the next link call on that issue, --migrate included, which sets it from the body. The rest of D-148 stands: the list read's page stays labels, updatedAt and blocked-by relations with no body, and when at least one listed issue carries text-wait it reads those issues' bodies and the items their lines name in one batched query per 100 items, and nothing more with none. A missing label delays an issue's due test by at most sweep_hours, since a full tier 6 read still reads the line, and never starts work early
- Why: The maintainer decided on 2026-12-07, after spec 126 merged, to drop the label reconcile and write labels together with the change that makes them, on every related item; the wider change to state labels is its own issue under plan #2367, and text-wait follows it from the start
- Applies to: src/shipmill/item_list.py, src/shipmill/link.py, src/shipmill/doctor.py, src/shipmill/label_reconcile.py, skills/github-issue-triage/scripts/chains.py, docs/specs/126-native-waits.md, docs/specs/123-state-from-labels.md, text-wait
- Enforced by: tests of spec 126 (S-126-7 to S-126-11), with the implementing PR
- Supersedes: D-148
- Superseded by: D-242

## D-150: A session that resolved a rebase conflict counts as a writer of the head it pushed

- Decided: 2026-12-07, in shipmill/shipmill#2344
- Zone: contract-change (notify, veto until 2026-12-08T17:15:00Z)
- Rule: Refines D-132, which stands otherwise: a session that resolves a conflict while rebasing a pull request is one of its writers, so its own review record reads UNREVIEWED and another session reviews it; a clean rebase adds no writer, so a routine landing stays as fast. Where the app-writes rule of D-54 is on, the delivery hook refuses git rebase --continue while the rebase stopped on a conflict and the resolved change isn't yet committed with --trailer naming the session's own id, so the resolved commit names that session on its Shipmill-Session: line and D-132's existing check reads it as a writer. Nothing records which session pushed a head (every session pushes as the App), so the gate tells the writer by the commit's trailer, not by the push. Zone contract-change for the mechanism, decided at notify on #2344
- Why: A rebase keeps the commits' Shipmill-Session trailers, so the landing session that rewrote code to resolve a conflict read as independent, recorded the review of its own head and merged it (#2113 on 2026-12-07), the case spec 118's Out of scope left for a follow-up. Zone rule-departure, decided by `@romamo`'s answer on #2344 (option 1, No)
- Applies to: hooks/delivery.py, skills/github-pr-triage/SKILL.md, skills/github-pr-triage/references/landing.md, skills/github-pr-triage/scripts/pr_gate.py
- Enforced by: tests of the delivery hook (test_2344_*), with the implementing pull request

## D-151: A green pull request behind only by non-code commits lands without a new CI run

- Decided: 2026-12-07, in shipmill/shipmill#2342
- Rule: Refines D-119, which stands otherwise: pr_gate.py accepts a head that lacks its base's tip when every commit the base gained since the pull request's merge base touches only paths its docs-only rule reads as non-code; one code path among them keeps D-119's behind: line, rebase, and CI run
- Why: Each docs-only merge on the default branch sent every green pull request behind it through its whole CI again (four reruns of about 75 minutes for one pull request on 2026-12-07); a documentation change can't turn a tested build red. Zone rule-departure, decided by `@romamo`'s answer on #2342 (option 1, Skip the rerun for docs-only moves)
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, skills/github-pr-triage/references/landing.md
- Enforced by: tests/test_pr_gate*.py (test_2342_*), with the implementing pull request

## D-152: An accept naming a standing measure is that measure's request for a plan

- Decided: 2026-12-07, in shipmill/shipmill#2324
- Rule: Amends spec 106's S-106-22 and S-106-24: an accepted opportunity whose accept names a standing measure (accept G-n, a goal of kind measure) counts as that measure's "requested in #N" of spec 105, so the measure's plan takes the opportunity, and intake_state.py no longer reads it NEEDS_GOAL. A measure still gets no plan nobody requested (S-105-10 stands)
- Why: #2297 cut the direction to four standing measures and said the removed goals' work becomes projects under them, while S-106-24 read every accept naming a measure NEEDS_GOAL, so twelve accepted opportunities had no fitting answer. Zone scope, decided by `@romamo`'s own answer on #2324 (option 1, narrowed)
- Applies to: skills/product-intake/SKILL.md, skills/product-intake/references/plan.md, skills/product-intake/scripts/intake_state.py, docs/specs/105-goal-or-measure.md, docs/specs/106-goal-plan-project-states.md
- Enforced by: tests of the amended S-106-22 and S-106-24, with the implementing pull request

## D-153: A pull request parked for the maintainer's merge reads as waiting on him, not needs attention

- Decided: 2026-12-07, in shipmill/shipmill#2313
- Rule: Refines S-091-5, which stands otherwise: an open pull request labelled role:maintainer and assigned the maintainer (the park github-pr-triage writes on a pr_gate exit 7, #2341) reads under waits on you, with its merge as the step that clears it, in status --item, status --summary, and queue, even when a GATE_IDLE row names it; the fact comes from the list read's labels and assignees, with no read per item (S-094-10 holds)
- Why: A pull request only the maintainer may merge (D-34, D-99) read as needs attention once a gate session was handed it, though nothing was left for an agent (#2313). Zone contract-change, decided by `@romamo`'s answer on #2313 (option 1, A row the facts carry)
- Applies to: src/shipmill/item_status.py, src/shipmill/queue.py, src/shipmill/status_summary.py, docs/specs/091-status-summary.md
- Enforced by: tests of #2313's implementing pull request

## D-154: shipmill writes and reads no state labels, and every walk reads the comment tiers only when its list read shows an item due

- Decided: 2026-12-07, in shipmill/shipmill#2395
- Rule: Restates D-142 without the state labels (spec 131): in every repo, whatever [agents] state_labels says, a walk that reaches tier 4 reads one list query of the open issues and pull requests with their labels, updatedAt, and blocked-by relations, and reads tiers 4 and 6 only when an item is due: written on since the last walk that read them (listed.json's at), an issue whose blocker closed since then, an item listed.json holds open that the list no longer names, a tier 4 or 6 hand the walk would hand again or re-mark, a sweep tick, a forced change, a lapsed claim, or no listed.json. listed.json, like known.json, is a cache of what the gate read and decides no hand. No tick, move, or command writes, reconciles, or reads a holder:, step:, or zone: label; shipmill labels, the sweep's reconcile, and labels.json are gone, and queue and status --summary read the repo's facts. [agents] state_labels is deprecated under D-63 and read by nothing. D-149's text-wait label is unchanged
- Why: On 2026-12-07 `@romamo` decided the state labels are not needed for display, since he doesn't read item state on GitHub (#2395). They cost a reconcile of 34 to about 70 REST writes on each sweep here, a label write in each move, and readings that lagged their items by up to sweep_hours (13 answered items placed on the maintainer on 2026-12-07), while the tier skip they gated reads only updatedAt, blocked-by relations, needs-decision, and listed.json; tied to the setting, turning it off would bring back the tier 4 and 6 reads on every walk (G-15)
- Applies to: src/shipmill/walk.py, src/shipmill/gate.py, src/shipmill/item_list.py, src/shipmill/queue.py, src/shipmill/status_summary.py, src/shipmill/cli.py, src/shipmill/agents.py, src/shipmill/deprecations.py, src/shipmill/state_labels.py, src/shipmill/label_reconcile.py, docs/specs/117-item-state-labels.md, docs/specs/123-state-from-labels.md, docs/specs/131-remove-state-labels.md, docs/install.md, docs/state-model.md, [agents] state_labels, listed.json, labels.json
- Enforced by: tests of spec 131 (test_s131_*), with the implementing PR
- Supersedes: D-142

## D-155: A subagent never writes with git in the gate session's own checkout

- Decided: 2026-12-07, in shipmill/shipmill#2345
- Rule: In a headless session shipmill gate starts (SHIPMILL_GATE=1) of a repo with [agents], the delivery hook refuses a git switch, checkout, commit, cherry-pick, push, reset, rebase, merge, pull, revert, am, or restore whose working tree (its -C or --work-tree, else the call's cwd) is the session's own checkout, the CLAUDE_PROJECT_DIR the hook's environment gives, compared as resolved real paths, when the hook input carries an agent_id, that is when a subagent runs it; the refusal says to brief a fresh agent in its own worktree. The gate session itself (no agent_id), a subagent's writes in its own worktree, every git read, and a session shipmill gate didn't start are unchanged; with no CLAUDE_PROJECT_DIR the rule passes. Refusing the SendMessage that resumes an agent whose worktree is gone is left out, since the hook can't see that worktree
- Why: A resumed implementer subagent whose worktree had been removed switched branches, cherry-picked, committed and pushed in the gate's own checkout and left it detached (#2345); the skills already say to brief a fresh agent, which an agent may not follow, and the gate's next tick needs its checkout detached and clean. Zone security, decided by `@romamo`'s answer on #2345 (option 1, Refuse it)
- Applies to: hooks/delivery.py
- Enforced by: tests/test_delivery_hooks.py (test_2345_*), with the implementing pull request

## D-156: The sweep is the change check's floor, save while the last one found a wait on another repo's item

- Decided: 2026-12-09, in shipmill/shipmill#2483
- Rule: Supersedes D-118's clause that the change check runs when 60 minutes passed since the last one, which stands otherwise: a shipmill gate tick wants the change check only when the pre-check moved, a move is pending, a gate-side change is due (the sweep, every [agents] sweep_hours, among them), or no change check ran yet. The one exception keeps D-135's wake within 60 minutes: a change check that finds an open pull request's strict Depends on line or an idle hand's waits naming an item of another repo records it as outside in precheck.json, and while outside is true the change check is also wanted once 60 minutes passed since the last one. A precheck.json written before this reads outside as true until the next change check records it. What the pre-check can't see, such as an outside App's check run, is read on the next change check, up to sweep_hours later; a pre-check read for it is a change of its own
- Why: On a small repo the 60-minute floor ran 96 change checks in 5 days and none found a change, and across 29 gates 17% of ticks ran a change check no pre-check move asked for (#2483). Zone rule-departure, decided by `@romamo`'s answer on #2483 (option 1, Keep the hour for those gates only)
- Applies to: src/shipmill/gate.py, docs/specs/103-gate-fast-change.md, docs/specs/092-parked-work-wakes.md, docs/gate-walk.md, docs/install.md, precheck.json
- Enforced by: tests/test_gate_precheck.py (S-103-1, S-103-5, S-103-8 as amended in #2483)

## D-157: At max_sessions 1 a tick whose session runs decides before the pre-check and reads GitHub only to renew its claims

- Decided: 2026-12-09, in shipmill/shipmill#2499
- Rule: Supersedes D-118's order for a tick at [agents] max_sessions 1 (a gate.json with no live key), which stands otherwise: right after attend and the bucket check, the tick loads gate.json and checks the session list and the last launch's process; a session still running, or a headless one still working, decides RUNNING with no pre-check and no hold read. Its only GitHub calls are S-102-9's renewal of the gate's session's claims when their lease is less than half its span away, which mints the tick's read token (a new one, never a cached one, #1980) and reads the claims with it before writing them; a tick with no renewal due mints no token. A held repo whose session runs reads RUNNING, naming the session; D-15 holds, since a hold stops no running session and every launch still follows a fresh hold read. A session waiting on the user, or a headless one stalled, goes through the pre-check, the hold check, and the stall's stop as before, so a held repo's stalled session still reads HELD and is left to a person (D-15). The first tick that finds the last launch's session ended, with no change check since its launch, wants the change check, as a dead last session does. Above max_sessions 1 (spec 116) nothing changes
- Why: Across 29 gates in 5 days, 584 RUNNING ticks averaged 9.7 s and made 3,373 pre-check requests for a decision the local process check had already made (#2499)
- Applies to: src/shipmill/gate.py, docs/specs/103-gate-fast-change.md, docs/gate-walk.md, gate.json, precheck.json
- Enforced by: tests/test_gate_running_reads.py (S-103-31 to S-103-33)

## D-158: A gate tick fetches the default branch at most once, and only when the pre-check saw its head move

- Decided: 2026-12-09, in shipmill/shipmill#2502
- Rule: Refines D-66, which stands otherwise: a shipmill gate tick fetches origin/<branch> at most once (`git fetch --force --tags origin +refs/heads/<branch>:refs/remotes/origin/<branch>`), shared by the landing branch's read, the --refresh, the sweep's config and sandbox reads, the prune, the catch-up, and the walk's watch_state.py runs, which get `--fetched <branch>` and fetch that branch no more, and asks origin's default branch with `git ls-remote` at most once. When the tick's pre-check (D-118) read the default branch's head, the local origin/<default> is that head, and its latest-release read neither failed nor moved, nothing fetches that branch on that tick; with no pre-check (a paused bucket), a failed head read, or a landing branch other than the default, the first reader fetches as before. The catch-up moves the local branch from the remote-tracking ref with no fetch of its own: `git update-ref` from the sha it read when no worktree has the branch checked out, `git merge --ff-only` in the clean main checkout that has it, still by fast-forward only. watch_state.py without --fetched, as a session runs it by hand, fetches as before
- Why: Every tick fetched the default branch in the catch-up, though the pre-check had read its head by REST, and on one host about 98% of 11,600 ticks in 5 days found it unmoved; a sweep tick fetched it four times, asked `ls-remote` twice, and read the config three times, about 5 s (#2502, G-15). A tag pushed with no release while the head stays put waits for the next fetch
- Applies to: src/shipmill/gitrepo.py, src/shipmill/catch_up.py, src/shipmill/gate.py, skills/github-ship-watch/scripts/watch_state.py, skills/github-ship-watch/scripts/precheck.py, docs/gate-walk.md, docs/install.md, [agents] catch_up
- Enforced by: tests/test_gate_fetch_once.py (test_2502_*)

## D-159: A pull request's hand ends when what it waited on closes, or when a push to it finished its checks

- Decided: 2026-12-10, in shipmill/shipmill#2579
- Rule: Refines D-87 and D-58 for pull request subjects of tier 3, which stand otherwise. A pull request's wait on another item, a pull request included, is its strict Depends on line, written by shipmill link, and no label marks it. A pull request subject's hand stops holding it, within retry_hours or past them, on the first walk that reads the subject in a row after every item its lines name merged or closed with the latest close after the hand, or after its session ended ok with the change check reading a new head whose check rollup finished. A hand that ended with neither keeps retry_hours and the idle rules of D-87, D-111 and spec 134. Spec 134's waits-on outcome is refused on a pull request, whose link is its wait
- Why: A revised pull request waited up to a day for another session's review, a chain of them a day per link, and a pull request waiting on another had no wait the gate read, so it was handed every retry_hours with nothing to do (#2556)
- Applies to: src/shipmill/walk.py, src/shipmill/gate.py, src/shipmill/app_gh.py, src/shipmill/cli.py, skills/github-issue-triage/scripts/chains.py, src/shipmill/link.py, skills/github-pr-triage/SKILL.md, skills/github-pr-triage/references/landing.md, docs/gate-walk.md, docs/specs/134-session-outcome.md, [agents] retry_hours, handed.json
- Enforced by: tests of spec 137 (test_s137_*)

## D-160: A session runs shipmill at the plugin's version, and the hook refuses a bare shipmill in every repo

- Decided: 2026-12-09, in shipmill/shipmill#2498
- Rule: Refines D-54, which stands for every other rule: the plugin's PreToolUse hook refuses, with exit 2 and the command to run instead, a command whose program is shipmill, by name or a path ending in /shipmill, in every repo, with or without a .github/shipmill.toml or an [agents] section, and outside any repo; the Instead line is `uvx shipmill==<version>`, the version in the plugin's own plugin.json, and the same arguments. `uvx shipmill==...`, `uvx --from <spec> shipmill`, `uv run shipmill` (shipmill's own checkout), and an unpinned `uvx shipmill` pass. The rule comes last in the hook's order, so an earlier rule's refusal keeps its name and its Instead line is pinned too. A SessionStart hook prints, when a shipmill on PATH answers `shipmill --version` with another version than the plugin's, both versions and the command; it installs nothing, reads no network, runs that one command with a timeout under a second, and always exits 0. The README, docs/install.md, and docs/gate-walk.md give the CLI as `uvx shipmill==<plugin version> <command>` with no global install, a wrapper reading installed_plugins.json for the terminal with its caveat, and `uv tool install shipmill` only for use without the plugin, where doctor's version warning stays. This replaces S-031-30's "uv tool install shipmill as the one way to get a person's CLI" and its `uvx shipmill <command>` fallback
- Why: A bare shipmill runs whatever release is on PATH, which drifts from the plugin's: one host's sessions ran 397 bare `shipmill gh` calls, its tool install 38 releases behind the plugin, while delivery.py's own comment said "never a bare shipmill from PATH" and nothing checked it. A plugin can't put anything on PATH, so the hook names the version instead; the refusal is safe outside [agents] repos, since its fix runs the same command at a known release
- Applies to: hooks/delivery.py, hooks/hooks.json, README.md, docs/install.md, docs/gate-walk.md, skills/shipmill-setup/SKILL.md, docs/specs/031-plugin-pinned-release.md
- Enforced by: tests/test_bare_shipmill_hook.py (test_2498_*), tests/test_cli_docs.py

## D-161: The gate sends no desktop notification; [agents] notify and remind_hours are deprecated

- Decided: 2026-12-08, in shipmill/shipmill#2487
- Rule: Refines D-50, D-112, and D-147, which stand otherwise, and replaces spec 003's notification part: shipmill sends no desktop notification and no code path runs osascript or notify-send, so D-50's one notification per release of a lagging install, D-112's and D-147's one notification per denied tool, and the notifications for a waiting interactive session, a needs-decision item without app_id, a failing Claude Code login or refused credential, and a failing [agents] verify check are gone; the gate keeps recording what waits in waiting.json, needs-decision.json, denied.json, claude-auth.json, verify.json, and tick.json, whose notified fields stay null and keep the files' shapes. [agents] notify and remind_hours are deprecated under D-63, read by nothing, still checked when set, and warned about by doctor while a config sets them; refusing them is its own decision, no sooner than D-64 allows. max_wait_minutes keeps stopping a waiting interactive session (D-15), and doctor warns that it does nothing under mode = "headless". The same goes for every other built criterion that required a notification: the notification parts of S-005-12, S-005-13, S-005-15, S-046-17, and S-095-7 are replaced, their record, read, and output parts standing, and S-031-20, S-064-8, and S-089-10, notification only, are dropped; spec 039's pointers to S-031-20 say it was removed. A notifier the user names may come later as its own change
- Why: A Script Editor banner closed by itself in about 3 seconds, opened nothing when clicked, and stacked a new banner per reminder, and with app_id set no notification went out for a needs-decision item at all (three questions waited 27 to 285 hours with notified false); a gate host is not where the maintainer reads, and on a host whose gates all run headless the three keys did nothing (#2487). Zone contract-change, decided by the maintainer's issue and its triage plan on #2487
- Applies to: src/shipmill/gate.py, src/shipmill/plugin.py, src/shipmill/cli.py, src/shipmill/agents.py, src/shipmill/deprecations.py, src/shipmill/doctor.py, skills/shipmill-setup/SKILL.md, docs/install.md, docs/design/agent-modes.md, docs/specs/003-waiting-session.md, docs/specs/005-headless-mode.md, docs/specs/031-plugin-pinned-release.md, docs/specs/039-user-scope-plugin-only.md, docs/specs/046-gate-work-queue.md, docs/specs/064-verification-commands-headless.md, docs/specs/089-gate-wait-by-cause.md, docs/specs/095-gate-outside-failure-ends.md, [agents] notify, [agents] remind_hours, [agents] max_wait_minutes
- Enforced by: tests/test_no_notifier.py, tests/test_deprecations.py, tests/test_doctor_wait_keys.py, tests/test_gate_waiting.py, tests/test_gate_decisions.py, tests/test_gate_plugin.py, tests/test_gate_verify.py, tests/test_gate_pause.py, tests/test_gate_outside_ends.py (test_2487_*, and the S-005-12, S-005-13, S-005-15, S-046-17, and S-095-7 tests as amended)

## D-162: A headless session denies the tools that outlive it, by one constant

- Decided: 2026-12-09, in shipmill/shipmill#2496
- Rule: Every headless gate session, sandboxed or not, is started with --disallowedTools HEADLESS_DENIED, one argument from one constant in src/shipmill/gate.py: AskUserQuestion CronCreate CronDelete ScheduleWakeup RemoteTrigger PushNotification Workflow; shipmill verify's simulated session reads the same constant as its deny rules, before the gate's --claude-arg deny rules. SendMessage and ListAgents stay in HEADLESS_TOOLS and are not denied. This supersedes S-005-3's --disallowedTools AskUserQuestion alone; the delivery hook's rules and its self-test (S-026-16) are unchanged
- Why: A headless session starts with the whole user scope, so a tool the user allowed for their own sessions (a cron, a wakeup, a remote trigger, a push notification, a workflow) was callable by an unattended session and could outlive it or reach outside it (#2496). Kept SendMessage on the maintainer's answer on #2496
- Applies to: src/shipmill/gate.py, src/shipmill/verify.py, docs/specs/005-headless-mode.md, docs/install.md, docs/design/agent-modes.md, skills/shipmill-setup/SKILL.md
- Enforced by: tests/test_gate_headless.py (test_s005_3_*, test_2496_*), tests/test_sandbox_launch.py (test_2496_*), tests/test_verify.py (test_2496_*), tests/test_headless_docs.py

## D-163: The coordinator links blocked-by across the product's repos, and a blocked-by relation is limited by the token, not the owner

- Decided: 2026-12-08, in shipmill/shipmill#2477
- Rule: Refines D-47 and D-83 and keeps D-60, which stand otherwise: chains.py link --product, the coordinator's from the home repo, takes --blocked-by as it takes --child, reading a listed repo through shipmill gh --product <that repo> and writing through shipmill gh --product <the waiting issue's repo>, or <the blocker's repo> when the waiting issue is in the home and the blocker in a listed repo of the home's owner; no new token, the product token as D-83 has it. Whether a home issue is already blocked by a listed one of the home's owner reads through that blocker's token, the one that writes the relation, so a private blocker plain gh can't see reads as linked. It links a listed issue as blocked by another listed one and a home issue as blocked by a listed one, and never a listed issue as blocked by a home-repo item: that exits 2 before any read, naming D-60, which this keeps. A component still refuses another repo's reference (D-47), and its message names the coordinator's --product link. A blocked-by relation needs a token that writes the waiting issue's repo and reads the blocker, whatever their owners: NOT_FOUND on the relation's write, after both issues resolved, is the writing token not reading the blocker, a refusal that writes the Depends on line and text-wait and prints text only: the writing token can't read <M>; NOT_FOUND on a sub-issue's write stays a gh failure. This replaces the reasoning of D-148 (a cross-owner relation GitHub refuses), whose rule D-149 restates and which stands
- Why: The App wrote blocked-by relations across owners on public blockers, and GitHub never returned a cross-owner refusal (#2477); what limits the write is the token's reach. The maintainer decided on 2026-12-08 that no new token is minted and the product token carries the cross-repo link
- Applies to: skills/github-issue-triage/scripts/chains.py, src/shipmill/link.py, docs/specs/017-work-chains.md, docs/specs/126-native-waits.md, docs/state-model.md, skills/github-issue-triage/references/triage-rubric.md, text-wait, coordinator
- Enforced by: tests/test_chains.py (S-126-19, S-126-20, S-126-21)
## D-164: The gate runs on the plugin's version, and no plugin check holds a session

- Decided: 2026-12-09, in shipmill/shipmill#2497
- Rule: Refines D-50, which stands otherwise (a release publishes before it moves its references, so the marketplace ref only ever names a version PyPI serves), and replaces its "the one plugin check that holds a session is PyPI answering 404 for the version sessions load" and spec 031's S-031-24 with: no gate launch reads PyPI and no plugin check holds a session; PYPI_WAIT is no longer a tick's decision, nor a status row read from the gate's log. The launchd job still starts the tick from shipmill@latest (S-031-18), but the tick runs on the version of the install a session in its checkout loads: before it reads GitHub, a tick whose own version differs from that install's (read with `claude plugin list --json` alone) asks `uvx shipmill==<plugin version> --version`, then replaces itself with `uvx shipmill==<plugin version>` and the same arguments, the environment variable SHIPMILL_GATE_SWITCHED naming the version it came from; a tick started with it set never re-executes again. The re-executed tick prints the switch and records it in tick.json and its ticks.jsonl line under switched (from, to, error), and `gate --json` gives switched in place of pypi. A re-exec uvx can't run (the index unreachable, a version it won't resolve, a probe that prints another version) is reported the same way, with its error, and the tick runs on its own version. The plugin's version may be older than the gate's, so the tick never re-executes into a release below 0.286.0 (plugin.SWITCH_FLOOR), the first whose tick.json read ignores a key it doesn't know: for a plugin below it the tick runs on its own version and records why under switched the same way, with no uvx probe, in its journal line and `gate --json` but not in tick.json, which that older plugin's strict read would refuse; every release before it refuses an unknown key (switched, and sweep and phases up to 0.277.x), so a re-exec into one would fail every tick after the first that wrote one. From that release on tick.json's read ignores a key it doesn't know and still fails on a known key's malformed value or a missing required key; tick.json records no writer version, so the floor is that constant. A failed plugin read keeps the tick as it is and the launch's plugin read reports it, as before. A tick.json a release before it wrote, PYPI_WAIT included, still reads. One switch remains for the person: keep the marketplace's autoUpdate, so every gate and session moves to a release together, or update by hand with `claude plugin update`
- Why: The job's uvx ran the newest release on PyPI on every tick, so the gate's version changed by itself mid-day and differed from the plugin its sessions load (one host ran 0.267.1 while the plugin was 0.267.0). The plist can't name the plugin's version, and spec 031's plugin read already finds it; with D-50, uvx always finds the version an installed plugin names, and PYPI_WAIT never held in 5 days on 29 gates
- Applies to: src/shipmill/gate.py, src/shipmill/cli.py, src/shipmill/plugin.py, src/shipmill/launchd.py, src/shipmill/status.py, docs/install.md, docs/gate-walk.md, docs/specs/031-plugin-pinned-release.md, tick.json, SHIPMILL_GATE_SWITCHED
- Enforced by: tests/test_gate_switch.py (test_2497_*), tests/test_gate_plugin.py (test_2497_no_launch_reads_pypi)

## D-165: The gate builds no goal report; the weekly retro opens the Direction proposals and proposes goals' plans

- Decided: 2026-12-09, in shipmill/shipmill#2488
- Rule: Supersedes D-125, and D-58's tier 7 row DIRECTION_DUE. No gate tick builds spec 027's goal report: the sweep, and tiers 5 and 7, run intake_state.py with --plans --projects --no-goal-triggers, so none runs retro.py gather --goals, takes its report.lock, or keeps goal-report.json, and no read passes --stale-report. Only what needs the report leaves the gate: DIRECTION_DUE leaves tier 7 and SWEPT in watch_state.py and walk.py, and the sweep's PLANS row carries no goal's PLAN_DUE (no-work or stalled) and no GOAL_OVERDUE, which intake reads from the goal triggers. PLANS stays in tier 7 and SWEPT, read without the report, so the gate still hands the rows that take up a reply (PLAN_ANSWERED, PLAN_ACCEPTED, PLAN_MALFORMED, PLAN_REPLACED, PLAN_DONE, PLAN_HOLD_MET, the project rows, GOAL_PROPOSAL_DUE, NEEDS_GOAL, GOAL_GONE, DECLINE_RECHECK), as it hands DIRECTION_PENDING; tier 7 is DIRECTION_PENDING, PLANS, SPEC_DUE, FEEDBACK_DUE, and S-111-12 holds unchanged. The full report (shipmill status, status --summary's GOALS line, shipmill goals report, and the watch's pass) still reads the goals whole and prints PLANS with its PLAN_DUE rows, GOALS, and DIRECTION_DUE. github-ship-watch's weekly retro, which gathers the report already, runs that full report, opens each DIRECTION_DUE goal's Direction proposal, and runs product intake on the PLANS row for each goal's PLAN_DUE; no new scheduler or command option. Amends S-110-8, S-110-9, S-110-10, S-028-13's and S-028-19's gate trigger
- Why: On one host from 2026-11-28 to 12-08 a product home's gather took 4 to 17 min under the host-wide report.lock, other gates read a stale report 21 times, 35 of 56 sweep failures since October came from inside intake_state.py --plans, and 24 of 29 Direction proposals the App opened had no reply. Which goal gets a proposal or a plan is the product level's, not the inner loop's; a reply to take up reads no report and stays the gate's. Zone contract-change, decided by `@romamo`'s answers on #2488 (option 1, the weekly retro) and on #2523 (option 1, keep the reply rows in the gate)
- Applies to: skills/github-ship-watch/scripts/watch_state.py, skills/github-ship-watch/SKILL.md, skills/product-intake/scripts/intake_state.py, skills/product-intake/SKILL.md, skills/shipmill-setup/SKILL.md, src/shipmill/walk.py, src/shipmill/gate.py, src/shipmill/doctor.py, docs/specs/028-plan-from-goals.md, docs/specs/110-watch-goal-status.md, docs/gate-walk.md, docs/flow.md, sweep.json, goal-report.json
- Enforced by: tests/test_goal_report_sweep.py (test_2488_*), tests/test_watch_goal_report.py (test_s110_8_*), tests/test_watch_plans.py (test_s028_13_the_sweeps_plans_row_carries_no_plan_due), tests/test_doctor_direction.py (test_2488_*)
- Supersedes: D-125

## D-166: A blocked-by NOT_FOUND names the issue the writing token couldn't read

- Decided: 2026-12-10, in shipmill/shipmill#2599
- Rule: Refines D-163's message, which stands otherwise: when the relation's write answers NOT_FOUND after both issues resolved, chains.py link --blocked-by prints text only: the writing token can't read <ref>, where <ref> is the issue that didn't resolve through the writing token: <N> (the waiting issue) when the blocker M resolved through it, <M> when N did, and <M> or <N>, the blocker first, when neither did (plain gh reads), so it can't tell. The text only: prefix that code reads is unchanged, and so are the Depends on line and text-wait it writes
- Why: With --product, one of the two issues may resolve through the very token that writes, so D-163's fixed <M> could name the issue the token reads and hide the one it can't (#2595). The maintainer took the new wording on the question on #2599
- Applies to: skills/github-issue-triage/scripts/chains.py, docs/specs/126-native-waits.md, docs/state-model.md, skills/github-issue-triage/SKILL.md, skills/github-issue-triage/references/triage-rubric.md, text-wait, coordinator
- Enforced by: tests/test_chains.py (S-126-20)

## D-167: A preflight's refusal for a cause of the host pauses the host, read before any read of the tick

- Decided: 2026-12-09, in shipmill/shipmill#2492
- Rule: Refines D-112 and D-124, which stand otherwise: the host's pauses are read before any GitHub read of a tick, not only before a launch. The first gate whose launch HOOKS_FAILED (a user- or managed-scope install, the failure naming neither the gate's checkout nor its project), CLAUDE_AUTH, or GITHUB_AUTH from an outage (a 5xx, a timeout, GitHub unreachable) refuses writes one record under $XDG_STATE_HOME/shipmill/host/: hooks_failed.json with the plugin version, claude_auth/<credential>.json named as spec 089's pauses are (D-100, never the token), github_auth/<bucket>.json on its spec 114 bucket, each under a flock and written atomically, a pause that holds kept. Every tick of every gate reads them right after the bucket's own pause, github_auth first, then, unless D-157 decides RUNNING for the gate's own running session (which renews its claims, S-102-9, since GitHub answers under these two), hooks_failed and claude_auth, read at max_sessions 1 after a STALLED session is stopped and after a last launch's end with a result is recorded (spec 048) when either is due; above [agents] max_sessions 1 (a gate.json with a live key) these two are read where spec 089's pause is, after the live sessions' claims are renewed (S-116-15) and the cap decides RUNNING, so a tick under the cap names the live sessions it leaves running. A pause that holds ends the tick PAUSED naming the pause and what lifts it: hooks_failed (headless gates alone) once the user- or managed-scope version a session would load differs, a gate with no such version read (a project or local install, none, a failed read) neither held by it nor lifting it, claude_auth once claude auth status passes, asked each tick, github_auth once GitHub answers the App check (GET /app first) or the host login's repo read, asked at most once every 5 minutes across the host. A GITHUB_AUTH 401, 403 or 404 and a self-test failure of the gate's own stay its own refusal. Each start and lift goes to host/pauses.jsonl; a malformed record fails the tick
- Why: A refused launch saves no cursor, so each tick walked again (100-150 s) only to be refused again, and every gate on the host found the same host-level cause on its own: on 2026-12-04 four gates walked about 154 s each, repeatedly, on HOOKS_FAILED (#2492)
- Applies to: src/shipmill/gate.py, src/shipmill/host_pause.py, src/shipmill/github_auth.py, src/shipmill/history.py, src/shipmill/status.py, src/shipmill/doctor.py, docs/gate-walk.md
- Enforced by: tests/test_gate_host_preflight.py

## D-168: A pull request that conflicts with the default branch is never read idle

- Decided: 2026-12-10, in shipmill/shipmill#2590
- Rule: Refines D-87 and D-111, which stand otherwise, for pull request subjects: a pull request whose mergeable state, as the change check's one query reads it, is CONFLICTING is never read idle, whatever happened on it since its hand. Its hand holds it for retry_hours as any hand does and is then handed again; it is never marked idle in handed.json, so GATE_IDLE never comes from the walk for it and idle_days never applies, and an idle mark an older walk left on one comes off. UNKNOWN, a state GitHub hasn't computed yet, is no conflict. The session it goes to rebases it, or writes on it why it can't: a strict Depends on line through shipmill link (WAITS_ON, D-159) or a needs-decision question, which is what stops the re-hand. status --item names that hand and its time, never an idle wait. handed.json's format is unchanged
- Why: A conflict comes from the default branch moving, which is no change on the pull request, so a session that left one for its conflict made it idle for idle_days (3) while status --item promised a rebase nobody held: on 2026-12-10 seven conflicting pull requests sat about seven hours until an unrelated label write woke them (#2590). The maintainer chose option 1, never read it idle, on #2590
- Applies to: docs/specs/092-parked-work-wakes.md, src/shipmill/walk.py, src/shipmill/item_status.py, skills/github-pr-triage/SKILL.md, skills/github-pr-triage/references/landing.md, docs/gate-walk.md, [agents] retry_hours, handed.json
- Enforced by: tests/test_conflict_never_idle.py (test_2590_*)

## D-169: A running tick's claim renewal reads with the cached read token

- Decided: 2026-12-10, in shipmill/shipmill#2482
- Rule: Supersedes D-157's clause on the renewal's token, which stands otherwise: at max_sessions 1 a tick whose session runs reads GitHub only for S-102-9's renewal of the gate's session's claims, and that renewal reads the claims with the tick's read token as every tick's read takes it (spec 093 as amended in #2482): the cached one while it has at least 30 minutes left, so a renewal mints none, else one minted anew, and one minted anew at once when GitHub refuses the cached one. A tick with no renewal due mints no token and reads no cached one
- Why: D-157 minted a new token for the renewal because reusing one across ticks was ruled out by #1980; #2539 made every tick reuse its cached read token with a 30-minute margin, which covers #1980, and the maintainer's answer on #2525 expected the renewal to follow it once #2482 landed
- Applies to: src/shipmill/gate.py, docs/specs/103-gate-fast-change.md, docs/gate-walk.md
- Enforced by: tests/test_gate_running_reads.py (S-103-32)

## D-170: An assisted merge commit names the App as co-author whoever opened the pull request

- Decided: 2026-12-06, in shipmill/shipmill#2254
- Rule: shipmill gh pr merge, written as a person in assisted mode (D-65), adds a Co-authored-by trailer naming the App's bot whenever it merges with a merge commit (--merge, or a stack's base under D-96), whoever opened the pull request, once and after the deciders; a squash merge keeps D-133's rule, no trailer naming the App when the App opened the pull request, since GitHub makes the opener the squash's author. D-133 stands otherwise: GitHub's author is kept and the decider is always named. Spec 051's S-051-11 is restated to say so
- Why: Checked live on 2026-12-06 by the maintainer: a merge commit of an App-opened pull request merged through a person's token has the merging person as its author and no trailer naming the App, so the record lost the agent's work (G-8); a squash kept the App as author. The maintainer, romamo, chose option 1, name the App whenever the merge is a merge commit, on shipmill/shipmill#2254 (a rule-departure decision)
- Applies to: src/shipmill/cli.py, src/shipmill/credit.py, docs/specs/051-write-as-the-decider.md, shipmill gh pr merge
- Enforced by: tests/test_person_write.py (S-051-11), with the implementing pull request of shipmill/shipmill#2254
- Supersedes: D-133

## D-171: The gate proposes config upgrades and the permission notice once per version change, not on every sweep

- Decided: 2026-12-11, in shipmill/shipmill#2503
- Rule: Refines D-58 and D-86, which stand otherwise, and replaces the sweep trigger of S-047-5 and S-060-7: the gate keeps in proposed.json in its state directory the version it ran at, and for the upgrade proposal the digest of the config it read at the default branch's head, the last time the config-upgrade proposal (spec 047) and the permission notice (spec 060) ran, each with whether it failed, written only after it ran and never by a dry run. The proposal runs on the first tick, a sweep or not, whose gate version or config digest differs from what it last ran at, once; the notice on the first tick whose gate version differs, once, still reading the installation with its own installation-wide token as D-86 says. A sweep with neither changed runs neither; one that failed runs again on the next sweep. A missing or unreadable proposed.json reads as neither ran, so a gate's first tick, and the first after an upgrade of the gate that changed the file, runs both. The pre-check's gate side runs the change check while proposed.json is behind the gate's version. A tick that proposes without sweeping keeps the outcome in sweep.json beside the last sweep's rows; a sweep that proposes nothing keeps the last outcome. The release workflow's upgrade job is unchanged
- Why: A new proposal can appear only when the running shipmill's catalogue changes, or the config it reads does (a config edit can make an upgrade pending, or decide one whose issue the proposal then closes, S-047-3), yet every sweep reran both every sweep_hours, the notice minting an installation-wide token each time (#2503). The maintainer chose option 1 on #2503: the notice moves to the version trigger and keeps its own installation read, since the tick's cached read token covers only the gate's repo; a permission granted or a repo adding [environments] is seen at the next version change
- Applies to: src/shipmill/gate.py, src/shipmill/upgrades.py, src/shipmill/permission_notice.py, docs/specs/047-upgrades-reach-every-repo.md, docs/specs/060-app-permission-notice.md, docs/gate-walk.md, proposed.json, sweep.json, [agents] sweep_hours
- Enforced by: tests/test_proposed_on_change.py (S-047-21, S-060-16)
- Zone: contract-change (notify, veto until 2026-12-12T12:11:24Z)

## D-172: A sweep deletes the lapsed claims of closed items, each at the tip read

- Decided: 2026-12-10, in shipmill/shipmill#2495
- Rule: Amends spec 102's rule that no claim ref is deleted, which stands otherwise: after its walk, a sweep tick deletes each refs/shipmill/claims/<N> whose until has passed on a number the walk's list read (every open issue and pull request, spec 123) doesn't name, from the claims and the list the tick already read, adding no read; a sweep whose walk read no claims or no list deletes none. A live claim, a lapsed claim of an open item, and an unreadable claim are kept, so a delete never races a take-over (the walk hands and claims only open items, S-102-6). Each delete is GraphQL updateRefs with an all-zero afterOid and the tip read as beforeOid, 100 refs a mutation, a refused batch tried again one ref a mutation, so a ref whose tip moved since the read is never deleted. A failed delete is sweep.json's claims line and fails nothing. A release still keeps its ref, and a dry run and a repo with no writer of claims (D-54) delete none
- Why: Spec 102 kept every claim ref ever written, so every claims read paged git/matching-refs and read each tip's message by GraphQL: shipmill/shipmill carried 272 claim refs, every one lapsed, growing about 68 a day since 2026-12-04 (#2495). The maintainer filed #2495 asking for the sweep to delete the lapsed claims of closed items; GitHub's updateRefs schema documents an all-zero afterOid as a delete conditioned on beforeOid, so the delete is a compare-and-swap like every other claim write
- Applies to: docs/specs/102-issue-claim.md, src/shipmill/claims.py, src/shipmill/github.py, src/shipmill/gate.py, src/shipmill/walk.py, docs/gate-walk.md, sweep.json
- Enforced by: tests/test_claims.py, tests/test_github_claims.py, tests/test_gate_claims.py (test_s102_18_*)

## D-173: shipmill opportunity accept names an open goal or a standing measure the direction lists

- Decided: 2026-12-11, in shipmill/shipmill#2425
- Rule: Refines D-152, which stands otherwise, and carries it to the command that writes the accept: shipmill opportunity accept <n> G-<n> takes an open goal of kind goal or a standing measure the direction lists, and its accept G-<n> naming a measure is that measure's plan request as D-152 reads it; a met or dropped goal, a goal of no kind, and an id the direction lacks still exit 2 and write nothing. Amends S-107-7 and S-108-8, which refused a measure
- Why: D-152 made intake_state.py read an accept naming a standing measure as that measure's plan request, while S-107-7 and S-108-8 still refused one, so a session could not relay the very accept the reader counts (#2404). Decided by `@romamo`'s answer on #2425 (option 1, amend both)
- Applies to: src/shipmill/cli.py, src/shipmill/answer.py, docs/specs/107-relayed-answer.md, docs/specs/108-lifecycle-moves.md, docs/flow.md, docs/goals.md
- Enforced by: tests/test_moves_accept_measure.py (test_s107_7_*, test_s108_8_*)

## D-174: docs/retry-policy.md is the one retry policy every command follows

- Decided: 2026-12-08, in shipmill/shipmill#2489
- Rule: docs/retry-policy.md is binding on every shipmill command, tick, and session that calls GitHub, git, or the package index: for each failure class (transient network, 5xx, rate limit, refused auth, client 4xx, disk) and operation kind (read, conditional write, plain write) it names the retries, the waits and the longest wait, and what follows when they run out, and it maps a headless session's end to its pause or backoff. A read may run again. A write is never run again after a failure after which it may have landed; it runs again only after a failure that proves it did not land: GitHub's secondary-limit refusal of a one-request write (`gh api` without --paginate, its stdin unread), or a read of origin that shows it absent (a release tag's push, a release's sync commit rebuilt on a fresh fetch of its branch). A conditional write reads its outcome back. One implementation runs gh for shipmill, gh_call.py under spec 114's budget entry point, and a path that retries on its own joins it rather than adding a second mechanism. A change to a retry, a wait, or what follows a failure changes the page in the same pull request, and every path the page lists as a gap links its own issue
- Why: Retries were decided in several places (gh_call.py's transient read rerun and rate-limit wait, spec 114's budget waits, the session-end pauses and error backoff of specs 089 and 095) while shipmill gh, the tick's git fetch and ls-remote, and uvx had none; on one host 6 ticks ended ERROR in 5 days on a single network failure (#2489). One page, checked against the code's constants, keeps the paths from drifting apart (G-15)
- Applies to: docs/retry-policy.md, skills/github-ship-watch/scripts/gh_call.py, src/shipmill/gh_call.py, src/shipmill/github_budget.py, src/shipmill/claims.py, src/shipmill/app_gh.py, src/shipmill/gate.py, src/shipmill/walk.py, src/shipmill/claude_pause.py, src/shipmill/host_pause.py, src/shipmill/gitrepo.py, src/shipmill/land.py, src/shipmill/launchd.py, src/shipmill/plugin.py, src/shipmill/tick_read.py, skills/github-ship-watch/scripts/metrics.py, skills/github-ship-watch/scripts/retro.py
- Enforced by: review: a pull request that changes a retry, a wait, or a session end's mapping without changing docs/retry-policy.md is refused

## D-175: A headless gate session loads the repo's settings and carries only the user's hooks, deny rules, model, env and plugin entry

- Decided: 2026-12-12, in shipmill/shipmill#2690
- Rule: Every headless gate session starts with --setting-sources project,local. The gate carries, from the user's ~/.claude/settings.json into its own --settings, the hooks and permissions.deny unchanged, the model, the env under the gate's own keys, and the enabledPlugins entry of shipmill@shipmill alone; every other user key, and the user's CLAUDE.md, skills, agents, commands and auto-memory, is not loaded. A user settings file that is malformed in a carried key stops the launch with exit 2. shipmill verify reads the user's deny rules and not its allow rules. An interactive session is unchanged (spec 139)
- Why: Every thread of a headless session loaded the person's own skill listing, global CLAUDE.md and memory, about 6k tokens a thread and about 4.9% of shipmill/shipmill's gate week of 2026-12-05..12; nothing protective is dropped unnamed: hooks and deny rules carry over, on the maintainer's condition
- Applies to: src/shipmill/gate.py, src/shipmill/verify.py, docs/specs/005-headless-mode.md, docs/install.md, skills/shipmill-setup/SKILL.md, headless sessions
- Enforced by: the spec 139 tests (with the implementing PR)
- Superseded by: D-176

## D-176: A headless gate session gets the user's env in its process environment, never in an argument

- Decided: 2026-12-12, in shipmill/shipmill#2694
- Rule: Every headless gate session starts with --setting-sources project,local. The gate carries, from the user's ~/.claude/settings.json, the hooks and permissions.deny unchanged, the model, and the enabledPlugins entry of shipmill@shipmill alone into its own --settings, and the user's env into the session's process environment over the gate's own, under the gate's own keys (a token, SHIPMILL_GATE, the maintainer, a sandbox's), which win; no user env value is ever a process argument. Every other user key, and the user's CLAUDE.md, skills, agents, commands and auto-memory, is not loaded. A user settings file that can't be read or is malformed in a carried key stops the launch with exit 2. shipmill verify reads the user's deny rules and not its allow rules. An interactive session is unchanged (spec 139). This supersedes D-175, whose rule it keeps but for where env goes
- Why: D-175 put the user's env into the --settings JSON, a process argument ps shows to every process on the host, so a token in a user's env would leak while a gate session runs, against spec 004; review of #2694 found it with a probe. The process environment over a 0600 settings file, because the gate already builds the session's process environment (spec 035 puts the token there) and a file would have to be written, removed, and could be left holding a secret when the gate is killed. The maintainer chose to amend first on #2694
- Applies to: src/shipmill/gate.py, docs/specs/139-headless-project-settings.md, headless sessions
- Enforced by: the spec 139 tests (with the implementing PR)
- Supersedes: D-175

## D-177: shipmill gh refuses a verdict whose Files: line pr_gate.py can't read

- Decided: 2026-12-12, in shipmill/shipmill#2708
- Rule: In a repo whose .github/shipmill.toml has [agents], shipmill gh refuses with exit 2, before any token or gh, a comment, issue, pull request, or review body (D-130's bodies; an edit of a posted record is not read) whose first line past its leading shipmill marker lines (pr_gate.py's allowing_line) starts Triage: **implement** or Proposed plan:, and one of whose lines outside a fence that pr_gate.py counts as a Files: line names no path in backticks, an empty path, an absolute path, or a path holding '..'; the message names the form - Files: `{path}`, `{glob}`. The check reads the body with pr_gate.py's own allowing_line and files_lines, so the two can't drift; a body with no Files: line, or that is no such verdict, passes. pr_gate.py's reading of an allowance is unchanged (S-085-1, S-085-8): a list under a bare Files: line is still not read
- Why: #2705's verdict listed its allowed files as bullets under a bare Files: line, so pr_gate.py read them as unreadable and held #2706 after its review and CI passed (spec 085 fails closed). Catching the form when the verdict is written, as D-130 refuses a question without a zone line, keeps S-085's fail-closed reading; reading list items under a bare Files: line would widen what a stored comment allows
- Applies to: src/shipmill/decision_label.py, src/shipmill/cli.py, skills/github-pr-triage/scripts/pr_gate.py, skills/github-issue-triage/references/comments.md
- Enforced by: tests/test_files_line_refusal.py
- Zone: contract-change (notify, veto until 2026-12-13T14:25:00Z)

## D-178: A reviewed pull request held only by missing pull-request CI is parked for the maintainer too

- Decided: 2026-12-12, in shipmill/shipmill#2712
- Rule: Refines D-153, which stands otherwise: the park it reads has a second source. github-pr-triage's pr_gate.py --park also labels role:maintainer and assigns the maintainer a pull request whose verdict is PENDING only for zero checks on its head (mergeable, no base check rerunning), whose review is recorded as the gate counts it (spec 055, spec 118), when no workflow under .github/workflows/ at the base ref the gate reads runs on pull_request, pull_request_target, or merge_group (doctor's ci row, its trigger reading re-implemented in the script); its parked: line names the missing pull-request CI. The verdict and the exit code stay PENDING (#1776), --wait is unchanged, and the park is the final render's. An unreviewed pull request, one with a check pending or failed, and one in a repository with pull-request CI are not parked. watch_state.py then lists it in PRS_PARKED as WITH_PERSON, and status --summary and queue read it under waits on you by D-153 with no new read; status --item alone reads the checkout's workflows, and on such a parked pull request without checks names the cause in doctor's words and both clears: add pull-request CI, or merge it by hand (S-094-10 holds)
- Why: In a gated repository with no pull-request CI, a pull request whose review recorded MERGE read PENDING forever, the gate kept handing it to sessions that had nothing to do on it, and status read it needs attention though only the maintainer could move it (#2712). Not taken: a fact row in watch_state.py for repositories without pull-request CI, which adds a per-walk read of the workflows and a second path to the same reading
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, skills/github-pr-triage/SKILL.md, src/shipmill/item_status.py, src/shipmill/doctor.py
- Enforced by: tests/test_pr_gate.py (test_2712_*), tests/test_maintainer_merge_waits.py (test_2712_*)
- Zone: contract-change (notify, veto until 2026-12-13T15:46:00Z)

## D-179: A pre-check move runs the change check on the same tick, with no window

- Decided: 2026-12-12, in shipmill/shipmill#2568
- Rule: Supersedes D-118's clause that the change check runs at most once in any --every minutes, D-146, and D-156's "a move is pending"; the rest of D-118 (the pre-check, the hold read before every change check, a launch only after a change check), D-58's reads and walk, D-156's sweep floor and outside wait, and D-157 stand. A gate tick with no session of the gate working runs the change check whenever its pre-check moved or a gate-side change is due. A tick whose change check failed or whose walk didn't settle keeps the pre-check reads it started with, so the next pre-check sees the move again. precheck.json keeps no pending, tried or writer; shipmill gate --every is accepted and read by nothing
- Why: The pre-check already gates the change check, so the window only delayed a seen move, by up to --every minutes (07:53 seen, 08:06 launch on 2026-12-10, #2568); the change check's cost now follows the moves, at most one per tick. Recorded from spec 138, which the maintainer approved
- Applies to: src/shipmill/gate.py, src/shipmill/launchd.py, src/shipmill/cli.py, docs/specs/103-gate-fast-change.md, docs/specs/136-session-wait.md, docs/gate-walk.md, docs/install.md, skills/shipmill-setup/SKILL.md, skills/github-ship-watch/SKILL.md, shipmill gate, shipmill launchd, precheck.json
- Enforced by: tests/test_gate_precheck_move.py (S-138-12 to S-138-14, S-138-16, S-138-17), tests/test_launchd_precheck.py (S-138-15)
- Supersedes: D-146

## D-180: A relay names the question it answers, and the merge gate skips one naming another

- Decided: 2026-12-12, in shipmill/shipmill#2625
- Rule: As D-89 and D-93, save that a relay by the --bot-login may name the question comment it answers on a hidden line <!-- shipmill:answers <id> -->, the id at the end of that comment's URL (#issuecomment-<id>); shipmill decision answer writes it as the relay's last line. retro.py's parse_relay leaves the line out of the grammar wherever it stands, as it does the agent marker, and reads two such lines naming different comments as format. pr_gate.py's acceptance and its issue-question hold, the retro's count (S-030-18), and status --item skip a relay whose line names another comment than the open question: it answers that question not and replaces no earlier answer, so the maintainer's earlier answer still counts. A relay without the line, and a question read without its URL, read as D-89 and D-93 say, and a person's direct reply reads as D-89 says. status --item names the answer the merge gate counts on a pull request's own newest question. This refines D-89 and D-93
- Why: A session relayed the lifting of a shipmill:waits-on hold in the Decision by grammar, its answer line prose that takes no option; the gate read it as the newest answer to the PR's open question, asked that question again though the maintainer had answered 1, and the PR missed its land window (#2625). Decided by `@romamo` on #2625 (option 1, relayed 2026-12-12); a separate form for lifting a hold (option 2) was not taken
- Applies to: skills/github-ship-watch/scripts/retro.py, skills/github-pr-triage/scripts/pr_gate.py, src/shipmill/answer.py, src/shipmill/cli.py, src/shipmill/item_status.py, skills/github-issue-triage/references/needs-decision.md, skills/github-pr-triage/SKILL.md, docs/specs/055-landing-rules-in-code.md, needs-decision answers, Decision by
- Enforced by: tests/test_relay_names_question.py
- Superseded by: D-231

## D-181: A decision note records the maintainer's choice on an item with no question

- Decided: 2026-12-13, in shipmill/shipmill#2726
- Rule: Triage and product intake read a comment by the --bot-login or an OWNER, MEMBER, or COLLABORATOR whose first line is <!-- shipmill:decision-note --> and whose lines are shipmill decision note's form (a Decided by line naming the login in a code span, one Choice: line, at most one Until: line) as the named maintainer's choice on that item, which shipmill decision note writes only for a login the maintainer role resolves. The note only restrains: the agents don't propose its declined or deferred work again before its Until: condition holds. It answers no question, approves nothing, and moves no label, merge, or close, so no gate counts it as an answer or an approval. This is an exception to D-62 for this one record, as D-68 is for a goal plan's relay: the note carries the agent marker and still counts, because it records a choice the maintainer made in the session. A relay header on an item with no question stays refused (S-055-5), save D-103's veto after a decided marker
- Why: A maintainer's choice made in a session on an item with no needs-decision question had no form: a relay was refused for want of a question (#1947) and a plain note was read by nobody, so declined or deferred work could be proposed again, against G-22 (shipmill/shipmill#2726, asked for by the maintainer in a session on 2026-12-13). A record that can only hold work back keeps D-62's failure mode: a note missed is a proposal made again, never work started
- Applies to: src/shipmill/decision_note.py, src/shipmill/cli.py, skills/github-issue-triage/scripts/triage_state.py, skills/product-intake/scripts/intake_state.py, skills/github-issue-triage/references/needs-decision.md, docs/specs/144-decision-note.md, decision note
- Enforced by: the spec 144 tests

## D-182: An open question has one reading, withdrawn questions skipped and a repeat read by the answer it repeats

- Decided: 2026-12-13, in shipmill/shipmill#2737
- Rule: As D-89 and D-180, save that every reader of an item's open question (pr_gate.py's acceptance and its issue-question hold, status --item, and shipmill decision answer) reads it from the comments alike, through retro.py: a trusted comment whose first line is <!-- shipmill:withdrawn --> takes back the newest trusted question before it, and that question, what came after it, and the marker are left out (live). A trusted question with no answer of its own that asks again what an earlier one asked, the same zone on its zone line and either asks on `Asked for:` lines that the earlier one names too or, naming none, the same head on its head line, with no other question between them, is read by the earlier question's newest answer when that answer takes the recommended option and its relay is counted (answered_before); the first earlier repeat with an answer decides, so the maintainer's newest answer to the ask wins; pr_gate.py counts it only while it covers the judged head as D-89, D-108, and D-140 say, else the repeat stands open. A question without a zone line, or one naming no ask on an issue, is never a repeat, and an answer to the repeat itself wins. status --item reads a repeat by the earlier answer only at the same head, since it can't judge coverage. The needs-decision label is a view of the open question, not its test: decision answer answers the open question with or without it, and takes the label off only when it is on. shipmill gh refuses, before gh runs, a new question that repeats an answered one (answered_before) at the same head line, or with none on both, naming the earlier question; at another head it posts, and the gate judges the answer. shipmill gh's label rule (D-21, #1331) reads as before, so a withdrawn marker still lets the label come off. This refines D-89 and D-180
- Why: On #2734 a gate session asked the scope question three minutes after the maintainer's answer to it was relayed; the gate read only the newest question and put the pull request back to NEEDS_DECISION, a withdrawn question would have read open too, and decision answer refused the repeat because it carried no label, so the relay was posted by hand (#2737). It breaks G-22: the maintainer is asked again what they already answered. A bug fix under G-22 and G-23, decided in the session that fixed it; matching the questions by their whole text was not taken, since a session words the same ask differently
- Applies to: skills/github-ship-watch/scripts/retro.py, skills/github-pr-triage/scripts/pr_gate.py, src/shipmill/item_status.py, src/shipmill/answer.py, src/shipmill/decision_label.py, src/shipmill/app_gh.py, src/shipmill/cli.py, skills/github-issue-triage/references/needs-decision.md, needs-decision questions, withdrawn questions
- Enforced by: tests/test_answered_question.py

## D-183: A session's end is read from its result: a network end pauses the host and counts no dead session, and Claude's API 403 ends auth and pauses the host until a probe passes

- Decided: 2026-12-12, in shipmill/shipmill#2493
- Rule: Replaces D-112's network part and refines D-100 for Claude's API 403; every other part of both stands, as do D-113, D-147, and D-167. A network failure in a failed tool call no longer ends a session error: a session whose last result has is_error false ends ok whatever network failure it retried on its way (GitHub's rate limit and a full disk still end it github_limit and disk). A session whose last result has is_error true, or that has none, ends network when the network stopped it: a network failure in a failed tool result of its tail that answers a Bash call running gh or shipmill (plain or through uvx), or git with a subcommand that talks to a remote (fetch, pull, push, clone, ls-remote, remote update, submodule update, found past git's global options such as -C and -c), and nothing else but the shell's own builtins (cd, echo, and the like) and filters of a pipe (tail, grep, jq, and the like), when that command's last run failed so, or in Claude Code's own error on stderr or in a failed result, save one a STALLED tick stopped, which ends error. A call with a git part reads as the network's only on git's own failure, a line starting fatal:, error:, or ssh: that names a network failure, since a push's or pull's hooks print the project's text. Any other command's output that names a network failure, a test run's included, a local git call's (commit, bisect, rebase, and the like, whose hooks and runs are the project's), and the output of a call that chains such a command with a git call, is the project's and leaves the end error, so it counts toward DEAD_STREAK. A network hand drops on the tick that records it, never turns idle, and counts no attempt toward DEAD_STREAK or the error backoff, as a github_limit or disk hand does. A network end writes host/network/<bucket>.json under $XDG_STATE_HOME/shipmill on the gate's spec 114 bucket, read with D-167's github_auth before any GitHub read of a tick and lifted the same way, once GitHub answers the App check (GET /app first) or the host login's repo read, asked at most once every 5 minutes across the host. Claude's API 403 (an api_error_status of 403, or API Error: 403 or organization has disabled Claude in a failed result or on stderr, never in a tool's result) ends auth, writes no spec 089 credential pause, whose lift on a new token can't clear an account's refusal, and writes host/claude_refused/<credential>.json, read with D-167's claude_auth: at most once every 30 minutes across the host one gate asks claude auth status, and when it passes that gate alone becomes the probe and may launch; a session launched after the latest refusal, which only a probe gate starts while the pause holds, lifts the pause when it ends ok, however long it ran and whichever gate probes by then, and re-arms it for 30 minutes when Claude's API refuses it again, while every other gate stays paused. Each of these two records names the session whose end wrote it, so the same end never writes it again after a lift, and each start and lift goes to host/pauses.jsonl. status, history, and the watch name network and claude_refused as they name the other ends and pauses. D-100's auth pause, lifted when the token changes or for the login when claude auth status reports one, stands for a 401 or a refused credential
- Why: One session retried a reset connection, finished with is_error false, and was read error: SESSION_DEAD, a DEAD_STREAK count, and its item handed again (#2493). A network failure that stops a session belongs to the host, not the item, so counting it as a dead session holds the item for nothing while every other gate meets the same failure. An organization that disabled Claude Code's access answered 403, which read error, so nothing paused and the next session met the same 403; a new token can't lift that refusal and claude auth status can pass through it, so only a session that Claude's API accepts proves it lifted, and one probe on the host at a time keeps the cost to one session per 30 minutes
- Applies to: src/shipmill/gate.py, src/shipmill/walk.py, src/shipmill/host_pause.py, src/shipmill/history.py, src/shipmill/status.py, skills/github-ship-watch/scripts/watch_state.py, docs/retry-policy.md, handed.json
- Enforced by: tests/test_session_network_end.py, tests/test_gate_outside_ends.py

## D-184: A pool review closes a duplicate at notify, never asking

- Decided: 2026-12-13, in shipmill/shipmill#2745
- Rule: shipmill pool take closes a duplicate the pool review proposed as the App whenever the triage-verdict zone is at act, notify, or ask: at act with the duplicate verdict alone, at notify or ask with the decided comment and the decided label too (D-48's notify), and the pool review's record reports the close. It posts no needs-decision question for a duplicate. At never it closes nothing and the duplicate stays a proposal. A person's reopen is the veto: the next run records the proposal declined (undone). This departs from spec 030's ask for this one move; every other triage-verdict decision at ask still asks
- Why: Closing a duplicate is reversible, so a question per duplicate costs the maintainer more than a wrong close does, against G-22; the App filed 216 issues in a week (#2683). The maintainer chose notify over ask in a session on 2026-12-13 when approving spec 145
- Applies to: src/shipmill/pool.py, docs/specs/145-pool-review.md, pool take
- Enforced by: the spec 145 tests (S-145-9)

## D-185: A skill script holds no logic; every rule is package code, and a script runs its CLI command

- Decided: 2026-12-13, in shipmill/shipmill#2645
- Rule: Replaces the rule in CLAUDE.md, docs/state-model.md ("Where a rule lives") and docs/flow.md that a skill script runs with no package, on Python 3.10 with no dependencies, and may hold a rule: each script's logic is a module of the package (src/shipmill/state/ for the state readers, src/shipmill/scripts/ for the rest), typed under strict mypy, and a command of the CLI (shipmill state <name>, shipmill script <name>); the file at the script's path keeps only a guard and a shim, Python 3.10 compatible and standard library only, that runs the package beside it or, where none is, replaces its process with uvx shipmill==<plugin.json version> and its command. No module under src/shipmill/ runs or loads a skill script once the move is done, and the gate reads its tiers in process. Skills and docs name the uvx shipmill==<version> command for every state read. A rule lives in code or in prose, no third place
- Why: The package reached the rules through a subprocess per tier and stdout it parsed again, or by loading a script from a file, so a rule both sides needed was written in a script or copied (TRUSTED in five scripts and seven modules), and queue and the walk built separate views of one state (#2646). Every skill already runs the pinned CLI for its writes (D-160, D-164), so the no-package mode bought little; spec 148
- Applies to: CLAUDE.md, docs/state-model.md, docs/flow.md, docs/domain-inventory.md, skills/*/scripts/*.py, skills/*/SKILL.md, skills/*/references/*.md, src/shipmill/state/, src/shipmill/scripts/, src/shipmill/gate.py, src/shipmill/triage_states.py, src/shipmill/bundle.py, shipmill state, shipmill script
- Enforced by: the spec 148 tests (S-148-2, S-148-9, S-148-10)

## D-186: The gate's walk alone decides whether build work starts, from one start predicate in code

- Decided: 2026-12-12, in shipmill/shipmill#2638
- Rule: The walk hands an ISSUES NEEDS_PR or UNBLOCKED row, or a stack whose bases wait on no answer, only when no clause of the start predicate (`src/shipmill/start.py`, spec 130) holds: `blocker`, `spec`, `revert`, `veto`, `stack`, `claim`, `wip`, `questions`, each read from the source spec 130 names. A held candidate is no item and records no hand; its idle hand keeps its mark save one due after `idle_days`. `queue` and `status --item` print the clause; `held.json` is a cache of the last walk's held candidates and decides no hand. Skill prose points to the gate and decides nothing. This refines D-58 (a tier 6 build row is an item only when the predicate holds) and D-87 (a held subject's hand, as above), and relies on D-154 for the list read in every repo
- Why: the gate handed rows a session then refused under a full `wip` (#2312, #2336), and a dependent could stack on a pull request waiting on the maintainer's answer, since those rules lived in prose; one predicate gives the gate, `queue`, `status` and the skills one answer
- Applies to: src/shipmill/start.py, src/shipmill/walk.py, src/shipmill/gate.py, src/shipmill/queue.py, src/shipmill/item_status.py, skills/github-issue-triage/scripts/triage_state.py, skills/github-ship-watch/scripts/watch_state.py, skills/github-issue-triage/SKILL.md, skills/github-issue-triage/references/spec-gate.md, docs/state-model.md, [agents] wip, [agents] questions, held.json
- Enforced by: tests of spec 130 (test_s130_*)

## D-187: Asking, deciding, and the allowing verdict are written by their operations, and shipmill gh parses no write's body

- Decided: 2026-12-13, in shipmill/shipmill#2731
- Rule: A needs-decision question is posted by shipmill decision ask, a decided comment by shipmill decision decide, a Triage: **implement** or Proposed plan: verdict by shipmill triage verdict, and every relay, a veto included, by its spec 107, 143, or 144 command (spec 150). Each operation checks the rules D-104, D-130, D-177, and D-182 set, unchanged, before its write, and reads the head, the checks, the zone's level, and veto_hours itself. shipmill gh refuses with exit 2, before any token or read, a hand-written body whose first line is the needs-decision or a decided marker, whose allowing line starts Triage: **implement** or Proposed plan:, or whose first line is a Decision by relay header, with an answer line or none (QUESTION_BY_OPERATION, DECIDED_BY_OPERATION, VERDICT_BY_OPERATION, RELAY_BY_OPERATION), routing by that marker alone; the bodies the operations compose pass. This refines D-104, D-130, D-177, and D-182 (their rules move from shipmill gh to the operations) and D-120 as spec 143 did: a relay posts only under a question and a veto only after a decided marker, each by its command alone, so D-120's veto relay by hand is refused too
- Why: Each rule was checked after a session composed the body by hand from prose, so a session learned the grammar from refusals and copied a head or a CI state from another command's output; one operation per act checks every rule before the write and returns a coded refusal (spec 143, #2727, #2731)
- Applies to: src/shipmill/asking.py, src/shipmill/app_gh.py, src/shipmill/decision_label.py, src/shipmill/cli.py, src/shipmill/operations.py, skills/github-issue-triage/references/needs-decision.md, skills/github-issue-triage/references/comments.md, skills/github-issue-triage/references/autonomy.md, skills/github-issue-triage/references/spec-gate.md, needs-decision questions, decided comments, triage verdicts
- Enforced by: tests of spec 150 (test_s150_*)

## D-188: Every gh call shipmill's code makes runs through gh_call.run and the budget once, and runs again by its kind

- Decided: 2026-12-13, in shipmill/shipmill#2803
- Rule: Refines D-174 (its rule that a write runs again only after a failure that proves it did not land gives way to the kinds below, and its one-implementation sentence becomes binding on every call), D-124 (the ledger's graphql budget is read with GraphQL's own rateLimit probe and each answer's headers, not with gh api rate_limit alone), and D-187 (the runner finds a marked write's body to add its marker, and reads nothing else in it). Every gh process the package and the skill scripts start goes through gh_call.run, which runs it through spec 114's github_budget.call exactly once: in process on the bucket SHIPMILL_GH_BUCKET names (else host) when gh is the real gh, or through the shim or the session's gh helper when gh resolves to one; the exceptions are the rate-limit probes, gh auth, and shipmill gh's terminal and streaming runs, each named at its spawn. Every place that puts an App token in a gh environment names its bucket. Each call has one kind: read, idempotent write (an edit, a close or reopen without a comment, a merge pinned with --match-head-commit, a gh api PUT, PATCH, or DELETE), marked write (a comment, a new issue or pull request), or once write (anything else). A refusal by GitHub's primary or secondary limit was not performed, so a read, an idempotent write, and a one-request once write wait and run again: until the reset the call's own answer carries (its headers, or GraphQL's rateLimit, never REST /rate_limit's graphql) when it is within the call's bound, 90 s in all for a session call (SESSION_WAIT, under Claude Code's 2 min Bash timeout, admission included) and WAIT_MAX (5 min) for a tick's or a report's, 5 to 15 s when it is already past, and spec 114's secondary waits; a reset beyond the bound exits 75 and is saved in the bucket's record. An ambiguous failure (a timeout, a cut connection, a 5xx) runs a read and an idempotent write again; a marked write carries a hidden shipmill:call marker and runs again only after a read shows the marker absent; a once write runs once and says it may have gone through. One owner, github_budget's attempts, holds every wait, so no wait stacks on another. A tick refused by the limit ends PAUSED, not ERROR; a secondary-limit refusal past its waits pauses the bucket for a fixed hold, since it carries no reset. Each call appends one line to the bucket's call ledger with its kind, command, caller, GraphQL cost, result, waits, and runs
- Why: On 2026-12-13 the App's installation spent its GraphQL points several times: ticks ended ERROR, commands failed on the first refusal, a pause lifted on a stale /rate_limit, and the spenders were found by reading transcripts; a person's read commands spent the installation's points outside the budget, and safe writes were never run again (spec 155)
- Applies to: docs/retry-policy.md, skills/github-ship-watch/scripts/gh_call.py, src/shipmill/gh_call.py, src/shipmill/gh_kind.py, src/shipmill/call_ledger.py, src/shipmill/github_budget.py, src/shipmill/host_pause.py, src/shipmill/app_gh.py, src/shipmill/tick_read.py, src/shipmill/cli.py, src/shipmill/gate.py, src/shipmill/walk.py, skills/*/scripts/*.py, shipmill budget spend
- Enforced by: tests of spec 155 (test_s155_*)

## D-189: An agent's pull request is opened by shipmill pr open, and shipmill gh opens none by hand

- Decided: 2026-12-13, in shipmill/shipmill#2800
- Rule: As D-187, for the opening of a pull request: shipmill pr open (spec 156) opens an agent's pull request, composing its body file's text, its ## Plan section from typed flags, and its Shipmill-Session and Shipmill-Origin lines (spec 119), and checks before any write, with coded refusals, the plan rule spec 055 set (pr_gate.py's plan_problems by the default branch's docs/product.md; none without the file), the session rule of S-119-5, and the free-text rules of spec 150 (D-61, D-94), in every mode. It writes through shipmill gh's composed route, so the identity (D-54, D-65, spec 037's identity = host and --as-host), the agent marker (D-62), the origin lines' check, and the leak check apply to it as to any write. shipmill spec open and shipmill revert open open theirs through the same operation in process. shipmill gh refuses with exit 2, after its identity refusals and before any token or read, every gh pr create and gh api POST on repos/<owner>/<repo>/pulls not on the composed route, whatever the body holds (PULL_REQUEST_BY_OPERATION), routing by the command alone, so it reads no write's body for a domain rule. The allowed files (spec 085) and the triage verdict's goals stay pr_gate.py's checks at the merge. This refines D-187 and keeps D-34's rule that an agent's pull request carries its plan
- Why: hold_plan was the last body shipmill gh parsed for a domain rule: a session composed the plan and the origin lines by hand from the skills' prose and learned their grammar from prose refusals, and shipmill gh guessed from the body whether it held a plan, a Spec for line, or neither (spec 156, #2800, #2727)
- Applies to: src/shipmill/pr_open.py, src/shipmill/pr_plan.py, src/shipmill/app_gh.py, src/shipmill/cli.py, src/shipmill/operations.py, src/shipmill/spec_open.py, src/shipmill/revert.py, skills/github-issue-resolve/SKILL.md, skills/github-issue-triage/references/implementer-brief.md, skills/github-pr-triage/references/landing.md, skills/github-pr-triage/references/ci-failures.md, skills/command-forms.toml, pull request creation
- Enforced by: tests of spec 156 (test_s156_*)

## D-190: queue is an alias of the gate's dry-run walk, and status --item reads the same walk

- Decided: 2026-12-13, in shipmill/shipmill#2637
- Rule: Who holds an open item, in `shipmill queue` and `shipmill status --item`, is what the gate's walk reads for it. `gate --dry-run --walk` lists every open issue and pull request with its walk status, holder, reason, the facts that decide no holder, and `pr_gate.py`'s verdict, reading every tier to its end and running `pr_gate.py` once on every open pull request, as JSON or as text grouped by holder (`--view tier` for the walk's order). `queue` is only an alias of that command: it keeps no computation, holder rule, fallback, or output of its own, and chooses only the checkout it runs in, this host's gate job's for the repo, else the one it is given, whose own state the walk reads. Without a gate job it runs the same walk; it never reads the GitHub facts alone. `queue --fleet` is removed; each repo is read by its own walk. `status --item` prints the same listing's record of its item. No command keeps a second rule for who holds an item. A real tick still walks as D-58, D-87, and D-154 say; D-55 and D-154 stand otherwise, and `status --summary` keeps reading the facts
- Why: Two algorithms for who holds an item drifted: `queue` and `status --item` put a pull request on the maintainer while the gate held it for an incident, then `behind:`, then a hand retried the next day (#2407). The maintainer refused a second reading of the gate's facts on shipmill/shipmill#2428 and chose this design, then, on shipmill/shipmill#2637, made `queue` use the gate's own workflow with no second path and removed `queue --fleet`
- Applies to: `src/shipmill/gate.py`, `src/shipmill/walk.py`, `src/shipmill/queue.py`, `src/shipmill/item_status.py`, `src/shipmill/status.py`, `src/shipmill/cli.py`, `docs/specs/094-status-records.md`, `docs/specs/104-status-item-why.md`, `shipmill queue`, `shipmill status --item`, `shipmill gate --dry-run --walk`
- Enforced by: tests of spec 141 (test_s141_*)

## D-191: An open item's holder is placed through its chain by the model's one rule

- Decided: 2026-12-14, in shipmill/shipmill#2839
- Rule: `queue`, `status --item`, `gate --dry-run --walk`, and the tick's `items` read one record per open item, `model.Reading` over `model.Item`, and place its holder through the open items it waits on with `model.chain` (spec 146's `placed` and `carrier`) over the walk's own holders. No module keeps a second rule for who holds an item or for its chain. This refines D-190, whose `waiting` item read its holder from its own row alone (S-141-4): that holder is now the record's `own`, and its `holder` is placed through its chain
- Why: a blocked issue read `postponed` in `queue` while its blocker waited on the maintainer (#2649), and the walk's record couldn't say what waits on the maintainer behind what (#2667)
- Applies to: `src/shipmill/model.py`, `src/shipmill/walk.py`, `src/shipmill/gate.py`, `src/shipmill/queue.py`, `src/shipmill/item_status.py`, `shipmill queue`, `shipmill status --item`, `shipmill gate --dry-run --walk`, `tick.json`
- Enforced by: tests of spec 149 (test_s149_*)

## D-192: A lifecycle move reads no item state after its writes

- Decided: 2026-12-15, in shipmill/shipmill#2889
- Rule: `decision answer`, `decision note`, `goal-plan answer`, `project`, `opportunity`, and spec 107's commands print the URL of what they wrote and nothing after it: none reads the item's state after its writes, and each exits 0 once its writes are done. A session that needs the item's state asks `shipmill status --item <n>` itself. This drops S-108-13 and the state line S-131-6 and S-144-1 printed
- Why: the state line ran a full `status --item`, whose gate listing (D-190) runs `pr_gate.py` on every open pull request: two relays on 2026-12-15 waited 180 s each and exited 1 for moves that were written (#2898). The move already knows what it wrote, the read right after it adds nothing a session can't ask later, and a written move must not exit as a failure
- Applies to: `src/shipmill/cli.py`, `src/shipmill/moves.py`, `docs/specs/108-lifecycle-moves.md`, `docs/specs/131-remove-state-labels.md`, `docs/specs/144-decision-note.md`, `shipmill decision`, `shipmill goal-plan`, `shipmill project`, `shipmill opportunity`
- Enforced by: tests of S-108-15 (test_s108_15_*), test_s131_6_*, test_s144_1_through_the_cli_it_prints_the_url_alone

## D-193: An item's facts are cached from GitHub alone and every reader derives state on read; shipmill items show is the first reader

- Decided: 2026-12-15, in shipmill/shipmill#2889
- Rule: One item cache, `items-v<N>.db` in the gate's state folder, holds only the facts GitHub holds about each item (`model.ItemFacts`) and the links between them, a cache of the forge (N-2) read through one path, "these items, no older than T" (`model.ItemSource`, spec 158). The triage state, the holder, the chain and every time-bound state are derived on read by `model.derive` with the reader's own code and clock; the gate's own state (its hands, claims and walk readings) stays in its own files, and no derived result (a holder, a state, a `pr_gate.py` verdict) is written to the cache. A stale signal (an operation's write through spec 143's shared path, a changed `updatedAt` in the list read, a change of the schema) deletes rows, and a missing or too old row is read from GitHub and written: no command prints from the cache alone. Every full read of an item by the reads spec 158 names writes its row; the gate's tick writes none yet and becomes a writer in a later spec, without changing what it decides. Its age bound is policy, `[agents] cache_days`, 7 days by default. It sits in the Foundation's layers (#2646): a concept any module outside the cache sees (the facts, held by `model.Item` as `facts` with no field declared twice, the link kinds, the marker types the facts carry, the facts' age, the read path's Protocol and `model.derive`) is the model's and declared once; what only the cache sees (its tables, schema version, codec and tombstones) stays in the SQLite adapter, which holds no rule and no reader imports. The first reader is a second version beside the old commands, with no compatibility with them: `shipmill items show N` drills from N along its links and never runs the walk but on a flag, and `--compare` sets it beside `status --item N`. D-190 stands for `status --item`, `queue` and `gate --dry-run --walk` until a later decision chooses, after testing, which side changes
- Why: each reader read GitHub on its own and computed the same facts again, so one fact had as many copies as readers (G-23, #2363) and each copy cost its reads (G-15); `status --item`'s walk took 103 s for 14 open pull requests to print one item, and a move's state line timed out on it (#2898, #2889). Caching facts rather than results lets a gate and a session on different versions share one cache while each derives with its own rules, which keeps D-190's reason (#2407) without a rebuild per version. The maintainer chose this design in the chat recorded on #2889, and chose to start with `items show` as a second version tested beside `status --item`
- Applies to: `src/shipmill/item_cache.py`, `src/shipmill/model.py`, `src/shipmill/operations.py`, `src/shipmill/agents.py`, `docs/domain-inventory.md`, `src/shipmill/cli.py`, `src/shipmill/gate.py`, `src/shipmill/walk.py`, `src/shipmill/item_list.py`, `src/shipmill/item_links.py`, `src/shipmill/state/triage.py`, `src/shipmill/triage_states.py`, `src/shipmill/scripts/pr_gate.py`, `src/shipmill/moves.py`, `items-v<N>.db`, `shipmill items show`
- Enforced by: tests of spec 158 (test_s158_*)

## D-194: A pull request's verdict is kept for reuse, apart from the facts, keyed by every input it read

- Decided: 2026-12-15, in shipmill/shipmill#2909
- Rule: Every run of `pr_gate.py` records each verdict it reached, before the land window's step, with a key of every input its judgment read (`model.VerdictKey`, spec 159: the pull request's head, its check rollup state and `updatedAt`, the `updatedAt` of every thread it read, the base's head and rollup state, the policy commit, the rules version and its arguments), in a `verdicts` table of spec 158's item cache, never in an `items` row. A reader reuses a stored verdict only when its own key equals the stored one in every part, and applies the land window with its own clock (`model.queued`); a mismatched key is no verdict. A judgment that read an input the key can't name, a run with `--park`, and a run from a source checkout record nothing. The merge never reuses a verdict: it judges fresh. This refines spec 158's rule (shipmill/shipmill#2907) that no derived result is written to the item cache: a verdict is the one derived result kept there, in its own table, keyed by its inputs
- Why: a verdict costs several GitHub reads per pull request and every reader paid them again for a verdict whose inputs hadn't moved (G-15); spec 158 kept derived results out of the cache because they depend on rules, policy and the clock, which a key of every input settles, the clock aside, which is applied on read. The maintainer chose on 2026-12-15 to give the store its own spec
- Applies to: `src/shipmill/scripts/pr_gate.py`, `src/shipmill/model.py`, `src/shipmill/verdict_row.py`, `src/shipmill/item_cache.py`, `src/shipmill/item_list.py`, `src/shipmill/gate.py`, `src/shipmill/merge_gate.py`, `skills/github-pr-triage/references/landing.md`, `items-v<N>.db`, `shipmill items show`
- Enforced by: tests of spec 159 (test_s159_*)

## D-195: A concept seen outside the layer that uses it is declared once in the Foundation

- Decided: 2026-12-15, in shipmill/shipmill#2646
- Rule: A domain concept that any layer, adapter, or reconciler other than the one using it sees is the Foundation's and is declared once: in the model (`src/shipmill/model.py`), or in the operations for a move, or in the policy for a setting. A concept only one layer or adapter sees stays inside it, as its own detail, and is declared nowhere else. A spec that adds or moves a concept places it by this rule; spec 158's "What is the model's and what is the cache's" is the worked example
- Why: Two declarations of one concept let two readers of an item disagree, as `queue` and the walk named different holders for one item (#2646, G-23, #2363). The maintainer stated the rule on 2026-12-15 while designing spec 158, so the item cache keeps its storage to itself and stores the model's types, and asked for it to be written down with `docs/foundation.md`
- Applies to: `src/shipmill/model.py`, `src/shipmill/operations.py`, the policy modules, `docs/foundation.md`, `docs/domain-inventory.md`, `docs/specs/`, every new type a spec declares
- Enforced by: review

## D-196: The item cache keeps GitHub's answers to the triage rules' repo reads for one hour

- Decided: 2026-12-15, in shipmill/shipmill#2940
- Rule: Beside the items' facts, spec 158's item cache may keep GitHub's whole answers to the repo reads the triage rules make when a reader derives (the tags and their older pages, a compare's files, the direction's history, the merged decided pull requests), in an `answers` table keyed by the query and its variables or the `gh` command, through `item_cache.StoredReads`. An answer is served for at most one hour of its own (`item_cache.ANSWER_AGE`), never `cache_days`, and read again after; a reader asking for fresh reads serves none. A read that is no read of GitHub, such as the direction's `shipmill product show` over the checkout, is never kept, so each worktree reads its own. An answer with errors, or a command that failed, is not kept. This refines D-193's rule that the cache holds only items' facts: these answers are GitHub's, kept in their own table, and no derived result is
- Why: the production rules read tags, decided pull requests and the direction's history on every `items show`, so a warm reader still called GitHub (S-158-11, G-15). Kept for `cache_days`, a release, a veto or a direction change could go unseen for up to 7 days, and a direction kept from one worktree would be read by another; an hour keeps `items show` warm while it sees each within the hour. The maintainer chose this option on the needs-decision question on #2940
- Applies to: `src/shipmill/item_cache.py`, `src/shipmill/state/triage.py`, `src/shipmill/cli.py`, `items-v<N>.db`, `shipmill items show`
- Enforced by: tests/test_s158_pull_rows.py (test_d196_*, test_s158_11_*)

## D-197: shipmill's machine markers are not text, and every one is written in one grammar

- Decided: 2026-12-15, in shipmill/shipmill#2952
- Rule: Every marker shipmill writes on GitHub is one line `<!-- shipmill:<kind>( <key>=<value>)* -->`, right under a visible line that says the same thing in words. Its kind, its keys as value objects, who may write it, what it means and its visible template are declared once in one append-only registry, `model.MARKS`, a Foundation concept (D-195) listed in `docs/foundation.md`; the text grammar is a codec in an adapter, `src/shipmill/marker_text.py`, whose `render` writes the visible line and the marker from the registry and whose `parse` alone reads them, a visible line that disagrees with its marker making the marker malformed (spec 160); a kind or key the reader's registry doesn't know is unknown, not malformed, and a key never changes its meaning. Such a marker is machine data in a closed grammar, not text: refining D-193 and S-158-2, the item cache holds each marker of shipmill's own (D-62) as its kind and keys, in one `marks` table with its text's author and time, and still holds no body's or comment's text. A new kind or key needs no field of `model.ItemFacts` and no raise of the cache's schema
- Why: a person must be able to see and contest what shipmill recorded, so the words they read come from the marker itself. Keeping all text out of the cache turned each marker and prose convention into its own typed field, with a schema raise and a spec amendment each (#2921 to #2924, #2950), and the markers had a dozen spellings with a regex per reader. The maintainer chose one grammar and one table on 2026-12-15 (#2952)
- Applies to: `src/shipmill/model.py`, `src/shipmill/marker_text.py`, `src/shipmill/item_cache.py`, `items-v<N>.db`, every module that writes or reads a `<!-- shipmill` line, `docs/specs/158-item-cache.md`, `docs/foundation.md`
- Enforced by: tests of spec 160 (test_s160_*)

## D-198: A person's prose is read once by the triage agent, and the deterministic readers read only markers and native fields

- Decided: 2026-12-15, in shipmill/shipmill#2952
- Rule: A body or comment that is not shipmill's own (D-62) is prose. A trusted author's prose (D-16) is read once by the triage skill of its item's kind, or product intake for a plan's answers, which records what it concludes with `shipmill readings record` as a `read` marker in the item's one readings comment, posted by the App and bound to the text's `databaseId` (or `body`) and edited time. A text with no reading bound to its current edited time gives its item `UNREAD`, held by the agent, and no lifecycle move closes, merges, lands or files the item while it stands. A wrong reading is corrected by reading again and replacing it. The deterministic readers (the triage read, `model.derive`, `items show`, the gate and `pr_gate.py`'s verdict, intake's plan state, the retro's and veto counts) read markers and GitHub's native fields and relations alone, never a body's or comment's text; a dependency or a parent is a native relation where the forge can hold it. Existing markers and prose are migrated once by `shipmill markers migrate`, the only bridge: no reader reads a legacy spelling or falls back to prose in any release, and a reader that meets an unmigrated repo (legacy markers, none in the grammar) stops with an error naming the migration
- Why: each regex over a person's words held until someone worded a sentence another way (#1005, #1976, #2478), and was repeated in each reader that needed it. Reading once with an agent, and showing the reading beside the text, makes the conclusion a fact every reader shares and a person can see and correct. The maintainer chose this on 2026-12-15 (#2952)
- Applies to: `src/shipmill/state/triage.py`, `src/shipmill/state/intake.py`, `src/shipmill/model.py`, `src/shipmill/items_show.py`, `src/shipmill/walk.py`, `src/shipmill/gate.py`, `src/shipmill/scripts/pr_gate.py`, `src/shipmill/scripts/retro.py`, `src/shipmill/veto.py`, `skills/github-issue-triage/`, `skills/github-pr-triage/`, `skills/product-intake/`, `shipmill readings`, `shipmill markers migrate`
- Enforced by: tests of spec 160 (test_s160_*)

## D-199: Nothing is migrated to spec 160's markers, and a legacy text of shipmill's own holds nothing

- Decided: 2026-12-16, in shipmill/shipmill#2961
- Rule: Refines D-198, which stands otherwise: its clause that existing markers and prose are migrated once by `shipmill markers migrate`, and that a reader stops on an unmigrated repo, gives way. shipmill migrates nothing and keeps no backward compatibility: no command edits a legacy line into the grammar, no module keeps a parser of a legacy spelling or a prose convention spec 160 retires (no `legacy_marks.py`), and no reader stops on a repo that holds only legacy lines. A legacy text is a text of shipmill's own (D-62) whose `agent` marker has no visible line right above it, created and last edited before `model.LEGACY_CUTOFF` (the time part 4 lands) and, where the App is set, written by the App: every reader reads it as holding no marker and no malformed line, and it is owed no reading. Any other text of that shape is `MARKER_MALFORMED`. Reading it as nothing must not fail open: an open item with a legacy text is `LEGACY`, held by the agent and handed to the triage skill of its kind, and no lifecycle move closes, merges, lands or files it until a `verdict` (issue) or `review` (pull request) pair of shipmill's own, newer than its newest legacy text, lifts it; `pr_gate.py` holds a pull request that closes or is part of a `LEGACY` issue; and a `decided` item with a legacy text holds a veto window open until the cutoff plus 168 hours (D-48). In a text whose `agent` marker stands under its visible line, a line that opens `<!-- shipmill` and breaks the grammar stays malformed
- Why: a one-time migration is a large command written to run once, its legacy parsers kept alive beside the new readers, and a fail-fast error that blocks every reader until someone runs it. Reading a legacy text as nothing alone would fail open, since a hold it stood for (a veto window, a verdict's allowed files, a `## Check` (D-79), a question's wait) would lapse unseen, so `LEGACY` holds each such item until triage reads it again, which costs less than migrating every item. The cutoff and the App's authorship keep a bare `agent` marker written later, by a person or a writer that dropped its visible line, from passing as legacy. The maintainer chose no migration on 2026-12-16 (#2961)
- Applies to: `docs/specs/160-marker-grammar.md`, `src/shipmill/marker_text.py`, `src/shipmill/state/triage.py`, `src/shipmill/items_show.py`, `src/shipmill/walk.py`, `src/shipmill/gate.py`, `src/shipmill/scripts/pr_gate.py`, `src/shipmill/veto.py`, every module that read a legacy spelling or a prose convention
- Enforced by: tests of spec 160 (test_s160_5, test_s160_29, test_s160_30, test_s160_33 to test_s160_36)

## D-200: status --item, queue and status --summary answer from the item cache, and queue is no longer the walk's alias

- Decided: 2026-12-16, in shipmill/shipmill#2889
- Rule: Supersedes D-190's rule that `queue` is an alias of `gate --dry-run --walk` and that `status --item` reads that walk's listing, and settles the later decision D-193 left open: `shipmill status --item N`, `shipmill queue`, `shipmill status --summary` and `shipmill items show N` keep their names and flags, and read through spec 158's read path (`model.ItemSource`), computing their answers in one place (`items_show.answer` and `items_show.listing`, `model.derive`, `model.chain`, and the start predicate of `src/shipmill/start.py` over the derived readings), with the gate's walk readings and hands taken from its last tick's own files; `items show N` and `status --item N` give one answer. Each call runs its repo's list read first (`list_age` 0), another repo's within `item_cache.ANSWER_AGE`, keeps rows the list read didn't delete for `[agents] cache_days`, and reads whether a `shipmill-hold` issue is open live, never from kept answers; `--fresh` reads every row again. A pull request's verdict comes from spec 159's store when its key matches; otherwise `status --item N` judges N alone with `pr_gate.py`, and `queue` and `status --summary` carry none. The merge, the lifecycle moves and the gate's real tick read GitHub as before, and `gate --dry-run --walk` stays the gate's own listing; `--compare` sets it beside each command for one release. D-191 stands: one rule places a holder, now in one derivation for every reader
- Why: the walk read every tier and judged every open pull request to print one item (103 s for 14 open pull requests, #2889, #2898), while `items show` answered from cached facts in seconds and agreed with it on 11 of 12 items, the twelfth fixed by spec 160 part 3c-5 (#2947, #2992). The maintainer chose on 2026-12-16 to switch the existing commands internally rather than rewrite the skills to call `items show`, so every skill and session that calls them gets the cached answer unchanged (spec 161)
- Applies to: `src/shipmill/cli.py`, `src/shipmill/item_status.py`, `src/shipmill/status.py`, `src/shipmill/status_summary.py`, `src/shipmill/item_records.py`, `src/shipmill/items_show.py`, `src/shipmill/model.py`, `src/shipmill/item_cache.py`, `src/shipmill/start.py`, `shipmill status --item`, `shipmill queue`, `shipmill status --summary`, `shipmill items show`
- Enforced by: tests of spec 161 (test_s161_*)
- Superseded by: D-205

## D-201: A read command builds one answer object, an output model declares what its text shows, and the renderer knows no field

- Decided: 2026-12-16, in shipmill/shipmill#2889
- Rule: Every shipmill read command builds one answer object, a flat type of the data model (for an item: what it is, who holds it, what is needed and by when, then its detail fields) that knows nothing of output, and that object is the only place anything it prints is computed. Which of its fields text shows by default is declared by the output model, `src/shipmill/views.py`: one `View` per answer type, naming that type and the fields its text shows, in order; every output declaration lives in that one file, and no command or renderer holds a list of fields. The renderer, `src/shipmill/present.py`, is generic and knows no field: its JSON is the answer's full serialization, every field and nothing else, and its text is one labelled line for each field the View names, every field under `-v`, with no other formatting logic, so no text line exists without a JSON field behind it. A command prints JSON when stdout is not a terminal (an agent, a script, a pipe) and text on a terminal; `--json` and `--text` override, and a person piping to `grep` passes `--text`. Spec 161 applies this to `status --item`, `queue`, `status --summary` and `items show`; every other read command moves to it when it is next changed, and a new read command follows it from the start, with a View of its own. Its tests check the answer object and the Views, not two outputs side by side
- Why: `status --item` assembled its JSON from several records with keys dropped and added and printed text lines no JSON field held, so the two outputs could say different things, and a person read a dozen lines where three answered the question. One answer per command makes the JSON and the text agree by construction, gives agents (which read through pipes) the full answer by default, and gives a person the short one; declaring the text's fields in one output model keeps the data model free of output and every output choice in one place. The maintainer decided this on 2026-12-16, reviewing spec 161
- Applies to: `src/shipmill/views.py`, `src/shipmill/present.py`, `src/shipmill/model.py`, `src/shipmill/cli.py`, `src/shipmill/items_show.py`, `src/shipmill/status_summary.py`, every shipmill read command, `docs/specs/`
- Enforced by: tests of spec 161 (test_s161_16, test_s161_19 to test_s161_22); review for the other read commands

## D-202: A gate session's prompt starts the skill that owns its rows

- Decided: 2026-12-15, in shipmill/shipmill#2877
- Rule: When every row the gate hands a session is owned by another skill than the one the [agents] prompt starts (a github-ship-watch row under a github-issue-triage prompt), the gate heads the session's prompt with the rows' own fix: command in place of the [agents] prompt, keeping its autonomy, headless, and role lines; a launch hands one owner's rows at a time, and a row the [agents] prompt's skill owns keeps the repo's prompt as its head
- Why: Triage refuses a ship-watch row by its own rule, so under a triage prompt a maintainer's answer to the direction question or a config upgrade was never taken up while status said an agent had it; heading the prompt with the owner's command starts the right skill without changing either skill's rule
- Applies to: src/shipmill/gate.py, [agents] prompt, the gate's session prompt
- Enforced by: review

## D-203: An issue's dependency the forge can't hold is shipmill's `item depends=` pair or the App's `waits-on` comment, and text-wait marks it

- Decided: 2026-12-17, in shipmill/shipmill#3037
- Rule: Supersedes D-148's and D-149's `Depends on` line and `shipmill link --migrate`, and refines D-163's text form, which stand otherwise. An issue's dependency comes from the blocked-by relation. Where the forge refuses one, `chains.py link` records it as the `item depends=` pair on shipmill's own issue, or the App's `waits-on` comment (through `shipmill wait`) on a person's issue. Unlink takes it off the same way. Either way the change adds or removes text-wait. The list read reads those records alone on text-wait issues, judging authorship by the rule triage reads with (the `--bot-login`, or any Bot where only the config's app_id is known; D-62 without the App). No `Depends on` line is written or read, and `link --migrate` is gone (spec 160, S-160-23, S-126-1 to 7 dropped). The rest of D-148 and D-149 stands: the label is written only with the link change, no sweep corrects it, and the list read reads nothing more when none is set
- Why: spec 160 retires the person-prose `Depends on` line (D-198, D-199). A line anyone could paste or lose let a hold fail open, while the pair and the App's comment are written by shipmill alone and read the same way by triage, link, the list read, doctor and the pool. The maintainer approved the record in #3029 on 2026-12-17
- Applies to: `src/shipmill/scripts/chains.py`, `src/shipmill/state/triage.py`, `src/shipmill/item_list.py`, `src/shipmill/label_waits.py`, `src/shipmill/pool.py`, `src/shipmill/wait.py`, `docs/specs/160-marker-grammar.md`, `docs/specs/041-chain-integrity.md`, `docs/specs/017-work-chains.md`
- Enforced by: tests of spec 160 (test_s160_issue_depends.py)

## D-204: The legacy cutoff is the moment PyPI serves the first release that ships spec 160 part 4

- Decided: 2026-12-17, in shipmill/shipmill#3042
- Rule: Supersedes D-199's "the time part 4 lands" for `model.LEGACY_CUTOFF`, and D-199 stands otherwise. The cutoff is the moment PyPI serves the first release of shipmill that ships part 4 (#2961), when its writers, which put the visible line above the agent marker, are out. Neither the merge time nor a time fixed in advance counts. The cutoff stays unset (`None`) in the code until that release is out. While it is unset, every text of shipmill's own with a bare `agent` marker is a legacy text, whatever its date, and a legacy decision's veto window has no end (`veto.LEGACY_UNTIL` is None): an item labelled `decided` with a legacy text holds a `veto_lanes` lane, and a veto of one counts, until the cutoff is set. The change after that release sets the cutoff to the moment its files were uploaded (PyPI's `upload_time` of that version, the latest of its files). From then on, a text of that shape created or edited at or after the cutoff is `MARKER_MALFORMED`, and a legacy decision's veto counts until the cutoff plus 168 hours
- Why: a cutoff before the new writers are released would read the old writers' texts, written in the gap, as malformed. A cutoff fixed at merge time can fall before the release that ships the writers. Unset until the release reads every such text as legacy, which holds its item as `LEGACY` and fails closed. A moment read off the published release can't fall before it. The maintainer chose this on 2026-12-17, reviewing #3042
- Applies to: `src/shipmill/model.py` (`LEGACY_CUTOFF`, `is_legacy`), `src/shipmill/veto.py` (`LEGACY_UNTIL`), `docs/specs/160-marker-grammar.md`
- Enforced by: tests of spec 160 (test_s160_35, test_s160_36)
- Superseded by: D-206

## D-205: status --item, queue and status --summary are dropped; items show answers what the skills read, and goals become items

- Decided: 2026-12-17, in shipmill/shipmill#3046
- Rule: Supersedes D-200: `shipmill status --item` (an item's number and a goal's `G-n`), `shipmill queue` and `shipmill status --summary` are not moved onto the item cache but deleted, with the code only they run, and each exits 2 naming what to run instead (`shipmill items show N`, `shipmill items show G-n`, `shipmill gate --dry-run --walk`, `shipmill status`); `items show`'s `schema` 1 output and its `--compare` go too. `items show N` is the one item command: it reads through spec 158's read path with its repo's list read first (`list_age` 0), another repo's within `item_cache.ANSWER_AGE`, rows kept for `[agents] cache_days`, and the `shipmill-hold` read live; it answers `model.ItemAnswer` through `present.py` (D-201), and gains the three things the skills read from `status --item`: `start`, the start predicate's answer computed by `src/shipmill/start.py` over the open set's derived readings; `conditions`, the open items that keep an issue open, each with its own derived state, holder and what clears it; and `step`, the newest trusted hand-off pair's step. It runs no `pr_gate.py`: a pull request carries spec 159's stored verdict when its key matches, else none, as the gate hasn't judged it. Narrows D-201's last clause: spec 161 applies D-201 to `items show` alone, the rest of D-201 standing. Spec 091 (`status --summary`) is stopped. The skills that called a dropped command switch in the pull request that deletes it, and each earlier spec's criterion whose behaviour was a dropped command, `items show`'s `schema` 1 output or its `--compare` is marked dropped there, with its test, the pull request listing each one it marks. `shipmill gate --dry-run --walk` stays the gate's own listing, unchanged. `status --item`'s other schema 2 keys (bucket, waiter records, closes, closing pull requests, warnings, zone, accept, step_kind, a closed item's closer and release tags) and `status --item G-n`'s explanation beyond the goal's state, holder and linked items are not carried. A goal of the direction becomes an item of kind `goal` in the cache (`model.ItemRef`'s `owner/name G-n` form, a new cache schema), its facts read from the direction and kept while its files' blob SHAs match, linked to its plans (the `goal-plan` issues product intake counts as plans) and their open projects; `items show G-n` shows its state from `model.goal_state`, computed from the cache alone and differing from product intake's `goal_rows` where that reads plan triggers or plan outcomes, what holds it and its linked items one line each. `items show N` lists its open sub-issues one line each, with state, holder and what clears it; no listing command replaces `queue` (`shipmill items list` is dropped), and `gate --dry-run --walk` stays the gate's own listing
- Why: moving `status --item` meant computing every key of its schema 2 JSON from facts the cache doesn't hold, while the skills read three of them. `queue` is the gate's dry-run walk, which gets fast once the gate itself reads from the cache and reuses `pr_gate.py`'s verdicts (spec 159, a later spec, or v2), so a cache path for it now would be thrown away; a summary can later be given from the last tick's record. Dropping the three leaves one item command and removes the largest of the old read paths; goals as items and sub-issue lines give from the cache what `status --item G-n` showed. The maintainer chose this on 2026-12-17, changing his 2026-12-16 option 1, and added the goal item and the sub-issue lines when approving it, dropping `items list` (spec 161)
- Applies to: `docs/specs/161-status-from-cache.md`, `src/shipmill/cli.py`, `src/shipmill/item_status.py`, `src/shipmill/item_records.py`, `src/shipmill/item_links.py`, `src/shipmill/status_summary.py`, `src/shipmill/items_show.py`, `src/shipmill/model.py`, `shipmill status --item`, `shipmill queue`, `shipmill status --summary`, `shipmill items show`, `src/shipmill/state/watch.py`, `src/shipmill/gate.py`, `src/shipmill/product_home.py`, `src/shipmill/start.py`, `src/shipmill/item_cache.py`, `src/shipmill/state/intake.py`, `docs/specs/091-status-summary.md`, `docs/specs/141-queue-from-gate-walk.md`, `docs/flow.md`, the skills that called a dropped command, the criteria of earlier specs that checked one
- Enforced by: tests of spec 161 (test_s161_17, test_s161_24 to test_s161_31)
- Supersedes: D-200

## D-206: The legacy cutoff is the latest of 0.337.0's upload, the change that stops 0.336.0, and the App's last 0.336.0 text

- Decided: 2026-12-17, in shipmill/shipmill#3044
- Rule: Supersedes D-204's value for `model.LEGACY_CUTOFF` (PyPI's `upload_time` of the first release that ships part 4), and D-204 stands otherwise. Sessions started before the plugin's pin moved kept writing through 0.336.0, which predates spec 160's writers, after 0.337.0 was out (#3054). So the cutoff is the latest of three moments: the upload of 0.337.0's last file (2026-12-17T13:49:11.968Z), the merge of #3055 (2026-12-17T15:18:24Z), which makes this repo's config require 0.337.0 so an older shipmill stops before it writes, and the newest text of shipmill's own with a bare `agent` marker that a scan of the App's comments, bodies and reviews since 13:49Z finds right before the cutoff is set (2026-12-17T15:11:37Z, #3051's comment 7810445017). It is set only once every running session writes through 0.337.0 or later; the pin's move alone is not enough. The cutoff is 2026-12-17T15:18:24Z
- Why: a cutoff at the upload would read the 0.336.0 texts written after it as `MARKER_MALFORMED`, which only a hand edit fixes, where a legacy one is lifted by triage reading the item again. Taking the latest of the three keeps every text an old writer left on the legacy side, and the open items those texts held were re-written through 0.337.0 or later before it was set. The maintainer chose this rule in chat on 2026-12-17 (recorded on #3044, 7810650699)
- Applies to: `src/shipmill/model.py` (`LEGACY_CUTOFF`), `src/shipmill/veto.py` (`LEGACY_UNTIL`), `docs/specs/160-marker-grammar.md`
- Enforced by: tests of spec 160 (test_s160_35, test_s160_36)
- Supersedes: D-204

## D-207: An open shipmill-hold issue holds build work through the start predicate's hold clause

- Decided: 2026-12-17, in shipmill/shipmill#3056
- Rule: Refines D-186: the start predicate's clauses gain `hold`, after `questions`. A build candidate is held while an issue labelled `shipmill-hold` (D-15) is open in its repo; the hold names each such issue, the maintainer holds it, and it clears when they close. `items show N` reads the open hold issues live from the list read of N's repo that it makes on every call, never from the cache's kept answers, and a failed list read fails the answer rather than reading as no hold. The clause is computed in `src/shipmill/start.py` alone, as D-186's are. `conditions` names each open hold issue of a held candidate, beside the other held clauses' items
- Why: S-161-23 wants a release hold opened after the kept answers were read to hold the next `items show N` of a build candidate, and D-186 listed no clause that reads it, so the hold was only a lowered land level; one clause in `start.py` keeps the predicate in one module (S-161-16). The maintainer accepted it on #3056 on 2026-12-17
- Applies to: `src/shipmill/start.py`, `src/shipmill/items_show.py`, `shipmill items show`, the `shipmill-hold` label
- Enforced by: tests of spec 161 (test_s161_23_*, test_s161_24_a_held_clauses_item_is_a_condition)

## D-208: A test never monkeypatches; it passes the dependency in

- Decided: 2026-12-17, in shipmill/shipmill#3049
- Rule: A test under tests/ never monkeypatches in any form: no monkeypatch fixture (setattr, setenv, delenv, chdir, syspath_prepend), no pytest.MonkeyPatch, no unittest.mock.patch (patch.object, patch.dict, patch.multiple included), and no assignment to a module's or object's attribute to replace a dependency. A test passes the dependency in instead, as the CLI's main(...) takes gh_capture, gh_runner, environ, home, signer and api; where the code under test reads the environment, the working directory or a tool itself, it gains a parameter whose default is the real one, so every caller's behaviour stays. Ruff's TID251 bans pytest.MonkeyPatch, _pytest.monkeypatch, unittest.mock.patch and mock.patch under tests/ however they are imported or aliased, and a test fails on the word monkeypatch, MonkeyPatch or mock.patch anywhere under tests/, which catches the fixture by its name, typed or not, and getfixturevalue. Neither catches a hand-written replacement (module.x = fake, setattr(module, ...), os.environ or sys.path edits, os.chdir): review holds the rule there
- Why: A patched dependency hides the seam the code should have, leaks between tests run in one process, and passes while the code still reads the real environment; a dependency passed in is visible in the signature and its default keeps production unchanged. The rule lived only in the skills' briefs, and 19 uses had landed on main. The maintainer decided it in chat on 2026-12-17
- Applies to: tests/, pyproject.toml ([tool.ruff.lint] TID251), the package code a test drives
- Enforced by: ruff TID251 (banned-api in pyproject.toml, scoped to tests/); tests/test_no_monkeypatch.py

## D-209: An approved spec text survives main landing part of its change

- Decided: 2026-12-18, in shipmill/shipmill#3088
- Rule: `specs.py same-approval` also exits 0 when the spec file reads byte for byte the same at the judged head as at the answered head and, section by section, both the judged head's own change to it (against its merge-base) and main's change to it between the two heads' merge-bases remove and add only what the answered head's own change removes and adds: an earlier pull request landed part of the change on main, and what lands is the text the answer approved. A head whose text is the same but whose change undoes a change of main's (a line main added, or moved to another section) still asks. This refines D-81: a change to a spec that only main's landing made smaller is no change to the spec
- Why: On 2026-12-17 #3038 (spec 041) and #3040 (spec 160) asked the maintainer again after a sibling pull request landed part of the same spec edit, though each spec read exactly as approved; same-approval compares each head's own change, which main had made smaller
- Applies to: skills/github-issue-triage/scripts/specs.py (src/shipmill/scripts/specs.py), skills/github-pr-triage/scripts/pr_gate.py, spec approval
- Enforced by: tests/test_same_approval_landed_part.py

## D-210: An item cache row records the login and extraction version its facts were extracted with, and that is no trust verdict

- Decided: 2026-12-18, in shipmill/shipmill#3098
- Rule: Each `items` row of spec 158's item cache records the `--bot-login` its facts were extracted with (D-62: with an App set, only the App's text is shipmill's own), compared folded with its `[bot]` suffix kept, or none, and `item_cache.EXTRACTION`, the version of how a read extracts facts. A reader serves only a row of its own login and version, and reads any other again as if missing; the drill follows only such rows' links. Every writer (`items show`, the triage read's cache write, `pr_gate.py`'s) passes the login its read extracted with. The recorded login is no trust verdict and no derived state (S-158-2): it names the rule the facts were extracted under, as `SCHEMA` names their shape, and the reader still judges trust with its own rules on read (D-16, `readings.checked`). An extraction change `SCHEMA`'s fingerprint can't see raises `EXTRACTION`, which re-reads the other version's rows rather than deleting the file another version still uses
- Why: Which body counts as shipmill's own, and so whether its `item depends=` pair becomes a `waits_on` and a link, and which markers are kept, depend on the login the read used, and with none any agent-marked body counts. Unrecorded, a row a no-login reader wrote held an outsider's pasted pair that an App-login reader, the gate included, served for up to `cache_days`; `readings.checked` re-checks a text's own flag on read but not the relation fields. Keying the row by what extracted it keeps each reader's facts its own extraction's, at the cost of a re-read when readers of different logins share the cache (#3098)
- Applies to: `src/shipmill/item_cache.py`, `src/shipmill/state/triage.py`, `src/shipmill/scripts/pr_gate.py`, `src/shipmill/cli.py`, `items-v<N>.db`, `docs/specs/158-item-cache.md`
- Enforced by: tests/test_s158_item_cache.py (test_s158_31_*)

## D-211: items show answers from the item cache as it is by default, and --fresh is the one way past it

- Decided: 2026-12-19, in shipmill/shipmill#3116
- Rule: Refines D-196, D-207's live hold read and spec 161 sections 3 and 4, which stand otherwise. By default `shipmill items show` answers from the item cache as it is: it makes no list read and no separate hold read, and serves every kept row, the repo's kept listing (the open `shipmill-hold` issues, the open set the `wip` and `questions` clauses count, each pull request's head branch) and every kept answer of the triage rules' repo reads at whatever age it was kept (`model.AS_IS`), never re-reading one for its age. It reads GitHub only for what the cache doesn't have: a row it has none of, read alone, and N's repo's listing when none is kept, read once rather than guessing the open set, so the start predicate never reads "no holds" from missing data. The list read keeps its listing in the cache's `answers` table, in the transaction that writes its `listed_at`. The answer shows its data's age: its `cache` names the repo's `listed_at`, the `read_at` of each row it names and the oldest row of the open set it counted, in JSON and in text. `--fresh` is the one way past the cache: it runs N's repo's list read, reads N and its drill again, reads the hold live and serves no kept answer, as spec 161 section 4 read on every call before. A skill that acts on the answer (starting a build, checking a hold's state, a stored verdict before landing, a state after a write) passes `--fresh`. Keeping the cache fresh is the gate's tick's work, not `items show`'s
- Why: a warm `items show` took about 3 s, almost all of it the list read (two GraphQL pages, about 1.9 s) and the hold read (about 0.8 s), while SQLite and the derivation took under 0.05 s. The maintainer decided in chat on 2026-12-19: "У нас есть отдельный флаг, когда мы хотим обойти кэш. По умолчанию читаем из кэша, как есть." ("We have a separate flag for when we want to bypass the cache. By default we read from the cache, as it is.")
- Applies to: `src/shipmill/items_show.py`, `src/shipmill/item_cache.py`, `src/shipmill/cli.py`, `src/shipmill/model.py`, `src/shipmill/views.py`, `shipmill items show`, `docs/specs/161-status-from-cache.md`, `skills/`
- Enforced by: tests/test_s161_as_is.py (test_s161_32_* to test_s161_36_*)

## D-212: The worktree prune also reads a pull request's number from land-<N>-<8 hex>

- Decided: 2026-12-16, in shipmill/shipmill#2885
- Rule: Whoever creates a worktree removes it once its PR merges; once the creating session has exited, shipmill gate's prune owns it and removes only what the spec's checks prove landed. A branch also counts as landed by a pull request merged into the default branch whose head branch is the worktree's branch or its upstream, or whose number a local branch named review-<N>, review-<N>-<suffix>, push-<N>, land-<N>, or land-<N>-<8 hex> carries, the 8 hex characters being the first 8 of the creating session's id (spec 118): a commit landed when it is, or was before a force-push, that pull request's head, or when its patch id matches one of the pull request's commits (read from refs/pull/<N>/head), exactly or with CHANGELOG.md left out of both, compared commit by commit; a commit with a change the pull request never had keeps the worktree
- Why: github-pr-triage's review and land branches were named for the pull request alone, so a later session's review fetched into a branch another session's worktree had checked out and failed (#2875); the fix names them for the session too, review-<N>-<session8> (already read as review-<N>-<suffix>) and land-<N>-<session8>, which D-91's names did not cover, so a landed land worktree would never be pruned. Decided by the maintainer's answer on #2885 (option 1): supersede D-91 with the new name added and update spec 002 in the same pull request
- Applies to: src/shipmill/worktrees.py, src/shipmill/gate.py, skills/*/SKILL.md, skills/github-pr-triage/references/reviewer-brief.md, skills/github-pr-triage/references/landing.md, skills/github-issue-triage/references/implementer-brief.md, worktrees, docs/specs/002-*
- Enforced by: the worktrees tests (test_worktrees.py's pull_number cases)
- Supersedes: D-91

## D-213: items show answers with one typed graph of nodes and typed edges, each node's take computed by start.py, and prints only that graph

- Decided: 2026-12-19, in shipmill/shipmill#3120
- Rule: Amends D-205, D-207 and spec 161 sections 1, 2, 3, 5, 6 and 8, which stand otherwise; D-207's hold clause names one open `shipmill-hold` issue per hold, and its `conditions` go with the rest. `shipmill items show N` and `items show G-n` answer one `model.ItemGraph` (spec 162): `root`, `as_of`, `nodes` keyed by ref, `edges`, the root's `detail` and the `cache`. Each node carries its kind, title, labels (its cache row's, sorted), open, state, holder, `needs` and `take`, the gate's take of it (`answer` yes, no or unknown, unknown reading as no; `action` build, review, land or none; `when`; `because`, each clause, the item it is on, reason, what clears it and who). Edges are typed and directed, `{src, dst, type, clears, cycle}`: `waits_on`, `stack`, `spec`, `hold`, `revert` and `veto` block; `part_of` (a sub-issue, a project, a goal's plan) and `closes` (a pull request closing an issue, the pull request its own node) don't, and a dependency is never told as membership or the reverse. The graph walks from the root to a depth cap of 20, the drill's bound, and marks what it holds without expanding as truncated. `item_graph.edges_of` is the one place that knows where each edge comes from (the cache's `links` rows, the start record, the kept listing, the comments' marks); `start.take` is the one place that computes a take, for an issue through `start.holds`, for a pull request from its stored verdict with the land window applied (so `start.py` also says whether the gate takes a pull request, beyond D-186's build start, computing no verdict of its own), for a goal from `model.goal_state`; a node's `needs` and an edge's `clears` are read off its take's `because`, so they can't disagree. `items show` prints that graph alone, in two generic formats: `present.json_of` as JSON and `present.graph_text` as text, the trees of the graph's edges from the root and its `cache`. Every field of spec 161's answer has a place in the graph (spec 162's table), and `conditions`, `chain`, the chain's `root`, `clears`, `blocks`, `children`, `start`, `due`, the goal's `plans` and `projects`, `model.ItemAnswer`, `model.GoalAnswer`, `model.KeptOpen`, `model.ItemLine`, `model.StartAnswer`, `views.ITEM`, `views.LINE`, `views.GOAL`, `views.View` with `src/shipmill/views.py`, `present.text_of`, the old text and `-v` go with no compatibility period, every reader switched to the graph in the same change. A goal's projects are its plans' members labelled `project`, picked by the reader; a goal's members walk passes a closed plan to its open projects. Refines D-201 for this answer alone: the text renderer knows the graph's shape, and `present.json_of` stays generic. The views of the graph (`--view`) are spec 163's
- Why: on 2026-12-19 `items show` answered the same relations through overlapping fields that disagreed: #3114's `start.holds` named its blocker #3113 while its `needs` was null, #3113's `blocks` listed its parent #2889 beside the issue that waits on it, a pull request had no answer to whether the gate takes it, and a goal's plans and projects had an assembly of their own. One graph with typed edges and one computed take answers each question by a walk and leaves no second computation to disagree with. The maintainer decided it in chat on 2026-12-19 and chose no backward compatibility for v1; the same day he decided that `items show` prints only the graph and every old output goes, on the condition that the graph covers everything the old output answered, and that a node carries its labels so a goal's projects stay readable
- Applies to: `docs/specs/162-item-graph.md`, `docs/foundation.md`, `docs/specs/161-status-from-cache.md`, `src/shipmill/items_show.py`, `src/shipmill/item_graph.py`, `src/shipmill/model.py`, `src/shipmill/start.py`, `src/shipmill/present.py`, `src/shipmill/views.py`, `src/shipmill/cli.py`, `docs/gate-walk.md`, `docs/domain-inventory.md`, `shipmill items show`, the skills that read `items show`
- Enforced by: tests of spec 162 (test_s162_*)

## D-214: items show --view picks the part of the graph that answers one question, a pure function from graph to graph that the graph's formats print

- Decided: 2026-12-19, in shipmill/shipmill#3122
- Rule: The questions an item is asked (will the gate take it, what waits on it, what it waits on, what belongs to it) are views of spec 162's graph (D-213): each view, `tree`, `take`, `waits`, `waited-by` and `members` (`views.GraphView`), is a pure function of `src/shipmill/present.py`, `present.view_<name>`, from the `model.ItemGraph` to a `model.ItemGraph` of the same shape (the same root, `as_of`, `detail` and `cache`, a subset of its nodes and edges), named by `items show --view`, with `tree`, the whole graph, the default; a view prints nothing and knows no format. Spec 162's formats, `present.json_of` and `present.graph_text`, print a view's graph as they print the whole graph and know no view, so `--view` composes with `--json` and `--text`. Refines D-201 for this answer alone: the views know the graph's shape, and `views.GraphView` declares which views exist
- Why: spec 162's graph answers each question by a walk, but the whole graph of a busy item answers all four at once. The maintainer decided in chat on 2026-12-19 that a view is a pure function from graph to graph with the output format independent of it (the layer that prints a presentation is just a simple function) and kept the name `--view`
- Applies to: `docs/specs/163-item-views.md`, `src/shipmill/present.py`, `src/shipmill/views.py`, `src/shipmill/cli.py`, `shipmill items show`
- Enforced by: tests of spec 163 (test_s163_*)

## D-215: A pull request's CI runs the tests its change can reach; main and every release run the full suite

- Decided: 2026-12-19, in shipmill/shipmill#3140
- Rule: shipmill's own CI on a pull request runs the tests spec 164's test map says its diff can reach, plus the tests that always run (a test that spawns Python or `git` in the checkout, one the map has no data for, one that failed in the map's run), and the full suite when the diff touches the test harness, the dependencies or the CI workflow, or when no usable map is restored. Every push to main, every release's call of CI and every run started by hand run the full suite. The lint, type and repository checks always run whole. A pull request's green proves the kept tests on its merge commit; a failure the selection left out surfaces on main's full run, where D-75 holds landing until a repairing or reverting pull request lands, and the run names each failed test the selection would have left out as a selection miss
- Why: CI ran about 20,500 tests on every pull request (about 3 minutes, G-24), most of them on code the change never reached; per-test coverage found no duplicates to delete, so running fewer tests per pull request is the lever, and main's full run keeps the whole suite as the backstop. The maintainer asked for it in chat on 2026-12-19
- Applies to: .github/workflows/ci.yml, .github/workflows/test-map.yml, tests/conftest.py, tests/shards.py, tests/selection.py, tests/testmap.py, docs/specs/164-test-selection.md, merge checks
- Enforced by: the tests of spec 164

## D-216: items show's answer names no cache age

- Decided: 2026-12-20, in shipmill/shipmill#3177
- Rule: Amends D-211, D-213 and D-214, which stand otherwise. `shipmill items show N` and `items show G-n` answer a `model.ItemGraph` of `root`, `as_of`, `nodes`, `edges` and `detail`, with no `cache`: neither the JSON nor the text names the repo's `listed_at`, a row's `read_at`, the oldest row of the open set it counted, whether it was read with `--fresh`, or a cache age of any kind, and `model.CacheAge` and `model.RowAge` go. Every other rule of D-211 stands: by default the answer comes from the item cache as it is, `--fresh` is the one way past it, and a skill that acts on the answer passes `--fresh`. A cache that opened read-only is said on stderr, `shipmill: items show: cache: read-only: <why>`, and the answer is printed as usual. A view's graph keeps the input's `root`, `as_of` and `detail`. On a text line a closed node's state and holder read `closed`, and a pull request's null state is left out; the text of the `members` view prints `members: none` when the root has no member, the command naming the tree its view asks for (`present.graph_text`'s `asked`), so a format still picks no view
- Why: the 0.355.0 re-profile of `items show` (#3177) found the text printing the whole cache age as one JSON line (7.3 KB on #2683) and a view keeping every row of the whole graph. The maintainer decided in chat on 2026-12-20 to drop the field rather than narrow it: "an age can't tell 'unchanged' from 'unchecked', and writes re-read live anyway"
- Applies to: `src/shipmill/model.py`, `src/shipmill/item_graph.py`, `src/shipmill/items_show.py`, `src/shipmill/present.py`, `src/shipmill/cli.py`, `docs/specs/161-status-from-cache.md`, `docs/specs/162-item-graph.md`, `docs/specs/163-item-views.md`, `shipmill items show`
- Enforced by: tests/test_s161_as_is.py (test_s161_36_*), tests/test_s162_output.py and tests/test_s163_views.py (test_3177_*)

## D-217: No workflow reads items show --fresh: shipmill's own writes update the item cache, a write that depends on holds reads them live, and --fresh is a debugging read

- Decided: 2026-12-20, in shipmill/shipmill#3187
- Rule: Supersedes D-192's clause that a session needing an item's state after a move reads it itself, which the skills read as `items show --fresh` since D-205 and D-211, D-211's clause that a skill acting on the answer passes `--fresh`, and D-216's sentence restating that clause; each stands otherwise, and a move still reads nothing after its writes. Amends spec 158 section 2 and spec 161 sections 3 and 4. (1) Write-through: every operation the CLI registers (`cli.OPERATIONS`), every `GitHub` write that files or closes an issue (`operate`'s holds, `propose`, `upgrades`, `permission_notice`) and each `shipmill gh` route spec 158 section 11 names name what they wrote as typed changes (`model.Change`: a comment added or edited, labels added or removed, an item closed, reopened or created, a link added or removed), built from the write's own request and GitHub's answer to it (the operations' and `GitHub`'s writes move from `gh issue|pr ...` to `gh api` through the same vetted path, so they read GitHub's JSON answer with no second request; a `shipmill gh` route keeps only what its arguments and `gh`'s output give), and `operations.settle` applies them to the cache in one transaction (`model.ItemSource.apply`), on a cache the adapter opens with the checkout's App bot login: each row of that login and extraction version that every change of its item applies to is updated in place, its `read_at` and `updated_at` kept, with a tombstone so a slow reader's older read can't write over it; the repo's kept listing is updated the same way, or dropped when a change lacks a fact it needs, and a list read that began before the write keeps no listing over it; any other touched row is dropped as before, so the next `items show N` reads it alone. No write-through makes a read. (2) A write that depends on holds reads them live: `shipmill claim N --build` checks N's start (`start.take`) from a live read of N's repo's listing and N's drill, and takes no claim unless the take is yes with the action build; `shipmill progress N --holds` writes the status comment's still-open list itself from a live read of N's blocking edges and direct members. (3) No skill or reference tells an agent to run `items show --fresh`: an agent reads `items show N` as it is. `--fresh` is a debugging read that reads everything its answer uses live, kept answers and the open set the start predicate counts included, and rewrites the rows it reads. (4) Each real gate tick keeps its own list read as the repo's kept listing (`item_cache.Cache.keep`), deleting the rows it shows stale and writing `listed_at`, with no GitHub call beyond its own read, so while a gate runs the default `items show` answers as of the last tick; `keep` keeps only a listing read with the cache's own login and begun after the repo's newest tombstone; this amends spec 158 section 4 and S-158-8, where the tick wrote no listing and no row
- Why: the maintainer decided on 2026-12-20, on #3181, that nobody's workflow should need `--fresh`: an answer goes stale while the agent thinks anyway, a cache age can't tell "unchanged" from "unchecked" (so #3177 removes `items show`'s `cache` field), and protection against stale state belongs at the write, where `claim`, `pr_gate.py` at the merge and `decision` already read live. The cache can't know a write unless the writer tells it, so the writer does, from what it already holds, rather than dropping the row and paying a read at the next `items show`. #3175 and its PR #3181 (a faster `--fresh` through one-hour kept answers) were closed on this answer: a debugging read has no need to be fast
- Applies to: `src/shipmill/operations.py`, `src/shipmill/item_cache.py`, `src/shipmill/model.py`, `src/shipmill/github.py`, `src/shipmill/cli.py`, `src/shipmill/progress.py`, `src/shipmill/items_show.py`, `src/shipmill/start.py`, `src/shipmill/gate.py`, `src/shipmill/app_gh.py`, `src/shipmill/link.py`, `src/shipmill/claims.py`, `src/shipmill/moves.py`, `src/shipmill/operate.py`, `shipmill claim`, `shipmill progress`, `shipmill items show`, `shipmill gh`, `shipmill gate`, `docs/specs/158-item-cache.md`, `docs/specs/161-status-from-cache.md`, `skills/`
- Enforced by: tests of S-158-32 to S-158-38 and S-161-37 to S-161-42, with the build issues of #3187

## D-218: A fork's pull request whose workflow run was approved lands before any other into its base

- Decided: 2026-12-20, in shipmill/shipmill#3166
- Rule: Refines D-119 and D-151, which stand otherwise. `pr_gate.py` reads, for a pull request that would otherwise be READY, the open pull requests into its base, and a fork's pull request holds that base while it is open, not a draft, not conflicting, waits on no person (no `needs-decision`, `role:maintainer` or `human` label on it, case-blind, and no `needs-decision` on an issue it closes), its head has at least one check and none failed, its head has at least one run of a `pull_request` workflow and none waits on approval (`action_required`; a check another app or a `pull_request_target` workflow writes is green without any approval, so the checks alone prove nothing), and its head holds the base's tip as D-119's behind check reads it, D-151 included. The lowest-numbered such fork lands first: every other pull request into that base that would otherwise read READY reads QUEUED, exit 10, `queued: fork #<n> lands first: its approved run at <sha7> holds every other landing and branch update (D-218)`, code `FORK_FIRST`, before the behind check, so it carries no `behind:` line and no session updates its branch; the fork itself is judged as before. With a fork's pull request open into the base, the open pull requests are an input no verdict key names (spec 159); with none, READY verdicts are kept as before
- Why: GitHub holds a fork's workflow run for a maintainer's approval (`first_time_contributors`) on each update of its branch, which no agent may give, and D-119 lands only a head that holds the base's tip, so each landing between a fork's update and its approved run's landing sent it behind again: #2971 went round that loop four times between 2026-12-15 and 2026-12-20. `@romamo` chose the issue's third way out on #3166 (decision note of 2026-12-20): once a fork's run is approved, that pull request lands first and every other landing and branch update waits until it lands. The hold starts at the approval, as he chose, so a landing between a fork's branch update and its approval still sends it behind; a fork waiting on its approval or its question holds nothing, so no fork's pull request can stop the repo by itself
- Applies to: skills/github-pr-triage/scripts/pr_gate.py, src/shipmill/scripts/pr_gate.py, src/shipmill/operations.py, skills/github-pr-triage/references/landing.md
- Enforced by: tests/test_pr_gate.py test_3166_*, tests/test_pr_gate_json.py's FORK_FIRST scenario, tests/test_s159_verdict_store.py test_3166_*
- Superseded by: D-219

## D-219: A fork's approved pull request holds its base only when its own judgment lets it land, and that hold never joins the land window's queue

- Decided: 2026-12-20, in shipmill/shipmill#3258
- Rule: Refines D-218, which stands otherwise. A fork's pull request holds its base (D-218's fork-first step) only when, beyond D-218's conditions, its own judgment by `pr_gate.py`, on its one read of it per pass and without the fork-first step, reads READY, or PENDING only on checks still running; in that judgment the READY-only steps (its review record, the behind check with D-151, the revert hold, an open incident) run on a fork PENDING only on running checks too. A fork read REFUSED, BLOCKED (a veto, unread text, conflicting, behind), NEEDS_DECISION (an ask with no label yet), MAINTAINER_ONLY, or UNREVIEWED holds nothing. The fork's head's `pull_request` workflow runs are read on every page. `shipmill gh pr merge` reads the refusal codes of the gate's `--json` entry: a QUEUED whose refusals hold `FORK_FIRST` is refused with code `FORK_FIRST` and labelled nothing, so the `[land.window]` `queued_label` and the watch's LAND_DUE never take it; only a land-window QUEUED is labelled as before (S-056-8)
- Why: D-218 merged (#3253) reading only a fork's state, labels, checks, runs and behind, so a fork the gate refuses or holds for something no label shows (a Dependabot alert written as #N in its title, a veto, unread text, a never zone, a protected-path ask with no label yet, a missing review record) held every other landing into its base until a person fixed or closed it, which broke D-218's own reason that no fork's pull request can stop the repo by itself. And the merge read any exit 10 as the land window's QUEUED, so a FORK_FIRST hold took the window's queued_label and the watch handed it as LAND_DUE again and again (#3258)
- Applies to: src/shipmill/scripts/pr_gate.py, src/shipmill/merge_gate.py, skills/github-pr-triage/SKILL.md, skills/github-pr-triage/references/landing.md
- Enforced by: tests/test_pr_gate.py test_3166_*, tests/test_merge_land_queue.py test_3166_a_fork_first_hold_is_refused_without_the_land_windows_label, tests/test_pr_gate_json.py FORK_FIRST scenario
- Supersedes: D-218

## D-220: v2's core holds section 2's layer rules by an import test; policy reads strictly with no deprecation path; every gh call v2 makes runs through forge.call

- Decided: 2026-12-20, in shipmill/shipmill#3254
- Rule: Spec 166 builds phase 4.0 of `docs/v2-architecture.md`. (1) `tests/test_v2_imports.py` holds section 2's import rule over `domain/`, `ops/`, `policy/`, `forge/`, `store/`, `present/` and `views.py`; a v2 module imports an old flat module only through an entry of its `ALLOWED`, which fails on an unused entry, `re` only in `RE_ALLOWED`'s modules and `tomllib` only in `policy/` and `TOML_ALLOWED`'s. (2) Supersedes D-63 for `policy/`: `policy.load` reads `.github/shipmill.toml` strictly into one `Settings`, and a key it doesn't declare, an old one included, is an error; the old readers keep D-63's path for the commands that haven't moved, and it goes with the old tree. (3) Rewords D-64: a coded refusal that turns off only its feature is kept for a bad value of a key `policy.load` knows (`[agents.sandbox]`), not for an old key. (4) Rewords D-188 and D-124: every gh call v2 makes runs through `forge.call`, which owns the budget, the per-bucket pause and the call ledger; `gh_call.run` is its shim. (5) Rewords D-62: the `agent` kind is in `domain`'s `MARKS`, added by `forge`'s write path. Rewords D-197: the registry `MARKS` and its codec (`parse`, `render`) are one `domain` module, `domain.codec`, which `marker_text.py` re-exports; S-160-5 and S-160-9 name it. (6) Rewords D-192 and D-193: an operation returns `ops.Done` with what it wrote and reads nothing after, and an item's facts are read through `domain.ItemSource`, which `store` implements. (7) Rewords D-213 and D-214: the graph's text trees are the graph view's declared text exception (`views.GRAPH`), and the graph filters are `ItemGraphFilter`, pure functions from graph to graph in `domain`, not a renderer's
- Why: section 3 of `docs/v2-architecture.md` retires or rewords these decisions for v2, and requires each phase's spec to add the decision that supersedes them, naming them; the ledger stays append-only
- Applies to: `src/shipmill/domain/`, `src/shipmill/ops/`, `src/shipmill/policy/`, `src/shipmill/forge/`, `src/shipmill/store/`, `src/shipmill/present/`, `src/shipmill/views.py`, `src/shipmill/cli.py`, `tests/test_v2_imports.py`, `docs/specs/166-v2-core.md`
- Enforced by: `tests/test_v2_imports.py` and the tests of S-166-1 to S-166-34, with spec 166's build issues

## D-221: An accepted scope answer lifts a files: line for a file the answered head touched once the judged head's independent review passes, and the head waits for that review instead of asking

- Decided: 2026-12-21, in shipmill/shipmill#3292
- Rule: When an accepting answer to a question in the zone scope doesn't cover the judged head, pr_gate.py also lifts each spec 085 files: line whose file the pull request's own change touched at the head the question names, when the --bot-login's newest review record covering the judged head is a merge record that passes D-132's check (its writer named, the commits read whole, each naming its session, none the writer); a trusted person's approval doesn't count for it. A file the answered head didn't touch, every ask of decide classify, and every spec ask stay as before; when everything has lifted and at least one line by this rule, the head reads answered with answer carried over from <sha7>: no file beyond the answered ones, and the review of <sha7> passed. Before that review, when those files: lines are all that is left and no refusing record covers the judged head, they lift too and the head reads UNREVIEWED, not NEEDS_DECISION, so the question isn't asked before the review that would carry the answer; a refusing record, or anything else left, reads NEEDS_DECISION with every files: line as before. This refines D-136, whose "at any other head D-131's per-file reading of files: lines stays" gives way for these files only, and D-140, whose "when every ask, spec ask, and files: line has lifted by this or by D-136's per-file reading" also counts a line lifted by this rule, and amends S-085-9 and S-085-14
- Why: #2828 was asked the same scope question seven times in three days, each answered Accept, each new head a review fix or a merge of main whose conflicts were resolved in files the accepted head already changed (#3292). The scope is the set of files the answer accepted; the independent review is the check on the fix. The fixing session asked right after its push, before any review, since NEEDS_DECISION ranks above UNREVIEWED: the maintainer chose that the head wait for its review instead (#3294)
- Applies to: src/shipmill/scripts/pr_gate.py, docs/specs/085-allowed-files.md, docs/specs/122-fewer-repeat-questions.md, docs/specs/167-reviewed-fix-keeps-scope.md
- Enforced by: tests/test_reviewed_fix_carry.py (S-167-1 to S-167-4)

## D-222: A session leaves a handed build for a spec's ordering rule only by waiting on the build in progress, and an issue's hand ends when its waits close

- Decided: 2026-12-22, in shipmill/shipmill#3298
- Rule: A session handed several build issues that an ordering rule of a merged spec, which the start predicate doesn't read (spec 166 section 12 today), keeps from running at once builds the first and, for each one it leaves unstarted, runs shipmill wait <left> --on <the build issue in progress>, never naming its pull request; prose alone holds nothing. The walk ends an ISSUES subject's hand within retry_hours when every item it depends on (S-160-23) closed after the hand's at, as spec 137 ends a pull request's, so the left issue is handed on the first walk after the wait clears. This refines D-186 (skill prose decides no start: the recorded wait is the predicate's blocker clause) and S-061-3 for that case alone
- Why: On 2026-12-21 a session left #3270 and #3271 for spec 166 section 12 and wrote nothing, so the gate read them idle for about a day after the build they waited on merged in 34 minutes (#3298)
- Applies to: skills/github-issue-triage/references/spec-gate.md, skills/github-issue-triage/SKILL.md, skills/github-issue-resolve/SKILL.md, src/shipmill/walk.py
- Enforced by: tests of spec 168 (test_s168_*)

## D-223: An author is trusted by write access on the repo where the association reads NONE or CONTRIBUTOR, read alike by every token

- Decided: 2026-12-22, in shipmill/shipmill#3299
- Rule: Refines D-16, which stands otherwise. An author is trusted when GitHub's authorAssociation reads OWNER, MEMBER or COLLABORATOR, or, only where it reads NONE or CONTRIBUTOR, when the repo reports the author's permission (GET /repos/{owner}/{repo}/collaborators/{login}/permission) as write, maintain or admin. One rule decides it, domain.author.trusted, which every reader that checked the association against OWNER, MEMBER and COLLABORATOR now calls. A run reading one repo (the triage, watch, intake and pr_gate reads, items show, metrics and retro gather) enters the repo's permission read once (forge.permission), so each author is read at most once per run; a bot, a deleted account (ghost) and a login that is none are never asked, and the App and the --bot-login keep their own rule (D-30, D-62). The read fails closed: an error, a 403 or 404, an answer that isn't JSON, or a value GitHub doesn't document is untrusted. A reader with no run (a test, a read from the cache alone) reads the association alone, as before, and the item cache records no permission (D-210). pr_gate.py's judgment that consults the read records no verdict (S-159-3). doctor's trust row names the host's gh login and the workaround (a direct collaborator entry on the repo, or public organization membership) when the gate's token can't read that permission
- Why: GitHub computes authorAssociation for the token that asks: an organization member whose membership is private reads MEMBER to an owner's token and NONE to the App's installation token, so the gate took a person D-16 means to trust for an outsider, never read their comments and issues, and items show with a person's token disagreed with the gate (#3299). The maintainer chose trust by write access, option 1 of the question on #3299: write access is what such a member's role on the repo already gives, so the rule widens nobody D-16 meant to exclude
- Applies to: src/shipmill/domain/author.py, src/shipmill/forge/permission.py, src/shipmill/forge/item_facts.py, src/shipmill/domain/state.py, src/shipmill/readings.py, src/shipmill/item_rules.py, src/shipmill/item_graph.py, src/shipmill/plan_rule.py, src/shipmill/items_show.py, src/shipmill/classify.py, src/shipmill/veto.py, src/shipmill/review_history.py, src/shipmill/area_record.py, src/shipmill/milestones.py, src/shipmill/credit.py, src/shipmill/state/triage.py, src/shipmill/state/watch.py, src/shipmill/state/intake.py, src/shipmill/scripts/pr_gate.py, src/shipmill/scripts/plans.py, src/shipmill/scripts/chains.py, src/shipmill/scripts/metrics.py, src/shipmill/scripts/retro.py, src/shipmill/doctor.py, src/shipmill/cli.py
- Enforced by: tests/test_3299_trust_by_write_access.py

## D-224: v2's output model is a package with one view module per command, a view declares its exits and text forms, and the entry point routes a moved command before it imports the old CLI

- Decided: 2026-12-23, in shipmill/shipmill#3341
- Rule: Spec 169 builds phase 4.1 of `docs/v2-architecture.md`. (1) Rewords D-201 and D-220 (1): v2's output declarations live in the package `src/shipmill/views/`, one module per command and `View` in its `base.py`, not in one file; `views/` may import the result types of `commands/`, and still no command and no renderer holds a list of fields. (2) A `View` declares, beside the fields its text shows, the exit code of each outcome (`exits`), a bare value or document (`bare`), a stream (`stream`), and a list's rows with their columns (`rows`), a text form beside D-220 (7)'s trees; `present` still knows no field. (3) A result's JSON has `ok` and `command` as fields of its own, and a refusal is a separate type with `ok` false. Rewords D-216 in this alone: the graph of `items show` carries the two beside `root`, `as_of`, `nodes`, `edges` and `detail`, and still no cache age. (4) A command module is found by its file name, returns its result and prints nothing; it imports `domain`, `ops`, `policy`, `forge`, `store` and another command's `read` and result types, never `views`, `present`, `cli` or `gate`. (5) Rewords spec 166 section 2: the console script is `shipmill.commands.entry:run`, which runs a moved command without importing `shipmill.cli` and hands any other to `cli.run`. (6) Restates D-149 for v2: a v2 read takes waits through `domain.ItemSource` and never reads the text-wait label, which stays with its old readers and writer until phases 4.2 and 4.3. (7) A closing keyword and a `## Plan` heading are each read by one `domain` module, on the import test's `re` list, and the direction file by one `policy` module. The closing-keyword module holds three readings, so D-79 stands unchanged: a commit message's keyword anywhere, for the gate; a commit message's keyword at the start of a line, for `state triage` and `script shipped`; and a title's keyword outside code. (8) A new JSON shape of a moved read is a Changed entry, not a Breaking one
- Why: one views.py would be edited by every slice of a phase meant to run in parallel, and importing it whole would load every command's types; the old CLI's import is most of a short command's start (341 ms against about 125 ms, measured in spec 169 section 8); a list printed as one labelled JSON line can't be read on a terminal; and today's copies of the three text readers give different answers for the same text
- Applies to: `src/shipmill/commands/`, `src/shipmill/views.py`, `src/shipmill/present/`, `src/shipmill/ops/result.py`, `src/shipmill/cli.py`, `pyproject.toml`, `skills/_shipmill_guard.py`, `tests/test_v2_imports.py`, `docs/specs/169-v2-reads.md`
- Enforced by: `tests/test_v2_imports.py` and the tests of S-169-1 to S-169-13, with spec 169's build issues

## D-225: A fork's approved pull request holds no base while an item it waits on is open

- Decided: 2026-12-23, in shipmill/shipmill#3385
- Rule: Refines D-218 and D-219, which stand otherwise. A fork's pull request that meets every condition of D-218 and D-219 still holds nothing while an item it depends on is open, a pull request or an issue, in this repo or another; the next fork that meets them holds the base instead. What it depends on is what the watch parks it as WAITS_ON for, read by the same reader (triage.pull_depends, S-160-23): the item of the newest waits-on pair that opens a comment of shipmill's own (with --bot-login the App's alone, else one with the agent marker), unless that pair is a turn, which holds nothing (an older pair never counts); and the items its body depends on, by the depends= of the reading bound to a person's body, or by the item depends= pair opening shipmill's own. A Depends on line, a comment's prose, and with --bot-login a pair anyone else pasted count for nothing. An item closed for any reason, or merged, no longer counts, and once none is open the fork holds its base again if it still meets D-218's and D-219's conditions. The items' states are read once a pass for each fork that would otherwise hold the base and names an item, and for no other. An item GitHub gives no state for counts as open, so the fork holds nothing; an answer with no data at all stops the gate with exit 2
- Why: The watch parks a waiting fork, so no session lands it, while pr_gate.py, until shipmill/shipmill#3395 lands, reads what it waits on from its labels alone and queues every other pull request into the base behind it. When the fork waits on one of those, neither can land (#3385). D-218 means that no fork's pull request can stop the repo by itself, and D-219 that a fork holds its base only when it can land itself; a waiting fork can't. An item with no readable state counts as open because the watch parks the fork on it too
- Applies to: src/shipmill/scripts/pr_gate.py, skills/github-pr-triage/references/landing.md
- Enforced by: tests/test_pr_gate.py test_3385_*, with shipmill/shipmill#3395, which builds the rule and lands after this entry

## D-226: v2's domain is a small base and five areas with a declared import table, a command's own pure logic lives in a helper package commands/_<owner>/, and a class name is declared once per area

- Decided: 2026-12-23, in shipmill/shipmill#3431
- Rule: Spec 170 builds it. (1) The top level of src/shipmill/domain/ holds __init__.py and the base alone (errors, grammar, reference, author, leaks); every other module is in one of five areas, subpackages one level deep: items, marks, gate, measures and release, each __init__.py a docstring alone. A base module imports the base alone; an area imports itself, the base and the areas its row of AREA_MAY_IMPORT in tests/test_v2_imports.py names (marks: none; items: marks; gate: items, release; measures: marks, items; release: none). A row grows only in a pull request that says why, and a row no import uses fails the test. (2) Rewords D-220 (5) in its name alone: the registry MARKS and its codec are one domain module, domain.marks.codec, which marker_text.py re-exports; S-160-5 and S-160-9 name it so. Every criterion of specs 166 and 169 that names a moved module (S-166-9, S-166-29, S-169-11, S-169-12, S-169-14, S-169-20, S-169-21, S-169-23, S-169-26, S-169-27) holds at that module's new path, its text unchanged (spec 170 section 1). (3) Adds to D-224 (4), which stands otherwise: a command's pure logic that no other command family sees lives in a helper package commands/_<owner>/, where the owner is a command's module name or the first words of several. commands.MOVED reads the top-level modules of src/shipmill/commands/ alone (S-169-2 read so), so a helper is never a command. A helper's module is imported only by the commands whose module name is the owner or starts with the owner and _, by its own package, and by the old tree; never by a view, another command or another helper. It imports domain, policy and its own package alone, keeps domain's bans (no process, socket, URL, HTTP or database module, no clock, no environment), and imports no command module, so S-169-8's rule of read and result types and its cycle check apply to command modules and not to helpers: the import test sends no import of or by a helper through beyond_results or the cycle edges. A result type a helper declares is re-exported by its command's module for the view. (4) Reads D-195's one layer or adapter, for commands, as one command or one family of commands that shares a helper package: a concept two families see is the model's, in domain. (5) tests/test_v2_names.py fails on a class name declared twice in one area of domain, the base counting as one, unless its REPEATED list names it; the list only shrinks
- Why: domain took every pure module because a command had nowhere else to put logic of its own (every file of commands/ is a command, and S-169-8 lets a command take only another's read and result types), so one flat package of 67 modules repeated 19 class names and held a chart, a count table and an eval case only one command reads. Areas with a checked import table keep a neighbour's import a stated need, and the rename is cheapest before the rest of phase 4.1 lifts its rules (#3431)
- Applies to: src/shipmill/domain/, src/shipmill/commands/, src/shipmill/views/states.py, src/shipmill/marker_text.py, tests/test_v2_imports.py, tests/test_v2_names.py, docs/v2-architecture.md, docs/specs/170-domain-areas.md
- Enforced by: tests/test_v2_imports.py and tests/test_v2_names.py, with spec 170's build issues

## D-227: v2's operations write through one writer, return what they print apart from what they wrote, and a spec built by several sessions names every file a build may edit by its full path

- Decided: 2026-12-24, in shipmill/shipmill#3482
- Rule: Spec 171 builds phase 4.2 of `docs/v2-architecture.md`. (1) Every write of an operation reaches GitHub through `forge.writer`, which chooses the identity (D-14, D-54, D-65), the budget's bucket (D-188), the agent marker and the leak check, and holds no rule about what a text says; the rules are the operation's. An operation returns an `ops.Effect`, its result beside its `Done`, and `store` follows the second. (2) Rewords D-224 (3) and S-169-6: a refusal's object keeps `next` (`you`, `maintainer` or `gate`) beside its four keys, for every command, and has `written` when a step failed after another write landed. (3) Rewords D-187 and D-189 in this alone: `shipmill gh` is routing, so the rules it still held about a plain comment, an edit, a label, a close and a merge are those operations', reached through `shipmill gh`; it refuses by naming the operation that owns a text or a malformed pair, whatever call writes it, as before, and prints what gh prints. (4) An answer's rules on its marker are D-228 to D-231. (5) Adds to D-224 (7): the closing-keyword module holds a fourth reading, a pull request's body before it is sent, for the credit of who decided: a keyword at the start of a line outside a fence and code, with all three reference forms. D-79 stands. (6) A spec whose build several sessions share names every file a build may edit by its full path in Behaviour, the importers of each module it deletes included, since that is what S-122-7 reads (D-139). (7) An unknown key of `.github/shipmill.toml` refuses an operation that reads a setting, and never the writer, which reads `[agents]` alone, so a pull request that fixes the config can be sent. (8) An operation reads its settings from origin/HEAD, never from the working tree, so a branch can't name its own maintainer; the merge gate goes on reading the merge base, and the writer reads the identity keys of [agents] in the working tree, so a plain comment needs no origin/HEAD
- Why: thirteen hubs in one file and rules read back from a write's text kept every write on the old CLI (#3432, #2727); a caller needs whose step a refusal is, which v2's refusal object had dropped; and in phase 4.1 a build stopped until the maintainer answered because its spec named a module by a short path the merge gate doesn't read
- Applies to: `src/shipmill/ops/`, `src/shipmill/forge/writer.py`, `src/shipmill/store/follow.py`, `src/shipmill/commands/`, `src/shipmill/commands/gh.py`, `src/shipmill/domain/items/closing.py`, `src/shipmill/ops/refusal.py`, `docs/specs/171-v2-operations.md`, `docs/v2-architecture.md`
- Enforced by: tests of spec 171 (test_s171_*) and `tests/test_v2_imports.py`, with spec 171's build issues

## D-228: A relayed answer is its relay marker alone, and one its marker refuses is asked again

- Decided: 2026-12-24, in shipmill/shipmill#3482
- Rule: Supersedes D-93, whose grammar read a relay line by line. A relayed answer is its `relay` marker (D-197): `by=` names who answered and counts only when it is a maintainer of the repo (D-89), `option=` the option taken, `own=yes` says the answer is the person's own words and takes no option, and `basis=` is recorded and changes no zone's outcome (a `never` zone stays the maintainer's own merge, S-055-11). The visible lines, a note among them, are for people and no reader reads them. A relay whose marker carries `refused=` counts as no answer, and as a maintainer's newest relay to its question it leaves the question open whatever an earlier one said: the question is asked again, and the session that asks says on the thread that the relay wasn't counted, never putting the `needs-decision` label back in silence
- Why: since spec 160 every reader takes a relay by its marker (D-198), so D-93 described a grammar nothing parses, and a session that read it wrote relays by hand that no reader counts (#3242)
- Applies to: `src/shipmill/domain/marks/question_family.py`, `src/shipmill/domain/items/item_rules.py`, `src/shipmill/scripts/pr_gate.py`, `src/shipmill/answer.py`, `skills/github-issue-triage/references/needs-decision.md`, needs-decision answers, Decision by
- Enforced by: tests of spec 160 (test_s160_24*) and of spec 171 (test_s171_15*)
- Supersedes: D-93

## D-229: The option an answer takes is its marker's option key, never matched from its words

- Decided: 2026-12-24, in shipmill/shipmill#3482
- Rule: Supersedes D-85, which matched an answer's number and text to the option as listed. A relay's `option=`, or the `option=` of the `read` marker an agent recorded for a person's direct reply (D-198), names the option; no reader matches a number, an option's text or both. The operation that writes the key refuses an option the question doesn't list. The merge gate and the retro's count read the same key
- Why: an agent reads a person's reply once and records what it concludes, so the matching D-85 fixed for one wording is done by no reader any more (D-198)
- Applies to: `src/shipmill/domain/marks/question_family.py`, `src/shipmill/domain/items/item_rules.py`, `src/shipmill/scripts/pr_gate.py`, `src/shipmill/answer.py`, `src/shipmill/readings.py`, `skills/github-issue-triage/references/needs-decision.md`, needs-decision answers
- Enforced by: tests of spec 160 (test_s160_24*) and of spec 171 (test_s171_15*)
- Supersedes: D-85

## D-230: A relayed veto counts as the maintainer's own, read from its marker

- Decided: 2026-12-24, in shipmill/shipmill#3482
- Rule: Supersedes D-103 in how the veto is read, and keeps what it decided. A relay by the App whose marker says `veto=yes` and names a maintainer in `by=`, posted after an item's `decided` marker, is that maintainer's veto: the item reads VETOED, and the merge gate holds every pull request on the vetoed decision until a veto-handled comment follows it. A relay naming nobody the repo trusts, or whose marker is malformed, is no veto. `shipmill decision veto` writes it. Rewords D-62 in this alone: where the App is set, a veto the App didn't write is its author's own whatever agent marker it quotes (S-160-6), so a quoted line never loses a maintainer's veto; without the App, D-62 stands
- Why: a veto given in chat stops a merge as one written on the item does (#1482), and D-103 named an answer line, `own: veto`, that nothing reads since spec 160 (#3242)
- Applies to: `src/shipmill/domain/marks/question_family.py`, `src/shipmill/domain/items/item_rules.py`, `src/shipmill/scripts/pr_gate.py`, `src/shipmill/decision_veto.py`, `src/shipmill/veto.py`, `skills/github-issue-triage/references/needs-decision.md`
- Enforced by: tests of spec 160 (test_s160_24*) and of spec 143 (test_s143_7*)
- Supersedes: D-103

## D-231: A relay names the question it answers in its marker, and a reader skips one naming another

- Decided: 2026-12-24, in shipmill/shipmill#3482
- Rule: Supersedes D-180 in where the name stands, and keeps what it decided. A relay's marker names the question comment it answers in `question=`, the id at the end of that comment's URL, and `shipmill decision answer` writes it. The merge gate, its issue-question hold, the retro's count and `items show` skip a relay naming another comment than the open question: it answers that question not and replaces no earlier answer. A relay without `question=`, written when the question's id couldn't be read, counts by its place, as an answer to the newest question before it. The hidden `shipmill:answers` line D-180 described is written and read by nothing
- Why: a relay about something else once read as the newest answer, so the gate asked an answered question again (#2625); the marker's key holds that rule since spec 160, and the separate line is gone (#3242)
- Applies to: `src/shipmill/domain/marks/question_family.py`, `src/shipmill/domain/items/item_rules.py`, `src/shipmill/scripts/pr_gate.py`, `src/shipmill/answer.py`, `skills/github-issue-triage/references/needs-decision.md`, needs-decision answers
- Enforced by: tests/test_relay_names_question.py
- Supersedes: D-180

## D-232: land is read from [autonomy] alone, and the prompt's words set no level

- Decided: 2026-12-25, in shipmill/shipmill#3490
- Rule: Ends the one deprecated reading D-63 keeps, by the decision D-63 asks for; D-63 stands otherwise. No reader takes a level from [agents] prompt. A config that sets none of triage, fix and land in [autonomy] has their defaults, land at propose (D-51), whatever its prompt says, in every reader of the config, v2's policy.load and the old tree's alike (S-166-17). No level has the source prompt, and status says "(from the prompt)" of none. Spec 040's S-040-6, S-040-7 and S-040-10 are reworded to say so. While such a config's prompt holds "merge when green" or "land" as a word, doctor warns that the words set no level and names the line to add; shipmill deprecations lists the config, and the agent-autonomy upgrade writes the defaults, land at propose, never act. A prompt's words may still lower what a session does, never raise it (spec 040)
- Why: The two readers answered differently for one config: policy.load gave land = "propose", and the reader the gate uses gave "act", from words nothing checks, so "do not land anything" gave act too. The gate could merge with more permission than the config gives. D-63 lets a reading end once no connected repo relies on it: shipmill deprecations agents-prompt-land read the 28 connected repos' configs on their default branches on 2026-12-25, and none does. A repo outside that list that relied on the words stops merging by itself and proposes, the safe side, and doctor says why
- Applies to: src/shipmill/policy/autonomy.py, src/shipmill/policy/legacy.py, src/shipmill/refused.py, src/shipmill/config.py, src/shipmill/classify.py, src/shipmill/deprecations.py, src/shipmill/upgrades.py, src/shipmill/commands/status.py, docs/release-lanes.md, docs/specs/040-agent-autonomy.md, [autonomy] land, [agents] prompt
- Enforced by: tests/test_autonomy_prompt.py test_s040_6_*, with #3490's code, which lands after this entry

## D-233: An answer holds beside a conflict, whatever the ask says of the work, and through what follows a spec's approval

- Decided: 2026-12-25, in shipmill/shipmill#3516
- Rule: Refines D-81 and D-140, which stand otherwise. The merge gate reads the maintainer's answer for every open pull request with an ask, whatever else holds it, so an ask answered at the judged head is not printed beside a conflict or a refusal; the verdict and the exit code are what the other hold gives. A scope or accepted-spec ask for a spec whose status becomes approved lifts by D-140 whether or not it goes on to say that the spec's work is, or is not, accepted; an ask joined to another reason in one zone doesn't. `specs.py same-approval` leaves out what sits under the template's Issues and Verification headings, which is filled in after the approval; a heading added, renamed or moved, and a criterion's line added or changed, still ask wherever they stand, under those two headings too, a code block there included. It reads a `D-n` the pull request claimed at the answered head as the one main landed since under another number, only when the title and every field of the two entries are equal; one that differs in any of them is a change, and asks
- Why: decided by the coordinating session under the maintainer's delegation. An answer that can't clear the ask it was given to leaves no way out, since `decision ask` refuses to ask it again (#3152); a spec stacked on another was asked again when its base landed, though not a word the maintainer approved had changed (#2967, #3143). The gate already let Issues and Verification change on an approved spec without an ask (#1311)
- Applies to: `src/shipmill/ops/gate_answer.py`, `src/shipmill/ops/spec_approval.py`, `src/shipmill/store/same_change.py`, `src/shipmill/domain/gate/same_spec.py`, `src/shipmill/domain/gate/renumbering.py`, `src/shipmill/scripts/pr_gate.py`, `src/shipmill/scripts/specs.py`, skills/github-issue-triage/references/spec-gate.md, spec approval
- Enforced by: tests/test_s171_gate_answers.py

## D-234: One unknown config key stops neither the merge gate nor the merge, and a typo in a protective setting stops both

- Decided: 2026-12-25, in shipmill/shipmill#3550
- Rule: Refines D-63 and D-64, which stand otherwise. The commands the merge gate runs (decide classify, window, and roles without --config) and shipmill gh pr merge read the config of the default branch through policy.judged: a key no parser declares, a removed one included, is dropped and named, in the command's refused list or on the merge's stderr, where a key the old reader still takes, such as [agents] credit, is not named. These typos stop them with exit 2, since dropping them would lose a protection unseen: a key of [decisions] that is no zone; an unknown key of [land.window]; an undeclared top-level table whose name is a near miss of decisions; and a mistyped name of the land window's table, which is any other key of [land], or an undeclared top-level table that holds a window table. A name is a near miss of another when at most two one-letter edits (a letter added, dropped or replaced), whatever the case, turn one into the other. The refusal names the key, and the name within two edits it was probably meant to be. A malformed value of a setting they read still stops them. Every other command reads policy.load, which refuses any key it does not know; the writer still refuses an unknown key of [agents] in the working tree (spec 171, choice 4)
- Why: Decided by the maintainer in chat on 2026-12-25, save the mistyped name of the land window's table, decided by the coordinating session under the maintainer's delegation of the same day: it loses the owner's closed hours as a mistyped spacing_minutes loses the spacing, and the merge refused it before. One leftover key held every pull request of a repo with a land window, the one that removes the key included. But a mistyped spacing_minutes dropped in silence turns the spacing off, and [decision] dropped in silence loses every level it sets, so the defaults judge. Two edits catch decision, Decisions, desicions and decission; the nearest key the config declares is six edits away. The rule was run over the 30 connected configs that could be read on their default branches on 2026-12-25: none has an undeclared table, and none is stopped
- Applies to: src/shipmill/policy/settings.py, src/shipmill/policy/table.py, src/shipmill/policy/land_window.py, src/shipmill/store/checkout.py, src/shipmill/commands/window.py, src/shipmill/commands/roles.py, src/shipmill/commands/decide_classify.py, src/shipmill/cli.py, docs/specs/171-v2-operations.md, [decisions], [land.window], unknown config keys
- Enforced by: tests/test_3550_tolerant_config.py

## D-235: The evals of the agents' instructions are removed

- Decided: 2026-12-25, in shipmill/shipmill#3488
- Rule: This is the separate decision D-74 left the evals to. The evals of the agents' instructions are removed whole: evals/ (its cases, fixtures and stand-ins for gh and shipmill), the commands shipmill evals check, compare and explain with their code and tests, .github/workflows/evals.yml, CI's evals check step, and the skills' and docs' lines naming them. No alias and no replacement: shipmill evals is an unknown command. What D-74 settled stands without them: a skill's prose changes behaviour only with some probability, so a rule that must hold goes into code (a script with its test, a hook, the gate or a server rule), and no gate depends on a run of a model over the agents' instructions; D-37's gate stays retired. The tests' strict reader of the workflows' YAML, which the evals' code held, stays as a test helper. Git's history keeps the suite
- Why: Nothing has run the suite since D-74 (2026-11-08), which allowed no new case and no fix to the harness, so it only aged: the cases replay commits and skills long changed, while each change to a command they record, and each phase of v2, still had to carry them. They were about 5,300 lines of code and tests and 17,768 of cases and settings that no one read, and each lift to v2 paid for them again. A later need to measure the instructions is a spec of its own
- Applies to: docs/specs/025-agent-evals.md, docs/specs/169-v2-reads.md, docs/specs/170-domain-areas.md, .github/workflows/ci.yml, skills/**, docs/postmortems/TEMPLATE.md
- Enforced by: review, and tests/test_rule_in_code.py
- Supersedes: D-74

## D-236: Work the App finds itself waits for the maintainer's +1, by [agents] self_found_held_since

- Decided: 2026-12-25, in shipmill/shipmill#3325
- Rule: In a repository with `[agents] self_found_held_since`, an issue the App filed in a gate session on or after that date, outside accepted work, is held until a `+1` on its body by a login the maintainer role resolves; `shipmill gh issue create` writes its `filed origin=` pair, and a `held-stale` one is closed by the pool review at notify (spec 165). The triage read notes it `self-found, held until the maintainer accepts it` and the start predicate holds it with the clause `found`; no link to any issue holds it. shipmill's own repository sets the key to 2026-12-12 and no longer sends self-found work under a held project
- Why: The held project #2683 rested on a prompt sentence a session could forget, hit GitHub's 100 sub-issue limit so one meaning took two link kinds, and nothing reviewed what landed in it (#3244). A setting the deterministic readers read holds the work without a sentence or a link, and the pool review drains what goes stale
- Applies to: `src/shipmill/policy/agents.py`, `src/shipmill/app_gh.py`, `src/shipmill/state/triage.py`, `src/shipmill/domain/items/item_rules.py`, `src/shipmill/start.py`, `src/shipmill/pool.py`, `src/shipmill/domain/items/pool_held.py`, `.github/shipmill.toml`, `docs/install.md`, `docs/state-model.md`, `skills/github-issue-triage/SKILL.md`, [agents] self_found_held_since
- Enforced by: tests of spec 165 (test_s165_*)

## D-237: git and the host are one v2 adapter, host, beside forge and store

- Decided: 2026-12-25, in shipmill/shipmill#3433
- Rule: v2 gets one more adapter package, src/shipmill/host/, for git on the checkout and for the machine: processes, worktrees, launchd, the sandbox, the free disk and Claude's credential. store holds the files shipmill writes for itself, SQLite or not, and forge holds GitHub. An adapter holds no rule: what these modules decide goes to domain. domain/gate/host.py declares its protocols, Checkout, Worktrees, Sessions and Machine, each with only the calls a slice needs, and they join the interfaces section 5 of docs/v2-architecture.md allows. host imports domain, policy and itself; store and host never import each other; forge may import host; commands may import it; ops and reconcile reach it through the protocols alone. host/git.py imports no other module of host. An effect on the machine (a session started or stopped, a worktree removed, a branch moved) is made by an operation. Outside host, no v2 module starts a process, save forge's calls of gh and a list in tests/test_v2_imports.py that only shrinks
- Why: the page named no home for git and the host, so 13 modules of store and 2 of forge took git and its tools by convenience, and v2 reaches the old gitrepo.py through ALLOWED. The gate's tick is mostly this code. Two adapters would split steps that need both, such as judging a worktree by git and the live sessions, and double the import rules for no gain. Wider definitions of forge and store would cost no move, but leave no rule a test can hold
- Applies to: docs/v2-architecture.md, src/shipmill/host/, src/shipmill/domain/gate/host.py, src/shipmill/store/, src/shipmill/forge/, src/shipmill/gitrepo.py, src/shipmill/worktrees.py, src/shipmill/launchd.py, src/shipmill/sandbox.py, src/shipmill/host_pause.py, tests/test_v2_imports.py
- Enforced by: tests/test_v2_imports.py, with the first build slice of phase 4.3

## D-238: A tick paused on the GitHub bucket still renews its running session's claims

- Decided: 2026-12-25, in shipmill/shipmill#3666
- Rule: Refines S-114-9, S-114-4 and S-102-9, which stand otherwise, from the switch to v2's tick (spec 173, #3634) on: a tick whose bucket has a holding github_limit pause, is at or below its tick reserve, or reads GitHub's outage still renews the running session's live claims as S-102-9 says, its claim read and write taken at the write's reserve (0), and makes no pre-check read, no hold read and no walk; a renewal GitHub refuses leaves the claim to lapse as before
- Why: A claim that lapses while its session still works lets a second holder take the item, which costs more than one read and one write per live claim; the reserve exists to keep such writes possible, and under a holding pause a refused renewal is no worse than today
- Applies to: src/shipmill/commands/gate.py, src/shipmill/reconcile/*, src/shipmill/ops/claim.py, the gate's tick order, claims
- Enforced by: review

## D-239: Under land = propose, a shipmill-ready pull request the merge gate reads UNREVIEWED is a session's to review, not the maintainer's to merge

- Decided: 2026-12-26, in shipmill/shipmill#2857
- Rule: Under [autonomy] land = "propose", an open pull request labelled shipmill-ready is listed in PRS_PARKED as TO_MERGE only when the merge gate's own review step (ops/gate_review.owed) owes it no review at its head; one the gate would read UNREVIEWED is placed as an unlabelled one would be, in the land queue or PRS_OPEN, so a session reviews it and records the review; status lists to merge only what the watch places in TO_MERGE. This refines S-061-11 and S-040-11, which placed such a pull request by its label alone, and their text is read with this entry
- Why: The label alone told the maintainer to merge a pull request that shipmill gh pr merge refuses with GATE_NOT_READY, and no session picked it up (#2857). Reading the gate's review step, written once, keeps the watch, status and the gate on one source (G-23); the cost is one pr view, and for an agent's code pull request one reviews read and at most one commits read, per shipmill-ready pull request under propose only (G-15)
- Applies to: src/shipmill/domain/gate/watch_landing.py, src/shipmill/commands/state_watch.py, src/shipmill/commands/status.py, src/shipmill/ops/gate_review.py, src/shipmill/domain/items/item_rules.py, docs/specs/061-gate-starts-on-change.md, docs/specs/040-agent-autonomy.md, skills/github-ship-watch/SKILL.md, PRS_PARKED TO_MERGE
- Enforced by: tests/test_2857_ready_unreviewed.py

## D-240: A pull request is handed again once its question is asked or answered, after the session that asked it ended

- Decided: 2026-12-26, in shipmill/shipmill#3353
- Rule: Refines D-58 and D-87 for pull request subjects of tier 3, as D-159 does for a wait, and leaves them standing otherwise. When a gate session has ended, its hand of a pull request stops holding it, within retry_hours, in two cases read by the change check. First, the pull request is labelled needs-decision and was updated since the hand: the session asked there, so the walk meets it as waiting on the answer, and hands it at once when the answer is already in. Second, needs-decision came off the pull request at or after the hand: the question was answered while the session ran. Each counts as a change, so the tick walks. Every other hand stays: one on a labelled pull request nobody wrote on since the hand, one whose label came off before it, an idle one, another session's, an issue's, and an item's fingerprint. The hand that follows is later than the label's removal, so the second case frees a pull request once per answer
- Why: A question answered while its session still ran waited up to a day, retry_hours, for the next hand, though the answer was there (#1447, #3338). The rule stood in code and in docs/gate-walk.md and in no decision, so a change to hands was not checked against it (#3353)
- Applies to: src/shipmill/domain/gate/hands.py, src/shipmill/reconcile/walking.py, src/shipmill/forge/change_check.py, docs/gate-walk.md, [agents] retry_hours, handed.json, needs-decision
- Enforced by: tests/test_gate_hands.py (test_1447_*), and tests/test_s173_what_the_record_says.py for the page

## D-241: An item of a product may wait on an issue outside it, recorded by its own repo's session or the coordinator

- Decided: 2026-12-26, in shipmill/shipmill#2862
- Rule: Refines D-84, whose "an item there still waits only on items in the same repo" stands for the product's own repos alone. A component's session, or the coordinator, may record with `shipmill link --blocked-by` or `shipmill wait` that an item of the product waits on an issue outside it, in a repo that is neither the home nor one the home's `[product] repos` lists. Five conditions hold, by one rule both commands apply: (1) only a wait, never `--child`; (2) the list is the home's own, read by a component with D-84's read token on each call, and a component that can't read it, or whom it doesn't list, refuses; (3) no text on a public item names a private one, so such a wait is GitHub's relation alone (`link --no-text`); (4) the issue is read with the token that writes the link, and one that token can't read is refused with the reason (`UNREAD_BLOCKER`), whatever the host's login reads; (5) a repo named by a name GitHub no longer uses is refused, naming today's, since no list has the old one. A link between two of the product's repos stays the coordinator's (`CROSS_REPO`), nothing is written in the outside repo, and a dependency on another repo of the product is still a local stand-in. A component takes its own item's wait off with `shipmill unlink`
- Why: D-84 kept waits inside one repo so that the coordinator owns delivery across the product's repos. It owns nothing outside them and could link nothing there either, so a report whose fault is in a repo outside the product could be tied to that repo's issue by nobody, stayed ROUTE_DUE and started a gate session on every tick (#2862). The record is written on the waiting item alone. A mode in the config would have been a second way to say what the home's list already says
- Applies to: src/shipmill/ops/product_bounds.py, src/shipmill/ops/link.py, src/shipmill/ops/wait.py, src/shipmill/forge/product_home.py, docs/specs/038-product-coordinator.md, skills/github-issue-triage/references/upstream.md, skills/github-issue-triage/references/chains.md, skills/github-issue-triage/references/comments.md, shipmill link, shipmill wait, [product] repos
- Enforced by: tests/test_s171_link.py (test_2862_*)

## D-242: No label marks a recorded wait: the list read takes it from the item cache

- Decided: 2026-12-26, in shipmill/shipmill#3637
- Rule: Supersedes D-149, and takes the label out of D-203, D-163 and D-166, which stand otherwise. No command writes, removes or reads the text-wait label, setup doesn't want it, and a label left on an issue means nothing and may be removed by hand. An issue waits on what its blocked-by relations and its marks name: the `item depends=` pair of shipmill's own issue, or the App's `waits-on` comment. The item cache keeps the waits of the marks with the issue's row, and the list read gives the issue a `line` blocker for each that no relation holds, only while the row is of the issue's listed updatedAt and was read for the same login. An item so named that isn't open on the list itself is read in one batched query per 100, and with none there is no added query. The page stays labels, updatedAt and blocked-by relations with no body, and the list read reads no body or comment. A missing or older row says nothing: the issue is then due by its own change, or at the latest at the sweep, and nothing starts early, since a build row comes from the triage read, which reads every mark
- Why: The label told the list read whose bodies to read. The item cache holds what those bodies and comments say, for every issue and not the labelled ones alone, so the label was a second record of the same fact, which a hand edit or a failed write left wrong. Dropping the `line` blockers with it was the smaller change, but an issue whose recorded wait closes in another repository would then be noticed only at the sweep (S-126-12)
- Applies to: `src/shipmill/forge/item_list.py`, `src/shipmill/store/cache.py`, `src/shipmill/store/codec.py`, `src/shipmill/ops/link.py`, `src/shipmill/ops/wait.py`, `src/shipmill/doctor.py`, `src/shipmill/domain/items/label_registry.py`, `docs/specs/126-native-waits.md`, `docs/specs/173-v2-gate.md`, `docs/state-model.md`, text-wait
- Enforced by: tests of spec 173 (S-173-34) and spec 126 (S-126-10 to S-126-12)
- Supersedes: D-149

## D-243: A report whose child outside the product can't be read has its own state, a person's to clear

- Decided: 2026-12-28, in shipmill/shipmill#3758
- Rule: Refines D-241 for a wait whose issue is later deleted or made private. shipmill state upstream marks a child in a repo that is neither the home nor listed in [product] repos unreadable when GitHub answers NOT_FOUND or FORBIDDEN for it, and reads its report alone as CHILD_UNREADABLE, after ASKED and ANSWERED and before every state read from the children. The note names each such child with GitHub's reason. The state is no action of the coordinator: the watch lists the report in UPSTREAM_CHILD_UNREADABLE, an action of a person that starts no session. An unreadable child in one of the product's own repos, and any other error, still refuses the whole read
- Why: Nobody on the product's side controls whether an outside issue stays readable, and one such child stopped the routing of every report (#3758). Reading it as ROUTED would have told nobody that the report is stuck. An agent's state would have started a session on every tick that can't help: the coordinator's unlink has no --product, so it can't write a listed repo's report
- Applies to: src/shipmill/forge/upstream_reads.py, src/shipmill/domain/items/upstream_reports.py, src/shipmill/domain/gate/watch_upstream.py, docs/specs/038-product-coordinator.md, skills/github-issue-triage/references/upstream.md, skills/github-ship-watch/SKILL.md, shipmill state upstream
- Enforced by: tests/test_upstream_state.py (test_3758_*)

## D-244: The gate no longer tests the delivery hooks before a session

- Decided: 2026-12-27, in shipmill/shipmill#3739
- Rule: Decided by the maintainer in chat and noted on that issue. Replaces what D-167 says of HOOKS_FAILED and hooks_failed, and the headless gate's self-test pause of D-40 that D-54 kept; every other part of the three stands. The gate, headless or interactive, runs no self-test of the delivery hooks: it has no HOOKS_FAILED action, writes no hooks_failed pause and reads none. It still reads the plugin's version before a launch and reports it. shipmill doctor keeps the full self-test, and CI keeps the hook's own tests. A hooks_failed.json an earlier release left is not read, so it stops no gate; a HOOKS_FAILED tick and a hooks_failed line of host/pauses.jsonl still read in the history, where a start with no lift is no pause's span, since no gate lifts it. gate --json keeps its hooks key, always null. A launch that read the plugin list and found no shipmill install that applies to the checkout starts no headless session: the tick ends PLUGIN_MISSING with the install command as its fix and exits 2. It runs no hook and writes no pause for the host, so the next tick reads the list again and an install clears it. An interactive session still starts with a line that says so, and a list that can't be read stops nothing
- Why: The gate runs from uvx, so uv and Python are there, and the hooks' rules are tested before each release. In the journals kept, the test stopped launches on two days, neither for a broken hook: a plugin older than the gate (2026-12-04), and a timeout on a loaded host (2026-12-27). Without any install a headless session has neither the skill its prompt names nor a delivery hook, which those reasons don't cover, and the launch reads the list anyway. What is given up: an install without its hooks, hooks switched off in the settings, and hooks failing on one host are seen by doctor alone
- Applies to: src/shipmill/commands/gate.py, src/shipmill/reconcile/ready.py, src/shipmill/reconcile/deciding.py, src/shipmill/domain/gate/launch_preflight.py, src/shipmill/domain/gate/preflight_pause.py, src/shipmill/domain/gate/host_pauses.py, src/shipmill/store/preflight_pauses.py, src/shipmill/ops/host_checks.py, src/shipmill/host/hook_test.py, docs/gate-walk.md, docs/specs/026-delivery-hooks.md
- Enforced by: tests/test_s173_command.py, tests/test_s173_host_pauses.py, tests/test_s173_tick_deciding.py, tests/test_s173_tick_plugin.py

## D-245: What an open issue waits on is one rule, which items show, the gate's listing and the tick's items all use

- Decided: 2026-12-28, in shipmill/shipmill#3760
- Rule: Supersedes S-094-3's rule that the listing's waits_on is what a BLOCKED or IN_PROGRESS note names. One function in src/shipmill/domain/items gives what an open issue waits on: the not-closed targets of its blocked-by relations and of shipmill's marks (the item depends= pair of shipmill's own issue, the App's waits-on comment), its open sub-issues, and what its state note adds (an IN_PROGRESS or AGENT_DRAFT issue's open pull requests, an opportunity request's grouped opportunity). shipmill items show, the gate's listing and the tick's items all call it, and none keeps a second rule, so they name the same holder and chain for an issue whatever its note says
- Why: The listing took an issue's waits from its triage note alone, and a held project's note (project #N held) names no blocker, so #2279, blocked by the postponed #2232, read holder nobody with no chain in the gate's listing and postponed in items show (#3760). Naming the blockers in the held project's note would have kept two rules that drift again for any other state whose note omits them. Open sub-issues count since the BLOCKED note names a parent's open sub-issues while the facts' waits held only relations and marks (#2553 has open sub-issues and no blocked-by relation). The maintainer chose this, with the sub-issues addition, on 2026-12-28
- Applies to: src/shipmill/domain/items/*, src/shipmill/domain/gate/listing.py, src/shipmill/domain/gate/tick_items.py, src/shipmill/domain/gate/triage_line.py, src/shipmill/forge/item_facts.py, docs/specs/094-status-records.md, shipmill items show, shipmill gate --dry-run --walk
- Enforced by: review, until S-094-18's test (test_s094_18_*)

## D-246: The prune lifts the 24-hour floor for a finished subagent worktree and removes its clean baseline checkouts

- Decided: 2026-12-28, in shipmill/shipmill#3768
- Rule: worktrees --prune keeps every rule of D-127 and adds two. A worktree created under 24 hours ago is no longer kept by the floor alone when its pull request (found as D-91 and D-212 find it) merged or closed unmerged into the default branch and the Claude Code session that started the subagent working in it has exited, found from Claude Code's files (the subagent's transcript under ~/.claude/projects/<folder>/<parent id>/subagents/agent-<id>.jsonl, and no ~/.claude/sessions/<pid>.json naming that parent); when the parent can't be found, still runs, or those files can't be read, the floor stays, and every other check applies as before. A worktree that passes every other check also goes with each worktree inside it that is detached, unlocked, has no uncommitted or untracked change, and whose HEAD is on origin/<default> or among the merged pull request's commits: the prune removes those inner ones with git worktree remove first, deepest first, and names them in the outer row's reason and on their own rows; one inner worktree on a branch, locked, with a change, or at a commit found nowhere else keeps the outer one as holds worktree <path>. This supersedes D-127
- Why: Finished agent worktrees piled up on gate hosts though the prune ran on every schedule: of 223 agent worktrees in three gated repos, 160 were kept only by the floor, though their pull request had ended and their parent session had exited, and 13 for good because a subagent left a baseline checkout of the base commit inside its worktree (#3768). The floor exists for a session that hasn't committed yet, which a finished pull request and an exited parent rule out; a detached clean checkout at a landed commit holds nothing that isn't on the default branch or in the merged pull request
- Applies to: src/shipmill/domain/gate/worktrees.py, src/shipmill/host/worktrees.py, src/shipmill/ops/worktrees.py, worktrees, gate, docs/specs/002-*
- Enforced by: tests/test_worktrees_3768.py
- Supersedes: D-127

## D-246: A write reads past an unknown key of [agents], and refuses a value it can't read

- Decided: 2026-12-28, in shipmill/shipmill#3712
- Rule: Refines D-234, whose last clause, that the writer refuses an unknown key of [agents], no longer holds; the rest stands. shipmill gh, a person's reads and every write read the working tree's [agents] table alone, by one function of policy. A key there that no parser declares, a removed one included, is read past and named, and no other table is read. A malformed value of a known key, and a file that isn't valid TOML, refuse the write with exit 2, --as-host included, so a write never falls back to the person's login because the table couldn't be read
- Why: A leftover key or a bad [lanes] value would otherwise stop every write, the one that sends the fix included
- Applies to: src/shipmill/policy/settings.py, src/shipmill/policy/gh_identity.py, src/shipmill/forge/writer.py, src/shipmill/forge/person_reads.py, src/shipmill/commands/gh.py, [agents]
- Enforced by: tests/test_agents_alone.py
