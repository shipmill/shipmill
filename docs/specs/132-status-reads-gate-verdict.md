# S-132: status --item and queue name the merge gate's verdict, an open incident, and the gate's hand of the item

status: approved
serves: G-23

## Problem

`shipmill status --item` (spec 088) and `shipmill queue` (spec 094) build their answer from
the repo's GitHub facts only, so they can name the wrong holder for an item the gate holds for
a reason they don't read (shipmill/shipmill#2407, under the accepted opportunity
shipmill/shipmill#2363, goal G-23: every fact the gate starts work from has one source, read
alike by the gate, the skills and `status`).

- **The merge gate's verdict.** An open incident on production's latest deploy (#1481: only a
  revert or a hotfix lands) and a head that lacks its base's tip (D-119's `behind:` line) are
  decided only by github-pr-triage's `pr_gate.py`. Neither command mentions an incident, and
  both read "behind" only from GitHub's merge state, which says `BEHIND` only when branch
  protection requires an up-to-date branch. `status --item`'s `merge:` line (spec 104) reads
  the zones at `ask` from `decide classify` and says `a gate session, once you answer its
  question`, even after `pr_gate.py` counted the maintainer's answer
- **The gate's hand of the item.** `handed.json` says which session an item was handed to and
  when the walk hands it again; `status` reads it only for an idle hand or an error's backoff
  (watch_state.py's `GATE_IDLE` and `GATE_RETRY` rows). A hand whose session ended ok and wrote
  on the item waits for `[agents] retry_hours` or a change, and neither command says so

On 2026-12-07, in a repo with `[autonomy] land = "propose"`, a spec pull request was held for
each of these in turn while both commands put it under "waits on you", waiting on an answer the
maintainer had already given: first an open incident, then `behind:`, then a hand the walk would
retry only the next day. The three facts were found only in the gate's review comment, by
running `pr_gate.py` by hand, and with `shipmill gate --dry-run --walk`.

## Behaviour

This extends `shipmill status --item REF [--json]` (`src/shipmill/item_status.py`, specs 088,
094, 104) and `shipmill queue [--json] [--fleet]` (`src/shipmill/queue.py`, spec 094). Both
still read only: no `gh` command that writes, no `shipmill gh`, and no file written (S-088-12).
A read added here that fails prints `unread: <why>` where its line would be, and the command
still exits 0 whenever it explained the item, as spec 104 says.

Adds: `verdict:`, `hand:`, `walk:`, `verdict`, `verdict_error`, `hands`, `walk`; and it reads `handed.json` and `gate.json`, files of the gate's state directory, never of the tree

```
shipmill/shipmill#2390 (https://github.com/shipmill/shipmill/pull/2390): to land
  why:     incident: #2388 is open on production's latest deploy, v0.262.0: only a revert or a hotfix lands
           clears: an event (#2388 closing)
  merge:   the maintainer once it is labelled shipmill-ready (land is propose): gh pr merge 2390 -R shipmill/shipmill --squash
  verdict: BLOCKED at 1a2b3c4 (pr_gate.py)
           behind: the head lacks origin/main at 9f8e7d6
           clears: an agent (a gate session rebases it onto origin/main, and its CI runs again)
  hand:    session 5e6f7a8b, handed 2026-12-07 09:12 UTC, ended ok; not handed again before 2026-12-08 09:12 UTC
```

The new lines come after the conditions and a pull request's `merge:` line, and before spec
104's `step:`, `warning:`, `pr:`, `blocks:` and `closes:`, in the order `verdict:`, `hand:`,
each only when it has something to say.

### An open incident: a condition in both commands

With `[environments]` in the config on the default branch, an open pull request that is not a
draft carries the condition `incident: #N is open on <environment>'s latest deploy, <tag>: only
a revert or a hotfix lands`, who `event`, clears `#N closing`, while `pr_gate.py` would hold it
for that incident once nothing else did: an open issue labelled `[operate] incident_label`
(`incident` by default) opened after the environment's newest deployment started or naming its
tag or commit as a whole word (#1481), and the pull request not one that lands through it, a
revert or a hotfix. The reading is `pr_gate.py`'s own code (`Incidents`, `latest_deploy`, and
`lands_through_incident` in `skills/github-pr-triage/scripts/pr_gate.py`), never a copy of its
rules. It costs one deployments read per environment and one list of the open incidents per
command, never a read per item, so `queue` keeps S-094-10. A repo without `[environments]` reads
neither and adds no condition. The condition's holder is `nobody`, as S-094-4 places any other
event, and `queue` and `status --item` give it alike (S-094-8).

### The merge gate's verdict: `verdict:` in `status --item`

For an open pull request item, `status --item` runs the wheel's `pr_gate.py` once on it, the
command `src/shipmill/merge_gate.py`'s `gate_command` builds for a merge as the App (`-R
<repo> --checkout <checkout> --bot-login <the App's login>`), with no `--park` and no
`--wait`, so the gate writes nothing. It needs what the `merge:` line needs (S-104-6): a
checkout of the item's repo with `origin/HEAD` set and a `.github/shipmill.toml` there. The
verdict line (`#N <VERDICT> ...`, read as `merge_gate.py` reads it) prints `verdict: <VERDICT> at
<sha7> (pr_gate.py)`, the head its `head=` names. Each indented line under it (`render` in
`pr_gate.py`) prints beneath, by its kind, the word or words before its first `: `, with the
`clears:` line of its row:

| Kind | who | clears |
|---|---|---|
| `behind` | agent | `a gate session rebases it onto origin/<base>, and its CI runs again` |
| `decided` | agent | `a gate session takes up the veto` |
| `unreviewed` | agent | `a gate session reviews the head and records it` |
| `refused` | agent | `a gate session fixes what it names` |
| `base` followed by `red` | agent | `the default branch's failure is repaired` |
| `base` followed by `pending` | event | `the rerun on the default branch finishing` |
| `revert` | maintainer | `merge it by hand, or set [autonomy] revert = "act"` |
| `needs-decision`, `files`, `spec` | maintainer | `answer its question` |
| `maintainer-only` | maintainer | `merge it by hand` |
| any other kind not named below | agent | `the gate's next pass reads it again` |

A line that holds nothing, `notify`, `accepted`, `parked`, and `base` followed by `repairs`,
prints as a note with no `clears:` line. A line of a kind the conditions already name prints
nothing under `verdict:`: `incident` (the condition above), and `failed`, `pending`,
`no checks`, `queued`, and `draft`, which S-088-10 names. A `READY` verdict prints its line and
its notes. The verdict's lines stay out of `conditions`, so the item's `holder`,
`via`, `why`, and `clears` stay `queue`'s for the same item (S-094-8), and `queue` runs no
`pr_gate.py` (S-094-10). An issue item runs none and prints no `verdict:` line.

A checkout that can't read the levels, a `pr_gate.py` that exits 2, or one that prints no
verdict line for the item prints `verdict: unread: <why>`, the first line of its error or the
fix S-104-6 names, and exits 0.

`--json` adds `verdict`: `{"verdict": "BLOCKED", "head": "<sha>", "lines": [{"kind", "text",
"who", "clears"}]}`, or null for an issue, and `verdict_error`: null, or why it is unread.

### `merge:` reads the verdict's answer

Once the verdict is read, the `merge:` line's ask row (S-104-4: `labelled needs-decision, or a
zone at ask`) applies only while the item is labelled `needs-decision` or the verdict prints a
`needs-decision:` line, whatever its verdict word (a conflicting or vetoed pull request reads
BLOCKED with its asks still printed). A pull request whose zones at `ask` `pr_gate.py` lifted,
by an answer it counted or by a decided comment of the `accepted-spec` zone, so that its
verdict prints no `needs-decision:` line, reads the next row of spec 104's table that applies. With the verdict unread, the row reads as S-104-4 says.

### The gate's hand: `hand:` in `status --item`, `hands` in `queue`

Both commands read `handed.json` from the gate's state directory of this repo, found as
`skills/github-ship-watch/scripts/watch_state.py`'s `GATE_IDLE` rows find it (the gate job's
WorkingDirectory, else `~/.local/share/shipmill/gates/<owner>/<name>`, else
`tmp/shipmill-gate` beside the main checkout, else the checkout), each hand loaded as
`src/shipmill/walk.py`'s `hand_of` loads it. A hand names the item when its key is a subject
`<kind> #<N>` of the item's number (`hand_subject`), or the fingerprint of the last launch
`gate.json` records when that launch's item is this one, as `GATE_RETRY` names a hand's item. Each hand that
names the item prints one line:

- a hand whose session has no end yet: `hand: session <id>, handed <at> UTC, running`
- an idle hand: `hand: session <id>, handed <at> UTC, wrote nothing on it; handed again once it
  changes`, with `GATE_IDLE`'s own ending (`waits on <owner/repo>#<N>`, or `or after <time>
  UTC` for one due after `[agents] idle_days`) in place of `once it changes`
- any other, before its retry time: `hand: session <id>, handed <at> UTC, ended <end>; not
  handed again before <time> UTC`, the time `Hand.retried` gives with `[agents] retry_hours`
  from the config (an error's backoff `until`, else `at` plus `retry_hours`): until then the
  walk skips it whether or not it changed (`Hand.within`), save a pull request answered while
  its session ran, whose hand comes off (#1447)
- any other, past its retry time: `hand: session <id>, handed <at> UTC, ended <end>; past its
  retry time <time> UTC: the next walk hands it again if it changed, else marks it idle`, as
  D-87 has it

Times print as `YYYY-MM-DD HH:MM`. An item no hand names prints no `hand:` line.

Without a `handed.json` in that directory the walk can't be seen from this host, and
`status --item` prints `hand: unseen: no gate state of <owner/name> on this host (<the
directory>)` instead of leaving it out. A `handed.json` that isn't the JSON object of hands the
gate writes prints `hand: unread: <why>` and exits 0.

`status --item --json` adds `hands`: one `{"session", "at", "ended", "idle", "again"}` per
`hand:` line (`ended` null while running, `again` its retry time, null for a running or an idle
hand), `[]` when none names the item, null when unseen or unread; and `walk`:
`{"seen": true, "state": "<directory>", "why": null}`, or `seen` false with `why`. `queue --json`
adds the same `walk` once, beside `repo`, and the same `hands` on each record, read once per
command with no read per item; `queue --fleet` reads each gate job's own state directory, from
its WorkingDirectory. `queue`'s text keeps one line per item (S-094-7) and ends with one line
`walk: unseen: <why>` when the walk is unseen or unread. The schema stays 1: every key is new
(S-094-9).

## Acceptance criteria

- S-132-1: on fixture facts with `[environments]` and an open incident opened after an environment's newest deployment, each open non-draft pull request that is neither a revert nor a hotfix carries in `status --item` and in `queue` the condition `incident: #N is open on <environment>'s latest deploy, <tag>: only a revert or a hotfix lands`, who `event`, clears `#N closing`, holder `nobody`; a revert, a hotfix, a draft, an incident from an earlier deploy, and a repo without `[environments]` carry none
- S-132-2: the incident condition is read through `pr_gate.py`'s `Incidents`, `latest_deploy`, and `lands_through_incident` with one deployments read per environment and one incident list per command, whatever the number of open items, and `queue` runs no `gh pr view` (S-094-10 holds)
- S-132-3: `status --item` on an open pull request runs the wheel's `pr_gate.py` once with the arguments `merge_gate.gate_command` builds and neither `--park` nor `--wait`, and prints `verdict: <VERDICT> at <sha7> (pr_gate.py)`; on an issue it runs none and prints no `verdict:` line
- S-132-4: each indented verdict line prints under `verdict:` with the who and clears of its kind's row in the table, `behind:` with who `agent` and clears naming the rebase onto `origin/<base>`; a `notify`, `accepted`, `parked`, or `base: repairs` line prints as a note with no `clears:` line; an `incident`, `failed`, `pending`, `no checks`, `queued`, or `draft` line prints nothing there; a `READY` verdict prints its line and its notes alone
- S-132-5: the verdict's lines never enter `conditions`: for a pull request `pr_gate.py` reads BLOCKED with a `behind:` line, `status --item --json`'s `holder`, `via`, `why`, `clears`, and `conditions` equal `queue`'s record of it, and `queue` runs no `pr_gate.py`
- S-132-6: a checkout that can't read the levels, a `pr_gate.py` that exits 2, or one that prints no verdict line for the item prints `verdict: unread: <why>`, `--json` has `verdict` null and `verdict_error` set, and the command exits 0
- S-132-7: with the verdict read, a pull request with a zone at `ask`, no `needs-decision` label, and a verdict that prints no `needs-decision:` line reads the `merge:` row after the ask row that applies, never `once you answer its question`; labelled `needs-decision`, or with a verdict that prints a `needs-decision:` line (a BLOCKED one for a conflict included), it reads the ask row; with the verdict unread, as S-104-4 says
- S-132-8: with a `handed.json` in the gate's state directory, each hand whose subject key or `gate.json` fingerprint names the item prints one `hand:` line: running for a hand with no end, `wrote nothing on it` with `GATE_IDLE`'s ending for an idle one, `ended <end>; not handed again before <time> UTC` for an ended one before its retry time, and `ended <end>; past its retry time <time> UTC: the next walk hands it again if it changed, else marks it idle` past it; an item no hand names prints no `hand:` line
- S-132-9: a hand's retry time is `Hand.retried` with the config's `[agents] retry_hours`: a hand at 09:12 with `retry_hours = 24` and no backoff reads the next day's 09:12, and a hand in an error's backoff reads its `until`
- S-132-10: with no `handed.json` in the gate's state directory, `status --item` prints `hand: unseen: no gate state of <owner/name> on this host (<directory>)` and `--json` has `hands` null and `walk.seen` false with `why`; a `handed.json` the gate didn't write prints `hand: unread: <why>` and exits 0
- S-132-11: `queue --json` carries `walk` once and `hands` on every record, equal to `status --item --json`'s for the same item, read with no read per item; `queue --fleet --json` reads each gate job's own state directory; `queue`'s text keeps one line per item and ends with `walk: unseen: <why>` only when the walk is unseen or unread; the schema stays 1
- S-132-12: neither command writes: no `gh` write, no `shipmill gh`, and no file written, `handed.json` and `gate.json` included (S-088-12 holds)

## Out of scope

- Whether a closed incident, or another item the gate's verdict waits on, counts as a change for the walk's change check, which is what left #2407's item waiting for the retry time: a question of the walk (D-87), for its own issue; `hand:` shows the retry time meanwhile
- `behind:` and the verdict's other lines in `queue`: they need a `pr_gate.py` run per pull request, which S-094-10 rules out; `status --item` on the item gives them
- The verdict of an issue's closing pull requests on spec 104's `pr:` lines: one `pr_gate.py` run each; `status --item` on the pull request gives it
- `cursor.json` and the change check's own state: the hand's retry time is what says when the walk takes the item again
- `status --summary`: its lines and keys stay spec 091's and spec 094's
- Changing what `pr_gate.py` decides: this reads its verdict only

## Decisions relied on

- D-48
- D-55
- D-87
- D-119
- D-151

## Issues

The build issues, filled in once they are filed: one `- owner/repo#N: S-NNN-1, S-NNN-2` per
line, naming the criteria that issue delivers. Each criterion belongs to exactly one.

## Verification

Filled in when the spec reaches `built`: one line per criterion id, saying how it was
checked against the default branch (beyond its tests) and the result.
