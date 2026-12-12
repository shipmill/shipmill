# Domain inventory

shipmill has no list of its domain concepts and where each one is declared, so a foundation
module would either miss a concept or merge two that only share a name (shipmill/shipmill#2647,
part of #2646). This document lists, on `main` as of 2026-12-12 (85d241e0), every declaration
of each concept in `src/shipmill/` and in `skills/*/scripts/`, who writes and reads each one,
where two declarations of one concept disagree, with the case that shows it, and the
declarations that only share a name. It ends with a proposed order for a domain types module.

It changes no code and records no decision. Part 5 is a proposal: the module goes through the
spec gate on its own, and any part that departs from a `D-n` entry needs a new entry the
maintainer approves (Q-5).

`docs/state-model.md` (#2337) maps the *facts* (a wait, a state, a start, a hand, a change) and
where each is stored. This document maps the *types* that carry them. Where a disagreement is a
fact stored twice, it points to the entry there instead of repeating it. A command named here
as `shipmill <command>` runs as `uvx shipmill==<plugin version> <command>`, the plugin's release
(D-160).

How to read the tables:

- A declaration is named `module.Class`, the module's file stem in `src/shipmill/`, or
  `skill/script.Class` for a skill's script, or a dict shape, named by the JSON it is
- **Carries** lists the fields that make it this concept, not every field
- **Written by** is the modules that construct it; **Read by** the modules that import it or
  name it, besides its own module. Both come from a scan of `src/shipmill/` (the check in Part 6
  says how), corrected by hand where a dict is parsed into the class
- A skill's script runs on Python 3.10 with no dependencies (CLAUDE.md), so it can import
  nothing from `src/shipmill/`: every concept a script and the package share is declared at
  least twice today, unless the package loads the script, as `triage_states.py` loads
  `triage_state.py` (spec 127)

## Part 1: One row per concept

### 1.1 Item (an issue or a pull request, by repo and number)

The reference to an item:

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `item_links.ItemRef` | `repo`, `number`; `key` compares the repo with `casefold()` | `cli`, `doctor`, `item_links`, `item_status`, `queue` | `cli`, `doctor`, `item_status`, `queue` |
| `link.LinkRef` | `repo`, `number`; `key` compares with `lower()` | `cli`, `link` | `cli` |
| `milestones.IssueRef` | `repo` (None for this repo), `number` | `milestones` | `milestones` |
| `item_status.Ref` | the text given, `number`, `kind` when a URL gave one | `item_status`, `queue` | `cli`, `queue` |
| `walk.Waited` | `repo`, `number` of a waits-on marker (W13) | `gate`, `walk` | `gate` |
| `github-issue-triage/chains.Ref` | `owner`, `name`, `number`; `key` lowercases owner and name | `chains.py` | `chains.py` |
| `str` `owner/repo#N` | the same, as text | `queue.Item` (`waits_on`, `parent`), `watch_state.IdleHand.waits`, `status.Issue.note` | their own modules |
| `str` brief line or ref | the item a launch was handed, as its brief names it (`NEW #774`), or `#196`, `owner/repo#12` | `gate.Launch.item`, `gate.Running.item`, `gate.LastResult.item`, `history.Launched.item`, `history.TickLine.item`, `veto.Window.item` | `doctor`, `history_chart`, `planner`, `status_summary` |

The item as read:

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `item_list.Listed` | `number`, `pull: bool`, `title`, `updated`, `labels`, `blockers` (spec 123's list read) | `item_list` | `history`, and `walk`, `queue`, `status_summary` through `item_list` |
| `answer.Item` | `number`, `pull: bool`, `open`, `labels`, `body`, `comments` | `cli` | `cli`, `moves` |
| `status.Issue` | `number`, `state` (a triage state name), `note`, `assignees`, `verdict`, `parent`, `holder` | `status`, parsing `triage_state.py`'s JSON line | `cli`, `item_status`, `queue` |
| `queue.Item` | `number`, `kind`, `holder`, `step`, `waits_on`, `blocks`, `parent`, `conditions` | `queue` | `queue` (its JSON) |
| `item_status.Explanation` | `repo`, `number`, `kind`, `bucket`, `conditions`, `links`, `own` pull request | `item_status` | `item_status` (`status --item`) |
| `item_status.ClosedExplanation`, `item_status.Closure` | `repo`, `number`, the closure and its release | `item_status` | `item_status` |
| `item_list.Listing` | the list read's `items` | `item_list` | `gate`, `walk` |
| `queue.Queue` | the repo's open issues and pull requests, their records, holds and buckets | `queue` | `queue` |
| `walk.Marker`, `walk.Picked`, `walk.Walked`, `walk.NotTaken` | the item a walk read, picked, handed or left, with its tier | `walk` | `gate` |
| `item_status.GoalRef`, `item_status.GoalExplanation` | a goal named by `status --item G-n`, and its conditions | `item_status` | `cli`, `item_status` |
| `item_links.ItemRead` | the item's hand-off step, closing pull requests, body, title | `item_links` | `item_links` |
| `item_links.Links` | `item`, `step`, `blocks`, `closes`, `pulls`, `loops` | `item_status` | `item_status` |
| `link.OpenIssue` | `ref`, `body`, `labels`, `blockers`, `children`, `comments` | `link` | `link` |
| `github.Issue` | `number`, `title`, `body`, `closed_at`, `labels` | `github` | `deprecations_report`, `operate`, `propose`, `upgrades` |
| `github.AuthoredIssue` | an `Issue`, `bot`, `association` | `github` | `area_record` |
| `github.OpenIssue` | `number`, `title`, `labels` of a milestone's open issue | `github` | `milestones` |
| `github.MilestoneIssues` | a milestone's issues, open and closed | `github` | `milestones` |
| `github.SpecIssue` | `number`, `state`, `labels`, author, `body`, `pull` | `github` | `classify` |
| `github.IssueParent` | `number`, `repo`, `state`, `labels` of a sub-issue parent | `github` | `classify` |
| `github.IssueClose` | `number`, close `reason`, `closed_at`, `fixes`, `comments` | `github` | `milestones` |
| `github.ShippedIssue` | `number`, `repo`, `comments` of an issue a release ships | `github` | `github` |
| `github.Closing` | `number`, `here`, `closed_at`, `merge` of an expedite outcome's issue | `github` | `github` |
| `github.IssueComment` | `author`, `bot`, `association`, `created_at`, `body` | `github`, `review_history` | `agent_as_person`, `app_gh`, `milestones`, `review_history`, `veto` |
| `review_history.Incident` | `number`, `title`, `body`, `closed`, `author` of an issue labelled as an incident | `review_history` | `review_history` |
| `github.LabelledItems` | the `numbers` and `total` carrying a label | `github` | `github` |
| `credit.Filed` | `number`, author, `labels` (lowercased), `parent` of an issue a merge closes | `credit` | `github` |
| `label_waits.TextWait` | `number`, `body`, `recorded` blocked-by items of a `text-wait` issue | `label_waits` | `label_waits` |
| `label_waits.LabelWaits` | the repo's `text-wait` and `blocked` items | `label_waits` | `github` |
| `permission_notice.Filed` | `repo`, `number`, `marker`, `open` of a permission notice | `permission_notice` | `permission_notice` |
| `gate.OpenIssues`, `autonomy._Issues` | Protocols: what their module reads of open issues | none | `gate`, `autonomy` |
| `github-issue-triage/chains.Issue` | `ref`, `body`, `pull`, `plan`, `labels` | `chains.py` | `chains.py` |
| `github-issue-triage/chains.Item` | `ref`, `kind` (`Issue`, `PullRequest`, `UNTRUSTED`, `UNREADABLE`), `state`, `holds` | `chains.py` | `chains.py` (`show`) |
| `github-ship-watch/fleet.Item` | `repo`, `kind`, `number`, `holds` (a count) | `fleet.py` | `fleet.py` |
| `github-ship-watch/watch_state.Issue` | `number`, `title`, `body`, `labels`, `closing_prs`, `state_reason` | `watch_state.py` | `watch_state.py` |
| `github-ship-watch/precheck.Newest` | `number`, `updated_at` | `precheck.py` | `precheck.py` |
| `github-ship-watch/metrics.Thread` | `number`, author, `body`, `labels`, `comments` | `metrics.py` | `metrics.py` |
| `product-intake/intake_state.Item` | `number`, `kind` (`issue`, `discussion`, `opportunity`), `state`, `handed`, `held` | `intake_state.py` | `intake_state.py` |
| Dict: `triage_state.py --json` line | `number`, `state`, `note`, `assignees`, `closed`, `teams`, `verdict`, `parent`, `proposal`, `grouped`, `title`, `parked`, `holder` | `triage_state.py` | `status.Issue` |

Writes to an item:

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `app_gh.IssueClose` | `repo`, `number` a `gh issue close` names | `app_gh` | `handoff_close` |
| `app_gh.StatusWrite` | `repo`, `number`, the text of a `--status` write (spec 090) | `app_gh` | `cli` |
| `gate.GhWrite` | the `number` a session's `shipmill gh issue|pr` write names (spec 138) | `gate` | `gate` |

### 1.2 Pull request

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `walk.Pull` | `head` (a `walk.Head`: SHA and check rollup), `updated`, `asked` (labelled `needs-decision`), `conflicting` (GitHub's `mergeable`) | `walk` | `gate`, `history` |
| `walk.Landed` | `number`, `at` of a merge into the default branch | `gate`, `walk` | `gate`, `status_summary` |
| `status.Pull` | `number`, `draft`, `merge` (`mergeStateStatus`), `base`, `ready`, `maintainer` | `status`, `item_status` | `cli`, `item_status` |
| `item_status.PullDetail` | `checks`, `review`, `labels`, `revise` | `cli`, `item_status` | `cli`, `queue`, `status_summary` |
| `item_status.Check` | a check's `name` and `state` | `item_status` | `item_status` |
| `item_links.OpenPull` | `ref`, `title`, `draft`, `merge_state`, `base`, `labels`, `files`, `checks` of a pull request that closes the item | `item_links`, `item_status` | `item_status` |
| `github.PullRequest` | `number`, `head` | `github` | `deprecations_report`, `worktrees` |
| `github.MergedPull` | `number`, `head`, `heads`, `base`, `commits`, `merged` | `github` | `worktrees` |
| `github.PullChange` | `number`, merge `base`, `head`, `files`, `labels` (as GitHub spells them), `body` | `github` | `classify`, `cli`, `earned` |
| `github.ShippedPull` | `number`, `merge`, `merged_at`, `comments`, `closes` | `github` | `veto` |
| `credit.Pull` | `number`, `author`, `title`, `body`, `author_type` | `github` (through `CreditReads`) | `cli`, `github` |
| `credit.Review` | a review's `user`, `state`, `association`, `agent` | `github` | `github` |
| `downstream.Pull` | `number`, `head_sha`, `head_repo`, `repo`, `default_branch` | `downstream` | `downstream` |
| `revert.Reverted` | `number`, `title`, `body`, merge `sha`, `index` on the first-parent path | `revert` | `revert` |
| `review_history.PullText` | `number`, `title`, `body`, `merged`, `author`, `comments` | `review_history` | `review_history` |
| `review_history.OpenPull` | `number`, `title`, `head`, `created`, `author`, `files` | `review_history` | `review_history` |
| `review_record.Request` | the pull request `number`, `head`, `verdict`, `writer` | `cli` | `cli` |
| `app_gh.Merge` | `number` or `selector`, `repo` a merge names | `app_gh` | `cli`, `merge_gate` |
| `cli._Held` | `repo`, `number`, the `[land.window]` queued label | `cli` | `cli` |
| `cli._MergeRecord`, `cli._MergeCredit` | `number`, the `credit.Pull` record, its deciders | `cli` | `cli` |
| `classify.Pulls` | Protocol: what classify reads of a pull request | none | `app_gh`, `cli` |
| `walk.Flight` | the open pull requests in flight by number: `ci`, `landing`, `failing`, `with_person`, `drafts`, `decision`, `conflicting`, and `landed` (spec 048) | `walk` | `gate` |
| `gate.InFlight` | the same fields as `tick.json` keeps them, plus `result` and `handed` | `gate` | `gate` |
| `status.Parked` | the parked pull requests, the people each waits on, and the merges | `status` | `status` |
| `item_links.Closing` | a `pull` and the `issues` it closes | `item_links` | `item_links` |
| `item_status.Fix` | the merged `pull` and `commit` that fixed a closed item | `item_status` | `item_status` |
| `gate.HandedPull` | `number`, `until`, `why`, `waits` of a handed pull request (spec 138) | `gate` | `gate` |
| `github-pr-triage/pr_gate.Gate` | `number`, `state`, `mergeable`, `base`, `head`, `checks`, `draft`, `own`, `files`, `questions`, `parked` | `pr_gate.py` | `pr_gate.py` |
| `github-pr-triage/pr_gate.PullCommit` | `sha`, `sessions` (lowercase), `parents` | `pr_gate.py` | `pr_gate.py` |
| `github-pr-triage/base_red.Candidate` | `sha`, `pull`, `merged_by` of a merge that may have turned the base red | `base_red.py` | `base_red.py`, `watch_state.py` (its JSON) |
| `github-ship-watch/retro.Pull` | `number`, `title`, `url`, `why` | `retro.py` | `retro.py` |

### 1.3 Holder (who takes an open item's next step)

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `triage_states.Holder` | `maintainer`, `agent`, `attention`, `people`, `elsewhere`, `postponed`, `nobody` (spec 094) | `triage_states` (from `STATES`), `status`, `walk` | `item_status`, `status`, `walk`, and through `item_status`'s re-export `queue`, `status_summary` |
| `status_summary.Holder` | `maintainer`, `agent`, `attention`, `nobody` (spec 091) | `status_summary` (`FOLD`) | `status_summary` |
| `status_summary.Split` | each `status_summary.Holder`'s issues and pull requests | `status_summary` | `status_summary` |
| `item_status.Who` | `maintainer`, `agent`, `person`, `event`: who clears a condition, mapped to a `Holder` | `item_status` | `queue`, `status_summary` |
| `item_status.Merger` | `who: Who` (None when unread), `reads`, `zones`, `command`, `error`: who may merge a pull request, the holder of its merge step (spec 104) | `item_status` (`who_merges`, `unread_merge`) | `item_status` (an item's `merge:` line) |
| `item_status.Condition` | `reason`, `who`, `clears`, `held`, `where: Holder`, `step: Step` of one condition that places an item | `item_status` | `queue`, `status_summary` |
| `str` holder of a goal | `maintainer`, `agent`, `projects`, `none` | `intake_state.GoalRow` (None for none), `watch_state.py` (GOAL_STATE text, `none`) | `item_status.GoalState` |
| `str` holder of a project head | the same words as a goal's | `intake_state.ProjectRow` | `moves.Head`, `item_status.HeadState` (neither keeps it) |
| `github-issue-triage/triage_state.StateRow.holder` | a `triage_states.Holder` value, as text | `triage_state.py` | `triage_states` (checked at load, S-127-11) |

### 1.4 State

The triage state of an open issue:

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `github-issue-triage/triage_state.StateRow` | `name`, `tier`, `place`, `row`, `holder`, `step`, `refined`, `fact`, `writer` (spec 127's table, `STATES`) | `triage_state.py` | `triage_states` |
| `triage_states.State` | the same row, with `holder` and `step` typed | `triage_states` (loads the script) | `triage_states` |
| `str` state name | `NEEDS_PR`, `BLOCKED`, ... | `triage_state.py` | `status.Issue.state`, `walk.Waits.state`, `queue` |
| `walk.Waits` | `number`, `state`, `holder`, `step` of an open issue no tier takes (#2486) | `walk` | `walk` |

A watch row, the state of one finding of `watch_state.py`:

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `github-ship-watch/watch_state.Row` | `state`, `subject`, `detail`, `fix`, `heads`, `report_only`, `expedite`, `needs_agent`, `impact`; `json()` folds `report_only` and `needs_agent` into `agent` and prints `expedite` as its own key | `watch_state.py` | `watch_state.py` |
| `status.Row` | `state`, `subject`, `detail`, `agent`, `fix` | `status` (`parse_rows`) | `factory`, `item_status`, `status_summary` |
| `findings.Finding` | `state`, `subject`, `detail`, `agent`, `heads`, `fix`, `expedite`, `impact` | `findings`, `gate`, `walk` | `cli`, `gate`, `history`, `snapshot`, `walk` |
| `github-ship-watch/fleet.Row` | `state`, `subject`, `detail`, `report_only` (from `agent`) | `fleet.py` | `fleet.py` |
| `status.MilestoneRow` | a `MILESTONE_*` row: `state`, `milestone`, `number`, `fix` | `status` | `cli` |
| `doctor.PluginRow` | a `SHIPMILL_VERSION` or `SHIPMILL_OUTDATED` row | `doctor` | `doctor` |

The state of a goal, a project head and a plan (product intake):

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `product-intake/intake_state.GoalRow` | `goal`, `state` (`GOAL_*`), `holder`, `by`, `number` | `intake_state.py` | `watch_state.py` (GOAL_STATE) |
| `item_status.GoalState` | `state`, `holder: str`, `goal`, `number`, `by`, `on` | `item_status` (from the GOAL_STATE row's text) | `item_status` |
| `product-intake/intake_state.ProjectRow` | `number`, `state`, `check`, parts open and closed | `intake_state.py` | `moves.Head`, `item_status.HeadState` |
| `moves.Head` | `number`, `state`, `check` | `moves` | `moves` |
| `item_status.HeadState` | `number`, `state`, `check`, `held`, `checked` | `item_status` | `item_status` |
| `product.Item`, `product.ItemId` | an entry of `docs/product.md`; with prefix G a goal: `id` (G-n), `text`, `measure`, `serves` | `product` | `product` (`product show --json`) |
| `product-intake/intake_state.Goal` | `id`, `text`, `kind`, `state`, `by`, read from `shipmill product show --json`: the script's copy of a goal | `intake_state.py` | `intake_state.py` |

### 1.5 Step

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `triage_states.Step` | the kind of step that clears a condition: `decide`, `accept`, `land`, `build`, `intake`, `triage`, `person` (spec 117) | `triage_states` | `item_status`, `walk`, and `queue`, `status_summary` through `item_status` |
| `step_kind` in JSON | a `triage_states.Step` value of a condition (S-117-3); the `step:` label that once carried it is gone (spec 131, S-131-4) | `item_status.Condition`, `queue.Item` | `status --item --json`, `queue --json` |
| `item_links.Step` | the `text` of the newest trusted hand-off's step, its `date`, `source` (S-088-13) | `item_links` | `item_links` (`step:` line of `status --item`) |

### 1.6 Blocker (what an item waits on)

The forms of a wait are `docs/state-model.md`'s W1 to W15. Their declarations:

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `item_list.Blocker` | `repo`, `number` (None for an unknown line), `closed`, `closed_at`, `source` (`relation` W4 or `line` W1 marked `text-wait`) | `item_list` | `walk`, `queue`, `status_summary` |
| `item_links.Waiter` | `ref`, `bucket`, `waits_on`, `title` of an issue that waits on the item | `item_links` | `queue` |
| `link.OpenIssue.blockers`, `.children` | keys of W4 relations and W5 sub-issues | `link` | `link` |
| `label_waits.TextWait.recorded` | W4 relations of a `text-wait` issue | `label_waits` | `label_waits` |
| `walk.Waited`, `walk.WaitedItem` | a W13 marker's item, and what GitHub says of it | `walk`, `gate` | `gate` |
| `github-issue-triage/chains.Item.holds` | the items it waits on, each with its state | `chains.py` | `chains.py` |
| Dict: `triage_state.py`'s note | `owner/repo#5:open` on a BLOCKED line | `triage_state.py` | `status.Issue.note` |

### 1.7 Hand (an item handed to a session)

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `walk.Hand` | `session`, `at`, `head`, `idle`, `ended`, `errors`, `until`, `waits: Waited`, `wake` | `gate`, `walk` | `gate` |
| `walk.Handed` | `handed.json`: hands by key | `gate`, `walk` | `gate` |
| `walk.End` | how a handed session ended: `ok`, `limit`, `auth`, `error`, ... (spec 089) | `walk`, `claude_pause` | `claude_pause`, `gate`, `history`, `host_pause` |
| `history.Ready` | when a handed subject became ready, and the read that says so (spec 136) | `history` | `history` |
| `github-ship-watch/watch_state.IdleHand` | `session`, `at`, `waits: str`, `wake` of an idle hand of `handed.json` (GATE_IDLE) | `watch_state.py` | `watch_state.py` |
| `gate.HandWhy` | why a handed pull request waits: `retry`, `running`, `idle` (S-138-11) | `gate` | `gate` |
| `history.Wait` | `session`, `subject`, `ready`, `source`, `seconds` from ready to start (spec 136) | `history` | `history` |
| `history.WaitFrom` | which read gave the ready time | `history` | `history` |
| `history.TimedWait`, `history.WaitReport` | the waits of a window | `history` | `history` |
| `walk.ListedMark` | `listed.json`: the last walk that handed nothing from tiers 4 and 6 | `gate`, `walk` | `gate` |

### 1.8 Claim

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `claims.ClaimNumber` | the issue or pull request number | `claims`, `cli` | `cli` |
| `claims.Holder` | `gate <session id>`, or the id `shipmill claim` printed | `claims`, `cli`, `gate` | `cli`, `gate` |
| `claims.Claim` | `number`, `holder`, `until` | `claims`, `cli` | `cli`, `gate`, `walk` |
| `claims.ClaimRead` | `number`, `tip`, `claim` of a claim ref | `claims` | `gate` |
| `claims.Answer` | `outcome`, `number`, `claim` of `shipmill claim` | `claims` | `claims` |
| `claims.ClaimsHub` | Protocol: the git reads and writes claims need | none | `cli`, `gate` |
| `gate.Claimed` | `holder`, `numbers`, `until` a launch wrote (`gate.json`) | `gate` | `gate` |
| `gate.ClaimsOnce` | a tick's claims, read at most once | `gate` | `gate` |

### 1.9 Session

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `review_record.SessionId` | a session id, 1 to 64 letters, digits, dashes, lowercased (S-118) | `review_record` | `cli` |
| `gate.Session` | `id`, `name`, `status`, `state`, as `claude agents --json` lists it | `gate` | `gate` |
| `worktrees.LiveSession` | `name`, `cwd`, from the same listing | `worktrees` | `worktrees` |
| `worktrees.Sessions`, `worktrees.ClaudeSessions` | the listing's Protocol and its reader | `cli` | `cli`, `gate` |
| `gate.SessionStart` | `session`, `at` a tick started it | `gate` | `gate` |
| `gate.LiveSessions` | the sessions that count toward `max_sessions` | `gate` | `gate` |
| `gate.Dead` | a session that ended dead: `session`, `log`, `end`, `credential` | `gate` | `gate` |
| `gate.Wait`, `gate.Waiting` | a blocked session in `waiting.json`, and what a tick did for it | `gate` | `gate` |
| `status_summary.Session` | `session`, `item` of the session the last tick runs | `status_summary` | `status_summary` |
| `history.SessionEnd` | a line of `sessions.jsonl`: `session`, `item`, `launched`, `ended`, `cost_usd`, `touched` | `history` | `gate`, `history_chart` |
| `history.Launched` | `session`, `item`, `at`, `start` of a launch | `history` | `history_chart` |
| `credit.Provenance` | the `session` a merge's commits name and its `origin` (`gate`, `steered`, `hand`) | `credit` | `cli` |
| `str` session id | `walk.Hand.session`, `history.Wait.session`, `claims.Holder` | their modules | their modules |
| `github-pr-triage/pr_gate.PullCommit.sessions` | the `Shipmill-Session` trailers, lowercase | `pr_gate.py` | `pr_gate.py` |
| `github-ship-watch/metrics.Origin` | `number`, `sha`, `origin`, `session` of a merge: the script's copy of `credit.Provenance` | `metrics.py` | `metrics.py` |

### 1.10 Decision (a question to the maintainer, and its answer)

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| The `needs-decision` label and its marker comment | an open question (W9) | sessions, by `needs-decision.md` | `item_list.Listed`, `walk.Pull.asked`, `triage_state.py`, `pr_gate.py`, `app_gh` |
| `answer.Kind` | what an answer answers: `decision`, `goal-plan`, `project`, `opportunity` | `cli`, `moves` | `cli`, `moves` |
| `answer.Request` | `kind`, `number`, `answer`, `by`, `basis` | `cli`, `moves` | `cli`, `moves` |
| `gate.Asked` | an item waiting on a decision, `since` and `waited_hours` | `gate` | `gate` |
| `walk.Questions`, `status.QuestionsRoom` | the `[agents] questions` limit and the items waiting under it (spec 120) | `walk`, `status` | `gate`, `queue` |
| `moves.Request` | `verb`, `number`, `by`, `note` of a maintainer's move | `cli`, `moves` | `cli` |
| `status.Waiting` | the `issues` and `pulls` that wait on a decision, from the NEEDS_DECISION row | `status` | `status` |
| `app_gh.LabelEdit` | an edit that adds or removes `needs-decision` | `app_gh` | `decision_label` |
| `app_gh.DecidedComment` | a comment holding spec 030's decided marker | `app_gh` | `app_gh` |
| `app_gh.RelayComment` | a relay with an answer line | `app_gh` | `app_gh` |
| `github-issue-triage/decisions.Entry` | a `D-n` entry: `number`, `title`, `fields` | `decisions.py` | `decisions.py` |
| `github-ship-watch/metrics.Decided` | a merge's deciders: `number`, `people`, `credited`; the script's copy of what `cli._MergeCredit` and `credit` read | `metrics.py` | `metrics.py` |

### 1.11 Opportunity

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `moves.OpportunityRequest` | `verb` (accept or decline), `number`, `by`, `goal`, `reason` | `cli` | `cli` |
| `product-intake/intake_state.Item` (kind `opportunity`) | `number`, `thumbs`, `members`, `state` | `intake_state.py` | `intake_state.py` |
| `github.Outcome` | an issue labelled `expedite` (spec 070), its class labels and how it and each sub-issue closed | `github` | `github` |
| `github-ship-watch/watch_state.Opportunity` | `number`, `counted`, `milestone`, `due`, `subs`, `outcome` | `watch_state.py` | `watch_state.py` |

### 1.12 Plan

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `product-intake/plans.Plan`, `plans.Item` | a goal's plan: `goal`, `rev`, `items` (`id`, `kind`, `text`, `after`), `milestone` | `plans.py` | `plans.py`, `intake_state.py` |
| `product-intake/intake_state.PlanRow` | `goal`, `state` (`PLAN_*`), `number`, `answer_by` | `intake_state.py` | `watch_state.py` (PLAN_STATE), `item_status` (`PLAN_PART`) |
| `github-ship-watch/watch_state.Plans` | the PLAN rows and their untrusted ones | `watch_state.py` | `watch_state.py` |
| A pull request's `## Plan` section | `Serves:`, `Files:`, `Order:`, `Proof:` (D-34, spec 024) | sessions | `pr_gate.py` |

## Part 2: Where declarations of one concept disagree

Each entry names the declarations, what they disagree on, and a case that reproduces it on
`main`.

### 2.1 A label's spelling

`status.Pull.maintainer`, `walk.py` (`HUMAN_LABEL`, `ROLE_PREFIX`), `credit.Filed.labels` and
`pr_gate.py`'s role check lowercase a label's name before comparing it. `status.Pull.ready`,
`item_list.Listed` (`needs-decision`, `text-wait`), `walk.Pull.asked` and `triage_state.py`
(`needs-decision`) compare it as GitHub spells it. `github.PullChange.labels` keeps GitHub's
spelling on purpose (S-030-23).

Case: `status.read_pulls` given a `gh pr list` answer whose pull request carries the labels
`Role:Maintainer` and `Shipmill-Ready` builds a `status.Pull` with `maintainer` True and `ready`
False. The same pull request labelled `Needs-Decision` reads `asked` False in `walk.Pull`, so the
change check sees no question on it. GitHub keeps the spelling a label was created with, so a
repo whose label was made by hand before setup reads this way.

### 2.2 An item's kind

`item_list.Listed`, `answer.Item` and `github.SpecIssue` carry `pull: bool`. `item_status.Kind`
is an enum of `issue` and `pull`. `chains.Item.kind` is a string that mixes the kind with the
read's trust: `Issue`, `PullRequest`, `UNTRUSTED` (an issue by an untrusted author) or
`UNREADABLE`. `intake_state.Item.kind` is `issue`, `discussion` or `opportunity`, and
`fleet.Item.kind` is its own string.

Case: `chains.py show --trusted-only owner/repo#N` on an issue an untrusted author opened prints
the row `owner/repo#N UNTRUSTED`, the kind put in the row's `state`, while `shipmill status
--item` on the same issue reads kind `issue`: `chains.Item.kind` carries
the trust of the read where every other declaration carries the item's kind.

### 2.3 A holder's vocabulary

Three vocabularies name who holds an item, and a fourth names who holds a goal:

- `triage_states.Holder`, seven values, which `queue` and `status --item` print
- `status_summary.Holder`, four values, folded from the seven by `FOLD` (S-094-13)
- `item_status.Who`, four values (`person`, `event` in place of `people`, `nobody`), mapped to a
  `Holder` by a table in `item_status`
- a goal's holder, a `str`: `intake_state.py` writes `maintainer`, `agent`, `projects` or None,
  `watch_state.py` turns None into `none` in the GOAL_STATE row, and `item_status.GoalState`
  keeps the text and compares it with `"none"` and `"maintainer"`

Cases:

- An issue that waits on an assigned person: `shipmill queue --json` prints `"holder": "people"`, and
  `shipmill status --summary` counts it under "waits on nobody" (the fold is specified, S-094-13,
  but the item has two holders depending on the command)
- A goal with no plan due: `intake_state.py --goals --json` prints `"holder": null`,
  `watch_state.py`'s GOAL_STATE part reads `holder=none`, and `item_status` maps that string to
  `Holder.NOBODY` (#1905); a goal with an accepted plan reads `holder=projects`, a value no
  `Holder` has, and `item_status.GoalState` holds it as text no type checks

### 2.4 A step: a kind or a sentence

`triage_states.Step` is the kind of step that clears a condition (`land`, `build`, ...), which
`item_status.Condition` and `queue.Item` print as `step_kind`. `item_links.Step` is the sentence
of the newest trusted hand-off. Both are an item's "step" in one output.

Case: `shipmill status --item N` on an open issue whose newest trusted hand-off reads "Merge #97;
Run its migration on production" prints `step:    Merge #97; ... (handoff, <date>)`
(`tests/test_status_item.py` pins the line), while its `--json` names the condition's kind as
`step_kind` and the hand-off's sentence as `step`.

### 2.5 An idle hand read twice

`walk.Hand` and `watch_state.IdleHand` both parse an idle hand of `handed.json`. `walk.Hand.waits`
is a `walk.Waited`, and `Hand.due` treats a hand whose waited item closed as one without waits,
due `idle_days` after `at` (S-092-6). `IdleHand.waits` is the item's text, and its GATE_IDLE row
reads no item's state.

Case: an idle hand with `waits` naming an issue that closed: the walk reads it due as one
without waits, while `watch_state.py`'s GATE_IDLE row still says `session <id> wrote nothing on
it; waits on owner/repo#N`.

### 2.6 An item's reference

`item_links.ItemRef` compares a repo with `casefold()`, `link.LinkRef` and `chains.Ref` with
`lower()`, `milestones.IssueRef` writes None for this repo, and `queue.Item`, `IdleHand` and
`status.Issue.note` keep `owner/repo#N` as text. GitHub's repo names are ASCII, so the two
comparisons agree on every name GitHub allows: no case shows them disagreeing. The disagreement
is in the type: a `str` reference reaches `queue`'s JSON and the GATE_IDLE row unparsed, and
`milestones.IssueRef` needs the repo it was read in (`here()`) before it compares with the others.
The launch's brief line (`NEW #774`) is a fourth text form, kept by `gate.Launch` and the history.

### 2.7 A wait's forms

`item_list.Blocker` carries W4 and a W1 line marked `text-wait`; `chains.Item.holds` carries W1,
W4 and W5; `triage_state.py` reads W1, W3, W4 and W5. This is `docs/state-model.md` 2.1, with its
case: an issue held by a W5 parent, or by a W1 line on an issue not labelled `text-wait` (spec 126
reads the line only with the label), on an item in another repo isn't due on the list read when
that item closes.

### 2.8 One JSON line, three readers

`watch_state.Row.json()` writes a row; `status.Row`, `findings.Finding` and `fleet.Row` each
parse a different subset of it, and `fleet.Row` derives `report_only` from `agent`, since the
JSON doesn't carry it. They agree today: no case shows a disagreement. A field added to the row
reaches a reader only when that reader changes. The same holds for `moves.Head` and
`item_status.HeadState`, which both read `intake_state.py --projects`, and for `walk.Flight` and
`gate.InFlight`, the pull requests in flight as the change check reads them and as `tick.json`
keeps them: `walk.Pull.asked` and `.conflicting` carry the same two facts per pull request.

## Part 3: Declarations that only share a name

| Name | Declaration | What it is |
|---|---|---|
| `Holder` | `claims.Holder` | the writer of a claim (`gate <session id>`), not who takes an item's next step (1.3) |
| `Listed` | `plugin.Listed` | an install of the plugin, not an open item |
| `Listed` | `permission_notice.Listed` | a repo of the installation |
| `ListedRepo` | `leaks.ListedRepo` | a repo the private file lists |
| `Item` | `review_history.Item` | one history item a reviewer reads |
| `Item` | `plans.Item` | an item of a goal's plan (1.12), not an issue until it is filed |
| `Step` | `moves.Step`, `moves.StepFailed` | what a maintainer's move writes, and its failure |
| `Step` | `workflows.Step` | a step of a GitHub Actions job |
| `Step` | `app_install.Step` | what one account needs to install the App |
| `Step` | `plugin_clean.Step` | one install `plugin-clean` removes |
| `Step` | `gate.PrecheckStep` | what the pre-check needs |
| `State` | `area_record.State` | an area record's `raised` or `cleared` |
| `State` | `history_chart.State`, `history_chart.Mark`, `history_chart.Segment` | the gate's activity on the history chart |
| `State` | `gate.StateScripts`, `gate.StateRead`, `gate.WatchState` | how the gate runs and reads the state scripts |
| `GateState` | `status.GateState` (an enum: `on`, `off`, ...) and `status_summary.GateState` (a dataclass of the gate line's parts) | the gate's own health: two different things under one name, neither an item's state |
| `State` | `github.DeploymentState`, `github.DeploymentStatus`, `github.RunState` | a deployment's and a workflow run's state |
| `State` | `deprecations_report.StateKind`, `deprecations_report.UpgradeState`, `deprecations_report.Relying` | where a repo stands with an upgrade |
| `State` | `operate.IncidentState`, `operate.Incident`, `operate.CommitIncident`, `operate.Rollback`, `operate.CommitRollback`, `operate.Compared` | an environment's incident and rollback |
| `State` | `land_window.WindowState` | whether a landing window is open |
| `State` | `tick_read.TickSettle` | the tick's read token |
| `Wait` | `milestones.Wait`, `planner.MilestoneWaiting` | what holds a milestone's spec, not an item's blocker |
| `Waiting` | `land.Waiting` | how land waits for PyPI |
| `Decision` | `gate.Decision` | what one tick decided to do |
| `Decision` | `planner.Decision` | a release plan's decision |
| `Decision` | `metrics.Decision` | what spec 109 reads of a merged pull request (its reviews, comments, permissions), not a question to the maintainer |
| `Plan` | `app_create.Plan` | the App to create |
| `Plan` | `planner.Planner`, `verify.Planned` | a release plan, and a planned verification |
| `Check` | `status.Check` | one check of the host's machinery |
| `Run` | `evals.Run` | one run of an eval case |
| `Request` | `moves.CheckRequest`, `moves.CheckIssue` | a project's check issue to file |
| Session-shaped | `sandbox.Where`, `sandbox_grant.Grant` | a sandboxed launch's paths, and its item's grant |
| Number-shaped | `milestones.SpecId`, `spec_open.SpecPath`, `review.RuleId`, `github.OpenMilestone` | a spec, a review rule, a milestone |
| Item-shaped | `review_history.Pack` | a reviewer's pack of history for one pull request |
| Flow | `app_create._Flow`, `app_create.Handler` | the App creation's callback server |
| `holds` | `github-ship-watch/fleet.Item.holds` | a count of items waiting on it, the opposite direction of `chains.Item.holds` |

## Part 4: Fields every item declaration repeats

The declarations in 1.1 and 1.2 repeat a few fields, each with its own type:

| Field | Types today |
|---|---|
| The reference | `ItemRef`, `LinkRef`, `IssueRef`, `chains.Ref`, `Waited`, `int` alone, `owner/repo#N` text |
| The kind | `pull: bool`, `item_status.Kind`, `chains.Item.kind`, `intake_state.Item.kind` |
| Labels | `frozenset[str]`, `tuple[str, ...]`, `tuple[str, ...] | None`, lowercased or not (2.1) |
| A head | `walk.Head`, `str` (`github.PullRequest.head`, `downstream.Pull.head_sha`), `(int, str)` pairs (`findings.Finding.heads`) |
| A state | a triage state name, a watch row state, a `GOAL_*`, `PLAN_*` or project state, all `str` outside `triage_states.State` |
| A session | `SessionId`, `str` |

## Part 5: Proposed order for the domain types module (proposal)

The concepts that disagree today come first, then those declared twice that agree, then those
declared once. Each step is its own spec. A type a script shares with the package goes where
spec 127 put the state table: declared in the script, which the package loads, or declared in
the package with a test that pins the script's copy to it, since a script imports nothing.

1. **Label name** (2.1): one comparison, case-blind as GitHub's own, behind one type every item
   declaration carries; ends the split between `status.Pull.ready` and `.maintainer`
2. **Holder** (2.3): one enum for an item's and a goal's holder, with spec 091's fold as a
   method of it rather than a second enum, and `Who` folded into it or named as a different
   concept; a goal's `projects` and `none` become values or are mapped at the script's boundary
3. **Item kind and reference** (2.2, 2.6): one `ItemRef` (repo, number) with one comparison and a
   kind enum, trust carried apart from the kind; replaces `LinkRef`, `IssueRef`, `chains.Ref`,
   `Waited` and the `owner/repo#N` strings in JSON
4. **Step** (2.4): the kind keeps the name `Step`; the hand-off's sentence gets its own name
5. **Hand** (2.5): one reading of `handed.json`, which GATE_IDLE takes from the gate rather than
   parsing it again
6. **Wait** (2.7): follows `docs/state-model.md` Part 3, whose sources decide what a blocker
   carries
7. **Watch row** (2.8), **project head**: one parser per JSON line
8. **State name**: the triage state as the `triage_states.State` it already is, in place of `str`
   in `status.Issue`, `walk.Waits` and `queue`
9. **Session**: `SessionId` in place of `str` in the gate, the walk and the history
10. **Pull request**: one read of an open pull request's draft, merge state and conflict, in place
    of `walk.Pull`, `status.Pull` and `item_links.OpenPull`'s three
11. **Claim, decision, opportunity, plan**: one declaration each today (or one per side of a
    script boundary); moved as they are

## Part 6: How the class list was checked

Every `class` in `src/shipmill/` whose name names one of the concepts or that carries a
`number`, `holder`, `state` or `step` field appears in this document by its `module.Class`
name, in a row (Part 1) or as a name it only shares (Part 3). The check prints each one that
doesn't, from the repo's root, and prints nothing on this commit:

```python
import ast, pathlib, re

doc = pathlib.Path("docs/domain-inventory.md").read_text(encoding="utf-8")
name = re.compile(r"Item|Issue|Pull|Holder|State|Step|Listed|Hand|Claim|Session|Wait|Blocker|Opportunit")
for path in sorted(pathlib.Path("src/shipmill").glob("*.py")):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ClassDef):
            fields = {s.target.id for s in node.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}
            if (name.search(node.name) or fields & {"number", "holder", "state", "step"}) and f"`{path.stem}.{node.name}`" not in doc:
                print(f"{path.stem}.{node.name}")
```

Run it with `uv run --no-project python -` and the block on standard input. It matched 161
classes on 85d241e0. The selection is wider than the concepts, so Part 3 holds the matches that
are other concepts; a class that models an item, a pull request, a holder, a state or a step
under another name and with none of those fields escapes it. Those are in Part 1 too, found by
reading the classes whose fields name an item, a pull request or a session (`item`, `pulls`,
`issues`, `session`): `walk.Flight`, `gate.InFlight`, `gate.Launch`, `item_links.Closing`,
`status_summary.Split`, `walk.End` and the others there. A later main can add one the filter
misses: the filter is the floor, not the whole list.
