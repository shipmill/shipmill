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
- G-15: Held: every run and every command of shipmill spends as few GitHub calls as it can, so the same limits carry more work: a gate's ticks and sessions, and the maintainer's reads (status, queue, history, metrics, and a round built on them); its main lever is reading only what changed: one list query of the open items' updatedAt and blocked-by relations decides whether the repository's items are read again, and nothing is written to GitHub for display alone (spec 123, #2395). Threshold: a gate spends at most 3% of its bucket's hourly GraphQL and REST limits, its sessions included; one run of a read spends at most 3% of those limits for each repository it reads; and no call meets GitHub's per-minute (secondary) limit in 7 days. Source: each run's own spend and a count of per-minute refusals per bucket
- G-22: Held: the maintainer is not bothered with trifles: the loop asks only in the classes of decision that are theirs, and never asks again what they already answered or approved. Threshold: its measure line, and no question asked again on an item already answered. Source: ship-watch's weekly metrics, and the decision retro's count of questions asked again (#2184)
  measure: human_touch <= 20%
- G-23: Every fact the gate starts work from has one source in code, read alike by the gate, the skills and status, so the gate starts only what can start and wakes a waiting hand when its cause clears. Check: the Success lines of #2363 hold on main. By: 2027-01-31
- G-24: Held: CI on a pull request stays fast enough for an agent to wait on it. Threshold: median at most 3 minutes and p90 at most 10 minutes over the last 14 days, per head commit from its first run's start to its last run's end. Source: pull-request runs of the CI workflow, read by the portfolio's morning brief
- G-25: A repository its maintainer owns, not shipmill's, runs the loop end to end. Check: an issue filed in that repository reaches a release its gate cut, with no step by shipmill's maintainer in that repository; the gate may run on shipmill's maintainer's host, which adds compute and no state. By: 2027-02-28
- G-26: A gate's sessions spend less of the model for the same landed work, and shipmill shows the spend. Check: shipmill prints a gate's model spend over a window (sessions by role and model, tokens by kind) with no hand-made script, and on shipmill/shipmill's gate a 7-day window measured with it after the change shows the weighted spend per session and the subagents' share of it below the 2026-12-02 to 2026-12-09 baseline of #2532, with no fewer pull requests landed and no more reverts or questions asked in that window. By: 2027-04-30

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
