# State model

shipmill keeps several copies of the same few facts, each read by a different part of it, and
the copies disagree (shipmill/shipmill#2337). This document maps them on `main` as of
2026-12-07 (ae4b8d8a), names the duplicates with the cases that showed them, proposes one
model, and lays out how the next version gets there. Its Part 2 statuses were read again on
`main` at da72ffa2b (2026-12-20, #3246).

It records no decision. Part 3 and Part 4 are proposals: each spec they name goes through the
spec gate and is accepted on its own, and any part that departs from a `D-n` entry needs a new
entry the maintainer approves (Q-5).

The five facts:

| Fact | Question it answers |
|---|---|
| F1 Wait | Does item A wait on item B? |
| F2 State | Where is an item in its life, and who holds it? |
| F3 Start | May an agent start work on an item now? |
| F4 Hand | What happened the last time the gate handed an item to a session? |
| F5 Change | Did something change that the gate can act on? |

Where a rule lives is one of two places (D-185): **code** (`src/shipmill/`, tested, strict
mypy, the state readers and the other scripts' logic in the modules of `src/shipmill/commands/`,
which the gate calls in process and sessions run as `shipmill state <name>` or `shipmill script
<name>`), or **prose** (a skill's `SKILL.md` or `references/`, which a
session reads and may not follow). A skill's `scripts/` file holds no rule: it is the guard and
the line that runs its command. Below, a script's name stands for its command's logic in the
package. A command named here as `shipmill <command>` runs as `uvx
shipmill==<plugin version> <command>`, the plugin's release (D-160).

## Part 1: Inventory

### 1.1 Dependency representations (F1)

`TS` is `skills/github-issue-triage/scripts/triage_state.py`.

| # | Form | Marker | Written by | Read by | Rule in |
|---|---|---|---|---|---|
| W1 | `Depends on` line, issue body | `Depends on #N`, `owner/repo#N` or a URL, strict shape (spec 041); `#{Bk}` before a split | `shipmill link --blocked-by`; `specs.py split` (placeholders) | TS (BLOCKED, UNBLOCKED, CYCLE; UNFILLED and MALFORMED_DEPENDS retired in #2960); `script chains show`; `upstream_state.py`; `domain/items/item_links.py` | script |
| W2 | `Depends on` line, pull request body | the same line on a pull request | `shipmill link` when the waiting item is a pull request (S-041-18) | `watch_state.py` (PRS_PARKED); `commands/gate.py` `held_items` in the change check (D-135); `chains.py`; `domain/gate/item_status.py`; `domain/gate/listing.py` | code and script |
| W3 | Hold sentence in a comment | "On hold", "blocked by", "waits on", "depends on", "decided in", with a reference in the same sentence | sessions, by the templates in `github-issue-triage/references/comments.md` | TS `hold_refs` (BLOCKED), and `unlinked_holds` (HOLD_UNLINKED, #1645); `watch_state.py` on a pull request (AGENT_DRAFT, AGENT_DRAFT_HELD) | script reads, prose writes |
| W4 | Native blocked-by | GitHub's `blockedBy` relation | `shipmill link --blocked-by` (`addBlockedBy`) | TS `native_holds`; `script chains show`; `upstream_state.py`; `forge/item_list.py`, the spec 123 list read, and from it `domain/gate/walked.py` (`due_items`) | code and script |
| W5 | Sub-issue | GitHub's `subIssues` and `parent` | `shipmill link --child`; `shipmill project check` (a project's check issue); intake plans (D-114) | TS (a parent reads BLOCKED with `children K/N closed`); `chains.py`; `upstream_state.py`; `ops/text_write.py`; `watch_state.py`; `intake_state.py`; `plans.py`; `ops/classify.py` | code and script |
| W6 | `Part of #N` | in a pull request's title or body | sessions (github-issue-resolve, D-76) | TS (a partial pull request is not the fix); `pr_gate.py` (an open question on the named issue holds the pull request, #1942) | script |
| W7 | Stacked pull request | its base is the dependency's pull request branch, its body says `Stacked on #PR` | sessions, by the "Ready to stack" rule (github-issue-triage `SKILL.md`, `references/spec-gate.md`, `references/implementer-brief.md`; github-pr-triage `references/landing.md` for the landing order) | nothing reads the `Stacked on` text; `baseRefName` is read for rebase, behind and landing checks (`pr_gate.py`, `domain/items/item_links.py`, `commands/status.py`, `policy/land_window.py`, `forge/release_reads.py`); `ops/merge.py` lands a stack's base with a merge commit (D-96) | prose to start, code to land |
| W8 | Upstream report | an issue labelled `upstream`, linked to the waiting issue by W1 or W4 | sessions (github-issue-triage, github-issue-resolve) | TS (UPSTREAM, UPSTREAM_UNOWNED); `upstream_state.py`; `watch_state.py` (UPSTREAM_* rows); `domain/gate/item_status.py` | script |
| W9 | Open question | the `needs-decision` label and a comment carrying `<!-- shipmill:needs-decision to=<login> ... -->` | sessions, by `needs-decision.md`; `ops/moves.py` removes the label | TS (NEEDS_DECISION, DECIDED); `forge/item_list.py`; `reconcile/walk.py` (tier 4, the questions limit); `pr_gate.py`; `domain/gate/item_status.py`; `ops/merge.py` (refuses a merge) | code and script |
| W10 | Spec gate hold | a W3 hold sentence naming the spec pull request, whose first line is `Spec for #N` | sessions, by `spec-gate.md` | TS (BLOCKED, then UNBLOCKED or SPEC_REFUSED) | script |
| W11 | Spec veto window | a build issue's first line `Builds part of spec S-NNN`, and a decided marker with `until=` | `specs.py split` | TS `window_hold` (BLOCKED) | script |
| W12 | Revert hold | `<!-- shipmill:reverted #N by #R -->` | `ops/revert_open.py` (spec 079) | TS (BLOCKED while the revert is open) | script |
| W13 | waits-on marker | a comment whose first line is `<!-- shipmill:waits-on owner/repo#N -->` | `shipmill wait` (spec 147), which sessions run by `comments.md` and `landing.md`; `shipmill gh` refuses one by hand (`WAIT_BY_OPERATION`) | `reconcile/walk.py` (an idle hand's `waits`); `commands/gate.py` (`waited_items`, read in any repo); `domain/gate/item_status.py` | code writes, code reads |
| W14 | `blocked` label | the label | a person, or a session by triage prose | TS (BLOCKED, "labelled blocked") | script |
| W15 | Cycle | derived from W1, W4 and W5 | none: `link` refuses to close one (S-041-11) | TS (CYCLE); `script chains show`; `domain/gate/listing.py` | script |

Who reads which forms:

| Reader | W1 | W2 | W3 | W4 | W5 | W13 | A closed blocker in another repo |
|---|---|---|---|---|---|---|---|
| `triage_state.py` (tier 6, `gate --dry-run --walk`) | yes | no | yes | yes | yes | no | seen on every read |
| `script chains show` | yes | yes | no | yes | yes | no | seen when run |
| `upstream_state.py` | yes | no | no | yes | yes | no | seen on every read |
| The list read (spec 123: the pick, `gate --dry-run --walk`) | no | no | no | yes | no | no | seen only through W4 |
| The change check (`domain/gate/change_check.py`, D-135, spec 092) | no | yes | no | no | no | yes | seen through W2 and W13 |

### 1.2 State vocabularies (F2)

| Vocabulary | Values | Computed in | Stored | Read by |
|---|---|---|---|---|
| Triage states | 37 (UNFILLED and MALFORMED_DEPENDS retired in #2960): actions NEW, NEEDS_PR, UNBLOCKED, HOLD_UNLINKED, CYCLE, SPEC_REFUSED, REVISIT, DONE_NOT_CLOSED, DECIDED, RELAY_REFUSED, VETOED, SUSPECT_CLOSE, HANDOFF_DUE, VERIFY_DUE, CHECK_FAILED, NO_ASSIGNEE, ASSIGN_DUE, VERIFY_CLOSED, OFF_MILESTONE, STALE_HANDOFF, AGENT_DRAFT, DECLINE_RECHECK, PARKED_DUE, OPPORTUNITY_CLOSED; others IN_PROGRESS, AGENT_DRAFT_HELD, WITH_PERSON, BLOCKED, TRIAGED, POSTPONED, UPSTREAM_UNOWNED, UPSTREAM, NEEDS_DECISION, PROPOSED, INCIDENT, AUTHOR_UNKNOWN, UNTRUSTED | `triage_state.py` (script) | tier 6's readings in `snapshot.json` | `watch_state.py` (ISSUES rows), `domain/gate/item_status.py`, `commands/status.py`, `domain/gate/listing.py`, sessions |
| Watch rows | about 90 kinds: `ACTION` (41), `AGENT` (16, start a session), the rest report only (HOLD, PRS_OPEN, PRS_PARKED, LAND_QUEUED, GATE_IDLE, ...) | `watch_state.py` (script) | `sweep.json`, `known.json`, `snapshot.json` | the gate, `status`, sessions |
| Tier kinds | tiers 1 to 7, each an ordered list of watch kinds or ISSUES states; a kind no tier names falls to tier 6 | `domain/gate/watch_tiers.py` `TIERS`, and the walk's kinds built from it and the state table, `domain/gate/walk_order.py` `KINDS` (code) | none | the walk's `order()`: tier, expedite (spec 070), impact (spec 086), kind's place, number |
| Holders | maintainer, agent, attention, people, elsewhere, postponed, nobody | `domain/items/holder.py` `Holder` (code); an issue's TS reading carries its holder, S-094-4's `maintainer` for a WITH_PERSON item assigned to the resolved maintainer included, computed in TS alone (`held_by`, #2485) | none (spec 131) | `gate --dry-run --walk`, `status`, `items show` |
| Step kinds | decide, accept, land, build, intake, triage, person | `domain/items/step.py` `Step` (code) | none (spec 131) | `gate --dry-run --walk`, `items show` |
| `status` buckets | needs decision, upgrade, to triage, to build, in progress, parked, open; for pull requests to land, to merge, parked, drafts, open | `domain/items/triage_states.py`, `commands/status.py` (code) | none | `status` |
| Hand states | a hand keyed by fingerprint (tiers 1, 2, 5, 7) or by `<kind> #N` per subject (tiers 3, 4, 6), with `at`, `session`, `head`, `rollup`, `idle`, `waits`, `wake`, `ended` (ok, limit, auth, error, github_limit, disk, no_github), `errors`, `until` | `domain/gate/gate_records.py` `Hand` (code) | `handed.json`, local to the gate's host | the walk (retry, idle, wake), `watch_state.py` (GATE_IDLE), `domain/gate/item_status.py` |
| Intake, plans, goals, projects | OVERLAP, ACCEPTED, NEW_FEEDBACK, ...; PLAN_DUE ... PLAN_DECLINED; GOAL_*; PROJECT_* | `intake_state.py` (script) | none | tier 7, sessions |
| Upstream reports | ROUTE_DUE, ANSWERED, CLOSE_DUE, VERIFY_DUE, CHECK_FAILED, ASKED, CHILD_UNREADABLE, ROUTED, UNTRUSTED | `upstream_state.py` (script) | none | tier 5, sessions |
| Pull request verdicts | READY, FAILED, PENDING, QUEUED, UNREVIEWED, BLOCKED, DRAFT, NEEDS_DECISION, MAINTAINER_ONLY, REFUSED | `pr_gate.py` (script) | none | github-pr-triage |
| Claims | claimed, released, not claimed, held, not ready | `ops/claim.py` (code, spec 102) | `refs/shipmill/claims/<N>` on GitHub, with `holder` and `until` | the walk skips a claimed subject (S-102-4); sessions |
| Reserved numbers | reserved, never given back | `ops/ids.py` (code, spec 177) | `refs/shipmill/ids/<prefix>-<n>` on GitHub, one a decision, spec, direction item or review rule | the commands that take a number, `script ids check` in CI |

The gate's state directory also holds `cursor.json`, `known.json`, `sweep.json`,
`sweep-failed.json`, `listed.json` and `questions.json`. D-87 and D-142 make each a cache of
what the gate read, save `handed.json`, which records the gate's own launches. A `labels.json`
an earlier release left there is read by nothing (D-154).

#### How often each state is read and handed (spec 129)

`shipmill states` counted it over the gates' own records (S-129-2 to S-129-8): a hand is a
session a gate started for the state, its subjects the issues those sessions named, a read a
walk whose `states` key had the state, and the peak the most open issues one walk read in it.

- Window: 30 days, 2026-11-12 14:25 UTC to 2026-12-12 14:25 UTC. Every repo's first record is
  from 2026-12-01 and its last from 2026-12-12, so the hands cover about 11 days. Reads come
  only from ticks written since the `states` key (S-129-1), so they are few; three private
  repos' reads are one sample of their `snapshot.json` (S-129-5)
- Hosts: one gate host only, the one these gates run on. Another host's counts are added by
  running `shipmill states --json` there and `shipmill states --add <that file>` here
  (S-129-10)
- Repos: 26, every repo whose gate job runs on that host. 6 are public and named:
  cli-agent-spec/cli-agent-spec, cloudfall-dev/cloudfall, romamo/appstorespy-api-docs,
  romamo/treaty, romamo/ydtb, shipmill/shipmill. 20 are private (D-107) and summed into the
  `private repos (20)` column, which gives how many of them had the state and their hands and
  reads; one of them has no record in the window

| State | Hands | No subjects | Subjects | Reads | Peak | Public repos | private repos (20) |
|---|---|---|---|---|---|---|---|
| MARKER_MALFORMED | 0 | 0 | 0 | 0 | 0 | - | - |
| UNREAD | 0 | 0 | 0 | 0 | 0 | - | - |
| LEGACY | 0 | 0 | 0 | 0 | 0 | - | - |
| SUSPECT_CLOSE | 3 | 0 | 3 | 0 | 0 | shipmill/shipmill | 2 repos: 2 hands, 0 reads |
| VERIFY_CLOSED | 4 | 0 | 4 | 0 | 0 | shipmill/shipmill | 1 repo: 3 hands, 0 reads |
| DONE_NOT_CLOSED | 0 | 0 | 0 | 0 | 0 | - | - |
| DECIDED | 27 | 0 | 50 | 0 | 0 | romamo/ydtb, shipmill/shipmill | 6 repos: 8 hands, 0 reads |
| RELAY_REFUSED | 1 | 0 | 1 | 0 | 0 | - | 1 repo: 1 hand, 0 reads |
| VETOED | 0 | 0 | 0 | 0 | 0 | - | - |
| OFF_MILESTONE | 0 | 0 | 0 | 0 | 0 | - | - |
| VERIFY_DUE | 43 | 1 | 57 | 2 | 1 | romamo/ydtb, shipmill/shipmill | 5 repos: 25 hands, 0 reads |
| CHECK_FAILED | 0 | 0 | 0 | 0 | 0 | - | - |
| ASSIGN_DUE | 0 | 0 | 0 | 0 | 0 | - | - |
| HANDOFF_DUE | 8 | 0 | 11 | 0 | 0 | shipmill/shipmill | 3 repos: 7 hands, 0 reads |
| STALE_HANDOFF | 0 | 0 | 0 | 0 | 0 | - | - |
| NO_ASSIGNEE | 0 | 0 | 0 | 0 | 0 | - | - |
| UNBLOCKED | 54 | 1 | 99 | 1 | 1 | cloudfall-dev/cloudfall, romamo/ydtb, shipmill/shipmill | 5 repos: 9 hands, 0 reads |
| HOLD_UNLINKED | 3 | 0 | 5 | 0 | 0 | - | 1 repo: 3 hands, 0 reads |
| CYCLE | 0 | 0 | 0 | 0 | 0 | - | - |
| SPEC_REFUSED | 1 | 0 | 1 | 0 | 0 | - | 1 repo: 1 hand, 0 reads |
| REVISIT | 12 | 0 | 30 | 0 | 0 | shipmill/shipmill | 2 repos: 3 hands, 0 reads |
| PARKED_DUE | 8 | 0 | 18 | 0 | 0 | cloudfall-dev/cloudfall | 4 repos: 7 hands, 0 reads |
| DECLINE_RECHECK | 0 | 0 | 0 | 0 | 0 | - | - |
| OPPORTUNITY_CLOSED | 2 | 0 | 2 | 0 | 0 | cloudfall-dev/cloudfall, shipmill/shipmill | - |
| NEW | 79 | 0 | 147 | 8 | 2 | cloudfall-dev/cloudfall, romamo/treaty, romamo/ydtb, shipmill/shipmill | 13 repos: 44 hands, 6 reads |
| NEEDS_PR | 34 | 0 | 102 | 0 | 0 | shipmill/shipmill | 3 repos: 5 hands, 0 reads |
| AGENT_DRAFT | 20 | 0 | 20 | 0 | 0 | cli-agent-spec/cli-agent-spec, romamo/treaty, romamo/ydtb, shipmill/shipmill | 8 repos: 9 hands, 0 reads |
| IN_PROGRESS | 0 | 0 | 0 | 44 | 19 | cli-agent-spec/cli-agent-spec, cloudfall-dev/cloudfall, romamo/appstorespy-api-docs, romamo/treaty, shipmill/shipmill | 13 repos: 0 hands, 36 reads |
| AGENT_DRAFT_HELD | 0 | 0 | 0 | 0 | 0 | - | - |
| WITH_PERSON | 0 | 0 | 0 | 29 | 34 | cloudfall-dev/cloudfall, romamo/appstorespy-api-docs, romamo/treaty, shipmill/shipmill | 11 repos: 0 hands, 24 reads |
| BLOCKED | 0 | 0 | 0 | 41 | 127 | cli-agent-spec/cli-agent-spec, cloudfall-dev/cloudfall, romamo/appstorespy-api-docs, romamo/treaty, romamo/ydtb, shipmill/shipmill | 14 repos: 0 hands, 31 reads |
| TRIAGED | 0 | 0 | 0 | 24 | 49 | cli-agent-spec/cli-agent-spec, cloudfall-dev/cloudfall, romamo/treaty, shipmill/shipmill | 8 repos: 0 hands, 17 reads |
| POSTPONED | 0 | 0 | 0 | 23 | 11 | cloudfall-dev/cloudfall, romamo/ydtb, shipmill/shipmill | 8 repos: 0 hands, 18 reads |
| UPSTREAM_UNOWNED | 0 | 0 | 0 | 4 | 6 | cloudfall-dev/cloudfall, romamo/treaty | 1 repo: 0 hands, 2 reads |
| UPSTREAM | 0 | 0 | 0 | 12 | 6 | romamo/appstorespy-api-docs | 4 repos: 0 hands, 11 reads |
| NEEDS_DECISION | 0 | 0 | 0 | 59 | 9 | cli-agent-spec/cli-agent-spec, cloudfall-dev/cloudfall, romamo/appstorespy-api-docs, romamo/treaty, shipmill/shipmill | 18 repos: 0 hands, 51 reads |
| PROPOSED | 0 | 0 | 0 | 0 | 0 | - | - |
| INCIDENT | 0 | 0 | 0 | 0 | 0 | - | - |
| AUTHOR_UNKNOWN | 0 | 0 | 0 | 0 | 0 | - | - |
| UNTRUSTED | 0 | 0 | 0 | 0 | 0 | - | - |
| SPEC_UNSPLIT | 4 | 4 | 0 | 0 | 0 | shipmill/shipmill | - |
| DIRECTION_DUE | 23 | 23 | 0 | 0 | 0 | romamo/appstorespy-api-docs, shipmill/shipmill | 8 repos: 12 hands, 0 reads |

Verdicts for the rows with no hand, which feed the one state table (#2350) and change no code
now. `merge into <STATE>` names a neighbour the state differs from only in the prompt it gives
the session; `keep:` names the case it covers. A zero here is no evidence a state can go: none
of these repos had a person's item without an assignee, a milestone, or a veto in the window.

Action states no gate handed:

- MARKER_MALFORMED: keep: a marker line of shipmill's own that breaks the grammar, added by spec 160 after this window
- UNREAD: keep: a trusted person's text with no reading bound to it, added by spec 160 after this window
- LEGACY: keep: a text of shipmill's own written before spec 160's markers, added by spec 160's D-199 after this window
- DONE_NOT_CLOSED: keep: a merged pull request fixed the issue and the issue stayed open, which no other state reads
- VETOED: keep: a trusted veto of a decision taken at notify, which the session takes up (spec 030)
- OFF_MILESTONE: keep: a build issue outside its feature's milestone, in a repo that uses milestones (spec 022)
- CHECK_FAILED: keep: a parent's `## Check` failed after its children closed, and the session files the fix as a new issue, where VERIFY_DUE only runs the check (spec 042)
- ASSIGN_DUE: keep: a `role:` item not assigned to its role's users, in a repo whose `[agents.roles]` resolve them (spec 036)
- STALE_HANDOFF: keep: a person's item whose parent closed or whose pull request merged after the hand-off, which a new hand-off would wrongly repeat (#1313)
- NO_ASSIGNEE: merge into ASSIGN_DUE: both read a person's item with no assignee at the same tier and step; only whether the repo defines roles changes what the session is told to do
- CYCLE: keep: a loop of open waits with no breaker, which only a person can cut
- DECLINE_RECHECK: keep: a closed won't fix whose non-goal the direction no longer lists (spec 111); REVISIT reads open issues only

Report-only states, which no tier hands by design:

- IN_PROGRESS: keep: an open pull request does the issue's work
- AGENT_DRAFT_HELD: keep: the App's own draft waits on an open item, where AGENT_DRAFT would land it
- WITH_PERSON: keep: a person's item handed off, or its check waiting on a person
- BLOCKED: keep: an open wait of any form (1.1)
- TRIAGED: keep: a triage verdict with nothing pending
- POSTPONED: keep: a postponed verdict, revisited through REVISIT
- UPSTREAM_UNOWNED: keep: an upstream report nobody linked or took, which waits on the maintainer
- UPSTREAM: keep: an upstream report linked to the owning repo, which tier 5 follows
- NEEDS_DECISION: keep: a question waiting on the maintainer, which DECIDED takes up once answered
- PROPOSED: keep: a release or a deploy shipmill proposes, which the maintainer starts or declines, added by #4027 after this window
- INCIDENT: keep: an incident shipmill opened, which the watch's INCIDENT_OPEN hands and an unattended triage leaves, added by #4027 after this window
- AUTHOR_UNKNOWN: keep: a Bot's issue read on a host that doesn't know the App's login, which nobody takes up, added by #4027 after this window
- UNTRUSTED: keep: an issue whose author D-16 doesn't trust, which no session may act on

### 1.3 Labels

shipmill writes and reads no state labels (spec 131, D-154): the labels below are all it has.

Workflow labels:

<!-- label-table workflow -->

| Label | Meaning | Written by | Read by | Wanted | Public |
|---|---|---|---|---|---|
| `blocked` | The item waits on another issue, here or upstream. | a session, a person: github-issue-triage | triage_state.py (BLOCKED) | always | yes |
| `bug` | GitHub's default label for something that isn't working; product intake skips it as feedback. | a session, a person: product-intake | intake_state.py (skips feedback) | never | no |
| `[land.window] bypass_labels`, a repository's own | A repository's own label whose pull requests land without waiting for the land window. | a person | policy/land_window.py, pr_gate.py | never | no |
| `decided` | A shipmill session decided on the item without waiting, and the maintainer may veto it. | a session: github-issue-triage needs-decision.md | triage_state.py, watch_state.py, commands/doctor.py | with [agents] | no |
| `duplicate` | GitHub's default label for an issue or pull request that already exists. | a session, a person: product-intake | intake_state.py | never | no |
| `expedite` | A class of service: the maintainer chose to expedite this accepted outcome. | a person | forge/release_reads.py, the walk's order, triage_state.py, watch_state.py | with [agents] | no |
| `fixed-date` | A class of service: this accepted outcome is due by its milestone's due date. | a person | forge/release_reads.py, the walk's order, triage_state.py, watch_state.py | with [agents] | no |
| `focus` | A project head the maintainer put in focus (spec 108). | code: ops/project_moves.py | ops/project_moves.py, triage_state.py, intake_state.py | by its writer | no |
| `full-ci` (example) | An example of a repository's own label the skills' prose names, one that starts the full CI. | a person | the skills' prose, as an example | never | no |
| `goal-plan` | A goal's plan of work, or the maintainer's request for one. | a session: product-intake | ops/goal_plan_answer.py, chains.py, triage_state.py, intake_state.py, watch_state.py | by its writer | no |
| `goal-proposal` | A proposed goal that waits for the maintainer to accept or decline it. | a session: product-intake | triage_state.py, intake_state.py, watch_state.py, domain/gate/item_status.py | by its writer | no |
| `goal-review` | A goal past its horizon, waiting for the maintainer's review. | a session: product-intake | triage_state.py, intake_state.py, watch_state.py, domain/gate/item_status.py | by its writer | no |
| `held` | A project head the maintainer put on hold (spec 108). | code: ops/project_moves.py | ops/project_moves.py, triage_state.py, intake_state.py | by its writer | no |
| `human` | A person's item, the legacy label read as role:maintainer (spec 036). | nothing | domain/gate/listing.py, chains.py, triage_state.py, intake_state.py | with [agents] | yes |
| `incident` (`[operate] incident_label`) | An environment's incident shipmill operate opened; it holds the blocker lanes while open. | code, a person: reconcile/operate_pass.py through forge/operate_gh.py | commands/gate.py, pr_gate.py, triage_state.py, watch_state.py, intake_state.py (skip) | by its writer | no |
| `[land.window] labels`, a repository's own | A repository's own label whose pull requests the land window holds. | a person | policy/land_window.py, pr_gate.py | never | no |
| `land-queued` (`[land.window] queued_label`) | A held pull request queued for the land window, which merges once the window allows. | code: pr_gate.py (QUEUED) | policy/land_window.py, watch_state.py | with [land.window] | no |
| `milestone-proposal` | A proposed milestone, which product intake never reads as feedback. | nothing | intake_state.py (skip) | never | no |
| `needs-decision` | A shipmill session asked a question on the item and waits for a reply. | code, a session: github-issue-triage, ops/relay.py (removes), ops/label_move.py (guards) | ops/decision_answer.py, ops/merge.py, ops/label_move.py, triage_state.py, pr_gate.py, script retro gather, queue, status | with [agents] | yes |
| `opportunity` | A user outcome product intake grouped, waiting for the maintainer to accept or decline. | a session: product-intake | ops/opportunity_moves.py, forge/release_reads.py, triage_state.py, watch_state.py | with [agents] | no |
| `planned` | An opportunity the maintainer accepted, which goes through the spec gate. | code, a person: ops/opportunity_moves.py | ops/opportunity_moves.py, forge/release_reads.py, triage_state.py, watch_state.py | with [agents] | no |
| `postponed` | Triage decided not now and revisits the item after the next stable release. | a session: github-issue-triage | triage_state.py (--postponed-label), chains.py, intake_state.py, domain/gate/item_status.py | always | yes |
| `project` | A project head the maintainer added (spec 106). | code: ops/project_moves.py | ops/project_moves.py, triage_state.py, intake_state.py | by its writer | no |
| `release-blocker` (`[gates] blocker_label`) | While an issue carrying it is open, it holds the release lanes the policy names. | a person | the planner, triage_state.py (--hold-label), metrics.py, intake_state.py (skip) | always | yes |
| `revert` | The pull request shipmill revert opens to back out merges that turned the default branch red. | code: ops/revert_open.py | ops/revert_open.py | with [autonomy] revert above observe | no |
| `roadmap` | A repository's tracking issue for its roadmap, which product intake never reads as feedback. | nothing | intake_state.py (skip) | never | no |
| `role:` | A step for a role's people, role:maintainer or a role [agents.roles] defines. | code, a session: github-issue-triage, ops/permission_issue.py (role:maintainer) | domain/gate/listing.py, ops/text_write.py, chains.py, triage_state.py, intake_state.py | with [agents] | yes |
| `rollout:high` (example) | An example of a repository's own label the skills' prose names, a held class for the land window. | a person | the skills' prose, as an example | never | no |
| `rule-proposal` | A rule or check the weekly retro proposes for a recurring review finding. | a session: github-ship-watch (the weekly retro) | retro.py | with [agents] | no |
| `shipmill-direction` | shipmill's question for the product's missing direction. | a session: github-ship-watch | triage_state.py | with [agents] | no |
| `shipmill-hold` | While an issue carrying it is open, no lane releases except a hotfix started by hand. | a person | policy/autonomy.py, the planner, reconcile/operate_pass.py, domain/release/milestone_goal.py, pr_gate.py, watch_state.py, commands/doctor.py | always | yes |
| `shipmill-permission` | The App's owner's item for a permission a release added, to grant and accept on the installation. | code: ops/permission_issue.py | ops/permission_issue.py | with [agents] app_id | yes |
| `shipmill-pool-review` | The pool review's record: its open proposals in the body, its runs in the comments (spec 145). | code: ops/pool_record.py (shipmill pool) | triage_state.py, forge/pool_reads.py | by its writer | no |
| `shipmill-proposal` | An issue shipmill opened proposing a release or a deploy that waits for a person. | code: ops/release_proposal.py through forge/release_reads.py | watch_state.py, intake_state.py (skip) | by its writer | no |
| `shipmill-ready` | A pull request a session found ready under land = "propose", which a person may merge. | a session: github-pr-triage | commands/status.py, domain/gate/item_status.py, watch_state.py, fleet.py | by its writer | no |
| `shipmill-upgrade` | An issue shipmill opened proposing a config upgrade for the maintainer to decide. | code: the upgrade workflow, policy/upgrade_issue.py through forge/release_reads.py and ops/upgrade_issue.py | triage_state.py, commands/doctor.py | by its writer | yes |
| `shipmill-upgrade-later` | A config upgrade the maintainer put off until a newer shipmill changes it. | a session: github-ship-watch | forge/release_reads.py, watch_state.py | with [agents] | no |
| `upstream` | A report of a fault another repository owns, which the coordinator or the maintainer routes. | a session: github-issue-triage, github-issue-resolve | triage_state.py, upstream_state.py, chains.py, fleet.py, domain/gate/item_status.py | with [agents] | no |

<!-- label-table end -->

The table is written from `src/shipmill/domain/items/label_registry.py` by
`uv run python -m tests.label_docs` (spec 128); edit the registry, not the table.
"Public" says whether `docs/install.md` names the label to users. `rollout:high` and `full-ci`
are no shipmill labels: they are the examples the skills give of a repo's own, such as one
`[land.window] labels` names.

### 1.4 Config keys that decide whether work starts

| Key | Read by | Rule in |
|---|---|---|
| `[agents] wip` (D-32) | `triage_state.py --wip`, which reports the room; `intake_state.py --wip` through `watch_state.py` (PLAN_WAITS); the gate's code parses it and reads it nowhere | prose for build work (github-issue-triage `SKILL.md`, `spec-gate.md`), script for goal plans |
| `[agents] questions` (spec 120) | `reconcile/walk.py` holds the BUILD rows (ISSUES NEEDS_PR, UNBLOCKED) and builds the prompt's `Questions limit:` line; `commands/gate.py` passes it to the session | code for the gate's hand; prose for a session handed for something else, which must still dispatch no build |
| `[agents] max_sessions` (spec 116) | `commands/gate.py`, `store/live_sessions.py` (headless only) | code |
| `[agents] retry_hours`, `idle_days`, `parked_days`, `sweep_hours`, `claim_minutes` | `commands/gate.py`, `reconcile/walk.py`; `parked_days` through TS | code and script |

## Part 2: Duplicates

Each entry is one fact held in more than one place, one entry derived from others, or one rule
held only in prose. The cases are what showed it. Each opens with a status line read on `main` at
da72ffa2b (2026-12-20, #3246): **closed** by the spec or pull request that ended it, or **open**
with where it still holds, by file and line. A closed entry keeps its text, for the record.

### 2.1 One wait, fifteen forms, readers that disagree (F1)

**Status: open.** Spec 158 gave an item's facts one relation for every form that fills it,
`domain/items/link.LinkKind.WAITS_ON`, and spec 160 (S-160-23) reads the
`item depends=` pair or a waits-on comment as a wait's record. The list read
still sees W4 and that record alone (`domain/items/listing.Source`;
`domain/items/item_text.recorded_depends`), so the first case below
reproduces: an issue held by a W5 parent in another repo isn't due when the parent closes.

A wait is written as W1, W3, W4, W5, W10, W13 or W14, and four readers each read a different
subset (1.1). `shipmill link` writes W1 and W4 together, so a linked hold is stored twice; a W3
hold sentence nobody linked is stored once, in a form only `triage_state.py` reads.

- The list read sees W4 alone (spec 123, Out of scope). In every repo (spec 131), an issue held
  by a W1 line or a W5 parent on an item in another repo isn't due when that item closes: the
  gate notices on the next sweep (`sweep_hours`) or a write on the waiting issue
- #2336: "the order can't come from the list read": spec 086's impact counts W1 and W3 holds,
  which the list doesn't carry, so impact and order need the full tier 6 read
- W2 and W13 are read by the change check and by nothing on the list, W3 by nothing but TS

Derived: W15 (cycles) from W1, W4 and W5; W10 is a W3 with a known target. Duplicate: W1 and W4
for every linked hold; W13 and W4 when an idle hand waits on an issue.

### 2.2 Whether an item may start: gate code against skill prose (F3)

**Status: closed** by spec 130 (`status: built`, D-186): the start predicate
(`src/shipmill/domain/gate/start.py`) holds every rule of the table below as a clause, `wip`, `questions` and
`stack` included (`domain.items.clause.Clause`), and the walk reads it before it hands a
build subject (S-130-9), so the #2312 and #2336 cases no longer hand under a full `wip`. The
stack clause holds a dependent on a pull request that waits on an answer before it starts.

Four rules decide whether build work starts, in three places:

| Rule | Gate code | Skill prose or script |
|---|---|---|
| Blockers closed | tier 6 reads NEEDS_PR and UNBLOCKED only when every W1, W3, W4, W5 is closed | the same, through TS |
| `[agents] questions` | holds the BUILD rows | a session handed for another reason must still dispatch no build (prose) |
| `[agents] wip` | none | the session runs `triage_state.py --wip N` and starts no more than the room (prose) |
| Ready to stack | none to start; landing a stack's base is coded (D-96) | a dependent may start on its dependency's open pull request; nothing checks that the pull request waits on no answer (prose) |

- #2312: with `wip = 8` full, the gate handed NEEDS_PR #2287, then #2221 and #2124 again; each
  session dispatched nothing and wrote nothing, and `queue` listed 25 issues as `needs attention`
  whose only hold was `wip`
- #2336: eight NEEDS_PR issues handed on 2026-12-05 met the same full `wip`, and then waited two
  days on idle hands (2.4)
- The stack rule: a dependent stacked on a pull request labelled `needs-decision` builds on code
  whose design is still open. `landing.md` holds such a pull request after the fact with
  `shipmill link --blocked-by`; nothing refuses the stack before it starts

### 2.3 One state, read through five vocabularies (F2)

**Status: closed.** Spec 131 removed the state labels (D-154), so the stored copy and its
lag are gone; spec 127 builds the walk's tiers from the state table (`tiers_from` in
`src/shipmill/domain/gate/walk_order.py`), whose rows carry each state's tier, place, holder and step
(`domain/items/item_rules.STATES`), so PARKED_DUE, DECLINE_RECHECK and
OPPORTUNITY_CLOSED have a place (`domain/items/item_rules.py:2665` to `2678`). Since spec 173 (#3629) the watch's `TIERS`
(`src/shipmill/domain/gate/watch_tiers.py`) is the one table of the tiers, and the walk's kinds are made
from it.

The triage state is computed once, in TS. From it, separate tables map to a watch row, a tier
(`reconcile/walk.py` `TIERS`, and a second `TIERS` in `watch_state.py`), a holder and a step kind
(`domain/gate/item_status.py`), a `status` bucket (`domain/items/triage_states.py`, `commands/status.py`), and the state
labels. These are derived entries, which is right; the defect is that each mapping is its own
table, and the labels are a stored copy. The two `TIERS` tables overlap without matching:
`reconcile/walk.py`'s orders tier 6's triage states, while `watch_state.py`'s lists the rows a `--tier`
read prints (tier 6 is `ISSUES` alone, and tier 3 adds NEEDS_DECISION and PRS_PARKED).

- `holder:agent` covers tier 3 (`step:land`), tier 6 (`step:build`, `step:triage`) and tier 7
  (`step:intake`). `step:triage` covers NEW, REVISIT, VERIFY_DUE, TRIAGED and BLOCKED, four hand
  kinds with different prompts; `step:build` covers NEEDS_PR, UNBLOCKED and BLOCKED (#2336,
  measured on 102 open issues). A label can't carry a tier 6 kind
- The labels lag: only the sweep's reconcile and four moves write them, so a verdict, a pull
  request, a closed blocker or a veto window running out changes no label for up to
  `sweep_hours` (#2336)
- PARKED_DUE, DECLINE_RECHECK and OPPORTUNITY_CLOSED are named in no tier and fall to tier 6
  through `UNPLACED`, so their order follows no table

### 2.4 What happened to a hand lives only on the gate's host (F4)

**Status: open.** `handed.json` is still the only record of a hand (`Hand` in
`src/shipmill/domain/gate/gate_records.py`), and the idle test still reads
`updatedAt` (`idle` in `src/shipmill/domain/gate/hands.py`, S-131-2). Since spec 147 a session states a wait
on an item with `shipmill wait` (W13) and its progress with `shipmill progress`, and since spec
130 a full `wip` holds a subject before it is handed (2.2), so the #2336 case no longer starts.

`handed.json` records each hand, and the walk decides from it alone whether a subject is idle
(its `updatedAt` older than the hand less `CURSOR_OVERLAP`), when it wakes (`waits`, `idle_days`)
and whether a retry is due. Nothing of this is on GitHub (N-2 puts the state there), and the
idle test reads a heuristic, not what the session found.

- #2336: sessions found no room under `wip` and wrote nothing, so each hand turned idle. Room
  opens when other items land, which writes nothing on the idle subjects, so nothing woke them;
  they would have waited out `idle_days`
- A session that knows why it stopped ("no room", "waits on #N") can say so only through the W13
  marker, and only for a wait on an item

### 2.5 Something changed: the idle test and the due test disagree (F5)

**Status: closed in part** by spec 131: no tick writes or reads a state label or `labels.json`
(D-154, `src/shipmill/reconcile/`), so a label write no longer moves an item past its hand, and
the idle test reads the raw `updatedAt` by rule (S-131-2, `domain/gate/hands.py`). **Open:** a W1 blocker
closing in another repo is still a change no reader sees (2.1).

S-123-4 leaves an item's `updatedAt` out of its being due when the reconcile's own label write
left it (`labels.json` `written`). The idle test (`idle()` in `domain/gate/hands.py`) reads the raw `updatedAt`.
In #2336 (its timeline, step 4) the reconcile after #2311 rewrote labels on about 70 open issues, which moved each past
its hand, and the next tick handed all eight idle subjects again: an accidental wake. And room
under `wip` opening, or a W1 blocker closing in another repo, is a change no reader sees (2.1,
2.2).

### 2.6 Summary

| Entry | Kind of duplicate | Case |
|---|---|---|
| W1 and W4 | one fact stored twice | spec 123 Out of scope |
| W3 | prose-written, read by one script | HOLD_UNLINKED (#1645) |
| W13 and W4 | one fact stored twice when the target is an issue | spec 092 |
| W14 `blocked` | a wait with no target | none written by code |
| `wip` | rule in prose and a script only | #2312, #2336 |
| `questions` for a session's own verdict | rule half in prose | spec 120 |
| Ready to stack | rule in prose only | `landing.md`'s after-the-fact hold |
| `reconcile/walk.py` and `watch_state.py` `TIERS` | one table since #3629 | |
| State labels | a stored copy of a derived state, lagging | #2336 |
| `handed.json` idle and wake | state off GitHub | #2336 |
| Idle test against S-123-4 | two readings of one change | #2336, timeline step 4 |

## Part 3: Target model (proposal)

Three rules carry the model:

1. **One source per fact.** Every other entry is derived from it by code, or removed
2. **One place decides whether an item starts: the gate's walk.** A session trusts the hand it
   was given and reports what it found; it doesn't re-decide in prose
3. **GitHub holds the state (N-2).** The gate's state directory stays a cache and a record of its
   own launches; what a session found is written on the item

### 3.1 The sources

| Fact | Source | Derived from it |
|---|---|---|
| F1 Wait, issue on issue, where the forge allows the relation (GitHub, whatever the owners, for a token that writes the waiting issue's repo and reads the blocker; a coordinator links across the product's repos with `--product`) | the native blocked-by relation (W4); the gate and `status` read it with the tick token, which drops a blocker in a private repo outside the product's repos without an error, so such a wait reads as none | the `elsewhere` holder, W15 cycles, spec 086 impact, the list read's due test |
| F1 Wait, issue on issue, where the forge refuses the relation (`shipmill link` says `text only:`, as for a forge without issue dependencies, or an issue the writing token can't read: `the writing token can't read <ref>`, the issue that didn't resolve through it, or `<M> or <N>` when it can't tell, D-166) | the issue body's `Depends on` line (W1), which the item cache keeps with the issue's row; the list read takes it from there and reads no body (D-242) | as W4; a missing or older row delays the due test by at most `sweep_hours`, never starts work early |
| F1 Wait, of an issue on its spec pull request (W10) | the spec pull request's first body line `Spec for #N`, written once by `shipmill spec open`, since GitHub has no relation from an issue to a pull request (spec 126) | the issue's BLOCKED and SPEC_REFUSED in TS; the list read, which reads no pull request body, doesn't see it, and the held issue is no build row; the hold sentence is display |
| F1 Wait, of a pull request | its `Depends on` line (W2), since GitHub has no relation on a pull request | the change check (D-135) |
| F1 Wait, of a stack | the pull request's base branch | the start rule (3.2) |
| F1 Wait, of a parent | the sub-issue relation (W5), as hierarchy | the parent's BLOCKED |
| F1 Wait, on the maintainer | the `needs-decision` label with its question comment (W9) | tier 4, the questions limit, the `maintainer` holder, the question's zone |
| F2 State | the TS reading, with one table that maps each state to its tier, its place in the tier, holder, step kind and `status` bucket | tier kinds, holders, steps, buckets |
| F3 Start | the walk's start predicate (3.2) | the gate's hand, the gate's listing's and `items show`'s "why", the session's prompt |
| F4 Hand | the session's outcome, written on the item (3.3); `handed.json` keeps only `at`, `session` and `ended` | idle, wake, GATE_IDLE |
| F5 Change | the change check and the list read, both blind to shipmill's own label writes | due, idle |

### 3.2 The start predicate

The walk hands a build row (ISSUES NEEDS_PR or UNBLOCKED) only when all hold, in code, with one
test per clause (spec 130, `src/shipmill/domain/gate/start.py`). Every hold is a clause, so no hold is decided
outside the predicate:

- `blocker`: every W4 blocker, and every recorded wait of the issue (W1), is closed (spec 126, D-242)
- `spec`: its spec pull request (W10) is no longer open
- `revert`: no revert of its merged pull request stands open (W12)
- `veto`: no veto window of its spec's approval is open, and no veto of it is unanswered (W11)
- `stack`: for a stack, the dependency's pull request is open, carries no `needs-decision`, and
  has no open question on the issue it fixes (`Part of #N` read as #1942 does)
- `claim`: no claim holds it (spec 102)
- `wip`: room under `wip`, while a repo still sets it (3.4)
- `questions`: the questions limit isn't reached (spec 120), when the repo sets one
- `hold`: no open `shipmill-hold` issue holds the repo (spec 161, D-15)
- `found`: the issue isn't self-found (spec 165, D-262): with `[agents] self_found_held_since`, an
  issue the App filed in a gate session on or after that date, outside accepted work, carries a
  `found` hold on itself and the note `self-found, held until the maintainer accepts it` until
  `shipmill decision note <n> --by <maintainer> --accept` records the maintainer's acceptance; no link to any
  issue holds it

The list read that gives the `blocker` clause its waits, and the walk's due test, run in every
repo (spec 130, spec 131).

A session handed a build row starts it. A session handed something else starts no build it
judged itself (an implement verdict made in the same pass) when the prompt carries the
`Questions limit:` line, as today; the gate's next walk hands that build if the predicate holds.
The gate's listing (`gate --dry-run --walk`) and `shipmill status` print the clause that holds an item, so "waits for room" or
"stacked on a pull request that waits on your answer" never reads `needs attention`; `items show` names what the item itself
lacks as its `conditions`, and whether it is `ready`, and leaves the clauses of the gate's queue (a hand, a claim, `wip`,
`questions`, the land window) to them (spec 162 section 9).

### 3.3 A session's outcome

A session that leaves its subject without moving it ends with one structured line on the item,
in its status comment (spec 090), as a marker the gate reads:

- `<!-- shipmill:outcome waits-on owner/repo#N -->`: W13 today, kept and generalised; the hand
  wakes when #N changes
- `<!-- shipmill:outcome held <clause> -->`: one of the predicate's clauses the session met that
  the gate missed (a race); the hand wakes when the clause clears, which the walk computes
- `<!-- shipmill:outcome nothing -->`: the session found nothing to do; the hand waits for a
  change on the subject, then `idle_days`, as D-111

Writing the outcome moves `updatedAt`, so the gate reads it on the next walk through the list,
and an outcome the gate can't parse is a defect `shipmill doctor` reports, never a guess (Q-1).
The `updatedAt` idle heuristic stays only for a session that ended without writing one (a crash,
`ended = error`).

### 3.4 Each current entry

| Entry | Fate | Note |
|---|---|---|
| W1 issue `Depends on` | retired (S-160-23): a `Depends on` line holds nothing. Where the forge refuses W4 (a forge without issue dependencies, or an issue the writing token can't read, D-166; GitHub refuses no blocked-by for its owners alone, #2477), the wait's source is the `item depends=` pair of shipmill's own issue's body, or the App's waits-on comment on a person's issue | written by `shipmill link` in place of W4 when the forge refuses it, removed by `unlink`; every reader of W4 reads it too and counts a wait recorded both ways once; the item cache keeps the record for the list read (D-242). `shipmill link --migrate` is gone (D-199) |
| W2 pull request `Depends on` | kept | the source for a pull request |
| W3 hold sentence | derived | the sentence stays for the reader, its wait must be linked (W4, or W1 where the forge refuses); one already recorded by a W1 line is carried with it; HOLD_UNLINKED stays the action for an unlinked one (spec 126) |
| W4 native blocked-by | kept, the source | |
| W5 sub-issue | kept | |
| W6 `Part of #N` | kept | |
| W7 stack | merged into the start predicate | `Stacked on #PR` stays as text |
| W8 `upstream` label | kept as display | the wait is W4 |
| W9 `needs-decision` | kept, the source | |
| W10 spec gate hold | kept on the spec pull request | GitHub has no relation from an issue to a pull request and `shipmill link` refuses one as the item waited on (S-017-9), so it can't be W4: its source is the spec pull request's first line `Spec for #N`, read by TS; the list read reads no pull request body, and needs none, since the held issue reads BLOCKED and is no build row; the hold sentence is display (spec 126) |
| W11 veto window | kept | a time hold, not an item wait |
| W12 revert hold | kept | |
| W13 waits-on marker | merged into the session outcome | |
| W14 `blocked` label | removed | a wait with no target (spec 126: `doctor` warns), then read as nothing by its own decision |
| `text-wait` label | retired (D-242, S-173-34) | no command writes or reads it; it marked an open issue whose record of a wait (its `item depends=` pair, or the App's waits-on comment, S-160-23) named an item no W4 records, and told the list read whose bodies and comments to read, which the item cache now holds |
| W15 cycle | derived | from W4, W5 and W1 where the forge refuses the relation |
| Triage states | kept, the source of F2 | |
| Watch rows, tier kinds, holders, steps, `status` buckets, the gate's listing lines | derived from one table | `watch_state.py`'s `TIERS` reads its tiers from that table |
| Intake, plan, goal and project states; upstream report states | kept | each is its own item kind's source; their tiers come from the same table |
| `pr_gate.py` verdicts | kept | the landing decision, not an item's state |
| Claims | kept | already on GitHub (spec 102), read by the predicate |
| State labels | removed (spec 131, D-154) | shipmill writes and reads none; a person deletes them from each repo after the release (#2420) |
| `needs-decision` | kept, the source of a wait on the maintainer | |
| `decided`, `expedite`, `fixed-date`, `role:`, `postponed`, `shipmill-hold`, `shipmill-ready`, `release-blocker`, `incident`, `land-queued` and window labels, `revert`, the proposal, upgrade, direction, permission and intake labels | kept, unchanged | each is a source of its own fact, written once |
| `human` | kept as read, as today | already legacy (spec 036): read as `role:maintainer`, never written |
| `handed.json` idle and wake | derived from the outcome | `at`, `session`, `ended`, `until` stay as the gate's own record; refines D-87 and D-111 |
| `snapshot.json`, `listed.json`, `known.json`, `cursor.json`, `sweep.json`, `sweep-failed.json`, `questions.json` | kept, caches | |
| `labels.json` | removed (spec 131) | one an earlier release left is read by nothing |
| `[agents] wip` | removed (4.2) | proposal; departs from D-32 |
| `[agents] questions`, `max_sessions`, `retry_hours`, `idle_days`, `parked_days`, `sweep_hours`, `claim_minutes` | kept | `idle_days` then applies only to an outcome of `nothing` |
| `[agents] state_labels` | removed (spec 131) | a key shipmill doesn't know; the `drop-agents-state-labels` upgrade takes it out |

### 3.5 The directions #2337 asked to weigh

- **Every wait as the native blocked-by relation (#2208, point 2).** Recommended for an issue
  waiting on an issue where the forge allows the relation (spec 126 keeps the W1 line where it
  refuses one): it is the one form the cheap list read carries, and
  `shipmill link` already writes it. Not for a pull request or a stack, which GitHub can't
  relate; those keep W2 and the base branch
- **The gate alone decides what starts.** Recommended. `wip` goes: `questions` (spec 120)
  already limits what it was set for ("until #2137 counts what waits on him"), and the maintainer
  decided on 2026-12-07 to drop it in this repo (#2336, proposal 1; not yet applied). The stack rule moves into the gate's predicate
  rather than refusing a pull request after the fact, since refusing wastes the session that
  built it. Dropping `wip` for every repo departs from D-32, so its spec carries a new `D-n`
  for the maintainer
- **A session ends with a structured outcome.** Recommended, as 3.3. It turns the `updatedAt`
  heuristic into a reading of what the session found, and keeps that on GitHub
- **Labels stay display until dependencies are native.** Recommended, and further: labels stay
  display after that too. A label can't carry a tier 6 kind, impact or a clause of the
  predicate, and the list read already gives the pick what it needs (`updatedAt`, W4,
  `needs-decision`). Making them the source would need a label write at every transition
  (#2208, point 1) for no read saved

## Part 4: Migration plan for the next version (proposal)

### 4.1 Specs, in build order

Each is its own spec, accepted on its own. Earlier ones don't wait on later ones.

1. **The idle test agrees with S-123-4.** An `updatedAt` the reconcile's own write left is no
   change for the idle test either. Small, no public change; it is #2336's proposal 3, and may
   land there first
2. **One state table.** TS's `--json` reading carries each state's tier, place, holder, step and
   bucket from one table in TS; `domain/gate/listing.py`, `domain/gate/item_status.py` and `commands/status.py` read it instead of
   their own, and `watch_state.py`'s `TIERS` keeps only which rows a `--tier` read prints, taken
   from it. Tier 6's `UNPLACED` states get a place. No public change
3. **Every issue wait is native.** Spec 126, S-160-23. Where the forge refuses W4, the wait's
   record is the `item depends=` pair of shipmill's own issue, or the App's waits-on comment on a
   person's; the list read stays labels, `updatedAt` and W4 (D-142), and takes the records from
   the item cache (D-242), so spec 086's
   impact and the list read then see every issue-on-issue wait. W10's source is the spec pull
   request's first line, read by TS. The `blocked` label (W14) goes here (4.2)
4. **The start predicate.** The walk's predicate as 3.2, the stack clause included; the gate's
   listing and `shipmill status` name the clause that holds an item, and `items show` the item's own
   `conditions` (spec 162 section 9); the skill prose that re-decides (the `wip`
   paragraph, "Ready to stack") points to the gate. Needs a new `D-n` refining D-58, D-87 and
   D-142 for the start rule. Its `wip` clause covers #2312's case for repos that keep `wip`
   until it is removed
5. **The session outcome.** The marker of 3.3 and its readers; `handed.json` stops deciding idle
   and wake from `updatedAt` alone. Refines D-87 and D-111
6. **`wip` removed.** As 4.2. Departs from D-32

### 4.2 Removing public keys and labels

A removed config key is a key shipmill doesn't know (spec 176): a command that reads the config
stops with exit 2, naming it, and the merge gate and the writes read past it and say so (D-234).
Its upgrade, an entry in `src/shipmill/policy/upgrade_catalogue.py`, ships in the same release or
before it, and `shipmill upgrade` still runs on such a config ([Retired
keys](release-lanes.md#retired-keys)).

| Public entry | Step 1 | Step 2: removed (its own decision) |
|---|---|---|
| `[agents] wip` | an upgrade that puts `[agents] questions` in its place; the gate still honours `wip` through the predicate (spec 4) | a key shipmill doesn't know |
| `triage_state.py --wip` | prints its room as today, with a stderr line naming the gate | removed with the key |
| `intake_state.py --wip` (PLAN_WAITS: a goal's no-work or stalled trigger holds while there is no room) | as `--wip`; spec 6 says what holds such a trigger instead, such as the questions limit | removed with the key |
| `blocked` label | `doctor` warns on an open item labelled `blocked`; TS still reads it as BLOCKED | TS reads it as nothing; setup stops creating it |
| An unlinked W3 hold sentence | already HOLD_UNLINKED, an action | unchanged |
| W13 marker | read beside the outcome marker | still read: a comment once posted stays |

No label name changes, so another repo's filters and saved searches keep working, and every
marker already posted keeps its reading.

### 4.3 What stays separate

- #2336 and #2312 are separate fixes; this document only cites them. #2312 waits on the
  maintainer's answer; spec 4 above would answer its case structurally, not replace it
- Measuring spec 103's patched read (#2336, point 5) is independent of this model

## References

- Issues: #2336, #2312, #2208, #2299, #2137, #1645, #1942
- Specs: 041, 046, 061, 070, 086, 089, 090, 092, 102, 103, 116, 117, 120, 123
- Decisions: D-32, D-58, D-87, D-111, D-130, D-135, D-142; non-goal N-2
