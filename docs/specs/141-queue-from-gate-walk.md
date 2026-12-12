# S-141: queue and status --item print the gate's own walk of every open item

status: approved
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
this spec's design: `queue` and `status --item` are derived from the gate's own walk.
`gate --dry-run --walk` lists every open item, the blocked ones, the handed ones with their
retry time, and the pull requests `pr_gate.py` holds (an incident, behind), each with the
reason the gate takes or skips it, and `queue` prints that. Without a gate on the host, `queue`
says it shows the GitHub facts alone. `queue --fleet` stays, the one command that shows what
waits on the maintainer across every gated repo of the host: each repo's entry is that repo's
`queue`, read from its gate's walk.

## Behaviour

Adds: `items`, `verdict`, `verdict_error`, `walk:`, `verdict:`, `gate`, `"schema": 2`, and the walk statuses `hand`, `due`, `running`, `handed`, `backoff`, `idle`, `claimed`, `held`, `observe`, `waiting`; it adds no file and no setting, and the files it reads are of the gate's state directory: `handed.json`, `gate.json`, `sweep.json`, `cursor.json`

This changes `shipmill gate` (`src/shipmill/gate.py`, `src/shipmill/walk.py`),
`shipmill queue` (`src/shipmill/queue.py`, spec 094), `shipmill status --item`
(`src/shipmill/item_status.py`, `src/shipmill/status.py`, specs 088, 094, 104), and the CLI
(`src/shipmill/cli.py`). It reads `skills/github-pr-triage/scripts/pr_gate.py`'s verdict and
`skills/github-issue-triage/scripts/triage_state.py`'s state rows; it changes neither. It
writes nothing on GitHub or on disk.

### 1. `gate --dry-run --walk` lists every open item

`shipmill gate owner/name --dry-run --walk [--json]` decides what a tick would hand exactly as
it does today, the walk forced whether or not anything changed (specs 046, 103), then lists every open issue and pull request of the repo with the walk's reading of it.
A real tick, and a dry run without `--walk`, list nothing and read nothing more: the listing is
a dry run's alone, so D-58's walk that stops at the first untaken item, and D-154's skip of
tiers 4 and 6, still hold for every tick that can hand work.

To list, the dry run reads every tier to its end, tiers 4 and 6 whatever the list read shows
(D-154 skips them only for a tick that hands), and reads triage_state.py's reading of every
open issue, which its tier 6 read already gives. It runs the wheel's `pr_gate.py` once, on the
numbers of every open pull request in one process, with the arguments
`src/shipmill/merge_gate.py`'s `gate_command` builds (`-R`, `--checkout` the gate's checkout,
`--bot-login` the App's login) and neither `--park` nor `--wait`, so it writes nothing. The
decision it prints, the hands it would make, and its exit code are those `gate --dry-run --walk`
gives today on the same facts and state.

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
`role:maintainer` and assigned the maintainer (D-153); `PRS_PARKED` `TO_MERGE` `maintainer`;
`PRS_PARKED` `WAITS_ON` `elsewhere` when one target is another repo's, else `nobody`;
`LAND_QUEUED` and `AGENT_DRAFT_HELD` `nobody`; a person's draft, in no row, `people`. This table
lives in `src/shipmill/walk.py`, beside the tiers, and nothing else holds a copy.

`reason` reads, by `walk`: `would hand: tier <n> <row>`; `due: after #<m>`; `running in
session <id>`; `handed to session <id> at <at> UTC, ended ok; handed again after <until> UTC,
or when it changes`; `handed to session <id> at <at> UTC, ended <end>; retried after <until>
UTC`; `idle since <at> UTC: waits on <owner/name#N>` or `: handed again once it changes`;
`claimed by <holder> until <until> UTC`; `questions limit: <k> wait on you`; `land is observe`;
`<state>: <note>` for an issue and `<row>: <detail>` for a pull request when `waiting`.

The text prints, after the decision's lines, `  open items: <n>`, then one line per record,
`  #N <kind> <walk>: <reason>`, and under a pull request whose verdict was read,
`    merge gate: <VERDICT> at <sha7>` and each of its lines indented beneath. `--json` carries the
records as `items`, beside the record's other keys, only on a dry run with `--walk`.

### 2. `queue` prints the walk

`shipmill queue [owner/name] [--json] [--repo PATH]` reads one repo. When this host runs a gate
for it (a job `launchd.gate_repos` lists for that repo), `queue` runs the listing of section 1 in
the gate's checkout (the job's `WorkingDirectory`) and its state directory, as a dry run with
`--walk`, reading with the host's `gh` login as `queue` reads today and minting no token, and
prints its records. It decides no holder of its own.

