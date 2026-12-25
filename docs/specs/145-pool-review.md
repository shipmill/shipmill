# S-145: A pool review proposes root-cause clusters, duplicates, work serving no goal, and focus moves

status: built
serves: G-22, G-23

## Problem

shipmill/shipmill#2740. shipmill judges each open item alone. Triage names the goal an issue
serves and groups issues that share one design, and product intake groups users' requests by
demand. Nobody reads the open pool as a whole, so nothing prepares the maintainer's moves on
it. On 2026-12-13 every one of those moves was made by hand in shipmill/shipmill:

- **Root causes.** Symptoms of one cause were built one by one while the work that removes
  the cause waited. The links that hold each symptom behind its cause were written by hand:
  #2631, #2549 and #2622 behind #2727, #2722 behind #2645, #2407 behind #2649
- **Duplicates among agent-filed issues.** #2700 repeated #2622 from the same case and was
  closed by hand. The App filed 216 issues in the week to 2026-12-12 (#2683)
- **Order and focus.** `project focus` is a move (spec 108), but nothing reads the pool and
  says why focus should move. Focus moved from #2279 to #2646 by hand once the maintainer saw
  that G-23's foundation had no project in focus
- **The pool against the direction.** Each issue names a goal, but nothing reports the open
  goals no open work advances, or the open pull requests that hold a slot for a goal the
  direction no longer lists

The maintainer accepted this work in a session on 2026-12-13 and asked to expedite it.

## Behaviour

A pool review reads one repository's open issues and pull requests, or a product's from its
home, and proposes. It never decides a move that is the maintainer's. What it writes as the
App, it writes through operations shaped as spec 143 says, each one under the repository's
policy.

Adds: `src/shipmill/pool.py`, `shipmill pool`, `pool review`, `pool propose cluster --root --member --case`, `pool take`, `shipmill-pool-review`, `<!-- shipmill:pool-review -->`, `<!-- shipmill:pool-run`, `tests/fixtures/pool/2026-12-13.json`

### The commands

Each runs from the repository's checkout, as spec 107's commands do. Each takes `--json`,
which prints one JSON object in spec 143's shape and writes nothing to stderr.

| Command | What it does | Writes |
| --- | --- | --- |
| `shipmill pool review [--product] [--dry-run] [--json]` | Reads the pool, computes the proposals below, reads what became of the earlier ones, and prints the open proposals | The record issue's body and one run comment |
| `shipmill pool propose cluster --root <n> --member <n> [--member <n> ...] --case "<text>" [--json]` | Records a root-cause cluster a session judged, with its case | The record issue's body and the run comment |
| `shipmill pool take <P-id> [--dry-run] [--json]` | Takes an open proposal the App may take: writes its links, or closes its duplicate | The links or the close, the item's comment, and the record |

- `--dry-run` prints what the command would write and writes nothing
- Under `[autonomy] triage = "observe"` none of them writes, and each prints what it would
  write. Under `propose` (an open `shipmill-hold` issue makes `act` read `propose`),
  `pool review` and `pool propose` write the record, and `pool take` refuses
- Every GitHub read and write goes through `shipmill gh`'s path (the App, the agent marker,
  the leak check, D-14). A command exits 2 as `shipmill gh` does when the App's token can't be
  had or the config sets `identity = "none"`

### What it proposes, and the evidence each carries

Each proposal has an id, `P-` and eight hex digits of the SHA-256 of its kind and its sorted
item references, so the same proposal keeps its id from run to run. Each also has a
fingerprint, eight hex digits of the SHA-256 of what its evidence was read from, which says
whether its cause changed (below).

| Kind | Found by | Evidence | Fingerprint over |
| --- | --- | --- | --- |
| `duplicate` | The command | The two issues, the number of shared phrases, one quoted shared phrase, and the line where one cites the other, if any | Both issues' `lastEditedAt` |
| `cluster` | A session's judgment, from the command's seeds | The root, the members, each member's open pull request, and the session's case | The root and members, and each one's `lastEditedAt` |
| `focus` | The command | Each project head's count of open items its own open items hold, the head in focus, and the slots | The head it names, the head in focus, and the counts |
| `no-goal` | The command | The open pull request, the goals its plan's `Serves:` line names, and the direction's goals | The pull request's head and the direction's goal ids |
| `idle-goal` | The command | The goal and the count of open items naming it | The goal and the open items naming it |

