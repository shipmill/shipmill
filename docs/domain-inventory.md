# Domain inventory

shipmill has no list of its domain concepts and where each one is declared, so a foundation
module would either miss a concept or merge two that only share a name (shipmill/shipmill#2647,
part of #2646). This document lists, on `main` as of 2026-12-20 (da72ffa2b, refreshed by #3246
from its first read at 85d241e0 on 2026-12-12), every declaration
of each concept in `src/shipmill/` and in `skills/*/scripts/`, who writes and reads each one,
where two declarations of one concept disagree, with the case that shows it, and the
declarations that only share a name. It then proposes an order for a domain types module, and
its last section, [Layers](#layers), names shipmill's layers and places every module in one
(#2742). [docs/foundation.md](foundation.md) is the short entry to it: what the Foundation is,
where a concept belongs (D-195), and what has moved.

It changes no code and records no decision. Part 5 is a proposal: the module goes through the
spec gate on its own, and any part that departs from a `D-n` entry needs a new entry the
maintainer approves (Q-5).

`docs/state-model.md` (#2337) maps the *facts* (a wait, a state, a start, a hand, a change) and
where each is stored. This document maps the *types* that carry them. Where a disagreement is a
fact stored twice, it points to the entry there instead of repeating it. A command named here
as `shipmill <command>` runs as `uvx shipmill==<plugin version> <command>`, the plugin's release
(D-160).

How to read the tables:

- A declaration is named `folder/module.Class`, by its path below `src/shipmill/`, or a dict shape,
  named by the JSON it is. The flat modules, `scripts/` and `state/` are gone (spec 176): Part 2 keeps
  their names where it says what was inventoried
- The gate's records (the tick, the ticks, the sessions and the handed list) have their types in
  `domain/gate/gate_records.py` and their codec in `store/gate_records.py` since spec 169 (S-169-21)
- The gate's walk is `reconcile/walk.py` since spec 173's slice 14 (#3629), its inputs one `WalkInput`. What
  it goes by is in `domain/gate/`: the tiers' kinds and the order in `walk_order.py`, over the watch's table in
  `watch_tiers.py`; what a hand says of an item in `hands.py`; the list read's choice of tiers, the live
  sessions, and what a walk found (`Pick`, `Live`, `Picked`, `Met`, `Walked`) in `walked.py`
- The listing of `gate --dry-run --walk` and a tick's items are in `domain/gate/listing.py` and
  `domain/gate/tick_items.py` since spec 173's slice 15 (#3630), the listing's text in `views/gate.py`. Below,
  `walk` names the walk with them. What reads the watch's plan rows and the triage read's printed lines is
  `domain/gate/item_status.py`, and what waits on an item is `domain/items/item_links.py`
- The other files a tick leaves for the next one have their types in `domain/gate/walk_records.py` and
  `domain/gate/session_waits.py` and their codecs in `store/walk_records.py`, `store/session_waits.py`
  and `store/gate_snapshot.py` since spec 173 (S-173-12); `gate_files.py` and `snapshot.py` are gone
- A module of `src/shipmill/domain/` is named by its area since spec 170: the base (`errors`,
  `grammar`, `reference`, `author`, `leaks`) at the top level, every other module in
  `domain/marks/`, `domain/items/`, `domain/gate/`, `domain/measures/` or `domain/release/`
  (`domain/measures.py` is `domain/measures/weekly.py`), and a command's own logic in
  `commands/_<owner>/` ([v2-architecture.md](v2-architecture.md) section 2)
- **Carries** lists the fields that make it this concept, not every field
- **Written by** is the modules that construct it; **Read by** the modules that import it or
  name it, besides its own module. Both come from a scan of `src/shipmill/` (the check in Part 6
  says how), corrected by hand where a dict is parsed into the class
- A skill's script is a guard and a command alone, its logic a package module (D-185, spec 148),
  so a script boundary no longer forces a second declaration: a concept declared twice in the
  package is a duplicate to remove, not a boundary to keep

## Part 1: One row per concept

### 1.1 Item (an issue or a pull request, by repo and number)

The reference to an item:

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `domain/reference.ItemRef` | the one reference (spec 153): `repo`, `number`, refused outside `owner/name` and below 1; equality, hash and order by `key`, the repo `casefold()`ed; `parse(text, home)` | `domain/items/chain`, `commands`, `commands/doctor`, `commands/gate`, `domain/items/item_links`, `domain/gate/item_status`, `ops/link`, `domain/release/milestone_goal`, `ops/pool_take`, `commands/status`, `reconcile/walk` | the same |
| `domain/items/kind.Kind` | the one item kind (spec 153): `issue`, `pull`, and `goal` for a goal of the direction (S-161-27) | `domain/items/chain`, `forge/release_reads`, `forge/item_list`, `domain/gate/item_status`, `ops/wait` | the same, and `ops/classify` |
| `str` `owner/repo#N` | the same, as text | `domain/gate/triage_line.TriageIssue.note`, `domain/gate/start_record.Hold.on`, `ops.wait.Wait.on` | their own modules |
| `str` brief line or ref | the item a launch was handed, as its brief names it (`NEW #774`), or `#196`, `owner/repo#12` | `domain/gate/launch.Launch.item`, `domain/gate/gate_records.Running.item`, `domain/gate/gate_records.LastResult.item`, `domain/gate/gate_records.Launched.item`, `domain/gate/gate_records.TickLine.item`, `domain/gate/gate_records.SessionEnd.item`, `veto.Window.item` | `commands/doctor`, `commands/_history/chart`, `domain/release/plan` |

The item as read:

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `domain/items/item.ItemFacts` | one item's facts as GitHub holds them, and nothing derived (spec 158): `ref`, `kind`, `open`, `title`, `updated_at`, `closed_at`, `project`, the relations `waits_on`, `parent`, `children`, `closes`, `labels`, `author`, each comment's `domain/items/item.Remark` (its author, time, `databaseId`, `lastEditedAt`, whether it is shipmill's own, its markers and malformed lines as `domain/marks/codec.parse` reads them, and a hash of each ask a question names, spec 160 S-160-18), its `body` as `domain/items/item.TextFacts`, and a pull request's `domain/items/item.PullFacts` (head, base, draft, merge state, check rollup); `domain/items/item.Item` holds it as `facts` | `reconcile/walk`, `store/cache` | `domain/items/walk.derive`, `store/cache`, `reconcile/walk`, `ops/item_answer` |
| `domain/items/source.Known` | an item's `domain/items/item.ItemFacts` and their `read_at`, the read path's answer (`domain/items/source.ItemSource`, spec 158) | `store/cache` | the readers of `domain/items/source.ItemSource` |
| `domain/items/verdict.VerdictKey`, `domain/items/verdict.StoredVerdict` | a `pr_gate.py` verdict kept for reuse (spec 159): every input its judgment read (`pull`, `head`, `checks`, `updated`, `threads`, `base`, `policy`, `rules`, `args`, `schema`), and the verdict as printed before the land window's step, with its held labels, `last_held_merge` and `judged_at`; kept through `domain/items/verdict.VerdictStore`, the window applied on read by `domain/items/window.queued` | `script pr-gate`, `store/cache` (`verdicts` rows through `store/verdict_row`) | `ops/item_answer` |
| `domain/items/listing.Listed` | `number`, `kind: Kind`, `title`, `updated`, `labels`, `blockers` (spec 123's list read) | `forge/item_list` | `domain/gate/launched`, `domain/gate/listing` |
| `domain.items.thread.Thread` | an item and its comments as a write reads them: `ref`, `kind: Kind`, `open`, `labels`, `title`, `body`, `turns` | `forge.item_hub` | the relays' operations (`ops/`) |
| `domain/gate/triage_line.TriageIssue` | `number`, `state` (a triage state name), `note`, `assignees`, `verdict`, `parent`, `holder` (`watch_facts.Issue` holds the name in the gate area, S-170-9) | `commands/status` from `state triage`'s rows in its process; `item_status.parse_issues` | `store/codec`, `domain/gate/item_status`, `commands/status` |
| `domain/items/listing.Listing` | the list read's `items` | `forge/item_list` | `commands/gate`, `reconcile/walk` |
| `domain/gate/change_check.Marker`, `domain/gate/walked.Picked`, `domain/gate/walked.Walked`, `domain/gate/gate_records.NotTaken` | the item a walk read, picked, handed or left, with its tier | `reconcile/walk` | `commands/gate` |
| `domain/gate/listing.Listed` | the walk's listing: `repo`, `checkout`, `readings`, `places`, `placed`, `next` (S-141-1) | `reconcile/walk` | `commands/gate` |
| `domain.gate.depends.ListedPull` | an open pull request as the change check listed it: `number`, `depends`, `labels`, `assignees` | `forge.open_pulls` | `reconcile.walking`, `domain.gate.decision` |
| `domain.gate.decision.TickDecision` | what v2's tick decided: `action`, `reason` and its parts, `TickFacts`, `TickWalk`, `Handing`, `Checks`, each there as a whole or not at all | `reconcile` | `domain.gate.tick_answer`, `views/gate.py` |
| `domain.gate.launched.TickLaunch` | what a tick's launches came to, as one: the session begun for each item, each `OneLaunch` and `SessionBegun`, and when what each was handed became ready | `reconcile.launching` | `reconcile` |
| `domain.gate.tick_report.TickReport` | the tick whole, as it is recorded and printed: its decision and launches, `TickTold`, `TickBeside`, and what ran after it | `reconcile.recording` | `reconcile.journal`, `domain.gate.tick_journal`, `domain.gate.tick_answer` (`--json`), `views/gate.py` (the lines); no command until spec 173's slice 18 |
| `domain.gate.tick_journal.TickEntry` | a tick's line in `ticks.jsonl`, with `Noted`, a row's kind and numbers and never its text | `reconcile.journal` | `store.tick_journal` |
| `domain.gate.tick_journal.LogResult` | what a session's log says of its last result | `store.tick_journal` | `domain.gate.tick_journal` |
| `domain/gate/tick_items.TickItems` | a tick's records of the open items: `readings`, each `domain/items/walk.Placement` by number, `read_at`, `next` (S-149-10) | `reconcile/walk` | `commands/gate` |
| `commands/status.Facts` | `number`, `kind: Kind`, `open`, `body`, a pull request's `head` and `checks`, as `decision ask` and `triage verdict` read it | `commands` | `commands` |
| `domain/items/item_text.Parent` | a sub-issue parent's own `state` (text), `closed_at`, `milestone`, as the triage read gives it beside its ref (#2922) | `domain/items/item_rules` | `domain/items/item_rules` |
| `domain/items/pool_item.PoolItem` | one open item as the pool review reads it: `ref: ItemRef`, `kind: Kind`, `title`, `body`, `labels`, `parent`, `blockers`, `comments`, `head`, `closes` | `forge/pool_reads` | `domain/items/pool_findings`, `domain/items/pool_held`, `domain/items/pool_settle`, `ops/pool_take` |
| `domain/items/graph.Node` | one item of the item graph (spec 162, D-268): `kind`, `title`, `url`, `labels`, `open`, `state` (text), `holder: Holder`, `ready`, `conditions`, `truncated`, `unread` | `domain/items/graph_build` | `domain/items/graph_build`, `ops/item_answer`, `present` |
| `domain/items/graph.ItemCondition` | one condition that keeps an item where it is (spec 162 section 9): `missing` (a fact), `on: ItemRef \| None`, `who: Holder`; named apart from `holder.Condition`, the status picture's | `domain/items/graph` (`conditions_of`) | `domain/items/graph_build`, `ops/item_answer`, `views/items_show`, `domain/items/status_comment` |
| `domain/items/graph.PullShown`, `domain/items/graph.ClosedShown` | a pull request root's `checks`, `conflicts`, `draft` and `review_missing`, and a closed root's `outcome`, `at` and `by` (spec 162 section 9), in `Detail.pull` and `Detail.closed` beside `Detail.goals` | `ops/item_answer` | `views/items_show` |
| `domain/items/graph.Detail` | the graph root's own fields: `own: Holder`, `step` (the hand-off's sentence, text), `verdict`, a goal's `by`, `facts`, `goals`, `pull`, `closed`; no field of the gate's tick, hand or walk records (D-268) | `domain/items/graph_build`, `ops/item_answer` | `domain/items/graph_build`, `ops/item_answer` |
| `domain/items/graph.ItemGraph` | `items show`'s answer (S-162-2, D-213): `root: ItemRef`, `as_of`, `nodes` by ref, `edges`, `detail` | `domain/items/graph_build`, `present` | `commands`, `domain/items/graph_build`, `ops/item_answer`, `present` |
| `domain/items/source.ItemWrites`, `ops/item_answer.ItemStore`, `domain/items/graph_build.ListedRow` | Protocols: a `domain/items/source.ItemSource` that follows shipmill's own writes (spec 158 section 11), one that drills an item's stored links (spec 161), one row of a kept listing | none (`store/cache` fits the first two) | `ops`, `ops/item_answer`, `commands`, `domain/items/graph_build` |
| `domain/items/item_rules.KnownItems`, `forge.triage_facts.StateReads`, `forge.triage_facts.ReadItems`, `ops/item_answer.ListedOnce` | `domain/items/source.ItemSource`s over facts a reader holds (#2924), over the states of the items holds name and over one triage read (#2923), and the one `items show --fresh` reads through (S-161-40, D-217) | their modules, `commands` | their modules, `commands` |
| `domain.items.triage_rows.OpenRead`, `States`, `RepoFacts`, `OpenRows` | one triage read of the open issues: their nodes and facts, the states their holds name, what the rules read of the repo, and the lines they give (S-169-18) | `commands.state_triage` | `domain.items.triage_rows.OpenRules`, `commands.state_triage` |
| `commands.state_triage.Triage`, `TriageRow`, `Room`, `StateTable`, `Asked` | `state triage`'s result: its `rows` (each field null, or false for a flag, where it doesn't apply), the `room` under `--wip`, its `notes`, and whether a row needs `action`; `--states`' table; and what one read is asked (S-169-19) | `commands.state_triage` | `views.state_triage` |
| `domain.RepoReads` | a repo's reads that are no item's facts: tags, compares, the direction's history, the decided pull requests, the direction and the two logins, each with its `max_age` (S-169-15) | `forge.repo_reads.GitHubRepoReads`, `store.answers.KeptRepoReads` | `domain.items.item_rules.RuleReads` |
| `domain.items.repo_reads.TagDiff` | the files changed in a repo between two tags as the checkout has them, none when it can't say; asked before `RepoReads.compare` and never kept (#3167, D-196) | `host.checkout.TagDiffs` | `domain.items.item_rules.RepoRevisits`, `forge.triage_ahead.RevisitsAhead` |
| `commands/items_show.Sources` | the readers `items show`, `claim N --build` and `progress N --holds` read an item's graph through | `commands/items_show`, `commands` | `commands/items_show`, `commands` |
| `domain/gate/incident.OpenIncident` | an incident issue: `number`, `text`, `opened`, beside `domain.items.area_history.IncidentIssue` | `forge/gate_incidents` | `script pr-gate` |
| `domain/gate/spec_format.BuildIssue` | a spec's build issue: `ref` (text), the `criteria` it builds, its `line` | `domain/gate/spec_format` | `domain/gate/spec_format` |
| `domain/reference.GoalRef` | a goal named by `items show G-n` or an issue's `Serves:` line (moved from `item_status` by spec 158) | `ops/item_answer`, `store/cache` | `commands`, `ops/item_answer`, `store/cache` |
| `domain/items/labelled_issue.LabelledIssue` | `number`, `title`, `body`, `closed_at`, `labels`, `author` | `domain/items/labelled_issue` | `ops/release_proposal`, `policy/upgrade_issue` |
| `domain/release/incident_issue.IncidentIssue` | `number`, `title`, `body`, `closed_at` of an issue with the incident label, open or closed | `forge/operate_gh` | `ops/incident` |
| `domain/items/labelled_issue.AuthoredIssue` | a `LabelledIssue`, `bot`, `association`, `login` | `forge/record_gh` | `ops/area_record` |
| `domain/release/hub_items.OpenIssue` | `number`, `title`, `labels` of a milestone's open issue | `domain/release/` | `reconcile/release_goal` |
| `domain/release/hub_items.MilestoneIssues` | a milestone's issues, open and closed | `domain/release/` | `reconcile/release_goal` |
| `domain/gate/pull_change.SpecIssue` | `number`, `state`, `labels`, author, `body`, `kind: Kind` | `forge/pull_gh` | `ops/spec_approval` |
| `domain/gate/pull_change.IssueParent` | `number`, `repo`, `state`, `labels` of a sub-issue parent | `forge/pull_gh` | `ops/spec_approval` |
| `domain/release/hub_items.IssueClose` | `number`, close `reason`, `closed_at`, `fixes`, `comments` | `domain/release/` | `reconcile/release_goal` |
| `domain/release/hub_items.ShippedIssue` | `number`, `repo`, `comments` of an issue a release ships | `domain/release/` | `forge/release_reads` |
| `domain/release/hub_items.Closing` | `number`, `here`, `closed_at`, `merge` of an expedite outcome's issue | `forge/release_reads` | `forge/release_reads` |
| `domain/release/hub_items.IssueComment` | `author`, `bot`, `association`, `created_at`, `body` | `domain/release/` | `forge/agent_as_person`, `reconcile/release_goal`, `domain/release/veto` |
| `domain.items.area_history.IncidentIssue` | `number`, `title`, `body`, `created`, `closed`, `author` of an issue labelled as an incident | `forge.area_reads` | `domain.items.area_history` |
| `domain/items/repo_labels.LabelledItems` | the `numbers` and `total` carrying a label | `forge/doctor_hub` | `commands/_doctor/label_rows` |
| `domain.items.credit.FiledIssue` | `number`, author, `labels`, `parent` of an issue a merge closes | `forge.credit_reads` | `domain.items.credit`, `commands` |
| `domain.items.permission_item.PermissionItem` | `repo`, `number`, `mark`, `open` of a permission notice | `forge.installation_reads` | `ops.permission_issue` |
| `policy/autonomy._Issues` | Protocols: what their module reads of open issues | none | `commands/gate`, `policy/autonomy` |
| `domain/items/relations.Linkable` | an item as a link reads it: `ref` (`ItemRef`), `kind: Kind`, `open`, `plan`, its own `pair` and `waits` | `forge/relation` | `ops/link`, `ops/wait`, `ops/project_check` |
| `domain/items/chain.ChainItem` | `ref` (`ItemRef`), `kind` (`Kind`, None when unreadable), `trusted` (the read's trust, spec 153), `state`, `holds` | `forge/chain_reads` | `domain/items/chain` |
| `domain/items/chain.ChainRow`, `chain.PathRow` | an item of a chain as `script chains` shows it: `state: ChainState`, `holds`, `waits_on`, `waited_on_by`, `gate`, `cycle`, `held`, `milestones`, `waiting_for: WaitingFor`, `idle_days`; a path's adds `held_in_path` | `domain/items/chain` | `commands.script_chains_*`, `domain/gate/watch_chains` |
| `commands/_script_fleet/waiting.Item` | `repo`, `kind`, `number`, `url`, `title`, `since`, `holds` (a count), `note` | `script fleet queue` | `script fleet queue` |
| `domain/gate/watch_facts.Issue` | `number`, `title`, `body`, `labels`, `closing_prs`, `state_reason` (S-169-29) | `forge/watch_reads`, `domain/gate/watch_facts` | `watch_state.py` |
| `domain.measures.measured.Thread` | `number`, author, `body`, `labels`, `comments` | `script metrics` | `script metrics` |
| `domain.items.intake_rows.Item` | `number`, `kind` (`issue`, `discussion`, `opportunity`), `state`, `handed`, `held` | `domain.items.intake_rows` | `commands.state_intake` |
| `commands.state_intake.Intake`, `IntakeRow`, `PlanShown`, `HeadShown`, `GoalStateShown`, `GoalReportShown`, `InFlight`, `Active`, `Asked`; `commands.product_plans.Plans` | `state intake`'s result: its `rows`, the `plans`, `heads`, `goals` and `reports` asked for, the product's `outcomes` and `projects` in flight, the `overdue` plans, its `notes`, and whether a row needs `action`; what one read is asked; and `product plans`' result, the same with the plans and goals (S-169-26) | `commands.state_intake`, `commands.product_plans` | `views.state_intake`, `views.product_plans` |
| `commands.state_intake.Sources` | the reads of `state intake` that GitHub's intake queries don't answer: triage's room and the retro's goal report | `commands.state_intake` | `commands.state_intake`, `commands.product_plans` |
| Dict: one of `state triage`'s rows as `domain.items.triage_rows` makes it | `number`, `state`, `note`, `assignees`, `closed`, `teams`, `verdict`, `parent`, `proposal`, `grouped`, `title`, `parked`, `holder`, `start` | `domain.items.triage_rows.OpenRules`, from `domain/items/item_rules`; `domain.items.closed_rules` for a closed issue | `domain/gate/triage_line.TriageIssue`; its `domain/gate/start` part `start.hold_of` and `commands/state_watch` (2.9) |

Writes to an item:

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `forge.gh_status.StatusWrite` | `repo`, `number`, the text of a `--status` write (spec 090) | `forge.gh_status` | `commands.gh`, through `ops.progress` |
| `domain.gate.session_command.GhWrite` | the `number` a session's `shipmill gh issue|pr` write names (spec 138) | `domain.gate.session_command` | `domain.gate.session_end` |
| `domain/items/change.ItemClosed` | a close a write made: `ref`, `at`, `actor`, `reason`, from GitHub's answer (S-158-32) | `forge/release_reads` | `forge.gh_route`, `forge/release_reads`, `store/cache` |
| `ops.progress.Progress` | `number`, `text` of a status comment, and the holds to list after it (specs 147 and 171) | `commands.progress`, `commands`, `commands/gate` | `ops.progress` |

### 1.2 Pull request

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `domain/gate/change_check.Pull` | `head` (a `gate_records.Head`: SHA and check rollup), `updated`, `asked` (labelled `needs-decision`), `conflicting` (GitHub's `mergeable`, a `Mergeable`) | `forge/change_check` | `commands/gate`, `commands/history` |
| `domain/gate/gate_records.Landed` | `number`, `at` of a merge into the default branch | `commands/gate`, `reconcile/walk` | `commands/gate` |
| `domain/gate/kept_report.KeptPull` | `number`, `draft`, `merge` (`mergeStateStatus`), `base`, `ready`, `maintainer` | `commands/status` | `commands` |
| `domain/gate/worktrees.BranchPull` | `number`, `head` | `forge/worktree_pulls` | `domain/gate/worktrees` |
| `domain/gate/worktrees.EndedPull` | `number`, `head`, `heads`, `base`, `commits`, `merged` | `forge/worktree_pulls` | `domain/gate/worktrees`, `host/worktrees` |
| `domain/gate/pull_change.PullChange` | `number`, merge `base`, `head`, `files`, `labels` (as GitHub spells them), `body` | `forge/pull_gh` | `ops/classify`, `ops/merge`, `ops/earned_landing` |
| `domain/release/hub_items.ShippedPull` | `number`, `merge`, `merged_at`, `comments`, `closes` | `domain/release/` | `domain/release/veto` |
| `domain.items.credit.Pull` | `number`, `author`, `title`, `body`, `author_type` | `forge.credit_reads` (through `CreditReads`) | `commands`, `domain.items.origin` |
| `domain.items.credit.Review` | a review's `user`, `state`, `association`, `agent` | `forge.credit_reads` | `domain.items.credit` |
| `domain/release/downstream.Pull` | `number`, `head_sha`, `head_repo`, `repo`, `default_branch` | `forge/downstream_library` | `ops/downstream_start`, `ops/downstream_collect` |
| `domain/gate/revert_hub`: `RedHead`, `MergedPull`, `PlacedMerge`, `CompletedIssue` | the red head and its failed checks, a pull request to revert, its merge's place on the first-parent history and whether it is revertable, an issue closed as completed and when | `forge/revert_hub` | `ops.revert_open` |
| `domain.items.area_history.PullText` | `number`, `title`, `body`, `merged`, `author`, `comments` | `forge.area_reads` | `domain.items.area_history` |
| `domain.items.area_history.OpenPull` | `number`, `title`, `head`, `created`, `author`, `files` | `forge.area_reads` | `domain.items.area_history` |
| `ops.review_record.Review` | the pull request `number`, `head`, `verdict`, `writer`, `report`, `findings` | `commands.review_record` | `ops.review_record` |
| `domain.items.merge.Merge`, `domain.items.merge.MergeFlags` | `number` or `selector`, `repo` a merge names; its method, body and body file | `forge.gh_merge` | `ops.merge`, `commands` |
| `ops.merge.Ask` | the merge, its flags, the method and heads its args name, `[agents] merge`, the credit's key, the origin | `commands` | `ops.merge` |
| `ops.merge.Held` | `repo`, `number`, the `[land.window]` queued label | `ops.merge` | `ops.merge` |
| `ops.merge._Record` | `number`, the `domain.items.credit.Pull` record, its reads | `ops.merge` | `ops.merge` |
| `ops/change_zones.Pulls` | Protocol: what classify reads of a pull request | none | `ops.merge`, `commands` |
| `domain/gate/gate_records.Flight` | the open pull requests in flight by number: `ci`, `landing`, `failing`, `with_person`, `drafts`, `decision`, `conflicting`, and `landed` (spec 048) | `reconcile/walk` | `commands/gate` |
| `domain/gate/gate_records.InFlight` | a `Flight` as `tick.json` keeps it, plus `result` and `handed` | `commands/gate` | `commands/gate` |
| `commands/status.Parked` | the parked pull requests, the people each waits on, and the merges | `commands/status` | `commands/status` |
| `domain/gate/gate_records.HandedPull` | `number`, `until`, `why`, `waits` of a handed pull request (spec 138) | `commands/gate` | `commands/gate` |
| `domain/gate/merge_verdict.Gate` | `number`, `state`, `mergeable`, `base`, `head`, `checks`, `draft`, `own`, `files`, `questions`, `parked` | `script pr-gate` | `script pr-gate` |
| `domain/gate/review_facts.PullCommit` | `sha`, `sessions` (lowercase), `parents` | `forge/gate_pulls` | `script pr-gate` |
| `domain/gate/red_base.BlamedMerge` | `sha`, `pull`, `merged_by` of a merge that may have turned the base red | `forge/merge_reads.candidate` | `script base-red`, `state watch`, `revert open` |
| `domain.measures.retro_weeks.PullWhy` | `number`, `title`, `url`, `why` of a refused or reworked pull request | `script retro gather` | `script retro gather` |
| `domain/items/item.MergeState`, `domain/items/item.PullState`, `domain/items/item.PullLink` | a pull request's `mergeStateStatus`, its `state` (`OPEN`, `CLOSED`, `MERGED`), and how it names the issue it links (`WHOLE`, `PART`, #2920) | `store/cache`, `item_facts` | `store/cache`, `item_facts`, `domain/items/item_rules` |
| `domain/items/item.LinkedPull` | one pull request an issue's timeline links: `number`, `state: PullState`, `link`, `spec`, `author`, `draft`, `labels`, `merged_at`, `closed_at` (#2920) | `store/cache`, `item_facts` | `store/cache`, `item_facts` |
| `domain/items/item_rules.Pulls` | what the state rule reads of an issue's pull requests: `linked`, `reverts`, `specs`, `drafts`, `own_drafts`, `merged` (#2920) | `domain/items/item_rules` | `domain.items.triage_context` |
| `start.OpenPull` | an open pull request as the start clauses read it: `number`, head `branch`, `fork`, `asked` | `ops/item_answer`, `reconcile/walk` | `ops/item_answer`, `reconcile/walk` |
| `domain/gate/watch_landing.Queued` | a pull request carrying the land window's queued label: `number`, `title`, `since` | `forge/watch_reads` | `commands/state_watch` |
| `domain.measures.weekly.Rework` | one agent pull request's review `rounds`, `fixes`, `created`, `first_verdict` | `script metrics` | `script metrics` |
| `forge/finding_reads.PullItems` | a pull request's reviews, review comments and conversation, as GraphQL nodes | `commands/script_retro_gather` | `commands/script_retro_gather` |

### 1.3 Holder (who takes an open item's next step)

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `domain/items/holder.Holder` | the one holder (spec 146): `maintainer`, `agent`, `attention`, `people`, `elsewhere`, `postponed`, `nobody` (spec 094), spec 091's fold as `line`; moved from `triage_states`, which imports it | `domain/items/triage_states` (from `domain/items/item_rules.STATES`), `domain/items/item_rules`, `ops/item_answer`, `domain/gate/start`, `commands/status`, `reconcile/walk` | `domain/items/graph_build`, `domain/items/item_rules`, `ops/item_answer`, `domain/gate/start`, `commands/status`, `triage_line`, `domain/items/triage_states`, `reconcile/walk` |
| `domain/items/holder.Who` | `maintainer`, `agent`, `person`, `event`: who clears a condition, mapped to a `Holder` | `domain/items/holder` | `reconcile/walk` (the gate's listing, through `domain/items/item.Item`) |
| `domain/items/holder.Condition` | `reason`, `who`, `clears`, `held`, `where: Holder`, `step: Step` of one condition that places an item | `domain/items/walk` | `reconcile/walk` (the gate's listing, through `domain/items/item.Item`) |
| holder word of a goal | `maintainer`, `agent`, `projects`, `none`, mapped to a `Holder` by `domain/items/holder.GOAL_HOLDER` (spec 152) | `goal_state_rows.GoalRow` (None for none), `watch_state.py` (GOAL_STATE text, `none`) | `domain/items/goal_state.GoalState` (`holder: Holder \| None`) |
| holder word of a project head | its own words, `maintainer`, `agent`, `start`, `agents`, `checker`, `none` (spec 106's table), mapped to a `Holder` by `domain/items/holder.HEAD_HOLDER` (spec 152) | `project_rows.ProjectRow` (`word`, None for none; `holder` is the `Holder`), `watch_state.py` (PROJECT_STATE text, `none`) | `domain/items/intake_shown.HeadShown` (`holder` as text) |
| `domain/items/item_rules.StateRow.holder` | a `domain/items/holder.Holder` value, as text (moved from `triage_state.StateRow` by #3114) | `domain/items/item_rules` | `domain/items/triage_states` (checked at load, S-127-11) |
| `domain/items/walk.Placement` | a reading placed through its chain: `holder: Holder`, `chain`, `root`, `clears`, `blocks` (S-149-3) | `domain/items/walk` | `ops/item_answer`, `reconcile/walk` |
| `domain/items/state.PullRow` | what decides a waiting pull request's holder: its watch `row`, `draft`, `maintainers`, `elsewhere` (S-141-4) | `domain/items/item_rules`, `reconcile/walk` | `domain/items/item_rules`, `reconcile/walk` |
| `start.IssueTake`, `start.PullTake`, `start.GoalTake` | what an issue's, a pull request's and a goal's take reads for the item graph (spec 162 section 3); an issue's `own: Holder`, a goal's `holder: Holder \| None` | `ops/item_answer` | `ops/item_answer` |
| `start.Held.holder` | the holder of a clause that holds a start candidate, a `Holder`; `nobody` with an item in `on` is that item's own (2.10) | `domain/gate/start` | `reconcile/walk` |

### 1.4 State

The triage state of an open issue:

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `domain/items/item_rules.StateRow` | `name`, `tier`, `place`, `row`, `holder`, `step`, `refined`, `fact`, `writer` (spec 127's table, `STATES`; moved from `triage_state.py` by #3114) | `domain/items/item_rules` | `domain/items/triage_states` |
| `domain/items/triage_states.State` | the same row, with `holder` and `step` typed | `domain/items/triage_states` (from `domain/items/item_rules.STATES`) | `domain/items/triage_states` |
| `str` state name | `NEEDS_PR`, `BLOCKED`, ... | `domain/items/item_rules` | `domain/gate/triage_line.TriageIssue.state`, `domain/items/state.Triaged.state`, `domain/items/graph.Node.state` |
| `domain/items/state.Triaged` | an open issue's reading by the state rule from its facts: `state` (text), `note`, `held_by: Holder`, `row`, `tier`, `answer_by` (spec 158, S-160-25) | `domain/items/item_rules`, `domain/items/walk` | `domain/items/item_rules`, `domain/items/readings` |
| `domain/gate/gate_records.Waits` | `number`, `state: StateName`, `holder`, `step` of an open issue no tier takes (#2486) | `reconcile/walk` | `reconcile/walk` |

A watch row, the state of one finding of `watch_state.py`:

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `domain/gate/watch_row.WatchRow` | `state`, `subject`, `detail`, `agent`, `heads`, `fix`, `expedite`, `impact`, `start`, `weighed` (the chain walk ran); `made` builds one from `report_only` and `needs_agent`, `json()` prints it (S-169-28) | `commands/state_watch` | `commands/state_watch`, `commands`, `commands/gate`, `commands/history`, `store/gate_snapshot`, `reconcile/walk` |
| `commands/status.Row` | `domain/gate/watch_row.WatchRow` under status's name since spec 169 slice 20, read in status's process | `state watch` | `commands/factory`, in its process too since slice 22 |
| `commands/_script_fleet/rows.Row` | `state`, `subject`, `detail`, `action` (`WatchRow.action`) | `script fleet report` | `script fleet report` |
| `domain/release/milestone_rows.MilestoneRow` | a `MILESTONE_*` row: `state`, `milestone`, `number`, `fix` | `commands/status` | `commands` |
| `commands/_doctor/plugin_rows.PluginRow` | a `SHIPMILL_VERSION` or `SHIPMILL_OUTDATED` row | `commands/doctor` | `commands/_doctor/plugin_rows` |

The state of a goal, a project head and a plan (product intake):

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `domain.items.goal_state_rows.GoalRow` | `goal`, `state` (`GOAL_*`), `holder`, `by`, `number` | `domain.items.goal_state_rows` | `watch_state.py` (GOAL_STATE) |
| `domain/items/goal_state.GoalState` | `state`, `holder: Holder \| None`, `needs` of a goal, derived from its cached facts (spec 161) | `domain/items/goal_state` (`goal_state`) | `ops/item_answer` |
| `domain.items.project_rows.ProjectRow` | `number`, `state`, `holder`, `check`, parts open and closed | `domain.items.project_rows` | `domain/items/intake_shown.HeadShown` |
| `domain/items/item_rules.Project`, `domain/items/item_rules.Part` | an open issue as a project's head or check issue (`number`, `labels`, `parts`, `pulls`), and one of its sub-issues (`number`, `own`, `open`, `check`, `closed_at`), #2923 | `domain/items/item_rules` | `domain/items/item_rules` |
| `policy.direction.DirectionItem`, `ItemId` | an entry of `docs/product.md`; with prefix G a goal: `id` (G-n), `text`, `measure`, `serves` | `policy.direction` | `policy.direction`, for `product show`, `product ids` and `product check` |
| `domain.items.plan_rows.Goal` | `id`, `text`, `kind`, `state`, `by`, taken from the direction: the intake read's copy of a goal | `commands.state_intake` | `domain.items.plan_rows`, `domain.items.goal_state_rows` |

### 1.5 Step

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `domain/items/step.Step` | the kind of step that clears a condition: `decide`, `accept`, `land`, `build`, `intake`, `triage`, `person` (spec 117); moved from `triage_states`, which imports it | `domain/items/triage_states` | `domain/items/holder`, `domain/items/triage_states`, `reconcile/walk` |
| `domain/marks/thread_marks.HandOffMark` | what a hand-off's pair says: `step` (the sentence, one line of text, not a `domain/items/step.Step`), `waits` (`ItemRef`s), `check` | `thread_marks` | `ops/item_answer` |
| `step_kind` in JSON | a `domain/items/step.Step` value of a condition (S-117-3); the `step:` label that once carried it is gone (spec 131, S-131-4) | `domain/items/holder.Condition`, `domain/items/item.Item` | `gate --dry-run --walk --json` |

### 1.6 Blocker (what an item waits on)

The forms of a wait are `docs/state-model.md`'s W1 to W15. Their declarations:

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `domain/items/link.LinkKind` | the relations of an item's facts, whatever form filled them (spec 158): `waits_on`, `parent`, `child`, `closes`; the first part of Part 5 step 6 (Wait) | `domain/items/change`, `store/cache` (one `links` row per relation) | `store/cache` |
| `domain/items/listing.Blocker` | `repo`, `number` (None for an unknown line), `closed`, `closed_at`, `source` (`relation` W4 or `line` a wait the issue's marks record, from the item cache) | `forge/item_list` | `reconcile/walk`, `domain/gate/start` |
| `domain/items/item.Waiter` | `ref`, `bucket`, `waits_on`, `title` of an issue that waits on the item | `domain/items/item_links` | `reconcile/walk` (the gate's listing, through `domain/items/item.Item`) |
| `domain/gate/gate_records.WaitedItem` | what GitHub says of a W13 marker's item, a `domain/reference.ItemRef` (spec 153) | `reconcile/walk` | `reconcile/walk`, `commands/gate` |
| `domain/items/command_marks.WaitMark` | a waits-on pair: the `item: ItemRef` waited on, and `turn` (a turn behind it in the merge order, which holds nothing) | `command_marks`, `ops/link` | `item_facts`, `ops/link`, `forge/relation` |
| `ops.wait.Wait`, `domain/items/relations.RelationHub` | `shipmill wait`'s request (`number`, `on` as text, `why`, `turn`, spec 147), and the GitHub calls a link needs, which `forge.relation.Relations` makes | `commands/wait`, `forge/relation` | `ops/link`, `ops/wait`, `ops/project_check` |
| `start.Candidate` | an issue the start predicate is asked about: `number` and its start record | `ops/item_answer`, `reconcile/walk` | `ops/item_answer`, `reconcile/walk` |
| `domain/gate/start_record.Hold`, `domain/items/clause.HoldState` | one hold of a start record: `kind: Kind` (blocker, spec, revert, veto, found), `on` (`owner/repo#N` text), `state: HoldState` (open, closed, merged), `until`, `vetoed`, `pr: int` (S-130-11) | `domain/gate/start_record` (`hold_of`) | `domain/gate/start` |
| `domain/gate/start_record.Start` | a candidate's start record, `unheld` (the state it reads without its holds) and its `holds`, one type for the start predicate and the watch (2.9); its words are `domain/items/clause`'s (#3625) | `domain/gate/start_record`, `commands/state_watch` | `domain/gate/start`, `commands/state_watch`, `domain/gate/watch_row` |
| `start.Held` | a clause that holds a candidate: `clause`, `reason`, `clears`, `holder: Holder`, `on: ItemRef` (spec 162 section 3) | `domain/gate/start` | `reconcile/walk` |
| `domain/items/chain.ChainItem.holds` | the items it waits on, each with its state | `forge/chain_reads` | `domain/items/chain` |
| Dict: `triage_state.py`'s note | `owner/repo#5:open` on a BLOCKED line | `triage_state.py` | `domain/gate/triage_line.TriageIssue.note` |

### 1.7 Hand (an item handed to a session)

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `domain/gate/gate_records.Hand` | `session: GateSession`, `at`, `head`, `idle`, `ended`, `errors`, `until`, `waits: ItemRef`, `wake` | `reconcile/walk` | `reconcile/walk`, `commands/gate`, `ops/item_answer`, `commands/state_watch` |
| `domain/gate/gate_records.Handed` | `handed.json`: hands by key; `domain/gate/hands` judges the walk's items by it | `commands/gate`, `reconcile/walk` | `commands/gate` |
| `domain/gate/gate_records.End` | how a handed session ended: `ok`, `limit`, `auth`, `error`, ... (spec 089) | `reconcile/walk` | `domain/gate/credential_pause`, `commands/gate`, `commands/history`, `domain/gate/host_pause`, `store/host_pause`, `store/preflight_pauses` |
| `domain/gate/gate_records.Ready` | when a handed subject became ready, and the read that says so (spec 136) | `domain/gate/launched` | `domain/gate/tick_journal`, `reconcile/launching` |
| `domain/gate/gate_records.HandWhy` | why a handed pull request waits: `retry`, `running`, `idle` (S-138-11) | `commands/gate` | `commands/gate` |
| `start.Hand` | the last tick's hand of an issue its walk reads HANDED or RUNNING: `session` (text), `retry`; a third reading of a hand (2.5) | `ops/item_answer` | `ops/item_answer` |
| `domain/gate/gate_records.Wait` | `session`, `subject`, `ready`, `source`, `seconds` from ready to start (spec 136) | `domain/gate/launched` | `domain/gate/tick_journal`, `reconcile/launching` |
| `domain/gate/gate_records.WaitFrom` | which read gave the ready time | `domain/gate/launched` | `domain/gate/tick_journal`, `reconcile/launching` |
| `domain/gate/gate_history.TimedWait`, `domain/gate/gate_history.WaitReport` | the waits of a window | `commands/history` | `views/history` |
| `domain/gate/walk_records.ListedMark` | `listed.json`: the last walk that handed nothing from tiers 4 and 6 | `commands/gate`, `reconcile/walk` | `commands/gate` |

### 1.8 Claim

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `domain/gate/claim.ClaimNumber` | the issue or pull request number | `ops/claim` | `ops/claim` |
| `domain/gate/claim.Holder` | `gate <session id>`, or the id `shipmill claim` printed | `commands/claim`, `commands/gate` | `ops/claim`, `commands/gate` |
| `domain/gate/claim.Claim` | `number`, `holder`, `until` | `ops/claim` | `commands/gate`, `ops/item_answer`, `domain/gate/start`, `reconcile/walk` |
| `ops/claim.ClaimRead` | `number`, `tip`, `claim` of a claim ref | `ops/claim` | `commands/gate` |
| `ops/claim.Claimed` | `item`, `outcome`, `holder`, `until` of `shipmill claim`, and the `take` read for `--build` | `ops/claim` | `views/claim` |
| `ops/claim.ClaimList` | the `claims` of `shipmill claim --list`, and why the items' states are `unread` | `ops/claim` | `views/claim` |
| `domain/gate/claim_hub.ClaimsHub` | Protocol: the git reads and writes claims need | `forge/claim_refs` | `ops/claim`, `commands`, `commands/gate` |
| `domain/gate/host.SessionTree` | Protocol: what git says of one gate session's worktree, for the rule that keeps or removes it (S-116-12, D-237) | `host/session_tree.GitSessionTree` | `domain/gate/host` |
| `domain/gate/launch.Claimed` | `holder`, `numbers`, `until` a launch wrote (`gate.json`) | `commands/gate` | `commands/gate` |
| `reconcile.claims.TickClaims` | the same in v2's tick | `reconcile.tick` | `reconcile` |

### 1.9 Session

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `domain.items.origin.SessionId` | the `Shipmill-Session` value: a lowercase UUID, or none (spec 119) | `domain.items.origin`, `ops.pull_rules` | `ops.pr_open`, `ops.spec_open`, `ops.revert_open` |
| `domain.gate.session_launch.Session` | `id`, `name`, `status`, `state`, as `claude agents --json` lists it | `host.claude_session` | `commands/gate`, `store.live_sessions` |
| `domain/gate/worktrees.LiveSession` | `name`, `cwd`, from the same listing | `host/worktrees` | `domain/gate/worktrees` |
| `domain/gate/worktrees.OpenSessions`, `host/worktrees.ClaudeSessions` | the listing's Protocol and its reader | `commands`, `commands/worktrees` | `commands`, `commands/gate`, `commands/worktrees` |
| `domain.gate.live_sessions.LiveSessions` | the sessions that count toward `max_sessions` | `store.live_sessions` | `commands/gate` |
| `domain.gate.live_sessions.LiveChecked` | gate.json's other launches, each checked on its own: `live`, `held`, `ended`, `working` | `store.live_sessions` | `commands/gate` |
| `domain.gate.session_state.StillRuns` | a headless session whose process runs: `running`, `stalled`, `reason` | `store.live_sessions` | `commands/gate` |
| `domain.gate.live_sessions.StallStop` | what came of stopping a stalled session: `said`, `first` | `ops.session_stop` | `commands/gate` |
| `domain.gate.launch_preflight.LaunchStop` | a launch a preflight stops: `action`, `reason` | `domain.gate.launch_preflight` | `commands/gate` |
| `domain.gate.launch_preflight.LaunchRefusal`, `.PausedBy` | a refused launch and the gate it was refused for, which decide whether the host pauses | `commands/gate` | `domain.gate.launch_preflight` |
| `domain.gate.session_state.Dead` | a session that ended dead: `session`, `log`, `end`, `credential` | `domain.gate.session_state` | `commands/gate`, `store.session_log` |
| `domain/gate/session_waits.Wait`, `.Waiting` | a blocked session in `waiting.json`, and what a tick did for it | `commands/gate` | `commands/gate` |
| `domain/gate/gate_records.SessionEnd` | a line of `sessions.jsonl`: `session`, `item`, `launched`, `ended`, `cost_usd`, `touched` | `domain/gate/tick_journal` | `commands/history`, `commands/_history/chart`, `commands/gate` |
| `domain/gate/gate_records.Launched` | `session`, `item`, `at`, `start` of a launch | `domain/gate/tick_journal` | `commands/_history/chart` |
| `domain.items.origin.OriginLines` | the `session` a pull request's body and its merge name and their `origin` (`gate`, `steered`, `hand`, and for a merge `unknown`) | `domain.items.origin` | `ops.merge`, `ops.pr_open`, `ops.spec_open`, `ops.revert_open`, `ops.pull_rules` |
| `str` session id | `gate_records.Hand.session`, `start.Hand.session`, `domain/gate/gate_records.Wait.session`, `domain/gate/claim.Holder` | their modules | their modules |
| `domain/gate/review_facts.PullCommit.sessions` | the `Shipmill-Session` trailers, lowercase | `pr_gate.py` | `pr_gate.py` |
| `domain.measures.weekly.OriginMerge` | `number`, `sha`, `origin`, `session` of a merge: the measures' reading of `domain.items.origin.OriginLines` | `script metrics` | `script metrics` |

### 1.10 Decision (a question to the maintainer, and its answer)

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| The `needs-decision` label and its marker comment | an open question (W9) | sessions, by `needs-decision.md` | `domain/items/listing.Listed`, the change check's `Pull.asked`, `triage_state.py`, `pr_gate.py`, `ops.text_write` |
| `ops.relay.Relay` | who a relay names and how it is written: every relay command's one part | the relay commands | `ops/` |
| `domain/gate/session_waits.Asked` | an item waiting on a decision, `since` and `waited_hours` | `commands/gate` | `commands/gate` |
| `domain/gate/walk_records.Questions`, `commands/status.QuestionsRoom` | the `[agents] questions` limit and the items waiting under it (spec 120) | `reconcile/walk`, `commands/status` | `commands/gate` |
| `ops.project_moves.ProjectMove` | `relay`, `verb`, `reason`, `note` of a move of a project's head | the seven `commands/project_*` | `ops.project_moves` |
| `commands/status.Waiting` | the `issues` and `pulls` that wait on a decision, from the NEEDS_DECISION row | `commands/status` | `commands/status` |
| `ops.decision_ask.Ask`, `ops.decision_decide.Decide`, `ops.triage_verdict.Verdict` | `decision ask` (`number`, `to`, `question`, `options`, `recommended`, `zone`, ...), `decision decide` (`number`, `to`, `zone`, `text`, `why`, `not_taken`) and `triage verdict` (`number`, `word`, `plan`, `files`, ...), spec 150; they replaced `DecidedComment` and `RelayComment`, which `ops.text_write` now tests with `domain/marks/question_family.is_decided` and `is_relay` | `commands/decision_ask`, `commands/decision_decide`, `commands/triage_verdict` | `ops/` |
| `ops.decision_note.Note`, `ops.decision_veto.Veto` | `relay` with the `text` and `until` of a note on a decision, or the `text` and `note` of a veto | `commands/decision_note`, `commands/decision_veto` | `ops/` |
| `github-issue-triage/decisions.Entry` | a `D-n` entry: `number`, `title`, `fields` | `decisions.py` | `decisions.py` |
| `domain.measures.weekly.Decided` | a merge's deciders: `people` and its `DecidedMerge` (`number`, `sha`, `credited`); the measures' copy of what `domain.items.credit` reads | `script metrics` | `script metrics` |

### 1.11 Opportunity

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `ops.opportunity_moves.Accept`, `Decline` | `relay` and the `goal` or the `reason`, with a `note` | `commands/opportunity_accept`, `commands/opportunity_decline` | `ops.opportunity_moves` |
| `domain.items.intake_rows.Item` (kind `opportunity`) | `number`, `thumbs`, `members`, `state` | `domain.items.intake_rows` | `commands.state_intake` |
| `domain/release/hub_items.Outcome` | an issue labelled `expedite` (spec 070), its class labels and how it and each sub-issue closed | `forge/release_reads` | `forge/release_reads` |
| `domain/gate/watch_expedite.Opportunity` | `number`, `counted`, `milestone`, `due`, `subs`, `outcome` (S-169-29) | `domain/gate/watch_expedite` | `watch_state.py` |

### 1.12 Plan

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `domain/items/goal_plan.GoalPlan`, `goal_plan.PlanItem` | a goal's plan: `goal`, `rev`, `items` (`id`, `kind`, `text`, `after`), `milestone`, `follows` | `domain/items/goal_plan` | `script plans`, `commands.state_intake` |
| `domain.items.plan_rows.PlanRow` | `goal`, `state` (`PLAN_*`), `number`, `answer_by` | `domain.items.plan_rows` | `watch_state.py` (PLAN_STATE), `domain/gate/item_status` (`PLAN_PART`) |
| `github-ship-watch/watch_state.Plans` | the PLAN rows and their untrusted ones | `watch_state.py` | `watch_state.py` |
| A pull request's `## Plan` section | `Serves:`, `Files:`, `Order:`, `Proof:` (D-34, spec 024) | sessions | `domain.items.pull_plan`, for `pr_gate.py`, `pr open` and `revert open` |
| `domain/items/plan_rule.Open` | an open plan's row, `PLAN_OPEN` or `PLAN_OVERDUE` (`state`), and its answer `day` (S-160-25) | `domain/items/plan_rule` | `domain/items/plan_rule` |
| `forge/goal_plan.Carrier` | the issue carrying a plan item's pair: `number`, `milestone`, `linked` | `forge/goal_plan` | `script plans`, `commands.state_intake` |

### 1.13 Marker (a fact shipmill writes on GitHub for a reader)

| Declaration | Carries | Written by | Read by |
|---|---|---|---|
| `domain/marks/codec.MARKS`, `domain/marks/codec.MarkKind`, `domain/marks/codec.MarkKey`, `domain/marks/codec.KeyType`, `domain/marks/codec.Writer` | the one registry of marker kinds (spec 160): each kind's typed keys, who may write it, its meaning and its visible line's template; append-only, listed in `docs/foundation.md`'s Markers | `domain/marks/codec` | `domain/marks/codec` |
| `domain/marks/codec.Marker`, `domain/marks/codec.MarkSpot`, `domain/marks/codec.Malformed`, `domain/marks/codec.Token`, `domain/marks/codec.CommentRef` | one marker's kind and typed values, where it stood, and a line that breaks the grammar | `domain/marks/codec.parse`, a writer through `Marker.of` | `domain/marks/codec.render` |
| `domain/items/item.TextFacts`, `domain/items/state.owed`, `domain/items/state.bound`, `domain/items/state.read_marks`, `domain/items/state.prose_rule` | a body's or comment's facts without its text, and the rule that holds an item `UNREAD` for a text owed a reading or `MARKER_MALFORMED` for a malformed line of shipmill's own (spec 160, D-198), or `LEGACY` for a text of shipmill's own written before the grammar (`domain/items/item.is_legacy`, `domain/items/state.legacy_rule`, D-199); dormant until the triage read takes it | `domain.items.readings.facts` | `ops.readings` |
| about 90 regexes over `<!-- shipmill` lines in 36 modules | each marker kind's own spelling and parse (spec 160's Problem) | their modules | their modules, until spec 160's build moves them onto `domain/marks/codec` |
| `ops.readings.TextReading` | `readings record`: the item `number`, the text it reads (`of`), `edited`, `keys` (spec 160) | `commands.readings_record` | `ops.readings` |
| `domain.items.texts.ItemTexts` | an item's body and comments with the times a reading binds to, its assignees, and the App's or the person's login (spec 171) | `forge.item_texts` | `ops.readings` |

## Part 2: Where declarations of one concept disagree

Each entry names the declarations, what they disagree on, and a case that reproduces it on
`main`. Each opens with a status line read on `main` at da72ffa2b (2026-12-20, #3246): **closed**
by the spec or pull request that ended the disagreement, or **open** with the declarations that
still disagree, by file and line. A closed entry keeps its text as inventoried before, for the
record.

### 2.1 A label's spelling

**Status: closed** by spec 151 (`status: built`) and spec 148's move of the scripts into the
package: `model.LabelName` (`model.py:642`) and `model.Labels` (`model.py:676`) are the one
comparison, and the moved scripts and `script pr-gate` read labels through them too. The case below no longer reproduces: `status.Pull`'s two labels and the change check's `Pull.asked`
compare through `model.Labels`. No item label's name is lowercased by hand in `src/shipmill/`
(`domain/release/deploy_runner.py` lowercases a runner's labels, another concept).

`status.Pull.maintainer`, `domain/gate/depends.py` (`MAINTAINER_LABELS`), `domain.items.credit.FiledIssue.labels` and
`pr_gate.py`'s role check lowercase a label's name before comparing it. `status.Pull.ready`,
`item_list.Listed` (`needs-decision`), the change check's `Pull.asked` and `triage_state.py`
(`needs-decision`) compare it as GitHub spells it. `pull_change.PullChange.labels` keeps GitHub's
spelling on purpose (S-030-23).

Case: `status.read_pulls` given a `gh pr list` answer whose pull request carries the labels
`Role:Maintainer` and `Shipmill-Ready` builds a `status.Pull` with `maintainer` True and `ready`
False. The same pull request labelled `Needs-Decision` reads `asked` False in the change check's `Pull`, so the
change check sees no question on it. GitHub keeps the spelling a label was created with, so a
repo whose label was made by hand before setup reads this way.

Closed in the package by spec 151 (`docs/specs/151-label-name.md`): `model.LabelName` is the one
comparison of a label's name, its `key` the name lowercased, and every item declaration holds
its labels as `model.Labels`, in GitHub's spelling. The skill scripts' readings close as each
moves into the package (spec 148, S-151-10 to S-151-13).

### 2.2 An item's kind

**Status: closed** by spec 153 (shipmill/shipmill#2757) and shipmill/shipmill#2835:
`model.Kind` (`model.py:86`) is the one kind, which gained `goal` with spec 161 (S-161-27), and
`chain.ChainItem` carries `kind` and `trusted` apart. `intake_rows.Item.kind`
(`domain/items/intake_rows.py`) and `commands/_script_fleet/waiting.Item.kind` name other concepts (a feedback item's kind, a
fleet row's), not an item's kind.

Resolved by spec 153 (shipmill/shipmill#2757) in the package: `model.Kind` is the one item kind,
and every record that said whether an item is a pull request carries `kind: Kind`. Since spec
148 moved `chains.py` into the package (shipmill/shipmill#2771), the chain walk's `Item.kind` is
a `Kind` too, None for an unreadable item, with the read's trust apart from it in
`Item.trusted` (shipmill/shipmill#2835): `show --json` reads `kind` `issue` and `trusted`
false for the case below, its `state` still `UNTRUSTED`. As inventoried before:

`item_list.Listed`, `answer.Item` and `pull_change.SpecIssue` carry `pull: bool`. `item_status.Kind`
is an enum of `issue` and `pull`. `chains.Item.kind` is a string that mixes the kind with the
read's trust: `Issue`, `PullRequest`, `UNTRUSTED` (an issue by an untrusted author) or
`UNREADABLE`. `intake_state.Item.kind` is `issue`, `discussion` or `opportunity`, and
`fleet.Item.kind` is its own string.

Case: `chains.py show --trusted-only owner/repo#N` on an issue an untrusted author opened prints
the row `owner/repo#N UNTRUSTED`, the kind put in the row's `state`, while `shipmill status
--item` on the same issue reads kind `issue`: `chains.Item.kind` carries
the trust of the read where every other declaration carries the item's kind.

### 2.3 A holder's vocabulary

**Status: closed** by specs 146, 152 and 161: `model.Holder` (`model.py:32`) is the one holder,
spec 091's fold its `line` (`model.py:44`), and a goal's and a project head's words map to it at
the script's boundary (`model.GOAL_HOLDER`, `model.HEAD_HOLDER`, `model.py:53`, `:62`).
`model.Who` (`model.py:92`) stays as its own concept, who clears a condition, mapped to a holder
by one table (`model.WHO_HOLDER`); Part 5 step 2 allowed either. Left over, not a disagreement:
the state table's row keeps its holder as text (`item_rules.StateRow.holder: str`,
`item_rules.py:2501`, and `item_rules.held_by` returns `str`, `item_rules.py:2760`), typed only
when `triage_states` loads it; since #3114 the table lives in the package, so the text is no
longer a script boundary (Part 5 step 8).

Since spec 146 (#2648) `model.Holder` is the one item holder, with spec 091's fold as its `line`:
`status_summary.Holder` and `FOLD` are gone. Since spec 161 (#3048) `queue`, `status --summary`,
`status --item` and `item_status.GoalState` are gone too, `model.GoalState` taking its place; the
lists below are as inventoried before. Since spec 152 (#2756) a goal's and a project
head's holder are a `Holder` too, read from the scripts' words through `model.GOAL_HOLDER` and
`model.HEAD_HOLDER`: the goal case below is done.

Three vocabularies name who holds an item, and a fourth names who holds a goal:

- `triage_states.Holder`, seven values, which `queue` and `status --item` print
- `status_summary.Holder`, four values, folded from the seven by `FOLD` (S-094-13)
- `item_status.Who`, four values (`person`, `event` in place of `people`, `nobody`), mapped to a
  `Holder` by a table in `item_status`
- a goal's holder, a `str`: `state intake` writes `maintainer`, `agent`, `projects` or None,
  `watch_state.py` turns None into `none` in the GOAL_STATE row, and `item_status.GoalState`
  keeps the text and compares it with `"none"` and `"maintainer"`

Cases:

- An issue that waits on an assigned person: `shipmill queue --json` prints `"holder": "people"`, and
  `shipmill status --summary` counts it under "waits on nobody" (the fold is specified, S-094-13,
  but the item has two holders depending on the command)
- A goal with no plan due: `state intake --goals` prints `"holder": null`,
  `watch_state.py`'s GOAL_STATE part reads `holder=none`, and `item_status` maps that string to
  `Holder.NOBODY` (#1905); a goal with an accepted plan reads `holder=projects`, a value no
  `Holder` has, and `item_status.GoalState` holds it as text no type checks. Done by spec 152:
  `model.GOAL_HOLDER` reads `none` as `Holder.NOBODY` and `projects` as `Holder.AGENT`, and a
  word it lacks is refused

### 2.4 A step: a kind or a sentence

**Status: closed** by specs 161 and 162 (D-213): `status --item` and `item_links.Step` are gone,
and the one answer, `items show N`, keeps the two apart: the kind as `step_kind`
(`model.py:168`, `:363`), the hand-off's sentence as the graph's `detail.step`
(`model.Detail.step`, `model.py:3258`), read from the hand-off marker
(`thread_marks.HandOffMark.step`, `thread_marks.py:101`). The sentence still carries the field
name `step` beside the `Step` kind (Part 5 step 4).

Since spec 161 (#3048) `item_links.Step` and `status --item` are gone, and since spec 162
(D-213) `items show N` answers with the item graph: it carries the hand-off's sentence as
`detail.step`, text, and what keeps the root where it is as its `conditions`, each what is
`missing`, the item it is `on` and `who` clears it (section 1 of spec 162 maps each old field to its
place, section 9 and D-268 what replaced its take and `needs`). As inventoried before:

`triage_states.Step` is the kind of step that clears a condition (`land`, `build`, ...), which
`item_status.Condition` and `queue.Item` print as `step_kind`. `item_links.Step` is the sentence
of the newest trusted hand-off. Both are an item's "step" in one output.

Case: `shipmill status --item N` on an open issue whose newest trusted hand-off reads "Merge #97;
Run its migration on production" prints `step:    Merge #97; ... (handoff, <date>)`
(`tests/test_status_item.py` pins the line), while its `--json` names the condition's kind as
`step_kind` and the hand-off's sentence as `step`.

### 2.5 An idle hand read twice

**Status: partly closed.** The watch reads `handed.json` into the gate's `Hand` through the gate's
reader, `store/gate_records.hand_of`, and `watch.IdleHand` is gone (S-169-28). `Hand.waits` is a
`model.ItemRef` (spec 153), and `Hand.due` treats a hand whose waited item closed as one without
waits, due `idle_days` after `at` (S-092-6); the watch's GATE_IDLE row still reads no item's
state. The case below reproduces as written.

Case: an idle hand with `waits` naming an issue that closed: the walk reads it due as one
without waits, while `watch_state.py`'s GATE_IDLE row still says `session <id> wrote nothing on
it; waits on owner/repo#N`.

### 2.6 An item's reference

**Status: closed in the package** by spec 153 and shipmill/shipmill#2835: `model.ItemRef`
(`model.py:256` its `key`, the repo `casefold()`ed). **Open** for the text forms the type never
reached: the launch's brief line (`gate.Launch.item`, `gate.Running.item`, `gate.LastResult.item`,
`history.Launched.item`, `history.TickLine.item`, `history.SessionEnd.item`, all but
`gate.Launch` in `domain/gate/gate_records.py`), `domain/release/veto.Window.item` and `domain/gate/triage_line.TriageIssue.note`
(`triage_line.py:24`, moved from `status.Issue` by #3178). The chain walk's row order lowercases a
repo's owner and name with `lower()` (`place`, `domain/items/chain.py`) where `ItemRef` uses
`casefold()`; they agree on every name GitHub allows, as below.

Resolved by spec 153 (shipmill/shipmill#2757) in the package: `model.ItemRef` is the one
reference, with one comparison (`key`, the repo `casefold()`ed); `link.LinkRef`,
`milestones.IssueRef`, `walk.Waited` and `pool.Ref` are gone, and `queue`'s record held its
`waits_on` and `parent` as `ItemRef`s, printed as the same text, until spec 161 dropped `queue`.
`chains.Ref` is gone too: since spec 148's move (shipmill/shipmill#2771) the chain walk reads `ItemRef` (shipmill/shipmill#2835). As inventoried
before:

`item_links.ItemRef` compares a repo with `casefold()`, `link.LinkRef` and `chains.Ref` with
`lower()`, `milestones.IssueRef` writes None for this repo, and `queue.Item` and
`status.Issue.note` keep `owner/repo#N` as text. GitHub's repo names are ASCII, so the two
comparisons agree on every name GitHub allows: no case shows them disagreeing. The disagreement
is in the type: a `str` reference reaches `queue`'s JSON unparsed, and
`milestones.IssueRef` needs the repo it was read in (`here()`) before it compares with the others.
The launch's brief line (`NEW #774`) is a fourth text form, kept by `gate.Launch` and the history.

### 2.7 A wait's forms

**Status: open**, as `docs/state-model.md` 2.1. Spec 158 gave the facts one relation,
`model.LinkKind.WAITS_ON` (`model.py:782`), filled from a blocked-by relation, a `Depends on` line
and a hold, but the list read still carries a W4 relation and an issue's recorded wait alone
(`item_list.Source`), so the case below reproduces.

`item_list.Blocker` carries W4 and a recorded wait; `chains.Item.holds` carries W1,
W4 and W5; `triage_state.py` reads W1, W3, W4 and W5. This is `docs/state-model.md` 2.1, with its
case: an issue held by a W5 parent on an item in another repo isn't due on the list read when that
item closes. A recorded wait is read whatever the issue's labels (D-242).

### 2.8 One JSON line, three readers

**Status: partly closed.** The gate's `findings.Finding` is gone: it walks the watch's own row,
`domain/gate/watch_row.WatchRow` (S-169-28), and the fleet's report asks a `WatchRow` whether a row needs action
(S-169-32). `status.Row` (`status.py:293`) still parses its subset of the line, and `InFlight` extends
`Flight` (both in `domain/gate/gate_records.py`) since spec 173's slice 16, so the flight facts have one type. The project head's pair closed with spec 171: the
project commands take `domain/items/intake_shown.HeadShown` as an object, and no JSON line is parsed.

As inventoried before: `WatchRow.json()` writes a row; `status.Row` and `fleet.Row` each
parse a different subset of it, and `fleet.Row` derives `report_only` from `agent`, since the
JSON doesn't carry it. They agree today: no case shows a disagreement. A field added to the row
reaches a reader only when that reader changes. The same held for `moves.Head` (gone with
spec 171) and `item_status.HeadState` (gone with `status --item`, spec 161), which both read
`state intake --projects`, and for `Flight` and
`InFlight` until spec 173's slice 16. The change check's `Pull.asked` and `.conflicting` carry the same two facts per pull request.

### 2.9 A start record's hold, parsed twice

**Status: resolved** by #3625. `domain/gate/start_record.start_of` is the one parse of a start record
into `Start` and its `Hold`s: the watch, the gate, `status` and `items show` read a record there. Its
vocabularies, `Kind`, `HoldState` and `UNHELD`, are declared once, in `domain/items/clause.py`, and
`domain/items/item_rules.py`, which writes the records, names them from there.

### 2.10 A start clause's holder: a holder word or an item

**Status: resolved** by #3625. `start.Held.holder` is a `Holder`. A blocker, spec or revert on an item of
the same repo reads `nobody` with the item in `Held.on`, and the walk takes the item from there; on another
repo's item it reads `elsewhere`.

### 2.11 Two session ids

**Status: resolved** by #3527. `review_record.SessionId` is gone: the id a review's writer goes by, 1 to
64 letters, digits and dashes, lowercased (S-118), is checked where `review record` takes it, by
`domain.grammar.REVIEW_WRITER`. `domain.items.origin.SessionId`, a lowercase UUID or none (spec 119), is
the one type of a `Shipmill-Session` value. The id the gate records is `domain.gate.gate_session.GateSession`,
any text, since an interactive session's id is no UUID (spec 173).

## Part 3: Declarations that only share a name

| Name | Declaration | What it is |
|---|---|---|
| `Holder` | `domain/gate/claim.Holder` (moved from `domain/gate/claim.Holder`) | the writer of a claim (`gate <session id>`), not `domain/items/holder.Holder`, who takes an item's next step (1.3) |
| `ListedRepo` | `domain.leaks.ListedRepo` | a repo the private file lists |
| `Item` | `domain.items.area_history`'s `Revert`, `SettledDecision`, `Incident`, `OpenPullRequest` | one history item a reviewer reads |
| `PlanItem` | `goal_plan.PlanItem` | an item of a goal's plan (1.12), not an issue until it is filed |
| `Step` | `ops.relay.Step` | a write a relay makes after its comment: how a dry run says it, and the write |
| `Step` | `workflows.Step` | a step of a GitHub Actions job |
| `Step` | `domain/gate/app_coverage.Step` | what one account needs to install the App |
| `Step` | `domain.gate.plugin_clean.Step` | one install `plugin-clean` removes |
| `Step` | `reconcile/precheck.Prechecked` | what the pre-check decided |
| `State` | `commands/_state_setup/row.State` | an area record's `raised` or `cleared` |
| `State` | `commands/_history/chart.State`, `commands/_history/chart.Mark`, `commands/_history/chart.Segment` | the gate's activity on the history chart |
| `State` | `domain.gate.prompt.StateScripts`, `reconcile/state_read.StateRead`, `reconcile/state_read.WatchState` | how the gate runs and reads the state scripts |
| `GateState` | `ops/host_checks.GateState` (an enum: `on`, `off`, ...) | the gate's own health, not an item's state |
| `State` | `domain/release/deployment.DeploymentState`, `domain/release/deployment.DeploymentStatus`, `domain/release/workflow_run.RunState` | a deployment's and a workflow run's state |
| `State` | `domain/release/release_marks.IncidentState`, `domain/release/release_marks.IncidentMark` (the state moved from `operate` with spec 160), `domain/release/incident_issue.Incident`, `domain/release/incident_issue.CommitIncident`, `ops/rollback.Rollback`, `ops/rollback.CommitRollback`, `ops/compare_incident.Compared` | an environment's incident and rollback |
| `State` | `policy.land_window.WindowState` | whether a landing window is open |
| `State` | `forge/tick_read.TickSettle` | the tick's read token |
| `Wait` | `domain/release/milestone_goal.SpecWait`, `domain/release/plan.MilestoneWaiting` | what holds a milestone's spec, not an item's blocker |
| `Waiting` | `publish_wait.Waiting` | how land waits for PyPI |
| `Decision` | `gate.Decision` | what one tick decided to do |
| `Decision` | `domain/release/plan.Decision` | a release plan's decision |
| `Decision` | `domain.measures.measured.Decision` | what spec 109 reads of a merged pull request (its reviews, comments, permissions), not a question to the maintainer |
| `Plan` | `domain/gate/app_plan.Plan` | the App to create |
| `Plan` | `reconcile/release_plan.Planner`, `domain.gate.verified.Planned` | a release plan, and a planned verification |
| `Check` | `ops/host_checks.Check` | one check of the host's machinery |
| `Request` | `ops.project_check.Check` | a project's check issue to file |
| Session-shaped | `host.sandbox.Where`, `host.sandbox_grant.Grant` | a sandboxed launch's paths, and its item's grant |
| Number-shaped | `domain/release/milestone_goal.SpecId`, `domain.gate.spec_file.SpecPath`, `policy/rubric.RuleId`, `domain/release/hub_items.OpenMilestone` | a spec, a review rule, a milestone |
| Item-shaped | `commands.review_history.ReviewHistory` | a reviewer's pack of history for one pull request |
| Flow | `host/app_flow._Flow`, `host/app_flow._handler` | the App creation's callback server |
| `holds` | `commands/_script_fleet/waiting.Item.holds` | a count of items waiting on it, the opposite direction of `chain.ChainItem.holds` |
| `Handed` | `domain/items/state.Handed` | an issue handed to its assignees (spec 017): `people`, `at`; not `gate_records.Handed` (`handed.json`) |
| `State` | `ops/limit_report.LimitReport` | what a limit end's report writes through; its `state` is the gate's state folder |
| `State` | `domain/gate/watch_operate.Status` | a deployment's status, beside `domain/release/deployment.DeploymentStatus` |
| `State` | `domain/gate/red_base.BaseState`, `domain/gate/red_base.Ran` | the default branch's check reading (BASE_RED) and a check's newest run on one commit, not an item's state |
| `State` | `commands/_state_setup/row.Row` | a setup check's row: `state`, `detail`, `warning` |
| `Wait` | `commands/state_watch.PypiWait` | the pinned shipmill isn't on PyPI yet (#597), like `publish_wait.Waiting` |
| `Step` | `commands/_script_fleet/steps.RepoError` | a fleet repo whose read failed, and the `step` that failed |
| Number-shaped | `domain/gate/spec_format.Spec`, `domain/gate/spec_format.Criterion` | a spec file and one of its criteria (`S-NNN-n`) |
| Item-shaped | `domain/items/pool_record.PoolRecord` | the pool review's record issue as read, shipmill's own store, not an item's facts |

## Part 4: Fields every item declaration repeats

The declarations in 1.1 and 1.2 repeat a few fields, each with its own type:

| Field | Types today |
|---|---|
| The reference | `domain/reference.ItemRef` (spec 153); what remains: the brief line text of `domain/gate/launch.Launch` and the history, and the records that carry a `repo` and a `number` among other fields (`pull_change.IssueParent`, `permission_item.PermissionItem`), `int` alone |
| The kind | `domain/items/kind.Kind` (spec 153); what remains: `intake_rows.Item.kind`, another concept |
| Labels | `domain/items/label.Labels` (`model.Labels \| None` where they can't be read), compared through `domain/items/label.LabelName` (2.1, spec 151); `pull_change.PullChange.labels` stays `tuple[str, ...]` (S-030-23), and so does `domain/items/graph.Node.labels`, the item graph's (spec 162), which nothing compares |
| A head | `gate_records.Head`, `str` (`github.PullRequest.head`, `domain/release/downstream.Pull.head_sha`), `(int, str)` pairs (`WatchRow.heads`) |
| A state | a triage state name, a watch row state, a `GOAL_*`, `PLAN_*` or project state, all `str` outside `domain/items/triage_states.State` |
| A session | `domain.items.origin.SessionId`, `domain.gate.gate_session.GateSession`, `str` (2.11) |

## Part 5: Proposed order for the domain types module (proposal)

The concepts that disagree today come first, then those declared twice that agree, then those
declared once. Each step is its own spec. Each step's status, read on `main` at da72ffa2b
(2026-12-20, #3246), says whether it is **done**, **partly done** (with what is left) or **not
started**; what is left is what phase 4.0's spec for `domain/` reads
(its findings pointed here). A type a script shares with the package
goes where spec 127 put the state table: declared in the script, which the package loads, or
declared in the package with a test that pins the script's copy to it, since a script imports
nothing.

1. **Label name** (2.1, spec 151): one comparison, case-blind as GitHub's own, behind one type
   every item declaration carries; ends the split between `domain/gate/kept_report.KeptPull.ready` and `.maintainer`.
   **Done** (spec 151, `domain/items/label.LabelName`, `domain/items/label.Labels`)
2. **Holder** (2.3): one enum for an item's and a goal's holder, with spec 091's fold as a
   method of it rather than a second enum, and `Who` folded into it or named as a different
   concept; a goal's `projects` and `none` become values or are mapped at the script's boundary.
   **Done** (specs 146, 152, 161: `domain/items/holder.Holder`, `Who` a concept of its own mapped by
   `domain/items/holder.WHO_HOLDER`, the words mapped by `GOAL_HOLDER` and `HEAD_HOLDER`); the state table's
   holder as text goes with step 8
3. **Item kind and reference** (2.2, 2.6): one `ItemRef` (repo, number) with one comparison and a
   kind enum, trust carried apart from the kind; replaces `LinkRef`, `IssueRef`, `domain/items/item_text.Ref`,
   `Waited` and the `owner/repo#N` strings in JSON. **Partly done**: `domain/reference.ItemRef` and
   `domain/items/kind.Kind` (spec 153, #2835) replaced every type named here; left are the text forms of 2.6
   (the brief line in `domain/gate/launch.Launch`, `domain/gate/gate_records.Running`, `domain/gate/gate_records.LastResult` and the history,
   `veto.Window.item`, `domain/gate/triage_line.TriageIssue.note`)
4. **Step** (2.4): the kind keeps the name `Step`; the hand-off's sentence gets its own name.
   **Partly done**: the kind is `domain/items/step.Step` and `items show` keeps the two apart (specs 161,
   162); the sentence is still a field named `step` (`domain/items/graph.Detail.step`,
   `domain/marks/thread_marks.HandOffMark.step`)
5. **Hand** (2.5): one reading of `handed.json`, which GATE_IDLE takes from the gate rather than
   parsing it again. **Partly done**: `watch.IdleHand` is gone, and the watch
   reads the file through the gate's own reader, `store/gate_records.hand_of` (S-169-28); its
   GATE_IDLE row still reads no waited item's state (2.5)
6. **Wait** (2.7): follows `docs/state-model.md` Part 3, whose sources decide what a blocker
   carries. Its first part landed with spec 158: `domain/items/link.LinkKind`, the relations an item's
   facts carry, whatever form filled them. **Partly done**: the facts' relation is one
   (`LinkKind.WAITS_ON`); the list read's `domain/items/listing.Blocker` still carries W4 and a recorded
   wait alone (2.7)
7. **Watch row** (2.8), **project head**: one parser per JSON line. **Partly done**: the project
   head is read as `HeadShown`, with no JSON line (spec 171); the gate walks the watch's own
   row (S-169-28), and `status` reads it in its process (spec 169 slice 20; `commands/status.Row` is
   `WatchRow`), as `factory` does (slice 22); `InFlight` extends `Flight` (spec 173, slice 16)
8. **State name**: the triage state as the `domain/items/triage_states.State` it already is, in place of `str`
   in `commands/status.Issue` and `domain/gate/gate_records.Waits`. **Partly done**: `gate_records.Waits.state` and
   `triage_states.State.name` are a `StateName` (#3629). **Left**: `domain/gate/triage_line.TriageIssue.state` (moved from
   `commands/status.Issue`), `domain/items/item_rules.StateRow.holder` and `domain/items/graph.Node.state` are
   `str`
9. **Session**: `SessionId` in place of `str` in the gate, the walk and the history.
   **Partly done**: `GateSession` (2.11) types what a tick did for a blocked session, `denied.json`, `last-result.json` and
   `sandbox-read.json` since spec 173; `gate_records.Hand.session`,
   `start.Hand.session` and the history's records are `str` (`domain/items/graph.Detail.session` went
   with the gate's walk reading in `items show`'s answer, spec 162 section 9)
10. **Pull request**: one read of an open pull request's draft, merge state and conflict, in place
    of the change check's `Pull` and `domain/gate/kept_report.KeptPull`'s two. **Partly done**: spec 158's `domain/items/item.PullFacts`
    holds a pull request's draft, merge state (`domain/items/item.MergeState`) and check rollup as the cache
    reads them; `domain/gate/kept_report.KeptPull` takes the same `MergeState` (spec 169 slice 20), and `Pull` of
    `domain/gate/change_check.py` and `domain/gate/kept_report.KeptPull` keep their own reads, of GitHub's `mergeable` and
    of its `mergeStateStatus`: a draft that conflicts reads DRAFT in the second
11. **Claim, decision, opportunity, plan**: one declaration each today (or one per side of a
    script boundary); moved as they are. **Partly done**: the claim's types moved into
    `claim_lease` (#3178); the decision's, opportunity's and plan's are where Part 1 finds them
12. **Start record** (2.9): one start record and one parse of it, read by the start predicate
    and the watch alike, with one copy of its vocabularies. **Done** (#3625)

## Part 6: How the class list was checked

Every `class` in `src/shipmill/`, its `scripts/` and `state/` folders included, whose name names
one of the concepts or that carries a `number`, `holder`, `state` or `step` field appears in this
document, in a row (Part 1) or as a name it only shares (Part 3): by its `module.Class` name, its
`folder/module.Class` name, or, for a skill script's class, the `skill/script.Class` name it was
first inventoried under. The check prints each one that doesn't, from the repo's root, and prints
nothing on this commit:

```python
import ast, pathlib, re

doc = pathlib.Path("docs/domain-inventory.md").read_text(encoding="utf-8")
name = re.compile(r"Item|Issue|Pull|Holder|State|Step|Listed|Hand|Claim|Session|Wait|Blocker|Opportunit")
for path in sorted(pathlib.Path("src/shipmill").rglob("*.py")):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ClassDef):
            fields = {s.target.id for s in node.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}
            named = re.search(rf"[`/]{re.escape(path.stem)}(_state)?\.{node.name}`", doc)
            if (name.search(node.name) or fields & {"number", "holder", "state", "step"}) and not named:
                print(f"{path.relative_to('src/shipmill').with_suffix('')}.{node.name}")
```

Run it with `uv run --no-project python -` and the block on standard input. It matched 161
classes in `src/shipmill/*.py` on 85d241e0, and 241 across `src/shipmill/` with its two folders on
da72ffa2b (#3246), when spec 148 had moved the scripts' logic there. The selection is wider than
the concepts, so Part 3 holds the matches that are other concepts; a class that models an item, a
pull request, a holder, a state or a step under another name and with none of those fields
escapes it. Those are in Part 1 too, found by reading the classes whose fields name an item, a
pull request or a session (`item`, `pulls`, `issues`, `session`): `walk.Flight`, `gate.InFlight`,
`gate.Launch`, `gate_records.End` and the others there. A later main can add one the filter misses:
the filter is the floor, not the whole list.

## Layers

shipmill has no written map of its own layers, so a change can't say which layer it belongs to
(#2742, part of #2646). This section names four layers, states the rule between them, says where
each lives, places every module under `src/shipmill/` and every skill script in one place, and
lists where the rule breaks today. Its table was read on `main` at 01bed71f (2026-12-13). #2648
and spec 143's slices move modules, so a later main can differ from it.

The nearest known shape is a control plane: a resource model, an API over it, admission control
at its door, and a reconciler driving the actual state toward the wanted one.

### The four layers

- **The model**: the entities and how they relate (goal, project, spec, issue, pull request,
  holder, state, step, link, decision, and on the release side lane, version, changelog,
  environment), and the rules that derive an entity's state from GitHub's facts, such as who
  holds an item. It reads and never writes. Parts 1 to 5 above inventory its declarations
- **The operations**: the moves the model allows (accept, answer, note, link, claim, hold,
  land, release), each one function that takes typed inputs and changes state on GitHub or in
  git. An operation's shape, its result, its refusal and its adapters are
  [spec 143](specs/143-domain-operations.md)'s
- **The guardrails**: the checks that refuse a move the model doesn't allow, such as an
  independent review (D-132), green CI, the relay grammar, the allowed files (spec 085), the
  command allowlist and the delivery hooks
- **The policy**: who may make which move without the maintainer: the `[autonomy]` levels per
  stage and the `[decisions]` zones, called the brakes in `docs/software-factory.md`. The
  release policy (a lane's triggers and gates) and the `[agents]` scope, roles and sandbox say
  the same for their moves. Policy is read, never written, by the code that acts

Two places sit outside the four layers and call into them:

- **The reconciler**: the gate (`shipmill gate`) reads the actual state, compares it with what
  the model and the policy want, and starts a session or an operation to close the difference.
  The release planner and `shipmill operate` do the same for lanes and environments
- **The adapters**: the entry points (the CLI, `shipmill gh`'s passthrough to `gh`, a script's
  `main`), the readers and writers of GitHub, git and the host, the config file's reader, the
  setup commands, and the reports that print the model to a person. An adapter holds no rule of
  its own (spec 143, "The adapters are thin")

### The rule

A guardrail lives inside the operation it guards: the operation checks it before its first
write, so what the model doesn't allow can't be expressed, rather than being caught after the
fact. A check outside an operation, one that reads text after a session wrote it, is a gap to
close, not a design.

Two kinds of check stay outside an operation by nature:

- A check of a file in a pull request (a test, `changelog_guard.py`, `specs.py check`) is a
  required CI check, and the merge, an operation, reads it
- A delivery hook and the command allowlist guard a session's raw tool calls. Once every move
  a session makes has an operation, they guard only that the session uses one

### Where each lives

- **The model**: in `src/shipmill/domain/items/` ([spec 146](specs/146-domain-model.md), #2648), one
  concept at a time in Part 5's order. It holds the one `Holder`, the open item record (`Item`)
  and the rules that fill its holder and chain (`own_holder`, `placed`, `carrier`). A concept not
  moved yet lives where Part 1 finds it; `triage_states` (spec 127) and `label_registry` (spec
  128) keep theirs in one place too, and `docs/state-model.md` maps the facts the model reads
- **The operations**: as [spec 143](specs/143-domain-operations.md) says, the relay family first
  (#2729), then a session's progress and waits (#2730), asking and deciding (#2731), and coded
  refusals for the remaining holds (#2732), all under #2727
- **The guardrails**: inside the operations above. Where an operation doesn't exist yet, the
  check sits in `shipmill gh` or a script, listed under "Where the rule breaks today"
- **The policy**: `[autonomy]` (`policy/autonomy.py`) and `[decisions]` (`policy/decide.py`, with
  `ops/classify.py` and `ops/earned_landing.py`), in `.github/shipmill.toml` (D-4). An operation or the reconciler reads the
  level for its stage or zone and then acts, proposes, or asks
- **The reconciler**: `shipmill gate` (`commands/gate.py`), its tick and its walk (`reconcile/`). It reads the
  state and calls the operations in process

### Where each module sits

**Place** is one of the four layers, the reconciler, or an adapter, read from what the module's
code does, not from its name. **Mixed** names a module that does two places' work today, with
the issue that splits it.

`src/shipmill/`:

| Module | Place | What its code does |
|---|---|---|
| `__init__` | Adapter | the package's entry |
| `__main__` | Adapter | `python -m shipmill` |
| `domain/items/agent_as_person`, `forge/agent_as_person` | Adapter | a report: writes under a person's login that carry the agent marker (spec 012) |
| `domain/marks/agent_marker` | Model | the agent marker that tells an agent's text from a person's (spec 050) |
| `policy/agents` | Policy | `[agents]`: what the gate starts a session for, and the scope its prompt grants |
| `ops/relay`, `ops/decision_answer`, `ops/decision_note`, `ops/decision_veto`, `ops/goal_plan_answer`, `ops/moves`, `ops/project_moves`, `ops/opportunity_moves` | Operations | the relay family (specs 107, 108, 143 and 144): `ops/relay` writes one, each other module holds its command's rules (spec 171) |
| `domain/gate/app_permissions`, `domain/gate/app_identity`, `domain/gate/app_tokens`, `domain/gate/person_token`, `domain/gate/kept_tokens` | Model | the App's permissions and who it is, its tokens and a person's, and the ports their files are kept behind (specs 004, 051 and 175) |
| `host/app_key`, `host/client_secret`, `host/gh_path` | Adapter | the App's private key and `openssl`, its client secret, and the real `gh` on PATH |
| `forge/app_api`, `forge/app_installation`, `forge/app_tokens` | Adapter | GitHub's REST API as the App: its JWT, the installation checks and the minted tokens |
| `store/app_files`, `store/person_files`, `store/token_files`, `store/session_helpers` | Adapter | the files that keep a token, mode 0600, and the `gh` and git helpers a session gets |
| `commands/app__token` | Adapter | `shipmill app-token`: a token alone on stdout, or git's credential lines (spec 175) |
| `commands/app__create`, `domain/gate/app_plan`, `forge/app_creation`, `host/app_flow` | Adapter | setup: creates the App (spec 006): its plan and manifest, the accounts and names GitHub gives, and the local page |
| `commands/gh`, `forge/gh_run`, `forge/gh_product`, `forge/gh_status`, `forge/gh_route` | Adapter | `shipmill gh`'s passthrough to `gh`, sent by `forge.writer` as whom the config says; what a text or a merge may hold is `ops/text_write`'s and `ops/merge`'s (spec 171) |
| `commands/app__install`, `domain/gate/app_coverage`, `forge/app_coverage` | Adapter | setup: installs the App on more repos (spec 007), and reads whether it covers one (spec 082) |
| `commands/app__login`, `commands/app__logout`, `forge/person_login` | Adapter | a person's consent to the App writing as them, given and taken back (spec 051) |
| `domain/release/area_record` | Model | an area's production record: failed releases and clean ones since (spec 083) |
| `policy/autonomy` | Policy | `[autonomy]` levels and the `shipmill-hold` stop switch |
| `host/skills` | Adapter | where the bundled skills live |
| `ops/checkout` | Operations | the tick's fast-forward of the local default branch (D-66) |
| `domain/release/changelog` | Model | a CHANGELOG's entries and release sections, the edit a stable release makes, and a release's notes |
| `ops/claim` | Operations | take, renew and release a claim as a ref, each by one compare-and-swap (spec 102) |
| `ops/classify` | Policy | the zones and levels a change falls in (spec 030) |
| `host/claude` | Adapter | the credential file a gate's sessions run with (specs 035 and 100), whether Claude Code can authenticate, and its `/usage` probe |
| `domain/gate/credential` | Model | a token, a Console API key or the login: its source, file rules, session environment and fixes |
| `domain/gate/credential_pause` | Model | a credential's pause: when an end writes one and when it lifts (spec 089) |
| `domain/gate/usage_windows` | Model | the windows `/usage` names, and whether a session may fan out (spec 157) |
| `store/credential_pauses` | Adapter | the pauses' files, shared by every gate on the host (spec 089) |
| `policy/table` | Policy | the strict reader of a table of `.github/shipmill.toml`, for `policy/settings` |
| `domain/marks/config_marks` | Model | the config and setup issues' markers (spec 160): the one reader of the `upgrade`, `direction` and `permission` pairs, their writers' pairs, and the unread issue with none (D3) |
| `policy/decide` | Policy | `[decisions]`: each zone's level (spec 030, D-48) |
| `ops.label_move` | Guardrails | when the needs-decision label goes on and off an item, read from its thread (`held`) |
| `domain/release/deploy_runner` | Model | a doctor row on self-hosted deploy runners (spec 063), from the workflows' text |
| `commands/doctor`, `commands/_doctor/` | Adapter | a report: whether a repo is ready, a list of rows (spec 175); its reads are `forge/doctor_hub` and `forge/doctor_probes` |
| `ops/downstream_start`, `ops/downstream_collect`, `ops/downstream_checks` | Operations | `downstream start` and `downstream collect`: a check per downstream on a pull request, its run started and read back (spec 032) |
| `domain/release/downstream` | Model | a downstream's check, its shipmill-id, the pull request and the run as read, and `DispatchRefused` |
| `forge/downstream_library`, `forge/downstream_app`, `forge/downstream_setup` | Adapter | the library's checks through the workflow's own token, the App on each downstream, and what `doctor` reads of the setup |
| `forge/workflow_writer` | Adapter | the writer of a release workflow's own job, for the commands of spec 174 alone: the workflow's token as it is, refused in a session |
| `ops/earned_landing` | Policy | the earned landing level of a protected change (spec 083, D-101) |
| `policy/environments` | Policy | `[environments]`: where a lane's releases are wanted to run |
| `domain/errors` | Model | `ReleaseError`, raised by every layer |
| `commands/factory` | Adapter | a report: the host's machinery for a repo (spec 044), over the checks of `ops/host_checks`, which `status` sums up too |
| `domain/release/fragments`, `host/fragments` | Model, Adapter | the changelog fragments pending a stable release (spec 013): how one reads, and where they are read |
| `commands/gate` | Reconciler | the tick's command: reads the state and starts a session when there is work, through `reconcile/` |
| `forge/gh_call` | Adapter | the way the package runs `gh`, with the retry policy (D-174), under `forge/call_path` |
| `forge/release_reads` | Adapter | what a release reads of GitHub, behind a protocol |
| `forge/auth_preflight` | Adapter | the launch's GitHub preflight (spec 048) |
| `forge/budget` | Adapter | the host's budget per GitHub rate limit (spec 114) |
| `host/git` | Adapter | the git operations on a checkout |
| `ops.text_write` | Guardrails | what a plain text write of `shipmill gh` may say, and what a close may leave behind (S-171-38, S-171-39) |
| `domain/gate/tick_journal`, `reconcile/journal` | Model | the gate's journals of ticks and sessions as records (spec 113); `commands/history` reads them |
| `domain/gate/hook_test`, `host/hook_test` | Guardrails | the delivery hooks' self-test (spec 026): what it shows a hook and its verdict, and its run |
| `domain/gate/host_pause` | Model | the host's pause on a rate limit or a full disk: when an end writes one and when it lifts (spec 095) |
| `domain/gate/limit_refusal` | Model | which failures are GitHub's rate limit refusing a call, and the reset one names (S-155-12) |
| `domain/gate/preflight_pause` | Model | the host's pauses a launch preflight or a session's end writes (D-167, D-183) |
| `store/host_pause`, `store/preflight_pauses` | Adapter | those pauses' files, shared by every gate on the host |
| `forge/host_rate` | Adapter | a bucket's rate as its pause reads it, and the ledger's record at the tick's reserve (specs 114 and 155) |
| `host/disk` | Adapter | the free disk a `disk` pause lifts on |
| `commands/init`, `ops/repo_init`, `policy/starting_config`, `policy/callers`, `host/repo_facts` | Operations | setup: writes a starting policy and the calling workflows (spec 175) |
| `store/cache` | Adapter | the item cache (spec 158): `domain/items/source.ItemSource` over SQLite, `items-v<N>.db` in the gate's state folder, and its codec between `domain/items/item.ItemFacts` and its rows: `items`, `links`, and spec 160's `texts` (a body's or comment's native facts) and `marks` (a marker's kind and keys as its line spells them, typed on read through `domain/marks/codec.MARKS` by `domain/marks/codec.typed`); and spec 159's `domain/items/verdict.VerdictStore` over its `verdicts` table, whose columns `verdict_row` alone writes and reads |
| `domain/items/item_marks` | Model | the `item` marker of a body shipmill files (spec 160): the one reader of the pair that opens it (builds, spec_for, serves, evidence, check, repairs), and its writers' pair |
| `forge/item_list` | Adapter | the open items and their blockers in one list read (spec 123) |
| `domain/items/label_registry` | Model | every label shipmill reads or writes (spec 128) |
| `domain/items/repo_labels` | Model | the repository's labels and the open items that carry one, as doctor reads them (specs 126 and 128) |
| `ops/release_prepare`, `ops/release_land`, `ops/publish_wait` | Operations | stamps a release on its work branch; tags a release commit, puts it on its lane, publishes it, and waits for the publish before the references move |
| `forge/land_gh`, `forge/land_app`, `forge/pypi` | Adapter | the runs, the GitHub release and the workflow starts of a release; the App its protected pushes go as (spec 054); PyPI's answer for it |
| `domain/release/land_job`, `host/land_job` | Model | setup: the generated local land workflow (spec 121), its text and the packaged `land.yml` it copies |
| `policy/land_window` | Policy | `[land.window]`: when a held class may merge (spec 056); its last held merge is read by `forge/held_merges.py` |
| `ops/landing`, `domain/release/caller` | Operations | a doctor row: whether the rules refuse land's pushes (spec 054), and what the calling workflow opts in to |
| `domain/release/lane` | Model | the release lanes |
| `commands/launchd`, `ops/launchd_job`, `domain/gate/launchd_job`, `store/launchd_jobs`, `host/launchd` | Adapter | setup: the host's launchd job for the gate: its plist, the jobs already there, and `launchctl` (spec 175) |
| `domain/leaks` | Guardrails | the leak check's rules; the one check, run by the two commands and inside every write, is `forge.vet` (spec 081) |
| `ops/link` | Operations | `shipmill link` and `unlink`, one operation (spec 041, S-171-27) |
| `commands/marker_render` | Operations | `shipmill marker render <kind> key=value...` (spec 160): the pair a session puts in a text it posts, refusing what the registry refuses |
| `ops/merge_checks`, `ops/required_contexts`, `domain/release/required_check`, `domain/release/command_kind` | Operations | what the checks gating a merge prove (spec 080) |
| `forge/branch_rules`, `domain/release/branch_rules` | Adapter | the one reader of a branch's rules, for `merge-checks`, `zone classify` and `doctor` |
| `host/workflow_files` | Adapter | a repository's workflow files, from the working tree or at a commit |
| `ops.merge` | Guardrails | `shipmill gh pr merge` as the App: the holds of spec 030 and S-072-6, `script pr-gate`'s verdict read in this process, the head it judged READY alone merged (spec 055, S-171-40), the queued label (spec 056), and the body's credit and origin (specs 049, 051, 119) |
| `forge.gh_landing` | Adapter | What a gh call would land on a branch, by any form of a merge but `gh pr merge` or a direct write; refused, as is a call it can't read for certain |
| `forge.gh_merge` | Adapter | gh's words for a merge, read once into `domain.items.merge` and said again with the head, the body and the author the operation chose |
| `domain/release/milestone_goal`, `domain/release/milestone_rows`, `reconcile/release_goal` | Model, Reconciler | whether a milestone's goal is done (spec 022) |
| `reconcile/operate_pass` | Reconciler | environments: promotes, records health, rolls back |
| `ops.permission_issue` | Operations | files the notice for a missing App permission, from the sweep (spec 060) |
| `domain/marks/plan_marks` | Model | a goal plan's markers (spec 160): the one reader of the `plan`, `plan-item`, `plan-revised`, `plan-replaced`, `plan-recheck`, `plan-outcome` and `goal-overdue` pairs, and its writers' pair |
| `domain/items/plan_rule` | Model | a goal plan's open rule (S-160-25): its revision, answer, re-check and answer date, PLAN_OPEN or PLAN_OVERDUE; intake reads it over a plan's text, `domain/items/walk.derive` over its cached facts |
| `reconcile/release_plan`, `domain/release/plan` | Reconciler, Model | whether a lane releases now: its candidate, triggers and gates |
| `domain/gate/plugin_install`, `policy/plugin` | Model | the plugin's installs, the one a session would load, and what lags or shadows it (spec 031) |
| `host/plugin`, `forge/plugin_release`, `store/gate_cli` | Adapter | those installs as Claude Code lists them and the gate's switch to their version (D-164), the latest release and PyPI's answer, and the version the gate last ran as |
| `ops/plugin__clean`, `domain/gate/plugin_clean`, `host/plugin_folders` | Operations | `plugin-clean`: removes shadowing plugin installs (spec 039), its listing, and one removal in its folder |
| `policy` | Policy | the release policy: lanes, triggers, gates, what a release rewrites |
| `ops/release_proposal`, `ops/milestone_close` | Operations | opens, updates or closes the release proposal issue of a lane, and closes a released milestone |
| `ops.readings` | Operations | `shipmill readings record` and `show` (spec 160): a person's prose read once, its reading recorded in the item's one readings comment; its readers are declared in `domain/items/readings.py` since spec 169, and the flat module is gone since spec 171 slice 11 |
| `policy/refused_key` | Model | a key of the config that was read past: its table, its spec, what is off and the fix |
| `domain/release/release_marks` | Model | the release kinds' markers (spec 160): the one reader of the `propose`, `tag` and `incident` pairs, and their writers' pairs; the two intake kinds are `domain/marks/intake_marks`' |
| `domain/release/rollback_mark` | Model | the deployment status that marks a rollback started with no incident, until a later pass opens it (#3814) |
| `ops/incident_opening`, `ops/incident_late` | Operations | an incident before its rollback and the result after, and what an earlier `operate` pass left unfinished of one (#3814) |
| `policy/requires` | Policy | the config's oldest shipmill (spec 031) |
| `ops.revert_open` | Operations | `revert open`: every check before the first write (spec 079) |
| `commands.review_history` | Adapter | a report: the history of the files a pull request touches (spec 073) |
| `ops.review_record` | Operations | records a review of a pull request's head as the App (spec 055) |
| `policy/roles` | Policy | `[agents.roles]`: who receives each step an agent can't do (spec 036) |
| `domain/release/branch_ruleset` | Model | setup: the body of a branch ruleset (spec 054) |
| `host.sandbox` | Policy | `[agents.sandbox]`: what a sandboxed session may reach (spec 087) |
| `host.sandbox_grant` | Policy | the sandbox grants a trusted person gave one item (spec 087) |
| `policy/schedule` | Policy | release windows: when a lane's schedule is due |
| `ops/stamp`, `host/release_files`, `domain/release/version_text` | Operations, Adapter, Model | writes a release into a checkout, the checkout it writes to, and the edit of a version line; `notes` and `sync` are `commands/` (spec 174) |
| `commands/status` | Adapter | `shipmill status`: gathers the facts, the reads of a `--section` alone when one is asked, and answers with the report below |
| `domain/gate/status_report`, `domain/gate/status_schema`, `ops/status_report` | Model, Model, Operations | what `status` answers, as one object with its verdict (S-009-37), the JSON Schema that describes it, and the rules that place the facts into it: each open item in one group |
| `forge/tick_read` | Adapter | the tick's read-only token (spec 093) |
| `policy/ticks` | Policy | the release workflow's scheduled ticks, from the policy (spec 015) |
| `domain/items/triage_states` | Model | the state table, typed (spec 127); it reads `STATES` from `domain/items/item_rules.py`, where the triage rules are declared |
| `ops/upgrade_issue`, `ops/upgrade_apply`, `forge/upgrade_issues` | Operations | proposes and applies upgrades (spec 014) |
| `policy/upgrade`, `policy/upgrade_catalogue`, `policy/upgrade_edit`, `policy/upgrade_issue` | Policy | the config upgrades, their edits and their issues' text |
| `policy/workflows_major`, `domain/release/workflow_pin` | Policy | the upgrade that moves the major version the workflows pin (spec 175) |
| `store/verdict_row` | Adapter | the codec between a `domain/items/verdict.StoredVerdict` with its `domain/items/verdict.VerdictKey` and a row of the item cache's `verdicts` table (spec 159), as `store.codec` is for facts; it imports neither `store.cache` nor `sqlite3` |
| `domain/marks/verdicts` | Model | the triage verdict's `verdict` marker (spec 160): the one reader of the pair that opens a verdict comment, and its writers' pair |
| `domain/gate/command_rules`, `domain/gate/verified` | Model | a command line's parts and the rules that allow them, and what the check of `[agents] verify` found (spec 064) |
| `host/verify`, `store/verified` | Adapter | checks `[agents] verify` as a headless session would run it, and `verify.json` (spec 064) |
| `domain/release/version` | Model | the versions shipmill reads and cuts |
| `domain/release/veto` | Guardrails | the open veto windows, a gate the planner holds a lane on (spec 059) |
| `reconcile/walk` | Reconciler | the walk of the tiers, over `domain/gate/walk_order`, `hands` and `walked` (#3629) |
| `domain/release/workflow_file` | Model | a workflow's jobs, read from its text (spec 063) |

`skills/*/scripts/`. A script runs on Python 3.10 with no dependencies, so it imports nothing
from the package; #2645 moves the state scripts' logic into the package:

| Script | Place | What its code does |
|---|---|---|
| `github-issue-triage/chains.py` | Operations | link and unlink, with the cycle refusal before the write, and the reads of a chain (spec 017), all of which run from `commands/script_chains_*` (spec 171), the script a guard and the command |
| `github-issue-triage/decisions.py` | Model | the decisions log, one file or a file for each entry: check, find, add, split; its logic is `domain/gate/decision_log`, `host/decision_file` and `ops/decision_add` since spec 175, the script a guard and the command |
| `github-issue-triage/specs.py` | Model | the specs: new, check, find, criteria, coverage; its logic is `domain/gate/spec_*`, `host/spec_*` and `ops/spec_new` since spec 175, the script a guard and the command |
| `github-issue-triage/suite_lock.py` | Adapter | a machine-wide slot for a full test suite; its logic is `host/suite_lock` since spec 175, the script a guard and the command |
| `github-issue-triage/triage_state.py` | Model | each issue's triage state, the state table and the holder rule; #2645, #2648; its command is `src/shipmill/commands/state_triage.py`, its rules `domain/items/triage_*.py` and `domain/items/closed_rules.py` and its reads `forge/triage_*.py` since spec 169; the script runs the command |
| `github-issue-triage/upstream_state.py` | Model | a product's open upstream reports (spec 038); #2645; it runs `state upstream`, `commands/state_upstream.py` since spec 169, over `domain/items/upstream_reports.py` and `forge/upstream_reads.py` |
| `github-pr-triage/base_red.py` | Model | a red default branch and the merges that may have turned it red (spec 079); the command is `src/shipmill/commands/script_base__red.py` since spec 171's slice 7, the script a guard that runs it |
| `github-pr-triage/changelog_guard.py` | Guardrails | a CI and rebase check of the CHANGELOG and its fragments; it runs `script changelog-guard check`, `move` and `union` (spec 174) |
| `github-pr-triage/failed_tests.py` | Adapter | a report: the failing tests of a run; its logic is `domain/gate/run_failures` and `forge/run_log` since spec 175, the script a guard and the command |
| `github-pr-triage/landed.py` | Adapter | whether commits landed on a ref, by patch id; it runs `script landed`, `src/shipmill/commands/script_landed.py` since spec 171 |
| `github-pr-triage/pr_gate.py` | Guardrails | the merge gate: CI, review, plan, allowed files, approved specs, questions; the command is `src/shipmill/commands/script_pr__gate.py` since spec 171's slice 8, the script a guard that runs it |
| `github-pr-triage/release_ready.py` | Guardrails | whether a release commit is ready to tag; it runs `script release-ready` (spec 174) |
| `github-pr-triage/shipped.py` | Adapter | a report: the closed issues a release fixed; it runs `script shipped`, `commands/script_shipped.py` since spec 169, over `domain/release/shipped.py`, `domain/items/closing.py` and `forge/shipped_reads.py` |
| `github-pr-triage/test_proof.py` | Guardrails | whether a change's tests prove it, from its history (spec 076); its logic is `domain/gate/proof` and `host/proof_runs` since spec 175, the script a guard and the command |
| `github-ship-watch/fleet.py` | Adapter | a report over many repos; it runs `script fleet report`, `queue` and `overview`, `commands/script_fleet_*.py` since spec 169, over `commands/_script_fleet/` and `forge/fleet_reads.py` |
| `github-ship-watch/metrics.py` | Adapter | a report: DORA and factory measures; it runs `script metrics`, `commands/script_metrics.py` since spec 169, over `domain/measures/weekly.py` and `forge/measure_reads.py` |
| `github-ship-watch/precheck.py` | Reconciler | the tick's conditional reads that tell whether anything moved (spec 103); its command is `src/shipmill/commands/script_precheck.py`, its reads `forge/precheck.py` and what the tick decides on them `reconcile/precheck.py` since spec 173 |
| `github-ship-watch/retro.py` | Adapter | a report: the weekly retro's gather, findings, proposal and dedupe, the script a guard running `shipmill script retro`. Since spec 169 its gather is `commands/script_retro_gather.py`, over `domain/measures/decision_tally.py`, `domain/measures/goal_work.py`, `domain/measures/review_tally.py`, `policy/goal_report.py` and `forge/retro_reads.py`, and `goals report` runs the same read; its findings, proposal and dedupe are `commands/script_retro_findings.py`, `commands/script_retro_proposal.py` and `commands/script_retro_dedupe.py`, over their helper package `commands/_script_retro/` (`review_findings.py`, `proposals.py`, `proposal_titles.py`), `domain/marks/rule_proposal.py` (the `rule-proposal` pair's reader) and `forge/finding_reads.py`. |
| `github-ship-watch/trends.py` | Adapter | a report: CI and review drift (spec 078); it runs `script trends`, `commands/script_trends.py` since spec 169, over `domain/measures/drift.py` and `forge/run_reads.py` |
| `github-ship-watch/watch_state.py` | Model | what a repo's pipeline still owes, as rows the gate reads; #2645; its logic is `commands/state_watch.py` since spec 169, the script a guard and the command |
| `product-intake/intake_state.py` | Model | the state of feedback, opportunities, goals, plans and projects; #2645; its command is `src/shipmill/commands/state_intake.py`, its rules `domain/` `intake_marks`, `intake_text`, `intake_answers`, `intake_rows`, `plan_answers`, `plan_rows`, `project_rows` and `goal_state_rows`, and its reads `forge/` `intake_queries`, `intake_runs`, `intake_reads`, `plan_reads`, `plan_filing`, `project_reads`, `product_counts`, `product_gh`, `intake_ahead` and `goal_reads` since spec 169 |
| `product-intake/plans.py` | Model | a goal plan's grammar and its items (spec 028); it runs `script plans`, whose grammar is `domain/items/goal_plan.py` and reads `forge/goal_plan.py` since spec 169 |
| `shipmill-setup/setup_state.py` | Adapter | setup: what a repo still needs, and the fixes that need no decision; its logic is `src/shipmill/commands/state_setup.py` since spec 175, the script a guard and the command |

### Where the rule breaks today

- **The relay checks read a comment after a session wrote it.** `shipmill gh` reads a relay's
  body for its grammar and its mention (`ops.text_write`, `ops.label_move`). #2726 gave a
  choice with no question its operation, `decision note`; #2729 builds spec 143's relay family,
  which routes every relay to its operation
- **Asking and deciding were free comments.** #2731 (spec 150) gave the needs-decision
  question, the decided comment, and the allowing verdict their operations (`ops/decision_ask.py`, `ops/decision_decide.py`, `ops/triage_verdict.py`), and
  `shipmill gh` refuses each by hand; only `ops.label_move.held` still reads the thread
- **A session's progress and a pull request's wait are comments.** The status comment (spec
  090) and a pull request's wait (spec 137) have no operation: #2730
- **The holds that read no body answer in prose.** The merge's holds (a short head, a `never`
  zone, a `needs-decision` label, or a merge method the repo doesn't allow, on `gh pr merge`)
  and its gate, `ops.merge` since spec 171, `ops.text_write`
  and `pr_gate.py`'s refusals sit in the write
  path of a `gh` command `shipmill gh` passes through, and refuse with text a session reads:
  #2732 gives them spec 143's coded shape, and #2727 makes each write an operation
- **`pr_gate.py` reads a pull request's text after it was written.** Its review record, plan,
  allowed files and questions are read when a session runs the script and at the merge.
  `ops.pr_open` checks the plan when the pull request opens; the rest waits on #2727's
  operations and #2732's codes
- **The model is computed in several places.** The holder rule is in `triage_state.py`
  (`held_by`), and its readers each built their own record on it, so two readers can name
  different holders: #2648 gave one model (spec 146), with one `Holder`, the record and
  the chain rules, which `items show` and the gate's listing read; #2649 and #2667 make the walk read it
  too, and #2645 moves `held_by` and `STATES` into it
- **The start rule is decided in several places.** Blockers in `triage_state.py`, `[agents]
  questions` in the walk, and `wip` and the stack rule in skill prose: #2352 puts them in one
  predicate the walk reads
- **Checks a session runs by the skill's prose, with no operation around them.**
  `release_ready.py` before a tag, `plans.py check` before a goal plan is filed, and
  `test_proof.py` by the reviewer. No open issue moves them into an operation yet
- **A refusal doesn't say whose step is next.** Every command that ends or refuses a step
  points to one caller-relative answer once #2622 lands; spec 143's `next` field is its first
  part