`queue --json` prints `{"schema": 2, "repo": "owner/name", "gate": {"seen": true, "checkout":
"<path>", "decision": "<the dry run's decision line>"}, "totals": {...}, "split": {...},
"items": [...]}`. `split` keeps spec 094's seven holders, each item on its record's `holder`.
Each record is section 1's (`number`, `kind`, `row`, `tier`, `state`, `walk`, `reason`,
`until`, `session`, `holder`, `verdict`, `verdict_error`) plus the facts spec 094 gives it that
decide no holder: `waits_on`, `accept`, `parent`, `blocks`, and `answer_by`, read as S-094-3,
S-094-6, S-094-14, and S-094-17 read them. `via`, `why`, `clears`, and `conditions` are gone: a
record placed through another item and a condition's own holder were the second algorithm. The
schema is 2 since keys are removed and `holder` now means the gate's reading (S-094-9).

The text prints the repo, its totals, and the gate's decision line, then each holder's label in
spec 094's order with its items, one line each, `#N <kind> <walk>: <reason>`, with the verdict's
`merge gate:` line under a pull request as in section 1, and the `[K wait behind it: #a, #b]`
ordering of S-094-7 kept.

**Without a gate on the host**, `queue` prints the same records with `gate` `{"seen": false,
"why": "no gate job of owner/name on this host"}` and every record's `walk`, `reason`, `until`,
`session`, and `verdict` null: no hands, claims, room, or merge-gate verdict can be seen. Its
`holder` is then the `waiting` holder of section 1's table, read from the same rows, for every
item. The text's first line after the repo says `no gate of owner/name on this host: the GitHub
facts alone, without the gate's hands or the merge gate's verdicts`, and each item line reads
`#N <kind>: <state or row>: <note>`.

**`queue --fleet`** stays spec 094's fleet form (S-094-11, S-094-12, S-094-15): it reads every
gate job `launchd.gate_repos` lists, in plist order, one repo at a time, and each entry of
`{"schema": 2, "repos": [...]}` is that repo's `queue --json` object of this section. Per repo,
that is this host's gate's walk of it, the listing of section 1 run in that job's checkout and
state directory, or, when a repo's gate is not seen there, the GitHub facts alone as above,
with its `gate` `{"seen": false, ...}`. A repo whose read fails is its `error` entry, and a read
that fails on GitHub's rate limit stops the reads after it, as S-094-12 says; each item's
`blocks` still lists the open issues of every repo the fleet read that wait on it (S-094-15).
The text prints each repo's `queue` text in turn.

### 3. `status --item` prints the walk's record of the item

`status --item REF` runs the same listing as `queue` on the same host and prints, right after
its first line, `  walk:    <walk>: <reason>` with the holder in parentheses, and for a pull
request `  verdict: <VERDICT> at <sha7> (pr_gate.py)` with the verdict's lines beneath; without
a gate on the host, `  walk:    unseen: no gate of owner/name on this host`. Its `--json` carries
the record's `walk`, `reason`, `until`, `session`, `holder`, `verdict`, `verdict_error`, and the
`gate` object, each equal to `queue --json`'s record of the item (S-094-8 holds through the one
listing), and drops `via`, `why`, and `clears`, raising its schema to 2. Its conditions,
`step:`, `warning:`, `pr:`, `blocks:`, and `closes:` lines stay specs 088 and 104's: they say
what GitHub shows of the item, and `conditions` keeps each condition's `who`, never a holder.

The `merge:` line (S-104-4) takes its ask row from the verdict once it is read: the row
`labelled needs-decision, or a zone at ask` applies only while the item is labelled
`needs-decision` or the verdict prints a `needs-decision:` line; with the verdict unread, as
S-104-4 says.

### What this supersedes

- S-094-1, S-094-2, S-094-7: the record's `via`, `why`, `clears`, and `conditions`, and the
  text's `via #M:` form, replaced by section 2's record and line
- S-094-4, S-094-5, and S-094-6's holder part: `queue`'s and `status --item`'s holder is the
  walk's (section 1's table), not one placed from conditions; they keep holding for `status
  --summary` alone (out of scope)
