# S-150: Asking, deciding, and the allowing verdict as operations, so shipmill gh parses no write's body

status: built
serves: G-23

## Problem

shipmill/shipmill#2731, a later slice of spec 143 (shipmill/shipmill#2727). Spec 143 moved the
relay family behind operations, and spec 147 moves progress and waits. Three acts every gate
session performs are still hand comments that `shipmill gh` (`src/shipmill/app_gh.py`,
`src/shipmill/decision_label.py`) parses after the fact, each with its own prose refusal:

- **The needs-decision question.** A session composes the marker, the zone line, the mention,
  a pull request's `CI on` and head lines, the options, and the `Asked for:` lines by hand from
  `needs-decision.md`, then adds the label in a second write. `hold_question` refuses a question
  on a pull request with no head line, `hold_zone` one with no known zone (D-130), and
  `hold_repeat_question` one that repeats an answered ask (D-182). The head and the CI state are
  copied by hand from another command's output, and the label edit is checked again by
  `hold_label`
- **The decided comment.** A `notify` decision is composed from the template, its `until`
  computed by hand from `veto_hours`, then labelled `decided` in a second write. `hold_decided`
  reads the item for a CVE or GHSA id (D-104). Nothing checks that the zone's level is `notify`
- **The allowing verdict.** A `Triage: **implement**` or `Proposed plan:` comment whose `Files:`
  line `pr_gate.py` can't read is refused by `hold_files_line` (D-177)

