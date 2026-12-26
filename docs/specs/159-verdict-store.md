# S-159: pr_gate.py's verdicts are kept for reuse, keyed by every input they read

status: built
serves: G-15

## Problem

`pr_gate.py`'s verdict of a pull request (READY, PENDING, QUEUED, UNREVIEWED, BLOCKED, DRAFT,
NEEDS_DECISION, MAINTAINER_ONLY, REFUSED or FAILED, with its reason lines) costs several GitHub
reads per pull request: its thread and those of the issues it closes or names, its files, its
reviews and commits, the base's checks and a compare of its head with the base. Every reader
pays them again on its own: the merge (spec 055), the gate's listing (`gate --dry-run --walk`, D-190), which runs it on
every open pull request, and the sessions
and `github-pr-triage` before they land. A verdict whose inputs haven't moved since it was
judged is judged again at full price, which G-15 caps (shipmill/shipmill#2909).

Spec 158 (shipmill/shipmill#2907) caches an item's facts and writes no derived result to its
cache, a verdict included: a verdict depends on the rules, the repo's policy files and the
clock, not on the pull request's facts alone. Its section 7 names a store of verdicts for
reuse, apart from the facts and keyed by their inputs, as a later spec, and the maintainer
decided on 2026-12-15 that it is this one.

A verdict is deterministic from its inputs: the same pull request, the same base, the same
threads, the same policy and the same rules give the same verdict, but for the land window's
clock (spec 056). So it can be kept with a key made of every input it read, and reused while
that key matches.

## Behaviour

Adds: `model.VerdictKey`, `model.StoredVerdict`, `model.VerdictStore`, `model.queued`, `src/shipmill/verdict_row.py`, `verdicts`, `items-v<N>.db`, `src/shipmill/item_cache.py`, `model.ItemSource`

Of those, `items-v<N>.db`, `src/shipmill/item_cache.py`, `model.ItemSource` are spec 158's,
as is `shipmill items show`: this spec builds on them and adds none of them itself.

This adds a `verdicts` table to spec 158's item cache, has every run of `pr_gate.py`
(`src/shipmill/scripts/pr_gate.py`) record its verdict there with its key, and adds a pull request's verdict
to `shipmill items show`, from the stored verdict whose key still matches, which the sessions
reuse through it. It changes no
verdict `pr_gate.py` gives, never lets a merge reuse one (`src/shipmill/merge_gate.py`), and
writes nothing on GitHub.

### 0. It builds on spec 158

This spec is built only after spec 158's first build pull request (its section 10, item 1)
has merged: the database, its adapter and its read path are spec 158's. If spec 158 closes
unmerged, or changes so that no `items-v<N>.db` exists, this spec isn't built as written: it
is revised first, in its own pull request, to keep the same key and interface in a file of its
own in the same state folder.

### 1. The key

`model.VerdictKey` is every input a judgment of one pull request read, each a named part:

- `pull`: the pull request's `model.ItemRef` (spec 153)
- `head`: its `headRefOid`
- `checks`: its head's check rollup state, as GitHub's `statusCheckRollup` gives it (none when
  no check ran)
- `updated`: its `updatedAt`, which a change to its title, body, labels, draft state, base,
  comments or reviews moves
- `threads`: the `updatedAt` of every issue or pull request whose thread or state the judgment
  read: those it closes or names as `Part of #N`, the issue its head branch names, and those a
  closing keyword names; their questions, answers, triage verdicts, allowances, vetoes and
  `needs-decision` labels live there
- `base`: the base branch's head commit the judgment read (`behind`, mergeability, D-75), and
  that commit's check rollup state
- `policy`: the commit of the branch `pr_gate.py` read its policy from (its REVIEW.md files,
  `docs/product.md`, `.github/shipmill.toml`, the approved specs and the workflows), the
  checkout's `origin/HEAD` or `origin/<base>` as it reads it today
- `rules`: shipmill's version that judged, and `decide classify`'s, which it runs as its own
  `uvx shipmill==<pin>`
- `args`: the judgment's arguments that change a verdict: `--bot-login`, every `--agent` and
  `--tool`

No part is read later than the input it stands for: `updated` is the `updatedAt` the
judgment's own `gh pr view` read gave, and `checks` and `base`'s rollup agree with the head's and
base's checks the judgment read. When a later read of a part disagrees (a check finished, an
edit landed between the reads), the judgment has no key and records nothing.

Two judgments with equal keys give the same verdict but for the land window (section 2).
`model.VerdictKey` carries its own `schema`, 1 for this spec: a change of its parts raises it,
and a stored verdict of another key schema matches no key.

A judgment that read an input the key can't name records nothing (section 4): an
environment's latest deployment (an open incident's hold), a collaborator's permission (a
relay naming the maintainer with no `[agents.roles] maintainer`), the open `shipmill-hold`
issues (a revert at `act`), a thread cut off at 100 comments, or a compare listing 300 files;
nor does a run with `--park`, which writes. `--wait`'s cheap polls between judgments (#2790)
are not a judgment's reads: its last judgment records as any does (section 4). A run from a source checkout (an editable install, or a
version with a local or dev segment) records and reuses nothing, since its version doesn't name
its rules.

