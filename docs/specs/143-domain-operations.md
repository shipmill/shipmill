# S-143: Domain operations with coded refusals, the relay family first

status: built
serves: G-23

## Problem

shipmill/shipmill#2727. Inside the package the CLI is mostly apart from the logic, but the acts
a session performs on an item have no layer of their own. Relaying the maintainer's answer, or
noting a choice that answers no question, is a text convention over a `gh` comment: `shipmill gh`
(`src/shipmill/app_gh.py`) parses another tool's argv and refuses the write after the fact
(`hold_relay_question`, `hold_relay_mention`, and the relay part of `hold_question` in
`src/shipmill/decision_label.py`). Its refusals are prose on stderr, so a session learns why
from the text. On shipmill/shipmill#2646 one relay was refused twice in a row, first for the
grammar and then for the missing question. A coded answer would have sent the session straight
to the right command.

Spec 107 already made the relays commands (`decision answer`, `goal-plan answer`, `project`,
`opportunity`), and #2726 adds `decision note` for a choice that answers no question. What is
still missing:

- a typed result and one refusal shape a session or the gate can branch on
- a `--json` form of either
- a rule that a relay goes only through its command

The skills still show the relay body to compose by hand (`comments.md`, `needs-decision.md`),
and a veto relayed from the chat (D-103) has no command at all.

This spec settles the issue's three open questions and builds the first slice: the relay family.
G-23's incremental way holds, so there is no rewrite. Each later slice moves one family of writes
behind its operations.

## Behaviour

### The operation layer (the module shape)

Adds: `src/shipmill/operations.py`, `decision veto`, `RELAY_BY_OPERATION`.

- `src/shipmill/operations.py` holds what every operation shares, and nothing about any one
  family:
  - `Code`, a `StrEnum` of every refusal code, each with its rule source
  - `Refusal`, one rule that failed
  - `Refused`, the exception that carries one or more refusals
  - `Done`, an operation's result
  - `as_json`, which renders either one
- An operation is a function in its family's module that takes typed inputs and a hub (the
  `Hub` protocol of `src/shipmill/answer.py`, which reads and writes GitHub through `shipmill
  gh`'s path as spec 107 says). It checks every rule before any write and returns a `Done`, or
  raises `Refused`. The relay family stays in `src/shipmill/answer.py`, since it already holds
  spec 107's `compose`, `read_back`, and `run`. Moving files would be churn without a reader
- `Refused` subclasses `ReleaseError`. Code that catches `ReleaseError` keeps working, the CLI
  still exits 2, and the gate's tick record still keeps the first refusal's `fix` (spec 048)
