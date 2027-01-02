# S-141: queue and status --item print the gate's own walk of every open item

status: built
serves: G-23

## Problem

`shipmill queue` (spec 094) and `shipmill status --item` (specs 088, 094, 104) decide who
holds an item with an algorithm of their own, from the repo's GitHub facts, while the gate
decides what it takes with another, its walk (`src/shipmill/walk.py`, D-58, D-87). The two
drift: on 2026-12-07 both commands put a spec pull request under "waits on you" while the gate
held it for an open incident, then for a head behind `origin/<default>` (both decided by
`pr_gate.py` alone), then for a hand it would retry only the next day (`handed.json`). The three
facts were found only in the gate's review comment, by running `pr_gate.py` by hand, and with
`shipmill gate --dry-run --walk` (shipmill/shipmill#2407, under G-23's opportunity
shipmill/shipmill#2363).

Spec 132's design, a second reading of the gate's verdict and hands inside `queue` and
`status --item` (shipmill/shipmill#2428), was refused: a second algorithm for who holds an item
keeps diverging from the gate, and #2407 is the proof. The maintainer's answer on #2428 is
this spec's design, and their answers on this spec's pull request (shipmill/shipmill#2637) make
it strict: there is one read operation, the gate's walk, and two names for it.
`gate --dry-run --walk` lists every open item, the blocked ones, the handed ones with their
retry time, and the pull requests `pr_gate.py` holds (an incident, behind), each with the
reason the gate takes or skips it. `queue` is only an alias of it: it keeps no computation,
no holder rule, and no fallback of its own. With no gate job of the repo on the host, `queue`
still runs that same walk, in the checkout it is given, never a reading of the GitHub facts
alone. `queue --fleet` is removed: each repo of a product is read by its own walk, so a view
across repos adds nothing.

## Behaviour

Adds: `items`, `checkout`, `verdict`, `verdict_error`, `walk:`, `verdict:`, `--view`, `"schema": 2`, and the walk statuses `hand`, `due`, `running`, `handed`, `backoff`, `idle`, `claimed`, `held`, `observe`, `waiting`; it adds no file and no setting, and the files it reads are of the gate's state directory: `handed.json`, `gate.json`, `sweep.json`, `cursor.json`

This changes `shipmill gate` (`src/shipmill/gate.py`, `src/shipmill/walk.py`),
`shipmill queue` (`src/shipmill/queue.py`, spec 094), `shipmill status --item`
(`src/shipmill/item_status.py`, `src/shipmill/status.py`, specs 088, 094, 104), and the CLI
(`src/shipmill/cli.py`). It reads `skills/github-pr-triage/scripts/pr_gate.py`'s verdict and
`skills/github-issue-triage/scripts/triage_state.py`'s state rows; it changes neither. It
writes nothing on GitHub or on disk.

### 1. `gate --dry-run --walk` lists every open item

`shipmill gate owner/name --dry-run --walk [--json] [--view holder|tier]` decides what a tick
would hand exactly as it does today, the walk forced whether or not anything changed (specs
046, 103), then lists every open issue and pull request of the repo with the walk's reading of
it. A real tick, and a dry run without `--walk`, list nothing and read nothing more: the
listing is a dry run's alone, so D-58's walk that stops at the first untaken item, and D-154's
skip of tiers 4 and 6, still hold for every tick that can hand work.

To list, the dry run reads every tier to its end, tiers 4 and 6 whatever the list read shows
(D-154 skips them only for a tick that hands), and reads triage_state.py's reading of every
open issue, which its tier 6 read already gives. It runs the wheel's `pr_gate.py` once, on the
numbers of every open pull request in one process, with the arguments
`src/shipmill/merge_gate.py`'s `gate_command` builds (`-R`, `--checkout` the checkout it runs
in, `--bot-login` the login a tick of that checkout passes) and neither `--park` nor `--wait`,
so it writes nothing. The decision it prints, the hands it would make, and its exit code are
those `gate --dry-run --walk` gives today on the same facts and state.

Each open item gets one record, ascending by number:

- `number`, `kind` (`issue` or `pull`)
- `row`: the watch row that names it (`PRS_OPEN`, `ISSUES NEEDS_PR`, `PRS_PARKED`, ...), or null;
  `tier`: the walk tier of that row, or null for a row no tier hands
- `state`: triage_state.py's state of an issue, with its `note`; null for a pull request
- `walk`: the walk's status of it, one of the table below, with `reason`, one line of text, and
  `until`, the time it changes on its own (ISO, UTC) or null, and `session`, the hand's session
  or null
- `holder`: who moves it next, from the same table
- `verdict`: for a pull request, `pr_gate.py`'s verdict as the gate's merge reads it
  (`merge_gate.py`'s verdict line): `{"verdict": "BLOCKED", "head": "<sha>", "lines": [...]}`,
  each line of its `render` as printed; null for an issue. A `pr_gate.py` run that exits 2, or
  prints no verdict line for a pull request, leaves `verdict` null and `verdict_error` its first
  line on every pull request it left out, and the listing still prints
- `waits_on`, `accept`, `parent`, `blocks`, and `answer_by`: the facts spec 094 gives an item
  that decide no holder, read from the rows the walk already read, as S-094-3, S-094-6's
  `accept`, S-094-14, and S-094-17 read them, with no read per item; each of `blocks`'s entries
  carries the waiting issue's `holder` as its `bucket`

| `walk` | When | `holder` | `until` |
|---|---|---|---|
| `hand` | the tick would hand it now, within its room (spec 116) | `agent` | null |
| `due` | the walk would hand it, behind the items it hands now | `agent` | null |
| `running` | a live session of the gate was handed it or claims it (S-116-7) | `agent` | null |
| `handed` | handed within `retry_hours` to a session that ended ok (D-87, D-159) | `agent` | `Hand.retried` |
| `backoff` | handed to a session that ended other than ok, in its backoff (D-100) | `attention` | the backoff's `until` |
| `idle` | an idle hand (D-87, D-111): until it changes, or what its waits names changes | `nobody`, `elsewhere` when its waits names another repo's item | the `idle_days` time when one is due, else null |
| `claimed` | a live claim of another holder (spec 102) | `agent` | the claim's `until` |
| `held` | a build row the questions limit holds (spec 120) | `maintainer` | null |
| `observe` | a land-stage row under `[autonomy] land = "observe"` | `maintainer` | null |
| `waiting` | no tier's row names it | the row's holder, below | null |

The statuses from `hand` to `observe` apply only to an item a tier's row names. An item no
tier's row names is `waiting` whatever hand `handed.json` still holds for it, so a pull request
parked for the maintainer's merge reads `waiting` with holder `maintainer` even when a hand or an
idle mark names it (D-153).

A `waiting` item's holder is the one its own row gives. For an issue it is triage_state.py's
`held_by` of its state's row (spec 127, shipmill/shipmill#2485), the table `triage_state.py
--states` prints. For a pull request, by its watch row: `NEEDS_DECISION` and `UNTRUSTED`
`maintainer`; `PRS_PARKED` `WITH_PERSON` `people`, or `maintainer` when labelled
`role:maintainer`, or `human`, which counts as it, in any case, and assigned the maintainer
(D-153, shipmill/shipmill#3946); `PRS_PARKED` `TO_MERGE` `maintainer`;
`PRS_PARKED` `WAITS_ON` `elsewhere` when one target is another repo's, else `nobody`;
`LAND_QUEUED` and `AGENT_DRAFT_HELD` `nobody`; a person's draft, in no row, `people`. This table
lives in `src/shipmill/walk.py`, beside the tiers, and nothing else holds a copy.

`reason` reads, by `walk`: `would hand: tier <n> <row>`; `due: after #<m>`; `running in
session <id>`; `handed to session <id> at <at> UTC, ended ok; handed again <when>`; `handed to session <id> at <at> UTC, ended <end>; retried after <until>
UTC`; `idle since <at> UTC: waits on <owner/name#N>` or `: handed again <when>`, `<when>` being the
words of the walk's own rule for it (spec 009, "Whether the gate is stuck or waits", #4028);
`claimed by <holder> until <until> UTC`; `questions limit: <k> wait on you`; `land is observe`;
`<state>: <note>` for an issue and `<row>: <detail>` for a pull request when `waiting`.

`--json` prints the decision's keys and, only on a dry run with `--walk`, beside them,
`"schema": 2` first, `repo`, `checkout` (the checkout it ran in), `totals`, `split` (spec 094's
seven holders, each item on its record's `holder`), and `items`, the records.

The text prints the decision's lines, then the repo, its totals, and `  open items: <n>`, then
the records by `--view`:

- `holder` (the default): each holder's label in spec 094's order (`needs attention`,
  `waits on you`, `agent takes it`, `waits on people`, `waits elsewhere`, `postponed`,
  `waits on nobody`) with its items, one line each, `  #N <kind> <walk>: <reason>`, and
  S-094-7's `[K wait behind it: #a, #b]` ordering kept
- `tier`: the records in the walk's order, by tier and row as the walk reads them, the items no
  tier's row names last, ascending, each line the same

Under a pull request whose verdict was read, either view prints `    merge gate: <VERDICT> at
<sha7>` and each of its lines indented beneath. `--json` is the same under both views. `--view`
on any other `gate` run exits 2 naming the flag.

### 2. `queue` is an alias of the listing

`shipmill queue [owner/name] [--json] [--view holder|tier] [--repo PATH]` runs
`gate owner/name --dry-run --walk` with the same `--json` and `--view`, and prints its output,
byte for byte, with its exit code. There is one read operation and two names for it:
`src/shipmill/queue.py` keeps no reading of the facts, no holder rule, no grouping, and no
text or JSON form of its own, and is removed where the CLI can call the listing directly.

The one thing `queue` chooses is the checkout the listing runs in, so it reads that checkout's
gate state:

- when this host runs a gate for the repo (a job `launchd.gate_repos` lists for it), that job's
  `WorkingDirectory`, so the walk reads the gate's own hands, claims, and launches
- otherwise the checkout `--repo PATH` names (default `.`), with its own state directory. A
  checkout no gate ran in holds no hands, claims, or launches, so the walk reads none, as that
  gate's first tick would. It is the same walk, never a reading of the GitHub facts alone: no
  `gate.seen`, no "facts alone" line, no record whose `walk` is null

It reads as `gate --dry-run` reads (spec 093) and writes nothing, on GitHub or on disk. A
checkout whose `.github/shipmill.toml` has no `[agents]` section has no walk: `queue` exits 2
with the gate's own message, as `gate --dry-run --walk` does there.

**`queue --fleet` is removed.** `queue --fleet` exits 2 before any read, saying the flag was
removed by spec 141 and that each repo is read by its own `queue owner/name`. A product's repos
are each read by their own walk.

### 3. `status --item` prints the walk's record of the item

`status --item REF` runs the same listing as `queue`, in the checkout `queue` would choose, and
prints, right after its first line, `  walk:    <walk>: <reason>` with the holder in
parentheses, and for a pull request `  verdict: <VERDICT> at <sha7> (pr_gate.py)` with the
verdict's lines beneath. Its `--json` carries the record's `walk`, `reason`, `until`,
`session`, `holder`, `verdict`, `verdict_error`, and the listing's `checkout`, each equal to
`queue --json`'s record of the item (S-094-8 holds through the one listing), and drops `via`,
`why`, and `clears`, raising its schema to 2. Its conditions, `step:`, `warning:`, `pr:`,
`blocks:`, and `closes:` lines stay specs 088 and 104's: they say what GitHub shows of the item,
and `conditions` keeps each condition's `who`, never a holder.

The `merge:` line (S-104-4) takes its ask row from the verdict once it is read: the row
`labelled needs-decision, or a zone at ask` applies only while the item is labelled
`needs-decision` or the verdict prints a `needs-decision:` line; with the verdict unread (its
`verdict_error` set), as S-104-4 says.

### What this supersedes

- S-094-1, S-094-2, S-094-7: `queue`'s own record and text, with `via`, `why`, `clears`, and
  `conditions` and the `via #M:` form, replaced by section 1's record and text, which `queue`
  prints
- S-094-4, S-094-5, and S-094-6's holder part: `queue`'s and `status --item`'s holder is the
  walk's (section 1's table), not one placed from conditions; they keep holding for `status
  --summary` alone (out of scope)
- S-094-8: `status --item --json` equals `queue`'s record of N in `walk`, `reason`, `until`,
  `session`, `holder`, `verdict`, `verdict_error`, `checkout`, `waits_on`, `accept`, `parent`,
  and `answer_by`; it keeps `conditions`, which `queue` no longer carries, and no `via`, `why`,
  or `clears`
- S-094-9: the schema of `queue --json` (the listing's) and `status --item --json` is 2, and no
  fleet object exists; S-094-14's and S-094-17's "the schema stays 1" go with it, their keys
  held by the listing's record
- S-094-10: `queue` always makes the listing's reads and one `pr_gate.py` run
- S-094-11, S-094-12, S-094-15: `queue --fleet` is removed, with its fleet object, its per-repo
  error entries and rate-limit stop, and its `blocks` across repos
- S-104-4: the ask row of `merge:` reads the verdict once it is read

### Decision to record

This departs from D-55 (`shipmill status` reports from GitHub, and the host's machinery is
`shipmill factory`'s), from D-154's clause that `queue` reads the repo's facts, and from D-58's
and D-154's walk that stops at the first untaken item and skips tiers 4 and 6, for a dry run's
listing only. The build records it with the next free number on its base once the maintainer
approves this spec:

- **D-n: queue is an alias of the gate's dry-run walk, and status --item reads the same walk**
- Rule: Who holds an open item, in `shipmill queue` and `shipmill status --item`, is what the
  gate's walk reads for it. `gate --dry-run --walk` lists every open issue and pull request with
  its walk status, holder, reason, the facts that decide no holder, and `pr_gate.py`'s verdict,
  reading every tier to its end and running `pr_gate.py` once on every open pull request, as
  JSON or as text grouped by holder (`--view tier` for the walk's order). `queue` is only an
  alias of that command: it keeps no computation, holder rule, fallback, or output of its own,
  and chooses only the checkout it runs in, this host's gate job's for the repo, else the one it
  is given, whose own state the walk reads. Without a gate job it runs the same walk; it never
  reads the GitHub facts alone. `queue --fleet` is removed; each repo is read by its own walk.
  `status --item` prints the same listing's record of its item. No command keeps a second rule
  for who holds an item. A real tick still walks as D-58, D-87, and D-154 say; D-55 and D-154
  stand otherwise, and `status --summary` keeps reading the facts
- Why: Two algorithms for who holds an item drifted: `queue` and `status --item` put a pull
  request on the maintainer while the gate held it for an incident, then `behind:`, then a hand
  retried the next day (#2407). The maintainer refused a second reading of the gate's facts on
  shipmill/shipmill#2428 and chose this design, then, on shipmill/shipmill#2637, made `queue`
  use the gate's own workflow with no second path and removed `queue --fleet`
- Applies to: `src/shipmill/gate.py`, `src/shipmill/walk.py`, `src/shipmill/queue.py`,
  `src/shipmill/item_status.py`, `src/shipmill/status.py`, `src/shipmill/cli.py`,
  `docs/specs/094-status-records.md`, `docs/specs/104-status-item-why.md`, `shipmill queue`,
  `shipmill status --item`, `shipmill gate --dry-run --walk`
- Supersedes: none; refines D-55 and D-154 as above

## Acceptance criteria

- S-141-1: `gate --dry-run --walk --json` on fixture facts prints `"schema": 2` first, `repo`, `checkout`, `totals`, `split`, and `items`, one record per open issue and pull request, ascending, each with `number`, `kind`, `row`, `tier`, `state`, `walk`, `reason`, `until`, `session`, `holder`, `verdict`, `verdict_error`, `waits_on`, `accept`, `parent`, `blocks`, and `answer_by`, read with no read per item; its `action`, `reason`, `work`, and exit code equal those `gate --dry-run --walk` gives on main before this spec on the same facts and state, the walk forced as today; a real tick and a dry run without `--walk` print none of these keys and make no read the listing needs
- S-141-2: on fixture state, each `walk` status of the table is given to its case with its `holder` and `until`: a hand within `retry_hours = 24` at 09:12 that ended ok reads `handed` until the next day's 09:12, one that ended in an error's backoff reads `backoff` until the backoff's `until`, a live session's item `running`, an idle hand `idle` with its waits, another holder's claim `claimed` until its `until`, a build row the questions limit holds `held`, a land-stage row under land observe `observe`, the item the tick hands `hand`, and the next item the walk would hand `due`
  - Amended by #4051 (spec 149 section 7, D-271): each case still reads its `walk`, `reason`, `until` and `session` as here, and its table holder as its record's `own`; its `holder` is what its conditions give, as `items show` works it out (S-162-35), and is the same with and without the hand, backoff, session, claim, idle hand or land observe (S-149-13)
- S-141-3: the listing reads tiers 4 and 6 and every open issue's triage_state.py reading even when the list read shows no item due, and the decision it prints still skips them as D-154 says
- S-141-4: a `waiting` issue's `holder` is triage_state.py's `held_by` of its state, a person's item assigned the maintainer `maintainer`; a `waiting` pull request's `holder` follows section 1's row table, a pull request labelled `role:maintainer` or `human`, in any case, and assigned the maintainer `maintainer` (D-153, shipmill/shipmill#3946)
  - Amended by #4046 (spec 162 section 9): this is the holder an item's state names, which the gate's listing and the tick's items read as here; `shipmill items show` reads it only for a node with no condition, and otherwise gives the `who` of the node's first condition in S-094-5's order, so a pull request whose head isn't judged yet reads `agent` there, not `nobody`
  - Amended by #4051 (spec 149 section 7, D-271): the gate's listing and the tick's items too read this holder only for an item with no condition, and otherwise the `who` of its first condition in S-094-5's order, so a pull request whose head isn't judged yet reads `agent` in the listing as in `items show`; the rows of the table are unchanged
- S-141-5: the listing reads `script pr-gate` once, with every open pull request's number, the arguments `script_pr__gate.listing_verdicts` builds, and neither `--park` nor `--wait`; each pull request's `verdict` carries its verdict word, head, and lines, so a pull request `pr_gate.py` reads BLOCKED for an open incident and for `behind:` carries both lines; a read that is refused leaves `verdict` null with `verdict_error` set on each pull request and the listing still prints
- S-141-6: the text of `gate --dry-run --walk` prints the decision's lines, the repo, its totals, and `open items: <n>`, then by default spec 094's holder labels in order with one `#N <kind> <walk>: <reason>` line per item and S-094-7's `[K wait behind it: ...]` order, and under `--view tier` the same lines in the walk's tier and row order with untiered items last; each view prints `merge gate: <VERDICT> at <sha7>` and its lines under each pull request whose verdict was read; `--json` is byte-for-byte the same under both views, and `--view` on a `gate` run without `--dry-run --walk` exits 2 naming the flag
- S-141-7: dropped in #3048, see D-205: on a host whose launchd jobs include a gate of the repo, `queue`, `queue --json`, and `queue --view tier` print byte for byte what `gate owner/name --dry-run --walk` with the same flags prints in that job's `WorkingDirectory` on the same facts and state, with its exit code; `src/shipmill/queue.py` holds no holder rule, record builder, grouping, or output form, and a test asserts `queue` reaches GitHub only through the listing
- S-141-8: `queue` writes nothing: no `gh` write, no `shipmill gh`, and no file in the gate's state directory or elsewhere; it reads as `gate --dry-run` reads
  - Amended in #3086 (D-205): `queue` went in #3048; the criterion holds for the walk it ran, `gate --dry-run --walk`, which writes nothing and reads as `gate --dry-run` reads
- S-141-9: dropped in #3048, see D-205: on a host with no gate job of the repo, `queue --json` prints what `gate owner/name --dry-run --walk --json` prints in the `--repo` checkout (default `.`), its walk reading that checkout's state directory: with no hands, claims, or launches there, every record's `walk` is one of `hand`, `due`, `held`, `observe`, or `waiting` with its table holder, its `verdict` read, and no record has a null `walk`; it prints no `gate.seen` and no "facts alone" line, and in a checkout whose config has no `[agents]` section it exits 2 with the gate's message
- S-141-10: dropped in #3048, see D-205: `queue --fleet`, with or without `--json`, exits 2 before any read, naming spec 141's removal and `queue owner/name` per repo
- S-141-11: dropped in #3048, see D-205: `status --item N` prints `walk:` with the record's status, reason, and holder after its first line, and for a pull request `verdict:` with its lines; its `--json` carries `"schema": 2` and the same `walk`, `reason`, `until`, `session`, `holder`, `verdict`, `verdict_error`, and `checkout` as `queue --json`'s record of N, and no `via`, `why`, or `clears`, with and without a gate job of the repo on the host
- S-141-12: dropped in #3048, see D-205: with the verdict read, a pull request with a zone at `ask`, no `needs-decision` label, and a verdict that prints no `needs-decision:` line reads the `merge:` row after the ask row that applies; labelled `needs-decision` or with a `needs-decision:` line, the ask row; with the verdict unread, as S-104-4 says
- S-141-13: on the fixture of shipmill/shipmill#2407's evidence (a spec pull request answered, the label off, an open incident on production's latest deploy, the head behind `origin/main`, and a hand that ended ok at 09:12 with `retry_hours = 24`), `queue` and `status --item` both read it `handed` until the next day's 09:12 with holder `agent`, under `agent takes it`, never under `waits on you`, and both print its verdict's incident and `behind:` lines
  - Amended in #3086 (D-205): `queue` and `status --item` went in #3048; the evidence now reads through the gate's own listing, `gate --dry-run --walk`, as `handed` until the next day's 09:12 with holder `agent`, its verdict's incident and `behind:` lines printed
  - Amended by #4051 (spec 149 section 7, D-271): it reads `handed` until the next day's 09:12 with its verdict's incident and `behind:` lines printed as before; its `holder` is what its conditions give, not `agent` for the hand: with no refusal of the verdict naming the maintainer's step it has no condition and reads the holder its row names, the same with the hand in `handed.json` as without it, and it is under `waits on you` only when a refusal names the maintainer's step

## Out of scope

- `status --summary`: its split keeps spec 094's placement from the facts (S-094-4, S-094-5, S-094-13) until a later spec moves it onto the walk
- Reads of more than one repo: `queue --fleet` is removed, and a product's repos are each read by their own `queue`
- Changing what the walk hands, or when: the listing reads; whether a closed incident counts as a change for the change check (#2407's last point) is the walk's own question (D-87), for its own issue
- Changing what `pr_gate.py` decides or prints: the listing reads its verdict only
- A gate run outside launchd (by hand, or from another job runner): `queue` picks a gate's checkout only from the jobs `launchd.gate_repos` lists; a gate run by hand in the checkout `queue` is given is still read there, through that checkout's state
- The reads' cost: every `queue` makes a dry run's walk and one `pr_gate.py` run, more than S-094-10's one read; a cheaper read of the walk, such as the last tick's records, is a later spec

## Decisions relied on

- D-16
- D-48
- D-55
- D-58
- D-87
- D-100
- D-111
- D-153
- D-154
- D-159

## Issues

- shipmill/shipmill#2850: S-141-1, S-141-2, S-141-3, S-141-4, S-141-5, S-141-6
- shipmill/shipmill#2851: S-141-7, S-141-8, S-141-9, S-141-10
- shipmill/shipmill#2852: S-141-11, S-141-12, S-141-13

## Verification

Checked on main at 6ca2a4e3 (release 0.324.0), where #2854 and #2855 landed the three build
issues (#2850's listing came in through #2854's stack). `specs.py coverage --spec 141` names a
test for every criterion, and the 51 tests matching `s141` pass. The live reads ran
`uvx shipmill==0.324.0` against shipmill/shipmill on 2026-12-14, in a fresh clone of main whose
state directory held no hands, claims or launches, since the gate job's checkout had a session
running at the time and its tick stops at RUNNING before the walk (a limit stated on #2853).
Nothing was written to GitHub.

- S-141-1: `gate shipmill/shipmill --dry-run --walk --json` in the clone exits 0 and prints
  `"schema": 2` first, then `repo`, `checkout`, `totals` (157 issues, 17 pulls), `split` and
  `items`: 174 records in ascending order, each with the criterion's keys (and `note`), then the
  tick's own `action`, `reason` and `work`; the equality with main before the spec, and a real
  tick or a dry run without `--walk` printing none of these keys, read through
  `test_s141_1_*`; holds
- S-141-2: the live walk gives `hand` (#2407, then #2892 on the next run), `claimed` (#2890,
  claimed by the gate's session until its `until`), `held` (33) and `waiting` (139), no record
  with a null `walk`, and the gate job's own walk read #2407 `handed` (S-141-11); the `backoff`, `running`, `idle`, `observe` and `due` cases need
  hands, sessions and observe state the clone lacks and read through `test_s141_2_*`; holds
- S-141-3: the run's decision launched tier 6 (ISSUES UNBLOCKED, #2407) and the listing carries
  34 tier 4 and 6 records with their triage_state.py states and notes; the list read showing
  nothing due reads through `test_s141_3_*`; holds
- S-141-4: the 139 `waiting` records hold `maintainer` (24), `nobody` (106) and `postponed` (9),
  each its row's; triage_state.py's `held_by` and the `role:maintainer` pull request read through
  `test_s141_4_*`; holds
- S-141-5: all 17 pull requests carry a `verdict` with `verdict`, `head` and `lines` from one
  `pr_gate.py` run (BLOCKED, NEEDS_DECISION, UNREVIEWED, PENDING, READY), `verdict_error` null;
  no pull request was behind or under an incident that day, so the incident and `behind:` lines,
  the single run without `--park` or `--wait`, and the exit 2 read through `test_s141_5_*`; holds
- S-141-6: the text run prints the decision's lines, `shipmill/shipmill: 156 open issues, 17
  pull requests`, `open items: 173`, then the holder labels in spec 094's order with one
  `#N <kind> <walk>: <reason>` line per item (173), and `merge gate: BLOCKED at 8c43648` under
  #2892; `--view tier` prints the same 173 lines under `tier 3 PRS_OPEN`, `tier 6 ISSUES
  UNBLOCKED`, `tier 6 ISSUES_OPEN`, then `no tier`; `gate shipmill/shipmill --view tier` exits 2
  with `--view orders the listing of gate --dry-run --walk alone`; the byte-equal `--json`
  reads through `test_s141_6_*`; holds
- S-141-7: dropped in #3048, see D-205: read `_queue_gate` and `_listing_argv` in `src/shipmill/cli.py`: `queue` rewrites its
  argv to `gate owner/name --dry-run --walk` with its `--json` and `--view`, run in the
  `WorkingDirectory` of the repo's launchd gate job (`dev.shipmill.gate.shipmill.shipmill` on
  this host, its checkout `~/.local/share/shipmill/gates/shipmill/shipmill`, where `status
  --item 2407 --json` read), and keeps no holder rule, record builder, grouping or output form; there is no
  `src/shipmill/queue.py`; holds
- S-141-8: the dry runs in the clone left its worktree clean and wrote no file under its state
  directory; no gh write runs on the path, read through `test_s141_8_*`; holds
- S-141-9: dropped in #3048, see D-205: read `_queue_gate`: with no gate job, the argv runs in the `--repo` checkout and loads
  its `[agents]` first, so a checkout without one exits 2 with the gate's message; the clone's
  walk, with no hands, claims or launches of its own, gave every record a `walk` of the table and
  every pull request's verdict; holds
- S-141-10: dropped in #3048, see D-205: `queue --fleet` and `queue --fleet --json` each exit 2 at once with `queue --fleet was
  removed by spec 141: each repo is read by its own walk; run uvx shipmill==0.324.0 queue
  owner/name for each repo`; holds
- S-141-11: dropped in #3048, see D-205: `status shipmill/shipmill --item 2407` prints `walk:` right after its first line;
  while the gate job's checkout ran a session it read `unread: ... the tick stopped at RUNNING
  before its walk`, as `test_s141_11_a_gate_job_the_listing_cant_run_in_reads_the_walk_unread`
  says. Its `--json` a few minutes later, the gate idle, carries `"schema": 2`, `walk` `handed`
  (to session d754efe3 at 15:59 UTC, ended ok) `until` 2026-12-15 15:59 UTC, `holder` `agent`,
  `session`, `verdict` null, `verdict_error` null, `checkout` the gate job's
  `~/.local/share/shipmill/gates/shipmill/shipmill`, and no `via`, `why` or `clears`; the record
  equal to `queue --json`'s reads through `test_s141_11_*`; holds
- S-141-12: dropped in #3048, see D-205: the ask and `merge:` row order reads through `test_s141_12_*`, every case of it, since
  no open pull request had a zone at `ask` with a verdict that day; holds
- S-141-13: #2407's own evidence (the answered spec PR, the incident, the head behind, the hand at
  09:12) no longer stands, so it reads through
  `test_s141_13_2407s_evidence_reads_handed_on_the_agent_in_the_listing`, which builds
  it and asserts `handed` until the next day's 09:12 on `agent` in the gate's listing (#3086), with the
  incident and `behind:` lines; holds