### 2. The clock is applied on read

The land window and its spacing (spec 056) are the one part of a verdict the clock decides, so
they are never stored. A run records the verdict it reached before the window step: a pull
request the window holds is stored READY, with its held labels and the window's
`last_held_merge` it read. That merge is a merge into the default branch, so it moves the base
head the key holds: while the key matches, the stored one is current, and the reader reads
none. A reader applies the window on
read with `model.queued`, the rule `pr_gate.py`'s `Window.queued` holds today, which moves into
the model so `pr_gate.py` and every reader apply the same one: over a stored READY, the base's
`[land.window]` at the key's `policy` commit, the held labels, the stored `last_held_merge`
and the reader's clock, it gives QUEUED with its `queued:` line, or READY. `pr_gate.py`'s
own output is unchanged: it still prints QUEUED with exit 10.

### 3. Where it is kept

`verdicts` is a table of `items-v<N>.db`, apart from `items`: one row per pull request, keyed
by its `model.ItemRef`'s string form, holding its key in canonical JSON, the verdict word, its
reason lines and `--json` refusals (spec 154) as the run printed them before the window step,
its held labels and `last_held_merge`, and `judged_at`. Adding it raises spec 158's schema version `<N>`. No `items`
row holds a verdict or any column of one: spec 158's rule that a row holds facts alone stands.

`src/shipmill/verdict_row.py`, a module of the model layer, is the one codec between a
`model.StoredVerdict` and a `verdicts` row, as `item_row` is for facts: it parses every column
with its type's parser and refuses a value the type refuses.

A write keeps the newest judgment: one whose `judged_at` is older than the stored row's is
refused, inside the write's one `BEGIN IMMEDIATE` transaction. A pull request's row is deleted
with its `items` row when that row goes (spec 158, S-158-9), and when an operation's
`forget` names it. A stale key needs no deletion: it matches no reader's key.

### 4. Writers: every run of pr_gate.py

Every run of `pr_gate.py` records, through `model.VerdictStore.put`, the verdict of each pull
request it judged with that judgment's key, once its judgment is done and before it prints:
the merge's run (spec 055), the gate's listing run (`src/shipmill/gate.py`, the one run of
`gate --dry-run --walk`; a real tick runs none), and a
session's own run. `items show` never runs `pr_gate.py` (spec 158, `--fresh` included), so it writes no
verdict. `--wait` records its last judgment only. A run that can't
open the store for writing (spec 158, section 8) judges and prints as before, recording
nothing. The listing's run records though `gate --dry-run` writes no row of the cache
(S-158-8): a verdict is no row, and a judgment is as true from a dry run as from any; it is the
one run that judges every open pull request. Recording never changes a verdict, a line or an exit code.

### 5. Readers: a matching key, or no verdict

`model.VerdictStore.get(pull, key)` returns the stored verdict when its key equals `key` part
for part, and nothing otherwise: a mismatched key is no verdict, never an old one.

