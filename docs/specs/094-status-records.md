# S-094: Give each open item's holder, why, and what clears it in one JSON, per repo and per host

status: built
serves: G-4

## Problem

Spec 091's `status --summary --json` says whether the gate works and splits the open items by
who holds them, and spec 088's `status --item` says why one item is open. Neither says, for
every open item at once, why it sits where it does and what clears it, and neither covers
every gate on a host. A maintainer's own tooling that reports "what waits on me" across
several gated repos rebuilds that from `shipmill status`'s text, `handed.json`, and the
launchd plists, and breaks on the next release: the `stalled chains` line of spec 086 did
(shipmill/shipmill#1620). `waits on nobody` also lumps together an item assigned to a person,
one that waits on another repo, and a postponed one, which call for different follow-ups.

Such tooling also costs GitHub reads: on 2026-11-25 a caller that ran `status --item` once per
issue across 24 gates spent the maintainer login's GraphQL hour and tripped GitHub's secondary
limit, which starved the gates of reads for about 45 minutes.

The maintainer accepted it on 2026-11-25, with its spec and build to follow at once, and asked
for the records in a command of their own: shipmill gives a gated repo's status through narrow
read-only commands, each answering one question with `--json`, as `factory`, `autonomy`,
`window`, and `milestones` do, rather than more modes on `status`.

## Behaviour

### `shipmill queue`

`shipmill queue [owner/name] [--json] [--fleet] [--repo PATH]` (`src/shipmill/queue.py`)
answers one question: who holds each open issue and pull request of the repo, why, and what
clears it. It reads only and writes nothing on GitHub or on disk. The repo defaults to the
checkout's origin, as `status` does.

`--json` prints one object:

```json
{"schema": 1, "repo": "owner/name", "totals": {"issues": 87, "pulls": 6},
 "split": {"maintainer": {"issues": [1604], "pulls": [1598]}, "agent": {...}, "attention": {...},
           "people": {...}, "elsewhere": {...}, "postponed": {...}, "nobody": {...}},
 "items": [{"number": 1604, "kind": "issue", "holder": "elsewhere", "via": null, "accept": null,
            "why": "waits on other/repo#12 (open)", "clears": "other/repo#12 closing or merging",
            "waits_on": ["other/repo#12"], "parent": null, "blocks": [], "answer_by": null,
            "conditions": [{"reason": "...", "who": "event", "clears": "...", "holder": "elsewhere"}]}]}
```

`split` names each holder's issues and pull requests, ascending; `items` holds one record per
open issue and pull request, ascending by number:

- **`conditions`:** the conditions `status --item` gives the item (spec 088,
  `src/shipmill/item_status.py`), each with its own `holder`, read by the same code
- **`holder`:** the item's line, placed as spec 091 places it (its own conditions, then the
  items it counts with), from the holders below
- **`via`:** `null` when the item's own conditions place it; else the number of the open item
  of this repo it counts with (its pull request, or the item it waits on, S-091-7) whose line
  it took
- **`why`** and **`clears`:** the reason and the clears of the first condition that places it:
  its own first condition whose holder is its line, or with `via`, the `why` and `clears` of
  the item it counts with
- **`waits_on`:** the open targets it waits on, as `owner/name#N`, by D-245's one rule since
  #3760 (S-094-18): the items of this repo or another that its blocked-by relations and
  shipmill's marks (an `item depends=` pair, the App's waits-on comment) name and that are not
  closed or merged, its open sub-issues, and the open pull requests an IN_PROGRESS or
  AGENT_DRAFT note names, and the open opportunity issues a request triaged as an opportunity
  is grouped into (below); a BLOCKED note's targets count only as those relations and marks;
  `[]` for a pull request and an issue with none
- **`accept`:** `"opportunity"` or `"plan"` for an issue triaged as such that is itself one
  the maintainer accepts or declines, an opportunity issue or a goal's plan (labelled
  `opportunity` or `goal-plan`); else `null`. A user's request triaged as an opportunity is
  product intake's until intake groups it, so it is the agent's, and once an open opportunity
  issue's body names it in its Evidence section, the one intake_state.py reads members from
  (`#N`, `owner/name#N` of the repo, or its URL), it waits on that
  opportunity, an event, named in its `waits_on`: it counts once, through its opportunity, and
  never as the maintainer's itself (shipmill/shipmill#1643). triage_state.py's first query
  already reads the labels and bodies this takes, and its `--json` line carries them as
  `"proposal": true` and `"grouped"`