- S-094-8: `status --item --json` equals `queue`'s record of N in `walk`, `reason`, `until`,
  `session`, `holder`, `verdict`, `verdict_error`, `gate`, `waits_on`, `accept`, `parent`, and
  `answer_by`; it keeps `conditions`, which `queue` no longer carries, and no `via`, `why`, or
  `clears`
- S-094-9: the schema of `queue --json`, `queue --fleet --json`, and `status --item --json` is
  2, so the fleet object S-094-11 prints carries `"schema": 2`; S-094-11's form, order, and
  one-at-a-time read, S-094-12, and S-094-15 hold
- S-094-10: on a host with a gate, `queue` makes the walk's reads and one `pr_gate.py` run;
  without one, its one read of the facts stays as S-094-10 says
- S-104-4: the ask row of `merge:` reads the verdict once it is read

### Decision to record

This departs from D-55 (`shipmill status` reports from GitHub, and the host's machinery is
`shipmill factory`'s), from D-154's clause that `queue` reads the repo's facts, and from D-58's
and D-154's walk that stops at the first untaken item and skips tiers 4 and 6, for a dry run's
listing only. The build records it with the next free number on its base once the maintainer
approves this spec:

- **D-n: queue and status --item take who holds an item from the gate's own walk**
- Rule: Who holds an open item, in `shipmill queue` and `shipmill status --item`, is what the
  gate's walk reads for it: `gate --dry-run --walk` lists every open issue and pull request with
  its walk status, holder, reason, and `pr_gate.py`'s verdict, reading every tier to its end and
  running `pr_gate.py` once on every open pull request, and `queue` and `status --item` print
  that listing, run in the checkout and state directory of this host's gate job of the repo.
  Without such a job they print the GitHub facts alone and say so, with each item's holder its
  own row's. No command keeps a second rule for who holds an item. A real tick still walks as
  D-58, D-87, and D-154 say; D-55 and D-154 stand otherwise, and `status --summary` keeps reading
  the facts. `queue --fleet` prints each gated repo's `queue`, so it reads every gate's walk
- Why: Two algorithms for who holds an item drifted: `queue` and `status --item` put a pull
  request on the maintainer while the gate held it for an incident, then `behind:`, then a hand
  retried the next day (#2407). The maintainer refused a second reading of the gate's facts on
  shipmill/shipmill#2428 and chose this design
- Applies to: `src/shipmill/gate.py`, `src/shipmill/walk.py`, `src/shipmill/queue.py`,
  `src/shipmill/item_status.py`, `src/shipmill/status.py`, `src/shipmill/cli.py`,
  `docs/specs/094-status-records.md`, `docs/specs/104-status-item-why.md`, `shipmill queue`,
  `shipmill status --item`, `shipmill gate --dry-run --walk`
- Supersedes: none; refines D-55 and D-154 as above

## Acceptance criteria

- S-141-1: `gate --dry-run --walk --json` on fixture facts prints `items`, one record per open issue and pull request, ascending, each with `number`, `kind`, `row`, `tier`, `state`, `walk`, `reason`, `until`, `session`, `holder`, `verdict`, and `verdict_error`; its `action`, `reason`, `work`, and exit code equal those `gate --dry-run --walk` gives on main before this spec on the same facts and state, the walk forced as today; a real tick and a dry run without `--walk` print no `items` and make no read the listing needs
- S-141-2: on fixture state, each `walk` status of the table is given to its case with its `holder` and `until`: a hand within `retry_hours = 24` at 09:12 that ended ok reads `handed` until the next day's 09:12, one that ended in an error's backoff reads `backoff` until the backoff's `until`, a live session's item `running`, an idle hand `idle` with its waits, another holder's claim `claimed` until its `until`, a build row the questions limit holds `held`, a land-stage row under land observe `observe`, the item the tick hands `hand`, and the next item the walk would hand `due`
- S-141-3: the listing reads tiers 4 and 6 and every open issue's triage_state.py reading even when the list read shows no item due, and the decision it prints still skips them as D-154 says
- S-141-4: a `waiting` issue's `holder` is triage_state.py's `held_by` of its state, a person's item assigned the maintainer `maintainer`; a `waiting` pull request's `holder` follows section 1's row table, a pull request labelled `role:maintainer` and assigned the maintainer `maintainer` (D-153)
- S-141-5: the listing runs `pr_gate.py` once, with every open pull request's number, the arguments `merge_gate.gate_command` builds, and neither `--park` nor `--wait`; each pull request's `verdict` carries its verdict word, head, and lines, so a pull request `pr_gate.py` reads BLOCKED for an open incident and for `behind:` carries both lines; a run that exits 2 leaves `verdict` null with `verdict_error` set on each pull request and the listing still prints
- S-141-6: the text of `gate --dry-run --walk` prints `open items: <n>` and one `#N <kind> <walk>: <reason>` line per record, with `merge gate: <VERDICT> at <sha7>` and its lines under each pull request whose verdict was read
- S-141-7: on a host whose launchd jobs include a gate of the repo, `queue --json` prints `"schema": 2`, `gate.seen` true with the gate's checkout and decision line, and records equal to that gate's `gate --dry-run --walk --json` `items` on the same facts, each with `waits_on`, `accept`, `parent`, `blocks`, and `answer_by` as spec 094 reads them, and none with `via`, `why`, `clears`, or `conditions`; `split` puts each item on its record's `holder`
- S-141-8: `queue` reads with the host's `gh` login, mints no token, and writes nothing: no `gh` write, no `shipmill gh`, and no file in the gate's state directory or elsewhere
- S-141-9: on a host with no gate job of the repo, `queue --json` prints `gate` `{"seen": false, "why": ...}`, every record's `walk`, `reason`, `until`, `session`, and `verdict` null and its `holder` the `waiting` holder of its row, and the text says `no gate of owner/name on this host: the GitHub facts alone, without the gate's hands or the merge gate's verdicts`; it runs no `pr_gate.py` and keeps S-094-10's one read
- S-141-10: the text of `queue` prints the repo, its totals, and the gate's decision line, then spec 094's holder labels in order with one `#N <kind> <walk>: <reason>` line per item, the verdict's `merge gate:` line under a pull request, and S-094-7's `[K wait behind it: ...]` order
- S-141-11: on a host with two gate jobs, `queue --fleet --json` prints `{"schema": 2, "repos": [...]}` in plist order, each entry equal to that repo's `queue --json` on the same facts, its records from that job's `gate --dry-run --walk` listing, read one repo at a time; a repo whose gate is not seen is the GitHub facts alone with `gate.seen` false, a failed read its `error` entry with exit 2, and each item's `blocks` lists another repo's waiting issues as S-094-15 says
- S-141-12: `status --item N` prints `walk:` with the record's status, reason, and holder after its first line, and for a pull request `verdict:` with its lines; its `--json` carries `"schema": 2` and the same `walk`, `reason`, `until`, `session`, `holder`, `verdict`, `verdict_error`, and `gate` as `queue --json`'s record of N, and no `via`, `why`, or `clears`; without a gate it prints `walk:    unseen: no gate of owner/name on this host` and exits 0
- S-141-13: with the verdict read, a pull request with a zone at `ask`, no `needs-decision` label, and a verdict that prints no `needs-decision:` line reads the `merge:` row after the ask row that applies; labelled `needs-decision` or with a `needs-decision:` line, the ask row; with the verdict unread, as S-104-4 says
- S-141-14: on the fixture of shipmill/shipmill#2407's evidence (a spec pull request answered, the label off, an open incident on production's latest deploy, the head behind `origin/main`, and a hand that ended ok at 09:12 with `retry_hours = 24`), `queue` and `status --item` both read it `handed` until the next day's 09:12 with holder `agent`, under `agent takes it`, never under `waits on you`, and both print its verdict's incident and `behind:` lines

## Out of scope

- `status --summary`: its split keeps spec 094's placement from the facts (S-094-4, S-094-5, S-094-13) until a later spec moves it onto the walk
- Reads of more than one repo beyond `queue --fleet`'s gate jobs: a product's repos or one installation's in one `queue` read are a later spec
- Changing what the walk hands, or when: the listing reads; whether a closed incident counts as a change for the change check (#2407's last point) is the walk's own question (D-87), for its own issue
- Changing what `pr_gate.py` decides or prints: the listing reads its verdict only
- A gate run outside launchd (by hand, or from another job runner): `queue` reads only the gates `launchd.gate_repos` lists
- The reads' cost: a `queue` on a gated host makes a dry run's walk and one `pr_gate.py` run, more than S-094-10's one read, and `queue --fleet` that per gated repo; a cheaper read of the walk is a later spec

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

The build issues, filled in once they are filed: one `- owner/repo#N: S-NNN-1, S-NNN-2` per
line, naming the criteria that issue delivers. Each criterion belongs to exactly one.

## Verification

Filled in when the spec reaches `built`: one line per criterion id, saying how it was
checked against the default branch (beyond its tests) and the result.