- **`shipmill items show N`**: spec 158's first version prints no pull request verdict and
  computes none; this spec adds its verdict line, from the store alone. For a pull request it builds its current key from what
  it already reads through its `model.ItemSource`: the pull request's facts (`head`, `checks`,
  `updated`), the facts of the items the stored key's `threads` names, the base and policy
  commits with the base's rollup state, which this spec adds to spec 158's list read
  (`src/shipmill/item_list.py`: the repository's default branch head and its rollup state, and
  for another base branch one read of its head), and the reader's own `rules` and `args`. When
  `get` returns a verdict its answer (spec 161's `model.ItemAnswer`) carries it as `verdict`, its
  lines with the window applied and when it was judged. Otherwise `verdict` is null and
  `verdict_error` reads `not judged at <sha7>: the gate hasn't judged it yet` (S-161-5). It
  never runs `pr_gate.py`, `--fresh` included: `--fresh` reads the facts again, which can only
  make a stored key match or not
- **The sessions and `github-pr-triage`** read a stored verdict through `shipmill items show N
  --json` (D-160), never with SQL: its answer's `verdict`, null when none matches,
  else `word`, `lines`, `refusals` and `judged_at`. `github-pr-triage`'s survey may skip judging a pull request whose
  stored verdict holds it (BLOCKED, DRAFT, NEEDS_DECISION, MAINTAINER_ONLY, REFUSED);
  `skills/github-pr-triage/references/landing.md` says so
- **The merge never reuses**: `shipmill gh pr merge` runs `pr_gate.py` fresh every time and
  merges only the head it read READY (spec 055), since a stored verdict can't make a write
  correct. Its run records as any run does

### 6. The model and the adapter

The store sits in the Foundation's layers as spec 158's cache does (`docs/domain-inventory.md`,
Layers):

- **The model** declares `model.VerdictKey`, `model.StoredVerdict`, the store's interface
  `model.VerdictStore` (a Protocol: `get(pull, key)`, `put(pull, key, verdict)`, `forget(pulls)`,
  and `threads(pull)`, the items the stored key names as its threads, which a reader reads to
  build its own key, section 5),
  and `model.queued`. `src/shipmill/verdict_row.py` is in the model layer. Neither imports
  `item_cache` or `sqlite3`
- **The adapter**, spec 158's `item_cache.Cache`, implements `model.VerdictStore` over the
  `verdicts` table, with no rule of its own
- **The readers and writers**, `pr_gate.py`, `items show` and the gate, take a
  `model.VerdictStore`; their entry points alone build the SQLite adapter, and tests hand them a
  fake

### 7. When pr_gate.py splits into facts and rule

A later change splits `pr_gate.py` into its reads, a facts record of one pull request, and its
rule, a function of those facts, the policy and the rules version (the model's way, as spec 158
split the triage read). This spec stays compatible with it: the key's parts are inputs that
facts record will hold, so once it exists the key becomes that record's digest with `policy`,
`rules` and `args`, under a new key `schema`. The interface (`get`, `put`, `forget`, `threads`) and the
table don't change, rows of the old key schema match no key and are replaced as pull requests
are judged again, and nothing is migrated. The window stays applied on read either way.

## Acceptance criteria

The key:

- S-159-1: `model.VerdictKey` has exactly the parts `pull`, `head`, `checks`, `updated`,
  `threads`, `base`, `policy`, `rules`, `args` and `schema`; two keys are equal only when every
  part is, and its canonical JSON gives back an equal key
- S-159-2: on fixtures of one judged pull request, a change of each one part alone (a new head,
  another rollup state, a later `updatedAt`, a later `updatedAt` of an issue it closes, a new
  base head or base rollup state, a new policy commit, another shipmill version, another
  `--bot-login`) makes `get` return nothing for the stored verdict
- S-159-3: a judgment that read a deployment, a collaborator's permission, the open
  `shipmill-hold` issues, a thread cut off at 100 comments or a compare of 300 files records
  nothing, and so does every run from a source checkout

The writers:

- S-159-4: a run of `pr_gate.py` over several pull requests records the verdict, lines,
  refusals and key of each open, non-draft pull request whose judgment has a full key (section
  1) in one `verdicts` row per pull request, and its printed lines, `--json` and
  exit code are byte for byte what they are with no store
- S-159-5: `gate --dry-run --walk`'s listing run records the verdict of every open pull request
  it judged and writes no `items` row; a run with `--park` records nothing; a run whose store
  can't be opened for writing prints as before and exits as before
- S-159-6: a write whose `judged_at` is older than the stored row's is refused and leaves the
  stored row; `--wait` records its last judgment only
- S-159-7: no `items` row holds a verdict, a reason line or a key, and adding `verdicts` raises
  the cache's schema version

The clock:

- S-159-8: a pull request the land window holds is stored READY with its held labels and
  `last_held_merge`; a reader applies `model.queued` with its own clock and no GitHub read and gives QUEUED with the `queued:` line
  `pr_gate.py` would print while the window is closed or the spacing runs, and READY once it
  isn't, with no new judgment; `pr_gate.py` itself still prints QUEUED with exit 10

The readers:

- S-159-9: `items show N` of a pull request whose stored key matches carries its stored verdict
  in spec 161's answer (`model.ItemAnswer.verdict`, printed by `--json` and `-v`) with when it
  was judged, and starts no `pr_gate.py`, on a warm cache with no GitHub read beyond spec 158's
  list read and the base head's
- S-159-10: `items show N` of a pull request whose stored key differs in any part carries
  `verdict` null and `verdict_error` `not judged at <sha7>: the gate hasn't judged it yet`
  (S-161-5), never the old verdict
- S-159-11: `items show N --json` gives `verdict` (`word`, `lines`, `refusals`, `judged_at`) or
  null; `items show N` starts no `pr_gate.py`, with `--fresh` or without, and writes no verdict
- S-159-12: `shipmill gh pr merge` runs `pr_gate.py` fresh with a matching stored verdict
  present, and reads no verdict from the store
- S-159-13: spec 158's list read reads the repository's default branch head and its rollup
  state in the same query
- S-159-14: `github-pr-triage`'s `landing.md` reads a stored verdict through `items show N
  --json` and says the merge always judges fresh

The layers:

- S-159-15: `model.VerdictStore` is a Protocol in `model.py`; an import check, as spec 146's,
  finds no import of `shipmill.store.cache` or `sqlite3` in `model`, `verdict_row`, `pr_gate`'s
  judgment or `items show`'s logic, and their tests run on a fake `model.VerdictStore`;
  `pr_gate.py`'s `stored()`, the entry point that builds the adapter, and spec 158's
  `record_pull` writer are not its judgment
- S-159-16: every column of `verdicts` is written and read back by `src/shipmill/verdict_row.py`
  alone, and a `model.StoredVerdict` round-trips equal through a row
- S-159-17: `model.queued` is the one window rule: `pr_gate.py`'s window step calls it, and no
  other module computes `pr_gate.py`'s QUEUED; the watch's `LAND_QUEUED` row is its own row with
  its own clock (#2089), and putting `state/watch.py`'s `Window.due` on one model predicate is a
  follow-up

## Out of scope

- The gate's listing reading stored verdicts in place of running `pr_gate.py`: it stays as D-190
  has it until a later spec moves it onto the cache, which may then reuse verdicts too;
  `status --item`, `queue` and `status --summary` are dropped (D-205) and read none
- Keying a deployment, a collaborator's permission or the open holds: a judgment that read one
  records nothing (section 1)
- The split of `pr_gate.py` into facts and rule (section 7)
- Sharing verdicts between hosts: the store sits in one clone's state folder, as spec 158's
  cache does

## Decisions relied on

- D-75
- D-160
- D-190
- D-194

## Issues

- shipmill/shipmill#2918: S-159-1, S-159-2, S-159-3, S-159-4, S-159-5, S-159-6, S-159-7, S-159-8, S-159-9, S-159-10, S-159-11, S-159-12, S-159-13, S-159-14, S-159-15, S-159-16, S-159-17

## Verification

Each criterion's test is in `tests/test_s159_verdict_store.py` and names its id, on a fake
`model.VerdictStore` and on the SQLite adapter (`shipmill script specs coverage --spec 159`):

- The key: S-159-1 (its parts, equality and canonical JSON), S-159-2 (each of the nine changes
  alone misses), S-159-3 (the five inputs no key names, a run reading a cut-off thread, and a
  source checkout)
- The writers: S-159-4 and S-159-5 run `pr_gate.py` in process on fixture pull requests with and
  without a store, and with a store whose write fails, and compare the lines, `--json` and exit
  code byte for byte; the listing's arguments write verdict rows and no `items` row, `--park`
  records nothing; S-159-6 (an older write refused, `--wait`'s two passes recording once),
  S-159-7 (schema 23, no verdict in an `items` row)
- The clock: S-159-8 (a held pull request stored READY with its labels and last held merge while
  `pr_gate.py` prints QUEUED, exit 10; the reader's QUEUED line equal to what `pr_gate.py` prints
  from `shipmill window --json` at the same clock, closed, spacing and past it)
- The readers: S-159-9 (the verdict line and its age, a warm cache reading no item and one base
  head), S-159-10 (each part changed), S-159-11 (`--json`'s `verdict`, and the CLI with and without
  `--fresh` writing no verdict), S-159-12 (the merge refused on a fresh BLOCKED with a stored READY
  present, and `pr_gate.py` calling no `get`), S-159-13 (the default head in the list read's one
  query), S-159-14 (landing.md)
- The layers: S-159-15 (the import check, `pr_gate.py`'s adapter in `stored` alone), S-159-16 (the
  columns, the round trip and a refused value), S-159-17 (the queued line built in `model.py`
  alone, `pr_gate.py`'s window step calling `model.queued`)

What the build found:

- The key's parts come from reads the judgment already makes: the pull request's thread read asks
  its base branch's head and rollup (`baseRef`) and each issue thread or state read asks its
  `updatedAt`; no new GitHub read per pull request. An issue or pull request read without its
  `updatedAt` (a pull request a closing keyword names, a thread read for a question with no
  thread read before it) leaves the judgment without a key, so it records nothing, as a read the
  key can't name does (section 1)
- A draft or closed pull request is judged with no thread read and no base read, so the parts
  those reads give (its `updatedAt`, its head's and its base's rollups) are never read and its
  verdict is not recorded
- `items show N` reads the base branch's head once a run (the list read's when it ran in that
  run); the github-pr-triage eval recordings of a spec pull request's `Spec for` read were
  re-keyed for the `updatedAt` it now asks
