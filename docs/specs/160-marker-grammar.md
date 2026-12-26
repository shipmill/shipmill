# S-160: One marker grammar, prose read once, and readers that parse no prose

status: built
serves: G-23, G-15

## Problem

Spec 158's item cache keeps no text (S-158-2), so each thing a reader needs from a comment or a
body became its own typed field: `Remark.verdict`, `Remark.relay`, `Remark.holds`,
`Remark.check`, `ItemFacts.depends`, `ItemFacts.check`, `ItemFacts.builds`, and more, each with
its own extraction, a raise of the cache's schema and an amendment of the spec (the relay's
refusals, the close event, the verdict's goals in #2921 to #2924). Goal plans would have added
about ten more (shipmill/shipmill#2950, for #2947's `PLAN_OPEN`). Every new convention costs a
field, a schema raise and an amendment, and the list does not end.

Under the fields, the deterministic readers still parse prose. The triage read
(`src/shipmill/state/triage.py`) finds hold phrases such as "waits on #N" in any trusted comment,
a person's included (`hold_refs`), `Depends on #N` lines, `Revisit on:` lines, `## Check`
headings, a triage verdict's first-line wording (its bold word, `Serves:`, a Won't fix's
non-goal, `grouped into #N`, `Kept open until:`), a veto by its first word and a done report by
its. `pr_gate.py` reads a relay's answer line against the question's options word for word
(D-93) and `Part of`, `Spec for` and closing keywords in bodies. Intake reads a plan's answers
(`accept W-1, W-2`, `decline`, `hold until ...`, `answer by ...`). A person writes freely, so
each regex is a guess that holds until someone words a sentence another way (#1005, #1976,
#2478), and each guess is repeated in every reader that needs it.

The markers themselves have no one grammar: some are positional (`<!-- shipmill:head <sha> -->`,
`<!-- shipmill:reverted #N by #R -->`, `<!-- shipmill:waits-on <ref> -->`), some key=value
(`<!-- shipmill:decided zone=.. until=.. -->`), some use a dash or a colon after `shipmill`
(`<!-- shipmill-upgrade: <id> <version> -->`, `<!-- shipmill:tag=<tag> -->`), and each has its
own regex in each module that reads it (49 kinds, about 90 regexes in `src`).

The maintainer decided on 2026-12-15 (shipmill/shipmill#2952) that every machine-read fact on
GitHub is a marker in one grammar, that a person's prose is read once by the triage agent, which
records its reading as a marker, and that the deterministic readers read only markers and
GitHub's native fields and relations. This spec is that design, and it replaces #2950.

## Behaviour

Adds: `model.Marker`, `model.MarkKind`, `model.MARKS`, `src/shipmill/marker_text.py`, `marker_text.parse`, `marker_text.render`, the visible line, `model.Malformed`, `model.TextFacts`, `shipmill readings`, `shipmill readings record --of --edited`, the legacy text, `model.LEGACY_CUTOFF`, `LEGACY`, the `marks` and `texts` tables of `items-v<N>.db`, `UNREAD`, `MARKER_MALFORMED`; retires the per-kind fields of `model.Remark` and the text-derived fields of `model.ItemFacts`

It touches the marker writers (`src/shipmill/asking.py`, `src/shipmill/decision_label.py`,
`src/shipmill/app_gh.py`, `src/shipmill/wait.py`, `src/shipmill/revert.py`,
`src/shipmill/review_record.py`, `src/shipmill/operate.py`, `src/shipmill/pool.py`,
`src/shipmill/upgrades.py`, `src/shipmill/app.py`, `src/shipmill/ops/permission_issue.py`,
`src/shipmill/milestones.py`, `src/shipmill/decision_note.py`, `src/shipmill/propose.py`,
`src/shipmill/item_links.py`, `src/shipmill/answer.py`, `src/shipmill/scripts/base_red.py`,
`src/shipmill/state/intake.py`), the readers (`src/shipmill/model.py`,
`src/shipmill/state/triage.py`, `src/shipmill/state/intake.py`, `src/shipmill/scripts/pr_gate.py`,
`src/shipmill/scripts/retro.py`, `src/shipmill/veto.py`, `src/shipmill/walk.py`,
`src/shipmill/gate.py`, `src/shipmill/items_show.py`), the cache (`src/shipmill/item_cache.py`),
the CLI (`src/shipmill/cli.py`), the skills that read and write on GitHub
(`skills/github-issue-triage/`, `skills/github-pr-triage/`, `skills/product-intake/`,
`skills/github-ship-watch/`), and the Foundation (`docs/foundation.md`,
`docs/domain-inventory.md`).

### 1. The grammar

Every marker shipmill writes on GitHub, in a comment, an issue or pull request body, or a review,
is one line of its own:

```
<!-- shipmill:<kind>( <key>=<value>)* -->
```

- `<kind>` is `[a-z][a-z0-9-]*` and names an entry of the registry (section 2)
- each `<key>` is `[a-z][a-z0-9_]*`, at most once per line, in any order
- each `<value>` is one or more characters other than space, `>` and `%`, or a `%XX` escape of
  one of them (a path with a space is written `%20`); a list is its values joined by `,`, and a
  value holding a comma escapes it as `%2C`
- the line is the whole line: nothing before `<!--` but spaces, nothing after `-->`, one space
  between parts

A marker with no key is `<!-- shipmill:<kind> -->`, as `agent`, `status` and `verified` are
today. The grammar has no positional token, no `shipmill-` or `shipmill:<kind>:` spelling, and
no free text.

**The visible line.** Every marker shipmill writes has a visible line right above it that
says the same thing in words, so a person can see what shipmill recorded and contest it:

```
Read as (comment 3141592653, edited 2026-12-15 09:12): holds on #12 until the next stable release.
<!-- shipmill:read of=3141592653 edited=2026-12-15T09:12:44Z v=1 holds=#12 release=yes -->
```

Both come from one source: the registry gives each kind a template over its keys, and the codec
renders the visible line from the marker's keys, never from words a session chose. A reader
renders the visible line again from the marker it parsed and compares: a visible line that is
missing or says anything else makes the marker malformed (section 3), so the words a person sees
are always the marker's. The rest of a comment's visible text, around these pairs, is the
session's own and no reader reads it.

The registry gives each key a type, and the parser returns typed values: `ref` (an `ItemRef`,
`#N` resolved against the item's repo), `refs`, `int`, `time` (`YYYY-MM-DDTHH:MM:SSZ`), `date`,
`sha` (40 hex), `login`, `session` (a session id, in a commit trailer's shape
`[A-Za-z0-9-]{1,64}`, so a reader can match it to one), `digest` (8 hex digits, the start of a
sha256), `goal` (`G-n`), `nongoal` (`N-n`), `work`
(`W-n`), `path`, `word` (one of the values the registry lists for that key), `comment` (a
comment's `databaseId`, or `body` for the item's body), `yes` (the key present means true),
`text` (one line a person or a command gave, escaped as any value is), and lists of each.

A `text` value is carried, never read: a reader passes it through to what it prints or returns,
as the triage row's `decided` shows a decision note's choice, and never matches, compares or
splits it to decide a state. It is how a command's free one-line flag, such as `shipmill
decision note --text`, stays the command's input as it is and still has one place in the
registry; a value a reader decides on is never `text`.

**Registry and codec.** The registry is a Foundation concept (D-195) and the text is a codec, as
the item cache's facts codec is: each kind, its keys as value objects, who may write it and what
it means are declared in `model` (`model.MarkKind`, `model.Marker`, `model.MARKS`), and the
grammar lives in one adapter module, `src/shipmill/marker_text.py`, which holds no rule.
`marker_text.parse(text, author, at, repo)` is the one parser: it returns the text's markers in
order, each a `model.Marker` (kind, typed keys, the line it stood on, whether it was the text's
first line), and a `model.Malformed` (line, why) for each line that opens with `<!-- shipmill`
but breaks the grammar or disagrees with its visible line. `marker_text.render(marker)` is the
one writer: it returns the visible line and the marker line, and refuses a kind, a key or a value
the registry doesn't allow, so no writer can post a pair the parser refuses. Every module that
writes a marker calls `marker_text.render`, and every module that reads one calls
`marker_text.parse`; no other module defines a regex over a marker. The parser, the visible-line
renderer and the Foundation's list of kinds all come from `model.MARKS`, the one source.

A comment counts as shipmill's own, and its markers count, only as D-62 tells an agent's text
from a person's: it carries the `agent` marker on a line of its own, and, where the App is set,
the App wrote it. A line in the grammar inside a person's comment is not a marker; that
comment is a person's prose (section 3).

### 2. The registry

`model.MARKS` maps each kind to its keys (each a value object type, and whether it is required),
who may write it (the App's operations, a session through `shipmill gh`, the release workflow),
what it means in one sentence, and its visible line's template. It is
append-only: a key keeps its meaning forever, and a new meaning is a new key or a new kind, so a
gate on an older pin and a session on a newer one read the same line alike. A kind or a key the
reader's registry doesn't know is `unknown`, written by a newer shipmill: the reader leaves it
out and `items show` names it; it is not malformed.

A kind may rule over its optional keys: `one_of` names keys of which a marker holds exactly one
(`goal-overdue`'s `by` and `release`, `incident`'s `tag` and `commit`), and a word's rule
(`model.KeyRule`) names the keys a word key's value needs and the keys that go with it alone
(`check`'s state=after needs `after`, and `who` goes with state=waiting alone). `marker_text.render`
refuses a marker that breaks a rule, and `marker_text.parse` reads its line as malformed.

Every marker in use today becomes one entry. The kinds keep their names where they have one;
the spelling changes where it was positional.

| Today | Kind and keys |
|---|---|
| `<!-- shipmill:agent -->` | `agent` |
| `<!-- shipmill:needs-decision -->`, with its own `zone <id>`, `head <sha>` and `direction-recheck <id>` lines and the `@login` it mentions | `needs-decision zone=<word>? to=<login> head=<sha>? recheck=<goal\|nongoal>? asks=approve? spec=<path>? answer=recommended\|other?` (one line; `zone` only where the config has `[agents]`, as `shipmill decision ask` writes it; `asks` and `spec` replace `pr_gate.py`'s `APPROVAL_ASK` text match; `answer` has no writer, since nothing is migrated (section 6), and stays because the registry only grows; section 4's "Which option an answer takes") |
| `<!-- shipmill:relay-refused <reason> -->` | `relay-refused reason=format\|zone` |
| `<!-- shipmill:decided zone=.. until=.. -->` and the `head <sha>` line under it (spec 067) | `decided zone=<word> until=<time> head=<sha>?` |
| `<!-- shipmill:withdrawn -->` | `withdrawn question=<comment>?` |
| `<!-- shipmill:answers <id> -->` | `answers question=<comment>` |
| `Decision by @<login>` first line, the answer line, `Basis:` (D-93) | `relay by=<login> question=<comment>? option=<int>? own=yes? veto=yes? basis=item\|round\|standing? refused=format\|zone? answer=accept\|decline\|hold\|edit\|continue\|stop? works=<work list>? except=<work list>? until=<date>? item=<ref>? release=yes? reason=<text>? goal=<goal>? new_goal=yes?` written by the relaying command, which checks the answer against the options, or the plan's Work items, once, at write time (section 2's "Relayed answers") |
| `<!-- shipmill:decision-note -->` with `Decided by`, `Choice:`, `Until:` lines | `decision-note by=<login> choice=<text> until=<text>?` (the command's `--text` and `--until`, as given) |
| `<!-- shipmill:handoff -->`, the steps it quotes and the items they wait on | `handoff check=yes? step=<text>? waits=<refs>?` (whether the hand-off carries a "when it's done, this must hold" check; `step` the step it hands over, carried and never read; `waits` the items the step waits on, which `status --item` warns about) |
| `<!-- shipmill:status -->` | `status` |
| `<!-- shipmill:still-waits -->` | `still-waits` |
| `<!-- shipmill:verified -->` | `verified` |
| `<!-- shipmill:close-confirmed -->` | `close-confirmed` |
| `<!-- shipmill:reverted #N by #R -->` | `reverted pull=<ref> by=<ref>` |
| `<!-- shipmill:check-failed -->`, `check-waiting` (and the login on a later line), `check-after <time>` | `check state=failed\|waiting\|after after=<time>? who=<login>?` (state=after needs `after`; `who` goes with state=waiting alone) |
| `<!-- shipmill:veto-handled zone=<id> -->` | `veto-handled zone=<name>` (the zone of the decision the veto reverses, which the retro counts vetoes by) |
| `<!-- shipmill:waits-on <ref> -->`, and its `On hold: waits on` or `Behind, waiting its turn` line | `waits-on item=<ref> turn=yes?` (`turn` a wait for its turn behind the item, `shipmill wait --turn`, which is no hold) |
| `<!-- shipmill:review merge\|refuse -->` | `review verdict=merge\|refuse` |
| `<!-- shipmill:findings confirmed= rejected= minor= -->` | `findings confirmed=<int> rejected=<int> minor=<int>` (unchanged) |
| `<!-- shipmill:writer <id> -->` | `writer session=<session>` (a session id in the commit trailer's shape) |
| `<!-- shipmill:base-red <branch> -->` | `base-red branch=<path>` |
| `<!-- shipmill:propose lane=.. -->`, `propose deploy=..` | `propose lane=<name>?`, `propose deploy=<name>?` (unchanged) |
| `<!-- shipmill:tag=<tag> -->` on a deploy proposal, and a lane proposal's `would release **X**` | `tag name=<path>`, on the deploy proposal and the lane proposal alike: the tag it releases |
| `<!-- shipmill:incident env= tag= to= state= ... -->`, `incident env= commit= ...` | `incident env=<name> tag=<path>? commit=<sha>? to=<path>? to_commit=<sha>? state=failing\|proposed\|rolled-back\|stopped\|healthy cause=health\|compare?`, exactly one of `tag` and `commit`; `to` is the tag a tag incident rolls back to and `to_commit` the commit a commit incident does, absent when there is none (no `-`); no `cause` reads as health |
| `<!-- shipmill:project-stopped -->` and the reason on its next line | `project-stopped reason=<text>` (the stop's reason, carried and shown, never read) |
| `<!-- shipmill:intake-held -->` | `intake-held` |
| `<!-- shipmill:plan goal= rev= -->` with the plan's Work items in its body | `plan goal=<goal> rev=<int> work=<work list>` (the ids a reader needs, so `PLAN_OPEN` reads no body) |
| `<!-- shipmill:plan-item #P W-n -->` | `plan-item plan=<ref> work=<work>` |
| `<!-- shipmill:plan-revised rev= -->` | `plan-revised rev=<int>` (unchanged) |
| `<!-- shipmill:plan-replaced #N -->` | `plan-replaced by=<ref>` |
| `<!-- shipmill:plan-recheck -->` | `plan-recheck` |
| `<!-- shipmill:plan-outcome -->` with its `Goal check: holds` line | `plan-outcome goal_check=holds\|fails\|unknown?` (none for a goal with no check) |
| `<!-- shipmill:goal-overdue G-n by=.. -->` | `goal-overdue goal=<goal> by=<date>? release=yes?`, exactly one of `by` and `release` (a horizon is a date or the next release) |
| `<!-- shipmill:rule-proposal pulls= place= -->` | `rule-proposal pulls=<int list> place=lint\|type\|import\|test\|prose` |
| `<!-- shipmill:pool-review -->`, `pool-run <minute>`, `pool-state open= direction=` | `pool-review`, `pool-run at=<time>` (the run's minute, its seconds `00`), `pool-state open=<digest> direction=<digest>?` (no `direction` for a repo with none, in place of `none`) |
| `<!-- shipmill-upgrade: <id> <version> -->` | `upgrade id=<name> version=<path>`, on a config upgrade's issue |
| `<!-- shipmill-direction -->` | `direction` |
| `<!-- shipmill-permission: <key> <access> -->` | `permission key=<name> access=read\|write` |
| `Triage:` first line and its wording: the bold verdict word, `implement`, `**plan**`, `Serves:`, the goals on its first line, `**Won't fix**: it hits N-n`, `grouped into #N`, `Revisit on:` paths, `Kept open until:` | `verdict word=<word> serves=<goal list>? lead=<goal list>? plan=yes? hits=<nongoal>? grouped=<refs>? revisit=<path list>? kept=<text>?`, put by the triage session beside its visible text (`kept` is the condition as written, carried and never read) |
| A body's `Builds part of spec S-NNN, <path>` first line, `Spec for #N`, `Serves: G-n`, `Evidence` items, `## Check` section, `Part of #N` line, on an item shipmill files | `item builds=<path>? spec_for=<ref>? serves=<goal list>? evidence=<refs>? check=yes? repairs=<path>? part_of=<ref>? depends=<refs>?`, in the body it files (`depends` the items shipmill's own issue waits on that no blocked-by relation holds, written by `chains.py link` in place of a `Depends on` line, section 4; `repairs` is the failed run's URL a revert repairs; `part_of` the issue the item builds part of, written by the filing commands, `shipmill pr open` among them, in place of a `Part of #N` line, so shipmill's own line is never read as prose; on an issue the sub-issue relation is its parent, section 4) |

The `labels` and `cut` lines are markers in files and in truncated text, not facts on an item;
they keep their forms (Out of scope), as the pool review's `<!-- pool:{json} -->` data lines do.
`<!-- shipmill:available: ... -->` has no kind: no writer has written a release notice since
D-69, so the registry retires `available`, and part 3 removes its one reader
(`pre_release_notice` and the REQUESTER_REPORT row).

**Who writes the session's kinds.** The `verdict` and `item` kinds are written by commands
(`shipmill triage verdict`, `spec open`, `specs split`, `revert open`, `project check`, the pool)
and by sessions; the plan kinds (`plan`, `plan-item`, `plan-revised`, `plan-replaced`,
`plan-recheck`, `plan-outcome`, `goal-overdue`) by the product-intake session alone, as the
skills' templates do today. The thread kinds `still-waits`, `close-confirmed`, `handoff`,
`check` and `veto-handled`, the asks `base-red`, `rule-proposal` and `direction`, and intake's
`project-stopped` and `intake-held`, and the needs-decision family's `withdrawn`, are written by
sessions alone, from the skills' templates;
`verified` by sessions and by the permission notice's close; `upgrade` by the gate's sweep as
the App and by the release workflow as github-actions[bot]. A session never spells a pair by
hand: `shipmill marker render <kind> key=value...` prints the visible line and the marker line through `marker_text.render`, refusing
what the registry refuses, and the session puts that pair in the text it posts. `shipmill gh`
checks every text it posts or edits: a line that opens `<!-- shipmill` and does not parse, as a
pair or against its visible line, refuses the write with its line and why, so a malformed pair
never reaches GitHub. A verdict a person types by hand in a comment is a person's prose with no
`read` key for it, so it counts for nothing; sessions write verdicts. The same holds for a
maintainer's hand-typed thread line, `verified`, `close-confirmed`, `still-waits`, `check`,
`handoff`, `veto-handled`, `direction` or `rule-proposal`: it is a person's prose with no `read`
key, and counts for nothing. Part 3d narrows D-29 this way: a milestone's close is confirmed
(`milestones.confirmed`), and a veto handled (`veto.Trust`), only by text the agent marked, no
longer by a maintainer's comment through its association.

**Kinds an operation alone writes.** `shipmill gh` refuses a text it posts or edits that holds
a pair of a kind whose `model.MARKS` writers lack the session (`WRITER_BY_OPERATION`), as
`VERDICT_BY_OPERATION` and `SPEC_FOR_BY_OPERATION` do for theirs: a new body is checked whole,
a pending review's submission's body among them, and an edit against the body it replaces, so only an edit that adds or changes such a pair is
refused. Each operation's own route passes, for the kinds it composes alone: the status comment
through `--status` and `progress`, `shipmill wait`, `review record`, the pool, `decision ask` and
`decide`, the relays (`decision answer`, `note`, `veto` and the moves), `revert open`'s comment
and `readings record`; a hand pair of another kind in a text such a route carries, a review's
report or a status comment's text, is refused all the same. The refusal names the command that
writes the kind, and a kind no session writes that names no command fails at import. The
waits-on guard refuses a `waits-on` pair anywhere in the text, not on its first line alone. The writers that
post through the GitHub client (operate, propose, upgrades, the permission notice) never pass
through `shipmill gh`. The same check refuses the legacy `shipmill-upgrade:`,
`shipmill-direction` and `shipmill-permission:` spellings, which claim no kind, as
`MARKER_MALFORMED` naming `shipmill marker render`.

**Relayed answers.** Every answer a session relays through `shipmill decision answer`,
`goal-plan answer`, `project` or `opportunity` is one `relay` marker, whichever entity it answers,
because they share one writer (`src/shipmill/answer.py`) and one header today. `question` names
the needs-decision question a relay answers and is given when it answers one; a plan's,
project's or opportunity's answer answers the item and names none. Its `answer` and the keys
beside it are the command's verb and flags, as given, in the words `read answer=` uses for a
person's own answer (section 3), so a reader reads a relayed and a person's answer alike:

| Command | Keys |
|---|---|
| `decision answer <n> <k>` / `--own` / a veto | `question= option=<k>`, `own=yes`, `veto=yes` (as above) |
| `goal-plan answer <n> accept [--only W-1,W-3 \| --except W-2]` | `answer=accept works=W-1,W-3?` or `except=W-2?`; neither is the whole plan |
| `goal-plan answer <n> decline --reason <r>` | `answer=decline reason=<r>` |
| `goal-plan answer <n> hold --until <date\|#N\|owner/repo#N\|release>` | `answer=hold` with exactly one of `until=<date>`, `item=<ref>`, `release=yes` |
| `goal-plan answer <n> send-back --reason <r>` | `answer=edit reason=<r>` |
| `project <n> continue` / `hold` / `stop --reason <r>` | `answer=continue`, `answer=hold`, `answer=stop reason=<r>` |
| `opportunity <n> accept --goal <G-n\|new>` | `answer=accept goal=<G-n>`, or `answer=accept new_goal=yes` |

The command's flags and refusals stay as they are; it writes these keys in place of today's answer
line, and `--note` stays visible text that no reader reads. `reason` is `text` (section 1): intake
shows a stop's reason and reads no other meaning into it. The same key is a `nongoal` on a
`read` (section 3), where a person's decline names the non-goal it hits: each kind types its own
keys.

**Decision notes.** `shipmill decision note --by --text [--until]` keeps its flags. Its
`decision-note` marker carries `choice` and `until` as `text`, as given, so the triage and intake
rows' `decided` (`by`, `choice`, `until`, `at`) come from the marker unchanged and the skills that
read that row read the same words. No reader decides a state on either: `until` is a condition a
session weighs, not a time the gate waits for.

**Keys before the first writer.** The registry is append-only from the release whose writers
first write a kind (part 3, section 8). Until then a kind's keys follow this spec, so the
`relay`, `needs-decision`, `decided`, `decision-note`, `verdict`, `item`, `read` and plan kinds'
entries part 1 and part 2 declared (`model.MARKS`, which no release has written) are amended in
place by part 3, with S-160-4's test and the Foundation's "Markers" list. Part 3d amends the
kinds it moves the same way: the keys of `handoff`, `check`, `veto-handled`, `waits-on`,
`writer`, `incident`, `project-stopped`, `rule-proposal`, `pool-state` and `permission`, the
writers of the thread, ask and intake kinds and of `upgrade`, and `available`, which it retires.
Part 3e amends `item` with `part_of` and `read` with the keys of a project's and an
opportunity's typed answer (section 3): `answer`'s words `continue` and `stop`, `goal`,
`new_goal` and `why`.

### 3. Prose is read once

**What is prose.** Every body and comment that is not shipmill's own (section 1) is prose: a
person's issue, comment or reply, and a pull request opened by a person. Its text is read by an
agent alone, never by a deterministic reader.

**Which prose is owed a reading.** A text by an author D-16 trusts (OWNER, MEMBER, COLLABORATOR,
or the --bot-login writing without the agent marker, which is the maintainer's own account
where no App is set), and, on an issue, a comment by one of its assignees after the newest
hand-off (spec 017), trusted or not: assigning is the maintainer's act of trust on that issue, and
S-017-12 counts the assignee's done report, which its reading's `done=yes` now carries. An
untrusted assignee's reading counts for `done=yes` alone: a `veto`, `holds`, answer or any other
key in it counts for nothing, as an outsider's word would. Any other
outsider's text holds nothing today (#2478) and is owed nothing; an
interactive session may still read it, and its reading counts as any other, since a person was
there to watch. A bot's text other than shipmill's carries what it means in native fields or a
marker (`upgrade`) and is owed nothing.

**Who reads, and when.** The triage skill of the item's kind (`github-issue-triage` for an issue,
`github-pr-triage` for a pull request) reads each owed text once, when it first sees it new or
edited, and records its reading. Product intake reads a plan's answers the same way. The gate
hands an item with an owed text to that skill as its own work (section 4), so a new comment is
read on the next tick that reaches it.

**What it writes.** One readings comment per item, by the App, edited in place:

```
How shipmill read this item's prose:
<!-- shipmill:readings -->
Read as (comment 3141592653, edited 2026-12-15 09:12): holds on #12 until the next stable release.
<!-- shipmill:read of=3141592653 edited=2026-12-15T09:12:44Z v=1 holds=#12 release=yes -->
Read as (comment 3141592700, edited 2026-12-15 10:01): answers question 3141592600 with option 1.
<!-- shipmill:read of=3141592700 edited=2026-12-15T10:01:02Z v=1 question=3141592600 option=1 -->
Read as (body, edited 2026-12-14 17:30): nothing shipmill acts on.
<!-- shipmill:read of=body edited=2026-12-14T17:30:00Z v=1 -->
Written by shipmill.
<!-- shipmill:agent -->
```

Each visible line is the registry's rendering of the marker under it (section 1), so what the
person reads is exactly what every reader will act on.

`shipmill readings record N --of <comment|body> --edited <time> [key=value ...]` writes one
reading: it reads the readings comment, replaces the line of the same `of` or adds one, drops
lines whose comment no longer exists, checks every key through `marker_text.render`, and writes the
comment back through the shared write path (spec 143, so the item's cache row is deleted,
S-158-7). A session records readings under its claim of the item, so two writers never edit the
comment at once. `shipmill readings show N` prints each owed text with its reading or
`unread`. A readings comment past GitHub's size limit continues in a second one; a reader reads
every readings comment shipmill wrote.

A `read` marker's keys are what the text says that a reader acts on, and nothing else:

| Prose convention read today | Reading key |
|---|---|
| A hold sentence: "waits on #N", "blocked by", "on hold until", in any comment (`hold_refs`) | `holds=<refs>`, `until=<date>?`, `release=yes?` (until the next stable release) |
| A veto, a comment whose first word is veto (spec 030) | `veto=yes` |
| A person's done report, a first line starting `done` (spec 017) | `done=yes` |
| A person's direct answer to a needs-decision question (S-055-8) | `question=<comment> option=<int>` or `own=yes` |
| A plan's answers: `accept W-1, W-2 except ...`, `decline: <reason>`, `hold until <date\|#N\|release>`, `edit`, `propose`, `answer by <date>` | `answer=accept\|decline\|hold\|edit\|propose works=<work list>? except=<work list>? reason=<nongoal>? until=<date>? item=<ref>? release=yes? answer_by=<date>?` |
| A project's typed answer on its head: `continue`, `hold`, `stop: <reason>`; an opportunity's: `accept G-n`, `accept new goal`, a decline's reason | `answer=continue\|hold\|stop\|accept\|decline goal=<goal>? new_goal=yes? why=<text>? reason=<nongoal>?`, the `relay` marker's keys for the same answer relayed (section 2), so intake reads a typed and a relayed answer alike; `goal` and `new_goal` go with `answer=accept` alone; `why` is the stop's or decline's reason as the person wrote it, carried and shown, never read, and `reason` the non-goal it names, as on a plan's decline (the relay's `reason` is `text`, and on `read` that name already holds the non-goal, so the text takes its own key) |
| A body's `Depends on #N` lines (spec 041) | GitHub's blocked-by relation, set by the reading (`shipmill link --blocked-by`), and `depends=<refs>` only for a dependency the forge can't hold: a pull request's, since GitHub's blocked-by relation is issue-only, and an issue's the forge refused or on a pull request, for which `chains.py link` writes the `item depends=` pair on shipmill's own issue, or the App's `waits-on item=` comment on a person's (section 4) |
| A body's `Part of #N` (title or line) | GitHub's sub-issue relation on an issue, set by the reading, else `part_of=<ref>`: a pull request's, which no sub-issue relation holds |
| A body's `## Check` section (spec 042) | `check=yes` |
| A body's `Serves: G-n` | `serves=<goal list>` |
| A pull request's closing keywords, in its body or its title | GitHub's closing references (`closingIssuesReferences`, a cross-reference's `willCloseTarget`), never the text, while the pull request is open: a `Fixes #N` in a title links nothing in triage's reading, though on a squash merge the title becomes the commit's subject and closes #N (D-96), which `pr_gate.py` still reads |
| A pull request body's `Spec for #N`, `Repairs:` | `spec_for=<ref>`, `repairs=<path>` (a run's URL) |

A reading with no key says the text holds nothing a reader acts on; its line is still written,
so the text is read and owes nothing.

**Binding.** A reading is bound to its text by `of`, the comment's `databaseId` or `body`, and
`edited`, the text's `lastEditedAt`, or its `createdAt` when never edited. A text whose current
edited time differs from its reading's is owed a reading again; a reading whose comment is gone
binds to nothing and is left out. `v` is the readings' version in the registry: when a later
spec adds a conclusion every reading must carry, it raises the version, and a reading of an older
`v` is owed again.

**Unread.** An item with an owed text and no bound reading has the triage state `UNREAD`, held
by the agent, with each unread text named (`unread: @alice's comment of 2026-12-15`). It ranks
above every state the agent would otherwise act on, below a person's hold (the veto window, the
maintainer's own work), and while it stands no lifecycle move closes, merges, lands or files the
item: a veto or an answer can't be passed over because it was not read yet.

**Malformed.** A line of shipmill's own text that opens `<!-- shipmill` and breaks the grammar,
a known kind missing a required key or holding a value its type refuses, or a marker whose
visible line is missing or differs from the one the registry renders from its keys, is left out as a
marker and gives the item `MARKER_MALFORMED`, held by the agent, naming the line and why. It is
shipmill's bug, never a person's: the writer is fixed and the marker written again.

**Correction.** A reading is corrected by reading the text again and recording a new reading of
the same `of`, which replaces the old line; the visible line beside it changes with it, so the
person sees what shipmill took from their text. A person who sees a wrong reading edits their
comment or writes a new one, either of which is owed a reading.

### 4. What the deterministic readers stop parsing

The deterministic readers are the triage read (`src/shipmill/state/triage.py`), the model's rules
(`model.derive`), `shipmill items show` (`src/shipmill/items_show.py`), the gate
(`src/shipmill/walk.py`, `src/shipmill/gate.py`) and `pr_gate.py`'s verdict, intake's plan state
(`src/shipmill/state/intake.py`), and the retro's and `veto.py`'s counts. They read markers
through `marker_text.parse` and GitHub's native fields and relations (labels, state, assignees,
milestone, blocked-by, sub-issues, closing references, reviews, checks, authors and times), and
nothing else of a body or a comment. Retired from them:

- `triage.hold_refs`, `triage.trusted_holds`, `HOLD`, `SENTENCE`, `UPSTREAM` and `SAME_REPO` as
  hold readers, and `Remark.holds`: holds come from `read holds=` and the `waits-on` marker, one
  with `turn=yes` holding nothing
- `DEPENDS`, `DEPENDENCY`, `STRICT_DEPENDS`, `PLACEHOLDER` and `model.DependsLines`: dependencies
  are the blocked-by relation, and `read depends=` where the forge can't hold one; `pr_gate.py`'s
  and `pull_facts`' readers of a pull request's `Depends on` lines among them (below)
- `REVISIT_LINE`, `REVISIT_PATHS` and `model.RevisitLine`: `verdict revisit=`
- `CHECK`, `CHECK_SECTION` (both copies), `item_links.CHECK_HEADING`, `HANDOFF_CHECK` and
  `ItemFacts.check`: `item check=`, `read check=yes`, `handoff check=yes`
- `VERDICT_WORD`, `VERDICT_SERVES`, `PLAN_VERDICT`, `WONT_FIX_HITS`, `GROUPED_INTO`, `KEPT_LINE`
  and `model.TriageVerdict`'s extraction: `verdict` keys
- `VETO`, the done report's first word, `MENTION` and `DECISION_BY` as answer readers, and
  `retro.parse_relay` in the readers (it stays in the relaying command, its one writer): `read`
  keys and the `relay` marker
- `NOTE_BY`, `NOTE_CHOICE`, `NOTE_UNTIL` and `model.DecisionNote`'s extraction: `decision-note`
  `by`, `choice` and `until`
- intake's `relay_text`, `relayed_answer`, `plan_answer`, `stop_reason` and `accept_goal` over a
  relay's answer line: the `relay` marker's `answer` and the keys beside it
- the zone line's `answer=recommended|other` (`question_family.ZONE_WITH_ANSWER`, `stated_answer`) and
  `takes_recommended` over a question's text: the answer's option, below
- `CHECK_AFTER_LINE` and the check-waiting login on a later line: `check after= who=`; triage's
  own BLOCKED note `check waits until <time>`, which `CHECK_WAITS_UNTIL` reads back, is an output
  note, not a text on GitHub, and stays
- `item_links`'s read of a hand-off's quoted steps and the refs in them: `handoff step= waits=`
- retro's `zone=` over a veto-handled line: `veto-handled zone=`
- intake's stop reason on the line under the stop record: `project-stopped reason=`
- `propose.close_released`'s `would release **X**`: the lane proposal's `tag name=`
- `LINE_CLOSER`, `LINE_PART_OF`, `TITLE_PART_OF`, `pr_gate.PART_OF`, `SPEC_FOR`,
  `_SPEC_FOR`, `_REPAIRS`, `BUILDS` and `SPEC_FILE` over bodies: closing references, sub-issues,
  `item` and `read` keys; `TITLE_CLOSER` stays as `pr_gate.py`'s read of the title as the squash
  commit it becomes (D-79, D-96), and triage reads no title as a link
- intake's `ACCEPT_WORD`, `DECLINE`, `RELAYED_DECLINE`, `HOLD`, `HOLD_DATE`, `ANSWER_BY`,
  `PROPOSE`, `GOAL_CHECK`, and the plan body's parse in `intake.plan_state`: `read answer=`,
  `plan work=`, `plan-outcome goal_check=`
- `pr_gate.APPROVAL_ASK` and `_VERDICT_GOALS`: `needs-decision asks= spec=`, `verdict serves=`
- every regex over a marker in the readers (the about 90 named in the Problem): `marker_text.parse`

**Which option an answer takes.** `shipmill decision ask` writes the recommended option first
(`asking.py`, S-055-19), so a question's option 1 is its recommended one. The retro's counts
(specs 058, 124) take an answer's option from its `relay option=` or its reading's `read
question= option=`, and `own=yes` as no option: option 1 is the recommended option, any other
is `other`. A session no longer edits the zone line to `answer=recommended|other` when it takes
up an answer (spec 030, `needs-decision.md`): that edit is a hand-written marker (S-160-5), and
the relay or the reading already says what was taken. `needs-decision answer=` stays in the
registry, which only grows, but nothing writes it, since nothing is migrated (section 6); where a
question carries it the retro reads it as it read the zone line's `answer=`, as stated, counted
answered and left out of the wait sample (S-124).

What stays: a reader still reads the repo's files (the direction, specs, the changelog,
workflows), which are code under review, not prose on an item; a commit's trailers, which are
git's grammar; and a branch's name. Writers that act on a text's content, such as intake filing a
plan's Work items from its body or a session quoting a comment, read the text as an agent does;
they are not state readers.

Shipmill's own text on a pull request stays text for good (shipmill/shipmill#2983, amended in #3515):
its `## Plan` section and `Serves:` line (spec 024), a verdict's `Files:` line (D-177), the spec paths
it names (`spec_files`), and a revert's `Reverts #N` line. A person writes and edits these lines and a
reviewer reads them, so a marker would be a second copy that can disagree with the first. The merge
gate, `pr open`, `revert open` and `triage verdict` read them by one module each: a plan by
`domain.items.pull_plan`, allowed files by `domain.items.allowed_files`, both outside a fence as
CommonMark reads it. `ItemFacts` carries no goal (S-160-18), so `items show` names a pull request's
goal only from its markers and readings, not its `Serves:` line, which only the deciding readers above
read (amended in #2960). `plans.py` finds a plan's filed items by the sub-issue relation, not by
searching for the `plan-item` marker's text.

Amended in #2960: a reader may also keep reading words shipmill writes itself where D-62 says
shipmill wrote them, the pair on a signed text (the codec's check) and the App as the author
where a `--bot-login` names it (without one, a trusted author, D-29), as the four readers above keep shipmill's own text: the options
of shipmill's own needs-decision question, from which intake takes an accept's goal
(`option_texts`, the question `is_question` finds by the App); its question's `Asked for:` lines,
which tell a repeat (`asked_for`, D-182, through `own_question`); the `Still missing:` list of
its plan's outcome comment (`still_missing`, the comment `plan_outcome` finds by the App); and
the `## Cleanup` section of its project's check issue (`cleanup_note`, through `cleanup_of`, which
reads none on a check issue another login opened). The retro's review report still shows a
review's words under its author's login and the ids they cite (`cleaned`); it decides no state.
One reader of a person's prose stays until a reading replaces it: `pr_gate.py`'s `spec_allowed`
reads the spec paths a trusted author's issue body names, unedited since the pull request opened
(S-122-7, D-139); a `read builds=<path>` reading of that body, and the `item builds=` key already
in shipmill's own build issue, replace it (#3039).

Amended in #3039: that reader is gone. `spec_allowed` reads the spec an issue builds from the
`item builds=` pair opening shipmill's own body or the `read builds=<path>` reading bound to a
person's, and the `read` kind gains `builds=<path>` for it: what a person's issue body says it
builds part of, a spec file.

`PLAN_MALFORMED` is retired: a plan's Work items are checked when its pair is rendered, and a
`plan` marker that doesn't parse is `MARKER_MALFORMED` (section 3). So is `CHECK_AFTER_UNREADABLE`:
a `check` pair whose time doesn't parse, or state=after with none, is `MARKER_MALFORMED`. And
`area_record`'s fail-fast on a line opening `<!-- shipmill:incident ` goes: an incident line that
doesn't parse is `MARKER_MALFORMED`, and a legacy one is unread.

`UNFILLED` and `MALFORMED_DEPENDS` are retired too: with no `Depends on` line read, no
`#{Bk}` placeholder is left unfilled and no line is malformed, so neither state is read. This
spec retires them; spec 127's rows for them, and their parsers, go in part 3e-3 (section 8).

`findings` and `writer` count only among a review record's opening pairs (`marker_text.opening`),
as the record's first pair, `review`, does.

**Dependencies, parents and closers.** GitHub's blocked-by relation holds issues alone, so a
pull request's dependency is a `read depends=` reading of its body, or, on shipmill's own pull
request, a `waits-on` pair (`shipmill wait`); `pr_gate.py`'s and `pull_facts`' `Depends on`
readers retire then, in part 3e-2e. An issue's parent is its sub-issue relation, or, on a
person's issue, a reading's `part_of=`; shipmill's own `Part of #N` is the `item part_of=` pair
the filing command writes (section 2), and a person's `Part of #N` line with no reading links
nothing. An issue's dependency is its blocked-by relation; where the forge can't hold one (it
refused the relation, as `chains.py link`'s `text only:` reports, or the issue waits on a pull
request), `chains.py link` records it in place of spec 126's `Depends on` line (W1) where only
shipmill writes and no person's edit unbinds it: on shipmill's own issue, the `item depends=<refs>`
pair in its body; on a person's issue, whose body its author can edit and whose pairs count for
nothing (section 1, D-62), a `waits-on item=<ref>` comment by the App, one per ref, the hold source
`shipmill wait` writes (section 3). `unlink` removes the ref from the pair, or deletes the App's
`waits-on` comment for it. The `text-wait` label stays the list read's flag, set and cleared by
the same code, and now marks an issue with such a record naming a ref no relation records;
`chains.py show`, `walk`, the list read (S-126-11) and `doctor` read the pair and the App's
`waits-on` comments in place of the line. `shipmill link --migrate`, which moved
W1 lines to relations, retires with no replacement, since nothing is migrated (section 6, D-199);
a person's `Depends on #N` line with no reading links nothing. While a pull request is open, it links an issue only by GitHub's closing reference
(`willCloseTarget`, `closingIssuesReferences`): a closing keyword in its title, or one in its body
that GitHub doesn't link, links nothing in triage's reading. A title's keyword still closes the
issue on a squash merge, since the title becomes the commit's subject (D-96), so `pr_gate.py`
keeps reading the title through `TITLE_CLOSER` as the commit it becomes, and refuses one that
would close an issue its check or its `Part of` still holds (D-76, D-79). S-160-23 names this.

**Lookups that found a legacy marker.** With no legacy reader, a lookup that found shipmill's own
issue by its legacy marker finds none. For `upgrade`, `permission` and `direction`, an issue with
the kind's label by the App or github-actions[bot] and no pair of the kind counts as existing and
unread, with no parse: no second issue is filed and a decline it records is kept. A pool record,
a base-red ask and a rule proposal in a legacy form are not found, and the duplicate each files
once is accepted. An open incident in a legacy form is not found either: the release notes say to
close open incidents before upgrading, and `shipmill watch` and `doctor` warn of an open issue
with the incident label and no `incident` pair. A lane or deploy proposal is found by its
`propose` marker line, which the grammar spells byte for byte as before (one key), so an open
proposal in a legacy form is still found and rewritten in place, no duplicate opened; until its
next run rewrites it, a legacy deploy proposal names no tag to `--approve`, and a legacy lane
proposal names none to `close_released`, which closes it as one that proposed another version.

With every reader on markers, `#2947`'s last difference closes: `intake.plan_state`'s
`PLAN_OPEN` comes from the `plan` marker's `work`, the `plan-revised` markers, the `read
answer=` readings and the clock, all facts the cache holds, so `model.derive` gives `PLAN_OPEN`
and `PLAN_OVERDUE` as `status --item` does.

### 5. The cache stores markers, not a field per kind

`model.Remark` keeps a comment's native facts alone: its `databaseId`, author, association,
`createdAt`, `lastEditedAt`, and its markers (`marks: tuple[Marker, ...]`, and its `malformed`
lines). Its per-kind fields (`mark`, `verdict`, `decision`, `handoff`, `holds`, `relay`,
`reverted`, `done`, `check`) go, with `model.CommentMark` and the payload types (`TriageVerdict`,
`RevisitLine`, `CheckMark`, `DecisionNote`, `HandOff`, `RelayMark`, `RevertMark`), whose readers
read a kind's keys instead. `model.ItemFacts` keeps its native fields and gains `body:
TextFacts` (the body's author, `createdAt`, `lastEditedAt`, marks and malformed lines); its
text-derived fields (`goal`, `upgrade`, `depends`, `check`, `builds`, `evidence`) go, read from
the body's markers and readings. Which marker counts (the newest, the first after a question, one
by the App) stays the reader's rule (D-16).

`items-v<N>.db` gains two tables, filled and read by the codec in `src/shipmill/item_cache.py`
alone:

- `texts (item, text, author, association, at, edited, shipmill, asks)`: one row per body and
  comment, its native facts, `text` its `databaseId` or `body`, `shipmill` whether section 1 counts
  it as shipmill's own, `asks` a hash of each ask its question names (S-160-18, amended in #3514)
- `marks (item, text, line, kind, keys, author, at, head)`: one row per marker, `keys` its keys
  as written (a JSON object of strings), `author` and `at` its text's, `head` whether it was its
  text's first line, which says what the comment is; malformed lines are rows of kind
  `malformed` holding the line's number and why, never the line

Values are typed on read through `model.MARKS`, so adding a kind or a key to the registry
changes no column and raises no schema: a row written before the addition decodes after it, and
a kind the reader's registry doesn't know decodes as `unknown`. The schema is raised (S-158-4)
when `ItemFacts`, `Remark`, `TextFacts` or a table's columns change, and once by this build.

### 6. No migration, and no legacy reader

shipmill keeps no backward compatibility with the old spellings and conventions, and migrates
nothing: no release's `marker_text.parse` reads a legacy spelling, no reader falls back to prose,
and no command edits the old lines into the grammar. The maintainer chose this on 2026-12-16
(shipmill/shipmill#2961, D-199), replacing the one-time migration this section first planned.

**A legacy text holds no marker, and its item is held until triage reads it again.** A legacy
text is a text of shipmill's own (section 1) whose `agent` marker has no visible line right above
it, created and last edited before `model.LEGACY_CUTOFF`, 2026-12-17T15:18:24Z: the latest of
the upload of the first release that ships part 4, the change that stops an older shipmill
writing in this repo, and the App's newest text of that shape (D-206; unset until then, when
every text of that shape was legacy, D-204), and, where the App is set, written by the App. Every reader reads it as holding no marker and no
malformed line, whatever its other lines spell; it stays shipmill's own, so it is not prose and is
owed no reading. Any other text of that shape (one created or edited on or after the cutoff, a
bare `agent` marker a person added, a writer that dropped the visible line) is malformed:
`MARKER_MALFORMED`, as section 3 says. In a text whose `agent` marker stands under its visible line,
a line that opens `<!-- shipmill` and breaks the grammar is malformed too, a legacy spelling
included. Wording such as `Triage:` or `Decision by` is visible text no reader reads in either.

Reading a legacy text as nothing must not fail open, since a hold that stood in it would lapse
unseen: a legacy decision's veto window, a legacy verdict's allowed files (spec 085), a legacy
`## Check` (D-79), a legacy question's wait. So:

- An open item with a legacy text has the triage state `LEGACY`, held by the agent, naming each
  legacy text. It ranks with `UNREAD`, the gate hands the item to the triage skill of its kind,
  and while it stands no lifecycle move closes, merges, lands or files the item. It lifts once a
  text of shipmill's own in the grammar, created after the item's newest legacy text, carries the
  triage marker of its kind: `verdict` on an issue, `review` on a pull request. Triage writes it
  after reading the item afresh, asking again where a legacy question stood
- `pr_gate.py` holds a pull request that closes, or is `Part of`, an issue in `LEGACY`, naming the
  issue, as it holds one whose issue is `UNREAD`
- `veto.windows` reads an item labelled `decided` that holds a legacy text as holding a window open
  until `model.LEGACY_CUTOFF` plus `veto.LONGEST` (168 hours, veto_hours' ceiling; with no end while
  the cutoff was unset), so a trusted
  veto recorded as `read veto=yes` within it counts as it did against the legacy decision

A trusted person's text is owed a reading as any other (section 3), whatever it says, and a body's
`Depends on` or `Part of` line becomes a relation only through that reading.

Today's parsers of the legacy spellings and the prose conventions (section 4) are deleted, not
kept: no module defines them, and no reader stops on a repo that holds only legacy lines.

### 7. Placement and decisions

The marker kinds, their keys as value objects, who may write each and what each means are seen
by every writer, every reader and the cache, so by D-195 they are the model's:
`model.Marker`, `model.MarkKind`, `model.MARKS`, `model.Malformed` and `model.TextFacts` in
`src/shipmill/model.py`, and every kind is listed in the Foundation (`docs/foundation.md`, a
"Markers" section generated from `model.MARKS`: kind, keys, writers, meaning) and in
`docs/domain-inventory.md`'s Part 1. The text grammar, rendering a marker and its visible line
and parsing them back, is seen only through its two functions, so it is a codec in an adapter,
`src/shipmill/marker_text.py`, as `src/shipmill/item_cache.py` holds the facts codec: it holds
no rule, and every template and key type it uses comes from `model.MARKS`. The readings command is an operation
(`src/shipmill/operations.py`), with `Done.touched` (S-158-23).

Two decisions record the rules:

- D-197 refines D-193 and S-158-2: shipmill's machine markers are not text. The cache holds a
  marker as its kind and typed keys, in one table, and still holds no body's or comment's text
- D-198: a person's prose is read once by the triage agent, which records its reading as a
  marker bound to the text's id and edited time; the deterministic readers read only markers and
  native fields, and a text owed a reading holds its item as `UNREAD`

### 8. The build

Four pull requests under shipmill/shipmill#2952. The first is dormant, nothing calls it, and may
ship in any release. The other three switch the writers, the readers and the data together, so
they ship in one release: they are stacked and land back to back while a `shipmill-hold` issue
holds every lane (D-8), opened before the second lands and closed after the fourth, so no
release carries the new writers without the readers, or the readers with the legacy parsers
still beside them.

1. The registry and the codec: `model.MARKS`, `src/shipmill/marker_text.py` with
   `marker_text.parse` and `marker_text.render`, the visible line, and the Foundation's "Markers"
   list. S-160-1, S-160-3, S-160-4, S-160-6, S-160-8, S-160-9
2. Reading once, dormant: the `read` and `readings` kinds, the readings comment,
   `shipmill readings record` and `show`, the rule that gives `UNREAD` and `MARKER_MALFORMED`
   from an item's texts and readings as a function of the model with fixture tests of its own,
   not yet wired into the triage read, and the triage and intake skills' read-once steps.
   S-160-10, S-160-11, S-160-12, S-160-14, S-160-15, S-160-16, S-160-17
3. The writers, the readers and the cache: every writer on `marker_text.render` together with
   its reader, since a writer switched without its reader breaks every round trip; the `texts`
   and `marks` tables, the slimmed `Remark` and `ItemFacts`, and every deterministic reader on
   markers and native fields alone, `PLAN_OPEN` included; `UNREAD` and `MARKER_MALFORMED` wired
   into the triage read, the gate's hands and `pr_gate.py`, with the triage read's fixtures
   rewritten with markers and readings, since wired alone it reads every fixture with a
   maintainer's comment as `UNREAD`. The `status` kind moves in part 3d's last pull
   request, landed back to back with the retirement of `hold_refs`, so a legacy status comment's
   progress prose is never read as a hold. Part 3e ends it: 3e-2e retires `pr_gate.py`'s and
   `pull_facts`' `Depends on` readers, a pull request's dependency read from `read depends=` or
   its `waits-on` pair, and 3e-3 deletes the legacy parsers with spec 127's `UNFILLED` and
   `MALFORMED_DEPENDS` rows and their parsers (`STRICT_DEPENDS`, `PLACEHOLDER`). S-160-2,
   S-160-7, S-160-13, S-160-18 to S-160-25, S-160-31, S-160-32
4. The end of the legacy paths: every parser of a legacy spelling or a prose convention that
   part 3 leaves deleted, the legacy text read as holding no marker with `LEGACY` holding its item
   (section 6), and S-160-5's AST check. No migration (D-199). S-160-5, S-160-29, S-160-30,
   S-160-33, S-160-34, S-160-35, S-160-36

## Acceptance criteria

The grammar and the registry:

- S-160-1: `marker_text.parse` reads every line `<!-- shipmill:<kind>( <key>=<value>)* -->` whose
  kind and keys `model.MARKS` lists into a `model.Marker` with typed values, and gives a
  `model.Malformed` naming the line and why for a positional token, a repeated key, a missing
  required key, a value its type refuses, an unescaped space or `>`, text before or after the
  marker, or a `shipmill-` or `shipmill:<kind>:` spelling
- S-160-2: a kind or a key the registry doesn't know is read as `unknown`, not malformed, and
  `items show` names it on the item
- S-160-3: `marker_text.render` refuses a kind, key or value the registry doesn't allow, and for
  every kind and a generated set of values per key type, `marker_text.parse(marker_text.render(...))` gives back
  the same kind and keys
- S-160-4: every kind and key of section 2's table is in `model.MARKS`, and a test fails when a
  key's type or a kind's required keys change, so the registry only grows
- S-160-5: an AST check finds no module but `src/shipmill/marker_text.py` defining a regex or a string constant that
  matches `<!-- shipmill`, and no call writing a marker line but through `marker_text.render` (the
  `labels` and `cut` file markers excepted)
- S-160-6: a line in the grammar inside a comment without the agent marker, or, where the App is
  set, by another author, is no marker: `marker_text.parse` over that comment's facts gives none, and
  the comment is a person's text
- S-160-7: `marker_text.parse` reads no legacy spelling: in a text whose `agent` marker stands
  under its visible line, each of section 2's left column that
  opens `<!-- shipmill` gives a `model.Malformed` and no marker, a legacy wording such as
  `Triage:` or `Decision by` gives nothing, and every writer writes only the grammar

- S-160-8: `marker_text.render` returns, for every kind, a visible line rendered from the
  marker's keys by the registry's template and placed right above the marker line; parsing a
  shipmill text whose marker has no visible line above it, or one that differs from the
  rendering of its keys (a fixture with `holds=#12` under "Read as: holds on #13"), gives a
  `model.Malformed` and no marker
- S-160-9: `model.MARKS` declares, for every kind, its keys as value objects, its writers, its
  meaning and its visible template, and `src/shipmill/marker_text.py` holds no kind, key or
  template of its own; a test finds `docs/foundation.md`'s "Markers" list naming exactly the
  kinds, keys, writers and meanings of `model.MARKS`, and fails when either changes alone

Reading once:

- S-160-10: `shipmill readings record N --of ID --edited T key=value...` writes one
  `<!-- shipmill:read of=ID edited=T v=.. ... -->` line and its visible line into the item's one
  readings comment by the App, replacing a line of the same `of`, dropping lines of deleted
  comments, refusing a key the registry doesn't allow for `read`, and settling the item's cache
  row through the shared path
- S-160-11: on fixture items, a trusted person's comment or body with no reading, or with a reading
  of another edited time, gives the item the triage state `UNREAD`, held by the agent, naming each
  unread text; so does an issue's assignee's comment after the newest hand-off, trusted or not
  (S-017-12's done report), whose reading counts for `done=yes` alone when the assignee is
  untrusted; any other outsider's text, another bot's text and shipmill's own text
  give no `UNREAD`
- S-160-12: a reading of an older `v` than the reader's registry asks for is owed again, and a
  reading whose comment is gone counts for nothing
- S-160-13: while an item is `UNREAD`, the gate hands it to the triage skill of its kind and no
  lifecycle move closes, merges, lands or files it: a fixture pull request ready to merge with an
  unread maintainer's comment is not merged
- S-160-14: a malformed line of shipmill's own gives the item `MARKER_MALFORMED`, held by the
  agent, naming the line's number and why, and the marker counts as absent
- S-160-15: recording a second reading of the same text replaces the first, and the item's state
  follows the new reading on the next derive with no other change
- S-160-16: `shipmill readings show N` prints each owed text of N with its reading's keys or
  `unread`, and `--json` carries the same
- S-160-17: `skills/github-issue-triage/`, `skills/github-pr-triage/` and `skills/product-intake/`
  each say to read every unread text once and record it with `shipmill readings record`, with
  the keys of section 3's table, and their eval or script tests check a session's comment
  carries the `verdict` marker beside its `Triage:` text

The readers and the cache:

- S-160-18: `model.Remark` has exactly the native fields and `marks`, `malformed`, `agent`
  (whether the text is shipmill's own by D-62, judged once when it is read, amended in #2960) and
  `asks` (a hash of each `Asked for:` line of a needs-decision question, never its words, filled only where the text is
  shipmill's own by D-62 and its author is trusted by D-16 or is the App, empty on any other text;
  amended in #3514 for S-171-46), and
  `model.ItemFacts` has `body` and none of `goal`, `upgrade`, `depends`, `check`, `builds` and
  `evidence`; `model.CommentMark`, `TriageVerdict`, `RevisitLine`, `CheckMark`, `DecisionNote`,
  `HandOff`, `RelayMark`, `RevertMark` and `DependsLines` are gone
- S-160-19: `items-v<N>.db` has the tables `texts` and `marks`, and on the S-149-3 fixture and a
  fixture repo's open items the round trip through the rows gives back equal `model.ItemFacts`
- S-160-20: a row written by a reader whose registry lacks a kind decodes in a reader whose
  registry has it, with no schema raise, and a kind added to `model.MARKS` fails no schema test
- S-160-21: an AST check over `state/triage.py`, `model.py`, `items_show.py`, `listing.py`,
  `gate.py`, `scripts/pr_gate.py`'s state functions, `state/intake.py`'s plan state, `veto.py`
  and `scripts/retro.py`'s counts finds every read of a comment's or body's `body` passed only to
  `marker_text.parse`, and none of the regexes section 4 retires defined in them. Amended in
  #2960: or passed to a reader section 4 keeps, which the check names with its reason
- S-160-22: on the fixtures of the triage read's tests rewritten with markers and readings in
  place of prose, every triage state, holder and chain is the one the prose fixtures gave
  before the build
- S-160-23: a hold, a dependency and a parent come from the `waits-on` marker, `read holds=`,
  `read depends=`, `read part_of=`, `item part_of=`, blocked-by and sub-issue relations alone: a
  fixture comment "waits on #12" with no reading holds nothing and makes the item `UNREAD`, and
  the same comment with `read holds=#12` holds it on #12; a pull request's dependency is its
  body's `read depends=` or its `waits-on` pair, an issue's parent its sub-issue relation or, on a
  person's issue, `read part_of=`, and an open pull request links an issue only by GitHub's
  closing reference, so a `Depends on #N` or `Part of #N` line with no reading and a `Fixes #N` in
  a pull request's title link nothing in triage's reading, and no item reads `UNFILLED` or
  `MALFORMED_DEPENDS`; an issue the forge can't link waits on the `item depends=` pair in
  shipmill's own issue's body, or on the App's `waits-on item=` comment on a person's issue (a
  person's issue with the pair pasted in its body holds nothing), which `chains.py link` writes and
  `text-wait` flags, and `shipmill link --migrate` is gone; `pr_gate.py` still reads a title's closing keyword as the squash commit it
  becomes (D-96) and holds one that would close an issue its check or `Part of` holds (D-76, D-79)
- S-160-24: a relay is counted from its `relay` marker alone: its `option`, `own`, `veto` and
  `refused` keys give `pr_gate.py`'s answer and refusal. Amended in #2960: `parse_relay` is gone,
  since no reader and no writer called it; the relaying command checks its own input
  (`answer.accept_problem`, `answer.hold_reads`)
- S-160-25: on the plan fixture of #2947 (open, revised, rechecked and overdue plans, shaped like
  the plans of #2947's report), `model.derive` gives `PLAN_OPEN` and `PLAN_OVERDUE` from the `plan`,
  `plan-revised` and `plan-recheck` markers and `read answer=` readings, equal to
  `intake.plan_state`'s rows on the same items, and `items show --compare` reports `same` for it;
  a held plan and one whose goal the direction dropped, which need the direction's goals and the
  release tags in `model.derive`'s context, are a follow-up. Amended in #3048 (D-205): `items show --compare`
  went with `status --item`; `items show`'s reading carries the plan's state and row

No legacy reader:

- S-160-26: dropped in #2961, see D-199, with the migration it checked
- S-160-27: dropped in #2961, see D-199, with the migration it checked
- S-160-28: dropped in #2961, see D-199, with the migration it checked
- S-160-29: on a fixture repo whose items hold shipmill's legacy texts (each of section 2's left
  column under a bare `agent` marker, by the App, before `model.LEGACY_CUTOFF`) and none in the
  grammar, the triage read, `items show`, the gate's walk and `pr_gate.py` each run to the end
  without an error, find no marker and no malformed line in those texts, owe them no reading, and
  give each open item `LEGACY`, held by the agent, naming each legacy text
- S-160-30: an AST check over `src/shipmill/` finds none of the parsers section 4 retires
  defined in any module, and no command that edits a legacy line into the grammar

The answers and notes:

- S-160-31: each row of section 2's "Relayed answers" table, run as its command on a fixture
  item, writes one `relay` marker with exactly the keys the row names and no answer line, and
  intake's plan, project and opportunity states read from it give the same state, `until` and
  reason the legacy relay gave; a relay of a plan's answer carries no `question`, and
  `shipmill decision answer` writes none without one
- S-160-32: `shipmill decision note --text <t> --until <u>` writes `decision-note choice=<t>
  until=<u>` with its visible line, and the triage row's `decided` gives the same `by`, `choice`,
  `until` and `at` it gave from the legacy note; the retro's counts on a fixture of zoned
  questions answered by relays of option 1, option 2 and `own`, and a question marker with
  `answer=recommended`, give the recommended, answered and stated counts the legacy zone lines
  gave, and no writer or skill edits a question's marker after posting it

The legacy text:

- S-160-33: while an item is `LEGACY`, the gate hands it to the triage skill of its kind and no
  lifecycle move closes, merges, lands or files it: a fixture pull request ready to merge with a
  legacy review comment is not merged; a `verdict` pair on the issue, or a `review` pair on the
  pull request, created after its newest legacy text lifts it, and one created before does not
- S-160-34: `pr_gate.py` holds a fixture pull request that closes, or is `Part of`, a `LEGACY`
  issue (a legacy `Triage: **implement**` verdict with a `Files:` line, a legacy `## Check`, a
  legacy needs-decision question), naming the issue, and lets it go once the issue's `LEGACY`
  lifts
- S-160-35: on a fixture item labelled `decided` whose decision stands in a legacy text, a trusted
  `read veto=yes` reading of a comment before `model.LEGACY_CUTOFF` plus 168 hours counts as a
  veto in `veto.windows`, and one after it does not; while the cutoff is unset (D-204), every
  such veto counts
- S-160-36: `model.LEGACY_CUTOFF` is 2026-12-17T15:18:24Z (D-206), no earlier than the App's
  newest text with a bare `agent` marker; unset, every text of shipmill's own with a bare `agent`
  marker is legacy (D-204); with it set,
  a text with a bare `agent` marker created or edited on or after `model.LEGACY_CUTOFF`, or, where the App is set, written by another author at any time, is no
  legacy text: it gives its item `MARKER_MALFORMED` (or, by another author, is a person's prose
  owed a reading), never `LEGACY`

## Out of scope

- The `labels` markers in documentation files and the `cut` line in truncated text: file and
  output markers, not facts on an item; they keep their forms
- The pool review's `<!-- pool:{json} -->` data lines on its record and run comments: the App's
  own data, which open no `<!-- shipmill` and keep their form
- Reading the repo's files (the direction, specs, changelog, workflows) and commit trailers:
  they are code under review or git's grammar, not prose on an item
- The walk's and `status --item`'s internal note strings that `item_links.py` and
  `item_records.py` parse (`PARENT_OF`, `WAITS_ON_IT`, `note_waits`): shipmill's own records, not
  GitHub's; they become typed fields when `status --item` moves onto the cache (spec 158,
  section 7)
- Which agent model reads prose, and how its readings are evaluated: the triage skills' evals
- shipmill/shipmill#2950's per-kind plan fields: replaced by this spec's `plan` marker and plan
  readings, and closed unmerged

## Decisions relied on

- D-8
- D-16
- D-29
- D-62
- D-69
- D-228
- D-193
- D-195
- D-196
- D-197
- D-198
- D-199

## Issues

- shipmill/shipmill#2958: S-160-1, S-160-3, S-160-4, S-160-6, S-160-8, S-160-9
- shipmill/shipmill#2959: S-160-10, S-160-11, S-160-12, S-160-14, S-160-15, S-160-16, S-160-17
- shipmill/shipmill#2960: S-160-2, S-160-7, S-160-13, S-160-18, S-160-19, S-160-20, S-160-21, S-160-22, S-160-23, S-160-24, S-160-25, S-160-31, S-160-32
- shipmill/shipmill#2961: S-160-5, S-160-29, S-160-30, S-160-33, S-160-34, S-160-35, S-160-36

## Verification

Checked on main at 331b6953, where #3042 landed part 4, the last of the four build issues.
`specs.py coverage --spec 160` names at least one test for every criterion but the three
dropped ones, and the 815 tests matching `s160` pass. Beyond the tests: the registry and the
retired names were read from the package in a Python session, `shipmill marker render`,
`shipmill readings` and `shipmill link` were run, and one ad hoc fixture put every legacy spelling
of section 2's left column on one issue.

- S-160-1: `test_s160_marker_text.py`'s `test_s160_1_*` read every kind into typed values and give a `Malformed` naming the line and why for each listed break; `marker render check state=after` with no `after` is refused and the parse of such a line is malformed (`test_s160_1_a_check_after_without_its_time_*`); holds
- S-160-2: an unknown kind or key decodes as unknown, not malformed, and `items_show.unknown` names it on the App's text alone (`test_s160_2_*` in `test_s160_cache_marks.py` and `test_s160_prose_readers.py`); holds
- S-160-3: `marker render` refuses a kind a session may not write, a rule it breaks (`check state=after` without `after`) and a spec-for or verdict by hand, and prints a pair that reads back (`check state=after after=...` gave `Check after 2026-12-20 10:00.` over its line); the generated round trip over every kind is `test_s160_3_parse_gives_back_what_render_writes`; holds
- S-160-4: `model.MARKS` holds the 44 kinds, every kind of section 2's table plus `read` and `readings`, and the keys of `relay`, `item`, `verdict`, `read`, `needs-decision`, `incident`, `check`, `handoff`, `waits-on` and `decided` read from it match the table; `test_s160_4_the_registry_only_grows` pins types and required keys; holds
- S-160-5: `test_s160_5_no_module_but_marker_text_spells_a_marker_line` walks every module's AST and finds no string spelling `<!--` with `shipmill` outside `marker_text.py`, save the `labels` and `cut` file markers; a grep of `src` finds the rest only in docstrings and comments, and the planted-string test shows the check catches one; holds
- S-160-6: a pair in a comment without the agent marker, or by another author where the App is set, gives no marker (`test_s160_6_*`); holds
- S-160-7: each legacy spelling of section 2 under a visible agent line parses malformed and gives no marker, and `Triage:` or `Decision by` wording gives nothing (`test_s160_7_*`, 55 tests); writers on the grammar alone is S-160-5's check; holds
- S-160-8: every kind renders its visible line from its keys above the marker line, and a missing or differing visible line (`holds=#12` under "holds on #13") is malformed (`test_s160_8_*`); holds
- S-160-9: `docs/foundation.md` has its "Markers" section, and `test_s160_9_the_foundation_lists_exactly_the_registry` and `test_s160_9_the_codec_holds_no_kind_key_or_template` hold the list and the codec to `model.MARKS`; holds
- S-160-10: `shipmill readings record --help` takes the number, `--of`, `--edited` and `KEY=VALUE`, and `test_s160_10_*` check the one readings comment by the App, the replaced and dropped lines, the refused key and the cache row settled; holds
- S-160-11: a trusted person's unread or re-edited text, and an assignee's comment after the hand-off, give `UNREAD` naming each text, an untrusted assignee's reading counts for `done=yes` alone, and an outsider's, another bot's and shipmill's own text give none (`test_s160_11_*`); holds
- S-160-12: a reading of an older `v` is owed again and one whose comment is gone counts for nothing (`test_s160_12_*`); holds
- S-160-13: the walk hands `MARKER_MALFORMED`, `UNREAD` and `LEGACY` first in tier 6, and a ready pull request with an unread maintainer's comment, or whose issue has one, is not merged (`test_s160_13_*`); holds
- S-160-14: a malformed line of shipmill's own gives `MARKER_MALFORMED` naming its line and why, held by the agent, the marker absent, and a person can't make an item malformed (`test_s160_14_*`); holds
- S-160-15: a second reading of the same text replaces the first and the rule follows it (`test_s160_15_*`); holds
- S-160-16: `shipmill readings show --help` takes the number and `--json`, and `test_s160_16_*` check each owed text printed with its keys or `unread`, the same in JSON; holds
- S-160-17: `readings record` is named in the SKILL.md of github-issue-triage (with `references/read-once.md`), github-pr-triage and product-intake, and `test_s160_17_*` check the steps, the keys of section 3's table, and an implement verdict carrying the `verdict` pair beside its `Triage:` text; holds
- S-160-18: read from the package, `model.Remark`'s fields are `author`, `at`, `agent`, `id`, `edited`, `marks`, `malformed`, `asks`, `model.ItemFacts` has `body` and none of `goal`, `upgrade`, `depends`, `check`, `builds`, `evidence`, and none of the nine retired types is defined in `model`; holds
- S-160-19: `store/cache.py` creates the `texts` and `marks` tables, and the S-149-3 fixture and a fixture repo's open items round trip to equal facts (`test_s160_19_*`); holds
- S-160-20: a row written without a kind decodes in a registry that has it, and the schema names no kind (`test_s160_20_*`); holds
- S-160-21: the AST checks of `test_s160_21_*` over the named readers find every `body` read passed to `marker_text.parse` or to a kept reader named with its reason, and none of section 4's retired regexes; holds
- S-160-22: the triage read's fixtures rewritten with markers and readings give the states the prose fixtures gave (`test_s160_22_*`), and the triage read's, `pr_gate.py`'s and spec 158's rule tests, their fixtures on markers and readings, pass (1333 tests); holds
- S-160-23: `hold_refs` reads only the `waits-on` pair and `read holds=` (read in `state/triage.py`), `shipmill link --help` has no `--migrate`, no `UNFILLED`, `MALFORMED_DEPENDS` or `parse_relay` name is left in `src`, and `test_s160_23_*` (61 tests) cover the unread "waits on #12", the reading that holds it, the `item depends=` pair and the App's `waits-on` comment, a pasted pair holding nothing, and `pr_gate.py`'s title closer; holds
- S-160-24: `pr_gate.py`'s answer and refusal come from the `relay` marker, a legacy relay is no answer, and `parse_relay` has no definition or caller in the package (`test_s160_24_*`); holds
- S-160-25: `model.derive` gives `PLAN_OPEN` and `PLAN_OVERDUE` equal to `intake.plan_state` on #2947's plan fixture, and `items show --compare` reports `same` (`test_s160_25_*`); holds; its `--compare` part dropped in #3048, see D-205: `test_s160_25_*` read the plan's state and row from `items show`'s reading
- S-160-26: dropped in #2961, see D-199
- S-160-27: dropped in #2961, see D-199
- S-160-28: dropped in #2961, see D-199
- S-160-29: an ad hoc fixture put all 42 legacy spellings of section 2's left column, each under a bare agent line by the App, on one issue: `readings.item_texts` read every one as legacy with no marker and no malformed line, so none is owed a reading, the triage read gave `LEGACY` held by the agent naming all 42 comments, and `items_show.unknown` and `facts_record` ran to the end; `test_s160_29_*` and `test_s160_34_*` cover the walk's tier and `pr_gate.py` on legacy texts; holds
- S-160-30: `test_s160_30_*` find none of section 4's retired regexes and no `parse_relay`, `item_marker` or `migrate` defined in `src`, no `legacy_marks.py`, and no migrate command in `cli.py`; holds
- S-160-31: each row of the Relayed answers table run as its command writes one `relay` with exactly its keys, and intake's states read from it as before (`test_s160_31_*`, 20 tests); holds
- S-160-32: `decision note` writes `decision-note choice= until=` with its visible line, the triage row's `decided` reads the same, and the retro's counts on the zoned-question fixture match (`test_s160_32_*`); holds
- S-160-33: `LEGACY` holds the item until a newer `verdict` pair (issue) or `review` record (pull request) lifts it, an older one does not, and a ready pull request with a legacy review comment is not merged (`test_s160_33_*`); holds
- S-160-34: `pr_gate.py` prints `#7 BLOCKED` with `#12: legacy: ` for a pull request closing a legacy issue, and `#7 READY` once a newer verdict lifts it (`test_s160_34_*`); holds
- S-160-35: a `read veto=yes` reading before the cutoff plus 168 hours counts and one after does not, `veto.LEGACY_UNTIL` is the cutoff plus 168 hours, and with no end (None) every such veto counts (`test_s160_35_*`); holds
- S-160-36: `src/shipmill/model.py` sets `LEGACY_CUTOFF` to 2026-12-17T15:18:24Z (#3044, D-206): v0.337.0 is the first tag that contains 331b6953 (its last file uploaded 13:49:11.968Z), #3055 merged at 15:18:24Z, and a scan of the App's comments, bodies and reviews since 13:49Z found the newest bare-agent text at 15:11:37Z; `is_legacy` with a set cutoff gives `MARKER_MALFORMED` on or after it and a person's text by another author (`test_s160_36_*`); holds
