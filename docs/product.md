# shipmill

## Mission

Coding agents can write a fix; getting it to users is the rest of the work. shipmill runs
that rest on a repository: agents triage the issues, fix them, and land the pull requests,
and release lanes cut, publish, and announce releases by a policy the maintainer writes.
The maintainer keeps the decisions that are theirs (what the product is for, which
features to build, what may ship) and the loop does everything else, toward the goals
below.

## Users

- U-1: A maintainer of a library or product repository who wants agents to deliver its work while keeping the decisions
- U-2: A founder or small team running several repositories who needs one view of what waits on them
- U-3: The person who filed an issue, who wants to find where the fix is available
- U-4: The agents themselves, which read this repository's skills, rules, and direction to work without a person in the session

## Goals

- G-1: Held: a connected repository goes from a new issue to an announced release with no human step but the maintainer's decisions. Threshold: its measure line. Source: ship-watch's weekly metrics
  measure: issue_to_release_p90 < 2d
- G-2: Held: agents' work holds a quality bar the maintainer can trust without reading every diff. Threshold: its measure line. Source: ship-watch's weekly metrics
  measure: change_failure_rate <= 5%
- G-3: The person who asked for a change can find where it is available; the core reports which release fixed an issue and doesn't promise to tell them (D-69). Check: `status --item` on a closed issue names the release that carries its fix. By: 2026-12-31
- G-4: The maintainer sees in one place what waits on them, across all their repositories. Check: `queue --fleet` lists every item a waiting-on-me round finds, none missing. By: 2026-12-31
- G-5: Held: agents keep to the written direction: work outside the goals is postponed or declined with its reason. Threshold: every merged pull request and every filed issue names the goal or quality-bar item it serves. Source: the plan check at landing and the triage verdicts
- G-6: Agents pursue a goal: they propose the work that reaches it, and the maintainer approves it. Check: #1680 to #1683 and #1688 are closed, and `status --item` on a goal names its state. By: 2026-12-31. Met: 2026-11-29
- G-7: The loop knows whether each goal is met and each measure held, and proposes changing the direction when it is. Check: the weekly round reads every measure and every goal's check, and proposes the change. By: 2026-12-31
- G-8: Each person's profile credits the work they decided, and the record still tells their words from their agents'. Check: a decision the App relayed shows on the person's profile, and the record tells their words from the agent's. By: 2027-03-31
- G-9: The maintainer can read what each gate spends of GitHub's rate limit, per tick and tier, and every write a gate session made on GitHub, not only what its report says. Check: `gate --json` and each tick's log line give the tick's GraphQL points, REST calls, duration and identity by tier, the last hour's spend sums per gate on a host without an outside sampler, and `shipmill status` lists each write `shipmill gh` made in a gate session (`owner/repo#N` and the action). By: 2027-03-31
- G-10: A stopped gate is noticed by something outside it, not by a person wondering why nothing moves. Check: unloading a gate's launchd job raises its declared receiver's missing-heartbeat alert within two periods, and `doctor` fails when a heartbeat is declared and none went out within two periods. By: 2027-03-31
- G-11: The gate merges no pull request that a known risk or the owner's rule holds. Check: `pr_gate.py` never reads READY for a pull request that an open bug or security issue filed after it names as its cause, nor for one carrying a label the repo declares owner-merged without an owner's answer bound to its head. By: 2027-03-31
- G-12: A gate session's parallel work survives the usage limit. Check: an implementer stopped on the usage limit leaves its commits pushed to a branch named on its issue, the gate starts no session until the limit resets, and no session dispatches more implementers at once than a declared cap. By: 2027-03-31
- G-13: A release reaches production with no person's step but the owner's `rollout:high` approvals. Check: on the factory's full-cycle pilot (romamo/ydtb#19, deployed through Cloudfall), a `normal` release deploys after its pre-production check with no person, a release with a known defect is rolled back by itself with one incident (the drill, cloudfall-dev/cloudfall#652), and a `high` release opens a dated proposal and deploys only on the owner's approval. By: 2027-03-31
- G-14: The maintainer's answer moves work at once, and a question is asked once. Check: on a repo whose tiers 1 to 6 never empty for a day, an item that waits only on an agent after the maintainer's answer, an answered goal plan among them, is handed to a session within a declared time of the answer; a tick picks its next item and what blocks it, and `status --summary` and `queue` read each open item's state, from one list query of labels and blocked-by relations, reading no comments; an issue whose allowed files overlap an open pull request waiting on an answer doesn't start, and is held naming that pull request until it closes; and the decision retro reports per zone the time from a question to its answer (median and 90th percentile), the questions asked again on an item already answered, and the open items waiting behind each unanswered one. By: 2027-03-31
- G-15: Held: every way shipmill talks to GitHub costs as little as it can, since GitHub reports no per-minute limit and only spending less keeps clear of it: a gate's ticks and sessions, and the maintainer's reads (status, queue, history, metrics, and a round built on them); its main lever is reading an item's state from its labels and blocked-by relations in one list query instead of its comments and the whole repository (spec 117, #2208 under G-14). Threshold: a gate spends at most 3% of its bucket's hourly GraphQL and REST limits, its sessions included; one run of a read spends at most 3% of those limits for each repository it reads; and no call meets GitHub's per-minute (secondary) limit in 7 days. Source: G-9's per-tick and per-session spend (gate --json, the tick log, #1882), plus each read's own spend and a count of per-minute refusals per bucket, which nothing records yet
- G-16: A release is verified in its bake on every declared environment, whether its service answers HTTP or not. Check: an environment with no HTTP endpoint declares a health that `operate` reads as it reads `health`: the bake waits on it, `rollback_after` failures roll it back, an incident opens, and the deployed release must be the one running, as the JSON body's `version` rule requires today. By: 2027-03-31
- G-17: One command says what is broken on a repo and its gate, and how to fix it. Check: on a repo with a dead gate session the gate has not followed with another, `doctor` FAILs with the cause from the session's log and a `fix:` line, gives the same with `--json`, still reports the repo's setup checks and the host's gate machinery each with its `fix:` when not PASS, and reports no failure for a death the gate already recovered from. By: 2027-03-31
- G-18: A change to the product home's direction brings back the component verdicts that named it. Check: in a product with a home and one component, a component issue postponed for a goal the home lacked comes back to triage after the home adds that goal, and one closed as won't fix on a home non-goal comes back once the home removes it, with no edit in the component's own direction. By: 2027-03-31
- G-19: One more file of the same change, or a test of it, lands without a scope question. Check: a pull request that changes a file outside its issue's allowed files, in no protected area and changing no direction, asks in a zone of its own that a repo can set to `notify`, and at that level lands with a notice the maintainer can veto within `veto_hours`; a pull request that adds a test file testing its change asks nothing about it; and a question of whether an outcome is built still asks in `scope` at its floor. By: 2027-03-31
- G-20: A gate session runs on what its repo declares, and its record says what that was. Check: on a host whose user scope enables a plugin the repo doesn't declare, a gate session lists none of that plugin's hooks, skills or MCP servers and loads shipmill without the user scope enabling it; and after a gate is reinstalled with a different Claude token, the session records before and after carry different credential fingerprints, each matching the one `shipmill doctor` prints for its token file, with no token in any record. By: 2027-03-31
- G-21: A project the maintainer holds until a condition stays held until it is met, and then comes back to the maintainer. Check: a head held with `shipmill project hold <n> --until <condition>` (a date, an issue closing, a release, or the maintainer's own word) never reads PROJECT_START_DUE and counts for nothing under `[agents] projects` while the hold stands, `status --item` on it names the hold and what ends it, and once the condition is met it reads a re-check due for the maintainer's answer, as PLAN_HOLD_MET does for a plan. By: 2027-03-31

## Non-goals

- N-1: Executing a rollout: staged rollout, traffic shifting, and deploys to customers belong to the platform; shipmill decides and verifies (D-31)
- N-2: A server or state of its own: the forge holds the state, in issues, labels, pull requests, tags, and deployments
- N-3: Making the maintainer's decisions: accepting an opportunity, approving the spec of work not yet accepted, or changing this direction
- N-4: The software lifecycle outside the delivery loop for now: strategy, discovery, operations and SLOs beyond a release's rollout and rollback, support, deprecation; taking a release to production and back is in the loop (G-13)
- N-5: A coding agent or model of its own: shipmill directs an existing agent

## Quality bar

- Q-1: Fail fast: a malformed config or an unexpected state stops with exit 2 and a message naming the fix, never a guess
- Q-2: Every write an agent makes is attributed to the App, never to a person (D-14)
- Q-3: A release ships only code whose CI passed on the exact release commit, and a breaking change reaches a stable release only after the maintainer's decision
- Q-4: Every acceptance criterion of a spec has a test that names it
- Q-5: A change honours the settled rules in `docs/decisions.md`, or records a superseding entry the maintainer approved
- Q-6: The release side works without the agents
