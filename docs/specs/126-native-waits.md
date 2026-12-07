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
- when the forge refuses the relation (`chains.py` prints `text only:`, as for a cross-owner
  link GitHub doesn't allow, or a forge without issue dependencies), the W1 line is the wait's
  only record, and the list read can't see it
- the spec gate hold (W10) is a hold sentence naming the spec pull request, read by
  `triage_state.py` alone. GitHub has no relation from an issue to a pull request, and
  `chains.py link` refuses a pull request as the item waited on (S-017-9), so the target model's
  "linked as W4" (`docs/state-model.md` 3.4) can't happen
- the `blocked` label (W14) is a wait with no target: `triage_state.py` reads it as BLOCKED and
  nothing says what clears it

W-5 (shipmill/shipmill#2352, the gate's start predicate) reads waits from the list read, so it
needs every wait it can see there: this spec comes first on the plan's longest path.

## Behaviour

Each wait has one source, and every reader of waits reads that source:

| Wait | Source | Readers |
|---|---|---|
| An issue on an issue, where the forge allows the relation | GitHub's blocked-by relation (W4) | `triage_state.py`, `chains.py show`, `upstream_state.py`, the list read |
| An issue on an issue, where the forge refuses the relation (`text only:`) | the issue body's `Depends on` line (W1), spec 041's strict shape | the same four |
| An issue on its spec pull request (the spec gate hold, W10) | the spec pull request's first body line `Spec for #N`, which `shipmill spec open` writes | `triage_state.py`, the list read |

Where W4 records a wait, the W1 line beside it is the same wait, written for a reader of the
body and for a forge without the relation; a reader that reads both counts it once, as
`triage_state.py` does today (`fold`).

### `shipmill link --migrate`

Adds: `shipmill link --migrate`, `--dry-run`.

`shipmill link --migrate` (`src/shipmill/link.py`, `src/shipmill/cli.py`) reads every open issue
of the checkout's repo, and for each strict `Depends on` line of its body that names an issue
(never a pull request, S-017-9) with no blocked-by relation between the two, runs
`chains.py link <issue> --blocked-by <target>` (`skills/github-issue-triage/scripts/chains.py`),
which finds the line already there and adds the relation, through `shipmill gh` as any link
does (D-14). It prints one line per pair:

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

A W3 hold already recorded by a W1 line is carried with its line. Then a summary line,
`migrated: <linked> linked, <text only> text only, <skipped> skipped, <prose only> prose only`.
It exits 0 when every write it tried succeeded, refusals included, and 1 when a write failed for
any other reason (a timeout, a rate limit), naming it. `--dry-run` reads the same and prints
`would link:` for each pair it would write, writing nothing. It is idempotent: a second run
prints no `linked:` line. The migration is a command run once per repo, never the sweep: the
gate writes no relation (D-111, D-142), and `chains.py link` keeps writing W1 and W4 together
for every new link, so nothing needs carrying after the run.

### Readers

- **The list read** (`src/shipmill/item_list.py`) reads each open issue's body and each open
  pull request's body in the same paged query. An issue's waits are its blocked-by relations,
  then each strict `Depends on` line naming an item no relation of it records, and then each
  open pull request whose body's first line is `Spec for #N` naming it (as `triage_state.py`'s
  `SPEC_FOR` reads it, the repo's own issue only). The items those lines name are resolved, state
  and `closedAt`, in one batched query per 100 items, and only when there is at least one, as
  D-135 reads a pull request's lines. Each `Blocker` carries its source: `relation`, `line` or
  `spec`. The walk's due test (`Listed.freed`, S-123-4) treats a `line` blocker that closed since
  the last walk as it treats a relation's. This amends S-123-1's page shape (bodies added) and
  its one query (the batched lookup added); it refines D-142, whose rule names one list query
  of labels, `updatedAt` and blocked-by relations, so the build records a new `D-n` refining
  D-142 for it
- **The spec gate's comment template** (`skills/github-issue-triage/references/comments.md`,
  Feature) keeps its hold line for the reader, and its note "This hold stays a sentence alone"
  says instead that the wait's source is the spec pull request's `Spec for #N` line
- **`triage_state.py`** holds a triaged issue on each open spec pull request `spec_prs` finds,
  with or without a hold sentence naming it, and reads SPEC_REFUSED when one closed unmerged
  and no triage comment came after its close. A hold sentence naming a spec pull request is
  display: it names what the `Spec for #N` line already holds
- **`chains.py show`** and **`upstream_state.py`** already read W1 and W4; unchanged

### The `blocked` label

The `blocked` label (W14) is deprecated as a reading, as D-63 deprecates one:

- `shipmill doctor` (`src/shipmill/doctor.py`) warns on each open item labelled `blocked`,
  naming the item and the fix: link the wait with `shipmill link #N --blocked-by <owner/repo#M>`,
  then remove the label. Spec 128 (shipmill/shipmill#2355) builds one label registry with a
  `deprecated` field and doctor's warning for an open item carrying a deprecated label: where it
  has landed, this spec marks `blocked` deprecated there and that warning is this one; where it
  hasn't, this spec's build adds the warning, and spec 128's build folds it in
- `triage_state.py` still reads it as BLOCKED, `labelled blocked`, and `setup_state.py` still
  creates it: reading it as nothing, and no longer creating it, is its own decision under D-63
  and D-64, on evidence that no connected repo relies on it
- the prose that offers the label as a way to mark a hold
  (`skills/github-issue-triage/SKILL.md`, its "Mark a held issue" line, and `docs/flow.md`)
  stops offering it: a hold is `shipmill link`. `docs/install.md` and
  `skills/shipmill-setup/SKILL.md` still list it among the labels setup creates

## Acceptance criteria

- S-126-1: `shipmill link --migrate` runs `chains.py link <issue> --blocked-by <target>` for each strict `Depends on` line of an open issue that names an issue no blocked-by relation of it records, prints `linked:` for each, and exits 0
- S-126-2: `shipmill link --migrate` prints `text only: <issue> on <target>: <error>` and exits 0 when the forge refuses the relation, and the body keeps its line unchanged
- S-126-3: `shipmill link --migrate` writes nothing and prints `skipped:` with the reason for a line with a `{Bk}` placeholder, a malformed line, a line naming a pull request, and a link that would close a cycle
- S-126-4: `shipmill link --migrate` prints `prose only:` and writes nothing for a hold sentence naming an open issue that no line or relation records
- S-126-5: `shipmill link --migrate --dry-run` prints `would link:` for each pair and makes no write; a second `--migrate` after a first prints no `linked:` line
- S-126-6: `shipmill link --migrate` exits 1 naming the pair when a write fails with an error that is no refusal of the relation
- S-126-7: the list read gives an open issue a `Blocker` with source `line` for a strict `Depends on` line naming an item none of its blocked-by relations records, with that item's state and `closedAt` from one batched query, and makes no second query when no such line exists
- S-126-8: the list read gives an open issue a `Blocker` with source `spec` for each open pull request whose body's first line is `Spec for #N` naming it, and none for a `Spec for` line further down or naming another issue
- S-126-9: `Listed.freed` reads an issue as due when a `line` blocker of it closed since the last walk, as for a relation
- S-126-10: `triage_state.py` reads a triaged issue BLOCKED while a same-repo open pull request whose first line is `Spec for #N` names it, with no hold sentence on the issue
- S-126-11: `triage_state.py` reads SPEC_REFUSED when the issue's spec pull request closed unmerged and no triage comment came after its close, and the issue's newer verdict otherwise
- S-126-12: `shipmill doctor` warns on an open item labelled `blocked`, naming the item and `shipmill link`, and stays silent when none is; `triage_state.py` still reads the label as BLOCKED
- S-126-13: neither `skills/github-issue-triage/SKILL.md` nor `docs/flow.md` offers the `blocked` label as a way to mark a hold, and `references/comments.md`'s Feature note names the spec pull request's `Spec for #N` line as the spec gate hold's source

## Out of scope

- The gate's start predicate, and `queue` and `status` naming the clause that holds an item: W-5, shipmill/shipmill#2352, which reads the waits this spec gives the list read
- Making a feature issue due the moment its spec pull request merges: the merge drops the pull request from the list read's open items, which is no change on the issue; how the walk notices it is W-5's
- Reading the `blocked` label as nothing, and setup no longer creating it: its own decision under D-63 and D-64
- Linking an unlinked W3 hold: HOLD_UNLINKED already hands it, and `--migrate` only reports it
- Waits of a pull request (W2) and of a stack (W7): GitHub has no relation for either; they keep their sources (`docs/state-model.md` 3.1)
- Running the migration from the sweep: the gate writes no relation

## Decisions relied on

- D-5: this spec merges before its build
- D-54: the migration's writes run through `shipmill gh` as the App, as every `chains.py link` does; without the App it stops before its first write, as `chains.py link` does
- D-60: no component item waits on a home-repo item, so no migrated pair crosses from a component to its home
- D-63: the `blocked` label is a deprecated reading: it keeps its reading while `doctor` warns
- D-64: refusing it is its own decision, no sooner than 14 days after the deprecating release
- D-87: the state directory decides no hand, so a `line` or `spec` blocker read into `listed.json` decides none by itself
- D-111: the gate writes nothing to GitHub to wake anything, so the migration is a command, not the sweep
- D-135: the batched read of the items a `Depends on` line names follows the change check's read of a pull request's lines
- D-142: refined, not departed from: the list read keeps its pick from `updatedAt` and its once-per-sweep reconcile; it gains the bodies and one batched lookup, only when a line names an item no relation records, which the build records as a new `D-n` (the spec PR asks the maintainer)

## Issues

## Verification