- The adapters are thin:
  - the CLI parser in `src/shipmill/cli.py` builds the typed inputs, calls the operation, and
    prints text or JSON
  - `shipmill gh` routes a relay to the operation that writes it
  - the gate calls operations in process (a later slice, with #2645)

  No adapter repeats an operation's rule.

### One refusal shape

Every operation's `--json` prints exactly one JSON object on stdout. A success exits 0:

```json
{"ok": true, "operation": "decision answer", "item": "owner/repo#12",
 "result": {"comment": "https://github.com/owner/repo/issues/12#issuecomment-1",
            "dry_run": false, "label_removed": true}}
```

A refusal exits 2 and writes nothing to stderr:

```json
{"ok": false, "operation": "decision answer", "item": "owner/repo#12",
 "refusals": [{"code": "NO_OPEN_QUESTION", "rule": "S-055-5",
               "message": "owner/repo#12 carries no needs-decision question for a relay to answer",
               "fix": "uvx shipmill==<version> decision note 12 --by <login> --text \"<choice>\"",
               "next": "you"}]}
```

- `code`: a `Code` member, stable across releases. A code is never renamed, and a retired code
  is never reused
- `rule`: the source of the rule, a criterion id (`S-055-5`) or a decision (`D-93`). It is null
  only for `FAILED`
- `message`: the reason in prose, the same text the refusal prints without `--json`. Text read
  from GitHub (a title, a body, a comment) never enters `fix` and never enters `message` beyond a
  quoted excerpt
- `fix`: the command that clears the refusal, built from shipmill's own templates. Placeholders
  are written as `<login>`. `fix` is null when nothing the caller runs clears it
- `next`: who takes the next step, as #2622 asks:
  - `you`: the caller runs `fix`
  - `maintainer`: only the maintainer can clear it, such as a `--by` that names no maintainer
  - `gate`: a gate session clears it
- `refusals` lists every rule that failed, in one call. An operation checks all its independent
  rules before it refuses: a `--by` naming no maintainer and an item with no open question are
  both reported. A rule that can't be checked until another passes (an option checked against a
  question that isn't there) is left out
- A failure that is not a rule, such as a GitHub read that failed after the retry policy (D-174),
  is the refusal `FAILED`, with `rule` null, `fix` null, and `next` `you`
- Without `--json` the output is as before, except that each refusal's stderr line starts with
  its code: `shipmill: NO_OPEN_QUESTION: <message>`. The prose a session reads now carries the
  same code as the JSON does
- A command that prints its refusals as lines (#3841) keeps that line byte for byte and adds,
  under it, `shipmill: fix: <fix>` when the refusal has a fix its message doesn't already hold
  (one such line for each line of a fix), and `shipmill: next: <next>` when `next` is
  `maintainer` or `gate`. A refusal after a write landed then names each write already made, one
  `shipmill: written: <url>` line each, the URLs of the JSON's `written`

### Which writes move first: the relay family

The relay family's rules are already in code, and its hand form causes the refusals the issue
cites, so it moves first:

- `decision answer`, `goal-plan answer`, `project continue|hold|stop`, and `opportunity accept`
  (spec 107), and `decision note` (#2726), each take `--json`, and each raises `Refused` with a
  `Code` for every rule it refuses
- `shipmill decision veto <n> --by <login> [--text "<what instead>"] [--note <text>]
  [--relayed-by <agent>] [--dry-run] [--json]` writes D-103's veto relay. The answer line is
  `own: veto <text>`, or `own: veto` alone. It refuses `NO_DECIDED_COMMENT` unless the item
  carries a decided marker by the App or a trusted author that no later veto already answers.
  `--by` must name a maintainer, as for every relay (D-68)
- `shipmill gh` routes every relay to its operation. A comment whose first line is a relay
  header (`Decision by ...`) with an answer line past it is refused with exit 2 and the code
  `RELAY_BY_OPERATION`, before any token, thread read, or gh. This holds in every mode, App or
  host, and for every route that can post one:
  - `issue comment` and `pr comment`
  - `issue close --comment` and `pr close --comment`
  - `gh api` on an item's comments
  - an edit that makes a comment one

  The message names the operation for each case (`decision answer`, `decision note`,
  `decision veto`, `goal-plan answer`, `project`, `opportunity`). The relays the operations
  compose pass on their own route, as today (`composed_relay`).

  One relay is left out: a veto relay, whose answer line is `own: veto` or starts with `veto`.
  D-120 lets it post after a decided marker. It still posts by hand, held by today's checks, and
  the skills name `decision veto` as its command. This refines D-120 and departs from none of
  it: every relay D-120 refuses stays refused, and so does a relay under a question, which
  `decision answer` writes.
- The checks a relay composed by hand met before it reached a question now end at
  `RELAY_BY_OPERATION` for every relay but a veto. So `hold_relay_question` reads only a veto
  relay (D-120's own case), and the relay-grammar check in `hold_question` meets only a veto
  relay. `hold_relay_mention` is kept as it is: it refuses a bare-login header with or without an
  answer line (D-61). It runs before `RELAY_BY_OPERATION`, which so covers only a header that
  names its login in a code span and has an answer line
- #2726's `shipmill gh` refusal of a relay on an item with no question reads the thread to name
  the missing question and `decision note`. With this slice, a relay composed by hand that is no
  veto ends at `RELAY_BY_OPERATION` before that read, whose message names `decision note` among
  the operations. That refusal of #2726 is then reached only by a veto relay, and the tests that
  prove it change to match: a veto relay on an item with no decided marker is still refused, and
  one after a decided marker still posts (D-103, D-120)
- The skills name the operations. `skills/github-issue-triage/references/comments.md` and
  `skills/github-issue-triage/references/needs-decision.md` say that a relay is recorded with
  `decision answer`, `decision note`, or `decision veto`, never posted by hand with `gh issue
  comment` or `gh pr comment`. The relay blocks they show stay, as the record those commands
  write: S-012-6 and S-050-14 test them. The readers (`pr_gate.py`, `retro.py`,
  `triage_state.py`, `intake_state.py`) are unchanged

### Whether an MCP adapter is in scope now: no

The CLI with `--json` gives a session the same typed contract an MCP tool would: one argv, one
JSON object, a stable code. An MCP server would cost more than it buys now:

- **A second surface to pin and allow.** Sessions run shipmill at the plugin's version through
  `uvx` (D-160), and a headless session carries an allowlist (D-162, D-176). An MCP server is a
  second install, version, and permission surface to keep in step with both
- **A process per session,** with its own tests, for operations that number six today

It is worth revisiting once every write in #2727's Success list has an operation. Then the
adapter can be generated from the same registry, with no rule of its own.

## Acceptance criteria

- S-143-1: `src/shipmill/operations.py` defines `Code`, `Refusal`, `Refused` (a `ReleaseError`
  subclass whose `fix` is its first refusal's), `Done`, and `as_json`. Every `Code` member has a
  rule source, and only `FAILED`'s is null. A test fails on a member without one
- S-143-2: `decision answer`, `decision note`, `decision veto`, `goal-plan answer`,
  `project continue|hold|stop`, and `opportunity accept` take `--json`. On success they print
  one JSON object with `ok` true, `operation`, `item`, and `result` (`comment`, `dry_run`,
  `label_removed`) on stdout, and exit 0
- S-143-3: With `--json`, a refused relay operation prints one JSON object with `ok` false,
  `operation`, `item`, and `refusals`, each holding `code`, `rule`, `message`, `fix`, and `next`.
  It writes nothing to stderr and nothing to GitHub, and exits 2. Without `--json` each refusal
  prints `shipmill: <CODE>: <message>` on stderr and exits 2
- S-143-4: An operation reports every independent rule that fails in one refusal: `decision
  answer` with a `--by` naming no maintainer, on an item with no open question, refuses with
  both `NOT_MAINTAINER` and `NO_OPEN_QUESTION`
- S-143-5: A GitHub read that fails inside a relay operation is refused as `FAILED`, with `rule`
  null, `fix` null, and `next` `you`
- S-143-6: Every refusal the relay operations raise for a rule carries a `Code`, and for each
  `Code` member a test triggers that refusal and names its code
- S-143-7: `decision veto <n> --by <login> --text "<words>"` writes a relay whose answer line is
  `own: veto <words>` on an item with an unanswered decided marker, and `retro.py`'s
  `parse_relay` and `triage_state.py` read it as D-103's veto. On an item with no such marker it
  refuses `NO_DECIDED_COMMENT`
- S-143-8: `shipmill gh` refuses a comment whose first line is a relay header with an answer
  line that is no veto, through each route (`issue comment`, `pr comment`, `issue close --comment`,
  `pr close --comment`, `gh api` on an item's comments, and an edit that makes one), with exit 2
  and `RELAY_BY_OPERATION`. It does so before any token or thread read, and gh never runs. A
  relay composed by an operation still posts, and so does a veto relay after a decided marker
  (D-120)
- S-143-9: `hold_relay_question` is reached only by a veto relay, and a relay composed by hand
  that is no veto is refused with `RELAY_BY_OPERATION` before it. A header naming a login bare
  is still refused by `hold_relay_mention`, with or without an answer line, before
  `RELAY_BY_OPERATION` is checked (D-61)
- S-143-10: `comments.md` and `needs-decision.md` name `decision answer`, `decision note`, and
  `decision veto` as the way to record a relay. No skill file tells a session to post a relay
  with `gh issue comment` or `gh pr comment`, and the relay blocks S-012-6 and S-050-14 test
  stay

## Out of scope

Later slices, filed as sub-issues of shipmill/shipmill#2727, each a family of writes moved
behind its operations:

- A session's progress and waits: the status comment (spec 090's `--status`) and a pull
  request's wait (spec 137) as operations (shipmill/shipmill#2730)
- Asking and deciding: the needs-decision question, the decided comment (`hold_decided`), and
  the triage verdict with its `Files:` line (`hold_files_line`) as operations. After this slice
  `shipmill gh` refuses no write by parsing its body (shipmill/shipmill#2731)
- Coded refusals for `shipmill gh`'s holds that read no body (`hold_short_head`, `hold_method`,
  the merge gate) and `pr_gate.py`'s refusals, in the same shape (#2622, shipmill/shipmill#2732)
- The gate calling the operations in process instead of the state scripts as subprocesses
  (#2645, shipmill/shipmill#2733)
- An MCP adapter: not built. It is revisited as "Whether an MCP adapter is in scope now" says

## Decisions relied on

- D-54
- D-61
- D-68
- D-228
- D-230
- D-120
- D-160
- D-162
- D-174
- D-176
- D-231

## Issues

- shipmill/shipmill#2729: S-143-1, S-143-2, S-143-3, S-143-4, S-143-5, S-143-6, S-143-7, S-143-8, S-143-9, S-143-10

## Verification

Checked on the build branch of shipmill/shipmill#2729 against `origin/main` at fc2ba430, beyond
the tests named:

- S-143-1: read `src/shipmill/operations.py`: `RULES` covers every `Code`, only `FAILED` maps to
  none, and `Refused` subclasses `ReleaseError` with its first refusal's `fix`
- S-143-2: ran `decision answer`, `decision note`, `decision veto`, `project focus` with
  `--json` against a fake gh: one JSON object each, `ok` true, exit 0
- S-143-3: ran a refused `decision answer --json`: one object listing both refusals, empty
  stderr, no write, exit 2; without `--json`, `run()` prints `shipmill: <CODE>: <message>`. A
  failure after the relay posted (a label or a close) adds `written`, the relay's URL, beside
  `FAILED`, so a caller doesn't post it again
- S-143-4: `decision answer` with `--by zed` on an item with no question names
  `NOT_MAINTAINER` and `NO_OPEN_QUESTION` together; `decision note` and `decision veto` too
- S-143-5: an item read that fails gives `FAILED` with `rule`, `fix` null and `next` `you`
- S-143-6: every `Code` member is raised by a named case (`TRIGGERS`), `RELAY_BY_OPERATION`
  and `FAILED` by their own tests
- S-143-7: the veto relay reads as the maintainer's veto by `triage_state.py`'s `vetoed` and in
  grammar by `retro.py`'s `parse_relay`; refused `NO_DECIDED_COMMENT` without a decided marker
- S-143-8: a relay by hand through `issue comment`, `pr comment`, `pr close --comment`,
  `gh api` POST and `gh api -X PATCH` on a comment is refused before any read, as the App, as
  the host, and under `--product`; a composed relay and a veto after a decided marker post; a
  veto by hand under a question alone is refused, the question's answer being `decision answer`'s
- S-143-9: `hold_relay_question` and the relay grammar check are reached only by a veto relay;
  a bare-login header is refused by `hold_relay_mention` first, with or without an answer line
- S-143-10: `comments.md` and `needs-decision.md` name the three commands and
  `RELAY_BY_OPERATION`; no skill line prescribes a hand relay; the relay blocks S-012-6 and
  S-050-14 test stay
