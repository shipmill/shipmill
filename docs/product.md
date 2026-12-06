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

- G-1: Held: a connected repository ships as fast and as much as it can, with high autonomy: a new issue reaches an announced release with no wait but the maintainer's own decisions. Threshold: its measure line; deploy frequency and agent share are reported beside it. Source: ship-watch's weekly metrics
  measure: issue_to_release_p90 < 2d
- G-2: Held: agents experiment and decide without fear, because a change that breaks something is found and fixed or rolled back fast; breaking things is expected, staying broken is not. Threshold: its measure line. Source: ship-watch's weekly metrics
  measure: time_to_restore_median < 1d
- G-13: A release reaches production with no person's step but the owner's `rollout:high` approvals. Check: on the factory's full-cycle pilot (romamo/ydtb#19, deployed through Cloudfall), a `normal` release deploys after its pre-production check with no person, a release with a known defect is rolled back by itself with one incident (the drill, cloudfall-dev/cloudfall#652), and a `high` release opens a dated proposal and deploys only on the owner's approval. By: 2027-03-31
- G-15: Held: every run and every command of shipmill spends as few GitHub calls as it can, so the same limits carry more work: a gate's ticks and sessions, and the maintainer's reads (status, queue, history, metrics, and a round built on them); its main lever is reading an item's state from its labels and blocked-by relations in one list query instead of its comments and the whole repository (spec 117, #2208). Threshold: a gate spends at most 3% of its bucket's hourly GraphQL and REST limits, its sessions included; one run of a read spends at most 3% of those limits for each repository it reads; and no call meets GitHub's per-minute (secondary) limit in 7 days. Source: each run's own spend and a count of per-minute refusals per bucket
- G-16: A release is verified in its bake on every declared environment, whether its service answers HTTP or not. Check: an environment with no HTTP endpoint declares a health that `operate` reads as it reads `health`: the bake waits on it, `rollback_after` failures roll it back, an incident opens, and the deployed release must be the one running, as the JSON body's `version` rule requires today. By: 2027-03-31
- G-17: One command says what is broken on a repo and its gate, and how to fix it. Check: on a repo with a dead gate session the gate has not followed with another, `doctor` FAILs with the cause from the session's log and a `fix:` line, gives the same with `--json`, still reports the repo's setup checks and the host's gate machinery each with its `fix:` when not PASS, and reports no failure for a death the gate already recovered from. By: 2027-03-31
- G-18: A change to the product home's direction brings back the component verdicts that named it. Check: in a product with a home and one component, a component issue postponed for a goal the home lacked comes back to triage after the home adds that goal, and one closed as won't fix on a home non-goal comes back once the home removes it, with no edit in the component's own direction. By: 2027-03-31
- G-19: One more file of the same change, or a test of it, lands without a scope question. Check: a pull request that changes a file outside its issue's allowed files, in no protected area and changing no direction, asks in a zone of its own that a repo can set to `notify`, and at that level lands with a notice the maintainer can veto within `veto_hours`; a pull request that adds a test file testing its change asks nothing about it; and a question of whether an outcome is built still asks in `scope` at its floor. By: 2027-03-31
- G-20: A gate session runs on what its repo declares, and its record says what that was. Check: on a host whose user scope enables a plugin the repo doesn't declare, a gate session lists none of that plugin's hooks, skills or MCP servers and loads shipmill without the user scope enabling it; and after a gate is reinstalled with a different Claude token, the session records before and after carry different credential fingerprints, each matching the one `shipmill doctor` prints for its token file, with no token in any record. By: 2027-03-31
- G-21: A project the maintainer holds until a condition stays held until it is met, and then comes back to the maintainer. Check: a head held with `project hold <n> --until <condition>` (a date, an issue closing, a release, or the maintainer's own word) never reads PROJECT_START_DUE and counts for nothing under `[agents] projects` while the hold stands, `status --item` on it names the hold and what ends it, and once the condition is met it reads a re-check due for the maintainer's answer, as PLAN_HOLD_MET does for a plan. By: 2027-03-31
- G-22: Held: the maintainer is not bothered with trifles: the loop asks only in the classes of decision that are theirs, and never asks again what they already answered or approved. Threshold: its measure line, and no question asked again on an item already answered. Source: ship-watch's weekly metrics, and the decision retro's count of questions asked again (#2184)
  measure: human_touch <= 20%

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
- Q-7: Work serves the written direction: every merged pull request and every filed issue names the goal or quality-bar item it serves, and work outside them is postponed or declined with its reason
