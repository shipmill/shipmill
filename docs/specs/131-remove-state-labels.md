# S-131: shipmill writes and reads no state labels, and every gate skips tiers 4 and 6 by the list read

status: built
serves: G-15

## Problem

The state labels of spec 117 (`holder:`, `step:`, `zone:`) are display only: the gate decides
nothing by them (`src/shipmill/walk.py` reads no item's `holder`). On 2026-12-07 the
maintainer decided they are not needed for display either (shipmill/shipmill#2395), and they
still cost GitHub calls, against G-15:

- a reconcile on every sweep tick (S-123-8): one read the size of `queue`'s, then 34 to about
  70 REST writes on shipmill/shipmill (the sweep of 2026-12-07 13:00 UTC corrected 36 items),
  each moving its item's `updatedAt`
- a label write in each of four moves (`decision answer`, `goal-plan answer`, `project`,
  `opportunity`, S-117-19)
- readings that lag: with `state_labels = true`, `queue` and `status --summary` read the labels,
  which trail their items by up to `sweep_hours`; on 2026-12-07 they placed 13 answered items
  on the maintainer

Spec 123's tier skip (a walk reads tiers 4 and 6 only when the list read names an item that is
due) doesn't use the state labels: `due_items` reads each listed item's `updatedAt`, its
blocked-by relations, the `needs-decision` label and `listed.json`. Yet it runs only with
`state_labels = true` (`src/shipmill/gate.py`), so turning the setting off today brings back
the read of tiers 4 and 6 on every walk (55 walks a day on shipmill/shipmill on 2026-12-07).

## Behaviour

This changes spec 117 (the labels, `shipmill labels`, the moves' label writes, the change
check's signature), spec 123 (the tier skip's switch, the sweep's reconcile, the labels read of
`queue` and `status --summary`), in `src/shipmill/walk.py`, `src/shipmill/gate.py`,
`src/shipmill/item_list.py`, `src/shipmill/queue.py`, `src/shipmill/status_summary.py`,
`src/shipmill/cli.py`, `src/shipmill/agents.py`, `src/shipmill/deprecations.py`,
`src/shipmill/doctor.py`, `docs/install.md`, `docs/state-model.md` and
`.github/shipmill.toml`. It removes `src/shipmill/state_labels.py` and
`src/shipmill/label_reconcile.py`. It keeps the step kind of spec 117 (S-117-1 to S-117-3) and
the zone read of its question (S-117-5), and every label with a function: `needs-decision`,
`decided`, `postponed`, spec 126's `text-wait` and the rest.

Adds: `agents-state-labels`, `"zone"`
Adds: `listed.json`, `labels.json`, `tick.json` (runtime files of the gate's state directory)

### Every walk skips tiers 4 and 6 by the list read

A walk that reaches tier 4 reads spec 123's list read (`src/shipmill/item_list.py`) and reads
tiers 4 and 6 only when it names an item that is due, in every repo, whatever
`[agents] state_labels` says: the gate passes the list to the walk whenever its source can list
(S-123-7's source with no list still reads both tiers). An item is due by S-123-4's conditions
less its exception for the reconcile's own write, restated whole as S-131-2: with no
reconcile, every write on an item since `listed.json`'s `at` is somebody's change. `listed.json` is written, kept and deleted as S-123-6
says, in every repo. `labels.json` is neither read nor written; one an earlier release left in
the gate's state directory is ignored, and the idle test (`idle` in `src/shipmill/walk.py`)
reads the raw `updatedAt` of every item.

The list read keeps its page (S-123-1), its `needs-decision` reading and its blockers, and reads
no holder, step kind or zone from an item's labels.

### No state label is written or read

- No tick reconciles state labels: the sweep's reconcile (S-123-8) and the per-tick one before
  it go, with `src/shipmill/label_reconcile.py`, and `shipmill gate --json` and `tick.json`
  carry no record of one
- `shipmill labels` goes, with `src/shipmill/state_labels.py`: `shipmill labels` exits 2 as
  any command shipmill doesn't know, and `shipmill --help` names no `labels`
- `decision answer`, `goal-plan answer`, `project` and `opportunity` write no label; they
  print no state line either, since D-192 dropped S-108-13 (#2889)
- The change check's signature of a pull request (`src/shipmill/walk.py`) reads every label it
  carries, a `holder:`, `step:` or `zone:` one included, as any other label (S-117-22 goes): a
  label taken down changes the signature once, as any label change does

### `queue` and `status` read the facts

`queue` and `status --summary` read the repo's facts in every repo, as `--full` reads them
today. `--full` still parses on both and changes nothing, so a script that passes it keeps
working. `queue --json` carries neither `read` nor `unlabelled`, and `status --summary --json`'s
`split` carries no `unlabelled`, as without the key today; `schema` stays 1 (S-094-9).
`step_kind` stays in `queue --json` and `status --item --json`, computed as S-117-3 says.

`status --item N --json` drops its `labels` key and carries `"zone"`: the zone id of N's open
question, read as S-117-5 reads it (the newest needs-decision question by the App or an OWNER,
MEMBER, or COLLABORATOR on an item labelled `needs-decision`, its zone line naming a known
zone), or `null`. An item without the `needs-decision` label has none of its comments read.

### `[agents] state_labels` is deprecated

The key follows the repo's deprecation path (D-63, spec 047): a config that sets it keeps
loading, a value that isn't a boolean is still refused as today, and the key is read by
nothing. `src/shipmill/deprecations.py` gets the entry `agents-state-labels`
(`[agents] state_labels`, since the release that carries this build, no upgrade), so
`shipmill doctor` prints a WARN naming the key, that shipmill writes and reads no state labels,
and to delete the key, and `shipmill deprecations` lists each repo that still sets it.
Refusing the key is its own decision, made once no connected repo sets it and no sooner than
14 days after the release that deprecated it (D-63, D-64). This repository's
`.github/shipmill.toml` drops `state_labels = true` in the build.

`docs/install.md` drops the state labels' paragraphs and the key from its `[agents]` example,
and says that a walk reads tiers 4 and 6 only when the list read shows an item due, in every
repo. `docs/state-model.md` drops the state labels' rows and the key's switch.

### The specs and the decision it changes

The build marks in their own text, as spec-gate's "Changing a merged spec" says:

- spec 117: S-117-4, S-117-6 to S-117-15, S-117-17, S-117-19, S-117-20 and S-117-22 as
  `dropped in #2395, see S-131-...`, each naming the criterion of this spec that replaces it or
  the removal; S-117-1 to S-117-3 and S-117-5 stand
- spec 123: S-123-2, S-123-3, S-123-4, S-123-7 and S-123-8 to S-123-11 the same way; S-123-1,
  S-123-5 and S-123-6 stand

This spec's pull request records D-154, which supersedes D-142: it keeps D-142's tier skip and
`listed.json`, runs them in every repo, and drops the state labels, their reconcile and the
labels read of `queue` and `status --summary`.

### After the release: a person's step

No code deletes a label from a repository. Once a release that writes no state label is out,
a person deletes the 20 state labels (`holder:`, `step:` and `zone:` names) from each repository
that carries them, one `gh label delete <name> --repo <owner/repo> --yes` per name, which takes
the label off every item at once. The split files it as a person's item with a `## Check`
(`gh label list --repo shipmill/shipmill --search holder:` and the same for `step:` and `zone:`
print no label), after the build issue.

## Acceptance criteria

- S-131-1: (since #3712 a config with `state_labels` doesn't load, S-175-27; the rest holds) with `[agents] state_labels` unset, false, or true, a gate's walk that reaches tier 4 reads the list once and, with no item due, reads neither tier 4 nor tier 6, names neither among the tiers it read, and hands an item of a later tier; a source that can't list reads both tiers and no list
- S-131-2: an item is due when there is no `listed.json`, the change check is forced, the tick sweeps, or a claim lapsed; when an open item's `updatedAt` is at or after `listed.json`'s `at`, whatever a `labels.json` in the state directory holds; when an open issue's blocker closed at or after `at`, or an item `listed.json` holds open is no longer on the list; when a hand keyed by fingerprint is past `retry_hours`; and when a hand of a tier 4 or 6 subject of an open item is past `retry_hours` and not idle, idle and due after `idle_days`, or idle and waiting on an item unread or updated after the hand; with one due the walk reads both tiers
- S-131-3: (since #3712 a config with `state_labels` doesn't load, S-175-27; the rest holds) with `[agents] state_labels = false` or unset, a real tick whose walk read tiers 4 and 6 and handed from neither writes `listed.json` as S-123-6 says
- S-131-4: no tick, sweep tick included, runs a command that adds, removes, or creates a label whose name starts with `holder:`, `step:`, or `zone:`, and no tick writes or reads `labels.json`
- S-131-5: `shipmill labels` exits 2 as a command shipmill doesn't know, `shipmill --help` names no `labels` command, and `src/shipmill/state_labels.py` and `src/shipmill/label_reconcile.py` no longer exist
- S-131-6: `decision answer`, `goal-plan answer`, `project`, and `opportunity` run no label command, and print no state line (D-192, #2889), whatever `[agents] state_labels` says
- S-131-7: dropped in #3048, see D-205: `queue` and `status --summary` read the repo's facts with and without `--full` and whatever `[agents] state_labels` says; `queue --json` carries neither `read` nor `unlabelled`, `status --summary --json` carries no `unlabelled`, and `schema` stays 1
- S-131-8: dropped in #3048, see D-205: `queue --json` and `status --item --json` carry `step_kind` as S-117-3 says, and `status --item N --json` carries `zone` with the zone S-117-5 reads for N, or `null`, and no `labels` key
- S-131-9: the list read gives an item no holder, step kind, or zone, and the change check's signature of a pull request differs when a `holder:`, `step:`, or `zone:` label is added to it, as for any other label
- S-131-10: a config with `[agents] state_labels = true` or `false` loads, `shipmill doctor` prints a WARN for the `agents-state-labels` deprecation naming the key and to delete it, and `shipmill deprecations` lists the repo; a config without the key gets no such WARN, and a non-boolean value is refused as before (since S-176-5 and S-176-7 the key stops a command that reads the config, whatever its value, and there is no `shipmill deprecations`; `doctor`'s row stays, and names the upgrade)
- S-131-11: `docs/install.md` names no `holder:`, `step:`, or `zone:` label and no `shipmill labels`, and says a walk reads tiers 4 and 6 only when the list read shows an item due; `.github/shipmill.toml` sets no `state_labels`
- S-131-12: specs 117 and 123 mark the criteria this spec lists as `dropped in #2395`, and `specs.py check` and `specs.py coverage` pass

## Out of scope

- Deleting the 20 state labels from the repos that carry them: a person's step after the release (Behaviour), since no code of shipmill deletes a label
- Refusing `[agents] state_labels`: its own decision under D-63 and D-64
- Writing any label at each transition in place of the reconcile (shipmill/shipmill#2372, closed on the same decision)
- Spec 130's start predicate (shipmill/shipmill#2352), a draft that reads the list read in every repo too; its sections on `state_labels` and the labels read are its own to amend
- The label registry of spec 128 (shipmill/shipmill#2355): whichever of the two builds second leaves no `holder:`, `step:`, or `zone:` record in it
- The `text-wait` label and the list read's body read: spec 126 and D-149, unchanged
- Making `queue` or `status --summary` cheaper than the full read: G-15's later work

## Decisions relied on

- D-154: no state label is written or read; every walk skips tiers 4 and 6 by the list read. This spec's pull request records it; it supersedes D-142 and keeps its tier skip and `listed.json`
- D-249 (supersedes D-63): `state_labels` is a removed key, refused as one shipmill doesn't know (at the time of this spec it was deprecated: it loaded and warned)
- D-250 (supersedes D-64): a removed key turns off no feature alone, and no 14 days come before its removal, as they did at the time of this spec
- D-87: `listed.json` is a cache of what the gate read and decides no hand
- D-242: no label marks a recorded wait (at the time of this spec, `text-wait` did, written with the link change and never by a reconcile)
- D-58: the change check is the tick's one question about change; the list read is asked only by a walk that reaches tier 4

## Issues

- shipmill/shipmill#2417: S-131-1, S-131-2, S-131-3, S-131-9
- shipmill/shipmill#2418: S-131-6, S-131-7, S-131-8
- shipmill/shipmill#2419: S-131-4, S-131-5, S-131-10, S-131-11, S-131-12

The person's step after the release, deleting the state labels: shipmill/shipmill#2420.

## Verification

- S-131-1: `test_s131_1_*` (tests/test_tier_skip_every_repo.py) runs a walk with the key unset, false and true and a source that can't list; `src/shipmill/gate.py` passes the list read to the walk whenever its source can list, with no read of the key, holds
- S-131-2: `test_s131_2_*` (tests/test_tier_skip_every_repo.py) reads each due condition, one with a `labels.json` an earlier release left naming the item's write, and the idle test's raw `updatedAt`; `src/shipmill/walk.py` `due_items` reads no `labels.json`, holds
- S-131-3: `test_s131_3_*` (tests/test_tier_skip_every_repo.py) writes `listed.json` after a walk that read both tiers with the key false or unset, holds
- S-131-4: `test_s131_4_*` (tests/test_remove_state_labels.py) scans every module of `src/shipmill/` for a state label name or `labels.json` and finds none, and runs a sweep tick under each value of the key beside a malformed `labels.json`, which it neither reads nor writes; `shipmill gate` takes no labeller and `tick.json` carries no reconcile; no real tick was run for it, holds
- S-131-5: `test_s131_5_*` (tests/test_remove_state_labels.py); `uv run shipmill labels` exits 2 with `invalid choice: 'labels'`, `shipmill --help` lists no `labels`, and neither module is in `src/shipmill/`, holds
- S-131-6: `test_s131_6_*` (tests/test_read_facts.py) runs the four moves under each value of the key, each printing no state line and running no label command, holds
- S-131-7: dropped in #3048, see D-205: `test_s131_7_*` (tests/test_read_facts.py) runs `queue` and `status --summary` with and without `--full` under each value of the key, reading the facts, with no `read` or `unlabelled` and `schema` 1, holds
- S-131-8: dropped in #3048, see D-205: `test_s131_8_*` (tests/test_read_facts.py) reads `step_kind` and `zone` in `status --item --json` and `queue --json`, no `labels` key, and no comment read without the label, holds
- S-131-9: `test_s131_9_*` (tests/test_tier_skip_every_repo.py) reads a listed item with no holder, step kind or zone, and a pull request signature that changes with a `holder:`, `step:` or `zone:` label, holds
- S-131-10: `test_s131_10_*` (tests/test_remove_state_labels.py) loads `state_labels = true` and `false`, reads doctor's `FAIL` row naming the key and its upgrade (S-175-24, spec 175), none without the key, holds; before #3729 also a refused non-boolean and `shipmill deprecations` listing each repo that sets it
- S-131-11: `test_s131_11_*` (tests/test_remove_state_labels.py) reads `docs/install.md` for no state label name and no `shipmill labels`, and its sentence on the tier skip, and this repository's `.github/shipmill.toml` for no `state_labels`, holds
- S-131-12: `test_s131_12_*` (tests/test_remove_state_labels.py) reads specs 117 and 123 for each listed criterion marked `dropped in #2395` and the ones that stand unmarked, and runs `specs.py check` and `specs.py coverage`, both exit 0, holds