- **`parent`:** its umbrella, the open issue it is a sub-issue of, in any repo, as
  `owner/name#N`; `null` for an issue with no open parent and for a pull request. It comes
  from the `parent` field triage_state.py's first query already reads (spec 022), which its
  `--json` line carries for an issue whose parent is open (shipmill/shipmill#1639)
- **`blocks`:** the open issues that wait on it, the reverse of `waits_on`, in the shape
  `status --item --json` gives its own `blocks` (spec 088, S-088-14) and by the same code:
  one `{"ref": "owner/name#N", "bucket": ..., "waits_on": [...]}` per issue a path of open
  holds leads from to the item, nearest first, the `bucket` of an issue of this repo its line
  in the picture and of another repo's its walk state's (`parked`); `[]` when nothing waits on
  it. The holds are the BLOCKED notes of the facts already read, so a `Depends on` line, a
  native `blockedBy`, and a parent's wait on its children all count; with `--fleet`, those of
  every repo the fleet read, so an issue of another gated repo on the host that waits on the
  item is listed too. A string list under the same key would change the meaning of the
  `blocks` `status --item --json` already prints, which raises the schema (S-094-9); each
  entry's `ref` is the `owner/name#N`
- **`answer_by`:** for a goal plan whose own PLAN_STATE row is PLAN_OPEN or PLAN_OVERDUE (spec
  106, S-106-25), an edit after its accept included (shipmill/shipmill#2100), that row's
  `answer_by` date as `"YYYY-MM-DD"`, whatever the record's `via`; it is the date the plan's own
  conditions name in prose when they name one, `answer by <date>` or `answer due <date>,
  overdue`, and a plan whose unclear accept is being asked (NEEDS_DECISION, spec 096) still
  carries it, though its conditions name the question instead. A plan re-checked after its hold
  was met reads PLAN_OPEN again (spec 098) and carries the date counted from the re-check.
  `null` on every other record: a plan held or whose hold was met, replaced by another, sent
  back for revision, or accepted; any other issue; a pull request. It comes from the PLAN_STATE
  row the facts already carry (shipmill/shipmill#2224), with no read per item. A reader such as
  a weekly review of what waits on the maintainer takes the date from here, not from the prose
  of `why` (shipmill/shipmill#2225); whether it is overdue stays in the conditions

The text prints the repo with its totals, then each holder's label, in the order of the table
below, with its items under it, one line each: `#N <kind>: [via #M: ]<why> (clears:
<clears>)[ [K wait behind it: #a, #b]]`. An item that counts with another names it after `via`,
and its clears names the item the condition is on, so a question on a pull request reads as on
that pull request. In each section the items others count with or wait behind come first, the
most waited behind first, then by number, each saying how many wait behind it and which; the
rest follow ascending. Once one of its items is placed through another, the waits on you label
counts the things to act on, the items its own conditions place there, beside the total:
`waits on you: 19 to act on, 47 items`. The JSON carries the same through `via`, `why`,
`clears`, and `blocks`: `why` and `via` unchanged, and the `clears` of an item placed through
another names the carrier at the end of its via links as the text does, in `queue --json`,
`queue --fleet --json`, and `status --item N --json` alike (shipmill/shipmill#2551).

### Finer holders

Each condition has a holder, from its `who` unless a rule below names another:

| Holder | Label | Condition |
|---|---|---|
| `maintainer` | waits on you | `who` is `maintainer`, save labelled blocked; a person's item assigned to the maintainer |
| `agent` | agent takes it | `who` is `agent` |
| `attention` | needs attention | the gate's record holds it (GATE_RETRY, GATE_PAUSED, GATE_IDLE), as in spec 091 |
| `people` | waits on people | `who` is `person`: an assignee other than the maintainer, the reporter's answer, a draft's author |
| `elsewhere` | waits elsewhere | a BLOCKED wait on an item of another repo, an upstream report (UPSTREAM, or triaged upstream), labelled blocked (it waits on an outside event, which the maintainer marks by removing the label) |
| `postponed` | postponed | POSTPONED, triaged postponed, or any wait of a parent whose note starts `children K/N closed`, a plan moving through its children |
| `nobody` | waits on nobody | any other `event`: a pending check, a closed land window, a veto window, a wait on an item of this repo |

A person's item waiting on its assignees (WITH_PERSON) whose assignees or teams include the
maintainer is the maintainer's: its condition's `who` is `maintainer` and its reason reads
`assigned to you: a person's item: waits on @a @b`, since the step waits on them whoever else
it waits on. One assigned only to others stays `people`. The maintainer is spec 036's
`maintainer` role, as `roles.resolve` gives it to every command here: the users and teams
`[agents.roles] maintainer` lists, else the gate's `SHIPMILL_MAINTAINER` in a gate session,
else the host's `gh` login. Both the role and the host's login are thus covered by the one
definition the hand-offs already assign by, and a role listing other people than the host's
login is read as the maintainer's choice of who "you" is (shipmill/shipmill#1641).

An item's line is the first in the order `attention`, `maintainer`, `agent`, `people`,
`elsewhere`, `postponed`, `nobody` among its conditions' holders, and with spec 091's links,
among its own line and those of the items it counts with. A parent moving through its children
counts by its own conditions alone, not with its children: they are listed on their own lines.

### One read of the repo's facts

`queue` builds every record from one read of the repo's facts: watch_state.py's rows,
triage_state.py's states, the open pull requests, and the open pull requests' checks, review
decision, and labels in one `gh pr list` beside them. It makes no read per item: no
`gh pr view`, no `status --item` of its own. `status --summary` reads the pull requests' checks
the same way.

### `status --item` and `status --summary`

`status --item N --json` (spec 088) adds `"schema": 1` as its first key, the same `holder`,
`via`, `accept`, `why`, `clears`, and `waits_on` as `queue`'s record of N, built by the same
code, and the same `holder` on each condition. To place an item that counts with another, it
reads the rows and the conditions of the open items of this repo it counts with, as `queue`
does, so the two agree for every item.

It carries `queue`'s `parent` and `answer_by` too, read by the same code. Its `blocks` stays
spec 088's: this repo's BLOCKED notes,
which `queue` reads, together with `chains.py show`'s walk from the item, which also finds a
native `blockedBy` from a repo `queue` didn't read. So it equals `queue`'s `blocks` when the
walk reads and finds no hold outside the repo; with one, it lists that waiter too, or names
the item's other holds in an entry's `waits_on`, and a walk that fails leaves `blocks` empty
with `blocks_error` (S-088-14).

`status --summary` keeps spec 091's lines and JSON keys, with no `schema` and no `items`. Its
split comes from the same records as `queue`'s, with `people`, `elsewhere`, and `postponed`
counted on its `waits on nobody` line and a person's item assigned to the maintainer on its
`waits on you` line; a parent moving through its children counts there too.
This supersedes spec 091 in two cases: a labelled-blocked issue, whose condition is the
maintainer's (S-091-6), now waits on an outside event and counts as `waits on nobody`, and a
parent moving through its children no longer counts with them (S-091-7).

### A schema version

The JSON of `queue --json`, of `queue --fleet --json`, and of `status --item --json` carries
`"schema": 1` as its first key. A change that removes or renames a key, or changes a value's
meaning, raises it; a new key leaves it.

### The fleet form

`shipmill queue --fleet [--json]` reads every gate job on this host (`src/shipmill/launchd.py`'s
`gate_repos`, the plists `shipmill launchd` writes) and gives each one's repo from its job's
`WorkingDirectory`, the gate's checkout, in plist order. With `--json` it prints one object,
`{"schema": 1, "repos": [...]}`, each entry the repo's `queue --json` object. It reads one
repo at a time, never several at once. A repo whose read fails is the entry
`{"schema": 1, "repo": "owner/name", "error": "<its error's first line>"}` (in the text, the
line `owner/name: unread: <error>`), and the others still print (D-55). Once a repo's read
fails on GitHub's rate limit, it reads no further repo: each remaining one is an entry whose
error says it was not read because GitHub's rate limit was reached, so a fleet read never
spends the budget the gates read with. A host with no gate job prints
`{"schema": 1, "repos": []}`, or `no gate job on this host` in the text. It exits 0 when every
repo was read, 2 when one was not. `--fleet` with a repo named exits 2 naming the flags.

## Acceptance criteria

- S-094-1: dropped in #2851, see D-190: `queue --json` prints one object with `schema`, `repo`, `totals`, `split` (all seven holders), and `items`, one record per open issue and pull request, ascending, each with `number`, `kind`, `holder`, `via`, `accept`, `why`, `clears`, `waits_on`, and `conditions`, and the record's `holder` is the line `split` puts it on
- S-094-2: dropped in #3048, see D-205: an item placed by its own conditions has `via` null and the `why` and `clears` of its first condition with that holder; an issue that counts with an open item of the repo names it in `via` and carries that item's `why` and `clears`
- S-094-3: dropped in #3760, see D-245: `waits_on` names the not-closed targets of a BLOCKED note, of this repo or another, and the open pull requests of an IN_PROGRESS note, as `owner/name#N`
- S-094-4: a condition from an assignee or the reporter is `people`, save a person's item whose assignees or teams include one of spec 036's resolved `maintainer` role, which is `maintainer` with the reason `assigned to you: ...`; a wait on another repo's item, an upstream report, or labelled blocked is `elsewhere`; POSTPONED, triaged postponed, or any wait of a parent moving through its children is `postponed`; any other event is `nobody`
- S-094-5: an item's line is the first in the order attention, maintainer, agent, people, elsewhere, postponed, nobody; a parent moving through its children counts by its own conditions alone
- S-094-6: an issue triaged as an opportunity or a plan that is labelled `opportunity` or `goal-plan` has `accept` naming it and holder `maintainer`; one triaged as an opportunity without either label has `accept` null and is the agent's, waiting for product intake to group it, or, once an open opportunity issue's body names it in its Evidence section, holder `nobody` with `waits_on` naming that opportunity; any other item has `accept` null
- S-094-7: dropped in #2851, see D-190: the text of `queue` prints the repo with its totals, then each holder's label in the table's order with one line per item, `#N <kind>: [via #M: ]<why> (clears: <clears>)[ [K wait behind it: #a, #b]]`: an item placed through another names it after `via` and its clears names the item that carries the condition in place of `on it`; an item that others count with through `via` or wait behind (`blocks`) comes first in its section, the most waited behind first, then by number, and says how many and which, the rest ascending; the waits on you label, once one of its items is placed through another, counts the items its own conditions place there beside the total, as `waits on you: 19 to act on, 47 items`, and the other labels stay as they are (shipmill/shipmill#2133, shipmill/shipmill#2139)
- S-094-8: dropped in #3048, see D-205: `status --item N --json` carries the same `holder`, `via`, `accept`, `why`, `clears`, `waits_on`, and conditions as `queue`'s record of N, including an issue that counts with its pull request whose rows name only that pull request
- S-094-9: dropped in #3048, see D-205: the JSON of `queue --json`, `queue --fleet --json`, and `status --item --json` carries `"schema": 1` as its first key
- S-094-10: dropped in #2851, see D-190: `queue` reads the open pull requests' checks, review decision, and labels in one `gh pr list`, and runs no `gh pr view` and no command that writes, whatever the number of open items
- S-094-11: dropped in #2851, see D-190: `queue --fleet --json` prints `{"schema": 1, "repos": [...]}` with one `queue --json` object per gate job on the host, in plist order, each read from its job's WorkingDirectory, one repo at a time; no gate job prints an empty list
- S-094-12: dropped in #2851, see D-190: a repo of the fleet whose read fails is an entry with `repo` and `error`, the others still print, and the command exits 2; once a read fails on GitHub's rate limit, no further repo is read and each remaining entry says so; `--fleet` with a repo named exits 2
- S-094-13: dropped in #3048, see D-205: `status --summary` keeps spec 091's lines and JSON keys, and counts the people, elsewhere, and postponed items of `queue` on its waits on nobody line and a person's item assigned to the maintainer on its waits on you line
- S-094-14: each `queue --json` record carries `blocks`, one `{ref, bucket, waits_on}` per open issue of the repo that waits on the item, as `status --item --json`'s `blocks` reads it, and `[]` when none does, and `parent`, its open sub-issue parent as `owner/name#N` or `null`, read from the facts with no read per item; the schema stays 1
- S-094-15: dropped in #2851, see D-190: `queue --fleet --json` lists in an item's `blocks` the open issues of every repo it read that wait on the item, and reads no repo more than once
- S-094-16: dropped in #3048, see D-205: `status --item N --json` carries the same `parent` as `queue`'s record of N, and the same `blocks` when its walk reads and finds no hold outside the repo; a walk that fails leaves its `blocks` empty with `blocks_error`, as spec 088 says
- S-094-17: each `queue --json` record and `status --item N --json` carry `answer_by`: for a goal plan whose own PLAN_STATE row is PLAN_OPEN or PLAN_OVERDUE, edited after its accept or not, NEEDS_DECISION or not, and whatever its `via`, that row's `answer_by` date as `"YYYY-MM-DD"`; `null` on every other record (a plan held or whose hold was met, replaced, sent back, or accepted; any other issue; a pull request); `status --item N --json` and `queue`'s record of N carry the same value when both read the plan's row, and a plan row `queue` leaves out for an unreadable date reads `null` there; `queue` reads it with no read per item, and the schema stays 1
- S-094-18: an open issue's `waits_on` in `items show`, the gate's listing (`gate --dry-run --walk --json`) and the tick's items is one rule (D-245): the not-closed targets of its blocked-by relations and of shipmill's marks (an `item depends=` pair, the App's waits-on comment), its open sub-issues, and the open pull requests of its IN_PROGRESS or AGENT_DRAFT note and the open opportunity it is grouped into, as `owner/name#N`, each once; the listing takes the relations, marks and sub-issues from the triage read's lines (`blocked_by`, `depends`, `sub_issues`), with no read per item; a held project's issue blocked by a postponed issue, and a parent with an open sub-issue and no relation, give the same `waits_on`, holder and chain in `items show` and the gate's listing
  - Amended by #4046 (spec 162 section 9): `items show` and the gate's listing give the same `waits_on`; `items show` gives no chain, and its holder is the `who` of the node's first condition in S-094-5's order (the holder its state names with none), which equals the listing's where no condition's `who` ranks above the listing's placed holder
  - Amended by #4051 (spec 149 section 7, D-271): the gate's listing and the tick's items give the holder by `items show`'s rule, through the same function, so the held project's issue and the parent read the same holder in `items show` and the listing again; the listing gives a chain, along the condition that gave the holder, and `items show` none

## Out of scope

- Anything about the maintainer beyond the gated repos: their own priorities, trackers, repos without a gate (shipmill/shipmill#1620)
- Gates on other hosts: the fleet form reads this host's launchd jobs only
- A new item state in `triage_state.py`: the holders read the states and notes it gives today
- Releases (branch sync, the release bot, tags, publish), chains (progress, stalled chains), the agents' sessions in `factory` (live, dead, idle hand-offs), and one shared snapshot of facts the commands read: a later spec each

## Decisions relied on

- D-16
- D-55
- D-87
- D-100
- D-245

## Issues

- shipmill/shipmill#1620: S-094-1, S-094-2, S-094-3, S-094-4, S-094-5, S-094-6, S-094-7, S-094-8, S-094-9, S-094-10, S-094-11, S-094-12, S-094-13
- shipmill/shipmill#1639: S-094-14, S-094-15, S-094-16
- shipmill/shipmill#2225: S-094-17
- shipmill/shipmill#3760: S-094-18

## Verification

- S-094-1: `shipmill queue --json` on shipmill/shipmill printed `schema`, `repo`, `totals`, `split` with the seven holders, and 85 records for 79 issues and 6 pull requests, ascending, each with the nine keys and on its split line
- S-094-2: dropped in #3048, see D-205: the same run's #1531 read `via` 1524 with #1524's why and clears, and #1516 `via` 1622, its spec pull request's question; #322 read its own `postponed` condition with `via` null
- S-094-3: dropped in #3760, see D-245: #1531's `waits_on` was `["shipmill/shipmill#1524", "shipmill/shipmill#1528"]`, the open items its BLOCKED note names
- S-094-4: #338 (labelled blocked) read `elsewhere` and the postponed issues `postponed`; no issue there was a person's, so `people` and the rest of the table are each a case of `test_s094_4_each_condition_has_its_finer_holder`; an item assigned to the maintainer reads `maintainer` in `test_s094_4_an_item_assigned_to_the_maintainer_waits_on_them`, and in `queue`, `status --item`, and `status --summary` alike in `test_s094_4_queue_summary_and_item_put_the_maintainers_item_on_waits_on_you` (shipmill/shipmill#1641)
- S-094-5: the run placed 63 items with the maintainer, 11 with the agent, 1 elsewhere, and 10 postponed, each once; a parent moving through its children read `postponed` in its test
- S-094-6: the run marked 50 issues `accept: "opportunity"` and 4 `accept: "plan"`, each held by the maintainer; since shipmill/shipmill#1643 only the opportunity and plan issues themselves are, and a request handed to intake reads the agent's, or `nobody` with `waits_on` naming the open opportunity that names it, in `queue`, `status --item`, and `status --summary` alike, in `test_s094_6_*`
- S-094-7: `shipmill queue` printed the repo with its totals, then each holder's label with its items as `#N <kind>: <why> (clears: <clears>)`
- S-094-8: dropped in #3048, see D-205: `status --item N --json` for #1531 (linked), #338, and #322 matched `queue`'s record of N key for key
- S-094-9: dropped in #3048, see D-205: `queue --json`, `queue --fleet --json`, and `status --item --json` each printed `"schema": 1` as their first key
- S-094-10: the run's reads were one `gh pr list` with the checks, reviews, and labels of every pull request beside the open pull request list, and no `gh pr view`, as `test_s094_10_one_read_of_the_facts_and_no_read_per_item` asserts of the commands run
- S-094-11: `queue --fleet --json` with a home holding one gate job printed `{"schema": 1, "repos": [...]}` with that job's repo, read from its WorkingDirectory; a home with none printed an empty list in its test, and the order of several in `test_s094_11_the_fleet_form_reads_every_gate_job`
- S-094-12: in that run the repo's read failed (gh had no login under the test home) and was its entry with `repo` and `error`, exit 2; the stop on GitHub's rate limit, in a `gh` read and in watch_state.py, is proven by its two tests, and `--fleet` with a repo exits 2 in its test
- S-094-14: `shipmill queue --json` on shipmill/shipmill on 2026-11-25 printed `blocks` and `parent` on all 80 records with `"schema": 1`: #1616 listed #1610, #1589, and #1439, nearest first, #1534 had `parent` `shipmill/shipmill#1439` and #1439 itself `blocks: []` and `parent: null`; `test_s094_14_queue_prints_blocks_and_parent_with_no_read_per_item` asserts no item's own read and no walk
- S-094-15: `test_s094_15_the_fleet_lists_another_repos_waiters` reads two gate jobs, lists acme/api#2 in acme/web#4's `blocks`, and runs triage_state.py once per repo
- S-094-16: dropped in #3048, see D-205: `status --item N --json` for #1616, #1534, and #1439 in that run matched `queue`'s `parent` and `blocks` of N, and every other key of its record
- S-094-17: `tests/test_queue_answer_by.py`'s `test_s094_17_*` build `queue`'s and `status --item --json`'s records from intake_state.py's own plan lines through watch_state.py's --open-items and --item rows: an open, overdue, edited, and NEEDS_DECISION plan carries its row's date in both alike, and a plan placed through a pull request keeps its own; a held, hold-met, replaced, sent-back, and accepted plan, any other issue, and a pull request carry `null`, every `queue --json` record has the key with `"schema": 1`, and a plan line the --open-items read leaves out for an unreadable date reads `null`
- S-094-18: `tests/test_s094_18_one_wait_rule.py`'s `test_s094_18_*` build `items show`'s readings (derive, then chain) from the item cache's facts and the gate's listing and a tick's items from the triage read's lines for #3760's issues: #2279, a held project's issue blocked by the postponed #2232, a closed issue and another repo's, reads `waits_on` `["acme/web#2232", "other/lib#5"]`, holder `postponed` and chain `[2232]` in all three, and the held project #2553, whose open sub-issues are its only waits, `["acme/web#2277", "acme/web#2279"]`, holder `maintainer` and chain `[2277]`; the triage read prints the not-closed blocked-by targets and open sub-issues it read on the line, and none on a line without them
- S-094-13: dropped in #3048, see D-205: `shipmill status --summary` on shipmill/shipmill printed spec 091's four lines, its JSON with spec 091's keys, with #338 and the postponed issues on waits on nobody; an item assigned to the maintainer counts on waits on you in `test_s094_13_the_summary_counts_the_maintainers_assigned_item_as_waiting_on_you`
