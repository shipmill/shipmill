# S-126: Every issue-on-issue wait is the native blocked-by relation where the forge allows it

status: approved
serves: G-23

## Problem

A wait between two items is written in up to seven forms, and the readers each read a
different subset (`docs/state-model.md` 1.1, 2.1; shipmill/shipmill#2351, W-1 of the G-23 plan
shipmill/shipmill#2367). On main:

- `chains.py link --blocked-by` writes a `Depends on` line (W1) and GitHub's blocked-by
  relation (W4) together, but issues split or linked before spec 017, and lines written by
  hand, carry W1 alone
- the list read of spec 123 (`item_list.py`), which the walk's due test, `queue` and
  `status --summary` read, sees W4 only (spec 123, Out of scope). An issue held by a W1 line
  alone isn't due when its blocker closes in another repo: the gate notices on the next sweep
- when the forge refuses the relation (`chains.py` prints `text only:`, as for a forge without
  issue dependencies, or a link whose blocker or waiting issue the writing token can't read),
  the W1 line is the wait's only record, and nothing on the list read says the issue has one
- the spec gate hold (W10) is a hold sentence naming the spec pull request, read by
  `triage_state.py` alone. GitHub has no relation from an issue to a pull request, and
  `chains.py link` refuses a pull request as the item waited on (S-017-9), so the target model's
  "linked as W4" (`docs/state-model.md` 3.4) can't happen
- the `blocked` label (W14) is a wait with no target: `triage_state.py` reads it as BLOCKED and
  nothing says what clears it

W-5 (shipmill/shipmill#2352, the gate's start predicate) reads waits from the list read, so it
needs every wait it can see there: this spec comes first on the plan's longest path.

The list read stays what D-142 names, labels, `updatedAt` and blocked-by relations, and reads
no issue body on every walk: the maintainer decided on 2026-12-07 that an issue whose wait
lives only in its body is marked by a label, and only those bodies are read.

## Behaviour

Each wait has one source, and every reader of waits reads that source:

| Wait | Source | Readers |
|---|---|---|
| An issue on an issue, where the forge allows the relation | GitHub's blocked-by relation (W4) | `triage_state.py`, `chains.py show`, `upstream_state.py`, the list read |
| An issue on an item, where no relation records it: the forge refused it (`text only:`), or the line is one the migration can't carry | the issue body's `Depends on` line (W1), marked by the `text-wait` label | `triage_state.py`, `chains.py show`, `upstream_state.py`; the list read through the label |
| An issue on its spec pull request (the spec gate hold, W10) | the spec pull request's first body line `Spec for #N`, which `shipmill spec open` writes | `triage_state.py` |

Where W4 records a wait, the W1 line beside it is the same wait, written for a reader of the
body and for a forge without the relation; a reader that reads both counts it once, as
`triage_state.py` does today (`fold`).

> Superseded in part by spec 173 (S-173-34, D-242): the `text-wait` label is gone. No command writes
> or reads it, and the list read takes an issue's recorded waits from the item cache

### The `text-wait` label

Adds: `text-wait`.

An open issue carries `text-wait` exactly when its body has a `Depends on` line whose wait no
blocked-by relation of the issue records: a strict line the forge refused as a relation (such
as one whose blocker or waiting issue the writing token can't read), a line naming a pull request, a line with a `{Bk}` placeholder, or a
malformed line. It is written and removed by code alone, at the link change itself and in the
same call that changes the line or the relation, never by a session's prose and never by the
gate:

- `chains.py link --blocked-by` (`skills/github-issue-triage/scripts/chains.py`), and so
  `shipmill link`, adds it when it prints `text only:`, and removes it when the relation it
  adds was the issue's last line no relation recorded
- `chains.py unlink` removes it when the line it takes off was the last such line
- `shipmill link --migrate` adds it to each issue it leaves with such a line, and removes it
  from each issue it leaves with none

The sweep's reconcile (`src/shipmill/label_reconcile.py`) never reads or writes it: it isn't a
state label (S-117-7). The label's write moves the issue's `updatedAt` in the same call as the
link change, which is itself a change on the issue, so it makes the issue due once, as the link
change would.

### `shipmill link --migrate`

Adds: `shipmill link --migrate`, `--dry-run`.

`shipmill link --migrate` (`src/shipmill/link.py`, `src/shipmill/cli.py`) reads every open issue
of the checkout's repo, and for each strict `Depends on` line of its body that names an issue
(never a pull request, S-017-9) with no blocked-by relation between the two, runs
`chains.py link <issue> --blocked-by <target>`, which finds the line already there and adds the
relation, through `shipmill gh` as any link does (D-54). It prints one line per pair:

- `linked: <owner/repo#N> is blocked by <owner/repo#M>`
- `text only: <owner/repo#N> on <owner/repo#M>: <the forge's error>`: the forge refused the
  relation, and the line stays the source
- `skipped: <owner/repo#N> line <n>: <why>`: a line still naming a `{Bk}` placeholder (UNFILLED),
  a malformed line (MALFORMED_DEPENDS), a line naming a pull request, or a link that would close
  a cycle; each is its own state's action, never the migration's
- `prose only: <owner/repo#N> on <owner/repo#M>`: a hold sentence of a comment (W3) names an
  open issue that neither a line nor a relation records. It writes nothing for it: the agent's
  newest word is already HOLD_UNLINKED's action (`shipmill link #N --blocked-by ...`), and an
  older or a person's sentence is theirs to word (spec 041, #1645)

A W3 hold already recorded by a W1 line is carried with its line. Then it sets `text-wait` on
each issue it read, as above, and prints a summary line,
`migrated: <linked> linked, <text only> text only, <skipped> skipped, <prose only> prose only, <labelled> text-wait`.
It exits 0 when every write it tried succeeded, refusals included, and 1 when a write failed for
any other reason (a timeout, a rate limit), naming it. `--dry-run` reads the same and prints
`would link:` for each pair and `would label:` or `would unlabel:` for each issue it would
change, writing nothing. It is idempotent: a second run prints no `linked:` line and changes no
label. The migration is a command run once per repo, never the sweep: the gate writes no
relation, and `chains.py link` keeps writing W1 and W4 together for every new link.

### Readers

- **The list read** (`src/shipmill/item_list.py`) keeps S-123-1's page: number, title,
  `updatedAt`, labels and an issue's blocked-by relations, no body. When at least one listed
  issue carries `text-wait`, it reads those issues' bodies, and the state and `closedAt` of each
  item their strict `Depends on` lines name that no relation records, in one batched query per
  100 items; with none, it makes no second query. Each such line gives the issue a `Blocker`
  with source `line` (a relation's has source `relation`); a malformed or unfilled line gives a
  `line` blocker that never reads closed, since which item it waits on is unknown. The walk's
  due test (`Listed.freed`, S-123-4) treats a `line` blocker that closed since the last walk as
  it treats a relation's
- **`triage_state.py`** holds a triaged issue on each open spec pull request `spec_prs` finds,
  with or without a hold sentence naming it, and reads SPEC_REFUSED when one closed unmerged
  and no triage comment came after its close. A hold sentence naming a spec pull request is
  display: it names what the `Spec for #N` line already holds
- **The spec gate's comment template** (`skills/github-issue-triage/references/comments.md`,
  Feature) keeps its hold line for the reader, and its note "This hold stays a sentence alone"
  says instead that the wait's source is the spec pull request's `Spec for #N` line
- **`chains.py show`** and **`upstream_state.py`** already read W1 and W4; unchanged
- **`shipmill doctor`** (`src/shipmill/doctor.py`) lists the open issues labelled `text-wait`,
  each with the items its unrecorded lines name, in one row that is OK, never a warning: such a
  wait is the source where the forge refuses the relation. No issue labelled reads `text-wait:
  none`

The spec gate hold isn't on the list read: the list read reads no pull request body. It needs
none: while its spec pull request is open the feature issue reads BLOCKED in tier 6, so it is no
build row, and nothing starts on it from the list read.

### What GitHub refuses, and who links across repos (#2477)

GitHub takes a blocked-by relation across owners: the App wrote ones whose blocker is a public
issue of another owner. What the write needs is a token that writes the waiting issue's repo
and reads the blocker. So:

- **An issue of the link the writing token can't read**, the blocker or the waiting issue (a
  private issue outside the token's repos, of the same owner or another): `addBlockedBy`
  answers NOT_FOUND. When both issues resolved through the reads first, `chains.py link --blocked-by` reads that NOT_FOUND as a refusal: it writes
  the `Depends on` line and `text-wait` and prints `text only: the writing token can't read
  <ref>`, naming the issue that didn't resolve through the writing token: `<N>` when M did
  (`--product`), `<M>` when N did, and `<M> or <N>` when neither did, so it can't tell (D-166);
  with `--no-text` it exits 2 naming it. A NOT_FOUND on a resolve (no such issue) still
  exits 2, and so does one on `--child`'s write
- **Across a product's repos** the coordinator links, from the home repo:
  `chains.py link --product <N> --blocked-by <M>` reads and writes as `--product --child` does
  (S-038-29), N in the parent's place and M in the child's: through `shipmill gh --product <N's
  repo>` when N is in a listed repo, through `shipmill gh --product <M's repo>` when N is in the
  home and M in a listed repo of the home's owner (D-83), else through the session's own
  `shipmill gh`. A private blocker in a listed repo then links natively. In a component, a
  reference to another repo is still refused (D-47), and the refusal names the coordinator's
  `--product` link
- **The read's limit.** The gate's list read and `status` read blocked-by with the tick token,
  which covers the gate's repo and its product's repos. GitHub drops a blocker in a private repo
  outside them from `blockedBy`, its `totalCount` included, with no error: such a wait reads as
  none there. A standalone repo that waits natively on a private issue of another repo has to
  become a product for the gate to see that wait

### Known limit: a hand edit leaves the label stale

Nothing corrects the label after the link change: a `Depends on` line added, removed or
rewritten by hand in an issue's body, or a link call that failed between its line and its label
write, leaves it as it was until the next `shipmill link`, `unlink` or `--migrate` on that issue
sets it again (`--migrate` sets it from the body on every issue it reads).

- **Missing** (a text-only line the label doesn't mark): the list read sees no `line` blocker
  for the issue, so the issue isn't due when its text-only blocker closes. A full tier 6 read
  still reads the line: the issue becomes due on a write on it, or on the next tick that reads
  tier 6 in full (a sweep tick, D-142), at most `sweep_hours` late. Nothing starts early: a build
  row comes from tier 6, which reads every line whatever the label says
- **Stale** (the label left on an issue with no such line): one more body read on each walk
  that reads the list, finding no `line` blocker, until a link call on the issue removes it;
  `doctor`'s list shows the issue with no item named

### The `blocked` label

The `blocked` label (W14) is deprecated as a reading, as D-63 deprecates one:

- `shipmill doctor` warns on each open item labelled `blocked`, naming the item and the fix:
  link the wait with `shipmill link #N --blocked-by <owner/repo#M>`, then remove the label.
  Spec 128 (shipmill/shipmill#2355) builds one label registry with a `deprecated` field and
  doctor's warning for an open item carrying a deprecated label: where it has landed, this spec
  marks `blocked` deprecated there and that warning is this one, and adds `text-wait` to the
  registry; where it hasn't, this spec's build adds the warning, and spec 128's build folds both
  in
- `triage_state.py` still reads it as BLOCKED, `labelled blocked`, and `setup_state.py` still
  creates it: reading it as nothing, and no longer creating it, is its own decision under D-63
  and D-64, on evidence that no connected repo relies on it
- the prose that offers the label as a way to mark a hold
  (`skills/github-issue-triage/SKILL.md`, its "Mark a held issue" line, and `docs/flow.md`)
  stops offering it: a hold is `shipmill link`. `docs/install.md` and
  `skills/shipmill-setup/SKILL.md` still list it among the labels setup creates, and
  `setup_state.py` adds `text-wait` to the labels it checks

## Acceptance criteria

- S-126-1: dropped in #2960, see S-160-23 (`link --migrate` retires, D-199): `shipmill link --migrate` runs `chains.py link <issue> --blocked-by <target>` for each strict `Depends on` line of an open issue that names an issue no blocked-by relation of it records, prints `linked:` for each, and exits 0
- S-126-2: dropped in #2960, see S-160-23 (`link --migrate` retires, D-199): `shipmill link --migrate` prints `text only: <issue> on <target>: <error>` and exits 0 when the forge refuses the relation, and the body keeps its line unchanged
- S-126-3: dropped in #2960, see S-160-23 (`link --migrate` retires, D-199): `shipmill link --migrate` writes no relation and prints `skipped:` with the reason for a line with a `{Bk}` placeholder, a malformed line, a line naming a pull request, and a link that would close a cycle
- S-126-4: dropped in #2960, see S-160-23 (`link --migrate` retires, D-199): `shipmill link --migrate` prints `prose only:` and writes nothing for a hold sentence naming an open issue that no line or relation records
- S-126-5: dropped in #2960, see S-160-23 (`link --migrate` retires, D-199): `shipmill link --migrate --dry-run` prints `would link:`, `would label:` and `would unlabel:` and makes no write; a second `--migrate` after a first prints no `linked:` line and changes no label
- S-126-6: dropped in #2960, see S-160-23 (`link --migrate` retires, D-199): `shipmill link --migrate` exits 1 naming the pair when a write fails with an error that is no refusal of the relation
- S-126-7: dropped in #2960, see S-160-23 (`link --migrate` retires, D-199): after `shipmill link --migrate`, an open issue carries `text-wait` exactly when its body has a `Depends on` line no blocked-by relation of it records
- S-126-8: dropped in #3637, superseded by spec 173 (S-173-34, D-242): `chains.py link --blocked-by` adds `text-wait` to the issue when it prints `text only:`, and removes it when the relation it adds leaves the issue no line without one; `chains.py unlink` removes it when the line it takes off was the last such line (since spec 160: the `item depends=` pair on shipmill's own issue, or the App's `waits-on item=` comment on a person's, not a `Depends on` line, see S-160-23)
- S-126-9: dropped in #3637, superseded by spec 173 (S-173-34, D-242): the gate's reconcile and `shipmill labels` never add or remove `text-wait`, and a `chains.py link` or `unlink` call that changes the label writes it in the same call as the line or the relation
- S-126-10: the list read's page carries no issue body; with no recorded wait of a listed issue in the item cache it makes one query per page and nothing more (since #3637: before, with no listed issue labelled `text-wait`, see S-173-34)
- S-126-11: the list read gives a listed issue a `Blocker` with source `line` for each wait its marks record (the `item depends=` pair on shipmill's own issue, or the App's `waits-on item=` comment on a person's, S-160-23) that no relation records, with that item's state and `closedAt`; the waits come from the issue's row in the item cache when it is of the listed `updatedAt`, and the items not open on the list are read in one batched query per 100 (since #3637: before, from the bodies of issues labelled `text-wait`, see S-173-34)
- S-126-12: `Listed.freed` reads an issue as due when a `line` blocker of it closed since the last walk, as for a relation
- S-126-13: `triage_state.py` reads a triaged issue BLOCKED while a same-repo open pull request whose first line is `Spec for #N` names it, with no hold sentence on the issue
- S-126-14: `triage_state.py` reads SPEC_REFUSED when the issue's spec pull request closed unmerged and no triage comment came after its close, and the issue's newer verdict otherwise
- S-126-15: dropped in #3637, superseded by spec 173 (S-173-34, D-242): `shipmill doctor` lists each open issue labelled `text-wait` with the items its unrecorded lines name, in an OK row, and prints `text-wait: none` when there is none (since spec 160: the `item depends=` pair on shipmill's own issue, or the App's `waits-on item=` comment on a person's, not a `Depends on` line, see S-160-23)
- S-126-16: `shipmill doctor` warns on an open item labelled `blocked`, naming the item and `shipmill link`, and stays silent when none is; `triage_state.py` still reads the label as BLOCKED
- S-126-17: neither `skills/github-issue-triage/SKILL.md` nor `docs/flow.md` offers the `blocked` label as a way to mark a hold, and `references/comments.md`'s Feature note names the spec pull request's `Spec for #N` line as the spec gate hold's source
- S-126-18: dropped in #3637, superseded by spec 173 (S-173-34, D-242): `setup_state.py` reports LABELS_MISSING naming `text-wait` when the repo lacks it, as it names the other labels it reads
- S-126-19: `chains.py link --product <N> --blocked-by <M>` reads a listed repo's issue through `shipmill gh --product <that repo>` and writes the relation and the line through `shipmill gh --product <N's repo>` for N in a listed repo, and through `shipmill gh --product <M's repo>` for N in the home and M in a listed repo of the home's owner, reading whether N is already blocked by M through that same token; for N in a listed repo and M in the home it exits 2 before any read, naming D-60
- S-126-20: `chains.py link --blocked-by`, when the relation's write answers NOT_FOUND after both issues resolved, writes the `Depends on` line, prints `text only: the writing token can't read <ref>`, `<ref>` the issue that didn't resolve through the writing token, or `<M> or <N>` when neither did (D-166), and exits 0; with `--no-text` it exits 2 naming it, and a NOT_FOUND on `--child`'s write still exits 2 with nothing written (since spec 160: the `item depends=` pair on shipmill's own issue, or the App's `waits-on item=` comment on a person's, not a `Depends on` line, see S-160-23)
- S-126-21: in a component, `chains.py link` with a reference to another repo exits 2 before any read, naming D-47 and that the link across the product's repos is the coordinator's, from the home with `--product`

## Out of scope

- Correcting a stale `text-wait` after a hand edit of a body: a known limit (Behaviour); the wider change to state labels, written at each transition on every related item with no sweep reconcile, is its own issue under plan shipmill/shipmill#2367
- The gate's start predicate, and `queue` and `status` naming the clause that holds an item: W-5, shipmill/shipmill#2352, which reads the waits this spec gives the list read
- The spec gate hold on the list read, and making a feature issue due the moment its spec pull request merges: the list read reads no pull request body, and the merge is no change on the issue; how the walk notices it is W-5's
- Reading the `blocked` label as nothing, and setup no longer creating it: its own decision under D-63 and D-64
- Linking an unlinked W3 hold: HOLD_UNLINKED already hands it, and `--migrate` only reports it
- Waits of a pull request (W2) and of a stack (W7): GitHub has no relation for either; they keep their sources (`docs/state-model.md` 3.1)
- Running the migration from the sweep: the gate writes no relation and no `text-wait` label

## Decisions relied on

- D-5: this spec merges before its build
- D-54: the migration's and `chains.py`'s writes, the label's included, run through `shipmill gh` as the App; without the App they stop before their first write
- D-60: no component item waits on a home-repo item, so no migrated pair crosses from a component to its home, and `--product` never links a listed issue as blocked by a home one (kept by D-163)
- D-242 (supersedes D-63): the `blocked` label is a deprecated reading: it keeps its reading while `doctor` warns
- D-243 (supersedes D-64): refusing it is its own decision, no sooner than 14 days after the deprecating release
- D-87: the state directory decides no hand, so a `line` blocker read into `listed.json` decides none by itself
- D-154 (D-142 as D-154 restates it): the list read stays labels, `updatedAt` and blocked-by relations; the bodies of issues labelled `text-wait`, read only when one existed, refined it until D-242 (the maintainer's decisions of 2026-12-07)
- D-242: no label marks a recorded wait, and the list read takes it from the item cache (supersedes D-149)
- D-163: the coordinator links blocked-by across the product's repos with `--product`, and a blocked-by relation is limited by the writing token's reach, not by the owners (refines D-47 and D-83, keeps D-60; replaces D-148's reasoning)

## Issues

- shipmill/shipmill#2376: S-126-8, S-126-9, S-126-18
- shipmill/shipmill#2377: S-126-1, S-126-2, S-126-3, S-126-4, S-126-5, S-126-6, S-126-7
- shipmill/shipmill#2378: S-126-10, S-126-11, S-126-12
- shipmill/shipmill#2379: S-126-13, S-126-14, S-126-17
- shipmill/shipmill#2380: S-126-15, S-126-16
- shipmill/shipmill#2477: S-126-19, S-126-20, S-126-21

## Verification