**Duplicates.** Two open issues are a duplicate when they share at least 20 eight-word
phrases (words lowercased, `Depends on` lines and fenced blocks left out) that no third open
item holds. A pair already joined in any form is never a duplicate: a parent and its
sub-issue, a blocked-by relation, a `Depends on` line, or a trusted hold sentence of one
naming the other (`triage_state.py`'s hold reading). Nor is a pair where either issue is
labelled `planned` (an accepted opportunity) or `goal-plan`: the maintainer's accept makes the
request product intake grouped under it, or the plan written for it, intended work, not a
copy. An opportunity not yet accepted that repeats its one request, as #2700 repeated #2622,
stays a duplicate. Each issue joins at most one duplicate,
the pair with the most shared phrases. The newer issue is the one to close, unless only the
newer one has an open pull request, in which case the older is closed. Proposals are ranked
by shared phrases, most first.

**Clusters.** A shared cause is a judgment, as triage's grouping of issues that share one
design is. The command proposes no cluster on its own. It prints two kinds of seed for the
session, and the session records each cluster it judges with `pool propose cluster`:

- `references`: an open issue whose body names another open issue outside a `Depends on`
  line, with no join between the two, with the sentence that names it
- `near`: two open issues with no join whose code spans (the backticked paths, commands and
  names of their bodies) give a cosine of at least 0.25, each span weighted by its inverse
  frequency over the open issues, with the spans they share, rarest first

`--json` also prints `items`, a digest of every open item for the session's reading: its
number, kind, title, goals served, labels, project head, joins, open pull request, and its
five rarest code spans.

`pool propose cluster` refuses a root or member that isn't an open issue (`NOT_OPEN`), a
cluster whose every member already waits on its root (`ALREADY_LINKED`), a link that would
make a cycle (`LINK_CYCLE`), a member in a product's other repository (`OTHER_REPO`), and a
proposal whose id was declined with the same fingerprint (`PROPOSAL_DECLINED`). It reports
every one of these that fails, as spec 143 says.

**Focus.** A project head is an open issue labelled `project` (spec 106). The command counts,
for each head, the open items outside the project that its own open sub-issues hold by a
blocked-by relation. It proposes focus on the head that holds the most when:

- no head is in focus and that head holds at least 3, or
- it holds at least 3 and at least twice what the head in focus holds

The proposal names the head to focus, the head whose focus comes off, and the slot it takes:
a free slot of `[agents] projects`, or the active head holding the fewest, to be held.

**The pool against the direction.** From `docs/product.md` on the default branch, an
`idle-goal` proposal names each goal the direction lists as open that no open issue's newest
trusted triage verdict and no open pull request's plan names on its `Serves:` line. A
`no-goal` proposal names each open pull request whose plan's `Serves:` line names only goals
the direction doesn't list as open. A plan serving `quality bar` is never `no-goal`.

### What it writes as the App, and what it only proposes

| Proposal | `pool take` writes, when | Otherwise |
| --- | --- | --- |
| `cluster` | Each member's blocked-by link to the root, by `shipmill link`'s operation, the relation alone (spec 171), and one comment on the root naming the members, the case and the proposal's id. The decision is work order, zone `implementation`, at `[autonomy] triage = "act"` | It stays a proposal |
| `duplicate` | The close of the duplicate, as GitHub's `duplicate` state reason, with a triage verdict comment whose first line is `Triage: **duplicate** of #<n>.` and whose next lines give the proposal's id and evidence. Zone `triage-verdict`, at most `notify` for this move (D-184): at `act` it closes, and at `notify` or `ask` it closes and also posts the decided comment and the `decided` label (needs-decision.md, A decided comment). The record reports each close. It asks no question per duplicate, since a close is reversible: a person's reopen is the veto | At `never` it stays a proposal |
| `focus`, `no-goal`, `idle-goal` | Never: a focus, hold or close is the maintainer's move (spec 108). `pool take` refuses `MAINTAINER_MOVE`, whose `fix` is the spec 108 command | The maintainer takes it with `project focus`, `project hold`, or by hand |

`pool take` checks before any write and refuses with spec 143's codes:

- `PROPOSAL_UNKNOWN`: the id is no open proposal of the record
- `PROPOSAL_STALE`: an item closed, the links or close it would write are already there, or a
  duplicate's two issues were linked since
- `PROPOSAL_DECLINED`: the maintainer declined it and its fingerprint is unchanged
- `MAINTAINER_MOVE`: its kind is the maintainer's
- `LEVEL_PROPOSES`: the triage stage's level doesn't let the App write it, or the zone is at
  `never`
- `OTHER_REPO`: it names an item of a product's other repository
- `LINK_REFUSED`: `shipmill link`'s operation refused a link, with its message

A write that fails after the retry policy (D-174) is `FAILED`. The codes join spec 143's
`Code`, each with its criterion here as its rule.

### Its record, on the forge

shipmill keeps no state of its own (N-2). The record is one issue per repository, opened by
the App on the first run that writes, titled `Pool review`, labelled `shipmill-pool-review`,
with `<!-- shipmill:pool-review -->` as its body's first line:

- **The body** is rewritten by each run and each `pool propose`: the open proposals, at most
  30, each a line with its id, kind, items, evidence and fingerprint, in the order they were
  ranked. A run adds at most 10 new proposals, the best evidenced first, so a large pool
  doesn't land on the maintainer at once (G-22). The body is read only when the issue's author
  is the `--bot-login` and no one else edited it last (D-16)
- **One comment per run**, whose first line is `<!-- shipmill:pool-run <time> -->` (UTC,
  ISO 8601 to the minute), lists what the run proposed, what was taken and by whom, what was
  declined, and what lapsed, each by its id with its fingerprint. The run comments are the
  history a later run reads. `pool propose` and `pool take` add to the run comment of the run
  they follow by editing it, and write no comment of their own
- **A proposal is taken** when the App's `pool take` wrote it, or by hand when its links, its
  close, or its focus are found already there
- **A proposal is declined** by a decision note on the record issue (D-181) whose `Choice:`
  line starts `decline P-<id>`, written with `shipmill decision note <record> --by <login>
  --text "decline P-<id>: <why>" --until "the evidence of P-<id> changes from <fingerprint>"`.
  The skills write that `Until:` line, so the note's condition is the fingerprint rule below,
  as spec 144 reads a note: its work isn't proposed again before its `Until:` holds. A decline
  note with no `Until:`, or one naming another condition, keeps the proposal declined until
  the maintainer says otherwise. A link the App wrote that is gone while both its issues are
  open, or a duplicate the App closed that was reopened, is declined too, and the run records
  it as `declined (undone)`
- **A declined proposal is not proposed again** while its note holds it: with the `Until:`
  line above, until its fingerprint differs from the one that line names, and a proposal
  declined by an undone write until its fingerprint differs from the one the run recorded.
  `pool review` drops it and `pool propose` refuses it
- **The record issue isn't work**: `shipmill-pool-review` joins triage's proposal labels
  (`triage_state.py`'s `PROPOSAL_LABELS`), so triage, the walk and `queue` read it as a
  proposal, as they read a goal plan

### Its GitHub read cost (G-15)

- **Only what changed.** A run first reads the record issue and spec 123's list query
  (`src/shipmill/item_list.py`) of the open items' `updatedAt`, labels and blocked-by
  relations. When no open item was updated after the newest run comment's time, the open set
  is the same, no comment came on the record since, and `docs/product.md` on the default
  branch is unchanged, the run prints the open proposals as they stand, `"unchanged": true`,
  and writes nothing
- **Otherwise one full read.** One paged GraphQL query reads the open issues with their body,
  `lastEditedAt`, labels, parent, blocked-by relations and their newest 10 comments, and one
  reads the open pull requests with their body. It costs about 3 points per 100 open items,
  about 10 points for this repository's 151 open items on 2026-12-13, and reads no REST
- **The bound.** A run reads at most 4,000 open items per repository, the most recently
  updated first, which stays under 3% of the hourly GraphQL limit (150 of 5,000 points). Past
  that it says `"partial": true`. A run's writes are bounded by its proposals: at most 10 new
  ones, each one write to the record plus, when taken, one write per link or close
- **The spend is printed.** `--json` carries `spend`, the GraphQL points and REST calls the
  run made, read from GraphQL's `rateLimit` and the calls `shipmill gh` counted
- **A product.** With `--product`, run in a product's home (`[product] repos`), it reads each
  listed repository's open items too, with the read token (D-84), at the same cost each. It
  writes only in the home, and a proposal naming a component's item is `OTHER_REPO`

### When it runs

- **Weekly, by default.** `skills/github-ship-watch/SKILL.md`'s Weekly retro gains a step that
  runs triage's pool review for the repository. A repository with no retro scheduled
  runs it by hand
- **By hand.** `skills/github-issue-triage/SKILL.md` gains a "Review the pool" workflow: run `pool
  review --json`, read its seeds and digest, read the bodies of the seeded issues, record each
  cluster it judges with `pool propose cluster` and its case, then `pool take` each proposal
  the App may take, and report the rest to the maintainer with the command that takes or
  declines each. It is triage's, not product intake's: product intake never acts (D-10), and
  the links and closes `pool take` writes are triage's moves under `[autonomy] triage`

## Acceptance criteria

- S-145-1: `shipmill pool review --json` prints one JSON object with `ok` true and a `result`
  holding `proposals` (each with `id`, `kind`, `items`, `evidence`, `fingerprint`, `state`),
  `references`, `near`, `items`, `unchanged`, `partial`, and `spend`, and exits 0
- S-145-2: On `tests/fixtures/pool/2026-12-13.json`, the open items of shipmill/shipmill as of
  2026-12-13 before that day's hand moves, `pool review` proposes #2700 as a duplicate of
  #2622, ranked first among the duplicates, and lists #2727 naming #2622 among its
  `references`
- S-145-3: Two open issues sharing at least 20 eight-word phrases no third open item holds are
  proposed as a duplicate, the newer one to close unless only the newer one has an open pull
  request, then the older, and are not when a parent link, a blocked-by
  relation, a `Depends on` line, or a trusted hold sentence joins them, or when they share
  fewer than 20
- S-145-4: `pool propose cluster --root 2727 --member 2622 --member 2549 --member 2631 --case
  "<text>"` on the fixture records a `cluster` proposal in the record's body and run comment,
  and `pool take` of it writes the three blocked-by links the maintainer wrote by hand on
  2026-12-13 and one comment on #2727 naming the proposal's id
- S-145-5: `pool propose cluster` refuses `NOT_OPEN`, `ALREADY_LINKED`, `LINK_CYCLE`,
  `OTHER_REPO`, and `PROPOSAL_DECLINED`, each with exit 2 and nothing written, and reports
  every failing one in one refusal
- S-145-6: A `focus` proposal is made exactly when no head is in focus and one holds at least 3
  open items, or one holds at least 3 and twice what the head in focus holds. It names the
  head to focus, the head losing focus, and a free slot or the active head to hold
- S-145-7: An `idle-goal` proposal names each open goal of the direction no open verdict or
  plan serves, and a `no-goal` proposal names each open pull request whose plan serves only
  goals the direction doesn't list as open. A plan serving `quality bar` is never `no-goal`
- S-145-8: `pool take` of a `focus`, `no-goal` or `idle-goal` proposal refuses
  `MAINTAINER_MOVE` with the spec 108 command as its `fix` and `next` `maintainer`, and writes
  nothing
- S-145-9: `pool take` of a `duplicate` closes it with the duplicate comment and the
  `duplicate` state reason at `triage-verdict = "act"`, closes it the same way and adds the
  decided comment and label at `notify` and at `ask` (D-184), posts no needs-decision question
  at any level, and at `never` refuses `LEVEL_PROPOSES`. `pool take` of a `cluster` refuses
  `LEVEL_PROPOSES` under `[autonomy] triage = "propose"`
- S-145-10: `pool take` refuses `PROPOSAL_UNKNOWN`, `PROPOSAL_STALE`, `PROPOSAL_DECLINED`,
  `OTHER_REPO`, and `LINK_REFUSED`, each with exit 2 and nothing written, and a failed write
  as `FAILED`
- S-145-11: The first run that writes opens the record issue as the App, titled `Pool review`,
  labelled `shipmill-pool-review`, its body starting `<!-- shipmill:pool-review -->`. Each run
  that writes rewrites the body with at most 30 open proposals and adds one comment starting
  `<!-- shipmill:pool-run <time> -->`, and adds at most 10 new proposals
- S-145-12: A decision note on the record issue whose `Choice:` starts `decline P-<id>`, a link
  the App wrote that is gone while both issues are open, and a duplicate the App closed that
  was reopened each make the proposal declined. A later run doesn't propose it again while its
  fingerprint is unchanged, and proposes it again once the fingerprint differs from the one
  the note's `Until:` line or the run's record names. A decline note with no `Until:` line
  keeps it declined whatever the fingerprint
- S-145-13: A run reads the record issue and spec 123's list query first, and when nothing
  changed since its newest run comment it makes no other read, prints `"unchanged": true`,
  and writes nothing
- S-145-14: A full read of N open items costs at most 3 points per 100 items plus the list
  query and the record read, reads no REST, and stops at 4,000 open items with
  `"partial": true`. `--json`'s `spend` reports the run's GraphQL points and REST calls
- S-145-15: Under `[autonomy] triage = "observe"` no pool command writes, and `--dry-run`
  writes nothing at any level
- S-145-16: `triage_state.py` reads an open issue labelled `shipmill-pool-review` as a
  proposal (`"proposal": true`), never as work to triage
- S-145-17: With `--product` in a product's home, a run reads each `[product] repos`
  repository's open items with the read token and writes nothing there
- S-145-18: `skills/github-issue-triage/SKILL.md` has a "Review the pool" workflow naming `pool
  review`, `pool propose cluster`, `pool take`, and the decision note that declines, and
  `skills/github-ship-watch/SKILL.md`'s Weekly retro runs it
- S-145-19: Two open issues sharing at least 20 such phrases are not proposed as a duplicate
  when either is labelled `planned` or `goal-plan`. On the fixture, #2700 and #2622 are then
  the only duplicate, and none of the accepted opportunities and the requests grouped under
  them, or #2367 and #2363, is proposed

## Out of scope

- **A cluster found by code alone.** On the fixture no text measure separated #2549 and #2631
  from the rest of the pool. Each named a different command (`decision show`, a hand-merge
  hint), and only a reading of their causes joins them to #2727. The command seeds clusters,
  and a session judges them. A measure that finds them unaided is a later spec, once the
  record holds enough taken and declined clusters to test one against
- **A gate tier for the review.** The Weekly retro schedules it. A gate row for an overdue
  review waits until a repository needs one without a retro
- **Two pull requests fixing one issue.** That case is github-pr-triage's
- **Writes in a product's other repositories.** A component's own review takes those, under
  that repository's policy
- **Closing or holding an item serving no goal.** That move stays the maintainer's

## Decisions relied on

- D-5
- D-10
- D-14
- D-16
- D-34
- D-61
- D-62
- D-84
- D-149
- D-154
- D-174
- D-181
- D-184

## Issues

- shipmill/shipmill#2751: S-145-1, S-145-2, S-145-3, S-145-6, S-145-7, S-145-11, S-145-12, S-145-13, S-145-14, S-145-16, S-145-17, S-145-19
- shipmill/shipmill#2752: S-145-4, S-145-5, S-145-8, S-145-9, S-145-10, S-145-15
- shipmill/shipmill#2753: S-145-18

## Verification

- S-145-1: ran `shipmill pool review --dry-run --json` on shipmill/shipmill on 2026-12-13: one object, `ok` true, `result` with every key named, exit 0. Since spec 171 the object is flat: the keys stand beside `ok` and `command`, with no `result`
- S-145-2: `pool review` on the fixture: #2700 over #2622 first with 99 shared phrases, and #2727 naming #2622 in `references`; holds
- S-145-3: the rule's tests on built pools (20 and 19 phrases, a third holder, each join form, the open pull request case); holds
- S-145-4: the fixture's cluster recorded and taken on the fake hub: three blocked-by links through chains.py link and one comment on #2727 naming the id; holds
- S-145-5: each refusal of `pool propose cluster` triggered with nothing written, and several in one refusal, a declined cluster included; holds
- S-145-6: the focus tests at each threshold, with a free slot, a head to hold, and none; holds
- S-145-7: `idle-goal` and `no-goal` on built pools; the live run proposed G-25 as idle, the one open goal no open item names; holds
- S-145-8: `pool take` of each maintainer's kind refuses `MAINTAINER_MOVE` with `next` `maintainer`; holds
- S-145-9: a duplicate taken at act, notify, ask and never; no question posted at any level (D-184); a cluster under propose refuses; holds
- S-145-10: each refusal of `pool take` with nothing written, links checked before the first write, and a write failing after others named as `FAILED`; holds. Since spec 171 (S-171-3) `written` names what landed, the record's body is written last, and the same command run again makes the steps that are left
- S-145-11: the first writing run opens the record, the body caps at 30 and a run adds at most 10, a kept proposal is never cut; holds
- S-145-12: declines by a note (with and without `Until:`), an undone link and a reopened duplicate, a decline older than 100 record comments included; holds
- S-145-13: an unchanged run reads the record and the list query only and writes nothing; holds
- S-145-14: the fake counts points per page and stops at 4,000 items across both kinds; the live run spent 14 points in 6 GraphQL calls and no REST for 151 open items; holds
- S-145-15: `observe` and `--dry-run` write nothing in each command; the live run was a dry run and wrote nothing; holds
- S-145-16: `triage_state.py` reads a `shipmill-pool-review` issue as `"proposal": true`; holds
- S-145-17: `--product` reads each component with the product's token, and writes nothing there; holds
- S-145-18: the triage skill's "Review the pool" workflow and the Weekly retro's step name the commands and the decline note; holds
- S-145-19: built pools with `planned` and `goal-plan`, and the fixture, where #2700 and #2622 are the only duplicate; holds
