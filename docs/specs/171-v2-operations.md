# S-171: v2 phase 4.2, the operations: every write to GitHub on the core, in slices that run in parallel

status: built
serves: G-23, G-15

## Problem

shipmill/shipmill#3482, part of #2646. Phase 4.1 (spec 169) moved the reads to v2. The writes still
run on the old tree: every operation is a flat module with a hub protocol of its own, its adapter is
one of 13 classes in `src/shipmill/cli.py`, and all of them write through one function there, `_gh`,
which also holds the rules `shipmill gh` checks by reading a write's text. `docs/v2-architecture.md`
section 4.2 names the phase and an order. It leaves open what the build needs first: the shape a
write has on the core (#3432), which commands move now, which moves can run at once, and which files
each one touches.

Phase 4.1 also taught what a spec of this size must settle. A slice whose allowed files missed one
module stopped until the maintainer answered. The spec did name most of those modules, but in a
short form, such as `state/triage.py`, and the merge gate reads only a full path in a code span
(S-122-7). Old modules left behind to import names back had to be cleaned up by later slices. And a
comparison of a whole report, old against new, cost up to half of an hour's GraphQL limit.

Read on `main` at `32e5871fd`: about 25,000 lines of old modules, a quarter of them the merge gate.

## Behaviour

Every command section 1 names moves to `src/shipmill/commands/`, keeps its words, flags and what it
writes on GitHub byte for byte, and its old code is deleted in the pull request that moves it. No
feature, command, flag or config key is added beyond what a merged spec already asks for, save
`pr open --repairs` (choice 8) and `--as-host` on `link` and `unlink` (section 5). What a
caller sees change is listed in section 5, and nothing else may.

Adds: `src/shipmill/forge/writer.py`, `src/shipmill/store/follow.py`, `src/shipmill/ops/effect.py`, `src/shipmill/commands/gh.py`, `src/shipmill/commands/script_pr__gate.py`, `commands/script_pr__gate.py`, `src/shipmill/views/gh.py`, `tests/replay.py`, `tests/fixtures/replay/`, `ops.Effect`, `ops.Partial`, `View.passed`, D-227, D-228, D-229, D-230, D-231

### 1. What moves, and what waits

| Command | Old code, deleted by the slice that moves it |
|---|---|
| `decision answer`, `decision note`, `decision veto`, `goal-plan answer`, `project add`, `project focus`, `project unfocus`, `project hold`, `project resume`, `project continue`, `project stop`, `opportunity accept`, `opportunity decline` | `src/shipmill/answer.py`, `src/shipmill/decision_note.py`, `src/shipmill/decision_veto.py`, `src/shipmill/moves.py` |
| `decision ask`, `decision decide`, `triage verdict` | `src/shipmill/asking.py`, `src/shipmill/decision_label.py` |
| `decide classify`, `decide record` | `src/shipmill/classify.py`, `src/shipmill/area_record.py`, `src/shipmill/earned.py`, `src/shipmill/decide.py` |
| `link`, `unlink`, `wait`, `project check`, `script chains` with its six subcommands | `src/shipmill/link.py`, `src/shipmill/wait.py`, `src/shipmill/scripts/chains.py` |
| `claim`, with `--list`, `--release` and `--build` | `src/shipmill/claims.py` |
| `progress`, and `shipmill gh`'s comment with `--status` | `src/shipmill/progress.py` |
| `readings record`, `readings show`, `marker render` | `src/shipmill/readings.py`, `src/shipmill/marker_render.py` |
| `review record` | `src/shipmill/review_record.py`, `src/shipmill/review_marks.py` |
| `pr open`, `spec open`, `spec adopt`, `revert open` | `src/shipmill/pr_open.py`, `src/shipmill/pr_plan.py`, `src/shipmill/spec_open.py`, `src/shipmill/spec_adopt.py`, `src/shipmill/revert.py` |
| `pool review`, `pool propose cluster`, `pool take` | `src/shipmill/pool.py`, `src/shipmill/pool_marks.py` |
| `script pr-gate`, `script base-red`, `script landed` | `src/shipmill/scripts/pr_gate.py`, `src/shipmill/scripts/base_red.py`, `src/shipmill/scripts/landed.py`, `src/shipmill/land_window.py` |
| `gh`, last | `src/shipmill/app_gh.py`, `src/shipmill/credit.py`, `src/shipmill/merge_gate.py`, `src/shipmill/handoff_close.py`, and `_gh` with its 13 hubs in `src/shipmill/cli.py` |

This departs from the page's list in three places. The page puts `pool` in 4.5, but it writes issues,
links and closes, and its hub is one of the 13, so it moves here (choice 3). The page doesn't name
`review record`, `readings`, `marker` and the four script commands; spec 169 section 1 left most of
them to this phase, and `review record` writes a review through the same `_gh`. The merge gets no
command of its own: it is reached as today, by `shipmill gh pr merge`.

Left for a later phase:

| What | Phase | Why |
|---|---|---|
| `gate`, `worktrees`, `script precheck`, S-155-12, and what a tick decides and starts | 4.3 | the tick's own work. A write the tick makes through an operation of this phase, such as a claim or a progress comment, calls the moved operation from here on |
| `src/shipmill/start.py`, `src/shipmill/walk.py`, `src/shipmill/gate.py` | 4.3 | `claim --build` and the stored verdict read `start.py` through an `ALLOWED` entry until then |
| `propose`, `prepare`, `land`, `close-proposal`, `cleanup`, `sync`, `notes`, `plan`, `ruleset`, `operate`, `upgrade`, `milestones`, `close-milestone`, `settle-minutes`, `downstream`, `script changelog-guard`, `script release-ready`, `src/shipmill/veto.py` | 4.4 | the release workflows run them, and they write through `src/shipmill/github.py`, not through `_gh` |
| `doctor`, `state setup`, `init`, the App's commands, `launchd`, `plugin-clean`, `merge-checks`, `review show`, `review check`, `product check`, the edits of the product and review files, `script specs`, `script decisions`, `script test-proof`, `script suite-lock`, `script failed-tests` | 4.5 | setup, and checks of a repo's own files |
| `deprecations`, `script gh-call` | 4.6 | D-220 (2), and the scripts' own loader |

### 2. The frame: what a write has on the core

Slice 1 builds it and proves it on one operation, `decision answer`. That operation makes two writes,
a comment and then a label, so it shows every part: a dry run, a refusal before any write, a failure
between the two writes, the retry after it, and both writes followed in the item cache. This answers
#3432: it is the first slice, not work before the spec (choice 1).

- **Hubs.** `src/shipmill/domain/items/hub.py` declares small protocols, one per thing GitHub can do,
  each over the base `Hub`: read a thread, post or edit a comment, add or remove a label, create or
  close an issue. An operation names the ones it needs and no family declares a hub of its own
  (O-4). The slice that first needs another, such as opening a pull request, a relation or a ref,
  adds it in a module of its own beside `hub.py`, so no two slices edit one file
- **One writer.** `src/shipmill/forge/writer.py` is the only way an operation reaches GitHub to write.
  It chooses the identity: the App, the host, `--as-host`, the refusal when the owner chose none, or,
  with `[agents] author = "decider"`, the token of the person who decided, with one line on stderr and
  the App where there is none (spec 051). The operation says who decided; the writer finds the token. It
  names the budget's bucket, puts the agent marker on a body, checks its size and leaks (`forge.vet`),
  and calls `forge.call`, which runs a write by its kind (D-188). The code is lifted from `_gh`, which
  then calls it too, so the identity rule has one copy from the first slice on. It says of each write
  whether it landed, didn't, or can't be known, which the call ledger already records, and it decides
  what is a read by one rule, `forge.gh_kind`'s, where two disagree today. The writer holds no rule
  about what a text says
- **Operations.** A module of `src/shipmill/ops/` per family. An operation takes typed arguments and
  its hubs, checks every rule before the first write, raises all that fail in one `ops.Refused`, and
  returns an `ops.Effect`: its result, with the fields it prints declared (O-3), and its `Done`, what it
  touched and wrote. The command prints the first and hands the second to the store
- **The cache follows.** `src/shipmill/store/follow.py` applies a `Done` to the item cache (S-158-7,
  S-158-34) and drops the row of an item no change covers. A cache it can't write is one line on
  stderr and never changes the operation's result, as today (#2934)
- **A failure after a write** is an `ops.Partial`: the refusal `FAILED`, the URLs already written, and
  the `Done` of those writes, which the cache follows too. It prints as the refusal object with one key
  more, `written`. A failure while the answer is printed, a closed stdout included, doesn't read as a
  command that wrote nothing: it is an `ops.Partial` as well. A leak keeps its own code, `LEAK`
- **The same command run again** finishes the job. It finds what the first run wrote, by the marker
  that names the item, the question and the answer, posts nothing twice, and makes the step that
  failed. Where nothing is left to do it says so and exits 0
- **A dry run** makes every read and check, writes nothing, touches no cache row, and prints what it
  would write
- **The checkout** is found before anything is read: the top of the folder `--repo` names, or a refusal
  where git finds none. Today a subfolder, or a folder that doesn't exist, reads as a repo that
  configures nothing, and a write from it would go by the defaults
- **The settings** are those of `origin/HEAD`, by one reader for every operation, as `status` reads them.
  Today `decision answer`, `decision note` and `decision veto` read the maintainers from the working tree,
  so a branch that names one more maintainer is believed before it is merged. Where `origin/HEAD` names
  no commit the operation refuses, with the two git commands that set it (choice 10). The merge gate
  goes on reading the merge base. The writer reads the identity keys of `[agents]` from the working
  tree, as `_gh` does, and the plain text writes of section 3 read no other setting, so a clone with no
  `origin/HEAD` can still comment and send a fix
- **One frame per shape of command, never a copy.** The checkout, the repo, the maintainers and the
  shared arguments (`number`, `--by`, `--relayed-by`, `--dry-run`, a flag that holds one line) are read
  in one place. A comment written or shown has one result type and one view, in `views.base.BASE`. So
  a command that posts one comment, such as `decision note`, is its own flags, rules and text: about 75
  lines, with no view module. Another write's arguments, checkout, result and view take about 40 lines
  beside its rules
- **One adapter in `forge`** answers the item hubs above, in place of the 12 classes of
  `src/shipmill/cli.py` that do it now, `_AnswerHub` to `_SpecHub`. A slice
  that adds a hub in a module of its own adds its adapter the same way
- **An operation reads through typed facts alone.** It imports `domain` directly, never
  `shipmill.state` or `src/shipmill/item_rules.py`, and calls the form of a rule that takes facts, never
  the one that takes GitHub's raw answer
- **A refusal's code carries its rule**, declared once in `src/shipmill/ops/refusal.py`, where each code
  stands in two lists today
- **A docstring says what a caller must know.** History and issue numbers go to the pull request
- **The shared rules are tested once**, in one table with a row per command: one comment posted and named
  in the answer, nothing written on a dry run, a `--by` who is no maintainer refused, and each one-line
  flag refused when empty or on several lines. A command's own test file holds its text and its own
  refusals. The criterion ids stand on the rows
- **`--text` with a value.** `decision note`, `decision veto`, `decision decide` and `progress` take the
  text to post as `--text VALUE`, and every v2 command takes a bare `--text` for its output. Those four
  keep their flag and take no output `--text`: they print text on a terminal and JSON elsewhere, or
  with `--json`
- **A command word with a hyphen** has two underscores in its file name, since a module name can't hold
  a hyphen: `src/shipmill/commands/script_pr__gate.py` is `script pr-gate`. `commands.MOVED` reads it so

Two pieces stand beside the frame, since every write leans on them and neither needs it:

- **The cache keeps a write (slice 1a).** The mark that a row is out of date is dropped by the start
  time of a list's read, so a slower read begun before the write can put the old row back, and an
  older list can replace a newer one. The mark stays until every read begun before the write has
  ended, and a locked or damaged cache is a shipmill error, not a raw one of `sqlite3`
- **One rule for an answer and a veto (slice 4a).** The merge gate asks
  `domain/measures/thread_answers.py` whether a question is answered; the triage read, `items show` and
  `decision answer` ask `domain/items/item_rules.py`. The two disagree:

  | After the question | The merge gate | The triage read | `decision answer` | The one rule |
  |---|---|---|---|---|
  | A person's reading that names another question | open | answered | nothing open | open |
  | A relay that names another question | open | asks again | nothing open | open (D-231) |
  | A relay in the name of someone who is no maintainer | open | asks again | nothing open | open (D-228) |
  | A relay whose marker says `refused=` | open | asks again | nothing open | open (D-228) |
  | A repeat of a question already answered | answered | open | open | answered while D-182's conditions hold, else open |

  So a pull request can wait for an answer that `decision answer` says nobody asked for. One function
  in `domain/items/` gives the newest answer to a question and whether it counts, and every reader calls
  it. A relay in the name of someone who is no maintainer, or an answer naming another question, is
  skipped and leaves an earlier answer standing. A maintainer's refused relay is the newest answer and
  doesn't count, so the question is open, as the merge gate reads it today. D-182's conditions for a repeat are part of it: the same zone, the same asks or head,
  no other question between, and the recommended option taken by a counted relay. Whether the answer
  covers the judged head stays the gate's own check on top. The rule on when the `needs-decision` label
  may come off keeps its own reading, where a refused relay is enough (#1331).

  4a adds the function and moves the readers in `domain`, which the triage read, `items show` and `state
  upstream` use. 6 switches the merge gate to it and 14 `decision answer`, each in the file it has open
  anyway. Until 14 lands, `decision answer` reads as it does today, slice 1's move included. `area_history.py` keeps its own rule: it shows what a thread said, and decides nothing. The
  same goes for a veto: where the App is set, a text the App didn't write is its author's, whatever
  marker it quotes (S-160-6), so a maintainer's veto that quotes an agent's line counts (choice 9)

The import test needs no new rule: `ops` imports `domain` and `policy`, `forge.writer` imports
`domain` and `policy`, and a command joins them. No module of v2 parses the arguments of `gh` but
`src/shipmill/commands/gh.py` and `forge`'s own.

### 3. The merge gate, the merge, and `shipmill gh`

**`script pr-gate`** is 5,751 lines and one judgment. It moves in five slices along its own regions.
The base types and the config at the merge base come first; plans and allowed files, answers, and
checks with `script base-red` come next, at the same time; reviews, the judgment and the command close
it. Each region's rules go to `domain` or to the command's helper package, its reads to `forge` and
`store`. Until the last slice `src/shipmill/scripts/pr_gate.py` imports what has moved and stays the
one judge. Its six readers of the config with a regex or `tomllib` become one, `policy` parsing the
text at a ref (R-10, R-12). The kept verdict's key (spec 159) keeps its inputs, so a stored verdict
stays valid across the move.

**One reader of closing keywords.** The gate's commit reader becomes `domain.items.closing`'s
`commit_closes`, and its title reader `title_closes`. `credit.py` reads a text those three readings
don't cover: a pull request's body before it is sent, which GitHub has linked to nothing yet, to find
whose decision it carries. It takes a fourth reading in the same module: a keyword at the start of a
line, after a list bullet or none, outside a fence and code, with all three reference forms, and never
`#0`. That is what it reads today, so no credit changes. D-227 adds the reading to D-224 (7)'s three.

**The merge** is an operation. `shipmill gh pr merge` gives it the pull request, the method and the
head, it asks `script pr-gate`'s `read` for the verdict in its own process, refuses anything but READY,
names who decided (spec 049, 051), and merges only the head it judged. The person-only merge (a
`never` zone), the queued label and the method check (S-072-6) move with it unchanged.

**`shipmill gh` routes, and holds no rule of its own**, in the phase's last slice. It has four routes:

| What it is given | What happens |
|---|---|
| A write an operation owns: a question, a decided comment, a verdict, a relay, a wait, a reading, a pull request | refused before any read, with that operation's code and command, as today |
| A merge by the API (`gh api -X PUT .../pulls/<n>/merge`), where the App is set | refused before any token, naming `shipmill gh pr merge`, as today (S-049-10, S-119-9) |
| `pr merge`, a comment with `--status`, and the plain text writes (create, comment, edit, label, close and reopen of an issue or a pull request), typed as `issue`, `pr` or the `api` call that does the same | parsed into typed arguments and run by the operation, which holds the rules `_gh` checks today: the marker an edit keeps, the `needs-decision` label's moves, a close with a person's sub-issue open |
| Any other write, `pr review` among them | its text, if it has one, is read by one function of `domain.marks`: a pair an operation owns is refused by that operation's name, and a malformed pair with `MARKER_MALFORMED`. Then the writer sends it |
| A read | run as today, `gh`'s own output and exit code passed through unchanged |

A write is told by what it writes, not by how it is spelled, so no spelling loses a check. A flag of
`gh` that no typed argument holds, such as `--milestone`, `--reviewer` or `--reason`, is passed on.

What stands around the routes has an owner too:

- **`--product`, and a component's own limits** (D-84, S-038-3, S-065-7, a merge refused) stay with the
  route, in slice 25. It picks the repo and says which writes may go there, and the writer sends them
- **`--decided-in`** is an argument of the create, in slice 23, which asks 3's credit reader who decided

Opening a pull request by hand is refused with `PULL_REQUEST_BY_OPERATION`. Spec 156 decided that on
2026-12-13 (S-156-8 to S-156-11, #2869) and it was never built. The three skill steps that still
open one by hand (#3020) change first, with `pr open`.

**Origin lines stay as they are.** C-7 asks for `Shipmill-Session:` and `Shipmill-Origin:` in a pull
request's body to become a marker. That changes what shipmill writes on GitHub, which the page's
section 6 keeps out of the move, and every open pull request carries the lines. It becomes an issue
for after 4.6.

### 4. Comparing a write, old against new

No comparison writes to a live repository. `tests/replay.py` puts a stand-in for `gh` on `PATH` that
answers from a recording and keeps what it was given. The same command runs twice against it in a
scratch checkout: once as the last release (`uvx shipmill==<version>`), once from the branch. The test
compares, in order, each write's method, endpoint or operation, and body, then the exit code. The
answer is compared field by field, with section 5's changes named.

- A read the recording lacks stops the run, naming the read; it never reaches GitHub
- After a write, the stand-in answers later reads as if the write had landed, so the retry and the
  failure between two writes are run the same way
- A recording is made once, from public items of this repo, by reads alone, one session at a time,
  and its cost is read with `shipmill budget spend` and stated in the pull request. It is kept in
  `tests/fixtures/replay/`, with no token and no text of a private repository in it
- The old version runs only when a developer asks for it. What it wrote is kept beside the recording,
  so CI compares the branch with that file, needs no network, and no old wheel
- The stand-in serves the host's identity. The App's identity, its token and its refusals are tested
  on the writer itself, with fakes

### 5. What a caller sees change

| What | Today | After its move |
|---|---|---|
| An operation's JSON, called by its own command | `{"ok", "operation", "item", "result": {...}}` | one flat object: `ok`, `command`, `item`, and the result's own fields under the names they have |
| Its refusal | a line on stderr without `--json`; with it `code`, `rule`, `message`, `fix`, `next` | the refusal object of every v2 command on stdout. `next` is kept: `Reported` gains it for every command, `you` where none is named |
| JSON or text | text unless `--json` | JSON unless stdout is a terminal or `--text` is given |
| A write that failed after another one landed | exit with `gh`'s own code | exit 2 with `FAILED` and `written` |
| `link` and `unlink --json` | `{"ok", "link"}`, or `{"ok", "code", "message"}` | the same two shapes as every operation |
| `link` and `unlink` where the config sets no identity | written with plain `gh` | refused, naming `--as-host`, which writes as the host's login |
| `script pr-gate` | lines; `--json` gives `operation`, `exit` and `prs` | JSON off a terminal: `ok`, `command`, `exit` and `prs`, each pull request as before, its `lines` too. The exit codes stay: 0, 1, and 3 to 10 for a verdict, 2 for a refusal |
| An unexpected error | a traceback, or `gh`'s code | `INTERNAL`, exit 1 |
| An unknown key in `.github/shipmill.toml` | ignored | an operation that reads a setting refuses, naming the key. The writer reads `[agents]` and `[product]` alone, reads past a key of `[agents]` that shipmill removed and names it, and refuses one no release knew (D-246). A fault in any other table doesn't stop the writer, so `shipmill gh` and `pr open` still work in that repo, and the fix can be sent (choice 4, S-175-27). The merge gate's read of the default branch is left out: it refuses only a malformed field it uses and a typo that would lose a protection unseen, a mistyped name of the table `[decisions]` or `[land.window]` or an unknown key of `[land.window]` (D-234), since refusing any other unknown key would hold every pull request, the one that removes the key included. The commands the gate runs (`decide classify`, `window`, `roles`) and `shipmill gh pr merge` read the default branch the same way and list the key |
| Anything else typed as `shipmill gh ...` | `gh`'s stdout, a refusal on stderr, and `gh`'s exit code or 2 | the same, though an operation runs behind it: a create still prints the new item's URL, never a JSON object |
| `claim --list --json`, `readings show --json`, `script chains show --json` | a bare array; `{"item", "texts"}`; `{"rows"}` | one object with `ok` and `command`: the claims under `claims`, the others under the names they have |
| `marker render` | the pair alone, to paste into a body | the same on a terminal and off one: its view is bare |
| `shipmill gh pr create` | sent, when its plan holds | refused, naming `shipmill pr open` |
| The maintainers and the other settings an operation reads | the working tree's | `origin/HEAD`'s, as `status` reads them (choice 10) |
| A `Files:` path that names a folder without its slash | allows nothing under it (#3335) | `triage verdict` refuses it, naming the folder with its slash |

The other exit codes stay: `claim` 1 when another holder's claim is live, `script landed` 1 when a
commit didn't land, and `gh`'s own for whatever `shipmill gh` passes through. Each is declared in its view.

Every line of `skills/` and `docs/`, and every program that reads one of these, changes in the same
pull request, and `skills/command-forms.toml` with it. The command forms in the skills keep their
words, so a session on an older plugin is not touched: it runs the version its plugin pins.

### 6. The slices

Each row is one pull request and one build issue. "Moved" counts lines lifted, "new" lines written,
tests left out; both are rough. Moved lines keep their logic, so the merge gate and the chains reader
(4 to 9) will not shrink. The relays and the other small writes (12, 14 and 17) are rewritten on the
frame, and there the pull request states how many lines went.

| # | Slice | Deletes, or moves out of | Criteria | Moved | New | After |
|---|---|---|---|---|---|---|
| 1 | The frame and `decision answer` | `answer.py` in part, the identity part of `_gh`, `_AnswerHub` in part | S-171-1 to S-171-8, S-171-48 | 950 | 1,500 | this spec |
| 1a | The item cache after a write | `src/shipmill/store/cache.py` | S-171-45 | 0 | 200 | this spec |
| 2 | `decide classify`, `decide record` | `classify.py`, `area_record.py`, `earned.py`, `decide.py` | S-171-9, S-171-10 | 1,750 | 400 | this spec |
| 3 | Credit and origin | `credit.py`, the origin part of `app_gh.py` | S-171-11 | 1,000 | 200 | this spec |
| 4 | The merge gate's base | `pr_gate.py`: types, checkout and config reads; `land_window.py` | S-171-12, S-171-13 | 1,300 | 400 | this spec |
| 4a | One rule for an answer and a veto | `src/shipmill/domain/measures/thread_answers.py`, `src/shipmill/domain/items/item_rules.py` in part | S-171-46, S-171-47 | 450 | 250 | this spec |
| 5 | The merge gate's plans and allowed files | `pr_gate.py`: plan, issues, allowance, specs, closing | S-171-14 | 750 | 250 | 4 |
| 6 | The merge gate's answers | `pr_gate.py`: questions, answers, same change | S-171-15 | 850 | 200 | 4, 4a |
| 7 | The merge gate's checks, and `script base-red` | `pr_gate.py`: checks, bases, forks; `base_red.py` | S-171-16, S-171-17 | 1,350 | 350 | 4 |
| 8 | `script pr-gate` | the rest of `pr_gate.py`, `review_marks.py` | S-171-18, S-171-19, S-171-20 | 1,450 | 650 | 2, 5, 6, 7 |
| 9 | `script chains`' four reads | `chains.py`: `show`, `impact`, `stalled`, `path` | S-171-21 | 1,500 | 450 | this spec |
| 10 | `script landed`, `marker render` | `landed.py`, `marker_render.py` | S-171-22 | 180 | 250 | this spec |
| 11 | `readings record`, `readings show` | `readings.py`, `_ReadingsHub` | S-171-23 | 400 | 300 | 1 |
| 12 | `progress` and `--status` | `progress.py`, `_ProgressHub`, the status part of `app_gh.py` | S-171-24 | 450 | 300 | 1 |
| 13 | `claim` | `claims.py` | S-171-25 | 650 | 350 | 1 |
| 14 | The other relays | the rest of `answer.py`, `decision_note.py`, `decision_veto.py`, `moves.py`, `_AnswerHub`, `_MoveHub` | S-171-26 | 1,100 | 400 | 1, 4a |
| 15 | `link`, `unlink`, `wait`, `project check` | `link.py`, `wait.py`, the rest of `chains.py`, `_WaitHub`, `_CheckHub` | S-171-27, S-171-28 | 1,500 | 550 | 1, 9, 14 |
| 16 | `decision ask`, `decision decide`, `triage verdict` | `asking.py`, `decision_label.py` in part, `_AskingHub` | S-171-29, S-171-30 | 1,250 | 450 | 1, 2, 5, 6 |
| 17 | `review record` | `review_record.py`, `_ReviewHub` | S-171-31 | 350 | 250 | 1, 2 |
| 18 | `pr open` | `pr_open.py`, `pr_plan.py`, `_PrOpenHub` | S-171-32, S-171-33 | 650 | 300 | 1, 3, 5, 6 |
| 19 | `spec open`, `spec adopt` | `spec_open.py`, `spec_adopt.py`, `_SpecHub` | S-171-34 | 850 | 350 | 15, 18 |
| 20 | `revert open` | `revert.py`, `_RevertHub` | S-171-35 | 650 | 250 | 2, 7, 18 |
| 21 | What a pool review finds | `pool.py`: its findings, `pool_marks.py` | S-171-36 | 1,500 | 200 | 2, #3444 |
| 22 | `pool review`, `pool propose cluster`, `pool take` | the rest of `pool.py`, `_PoolHub` | S-171-37 | 900 | 450 | 15, 16, 21 |
| 23 | The plain text writes | `app_gh.py`: create, comment, edit, label, close; `handoff_close.py`, the rest of `decision_label.py` | S-171-38, S-171-39 | 1,200 | 500 | 1, 3, 12, 16 |
| 24 | The merge | `merge_gate.py`, the merge part of `app_gh.py` and of `_gh` | S-171-40 | 1,000 | 350 | 1, 3, 8 |
| 25 | `shipmill gh` | the rest of `app_gh.py`, `_gh`, `_through_gh` | S-171-41 to S-171-44, S-171-49 | 1,500 | 600 | every other slice |

- **At once from the start:** 1, 1a, 2, 3, 4, 4a, 9 and 10: eight sessions
- **After 4:** 5 and 7 at once, and 6 once 4a has landed too
- **After 1:** 11, 12 and 13 at once, 14 with 4a, and 17 with 2
- **21** starts when #3444 and 2 have landed; #3444 adds 341 lines to `src/shipmill/pool.py`
- So once 1, 2, 4, 4a and #3444 are in, nine slices can run at once
- **The longest chain** is five pull requests, such as 4, 5, 18, 19, 25 or 1, 14, 15, 22, 25
- **Sequential, and why:** 4 to 8 share one file and one judgment. 15 follows 14 because `project check`
  leaves `src/shipmill/moves.py` in 15 and the rest in 14. 16 and 18 read plans and answers by the
  readers 5 and 6 move. 25 deletes what every other slice still stands on

#### What a slice may edit

The merge gate lets a build change each file this section names by its full path (S-122-7), so no
slice stops on a module of the list. The list holds every old module a slice deletes and every module
that imports one, read by a script from the imports on `main`:

- **Deleted in this phase:** `src/shipmill/answer.py`, `src/shipmill/app_gh.py`,
  `src/shipmill/area_record.py`, `src/shipmill/asking.py`, `src/shipmill/claims.py`,
  `src/shipmill/classify.py`, `src/shipmill/credit.py`, `src/shipmill/decide.py`,
  `src/shipmill/decision_label.py`, `src/shipmill/decision_note.py`, `src/shipmill/decision_veto.py`,
  `src/shipmill/earned.py`, `src/shipmill/handoff_close.py`, `src/shipmill/land_window.py`,
  `src/shipmill/link.py`, `src/shipmill/marker_render.py`, `src/shipmill/merge_gate.py`,
  `src/shipmill/moves.py`, `src/shipmill/pool.py`, `src/shipmill/pool_marks.py`,
  `src/shipmill/pr_open.py`, `src/shipmill/pr_plan.py`, `src/shipmill/progress.py`,
  `src/shipmill/readings.py`, `src/shipmill/revert.py`, `src/shipmill/review_marks.py`,
  `src/shipmill/review_record.py`, `src/shipmill/spec_adopt.py`, `src/shipmill/spec_open.py`,
  `src/shipmill/wait.py`, `src/shipmill/scripts/base_red.py`, `src/shipmill/scripts/chains.py`,
  `src/shipmill/scripts/landed.py`, `src/shipmill/scripts/pr_gate.py`
- **Shared, for a narrow edit:** `src/shipmill/cli.py`, `src/shipmill/script_commands.py`,
  `src/shipmill/gate.py`, `src/shipmill/walk.py`, `src/shipmill/doctor.py`, `src/shipmill/github.py`,
  `src/shipmill/veto.py`, `src/shipmill/sandbox_grant.py`, `src/shipmill/agent_as_person.py`,
  `src/shipmill/label_waits.py`, `src/shipmill/item_cache.py`, `src/shipmill/item_rules.py`,
  `src/shipmill/question_family.py`, `src/shipmill/verdicts.py`, `src/shipmill/marker_text.py`,
  `src/shipmill/thread_marks.py`, `src/shipmill/operations.py`, `src/shipmill/config.py`,
  `src/shipmill/start.py`, `src/shipmill/state/triage.py`, `src/shipmill/state/setup.py`,
  `src/shipmill/scripts/decisions.py`, `src/shipmill/scripts/specs.py`,
  `src/shipmill/scripts/retro.py`, `src/shipmill/plugin_pin.py`, `src/shipmill/gh_call.py`,
  `src/shipmill/item_records.py`, `pyproject.toml`
- **Folders every build issue lists in its `Files:` line, each with its slash:** `tests/`, `docs/`,
  `skills/`, `changelog.d/`, and v2's own packages, `src/shipmill/domain/`, `src/shipmill/ops/`,
  `src/shipmill/policy/`, `src/shipmill/forge/`, `src/shipmill/store/`, `src/shipmill/present/`,
  `src/shipmill/commands/` and `src/shipmill/views/`

What keeps two slices apart is the rule for a shared file, which the independent review checks:

- In a module another slice owns, a slice changes import lines alone
- In `src/shipmill/cli.py` it deletes its own parser block, dispatch block and hub. In
  `src/shipmill/gate.py` and `src/shipmill/walk.py` it changes import lines and the one function that
  calls what it moved: `claim_each` and its kin for 13, `progress.run` for 12, the child run of the
  merge gate for 8
- In `_gh`'s body: 1 takes the choice of identity and its token, the decider's included. 3 changes only
  the calls to the credit reader and the origin lines. 23 takes the checks of a text, an edit, a label
  and a close, 24 the merge's branch, and 25 what is left, `--product` and the component included
- In `src/shipmill/scripts/pr_gate.py`, 5, 6 and 7 each delete their own region
- In `tests/test_v2_imports.py` and `tests/test_v2_names.py` it adds and drops its own entries. A new
  `domain` class takes a name its area doesn't have yet, which `tests/test_v2_names.py` checks
- **No old module is left to import names back.** The slice that empties a module deletes it and changes
  each importer. A module of the first list that a later slice still needs keeps only that slice's part

The importers are read again when a build issue is filed, since `main` moves. An importer the list
lacks is added to that issue's `Files:` line before the maintainer's approval covers it, not found by
the gate afterwards.

### 7. What each move owes

- **The case list**, `docs/v2-cases/<command>.md`, written before the move: each old test as a case
  with the v2 test that holds it, or the reason it is struck, and **the lost fixes**: each `fix:` or
  `Fixes #N` commit in `git log` over the slice's modules. The longest logs are
  `scripts/pr_gate.py` (114 commits, 72 of them fixes), `app_gh.py` (67), `scripts/chains.py` with
  `link.py` and `wait.py` (55) and `answer.py` with the other relays (38). Each of slices 4 to 8 lists
  the commits of its own region
- **The replay** of section 4 for each operation: the plain case, one refusal, the dry run, and, where
  it makes two writes or more, a failure between them and the retry
- **The spec lines it amends**, named at the top of the pull request's body. Known now: S-143-1 to
  S-143-3, S-166-13 and S-169-6 (1), S-147-9 (15), S-148-9 (4 and 8), S-150-5 (16), S-154-6 and
  S-154-7 (8)
- **The lines** the pull request deleted and added, in its body, source and tests apart
- **The skills and docs** that read the command, and `skills/command-forms.toml`
- **A changelog entry under Changed** naming the new JSON shape
- **Two faults without an issue:** 15 has `wait` name the link it made when its comment then fails,
  which it loses today, and 4 has the merge gate read a refusal of `shipmill` from stdout, where v2
  prints it, before stderr
- **The open bugs of the command**, each fixed by its move with `Fixes #N` and a case, since the code
  is open at that moment anyway:

| Slice | Issues |
|---|---|
| 1 | #3432, #3226's part in `decision answer` and `decision note` |
| 3 | #2631 |
| 4 | #3260 |
| 5 | #3335, #3203, #2829 (the reader's half), #2902, #3317, #3318, #2983 |
| 6 | #3152, #2967, #3143 |
| 9 | #2858 |
| 11 | #3015 |
| 13 | #2860, #3217 |
| 14 | #3242's code half: the rule each relay code names; the rest of #3226, the repeats of `goal-plan answer`: its relay is always written, since a note moves no plan, and a later note with the same choice is the one skipped |
| 15 | #3238, #2862, #3117, #2580, #3354 |
| 16 | #2815, #3225, #3309, #3335 (the writer's half); #2968, unless its open pull request #2971 lands first |
| 18 | #3021, #3020, #3124 |
| 22 | #2776 |
| 23 | #3310, #3229, #3316 |
| 25 | #3214, #2869, #2800 |

#3228 left slice 13 for the spec of 4.3: refusing a write because the item changed since its claim is a
new rule.

A bug whose fix would need a new rule is not decided in a move. Its issue gets a new body naming the
new module and waits for its own answer: #2813, #2981, #2987 and #3247. #3227 left slice 6 for the spec of
4.3: whether a maintainer's review answers a question is a new rule, and the merge gate, `state triage`
and the watch must take it together.

The `text-wait` label (D-149) goes on being written by `link` and `unlink` until 4.3, since the old
walk, `doctor` and the tick's listing still read it.

What spec 166 left to 4.2 goes to: O-1 and O-3 to 1, O-4 to each slice for its hub, O-7 and O-8 to
15, C-6 to 23, P-5 to 12, R-10 and R-12 to 4, R-13 to 2, R-14 to 2, where the raw read stays by
design. The `ALLOWED` entries marked for 4.2 go with 2 (`policy.decide`, `commands.decide_levels`), 4
(`ops.item_answer`, `commands.window`), 7 and 9 (`commands.state_watch`, but for its pre-check and
`script specs`) and 8 (`commands.items_show`, `commands.script_fleet_queue`).

### 8. The choices this spec makes

Each is the maintainer's to confirm with the spec's approval; the recommendation is what the spec
states above.

1. **The frame is the first slice, on `decision answer`.** Recommended: yes. Built before the spec it
   would hold up seven slices that need nothing from it
2. **The size.** Recommended: 27 pull requests, about 25,000 lines lifted and 11,000 new. The page's
   revised estimate is 20 to 28 pull requests and 24,000 to 32,000 lines; the merge gate and the
   chains reader are most of what is over
3. **`pool` moves now, not in 4.5.** Recommended: yes. Left behind, it would keep `_gh` and a hub alive,
   and `shipmill gh` could not become routing only
4. **An unknown config key stops an operation, but not `shipmill gh` or `pr open`.** Recommended: yes.
   If it stopped those two, an agent could not send the pull request that fixes the config
5. **The four decisions on how to read an answer's prose give way to four on its marker.** Recommended: yes.
   D-228 supersedes D-93, D-229 supersedes D-85, D-230 supersedes D-103, D-231 supersedes D-180.
   Since spec 160 an answer is a marker's `option=`, and a person's reply is read once by an agent (D-197,
   D-198), so nothing reads that prose. What still holds is kept: a relayed veto counts as the
   maintainer's own, a relay names its question, and a relay that doesn't count is asked again and never
   taken as an answer. The page asked to check the retirement of two of them again in this phase; this
   confirms it
6. **Origin lines don't become a marker in this phase.** Recommended: yes, for the reason in section 3
7. **Open bugs of a command are fixed as it moves.** Recommended: yes, as in 4.1. It adds cases, not
   slices
8. **`pr open` gains `--repairs <URL>`**, the one new flag of the phase (#3021). Recommended: yes. A pull
   request that repairs a red default branch must open with the pair naming the failed run, `pr open`
   refuses that pair in a body, and once opening by hand is refused there is no other way to send it
9. **One rule says whether a question is answered and a veto counts.** Recommended: the last column of
   section 2's table, and a maintainer's veto counts even when it quotes an agent's line. Both follow
   decisions already made (D-89, D-182, S-160-6); where they leave a doubt, a missed veto is the worse
   mistake. An item that reads answered today may ask again once
10. **An operation reads its settings from `origin/HEAD`, not from the working tree.** Recommended: yes. A
    branch can't then name its own maintainer. A changed setting counts once it is merged and fetched

## Acceptance criteria

- S-171-1: `decision answer` runs from `commands/` through `ops.Effect`, and its JSON is one flat object
  with `ok`, `command`, `item` and the fields section 5 names
- S-171-2: every rule `decision answer` breaks is in one refusal, raised before any write, and each
  refusal has `code`, `rule`, `message`, `fix` and `next`
- S-171-3: a label edit that fails after the relay posted exits 2 with `FAILED` and `written` naming
  the relay's URL, and the same command run again posts no second relay and removes the label;
  a failure while the answer is printed, a closed stdout included, reports what was written too
- S-171-4: a dry run writes nothing and touches no cache row, and a `--repo` that is in no checkout is
  refused before any read of GitHub
- S-171-5: after a write the item cache's rows show it, after a partial failure the writes that
  landed, and a cache that can't be written changes neither the result nor the exit code
- S-171-6: `forge.writer` picks the App, the host, `--as-host` or the decider's own token as `_gh` did,
  falls back to the App with one line where the decider has none, refuses with no identity
  before any call, and `_gh` takes its identity from it
- S-171-7: a file name's two underscores read as a hyphen in `commands.MOVED`, the help and the routing
- S-171-8: `tests/replay.py` runs one command against a recording, stops on a read the recording lacks
  by naming it, and fails when a write's order, target or body differs from the kept one
- S-171-9: `decide classify` and `decide record` run from `commands/`, and give for each recorded change
  the level, zone and exit code they gave
- S-171-10: `[decisions]` has one parser, in `policy`, and `ALLOWED` has no entry for `policy.decide`
- S-171-11: `domain.items.closing` has the fourth reading section 3 states, `credit` reads a body by it
  and by nothing of its own, and the origin lines are written byte for byte as before
- S-171-12: the merge gate reads the config at the merge base through one `policy` call, and no regex
  or `tomllib` reader of it is left in `src/shipmill/scripts/pr_gate.py`
- S-171-13: the land window's rule and its last held merge are read from `policy`, `domain` and `forge`,
  and `ALLOWED` has no entry for `land_window`
- S-171-14: plans, allowed files and closing keywords are read by modules the merge gate, `triage
  verdict` and `pr open` share (a plan by `domain.items.plan_section`, so one quoted in a fence counts for
  none), and a `Files:` folder without its slash is refused by the writer
- S-171-15: the merge gate's answers are read from markers alone (D-228 to D-231), and an answer counts
  at each head it counted at before, save the cases of the issues section 7 gives slice 6; the gate
  asks S-171-46's function whether a question is answered, and an answer to an earlier head that
  doesn't cover the judged one still leaves a repeat open
- S-171-16: the checks, base and fork rules give for each case the line and code they gave
- S-171-17: `script base-red` runs from `commands/` with its states, lines and exit codes
- S-171-18: `script pr-gate` runs from `commands/`, and for each recorded pull request gives the same
  verdict, `lines`, refusals and exit code as the last release
- S-171-19: a verdict the last release stored is read as valid by the moved gate, and the other way
  round, for the same inputs
- S-171-20: the tick and the merge read `script pr-gate`'s result as JSON, and nothing parses its lines
- S-171-21: `script chains show`, `impact`, `stalled` and `path` run from `commands/`, and `state watch`
  calls their `read`
- S-171-22: `script landed` and `marker render` run from `commands/`, `script landed`
  with exit 1 when a commit didn't land, and `marker render` prints its pair bare off a terminal too
- S-171-23: `readings record` and `readings show` run from `commands/`, and a readings comment counts
  only from the App or a trusted author
- S-171-24: `progress`, with `--holds`, and `shipmill gh`'s comment with `--status` are one operation, and
  an item keeps one status comment per writer
- S-171-25: `claim` runs from `commands/`, one of two claims at once wins, the other exits 1 naming the
  holder, and the tick claims, renews and releases through the same operation
- S-171-26: `decision note`, `decision veto`, `goal-plan answer`, the seven moves of `project` and the
  two of `opportunity` run from `commands/`, each with S-171-2 to S-171-5's behaviour, and `decision
  answer` finds a question open by S-171-46's function
- S-171-27: `link`, `unlink`, `script chains link` and `script chains unlink` are one operation with
  `Code` refusals, refuse a cycle before any write, and keep the `text-wait` label as D-149 says
  (the label is gone since #3637, S-173-34, D-242)
- S-171-28: `wait` and `project check` run from `commands/`, and `link` on a pull request posts its wait
  in the same process; a comment that fails after the link landed is reported with the link in `written`
- S-171-29: `decision ask`, `decision decide` and `triage verdict` run from `commands/`, and each comment
  they write equals the last release's byte for byte, save the cases of section 7's issues
- S-171-30: `decision ask` on an item whose newest question is still open refuses and writes nothing
- S-171-31: `review record` runs from `commands/` and its record equals the last release's
- S-171-32: `pr open` runs from `commands/`, takes `--repairs`, refuses a spec's file with no `Spec for`
  line, and writes the plan and origin lines byte for byte as before
- S-171-33: no skill step opens a pull request but by `pr open`, `spec open` or `revert open`
- S-171-34: `spec open` and `spec adopt` run from `commands/`, and `spec open` opens its pull request
  through `pr open`'s operation (S-156-9)
- S-171-35: `revert open` runs from `commands/`, opens through the same operation, and names the revert's
  candidates by `script base-red`'s `read`
- S-171-36: a pool review's findings are pure functions of what was read, and give the proposals the
  last release gave for the same pool
- S-171-37: `pool review`, `pool propose cluster` and `pool take` run from `commands/`, and `pool take`
  writes through the operations of `link`, `decision decide` and the close
- S-171-38: a text or an edit through `shipmill gh`, `api` calls and `pr review` included, can't add, drop or
  change a pair an operation owns, nor hold a malformed one, and is refused before the write
- S-171-39: a create, comment, edit, label or close through `shipmill gh` runs as an operation whose
  `Done` the item cache follows, prints what `gh` printed, and passes on a flag it has no argument for
- S-171-40: `shipmill gh pr merge` merges only the head `script pr-gate` judged READY, in one process,
  and every merge the last release refused, one by the API included, is refused with the same code
- S-171-41: `shipmill gh` runs from `commands/`, passes a read's stdout, byte for byte, and its exit code
  through, keeps the refusals of `--product` and of a component, and holds no check of a text beyond
  naming the operation that owns it or a malformed pair
- S-171-42: `shipmill gh pr create`, and the API call that does the same, exit 2 with
  `PULL_REQUEST_BY_OPERATION` before any token or read (S-156-8)
- S-171-43: the modules of section 6's first list are gone, `src/shipmill/cli.py` holds no `_gh`, no
  `_through_gh` and none of the 13 hubs, and every GitHub write of a session goes through `forge.writer`
- S-171-44: `ALLOWED` has no entry marked for 4.2, and `docs/v2-architecture.md` states the phase's
  measured pull requests and lines
- S-171-45: a read begun before a write and ended after it never serves the row as it was before the
  write, an older list never replaces a newer one, and a locked or damaged cache is reported as a
  shipmill error
- S-171-46: one function in `domain/items/` says whether a question is answered, with the last column of
  section 2's table for its rows and a case per condition of D-182, and the triage read, `items show` and
  `state upstream` ask it
- S-171-47: a veto counts alike for the triage read and the merge gate, a maintainer's veto quoting an
  agent's line included where the App is set
- S-171-48: `decision answer` takes the maintainers from `origin/HEAD`'s config, whatever the working tree
  says, and refuses before any write where `origin/HEAD` names no commit
- S-171-49: one table tests the shared rules of section 2 for each command that posts one comment, those
  commands have one result type and one view, and no class of `src/shipmill/cli.py` answers an
  operation's hub

## Out of scope

- The tick, `gate.py`, `walk.py` and `start.py` but for section 6's narrow edits: 4.3
- The writes of the release workflows and setup, and `src/shipmill/github.py`: 4.4 and 4.5
- Any change to what an operation writes on GitHub, C-7's origin marker included
- The `text-wait` label's removal: 4.3
- A package of its own for the reads that stand in `src/shipmill/ops/` (`item_answer.py`, `host_checks.py`):
  it changes the page's layers, so it needs a decision of its own
- Reading every list on GitHub to its end where a read of 4.1 stops early: its own issue. An operation's
  own reads read to the end or fail
- Any new feature, flag or config key, save `pr open --repairs`, which #3021 asks for, and `--as-host`
  on `link` and `unlink`, which keeps a write that works without an identity today

## Decisions relied on

- D-5
- D-39
- D-62
- D-89
- D-78
- D-79
- D-139
- D-182
- D-187
- D-188
- D-189
- D-195
- D-197
- D-198
- D-201
- D-220
- D-224
- D-226
- D-227
- D-228
- D-229
- D-230
- D-231
- D-242

## Issues

- shipmill/shipmill#3509: S-171-1, S-171-2, S-171-3, S-171-4, S-171-5, S-171-6, S-171-7, S-171-8, S-171-48
- shipmill/shipmill#3510: S-171-45
- shipmill/shipmill#3511: S-171-9, S-171-10
- shipmill/shipmill#3512: S-171-11
- shipmill/shipmill#3513: S-171-12, S-171-13
- shipmill/shipmill#3514: S-171-46, S-171-47
- shipmill/shipmill#3515: S-171-14
- shipmill/shipmill#3516: S-171-15
- shipmill/shipmill#3517: S-171-16, S-171-17
- shipmill/shipmill#3518: S-171-18, S-171-19, S-171-20
- shipmill/shipmill#3519: S-171-21
- shipmill/shipmill#3520: S-171-22
- shipmill/shipmill#3521: S-171-23
- shipmill/shipmill#3522: S-171-24
- shipmill/shipmill#3523: S-171-25
- shipmill/shipmill#3524: S-171-26
- shipmill/shipmill#3525: S-171-27, S-171-28
- shipmill/shipmill#3526: S-171-29, S-171-30
- shipmill/shipmill#3527: S-171-31
- shipmill/shipmill#3528: S-171-32, S-171-33
- shipmill/shipmill#3529: S-171-34
- shipmill/shipmill#3530: S-171-35
- shipmill/shipmill#3531: S-171-36
- shipmill/shipmill#3532: S-171-37
- shipmill/shipmill#3533: S-171-38, S-171-39
- shipmill/shipmill#3534: S-171-40
- shipmill/shipmill#3597: S-171-42
- shipmill/shipmill#3535: S-171-41, S-171-43, S-171-49
- shipmill/shipmill#3598: S-171-44

## Verification

Checked at 1d83fb76b, the head of shipmill/shipmill#3606, with the pull request that adds this section on
top: every test that names a criterion ran and passed (`shipmill script specs coverage --spec 171` lists
them), and the code named below was read. Each line gives the pull request that built it. An
old-against-new comparison is the one that pull request records; it can't be run again, since the old
code is gone.

- S-171-1: shipmill/shipmill#3549: `tests/test_decision_answer.py` and `tests/test_s171_replay.py`: one
  flat object, and the writes of 0.409.0 on one recording, holds
- S-171-2: shipmill/shipmill#3549: `tests/test_decision_answer.py` and `tests/test_relay_commands.py`:
  two broken rules in one refusal, each with its five fields, and nothing written, holds
- S-171-3: shipmill/shipmill#3549: `tests/test_relay_commands.py` and `tests/test_forge_writer.py`: the
  relay's URL in `written`, one relay after the second run, and a closed stdout, holds
- S-171-4: shipmill/shipmill#3549: `tests/test_relay_commands.py`: no write, no cache row, and no read
  for a repository in no checkout, holds
- S-171-5: shipmill/shipmill#3549: `tests/test_relay_commands.py` and `tests/test_readings_commands.py`:
  the rows after a write, after half of one, and with a cache that can't be written, holds
- S-171-6: shipmill/shipmill#3549: `tests/test_forge_writer.py`: each identity, the one line of the
  fallback, and the refusal before any call; `_gh` is gone since shipmill/shipmill#3606, holds
- S-171-7: shipmill/shipmill#3549: `tests/test_v2_routing.py`; three commands use it: `goal-plan
  answer`, `script base-red` and `script pr-gate`, holds
- S-171-8: shipmill/shipmill#3549: `tests/test_s171_replay.py`: a read the recording lacks, and a write
  out of order, elsewhere or with another body, holds
- S-171-9: shipmill/shipmill#3547: `tests/test_s171_decide.py`; the pull request compared the last 30
  changes of three guarded paths and 13 merged pull requests, old against new, holds
- S-171-10: shipmill/shipmill#3547: `tests/test_decisions.py` and `tests/test_v2_imports.py`: no entry
  for `policy.decide`, holds
- S-171-11: shipmill/shipmill#3540: `tests/test_s171_credit_origin.py`: the old `closed_by`, kept whole
  in the test, on 8,840 generated lines, and the bytes of the origin lines; `domain/items/credit.py`
  read: it imports `body_closes`, holds
- S-171-12: shipmill/shipmill#3543: `tests/test_s171_merge_base.py`; `scripts/pr_gate.py` is gone since
  shipmill/shipmill#3576, and no module of the merge gate imports `tomllib`, holds
- S-171-13: shipmill/shipmill#3543: `tests/test_land_window.py`; `ALLOWED` names no old `land_window`,
  holds
- S-171-14: shipmill/shipmill#3559: `tests/test_s171_gate_files.py` and
  `tests/test_triage_verdict.py`: one plan reader for the three, a
  fenced plan counts for none, and a folder without its slash is refused, holds
- S-171-15: shipmill/shipmill#3564: `tests/test_s171_gate_answers.py`: the marks alone, each head an
  answer covers, and an older answer that leaves a repeat open; `ops/gate_answer.py` asks
  `answers.answer`, holds
- S-171-16: shipmill/shipmill#3570: `tests/test_s171_gate_checks.py`: the lines and codes of the checks,
  base and fork rules, holds
- S-171-17: shipmill/shipmill#3570: `tests/test_s171_gate_checks.py`; the pull request replayed 16 runs
  on 8 failed heads, old against new: the same, holds
- S-171-18: shipmill/shipmill#3576: `tests/test_s171_pr_gate.py`: 0.411.0's output on 50 recorded
  states; the pull request compared the 8 pull requests open then: the same, holds
- S-171-19: shipmill/shipmill#3576: `tests/test_s171_pr_gate.py`: a kept verdict of each release read by
  the other, holds
- S-171-20: shipmill/shipmill#3576: `tests/test_s171_pr_gate.py`; `gate.py` reads the JSON, and the
  merge has the typed result in its own process, holds
- S-171-21: shipmill/shipmill#3542: `tests/test_script_chains_reads.py` and
  `tests/test_s153_chains_model.py`: 74 recorded runs; `state_watch.py` imports the `read` of
  `script_chains_show`, holds
- S-171-22: shipmill/shipmill#3539: `tests/test_landed.py` and `tests/test_s171_marker_render.py`: exit
  1 for a commit that didn't land, and the bare pair, holds
- S-171-23: shipmill/shipmill#3552: `tests/test_readings_commands.py`: an outsider's readings comment
  counts for nothing, holds
- S-171-24: shipmill/shipmill#3551: `tests/test_progress.py`: `commands/progress.py` and
  `commands/gh.py` call one `ops.progress`, and a second run edits the same comment, holds
- S-171-25: shipmill/shipmill#3555: `tests/test_claim.py`: two claims at once, the loser's exit 1, and
  `gate.py` claiming through `ops.claim`, holds
- S-171-26: shipmill/shipmill#3561: `tests/test_decision_note.py`, `tests/test_decision_veto.py`,
  `tests/test_goal_plan_answer.py`, `tests/test_project_moves.py`, `tests/test_opportunity_moves.py` and
  `tests/test_relay_commands.py`, holds
- S-171-27: shipmill/shipmill#3562: `tests/test_s171_link.py`: the four commands call one `ops.link`, a
  cycle refused before any write, and the `text-wait` label, holds
- S-171-28: shipmill/shipmill#3562: `tests/test_s171_link.py` and `tests/test_s171_project_check.py`:
  the wait posted in the same process, and the link in `written` when the comment fails, holds
- S-171-29: shipmill/shipmill#3569: `tests/test_decision_ask.py`, `tests/test_decision_decide.py`,
  `tests/test_triage_verdict.py` and `tests/test_s171_replay.py`: 0.410.0's comments byte for byte, save
  the runs `CHANGED` names with their rule, holds
- S-171-30: shipmill/shipmill#3569: `tests/test_decision_ask.py`: nothing written while the newest
  question is open, holds
- S-171-31: shipmill/shipmill#3556: `tests/test_review_record.py` and `tests/test_s171_replay.py`: the
  bytes the last release wrote, holds
- S-171-32: shipmill/shipmill#3567: `tests/test_pr_open.py` and `tests/test_s171_replay.py`:
  `--repairs`, the spec's file refused, and the bytes of the plan and origin lines, holds
- S-171-33: shipmill/shipmill#3567: `tests/test_skills_merge_origin.py`; no line of `skills/` names `gh
  pr create` as a step, and the skills' write rule names the three commands since the pull request that
  adds this line, holds
- S-171-34: shipmill/shipmill#3575: `tests/test_spec_open.py`, `tests/test_spec_adopt.py` and
  `tests/test_s171_replay.py`; `ops/spec_open.py` calls `open_pull`, holds
- S-171-35: shipmill/shipmill#3583: `tests/test_revert.py`; `ops/revert_open.py` calls `open_pull`, and
  `forge/revert_hub.py` reads the red head by the functions `script base-red`'s `read` calls, not by
  that `read` itself, holds
- S-171-36: shipmill/shipmill#3563: `tests/test_s171_pool_findings.py`: 0.409.0's findings on the
  recorded pool, holds
- S-171-37: shipmill/shipmill#3578: `tests/test_s171_pool.py`: 0.411.0's writes on 16 recorded runs,
  save those `CHANGED` names; `ops/pool_take.py` calls the operations of `link` and `decision decide`,
  holds
- S-171-38: shipmill/shipmill#3577: `tests/test_s171_text_rules.py` and `tests/test_s171_texts.py`: each
  owned pair added, dropped or changed, and a malformed one, refused before the write, holds
- S-171-39: shipmill/shipmill#3577: `tests/test_s171_texts.py` and `tests/test_s171_text_rules.py`:
  0.409.0's calls replayed, save those `CHANGED` names, and the cache after a write, holds
- S-171-40: shipmill/shipmill#3587: `tests/test_s171_merge.py` and `tests/test_s171_merge_guards.py`:
  the merge pinned to the judged head, no child process, and each refusal's code, holds
- S-171-41: shipmill/shipmill#3606: `tests/test_s171_gh.py`, `tests/test_app_gh.py` and
  `tests/test_v2_routing.py`: bytes and exit codes passed through, and the refusals of `--product` and
  of a component, holds
- S-171-42: shipmill/shipmill#3601: `tests/test_s156_pull_by_operation.py`: no token minted and gh never
  run, for the command and for each API form, holds
- S-171-43: shipmill/shipmill#3606: `tests/test_s171_one_comment.py` and `tests/test_s171_gh.py`: the
  old modules, `_gh`, `_through_gh` and the 13 hubs are gone, and every send goes through the one
  writer, holds
- S-171-44: `tests/test_v2_imports.py`: no entry waits on 4.2, and the page names the one that stays and
  the measured phase; added by the pull request that adds this line, holds
- S-171-45: shipmill/shipmill#3538: `tests/test_s171_item_cache_after_write.py`: a write during a read,
  an older list, and a locked and a damaged cache, holds
- S-171-46: shipmill/shipmill#3545: `tests/test_s171_one_answer.py` and `tests/test_relayed_answer.py`:
  the rule is in `domain/items/answers.py`, and the triage read, `items show` and `state upstream` ask
  it, holds
- S-171-47: shipmill/shipmill#3545: `tests/test_s171_one_answer.py`, `tests/test_decision_veto.py` and
  `tests/test_triage_veto_window.py`; the merge gate's `ops/gate_vetoes.py` calls the triage read's
  `vetoes_or_relays`, holds
- S-171-48: shipmill/shipmill#3549: `tests/test_relay_commands.py` and `tests/test_decision_answer.py`:
  a changed working tree, and an `origin/HEAD` that names no commit, holds
- S-171-49: shipmill/shipmill#3606: `tests/test_s171_one_comment.py`: one table over the commands that
  post one comment, holds
