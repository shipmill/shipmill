# S-156: Opening an agent's pull request as an operation, so shipmill gh parses no plan body

status: built
serves: G-23

## Problem

shipmill/shipmill#2800, the last slice of spec 143 (shipmill/shipmill#2727). Spec 150 moved
asking, deciding, and the allowing verdict behind operations, and `shipmill gh` now routes those
writes by their marker alone. One body hold is left: `hold_plan` (S-055-17, in
`src/shipmill/pr_plan.py`). As the App, it reads the body of `gh pr create`, and of `gh api`'s
POST on `repos/<owner>/<repo>/pulls`, for its `## Plan` section, and refuses in prose when
`plan_problems` rejects it.

So a session still composes the plan by hand from `github-issue-resolve`'s Phase 4, and the
origin lines (`Shipmill-Session:`, `Shipmill-Origin:`, spec 119) by hand from its Phase 6.
`shipmill gh` then guesses from the body whether it holds a plan, a `Spec for #N` line, or
neither. The refusal has no code, so a caller can't tell a missing field from a goal the
direction doesn't list. And #2727's Success ("`shipmill gh` parses no write's body for a domain
rule") is not met while `hold_plan` stays.

## Behaviour

Adds: `pr open`, `shipmill pr open --title --body-file --serves --files --order --proof --kind --tests-changed --head --base --label --draft --session --as-host`, `src/shipmill/pr_open.py`, `PULL_REQUEST_BY_OPERATION`, `PLAN_INCOMPLETE`, `SERVES_UNLISTED`, `DIRECTION_UNREADABLE`, `ORIGIN_SESSION`.

`shipmill pr open` is built in spec 143's shape, as spec 150's operations are: typed inputs,
every independent rule checked before any write and all failures reported in one refusal
(S-143-4), a `Done` or a `Refused` from `src/shipmill/operations.py`, `--json` printing its one
object, and each refusal's stderr line starting with its code without `--json`. Every new code
joins `Code` with its rule source in `RULES`. `BAD_ARGUMENTS`, `RECORD_MARKER`, `MENTION`,
`TOO_LONG`, `LEAK`, and `FAILED` are reused with their rule sources. The operation lives in
`src/shipmill/pr_open.py` and writes as the identity `shipmill gh` writes as (D-54, D-65).

### `shipmill pr open`: an agent's pull request with its plan

`shipmill pr open --title "<title>" --body-file <file> [--serves "<ids>"] [--files <path>...]
[--order "<text>"] [--proof "<text>"] [--kind fix|refactor] [--tests-changed "<text>"]
[--head <branch>] [--base <branch>] [--label <name>]... [--draft] [--session <uuid>|none]
[--as-host] [--repo <checkout>] [--dry-run] [--json]` opens one pull request:

1. **Reads.** The checkout's default branch, as `default_ref` resolves it today, and
   `docs/product.md` on it with `pr_gate.py`'s `direction_ids`. No GitHub read
2. **Checks.** Before any write it refuses:
   - `PLAN_INCOMPLETE` (S-055-17): the default branch has `docs/product.md`, and one of
     `--serves`, `--files`, `--order`, `--proof` is missing; or the repo has none, and some of
     the four are given but not all. The message names each missing flag
   - `SERVES_UNLISTED` (S-055-17): `pr_gate.py`'s `plan_problems` refuses the composed body,
     by the ids `direction_ids` read. `pr_gate.py`'s own reading decides, so the two never
     drift. Each problem is a line of the message. Without `docs/product.md` it is not checked,
     as `pr_gate.py` doesn't check it
   - `DIRECTION_UNREADABLE` (S-055-17): `direction_ids` raises; `fix` is `shipmill product
     check`. A default branch that can't be resolved or fetched is `FAILED`
   - `ORIGIN_SESSION` (S-119-5): `--session` given in a session `shipmill gate` started
     (`SHIPMILL_GATE=1`), or missing outside one, or a value that is neither a UUID nor `none`
   - `RECORD_MARKER` (S-150-11): a line of the body file is one the operation, or another
     command, writes itself: a `<!-- shipmill... -->` marker line, a `## Plan` heading, a
     `Shipmill-Session:` or `Shipmill-Origin:` line, or a `Spec for #N` line (whose `fix` is
     `shipmill spec open`)
   - `BAD_ARGUMENTS`: an empty title or body file, a title or plan text over one line, a
     `--files` path that is empty, absolute, or holds `..`, or `--kind` or `--tests-changed`
     with no plan
   - `MENTION`, `TOO_LONG`, and `LEAK`, as spec 150's free-text checks say, over the title, the
     body file, and the plan text. `LEAK` is the leak check of spec 081 (D-94), unchanged in
     what it refuses; its message names the field and the kind of leak, never the term or the
     value
3. **Composes** the body: the body file's text, a blank line, then the plan as
   `github-issue-resolve`'s Phase 4 shows it, each line once and labelled exactly so:

   ```markdown
   ## Plan

   - Serves: <--serves>
   - Files: `<path>`, `<path>`
   - Order: <--order>
   - Proof: <--proof>
   - Kind: <--kind>
   - Tests changed: <--tests-changed>
   ```

   `Kind:` and `Tests changed:` are written only when given. Then come the origin lines as the
   body's last paragraph: in a gate session the gate's session with `gate` (S-119-4); elsewhere
   the `--session` UUID with `steered`, or `none` with `hand` (S-119-5). Without a plan, the
   `## Plan` section is left out
4. **Writes** the pull request on the composed route, with `--head` (the checkout's current
   branch by default), `--base` (the default branch by default), each `--label`, and `--draft`
   when given. `shipmill gh`'s other checks on the write run as today, on the composed body:
   - **The identity** is the one `shipmill gh pr create` wrote as (D-54, D-65): the App with
     `[agents] app_id`; the host's login with `[agents] identity = "host"` (spec 037); with no
     `app_id`, the host's login for this one write with `--as-host`, passed only for a write a
     person approved in the chat (S-037-9), and refused with `app_id` set (S-037-10); with no
     identity chosen, or `identity = "none"`, spec 037's and spec 082's exit 2 before any write
   - **Written as the decider**: with `[agents] author = "decider"`, the write runs with the
     decider's stored user access token, the decider taken from spec 049's sources for the
     issues the body closes, and as the App after one stderr line when there is none, as
     S-051-7 to S-051-9 say for `pr create` today
   - **The agent marker** (D-62): `shipmill gh` adds `<!-- shipmill:agent -->` as the body's
     last line, below the origin lines (S-119-4), as S-050-1 says for a create
   - **The origin lines** are checked as S-119-1 says, and the leak check runs again right
     before gh (spec 081)

`result` holds `comment` (the pull request's URL; null on a dry run), `dry_run`,
`label_removed` (always false), and `plan` (whether a `## Plan` section was written).

The allowed files (spec 085) are not checked when the pull request opens. `--files` is the
plan's `Files:` line, which says what the change touches. What the issue allows stays
`pr_gate.py`'s check at the merge (S-085-4), where a file outside is the maintainer's decision.
`github-issue-resolve`'s Phase 4 still keeps the plan's files within the allowance.

### Spec and revert pull requests

`shipmill spec open` and `shipmill revert open` open their pull request through
`src/shipmill/pr_open.py` in process, on the composed route. Their own checks and prose
refusals stay as they are.

- `spec open` passes its body, `Spec for #N` first, as a spec pull request: no plan is read or
  written, as S-055-17 lets a `Spec for #N` body pass today. This input is the package's alone;
  `pr open` has no flag for it
- `revert open` passes its plan's lines as the typed inputs, so `SERVES_UNLISTED` checks its
  plan as `hold_plan` does today

### `shipmill gh` opens no pull request by hand

In every mode, App or host (`identity = "host"` or `--as-host`), before any token or read,
`shipmill gh` refuses with exit 2 and `PULL_REQUEST_BY_OPERATION` a `pr create` and a `gh api`
POST on `repos/<owner>/<repo>/pulls`, whatever their body holds. It reads the command, not the
body. The refusal comes where spec 150's routing comes today: after spec 037's and spec 082's
identity refusals, so a repo with no identity chosen still exits 2 with their message first
(S-037-1, S-037-2 stand). The message and `fix` name
`shipmill pr open`, and the message names `shipmill spec open` for a spec pull request. The
pull requests the operation composes pass on their own route, as spec 150's records do.

With that, `hold_plan` leaves `src/shipmill/pr_plan.py` and `src/shipmill/cli.py`, and its rule
lives only in the operation. `shipmill gh` no longer reads a write's body for any domain rule.
What it still reads is the routing of spec 143, 147, 150, and this spec, the agent marker and
the size (spec 050), the origin lines (spec 119), the leak check (D-94), and spec 090's
`--status`.

This amends criteria of earlier specs, each named here:

- S-055-17: the plan of an agent's pull request is checked by `pr open` before its write, with
  `PLAN_INCOMPLETE`, `SERVES_UNLISTED`, and `DIRECTION_UNREADABLE`, in every mode, not only as
  the App. A `Spec for #N` body passes through `spec open`, and a repo without
  `docs/product.md` passes with no plan, as before
- S-055-18: the implementer brief says the plan goes in `pr open`'s flags, never in a body file
- S-119-1, S-119-2, S-119-4: a `pr create` by hand ends at `PULL_REQUEST_BY_OPERATION` before
  the origin lines are read. `pr open` writes them as S-119-4 and S-119-5 say, and
  `shipmill gh` still checks them on the composed route
- S-119-14: the skills name `pr open --session` where they told a session to write the origin
  lines into a `shipmill gh pr create` body
- S-037-6: with `identity = "host"` and no `app_id`, a hand `shipmill gh pr create` exits 2
  with `PULL_REQUEST_BY_OPERATION`; `pr open` runs `gh pr create` as the host's login, with no
  `GH_TOKEN`, with the composed body (S-156-14)
- S-037-9: with no `app_id`, `shipmill gh --as-host pr create` exits 2 with
  `PULL_REQUEST_BY_OPERATION`; `pr open --as-host` writes that one pull request as the host's
  login, and the next call without it is refused as before (S-156-14). `--as-host` on every
  other command is unchanged
- S-050-1 and S-050-2, their `pr create` part: a hand `pr create`, with a body flag or without
  one, ends at `PULL_REQUEST_BY_OPERATION`. The pull request `pr open` composes gets the marker
  as its last line, below the origin lines, as S-050-1 says for every create
- S-051-7, its `pr create` part: `pr open`'s write runs with the decider's stored token under
  `author = "decider"`, the decider found from the issues its body closes, by spec 049's
  sources in their order, as `pr create` did; S-051-8 and S-051-9 apply to it unchanged
  (S-156-14)
- S-081-1, its `pr create` part: a hand `pr create` ends at `PULL_REQUEST_BY_OPERATION` before
  the leak check reads it. `pr open` refuses the same text with `LEAK` before any write, its
  message naming the field and the kind of leak, never the term, as spec 147's and spec 150's
  `LEAK` do; the term stays the private file's

D-189 records the move: it refines D-187, adding the opening of a pull request to the writes
their operation makes, and keeps D-34's rule that an agent's pull request carries its plan.

### The skills

- `skills/github-issue-resolve/SKILL.md`: Phase 4 writes the plan's lines for `pr open`'s flags,
  not a `## Plan` section in a body file. Phase 6 opens the pull request with `shipmill pr
  open`, its body file holding the summary, the `Fixes #N` or `Part of #N` line, the test notes,
  and any `Changes answers:` line, with `--session` outside a gate session. A plan updated
  later is still edited in the body with `shipmill gh pr edit`
- `skills/github-issue-triage/references/implementer-brief.md` says the same for the PR body
  and the plan
- `skills/github-pr-triage/references/landing.md`'s replacement pull request opens with
  `pr open`, carrying the old plan's lines as its flags
- `skills/github-pr-triage/references/ci-failures.md` names `pr open --label`, and
  `skills/command-forms.toml` lists `pr open --label` in place of `gh pr create --label`
- No skill file tells a session to open a pull request with `gh pr create` or `shipmill gh pr
  create`

## Acceptance criteria

- S-156-1: In a repo whose default branch has `docs/product.md` listing `G-1`, `pr open --title
  t --body-file b --serves G-1 --files src/a.py --order "o" --proof "p" --session <uuid>`
  opens one pull request whose body is the body file's text, then a `## Plan` section with the
  four lines that `pr_gate.py`'s `plan_problems` accepts, then `Shipmill-Session: <uuid>` and
  `Shipmill-Origin: steered` as its last paragraph. `--json` prints one object with `ok` true,
  `operation` `pr open`, and `result` holding `comment` (the URL), `dry_run`, `label_removed`
  false, and `plan` true
- S-156-2: In that repo, `pr open` with `--files` missing refuses `PLAN_INCOMPLETE` naming
  `--files`, and with `--serves G-9` refuses `SERVES_UNLISTED` with `plan_problems`'s line for
  `G-9`, each before any write; given both faults it reports both in one call
- S-156-3: In a repo whose default branch has no `docs/product.md`, `pr open` with none of the
  four plan flags opens a pull request with no `## Plan` section and `plan` false; with only
  `--serves` it refuses `PLAN_INCOMPLETE`
- S-156-4: A `docs/product.md` that `direction_ids` can't read refuses `DIRECTION_UNREADABLE`
  with `fix` `shipmill product check`, before any write
- S-156-5: With `SHIPMILL_GATE=1` and `SHIPMILL_SESSION` set, `pr open` writes
  `Shipmill-Session: <SHIPMILL_SESSION>` and `Shipmill-Origin: gate`, and refuses
  `ORIGIN_SESSION` when `--session` is given; outside a gate session it refuses `ORIGIN_SESSION`
  with no `--session`, and `--session none` writes `none` with `hand`
- S-156-6: `pr open` refuses `RECORD_MARKER` for a body file holding a `## Plan` heading, a
  `Shipmill-Session:` or `Shipmill-Origin:` line, a `<!-- shipmill... -->` marker line, or a
  `Spec for #N` line (its `fix` naming `shipmill spec open`); `BAD_ARGUMENTS` for an empty title,
  an absolute or `..` path in `--files`, or `--kind` with no plan; and `MENTION`, `TOO_LONG`,
  and `LEAK` over its free text. Each is before any write, and with `--json` a refusal prints
  one object, writes nothing to stderr, and exits 2
- S-156-7: `pr open --kind fix --tests-changed none` writes `- Kind: fix` and `- Tests changed:
  none` under the four plan lines; `--label full-ci` and `--draft` reach the pull request
- S-156-8: `shipmill gh pr create` and `shipmill gh api -X POST repos/<owner>/<repo>/pulls`
  exit 2 with `PULL_REQUEST_BY_OPERATION`, as the App, with `identity = "host"`, and with
  `--as-host`, with a valid plan, no plan, or a `Spec for #N` line in the body, before any
  token or read, and gh never runs; the message and `fix` name `shipmill pr open`. In a
  checkout with no identity chosen, spec 037's refusal still comes first
- S-156-9: `shipmill spec open` opens its `Spec for #N` pull request with no plan through
  `src/shipmill/pr_open.py`, and `shipmill revert open` opens its pull request with its plan
  through it, each with its origin lines; neither is refused by `PULL_REQUEST_BY_OPERATION`.
  Amended by spec 171 (S-171-34): the shared operation is `open_pull` of
  `src/shipmill/ops/pull_open.py`
- S-156-10: `hold_plan` is gone from `src/shipmill/pr_plan.py` and `src/shipmill/cli.py`, and
  `shipmill gh` reads no `pr create` body for a plan
- S-156-11: every code this spec adds is in `Code` with a rule source in `RULES`, and a test
  triggers each and names it (S-143-6)
- S-156-12: `skills/github-issue-resolve/SKILL.md`, `implementer-brief.md`, `landing.md`, and
  `ci-failures.md` name `shipmill pr open` as this spec says, `skills/command-forms.toml` lists
  `pr open --label`, and no skill file tells a session to open a pull request with
  `gh pr create`
- S-156-13: `docs/decisions.md` holds D-189, which refines D-187, as this spec's Behaviour says
- S-156-14: `pr open` writes as the identity `shipmill gh pr create` wrote as: with
  `identity = "host"` and no `app_id` it runs `gh pr create` with no `GH_TOKEN`; with no
  `app_id`, `--as-host` writes that one pull request as the host's login, and with `app_id` set
  `--as-host` exits 2 before any write; with `author = "decider"` it runs with the stored user
  access token of the decider spec 049's sources name for the issues its body closes, and as the
  App after one stderr line when there is none. In every mode the body's last line is
  `<!-- shipmill:agent -->`, below the origin lines

## Out of scope

- Checking the allowed files (spec 085) or the triage verdict's goals (#1767) when the pull
  request opens: both stay `pr_gate.py`'s at the merge
- An edit of a pull request's body as an operation: a plan updated after the pull request
  opens is still a `shipmill gh pr edit`, which reads no plan today
- Coded refusals for `spec open`'s and `revert open`'s own checks
- The gate calling operations in process (shipmill/shipmill#2733) and an MCP adapter (spec 143)

## Decisions relied on

- D-34
- D-54
- D-61
- D-62
- D-65
- D-67
- D-94
- D-187
- D-189

## Issues

- shipmill/shipmill#2867: S-156-1, S-156-2, S-156-3, S-156-4, S-156-5, S-156-6, S-156-7, S-156-14
- shipmill/shipmill#2868: S-156-12, S-156-13
- shipmill/shipmill#2869: S-156-8, S-156-9, S-156-10, S-156-11

## Verification

Each criterion was checked on the code of shipmill/shipmill#3597's pull request: the tests named here ran, and
the code they stand on was read. `pr open` runs from `src/shipmill/commands/pr_open.py` since spec 171.

- S-156-1: `tests/test_pr_open.py`: the body is the text, the plan and the origin lines, the merge gate's own reader takes the plan, and a dry run writes nothing, holds
- S-156-2: `tests/test_pr_open.py`: a missing line and an unlisted goal are named in one call, before any write, holds
- S-156-3: `tests/test_pr_open.py`: without a direction no plan is needed, a whole one is written unchecked, and a part of one is refused, holds
- S-156-4: `tests/test_pr_open.py`: a direction that can't be read names `product check`, and a default branch that can't be resolved is `FAILED`, holds
- S-156-5: `tests/test_pr_open.py`: the origin is the gate's, or the one `--session` names, and any other call is `ORIGIN_SESSION`, holds
- S-156-6: `tests/test_pr_open.py`: each line an operation writes, each bad argument, a mention, a text too long and a leak are refused before any write, holds
- S-156-7: `tests/test_pr_open.py`: the kind, the changed tests, the labels and the draft reach the write, holds
- S-156-8: `tests/test_s156_pull_by_operation.py`: 28 forms of the call, as the App and as the host's login, reach no token, no read and no gh, and a checkout with no identity is refused for that first, holds
- S-156-9: `tests/test_spec_open.py` and `tests/test_revert.py`: both commands open their pull request through `open_pull`, with their origin lines, holds
- S-156-10: `tests/test_s156_pull_by_operation.py`: `src/shipmill/pr_plan.py` is gone, `src/shipmill/cli.py` has no `hold_plan`, and the call is refused with its body unread, holds
- S-156-11: `tests/test_operations.py` holds every `Code` to a rule and a test that triggers it, holds
- S-156-12: `tests/test_s156_skills.py`: the skills name `pr open`, and none tells a session to run `gh pr create`, holds
- S-156-13: `tests/test_s156_skills.py`: D-189 is in `docs/decisions.md`, holds
- S-156-14: `tests/test_pr_open.py`: the host's login, `--as-host`, the decider's token and the App without a decider, holds
