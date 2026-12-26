# S-161: items show answers from the item cache as one typed answer, goals become items, and status --item, queue and status --summary are dropped

status: built
serves: G-15, G-23

## Problem

Spec 158 built the item cache and `shipmill items show N` beside the commands it may replace,
and left the choice of which side changes to "a later spec with its own `D-n`" (its section 6).
This is that spec. The skills and sessions still call the old commands: `shipmill status --item
N` (the start predicate's `start.holds` a session reads before a build, a check run's "still open"
lines, the triage and landing references), `shipmill queue` and `shipmill status --summary`. Each
of them reads GitHub on its own: `status --item` and `queue` run the gate's whole dry-run walk
(D-190), which reads every tier and runs `pr_gate.py` on every open pull request, and took 103 s
for 14 open pull requests on 2026-12-15 to print one item (shipmill/shipmill#2889, #2898), with
no timeout of its own; `status --summary` reads every open item again through `watch_state.py`
and `triage_state.py` (spec 091).

The maintainer first chose, on 2026-12-16, to move the three commands onto the cache internally
(option 1, D-200). On 2026-12-17 he dropped them instead (D-205):

- moving `status --item` meant computing every key of its schema 2 JSON (a bucket, the blocks and
  closes lines, the pull requests that close the item, the merge's zone, loop warnings) from reads
  the cache doesn't hold, while the skills read three things from it: the start predicate's
  `start.holds`, the conditions that keep an issue open, and the hand-off's step. `items show N`
  gains those three, and the skills call it
- `queue` is the gate's dry-run walk, which gets fast once the gate itself reads from the cache
  and reuses `pr_gate.py`'s verdicts (spec 159, a later spec, or v2), so a cache path built for
  `queue` now would be thrown away; `gate --dry-run --walk` stays, by its own name
- `status --summary` can later be given from the last tick's record

Approving that on 2026-12-17, he added two things (D-205): a goal of the direction becomes an
item in the cache, which `items show G-n` shows with the items it links to, and `items show N`
lists an item's open sub-issues. So `status --item G-n`'s goal state is kept rather than lost.
No listing command replaces `queue`: `gate --dry-run --walk` stays the gate's own.

Each old command also computed as it printed: `status --item`'s text held lines its JSON had no
field for, and its JSON was assembled from several records with keys dropped and added
(`WALK_DROPS`, `WALK_KEYS`, `PLACING_KEYS` in `src/shipmill/cli.py`). The maintainer decided on
2026-12-16 that every read command builds one typed answer and only presents it (D-201); this
spec applies that to `items show`, the one item command left.

The side-by-side test spec 158 asked for has run: `items show --compare` over the 12 open items
of a test repo gave `compare: same` on 11 (#2947, #2949), the twelfth a plan issue's `PLAN_OPEN`
row, which spec 160 part 3c-5 gives from the cache as intake does (S-160-25, #2992).

## Behaviour

Amended by spec 162 (D-213): `items show N` and `items show G-n` answer one typed graph
(`model.ItemGraph`) in place of `model.ItemAnswer` and `model.GoalAnswer`, and its JSON or text
prints that graph alone; sections 1, 2, 3, 5, 6 and 8 stand otherwise, and the criteria it
changes say how below.

Adds: D-201, D-205, `model.ItemAnswer`, `model.GoalAnswer`, `model.ItemLine`, `model.goal_state`, `Kind.GOAL`, `ItemRef`'s goal form, `views.GOAL`, `views.LINE`, the `children` field of `items show`, `items_show.answer`, `src/shipmill/views.py`, `views.View`, `views.ITEM`, `src/shipmill/present.py`, `present.json_of`, `present.text_of`, `model.ItemSource.read`'s `list_age`, `--text`, `-v`, the `cache`, `due`, `conditions`, `step` and `start` fields of `items show`; the gate's state files it reads exist at run time: `tick.json`, `handed.json`

It changes `shipmill items show N` (`src/shipmill/cli.py`, `src/shipmill/items_show.py`) to read
through spec 158's read path (`model.ItemSource`, `src/shipmill/item_cache.py`) with the bounds of
section 4, to compute its answer in one place (`src/shipmill/items_show.py`, `model.derive`,
`model.chain`, `src/shipmill/start.py`), and to print it through one generic presenter
(`src/shipmill/present.py`) by the output model's declaration (`src/shipmill/views.py`). It deletes
`shipmill status --item`, `shipmill queue` and `shipmill status --summary` with the code only they
run (`src/shipmill/item_status.py`, `src/shipmill/item_records.py`, `src/shipmill/item_links.py`,
`src/shipmill/status_summary.py`, where nothing else uses them), and switches the skills that call
them (`skills/`). It leaves the gate's tick and its listing (`src/shipmill/gate.py`,
`src/shipmill/walk.py`, `shipmill gate --dry-run --walk`), `shipmill status` without those flags,
the merge (`src/shipmill/merge_gate.py`, `src/shipmill/scripts/pr_gate.py`), the lifecycle moves
(`src/shipmill/moves.py`) and `skills/github-ship-watch/scripts/fleet.py` (whose `queue` is its
own and calls no `shipmill queue`) as they are, and writes nothing on GitHub.

### 1. One answer, computed in one place

`items show N` builds one typed answer, and nothing anywhere else computes what it prints
(D-201). The answer is the model's (D-195), since the reader builds it and the presenter and every
caller see it: `model.ItemAnswer`, one item: what it is (its `model.ItemRef`, kind, title, open or
closed, and state), who holds it (`holder`, placed through its chain), what is needed (`needs`: the
step that clears it, as its placement's `clears` names it) and by when (`due`, below), then its
detail: `own`, `chain`, `root`, `clears`, `conditions`, `step`, `start`, the walk reading (`walk`,
`reason`, `until`, `session`, `walk_error`, `tier`), `verdict` and `verdict_error`, `blocks`,
`unread`, `unknown`, `facts` and `cache` (`read_at`, `walked_at`, `listed_at`, `fresh`,
`read_only`).

`due` is the time the item's next step is due, from its derived reading alone: a question's
answer-by, a veto window's close, a hand's retry, a walk reading's `until`, the earliest that
applies; null when none does.

The three fields the skills read (D-205):

- `start`, the start predicate's answer (spec 130): `candidate`, and for a candidate for build
  work `holds`, each clause that holds it with its `clause`, `reason`, `holder` and what `clears`
  it, as `status --item --json`'s `start` gave them (S-130-15). It is computed by
  `src/shipmill/start.py`'s clauses over the derived readings of the repo's open set (the `wip`
  clause's in-progress issues, the `questions` clause's items waiting on the maintainer); no
  clause is computed a second way. The `claim` clause, which `status --item` never computed
  either, holds nothing in `items show`: a claim is the gate's own lease, read by its walk
- `conditions`, what keeps an open issue open: one entry per open item it waits on (its
  `waits_on`, its sub-issues, a held clause's item) with that item's `ref`, `state`, `holder` and
  what `clears` it, from that item's own derived reading, or the item's `ref` and why it is
  `unread`; a closed one is no condition. It is what a check run's "Still open" lines name
- `step`, the step the newest hand-off pair of shipmill's own or a trusted person's on the issue
  hands over (its `step=`, spec 017, read by `thread_marks.handoff_of`), null when none does

It is built by `items_show.answer(source, ref, gate, rules, now, max_age)`: N's drill and
derivation of spec 158 section 5 (`items_show.show` today), with the derived readings of the
repo's open set the start predicate reads. The rules are those `items show` derives with today
(`_item_rules_of` in `src/shipmill/cli.py`: the resolved roles, the App's bot login, `[agents]
parked_days`, `retry_hours`, `[product]` home), and the gate's state is the last tick's
`tick.json` and `handed.json` in the checkout's state folder (`items_show.gate_record`).

`items show N` keeps its `-R`; its `schema` 1 output and its `--compare` go (spec 158 promised the
output no compatibility). Section 8 adds `children` to the answer, `items show G-n` and `items
list`.

### 2. Presentation computes nothing

Output has its own model beside the data model, and a renderer that knows no field:

- **The data model** (`model.ItemAnswer`) is flat and knows nothing of output: no field order,
  label or text selection is declared on it
- **The output model**, `src/shipmill/views.py`, declares one `views.View` per answer type: the
  answer type it presents and `text`, the names of the fields text shows by default, in their
  order. It holds `views.ITEM = View(model.ItemAnswer, text=("ref", "kind", "title", "state",
  "holder", "needs", "due"))`. Every output declaration lives in this one file: no command and no
  renderer holds a list of fields
- **The renderer**, `src/shipmill/present.py`, is generic. `present.json_of(answer)` serializes
  every field of the answer, named as the answer names it, nothing added, dropped or renamed.
  `present.text_of(answer, view)` prints one labelled line for each field `view.text` names, from
  that field's value alone, and under `-v` one for every field. It has no other formatting logic,
  so no text line exists without a JSON field behind it
- **The format:** JSON when stdout is not a terminal (an agent, a script, a pipe), text when it is;
  `--json` forces JSON and `--text` forces text, and the two are refused together. A person piping
  to `grep` passes `--text`. The skills run their commands with stdout captured, so they get JSON
- the exit codes stay: 0 for an answer, 1 when the cache can't open at all (S-158-12), 2 for a
  missing item or a bad argument
  - Amended by spec 169 (D-224): 2 when the cache can't open or the item can't be read too, with the refusal object on stdout; 1 is an unexpected failure alone

### 3. What stays a live read

The cache answers what an item's facts decide. A decision that a write depends on, or that the
cache doesn't hold, is read live:

- **A pull request's verdict.** `items show` runs no `pr_gate.py` (S-158-11): an open pull
  request's answer carries spec 159's stored verdict (`model.VerdictStore.get`) when its key
  matches the pull request's current key, else `verdict` null and `verdict_error` `not judged at
  <sha7>: the gate hasn't judged it yet`. Until spec 159's store is built, no key matches
- **The release hold.** Whether a `shipmill-hold` issue is open (D-15), which lowers the land level
  and holds the start predicate, is read live on every call, one list read of the open issues with
  that label, never served from the cache's kept answers: a hold opened a minute ago holds
  `start.holds` on the next call. D-196's hour stands for the other repo reads. Amended in #3116
  (D-211): by default the open hold issues come from N's repo's kept listing, as it is, and a
  hold opened since holds `start.holds` once a `--fresh` call reads it; `--fresh` reads it live.
  Amended in #3187 (D-217): a hold a shipmill write filed holds at once (spec 158 section 11);
  one filed by hand holds once the gate's tick keeps its list read (spec 158 section 11,
  S-158-38), `shipmill claim N --build` or `progress --holds` reads it (section 10), the kept
  listing is dropped, or `--fresh` reads it; `--fresh` is a debugging read no workflow runs
- **The merge** runs `pr_gate.py` fresh on the head it merges and never reads the cache or a
  stored verdict (spec 055, D-194); unchanged
- **A lifecycle move** reads what it needs before its write fresh and nothing after it (D-192);
  unchanged. Amended in #3187 (D-217): it tells the cache what it wrote (spec 158 section 11),
  so `items show N` shows the move with no read and no `--fresh`
- **The gate's real tick** reads GitHub and walks as before (D-58, D-87, D-154), and writes no
  row (S-158-8): its walk decides hands and launches, and `items show` reads its result, never
  replaces it
- **A closed item** answers from its facts (open false, its `closed_at`), with no holder, chain or
  walk reading; `status --item`'s live read of its closer and the release tags that carry its fix
  (#2001) goes with that command

### 4. Freshness

`items show N` asks the read path for N and its drill with two bounds:

- `list_age`, the oldest the repo's list read may be: **0** for N's repo, so every call runs that
  repo's list read first (one paged GraphQL query, spec 123, 100 items a page), which deletes every
  row whose `updatedAt`, head or check rollup moved (S-158-3, S-158-27); and
  `item_cache.ANSWER_AGE` (one hour, D-196) for another repo the drill reaches (S-158-28). It
  answers what a session acts on (a build's start, a check run), so a comment, a push or a
  finished check is seen on the next call, not after `cache_days`. `model.ItemSource.read` gains
  `list_age`, which defaults to its `max_age`
- `max_age`, the oldest a row may be: `[agents] cache_days` (S-158-19). A row the list read
  didn't delete holds facts GitHub hasn't moved since, so it is kept for that long
- the triage rules' repo reads (tags, decided pull requests, the direction's history) are served
  from the cache's answers for at most `ANSWER_AGE` and read again after (D-196); the hold read
  is not one of them (section 3)
- time-bound states (a hand past `retry_hours`, a parked issue, a veto window, a walk reading's
  `until`) are derived with the reader's clock (S-158-20)
- the walk readings are the last tick's: an item that tick walked carries its `walk`, `reason`,
  `until` and `session`; one it didn't, or with no tick recorded, carries `walk` null and
  `walk_error` `not walked by the last tick` (with its time) or `no tick recorded`, and its holder
  is its own (`model.waiting_holder`) placed through its chain

`--fresh` reads N and its drill again from GitHub (`max_age` 0) and serves no kept answer.

Amended in #3116 (D-211): the bounds above are `--fresh`'s. By default `items show` answers from
the cache as it is, both bounds `model.AS_IS`:

- **No list read and no hold read.** N's repo's listing is the one the cache keeps, at any age:
  the list read keeps it in the cache's `answers` table, in the transaction that writes its
  `listed_at`. With none kept, the list read runs once rather than guessing the open set, so the
  start predicate never reads "no holds" from missing data; a failed one fails the answer. No other
  repo the drill reaches is list-read
- **Rows and answers as they are.** A kept row answers at any age, `cache_days` included, and the
  triage rules' kept answers (D-196) and the goal rows (section 8) at any age too; a row the cache
  has none of is read alone, in the batched read of S-158-5
- **The age is shown.** The answer's `cache` gains `rows`, the `read_at` of each row it names (N,
  its drill, their parents and the held items), and `counted_at`, the oldest row of the open set
  the start predicate counted; `views.ITEM` and `views.GOAL` show `cache` in text. Amended in #3177 (D-216): the answer names no cache age, in JSON or text, and `cache` goes
- **`--fresh`** is the one way past the cache: N's repo's list read, N and its drill again
  (`max_age` 0), the open set within `cache_days`, the hold read live, no kept answer served.
  A skill that acts on the answer passes it. Amended in #3187 (D-217): no skill passes it, and
  it reads everything live (section 10)
- **Freshness** is the gate's tick's work. Its list read writes no listing and no `listed_at` to
  the cache today (it writes the rows the triage read and `pr_gate.py` read in full); the
  gate-from-cache spec makes the tick keep the listing
  Amended in #3187 (D-217): each real tick keeps its list read as the kept listing (spec 158
  section 11, S-158-38), so while a gate runs the default read answers as of the last tick

### 5. The dropped commands

- **`shipmill status --item`** (an item's number and a goal's `G-n`), **`shipmill queue`** and
  **`shipmill status --summary`** are deleted, and each call exits 2 naming what to run instead:
  `shipmill items show N` for `status --item N`, `shipmill items show G-n` for `status --item
  G-n`, `shipmill gate --dry-run --walk` for `queue`, and `shipmill
  status` for `status --summary`
- their code is deleted where nothing else uses it: `_status_item` and its `watch_state.py` read,
  `_item_walk`, `WALK_DROPS`, `WALK_KEYS`, `PLACING_KEYS`, `item_status.explain` and the goal and
  closed-item explanations, `_queue_gate` and `_listing_argv`, `_status_summary` and `_read_open`,
  `src/shipmill/status_summary.py`, `src/shipmill/item_records.py` and `src/shipmill/item_links.py`,
  `items show --compare` (`_status_item_run`, `items_show.compared`) and `items_show.Shown`'s own
  text and record, and `watch_state.py`'s `--item` and `--open-items` flags, which only `status
  --item` and `status --summary` passed. No command prints a hint naming a dropped command
- `shipmill gate --dry-run --walk` stays the gate's own listing and prints what it printed before
- **The skills** switch in the same pull request that deletes the commands, so a plugin release
  never names a command its pinned CLI lacks: a line that read `status --item N` reads `items show
  N` and the field it names (`start.holds` before a build, `conditions` for a check run's "Still
  open" lines, `step` for a hand-off), a line that ran `queue` runs `gate --dry-run --walk`, and
  a line that ran `status --summary` runs `shipmill status`; github-ship-watch's description names
  `shipmill status` and `items show N`
- **Earlier specs' criteria:** each criterion of an earlier spec whose behaviour is one of the
  dropped commands, or `items show`'s `schema` 1 output or its `--compare` (S-158-15, S-158-18,
  and S-160-25's comparison), is marked `dropped in #3048, see D-205` in the pull request that
  deletes it, with its test, and that pull request lists each criterion it marks; a criterion that
  also checks behaviour that stays (the gate's walk, a state rule, a record the gate writes) is
  kept and its test moved onto that behaviour. The specs touched include 088, 091, 094, 104 and
  141, and single criteria of 069, 106, 130, 131, 146, 149, 152 and 158 among others
- **Docs:** `docs/flow.md`'s lines that name a dropped command (a goal's and a held project's
  `status --item`) name `items show N` or `items show G-n` instead, in the same pull
  request

### 6. Speed and calls

On shipmill/shipmill with at least 14 open pull requests, measured as S-158-26 measured (a
logging `gh` first on `PATH`), with the cache's rows and answers within their bounds, `items show
N` makes one list read (a query per 100 open items), the hold read, and no read per open item,
runs no `gate` process and no `pr_gate.py`, and answers within 10 s (`status --item` took 103 s);
on an empty cache it reads N and its drill once each. The count and time are written into this
spec's Verification. Amended in #3116 (D-211): that count is `--fresh`'s; by default a warm call
makes no read of GitHub (S-161-32).

### 7. Release

It ships on its own schedule, possibly in spec 160's release: it is not part of spec 160's hold
(shipmill/shipmill#2965) and needs no hold of its own. Its pull requests merge after spec 160 part
4 (shipmill/shipmill#2961), whose retirement of legacy parsers in `src/shipmill/item_status.py`,
`src/shipmill/status.py` and `src/shipmill/walk.py` lands before this spec deletes those paths.

### 8. Goals and sub-issues

**A goal is an item.** An entry of kind goal in the direction (spec 105, `docs/product.md` and
the files its sections moved to) is an item of kind `goal` (`model.Kind.GOAL`). A measure, or an
entry of neither kind, is no item: `items show G-n` of one exits 2 naming `shipmill goals report`.

- **Its reference:** `model.ItemRef` gains a goal form, `owner/name G-n`: `ItemRef.parse` reads
  it beside `owner/name#N`, and with a home repo a bare `G-n`; it holds either a number or a goal
  id, never both, and hashes and prints as the number form does. A repo's numbered items order by
  number, then its goals by n (`G-2` before `G-10`)
- **Its facts** are `model.GoalFacts`: its id, text, `Met:` or `Dropped:` sentence and horizon
  (`by`, and whether a date horizon has passed), read from the direction on the default branch as
  product intake reads it (`intake.Goal`). They live in the cache's `goals` table, one row per
  goal; a read of the direction writes every goal it has and deletes the rows of goals it no
  longer has
- **Its freshness:** the cache's `direction` table keeps the blob SHA of each direction file the
  goal rows were read from. A goal read compares them with the default branch's (one tree read),
  keeps the rows while they match, and reads the direction again when one moved; `max_age` bounds
  them as any row. The triage rules' direction history stays a repo read in the answers table
  (section 4): it serves the rules, not the goal rows
- **The cache's schema** version is raised (S-158-4) for the two tables and the `goal` kind, so a
  cache of the old schema is rebuilt
- **Its links** are computed when it is read, from the cache's item rows, and not stored:
  - its plans: each issue labelled `goal-plan` that product intake counts as a plan
    (`intake.is_plan`: its body opens with the plan pair, `plan goal=G-n`, or the App opened it)
    and whose pair names the goal. Only a person with write access sets a label, so the label is
    the trust rule. An unlabelled issue's pair links nothing, and an accepted opportunity
    (`answer=accept goal=G-n`, intake's trigger for a new plan) is no link
  - its projects: each open issue labelled `project` whose parent is one of its plans, open or
    closed, as `goal_rows` takes them

**`items show G-n`** builds `model.GoalAnswer`: `ref`, `title`, `open`, `state`, `holder`,
`needs`, `by`, `plans` (one line per open plan), `projects` (one line each), `unread`, `facts` and
`cache`. Its state, holder and `needs` are `model.goal_state`'s, from the cache alone:

- `GOAL_MET` or `GOAL_DROPPED` from the direction, held by none
- `GOAL_PLANNED` while one of its projects is open, held by the projects (`project #P open`)
- `GOAL_WRITTEN` otherwise: held by its newest open plan's own holder from that plan's derived
  reading (`plan #P reads <state>`), or by none with no open plan (`no open plan`)
- `GOAL_OVERDUE`, held by the agent, for a written or planned goal whose date horizon has passed
  or whose release horizon is tagged, until a goal review by the App names that goal and horizon;
  the release tags and the goal reviews (`intake.reviewed`'s one query) are repo reads served from
  the cache's answers for at most `ANSWER_AGE` (section 4)

It differs from product intake's `goal_rows` (spec 106), which also reads the plan triggers
(`plan_rows`' `PLAN_DUE` and `PLAN_WAITS`, from the opportunities, pull requests, specs, verdicts,
room and the goal report) and a finished plan's trusted outcome (`checked`), and reads each plan's
`PLAN_*` row: a goal with no open plan reads `no open plan`, not whether a plan is due; an
accepted plan with no project open yet reads `GOAL_WRITTEN` held by that plan's holder, not
`GOAL_PLANNED`; and a goal whose check holds reads by its projects, not `GOAL_PLANNED` held by
the maintainer. Product intake keeps its own `goal_rows`, which the gate and the watch read.

**`items show N`** gains `children`: one line per open sub-issue of N (its `children` facts),
closed ones left out, an unread one in `unread`. `conditions` keep their own entry
(`model.KeptOpen`), since a check run's "Still open" lines name an unread condition among the
open ones; `children` are lines, and an unread child is in `unread` alone.

**One line, one form.** A line is `model.ItemLine`: `ref`, `kind`, `title`, `state`, `holder`
and `clears`, from that item's own derived reading (a goal's from `model.goal_state`).
`views.LINE = View(model.ItemLine, text=("ref", "state", "holder", "clears", "title"))` declares
its text, and `present.text_of` prints a field that holds lines as one line per entry, the LINE
view's fields in order; JSON prints each line's fields. `views.GOAL` declares `GoalAnswer`'s
text.

### 9. The build, in three parts

1. The answer and the presenter, and `items show` on the cache, in two pull requests: first
   `model.ItemAnswer`, `src/shipmill/views.py`, `src/shipmill/present.py`, the format choice, `-v`
   and `model.ItemSource.read`'s `list_age`; then `items_show.answer` with `start`, `conditions`
   and `step`, the live hold read and `--fresh`. S-161-1, S-161-3 to S-161-8, S-161-15, S-161-16,
   S-161-19 to S-161-24
2. Goals, sub-issues and the list (section 8): the goal item and its cache schema, `items show
   G-n`, `children` and the line form. S-161-27 to S-161-31
3. The three commands and their code deleted, the skills switched, the earlier specs' criteria
   marked dropped, and the measurement. S-161-17, S-161-18, S-161-25, S-161-26

### 10. Live at the write, and `--fresh` for debugging alone

Amended in #3187 (D-217). D-211 left `--fresh` as the way a skill acts on fresh state, and the
skills called it in five places. The maintainer decided on 2026-12-20 that no workflow needs it:
an answer goes stale while the agent thinks anyway, and the protection belongs at the write. So
each place a stale read could do harm moves its live read into the command that writes, and the
rest read `items show N` as it is:

| Where | What could go wrong | What reads live now |
|---|---|---|
| A session the gate didn't start decides to build (`take` yes with action build), github-issue-triage's SKILL.md and `references/spec-gate.md` | a stale take starts a build that is now held | `shipmill claim N --build` checks the start at the claim |
| A status comment names the holds' state, `references/comments.md` and `references/triage-rubric.md` (VERIFY_DUE) | a stale state is published on GitHub | `shipmill progress N --holds` writes the list from its own live read |
| An item's state after shipmill's own move, `references/needs-decision.md` and product-intake's SKILL.md | the cache doesn't know the write | nothing: the write updated the cache (spec 158 section 11) |
| pr-triage reads a stored verdict, github-pr-triage's `references/landing.md` | a stale match skips judging a pull request that moved | nothing: a skipped judgment only delays a land, and `shipmill gh pr merge` runs `pr_gate.py` fresh every time (spec 055) |
| Debugging why `items show` disagrees with GitHub | | `items show N --fresh`, a person's or an agent's debugging read, which no skill names |

Adds: `claim --build`, `progress --holds`

- **`shipmill claim N --build`** checks N's start before it takes the claim: it reads what
  `--fresh` read under D-211 (N's repo's list read, N and its drill with `max_age` 0, the open set
  within `cache_days`, the hold live), computes `start.take` for N, and takes the claim only when
  the take's answer is yes with the action build. Otherwise it writes no claim ref and exits 1,
  printing each entry of the take's `because` (its clause, the item it is on, who holds it and
  what clears it) as `items show` prints them; `--json` goes with `--build` too, printing the
  take. The take reads N's claim refs without the claiming holder's own claim, so a session that
  renews its claim with `--build` is not held by itself. Its reads write the rows and the kept
  listing they read, as any read does. `--build` takes an issue: a pull request exits 2 after the
  read of N and writes no claim ref; `--release` or `--list` with `--build` exits 2 before any
  read or write; a claim without it reads no start, as today. A session the gate didn't start passes it on every build claim; a
  gate session's build is its walk's hand (D-186), and its claim stays as it is
- **`shipmill progress N --body-file F --holds`** writes the status comment with its holds
  read live: it reads N and its drill with `max_age` 0 after N's repo's list read, and appends to
  the body the line `Still open, as shipmill read them when it wrote this comment:` and one item
  per open or unread node at the end of a blocking edge out of N or a direct member of N over
  `part_of`, with its `state`, its `holder` (a login in a code span) and its `needs`; with none,
  it appends nothing. The agent's body says why the check waits and names no hold's state. Its
  reads write the rows and the kept listing they read, as `claim --build`'s do. Without
  `--holds`, `progress` reads only what it reads today (the status comment it edits); a dry run
  with `--holds` reads and prints the body it would write
- **`--fresh`** is a debugging read that reads everything its answer uses live: N's repo's list
  read, N, its drill and the open set the start predicate counts with `max_age` 0, the hold read,
  the triage rules' repo reads with no kept answer served (D-196's hour included), and the list
  read of every other repo the drill reaches; it rewrites the rows and the listing it read. It
  has no need to be fast (#3181 was closed on that). `shipmill items show --help` says so, and
  names the item cache's default read as the one a workflow uses
- **The skills** name no `items show ... --fresh`: the five places read as the table says, and a
  test keeps it so

The build, in three pull requests, after spec 158 section 11's first:

1. `claim --build` and `progress --holds` (S-161-37 to S-161-39)
2. `--fresh` reading everything live, and its help (S-161-40)
3. The skills switched, and the test that keeps `--fresh` out of them (S-161-41, S-161-42),
   after the two above and spec 158 section 11's first pull request

## Acceptance criteria

- S-161-1: `items show N` on an open item reads through `model.ItemSource` with `list_age` 0 for
  its repo and `max_age` of `[agents] cache_days`, runs no `gate` process, no `watch_state.py` and
  no `pr_gate.py`, and on a warm stand-in repo of 14 open pull requests makes one list query, the
  hold read and no read per open item. Amended in #3116 (D-211): under `--fresh`; by default the
  bounds are `model.AS_IS` and a warm call reads nothing (S-161-32)
  - Amended in #3197 (D-217): under `--fresh` the open set is read with `max_age` 0, so a read per
    open item; the default read still makes none (S-161-32, S-161-40)
- S-161-2: dropped in #3046, see D-205, with `status --item`'s schema 2 output it checked
- S-161-3: `items show N --json` prints `present.json_of` of N's `model.ItemAnswer`, and its text
  `present.text_of` of it by `views.ITEM`, on the same cache, gate state and clock
  - Amended by spec 162 (D-213): `items show N --json` prints `present.json_of` of a `model.ItemGraph` and its text
    `present.graph_text` of it (S-162-16, S-162-17)
- S-161-4: the answer's `start` is `src/shipmill/domain/gate/start.py`'s answer over the derived readings of
  the repo's open set: on a fixture at the `wip` limit and one at the `questions` limit, a
  candidate's `start.holds` names that clause, its holder and what clears it, as `status --item
  --json`'s `start` did before this spec; a non-candidate's is `candidate` false
  - Amended by spec 162 (D-213): the start predicate's answer is the root node's `take`, which `start.take` computes through `start.holds`, and `start` goes (S-162-10)
- S-161-5: for an open pull request whose stored verdict's key matches, `items show N` carries
  that verdict; with no matching key it carries `verdict` null and `verdict_error` `not judged at
  <sha7>: the gate hasn't judged it yet`; in neither case does it run `pr_gate.py`
  - Amended by spec 162 (D-213): the stored verdict moves into the graph's `detail`, and the pull request's `take` reads it (S-162-11, S-162-19)
- S-161-6: a comment, a push or a finished check run on N since the last call moves the list read's
  `updatedAt`, head or rollup, and the next `items show N` reads N again and answers the new state
  with no `--fresh`. Amended in #3116 (D-211): the next call whose list read runs, `--fresh` or a
  call with no listing kept; by default the kept row answers as it is (S-161-33)
- S-161-7: an item the last tick didn't walk carries `walk` null and `walk_error` `not walked by
  the last tick` with its time, and with no `tick.json` `no tick recorded`; its holder is its own
  placed through its chain
  - Amended by spec 162 (D-213): the walk reading moves into the graph's `detail`, unchanged (S-162-16, S-162-19)
- S-161-8: `items show N --fresh` reads N and its drill with `max_age` 0, serves no kept answer,
  and runs no `pr_gate.py`. Amended in #3116 (D-211): it also runs N's repo's list read and the
  live hold read (S-161-35)
- S-161-9: dropped in #3046, see D-205, with `items show --compare`
- S-161-10: dropped in #3046, see D-205, with `queue` on the cache
- S-161-11: dropped in #3046, see D-205, with `queue` on the cache
- S-161-12: dropped in #3046, see D-205, with `queue` on the cache
- S-161-13: dropped in #3046, see D-205, with `status --summary` on the cache
- S-161-14: dropped in #3046, see D-205, with `queue --compare`
- S-161-15: `model.ItemSource.read(refs, *, max_age, list_age)` runs a repo's list read when its
  `listed_at` is older than `list_age`, which defaults to `max_age`; a drill reaching another repo
  relists it when older than `item_cache.ANSWER_AGE`. Amended in #3116 (D-211): `list_age`
  `model.AS_IS` lists no repo and `max_age` `model.AS_IS` serves a row of any age, as `items show`
  reads by default
- S-161-16: an AST check finds that `items show` reaches its answer through `items_show.answer`
  alone, that no module but `src/shipmill/domain/gate/start.py` computes a start predicate clause, and that
  `src/shipmill/present.py` imports no module that reads GitHub, the cache or the clock and names
  no field of any answer
  - Amended by spec 162 (D-213): the check also finds that no module but `src/shipmill/domain/gate/start.py` builds a `model.Take` and no module but `src/shipmill/item_graph.py` a `model.Edge`; `present.graph_text` reads the graph alone and knows the graph's shape, D-213 refining D-201 for it (S-162-4, S-162-9, S-162-18)
  - Amended by spec 169 (slice 6): the answer is `src/shipmill/ops/item_answer.py`'s `answer` and `goal_graph`, which `read` of `src/shipmill/commands/items_show.py` alone calls for the command, and the module that builds a `model.Edge` is `src/shipmill/domain/graph_build.py`
- S-161-17: `shipmill status --item N`, `shipmill status --item G-n`, `shipmill queue` and
  `shipmill status --summary` each exit 2 naming `shipmill items show N`, `shipmill items show
  G-n`, `shipmill gate --dry-run --walk` and `shipmill status` respectively; the code section 5 lists is gone, `src/shipmill/item_records.py`,
  `src/shipmill/item_links.py` and `src/shipmill/status_summary.py` keep only what another command
  imports, and no command prints a hint naming a dropped command
- S-161-18: on shipmill/shipmill, warm, with at least 14 open pull requests, a recorded count and
  time show `items show N` at most one list read, the hold read and no read per open item within
  10 s, and on an empty cache no more calls than N and its drill; the numbers are written into
  Verification. Amended in #3116 (D-211): that is `items show N --fresh`; by default a warm call
  makes no `gh` run and an empty cache makes the list read once and N's and its drill's reads
  - Amended by spec 162 (D-213): the graph takes the open set of N's repo on every call, from the kept listing as D-211 has it, so an empty cache reads N, its drill, the open set and the members' rows once each, in batches (S-162-16, S-162-23)
- S-161-19: `items show N --json` prints `present.json_of` of its answer, every field of
  `model.ItemAnswer` present and none added
  - Amended by spec 162 (D-213): every field of `model.ItemGraph`, which replaces `model.ItemAnswer` (S-162-16)
- S-161-20: an integrity test finds that every name in every `views.View`'s `text` is a field of
  that View's answer type, that `items show` prints through a View declared in
  `src/shipmill/views.py`, and that no module but `src/shipmill/views.py` declares a list of an
  answer's fields for output
  - Amended by spec 162 (D-213): `views.ITEM`, `views.LINE`, `views.GOAL`, `views.View` and `src/shipmill/views.py` go, and `items show` prints through `present.json_of` and `present.graph_text` (S-162-17, S-162-20)
- S-161-21: `items show N`'s text prints one labelled line per field `views.ITEM.text` names, in
  that order, from that field's value alone, and `-v` one line per field of the answer;
  `views.ITEM.text` is `ref`, `kind`, `title`, `state`, `holder`, `needs`, `due`. Amended in
  #3116 (D-211): and `cache`, last
  - Amended by spec 162 (D-213): its text is `present.graph_text` of the graph, and `-v` goes (S-162-17, S-162-18)
- S-161-22: with stdout not a terminal, `items show N` prints JSON; on a terminal, text; `--json`
  and `--text` force their format, and both together exit 2
- S-161-23: with a `shipmill-hold` issue opened after the cache's kept answers were read, the next
  `items show N` of a build candidate carries the hold in `start.holds`, the hold read made live
  with no `--fresh`. Amended in #3116 (D-211): the next `items show N --fresh`; by default the
  hold issues are the kept listing's, as it is (S-161-34, S-161-35)
  - Amended by spec 162 (D-213): the hold is a `hold` entry of the root's `take.because` and a `hold` edge (S-162-3, S-162-10)
- S-161-24: on a fixture of an open issue waiting on two open items of its repo, one closed item
  and one item whose read failed, its `conditions` name the two open items with each one's
  `state`, `holder` and `clears` from its own derived reading, and the unread one with its why,
  and not the closed one; an issue whose newest trusted hand-off pair says `step="run the
  migration"` carries that `step`, and one whose only hand-off pair is an untrusted author's
  carries `step` null
  - Amended by spec 162 (D-213): `conditions` go: what keeps an issue open is its take's `because` and its `needs`, and the hand-off's step is `detail.step` (S-162-10, S-162-13, S-162-19)
- S-161-25: no file under `skills/` and no line of `docs/flow.md` names `status --item`,
  `shipmill queue` or `status --summary`; the references that read `status --item` (the start predicate's `start.holds` before
  a build, a check run's "Still open" lines, a hand-off's step) name `items show N` and the field
  they read, and github-ship-watch's description names `shipmill status` and `items show N`
  - Amended by spec 162 (D-213): the skills read `items show N`'s graph: the root's `take` before a build, the `dst` of its blocking edges and its direct members over `part_of` (one `part_of` edge into the root), each open or unread, for "Still open", `detail.step` for a hand-off (S-162-21)
- S-161-26: `shipmill gate --dry-run --walk` prints what it printed before this spec, no command but
  `gate` starts it, and `shipmill script specs coverage` passes with every earlier criterion whose
  behaviour was a dropped command, `items show`'s `schema` 1 output or its `--compare` marked
  `dropped in #3048, see D-205`
- S-161-27: `ItemRef.parse("acme/app G-3")` and, with home `acme/app`, `ItemRef.parse("G-3")`
  give the goal form, which prints `acme/app G-3`, equals and hashes case-blind on the repo, holds
  no number, and orders after the repo's numbered items, `G-2` before `G-10`; text such as `G-0`,
  `G3` or `acme/app G-3 x` is refused; `model.Kind` has `goal`, and `item_cache.SCHEMA` is raised
  so a cache of the old schema is rebuilt with its `goals` and `direction` tables
- S-161-28: with the direction's blob SHAs unchanged since the goal rows were kept, `items show
  G-n` makes one tree read and reads no direction file (amended in #3116, D-211: by default, with
  the goal rows kept and holding G-n, it makes no tree read); after a push that changes
  `docs/product.md` it reads the direction again, answers from the new text, and deletes the row
  of a goal the new text no longer has, whose `items show G-n` then exits 2; `items show G-n` of a
  measure exits 2 naming `shipmill goals report`
- S-161-29: on fixtures of a met goal, a dropped one, one with an open project under a closed
  plan, one with an open plan and no project, one with no plan, one past its date horizon, one
  whose release horizon is tagged and one overdue already reviewed by the App, `model.goal_state`
  gives the state, holder and note section 8 lists; on the met, dropped, open-project, past-date,
  tagged and reviewed fixtures, product intake's `goal_rows` gives the same state and holder
  - Amended by spec 162 (D-213): `model.goal_state` reads the goal's open plans and projects from the graph's members (S-162-15)
- S-161-30: `items show G-n` prints `model.GoalAnswer` through `present.json_of` and `views.GOAL`:
  its state, holder and `needs` from `model.goal_state`, `plans` one line per open plan and
  `projects` one line per open project, each line's `state`, `holder` and `clears` from that
  item's own derived reading, and its text one line per linked item; an unlabelled issue whose
  body opens `plan goal=G-n`, and an issue whose relay reads `answer=accept goal=G-n`, are in
  neither
  - Amended by spec 162 (D-213): `model.GoalAnswer` goes: `items show G-n` prints the goal's graph, its plans its open direct members over `part_of` and its projects their open members labelled `project`, a project under a closed plan included, while an unlabelled `plan goal=G-n` issue and an `answer=accept goal=G-n` relay give no edge (S-162-3, S-162-5, S-162-16, S-162-24)
- S-161-31: on a fixture of an issue with three sub-issues, two open and one closed, `items show
  N` carries `children` with one line for each open one, with its `state`, `holder` and `clears`,
  and none for the closed one; an issue with no sub-issues carries `children` empty
  - Amended by spec 162 (D-213): `children` go: an issue's open sub-issues are its open direct members over `part_of` (S-162-5, S-162-19)
- S-161-32: added in #3116 (D-211): on a warm cache, `items show N` with no `--fresh` makes no
  read of GitHub: no list read, no hold read, no item read and no read of the triage rules' kept
  answers, with 14 open pull requests, with `[agents] wip` and `questions` set, and with the rows
  older than `cache_days`
- S-161-33: added in #3116 (D-211): with no `--fresh`, a row the cache has none of is read alone,
  with no list read, and a kept row whose item moved on GitHub answers as it was kept until a
  `--fresh` call
- S-161-34: added in #3116 (D-211): with no listing of N's repo kept, `items show N` makes its list
  read once, which the land level's hold and the start predicate share, and keeps it, so the next
  call makes none; a kept listing reads back equal to the one listed, its default head with it;
  with none kept and the list read failing, the answer fails rather than reading no hold; a hold
  in the kept listing holds a build candidate
- S-161-35: added in #3116 (D-211): `items show N --fresh` runs N's repo's list read, reads N and
  its drill again, reads the hold live, and a hold opened since the listing was kept holds a build
  candidate under `--fresh` and not without it
- S-161-36: added in #3116 (D-211): the answer's `cache` names the repo's `listed_at`, the
  `read_at` of each row it names and `counted_at`, the oldest row of the open set the start
  predicate counted, and its text prints the same `cache` as its JSON
  - Amended in #3177 (D-216): the answer has no `cache` and names no `listed_at`, row `read_at` or `counted_at`,
    in JSON or text; a cache that opened read-only is said on stderr (S-162-16, S-162-18)

Live at the write, and `--fresh` for debugging alone (section 10, added in #3187, D-217):

- S-161-37: `shipmill claim N --build` on a warm cache reads N's repo's list, N and its drill
  live, and takes the claim only when `start.take` is yes with the action build; a hold the cache
  doesn't know (a `shipmill-hold` issue filed by hand, a blocker reopened, a `needs-decision`
  label added on GitHub since the listing was kept) makes it write no claim ref and exit 1,
  printing each `because` entry with its clause, item, `who` and `clears`, and with `--json` the
  take; the rows and the listing it read are written to the cache
- S-161-38: `claim --build` on a pull request exits 2 after the read of N and writes no claim
  ref; with `--release` or `--list` it exits 2 before any read or write; `claim N --build` by a
  holder that already holds N's claim is not held by that claim; `--json` with `--build` prints
  the take; `claim N` without `--build` makes no start read
- S-161-39: `shipmill progress N --body-file F --holds` appends the still-open list from a live
  read: each open or unread node at the end of a blocking edge out of N or a direct `part_of`
  member, with its `state`, `holder` in a code span and `needs`; a hold closed on GitHub that the
  cache still holds open is not listed, and one opened on GitHub that the cache lacks is; with
  none open the body is written as given; without `--holds` it reads nothing
- S-161-40: `items show N --fresh` reads N's repo's list, N, its drill and the open set the start
  predicate counts with `max_age` 0, reads the hold live, serves no kept answer of the triage
  rules' repo reads (one kept a minute ago is read again), and list-reads every other repo the
  drill reaches; `shipmill items show --help` calls `--fresh` a debugging read that reads
  everything live and names the default read as the one a workflow uses
- S-161-41: no file under `skills/` names `items show` with `--fresh` in one command, as a test
  that reads every file under `skills/` checks
- S-161-42: github-issue-triage's SKILL.md and `references/spec-gate.md` tell a session the gate
  didn't start to claim a build with `shipmill claim N --build` and dispatch it only when that
  claim was taken; `references/comments.md` and `references/triage-rubric.md` tell a check run
  that waits to write the status comment with `shipmill progress N --body-file F --holds` and to
  name no hold's state in its own words; `references/needs-decision.md` and product-intake's
  SKILL.md read a move's result with `shipmill items show N`; github-pr-triage's
  `references/landing.md` reads a stored verdict with `items show N --json`

## Out of scope

- Carrying `status --item`'s other keys into `items show` (`bucket`, `blocks` as waiter records,
  `closes`, `pulls`, `warnings`, `zone`, `accept`, `step_kind`, `url`, the closed item's closer and
  release tags), and `status --item G-n`'s explanation beyond `items show G-n`'s state, holder
  and linked items: no skill reads them (D-205)
- A cache path for `queue` or `status --summary`: the gate's walk gets fast once the gate reads
  from the cache and reuses verdicts (spec 159, a later spec, or v2), and a summary can be given
  from the last tick, each by its own spec (D-205)
- `shipmill items list` and `shipmill items summary` (spec 158 section 7): the maintainer dropped
  `items list` on 2026-12-17 (D-205)
- Product intake reading goals through `model.goal_state` (its `goal_rows` stays), and the
  goal item's reading of plan triggers, a finished plan's outcome and each plan's `PLAN_*` row
  (section 8 states where it differs)
- The other read commands (`status` without `--item` or `--summary`, `history`, `states`,
  `factory`, `gate --dry-run`): D-201 applies to each when it is next touched, not here
- The gate's tick as the cache's writer (spec 158 section 4)
- `pr_gate.py`, `triage_state.py` and `chains.py` reading through the read path (after
  shipmill/shipmill#2879)

## Decisions relied on

- D-191
- D-193
- D-194
- D-195
- D-196
- D-201
- D-205
- D-211
- D-217

## Issues

- shipmill/shipmill#3046: S-161-1, S-161-3, S-161-4, S-161-5, S-161-6, S-161-7, S-161-8, S-161-15, S-161-16, S-161-19, S-161-20, S-161-21, S-161-22, S-161-23, S-161-24
- shipmill/shipmill#3053: S-161-27, S-161-28, S-161-29, S-161-30, S-161-31
- shipmill/shipmill#3048: S-161-17, S-161-18, S-161-25, S-161-26
- shipmill/shipmill#3116: S-161-32, S-161-33, S-161-34, S-161-35, S-161-36
- shipmill/shipmill#3196: S-161-37, S-161-38, S-161-39
- shipmill/shipmill#3197: S-161-40
- shipmill/shipmill#3198: S-161-41, S-161-42

## Verification

- S-161-18: measured on 2026-12-17 on shipmill/shipmill (152 open issues, 7 open pull requests:
  fewer than the 14 the criterion names, as no more were open), on a fresh clone so the cache
  started empty, with every `gh` run counted by a logging `gh` first on `PATH`, for `items show
  2889` (the spec's umbrella issue, with three open sub-issues and 22 linked items). Warm: 3
  `gh` runs in 3.9 s and 4.1 s on two runs: the list read (2 GraphQL pages, one per 100 open
  items), the hold read (`issue list --label shipmill-hold`), and no read per open item; no
  `gate` process and no `pr_gate.py`. Empty cache: 28 `gh` runs in 31.6 s: the same list read
  and hold read, 23 GraphQL reads of #2889 and its drill, each item read once, the host's login
  (`api user`) and the rules' read of merged `decided` pull requests. `status --item 2889` is
  dropped by this build, so there is no run beside it; spec 158's Verification measured it at
  200 `gh` runs, and section 6 cites 103 s on this repo
- S-161-18, with `[agents] wip` and `questions` set (shipmill/shipmill#3095): the start predicate
  reads the whole open set, and on 2026-12-18 (152 open issues, 5 open pull requests, a fresh
  clone) `items show 2889` on an empty cache made 204 `gh` runs in 326 s, one GraphQL read per
  item. The item cache now reads a call's missing or stale refs of a repo in aliased queries of 25
  items each (`item_cache.BATCH`), so that read is about 7 item queries where it was about 175;
  `test_s161_18_sixty_missing_refs_make_three_item_queries_with_the_single_reads_facts` proves
  the count on a fake GraphQL runner. The after run against live GitHub is not yet measured
- S-161-18 and S-161-32, as amended in #3116 (D-211): measured on 2026-12-19 on shipmill/shipmill
  (159 open issues, 7 open pull requests), in a source worktree whose cache shares the clone's
  state folder, with every `gh` run counted by a logging `gh` first on `PATH`, for `items show
  2889`. `--fresh`: 7 `gh` runs in 10.1 s: the list read (2 GraphQL pages), 3 batched item queries
  for #2889 and its drill, the host's login (`api user`, no kept answer under `--fresh`) and the
  hold read. Default, right after: 0 `gh` runs in 0.48 s and 0.49 s on two runs, its `cache`
  naming the kept `listed_at` and the `read_at` of the 37 rows it names
- S-161-1: ran the 4 tests naming it in `tests/test_s161_items_show.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-2: dropped in #3046
- S-161-3: ran the 2 tests naming it in `tests/test_s161_items_show.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-4: ran the 306 tests naming it in `tests/test_s161_items_show.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-5: ran the 1 test naming it in `tests/test_s161_items_show.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-6: ran the 1 test naming it in `tests/test_s161_items_show.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-7: ran the 2 tests naming it in `tests/test_s161_items_show.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-8: ran the 1 test naming it in `tests/test_s161_items_show.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-9: dropped in #3046
- S-161-10: dropped in #3046
- S-161-11: dropped in #3046
- S-161-12: dropped in #3046
- S-161-13: dropped in #3046
- S-161-14: dropped in #3046
- S-161-15: ran the 1 test naming it in `tests/test_s161_present.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-16: ran the 1 test naming it in `tests/test_s162_output.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-17: ran the 10 tests naming it in `tests/test_s161_dropped.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-19: ran the 2 tests naming it in `tests/test_s161_items_show.py`,
  `tests/test_s162_output.py` on main plus #3198's pull request, 2026-12-20, all passed
- S-161-20: ran the 1 test naming it in `tests/test_s162_output.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-21: ran the 6 tests naming it in `tests/test_s161_items_show.py`,
  `tests/test_s161_present.py`, `tests/test_s162_output.py` on main plus #3198's pull request,
  2026-12-20, all passed
- S-161-22: ran the 2 tests naming it in `tests/test_s161_items_show.py`,
  `tests/test_s161_present.py` on main plus #3198's pull request, 2026-12-20, all passed
- S-161-23: ran the 2 tests naming it in `tests/test_s161_items_show.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-24: ran the 2 tests naming it in `tests/test_s161_items_show.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-25: ran the 5 tests naming it in `tests/test_s161_25_skills_switched.py` on main plus
  #3198's pull request, 2026-12-20, all passed
- S-161-26: ran the 1 test naming it in `tests/test_s161_dropped.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-27: ran the 13 tests naming it in `tests/test_s161_goals.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-28: ran the 10 tests naming it in `tests/test_s161_goal_show.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-29: ran the 7 tests naming it in `tests/test_s161_goals.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-30: ran the 2 tests naming it in `tests/test_s161_goal_show.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-31: ran the 1 test naming it in `tests/test_s162_output.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-32: ran the 4 tests naming it in `tests/test_s161_as_is.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-33: ran the 2 tests naming it in `tests/test_s161_as_is.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-34: ran the 10 tests naming it in `tests/test_s161_as_is.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-35: ran the 2 tests naming it in `tests/test_s161_as_is.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-36: ran the 1 test naming it in `tests/test_s161_as_is.py` on main plus #3198's pull
  request, 2026-12-20, all passed
- S-161-37: ran the 3 tests naming it in `tests/test_s161_live_at_write.py` on main plus #3198's
  pull request, 2026-12-20, all passed
- S-161-38: ran the 6 tests naming it in `tests/test_s161_live_at_write.py` on main plus #3198's
  pull request, 2026-12-20, all passed
- S-161-39: ran the 4 tests naming it in `tests/test_s161_live_at_write.py` on main plus #3198's
  pull request, 2026-12-20, all passed
- S-161-40: ran the 3 tests naming it in `tests/test_s161_fresh_live.py` on main plus #3198's pull
  request, 2026-12-20, all passed; `uv run shipmill items show --help` calls `--fresh` a debugging
  read that reads everything live and the item cache's read the one a workflow uses (D-217)
- S-161-41: ran the 2 tests naming it in `tests/test_s161_skills_live_at_write.py` on main plus
  #3198's pull request, 2026-12-20, all passed; a grep of `skills/` for
  `items show` followed by `--fresh` on one line finds nothing
- S-161-42: ran the 3 tests naming it in `tests/test_s161_skills_live_at_write.py` on main plus
  #3198's pull request, 2026-12-20, all passed