The one relay still written by hand, a veto after a decided marker (D-120's case), keeps
`hold_relay_question` and `hold_relay_grammar` reading relay bodies although `decision veto`
writes it. So `shipmill gh` still guesses intent from bodies, and #2727's Success ("`shipmill gh`
refuses no write by parsing its body") is not met.

## Behaviour

Adds: `decision ask`, `decision decide`, `triage verdict`, `QUESTION_BY_OPERATION`, `DECIDED_BY_OPERATION`, `VERDICT_BY_OPERATION`, `UNKNOWN_ZONE`, `ASKED_BEFORE`, `CHECKS_PENDING`, `ADVISORY`, `NOT_NOTIFY`, `FILES_UNREADABLE`, `MENTION`, `RECORD_MARKER`, `CHECKS_FAILED`, `TOO_LONG`, `LEAK`, `D-187`, `shipmill decision ask --new --question --option --recommended --zone --asked-for --details-file`, `shipmill decision decide --zone --not-taken`, `shipmill triage verdict --plan-file --serves --when`.

Every operation here is built in spec 143's shape: typed inputs, every independent rule checked
before any write and all failures reported in one refusal (S-143-4), a `Done` or a `Refused`
from `src/shipmill/operations.py`, `--json` printing its one object, and each refusal's stderr
line starting with its code without `--json`. Every code joins `Code` with its rule source in
`RULES`. `MENTION`, `TOO_LONG`, and `LEAK` are spec 147's codes with the same rule sources
(D-61, S-050-5, D-94); whichever spec builds first defines them, and the other reuses them.
Spec 147's `MARKER_IN_TEXT` (the status marker, S-090-4) is not reused: a marker line here has
its own code, `RECORD_MARKER`, so one code keeps one rule. Each operation is a
module of `src/shipmill/ops/` since spec 171. Each writes as the identity `shipmill gh`
writes as (D-54, D-65), the App where the repo sets it, through the `Hub` of
`src/shipmill/answer.py`.

The free text each operation takes (`--text`, `--details-file`, an option's words, a plan) is
checked alike before any write:

- `MENTION` (D-61): it mentions a login bare, outside a code span. The one bare mention each
  record carries is the `--to` login, which the operation writes itself
- `RECORD_MARKER` (S-150-11): one of its lines is a `<!-- shipmill... -->` marker line, so the
  text would read as another record (a question, a decided marker, a waits-on marker)
- `TOO_LONG` (S-050-5): the whole new body is over 65,536 characters
- `LEAK` (D-94): the leak check refuses it; the message names the kind of leak, never the term
  or the value

### `shipmill decision ask`: the needs-decision question

`shipmill decision ask (<n> | --new "<title>") --to <login> --question "<one sentence>"
--option "<text>" --option "<text>" [--option ...] [--recommended <k>] [--zone <id>]
[--asked-for "<line>"]... [--details-file <file>] [-R owner/name] [--dry-run] [--json]`
posts one needs-decision question and adds the `needs-decision` label, in one call:

1. **Reads.** The item (its type, state, and a pull request's head and checks), its comments,
   and the repo's config on the default branch (`[agents]` and its zones)
2. **Checks.** Before any write it refuses:
   - `UNKNOWN_ZONE` (D-130): the config has `[agents]` and `--zone` is missing or names no known
     zone (`ops.composed.ZONES`); `unknown` is a zone and passes. Without `[agents]`
     there are no zones, and a `--zone` refuses `BAD_ARGUMENTS`
   - `ASKED_BEFORE` (D-182): retro.py's `answered_before` reads this question as a repeat of an
     answered one at the same head (none on both, on an issue); the message names the earlier
     question's URL and `fix` is `pr_gate.py` run again
   - `CHECKS_PENDING` (#1028): on a pull request, a check on its head has not finished; `fix`
     is `pr_gate.py <n> --wait`
   - `CHECKS_FAILED` (#1028): on a pull request, a check on its head failed; the CI failure
     comes first (`needs-decision.md`, Asking: fix it or hand it back, and ask once the head is
     green), so `fix` names `ci-failures.md`'s path, never a question
   - `BAD_ARGUMENTS` (S-107-8): fewer than two options, a `--recommended` past the last option,
     an empty question, a question or an option over one line, both `<n>` and `--new`, or a line
     of the details or an `--asked-for` line that retro.py's `OPTION` reads as an option (a
     numbered line), which `decision answer` and the retro would count among the options
   - the free-text checks above, over the question, each option, each `--asked-for` line, and
     the details
3. **Composes** the question exactly as `needs-decision.md` (Asking) shows it, so every reader
   reads it as today:

   ```markdown
   <!-- shipmill:needs-decision -->
   <!-- shipmill:zone <id> -->
   @<login> Decision needed: <question>
   CI on <sha7>: <state>
   <!-- shipmill:head <sha> -->
   Asked for: <line>

   1. <option> (recommended)
   2. <option>

   <details>

   Reply here with a number or your own answer; shipmill takes this up on the tick after your reply.

   <!-- shipmill:agent -->
   ```

   The zone line is left out without `[agents]`. The `CI on` and head lines are a pull
   request's only: the head is the `headRefOid` the operation read, and the state is what its
   checks read, the newest run of each check (`5 checks green, 1 skipped`), never text the caller typed.
   `(recommended)` goes on option `--recommended`, 1 by default, and that option is listed first
4. **Writes** the comment, then the label. With `--new "<title>"` it files an issue instead,
   whose body is the question, with the label, for a request with no item (`needs-decision.md`,
   Gate sessions). The label edit meets `hold_label` as today, and passes by construction

`result` holds `comment` (the question's URL, or the new issue's; null on a dry run), `dry_run`,
`label_removed` (always false), `label_added`, and `head` (the pull request's head it named, null
on an issue). A label edit that fails after the question posted is `FAILED` with `written`, the
question's URL in a list; the same command run again adds the label alone (amended in #3526, see
S-171-3).

### `shipmill decision decide`: the decided comment of a `notify` decision

`shipmill decision decide <n> --to <login> --zone <id> --text "<the decision, one sentence>"
--why "<text>" --not-taken "<text>" [-R owner/name] [--dry-run] [--json]` posts the decided
comment and adds the `decided` label, creating the label when the repo lacks it, in one call.

- **Checks**, before any write:
  - `ADVISORY` (D-104): the item's body, its comments, or the given text names a CVE or GHSA id
    (`grammar.ADVISORY`); `fix` is the `decision ask` that asks it instead, and `next` `you`
  - `NOT_NOTIFY` (spec 030): the zone's level on the default branch (`decide.levels`) is not
    `notify`; the message names the level and the path it takes (`act`: no comment; `ask`:
    `decision ask`; `never`: the maintainer's item)
  - `UNKNOWN_ZONE` (D-130): `--zone` names no known zone, or the config has no `[agents]`
  - `BAD_ARGUMENTS`: an empty `--text`, `--why`, or `--not-taken`, or a `--text` over one line
  - the free-text checks above, over the three texts
- **Composes** the comment as `needs-decision.md` (A decided comment) shows it, with the same
  composer `src/shipmill/pool.py` uses for its duplicate's close, moved into
  `src/shipmill/ops/decision_decide.py`. `pool take` keeps its own rule (D-184: its decided comment at
  `notify` or `ask`): it posts through that composer on the composed route, which
  `DECIDED_BY_OPERATION` lets pass, and `NOT_NOTIFY` is `decision decide`'s check alone. `until` is the post time plus the default branch's `veto_hours`, in
  UTC. In the zone `accepted-spec` on a pull request the operation adds, right under the
  `Decided without waiting` line, `<!-- shipmill:head <sha> -->` naming the head it read
  (spec 067), never one the caller typed
- `result` holds `comment`, `dry_run`, `label_removed` (always false), `label_added`, `until`,
  and `head` (null unless written)

### `shipmill triage verdict`: the allowing verdict

`shipmill triage verdict <n> (implement | plan) --plan-file <file> [--to <login>] [--files <path>...]
[--serves <G-n>]... [--waits] [--when "<for the next release candidate | after rcN>"]
[-R owner/name] [--dry-run] [--json]` posts the two verdicts `pr_gate.py` reads an allowance
from (`ALLOWING`), composed as `comments.md` (Implement) and `autonomy.md` (fix = "propose") show
them:

- `implement`: the first line `Triage: **implement**{, <when>}.{ Serves: G-n.}{ Waits on your
  decision below.}`, a blank line, the plan file's text, then `- Files: ` with each `--files`
  path in backticks, and the agent marker
- `plan`: the needs-decision marker and `<!-- shipmill:zone fix -->`, `Proposed plan:` with the
  plan file's text, the `Files:` line, the line `@<login> Reply \`apply\` to build it, or reply
  with your own.` naming the `--to` login bare (the proposal waits on that person, D-61), and
  the agent marker; with the label `needs-decision`, as `decision ask` adds it
- **Checks**, before any write:
  - `FILES_UNREADABLE` (D-177): a `--files` path is empty, absolute, or holds `..`, or names a
    folder of the default branch without its `/` (S-171-14, amended in #3515; not checked where the
    checkout holds no `origin/HEAD` or the item is another repo's), or the composed body's `Files:`
    line is one the merge gate's reader, `domain.items.allowed_files.files_lines`, can't read; the
    gate's own reading decides, so the two never drift
  - `BAD_ARGUMENTS`: an empty plan file; `--waits` or `--when` with `plan`; `plan` without
    `--to`, or `implement` with it; a `--serves` that is no goal id the direction lists
  - `RECORD_MARKER`: a line of the plan file is a marker, or starts `Files:` (the operation
    writes the one `Files:` line)
  - the other free-text checks above
- With no `--files`, the verdict declares no allowance, as a verdict with no `Files:` line does
  today
- `result` holds `comment`, `dry_run`, `label_removed` (always false), `label_added` (true for
  `plan`), and `files` (the paths as written)

The other verdicts (`feature`, `postponed`, `won't fix`, `clarify`, and the rest) carry no rule
`shipmill gh` reads, and stay comments written by hand from `comments.md`.

### `shipmill gh` refuses no write by parsing its body

`shipmill gh` routes each of these writes to its operation by its marker alone, and checks none
of their rules. In every mode, App or host, before any token, thread read, or gh, through every
route S-143-8 names (`issue comment`, `pr comment`, `issue close --comment`, `pr close
--comment`, `gh api` on an item's comments) and through `issue create`, `pr create`, `pr review`,
and `gh api`'s create of an issue or a pull request, it refuses with exit 2:

- `QUESTION_BY_OPERATION`: a body whose first line is the needs-decision marker; the message and
  `fix` name `decision ask`
- `DECIDED_BY_OPERATION`: a body whose first line is a decided marker, and an edit that writes
  one into a comment, as `hold_decided` reads an edit today; they name `decision decide`
- `VERDICT_BY_OPERATION`: a body whose first line past its leading marker lines (`pr_gate.py`'s
  `allowing_line`) starts one of `ALLOWING`; it names `triage verdict`
- `RELAY_BY_OPERATION`, as S-143-8, now for every body whose first line is a `Decision by`
  header, with or without an answer line, a veto relay included: `decision veto` is a veto's
  one route, and a header alone has no use a relay operation doesn't cover

The bodies the operations compose pass on their own route, as `composed_relay` does for a relay.
An edit of a posted question or verdict, such as the zone line's `answer=` edit, reads nothing,
as today.

With that, these holds leave `shipmill gh`, and their rules live only in the operations:
`hold_question`, `hold_zone`, `hold_repeat_question`, `hold_files_line`, `hold_decided`,
`hold_relay_question`, and `hold_relay_grammar`. `hold_relay_mention` (D-61) goes too: every
`Decision by` header is refused by `RELAY_BY_OPERATION`, a bare login's included, and the relay
operations write the login in a code span. `hold_label` stays: it reads the item's
comments for a label edit, no body of the write. What `shipmill gh` still reads of a write's
body is no domain rule: the routing markers above and spec 147's waits-on marker, the agent
marker it adds and the size it checks (spec 050), the origin lines (spec 119), the leak check
(D-94), spec 090's `--status`, and `hold_plan` (S-055-17, Out of scope).

This amends criteria of earlier specs, each named here:

- S-143-8 and S-143-9: `RELAY_BY_OPERATION` covers a veto relay and a header with no answer line
  too, and is no longer preceded by `hold_relay_mention`, which is gone; a bare-login header is
  still refused, by `RELAY_BY_OPERATION` (D-61 holds)
- S-144-5: a hand relay on an item with no question, in the grammar or out of it, ends at
  `RELAY_BY_OPERATION`, and a veto relay by hand after a decided marker no longer posts;
  `decision note` and `decision veto` write those records
- S-030-25: a decided comment by hand is refused by `DECIDED_BY_OPERATION` whatever the item
  names; `decision decide` refuses one on an item naming a CVE or GHSA id with `ADVISORY` (D-104)
- `needs-decision.md`'s "ask once the head is green" (#1028) moves into `decision ask` as
  `CHECKS_PENDING` and `CHECKS_FAILED`, unchanged

D-187 records the move: it refines D-104, D-130, D-177, and D-182, whose rules hold unchanged,
checked by the operation before its write instead of by `shipmill gh` after a hand composition.
It refines D-120 as spec 143 did: every relay D-120 refuses stays refused, a relay posts only
under a question and a veto only after a decided marker, and the veto relay by hand that D-120
let post ends, since `decision veto` writes it.

### The skills

- `skills/github-issue-triage/references/needs-decision.md` (Asking, A decided comment, Taking
  up a veto, What `shipmill gh` refuses) names `decision ask` for a question, `decision decide`
  for a decided comment, and `decision veto` as a veto's only route. The templates stay, as the
  records the commands write
- `skills/github-issue-triage/references/comments.md` (Implement, Feature) and
  `skills/github-issue-triage/references/autonomy.md` name `triage verdict` for the allowing
  verdict and `decision ask` for a spec PR's approval question
- `skills/github-issue-triage/references/spec-gate.md` (Approved at notify) names `decision
  decide`
- No skill file tells a session to post a needs-decision question, a decided comment, or an
  allowing verdict with `gh issue comment`, `gh pr comment`, or a hand `--body-file`

## Acceptance criteria

- S-150-1: `decision ask <n> --to <login> --question "<q>" --option a --option b --zone scope` on
  an issue in a repo with `[agents]` posts one comment whose lines are the marker, `<!--
  shipmill:zone scope -->`, `@<login> Decision needed: <q>`, the options with `(recommended)` on
  the first, and the agent marker, then adds `needs-decision`; `retro.py`'s `zone_of`,
  `triage_state.py`'s question reader, and `decision answer` read it as the open question.
  `--json` prints one object with `ok` true, `operation` `decision ask`, and `result` holding
  `comment`, `dry_run`, `label_removed` false, `label_added` true, and `head` null
- S-150-2: on a pull request, `decision ask` writes `CI on <sha7>: <state>` and `<!--
  shipmill:head <sha> -->` from the head and checks it read, `pr_gate.py`'s `asked_at` reads that
  head, and `result.head` is it; with a check unfinished it refuses `CHECKS_PENDING`, and with a
  check failed `CHECKS_FAILED`, each before any write
- S-150-3: `decision ask` refuses `UNKNOWN_ZONE` (no `--zone`, or an unknown one, with
  `[agents]`), `BAD_ARGUMENTS` (one option, a `--zone` without `[agents]`, a `--recommended` past
  the last option, a numbered line in the details), and `ASKED_BEFORE` (a repeat of a question whose answer took the recommended
  option, at the same head), each before any write, and reports every independent one in one
  call; `ASKED_BEFORE`'s message names the earlier question's URL
- S-150-4: `decision ask --new "<title>"` files one issue whose body is the composed question,
  labelled `needs-decision`; `result.comment` is the issue's URL
- S-150-5: a label edit that fails after `decision ask` posted refuses `FAILED` with `written`,
  a list holding the question's URL, and exits 2; the same command run again adds the label and
  posts no second question (amended in #3526, see S-171-3)
- S-150-6: `decision decide <n> --to <login> --zone <id> --text "<t>" --why "<w>" --not-taken
  "<x>"`, for a zone at `notify`, posts one comment whose first line is `<!-- shipmill:decided
  zone=<id> until=<post time + veto_hours> -->` and which `veto.py`'s `DECIDED_FIELDS`,
  `triage_state.py`'s `DECIDED_MARKER`, and `pr_gate.py`'s `DECIDED_FIRST` read, then adds the
  `decided` label, creating it when missing; `result.until` is that time
- S-150-7: `decision decide` with the zone `accepted-spec` on a pull request writes `<!--
  shipmill:head <sha> -->` naming the head it read right under its `Decided without waiting`
  line, and `pr_gate.py` reads the decided head from it
- S-150-8: `decision decide` refuses `ADVISORY` on an item whose body, comments, or given text
  names a CVE or GHSA id, `NOT_NOTIFY` for a zone whose level is `act`, `ask`, or `never` (the
  message naming the level and its path), and `UNKNOWN_ZONE`, each before any write, and reports
  every independent one in one call; `ADVISORY`'s `fix` names `decision ask`
- S-150-9: `triage verdict <n> implement --plan-file <f> --files src/a.py 'tests/test_a*.py'`
  posts one comment whose first line is `Triage: **implement**.`, whose `Files:` line
  `pr_gate.py`'s `files_lines` reads as exactly those two paths, and which carries the agent
  marker; `triage verdict <n> plan` posts a `Proposed plan:` under the needs-decision marker and
  `<!-- shipmill:zone fix -->`, which `pr_gate.py`'s `allowing_line` reads, with the line
  `@<login> Reply \`apply\` ...` naming its `--to` login bare, and adds `needs-decision`
- S-150-10: `triage verdict` refuses `FILES_UNREADABLE` for an empty, absolute, or `..` path,
  `RECORD_MARKER` for a plan file with a marker line or a `Files:` line, and `BAD_ARGUMENTS`
  for an empty plan file, `--waits` with `plan`, `plan` without `--to`, or a `--serves` naming no
  goal, each before any write
- S-150-11: each operation of this spec refuses, over its free text, `MENTION` for a bare
  mention other than the one it writes, `RECORD_MARKER` for a marker line, `TOO_LONG` for a body
  over the limit, and `LEAK` with a message naming no term or value, each before any write; with
  `--json` a refusal prints one object, writes nothing to stderr, and exits 2
- S-150-12: `shipmill gh` refuses with exit 2 a body whose first line is the needs-decision
  marker (`QUESTION_BY_OPERATION`), whose first line is a decided marker or an edit that writes
  one (`DECIDED_BY_OPERATION`), or whose allowing line starts `Triage: **implement**` or
  `Proposed plan:` (`VERDICT_BY_OPERATION`), through each route this spec names, as the App and
  as the host, before any token or thread read, and gh never runs; each message and `fix` name
  the operation; the bodies the operations compose post
- S-150-13: `shipmill gh` refuses with `RELAY_BY_OPERATION` a veto relay by hand, after a decided
  marker too, and a `Decision by` header with no answer line, its login bare or in a code span;
  `decision veto` still writes the veto (S-143-7)
- S-150-14: `hold_question`, `hold_zone`, `hold_repeat_question`, `hold_files_line`,
  `hold_decided`, `hold_relay_question`, `hold_relay_grammar`, and `hold_relay_mention` are gone
  from `src/shipmill/app_gh.py`, `src/shipmill/decision_label.py`, and `src/shipmill/cli.py`;
  their rules are refused by the operations, each by a test naming its code
- S-150-15: every code this spec adds is in `Code` with a rule source in `RULES`, and a test
  triggers each and names it (S-143-6)
- S-150-16: `needs-decision.md`, `comments.md`, `autonomy.md`, and `spec-gate.md` name `decision
  ask`, `decision decide`, `decision veto`, and `triage verdict` as this spec says, and no skill
  file tells a session to post a needs-decision question, a decided comment, an allowing verdict,
  or a veto relay with `gh issue comment`, `gh pr comment`, or a hand `--body-file`; the
  templates S-012-6 and S-050-14 test stay
- S-150-17: `docs/decisions.md` holds D-187, which refines D-104, D-120, D-130, D-177, and
  D-182, as this spec's Behaviour says

## Out of scope

- `hold_plan` (S-055-17), the plan of a pull request `gh pr create` opens: opening a pull request
  is no act of asking or deciding. It is filed as its own sub-issue of shipmill/shipmill#2727,
  so #2727's Success is met when it lands
- The other triage verdicts as operations: no reader holds their grammar at write time
- The zone line's `answer=` edit and the withdrawn marker as operations: both are records a
  session writes after an answer, which no rule refuses today
- Coded refusals for `shipmill gh`'s holds that read no body (shipmill/shipmill#2732), the gate
  calling operations in process (shipmill/shipmill#2733), progress and waits (spec 147), and an
  MCP adapter (spec 143)

## Decisions relied on

- D-54
- D-61
- D-65
- D-94
- D-230
- D-104
- D-120
- D-130
- D-177
- D-182

## Issues

- shipmill/shipmill#2793: S-150-1, S-150-2, S-150-3, S-150-4, S-150-5, S-150-11
- shipmill/shipmill#2794: S-150-6, S-150-7, S-150-8
- shipmill/shipmill#2795: S-150-9, S-150-10
- shipmill/shipmill#2796: S-150-12, S-150-13, S-150-14, S-150-15
- shipmill/shipmill#2797: S-150-16, S-150-17

## Verification

Checked on main at 3e3fcd7a plus the build's pull request, with the tests in
`tests/test_s150_ask_decide.py` (one or more per criterion, each naming its id) and the suites the
change touches (`test_app_gh*`, `test_answered_question`, `test_decision_note`,
`test_needs_decision*`, `test_who_decides`, `test_operations`, `test_coordinator_e2e`).

- S-150-1: `decision ask` composes the marker, zone line, question, options with `(recommended)`,
  and closing line, then adds `needs-decision`; `retro.py`'s `zone_of` and `triage_state.py`'s
  `marked` read it; `--json` prints one object; `--recheck`, `--relay-refused`, and
  `--proposal-file` compose the skills' other question shapes
- S-150-2: on a pull request the `CI on` and head lines come from the head and checks read, and
  `pr_gate.py`'s `asked_at` reads that head; a running or failed check refuses before any write
- S-150-3: each rule refuses before any write and independent ones together; `ASKED_BEFORE` names
  the earlier question's URL, and `test_answered_question.py` ran #2737's cases, which
  `test_decision_ask.py` holds since spec 171
- S-150-4, S-150-5: `--new` files one issue with the label; a failing label edit refuses `FAILED`
  with `written`
- S-150-6, S-150-7: the decided comment's first line reads by `veto.py`, `triage_state.py`, and
  `pr_gate.py`; an `accepted-spec` decision on a pull request names the head `pr_gate.py` reads;
  `shipmill pool take` composes with the same `decided_body`
- S-150-8: `NOT_NOTIFY` per level, `ADVISORY` over the body, comments, and given text with its
  `fix` naming `decision ask`; `test_app_gh_decided.py` holds S-030-25's id grammar against it
- S-150-9, S-150-10: the implement verdict's `Files:` line reads by `pr_gate.py`'s `files_lines`,
  the proposed plan by `allowing_line`; each refusal before any write
- S-150-11: `MENTION`, `RECORD_MARKER`, `TOO_LONG`, and `LEAK` per operation, before any write
- S-150-12, S-150-13: through eight routes, as the App and as the host, each record by hand is
  refused before any read with gh never run, and the composed route passes; every relay header,
  a veto's and a bare login's included, meets `RELAY_BY_OPERATION`
- S-150-14: the eight holds are gone from `app_gh.py`, `decision_label.py`, and `cli.py`
- S-150-15: `test_operations.py`'s table maps each new code to the test that triggers it
- S-150-16: the four references name the commands, and no skill file says to post these records
  by hand
- S-150-17: D-187's Rule refines D-104, D-120, D-130, D-177, and D-182 and supersedes none
