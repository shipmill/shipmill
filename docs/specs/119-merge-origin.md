# S-119: Every merge carries its origin as Shipmill-Session and Shipmill-Origin trailers, and the metrics split merges by origin

status: built
serves: G-1

## Problem

G-1 counts every human step between a new issue and its release, but the record can't tell the
gate's work from a person's. With `[agents] app_id` set, every pull request and every merge is
written as the App's bot, whoever drove it: on one connected repository 77 of 101 merges came
from sessions a person steered while the App authored all of them. ship-watch's weekly metrics
(Human touch, Agent share) read who clicked merge and Claude Code's footer, so a merge from an
unattended gate session and one from a person's steered session read the same.

The accepted plan for G-1 (#1919) filed this as its item W-9 (#2039): every change carries its
origin (a gate session, a person's steered session, or by hand) as a `Shipmill-Session` and a
`Shipmill-Origin` trailer that `shipmill gh pr create` requires, and ship-watch's weekly
metrics split each repository's merges by origin. The plan's check reads "the metrics give each
repository's merges by origin with none unknown" from this split; the project's check issue
(#2172) reads the trailers on the default branch, the refused create, and the weekly split. The
plan's Notes leave where the origin is recorded to this spec, within N-2: the forge holds it,
here in each merge commit's message.

## Behaviour

### The origin

A change's origin is one of three, written as a value of `Shipmill-Origin`:

| Origin | Who made the change | `Shipmill-Session` |
|---|---|---|
| `gate` | A session `shipmill gate` started | The session's id, a UUID; `none` when the gate named none |
| `steered` | A Claude Code session a person started and steers | The session's id, a UUID |
| `hand` | A person, with no agent session | `none` |

A pull request carries its origin as two lines of its body, each on a line of its own and each
once: `Shipmill-Session: <id>` and `Shipmill-Origin: <origin>`, where `<id>` is a UUID in
lowercase hex (`8-4-4-4-12`) or `none`. A merge commit carries the same two as git trailers, in
the trailer block of its message (its last paragraph), where `git log
--format='%(trailers:key=Shipmill-Session,key=Shipmill-Origin)'` reads them.

Adds: `Shipmill-Session`, `Shipmill-Origin`, `SHIPMILL_SESSION`, `--session`, `Merges by origin`

### The gate names its session

`shipmill gate` (`src/shipmill/gate.py`) puts `SHIPMILL_SESSION=<session id>` in each headless
session's `--settings` env, beside `SHIPMILL_GATE=1` (D-82), the same id it passes as
`--session-id`. A session reads as a gate session when its env has `SHIPMILL_GATE=1`, as the
delivery hook already reads it.

### `shipmill gh pr create` requires the origin

In a repo whose `.github/shipmill.toml` sets `[agents] app_id`, `shipmill gh pr create`
(`src/shipmill/app_gh.py`, `src/shipmill/cli.py`) reads the two lines from the body it would
send, before any token, as S-055-17 reads the plan; so does a pull request the API creates
(`gh api` with a `POST` on `repos/<owner>/<repo>/pulls`, its `body` field):

- **In a gate session** a body with neither line gets both, written by shipmill gh as lines of
  their own above the agent marker: `Shipmill-Session: $SHIPMILL_SESSION` (`none` when the env
  has no `SHIPMILL_SESSION`, a session of an older gate) and `Shipmill-Origin: gate`. Its prompt
  doesn't name its id, so the session needn't find it: shipmill gh reads it from the env the
  gate set. A body whose lines name another origin or another session is refused
- **Elsewhere** the body must carry both lines: a person's session writes its own id with
  `steered`, a person with no session writes `none` with `hand`. `gate` is refused there: only a
  session the gate started has that origin
- A refusal exits 2 without running gh, naming each line that is missing, given twice, or out
  of form, by its key

`shipmill spec open` (`src/shipmill/spec_open.py`) and `shipmill revert open`
(`src/shipmill/revert.py`) open their pull request through shipmill gh, so their bodies carry
the two lines too: in a gate session as above, and elsewhere from a new `--session <id|none>`
flag (a UUID writes `steered`, `none` writes `hand`). Outside a gate session without
`--session` they exit 2 naming the flag, before they write anything.

An edit of a pull request's body (`shipmill gh pr edit` with a body, or the API's `PATCH` on
`repos/<owner>/<repo>/pulls/<n>`) keeps the lines its current body carries, as an edit keeps the
agent marker (S-050-3): a new body without them gets them back, and one naming another origin or
session is refused.

### `shipmill gh pr merge` writes the trailers

With `[agents] app_id` set, every `shipmill gh pr merge` (a squash, or a merge commit, D-96)
runs gh with one `--body`: the body it was given (`--body` or `--body-file`), or, given none,
the body GitHub would write for the repo's setting (`default_body` in `src/shipmill/credit.py`,
as S-049-8 builds it). From that body's last paragraph it drops any `Shipmill-Session:` and
`Shipmill-Origin:` line, then adds the two the pull request's body carries at the merge, in the
trailer block (`with_trailers`), after any credit trailer spec 049 or 051 adds. A pull request
whose body carries no valid pair:

- by a person (a GitHub `User` whose login doesn't end in `[bot]`) whose body has no agent
  marker: `Shipmill-Origin: hand`, `Shipmill-Session: none`
- any other (the App's or another bot's, opened before this spec's release): `Shipmill-Origin:
  unknown`, `Shipmill-Session: none`, with the stderr line `origin: #<n> names none; written as
  unknown`

`--subject` reaches gh unchanged. A merge is never refused for its origin. The merge API's
`PUT` through shipmill gh, which can't write the body, is refused in every repo with
`[agents] app_id`, naming `shipmill gh pr merge <n> --<method>`, as S-049-10 refuses it under
`[agents] author` or `credit` today.

This changes four criteria that held a merge's arguments unchanged: S-050-6 (a merge's
arguments handed to gh exactly as given), S-049-2 (credit off: gh's arguments unchanged, no
record of the pull request read), S-049-7's last clause (a pull request no record names merged
with its arguments unchanged) and S-051-2 (neither `author` nor `credit`: gh's arguments
unchanged). Under this spec such a merge reads the pull request's body, author and commits and
the repo's commit-message setting, and runs gh with the `--body` above; it still reads no
review, comment, issue, or label for the credit, and names no decider.

The refused `PUT` replaces, for an App merge, the merge-API `PUT` part of four criteria that held
that route as a merge: S-030-13 (the `never` zone's hold) and S-030-23 (the `needs-decision`
label's hold), S-055-1 (the merge runs `pr_gate.py`) and S-055-2 (the merge pinned to the head it
judged, the `PUT` with `sha=H`). Each of these runs as the App on `shipmill gh pr merge` alone
(#2627).

### Merges by origin in metrics.py

`skills/github-ship-watch/scripts/metrics.py` gains one measure over the pull requests merged in
the window (the ones Human touch counts), listed right after Decided work written as the
decider in the table, the markdown, and the JSON's `measures` list. No other measure changes.

| Measure | Value | Unit |
|---|---|---|
| Merges by origin | `gate` merges / merges | `ratio` |

- A merge's origin is read from its merge commit's message alone: its last paragraph, when every
  line of it is a trailer (`Token: value`), carrying exactly one `Shipmill-Origin` whose value is
  `gate`, `steered`, or `hand`. Anything else counts as `unknown`: no trailer, two, another
  value (`unknown` included), or a pull request GitHub gives no merge commit. The pull request's
  body is never read for it, so the counts match what `git log` reads on the default branch
- Its text reads `<value as a percent> gate`, and its detail `<gate> gate, <steered> steered,
  <hand> by hand, <unknown> unknown of <merges> merges`. With no pull request merged in the
  window it reads "no data" with a null value and the detail `no PR merged in the window`
- Its JSON carries `merges`, `gate`, `steered`, `hand`, and `unknown`, and a `pulls` list, one
  entry per merge in the window, sorted by number: `{"number", "sha", "origin", "session"}`, the
  sha the merge commit's (null when GitHub gives none) and `session` the `Shipmill-Session`
  trailer's value (null without one), so a checker can compare the counts with `git log` merge
  by merge
- It reads the merge commit's `message` beside its `oid`, for the pull requests merged in the
  window only, through gh as metrics.py reads everything else (N-2)

The weekly metrics post (`metrics.py <repo> --markdown`, github-ship-watch) carries the row
with the others, so each repository's weekly post gives its merges by origin.

### The skills

`skills/github-issue-resolve/SKILL.md` and
`skills/github-issue-triage/references/implementer-brief.md`, the two that tell a session to
open a pull request with `shipmill gh pr create`, gain a line saying that the body carries the
two lines: in a gate session shipmill gh writes them; in a person's session the session writes
`Shipmill-Session: ${CLAUDE_SESSION_ID}` (the id Claude Code puts in a skill's text there) and
`Shipmill-Origin: steered`. `skills/github-ship-watch/SKILL.md` names Merges by origin where it
lists metrics.py's measures.

## Acceptance criteria

- S-119-1: With `[agents] app_id` set and no `SHIPMILL_GATE` in its env, `shipmill gh pr create` (and `gh api` `POST` on `repos/<owner>/<repo>/pulls` through shipmill gh) exits 2 without running gh and before any token when the body it would send lacks a `Shipmill-Session:` or `Shipmill-Origin:` line, carries one twice, or gives one out of form (an origin other than `gate`, `steered`, `hand`; a session other than a lowercase UUID or `none`; `steered` with `none`; `hand` with a UUID), printing each such key; with both lines well formed it runs gh with the body as given
- S-119-2: With no `SHIPMILL_GATE` in its env, `shipmill gh pr create` with `Shipmill-Origin: gate` exits 2 without running gh, saying only a session the gate started writes that origin
- S-119-3: A headless session `shipmill gate` starts has `SHIPMILL_SESSION` set to the id it passes as `--session-id`, beside `SHIPMILL_GATE=1`, in its `--settings` env
- S-119-4: With `SHIPMILL_GATE=1`, `shipmill gh pr create` with a body carrying neither line runs gh with a body carrying `Shipmill-Session: <SHIPMILL_SESSION>` and `Shipmill-Origin: gate`, each on a line of its own, above the agent marker (`Shipmill-Session: none` when `SHIPMILL_SESSION` is unset); a body whose lines name another origin or another session exits 2 without running gh, naming both values
- S-119-5: `shipmill spec open` and `shipmill revert open` open their pull request with both lines: with `SHIPMILL_GATE=1` as S-119-4 says; elsewhere `--session <uuid>` writes that id with `steered` and `--session none` writes `none` with `hand`; outside a gate session with no `--session` they exit 2 naming `--session` before any push or write
- S-119-6: An edit of a pull request's body through shipmill gh (`gh pr edit` with `--body` or `--body-file`, or `gh api` `PATCH` with a `body` field on `repos/<owner>/<repo>/pulls/<n>`, or on `repos/<owner>/<repo>/issues/<n>` whose record carries GitHub's `pull_request` key, its path read without case) whose new body lacks the two lines runs gh with the current body's lines added back; one whose lines name another origin or session than the current body's exits 2 without running gh
- S-119-7: With `[agents] app_id` set, `shipmill gh pr merge <n>` with `--squash` or `--merge` runs gh with one `--body`: the given body, or with none given the body `default_body` builds for the repo's commit-message setting, with every `Shipmill-Session:` and `Shipmill-Origin:` line removed from its last paragraph and the pull request's two lines added to its trailer block after any credit trailer, so `git interpret-trailers --parse` on the resulting message prints exactly one of each; `--subject` reaches gh unchanged. This replaces S-050-6 for a merge, and S-049-2, the last clause of S-049-7, and S-051-2 for such a merge, which held gh's arguments unchanged
- S-119-8: A merge of a pull request whose body carries no well-formed pair writes `Shipmill-Origin: hand` and `Shipmill-Session: none` when its author is a GitHub `User` whose login doesn't end in `[bot]` and its body has no agent marker as a line of its own, and otherwise `Shipmill-Origin: unknown` and `Shipmill-Session: none` with the stderr line `origin: #<n> names none; written as unknown`; neither case refuses the merge
- S-119-9: With `[agents] app_id` set and no `[agents] author` or `credit`, `gh api -X PUT repos/<owner>/<repo>/pulls/<n>/merge` through shipmill gh exits 2 before any token, naming `shipmill gh pr merge <n> --<method>` with the method `[agents] merge` names (`squash` without it), as S-049-10 does with credit on. This replaces the merge-API `PUT` part of S-030-13, S-030-23, S-055-1, and S-055-2 for an App merge (#2627)
- S-119-10: `metrics.py --json` lists Merges by origin right after Decided work written as the decider, with unit `ratio`, `value` the gate merges over the merges, and the keys `merges`, `gate`, `steered`, `hand`, `unknown`, and `pulls`; with no pull request merged in the window it reads "no data" with a null value and the detail `no PR merged in the window`
- S-119-11: Over a scripted forge, metrics.py counts a merge under the origin of the one `Shipmill-Origin` trailer in its merge commit message's last paragraph when every line there is a trailer and the value is `gate`, `steered`, or `hand`, and counts as `unknown` a merge with no such trailer, with two, with another value, with the trailer only above the last paragraph, only in the pull request's body, or with no merge commit
- S-119-12: The `pulls` list has one entry per pull request merged in the window, sorted by number, `{"number", "sha", "origin", "session"}`, `session` the `Shipmill-Session` trailer's value or null; the text and markdown detail read `<gate> gate, <steered> steered, <hand> by hand, <unknown> unknown of <merges> merges`
- S-119-13: metrics.py reads the merge commit messages only for pull requests merged in the window, and from no source but GitHub's API through gh
- S-119-14: `skills/github-issue-resolve/SKILL.md` and `skills/github-issue-triage/references/implementer-brief.md` each name `Shipmill-Session` and `Shipmill-Origin` where they tell a session to run `shipmill gh pr create`, with `${CLAUDE_SESSION_ID}` and `steered` for a person's session and shipmill gh writing them in a gate session; `skills/github-ship-watch/SKILL.md` names Merges by origin among metrics.py's measures; `skills/github-ship-watch/SKILL.md`'s upgrade and direction pull requests, `skills/product-intake/SKILL.md`'s goal-met pull request and `skills/github-pr-triage/references/landing.md`'s replacement pull request name the two lines the same way, and `skills/github-issue-triage/SKILL.md`'s spec-gate summary names `--session` (#2744)

## Out of scope

- Merges made outside shipmill gh, such as on GitHub's web page: GitHub writes their message,
  with no origin trailers, so metrics.py counts them `unknown`, and each one counts against
  step 1 of the project's check (#2172), which reads none unknown. A maintainer's own merge
  goes through `shipmill gh pr merge` too, so it carries its origin like any other; nothing
  changes the repository's commit-message setting
- Sessions of a gate in a mode other than headless (`claude --bg`), whose id is known only after
  they start: they get no `SHIPMILL_SESSION`, so their pull requests carry what the skills write
  for a person's session until a follow-up names their id. shipmill's own gate runs headless
- Commits pushed to the default branch without a pull request (the release workflow's): they
  are no merge, and the plan's check reads merges
- Rewriting merge commits already on the default branch
- A registry metric for the gate's share (spec 027) or a measure on it in `docs/product.md`:
  the direction changes only by the maintainer (D-34)
- A table across every connected repository at once: each repository's weekly post reads its
  own, as spec 109 has it

## Decisions relied on

- D-14
- D-34
- D-62
- D-82
- D-96

## Issues

The build issues, filled in once they are filed: one `- owner/repo#N: S-NNN-1, S-NNN-2` per
line, naming the criteria that issue delivers. Each criterion belongs to exactly one.

- shipmill/shipmill#2202: S-119-1, S-119-2, S-119-3, S-119-4, S-119-6
- shipmill/shipmill#2205: S-119-5
- shipmill/shipmill#2203: S-119-7, S-119-8, S-119-9
- shipmill/shipmill#2204: S-119-10, S-119-11, S-119-12, S-119-13
- shipmill/shipmill#2206: S-119-14

## Verification

Checked on main at d3edfbec, where #2329 landed the last three build issues (#2202, #2205,
#2206), and again at fc2ba430, which changes no code these criteria read. `specs.py coverage
--spec 119` names a test for every criterion, and the 177 tests matching `s119` pass. The checks
below ran the command or read the file and output; `shipmill gh pr create` ran with gh's
`--dry-run` and the spec PR and revert refusals exit before any write, so nothing was written to
GitHub.

- S-119-1: outside a gate session, `shipmill gh pr create --dry-run --body-file <file>` with a
  body holding a valid `## Plan` and no origin lines exits 2 listing `Shipmill-Session: missing`
  and `Shipmill-Origin: missing`, and one giving `Shipmill-Origin` twice exits 2 with
  `Shipmill-Origin: given 2 times`, gh never running; holds
- S-119-2: the same create with `Shipmill-Session: none` and `Shipmill-Origin: gate` exits 2
  saying `gate` is written only by a session shipmill gate started; holds
- S-119-3: read `ClaudeCli.start` in `src/shipmill/gate.py`: `gate_env` holds `SHIPMILL_GATE`,
  the maintainer, and `SHIPMILL_SESSION: str(session)`, the same `uuid` it passes as
  `--session-id`; holds
- S-119-4: with `SHIPMILL_GATE=1` and a `SHIPMILL_SESSION` UUID, the dry-run create of a body with
  neither line sends `Shipmill-Session: <that UUID>` and `Shipmill-Origin: gate`, each on a line
  of its own, as the text's last paragraph above `<!-- shipmill:agent -->`; a body naming another
  session with `steered` exits 2 naming both pairs; holds
- S-119-5: outside a gate session, `shipmill spec open docs/specs/119-merge-origin.md --issue
  2039` and `shipmill revert open 2329 --run <URL>` without `--session` each exit 2 naming
  `--session` with "Nothing was written", and `--session nope` exits 2 as no session id; no
  `spec/119*` or `revert/*` branch reached origin. The UUID and `none` cases read through the
  tests' scripted hub, `test_s119_5_*`; holds
- S-119-6: the body edits of #2738 and #2329 through `shipmill gh pr edit --body-file` on
  2026-12-13 kept #2738's pair as given and let #2329, opened before spec 119 with no pair, gain
  one; the dropped-lines and other-pair cases read through `test_s119_6_*`, passing; holds
- S-119-7: every merge on main's first-parent line since #2623 (50d4e707 to fc2ba430) has
  exactly one `Shipmill-Session` and one `Shipmill-Origin` in `git interpret-trailers --parse`;
  #2329's d3edfbec carries `Shipmill-Session: dd962fe8-…` and `Shipmill-Origin: steered`, from
  its body. Release commits carry none, being no merge (Out of scope); holds
- S-119-8: the App's pull requests opened before spec 119 without a pair, such as #2741
  (fc2ba430) and #2736 (01bed71f), merged with `Shipmill-Origin: unknown` and
  `Shipmill-Session: none`, none refused; the `hand` case and the stderr line read through
  `test_s119_8_*`; holds
- S-119-9: `shipmill gh api -X PUT repos/shipmill/shipmill/pulls/2329/merge` exits 2 naming
  `shipmill gh pr merge 2329 --squash`, before any token; holds
- S-119-10: `metrics.py shipmill/shipmill --days 2 --json` lists Merges by origin right after
  Decided work written as the decider, unit `ratio`, value 0.0 (0 gate of 71), with `merges`,
  `gate`, `steered`, `hand`, `unknown` and `pulls`; the empty window reads through
  `test_s119_10_*`; holds
- S-119-11: over those 71 merges, each `pulls` entry's origin equals what `git log
  --format='%(trailers:key=Shipmill-Origin,valueonly)'` reads on its merge commit (one valid
  value, else `unknown`): 0 mismatches, 3 steered (#2329, #2738, #2739) and 68 unknown; holds
- S-119-12: `pulls` has 71 entries sorted by number, each `{"number", "sha", "origin",
  "session"}`, the steered ones naming their `Shipmill-Session`; the text and markdown rows read
  `0 gate, 3 steered, 0 by hand, 68 unknown of 71 merges`; holds
- S-119-13: read `metrics.py`: the merge commit's `message` is asked in the `decided` fragment of
  the batched `pullRequest(number:)` query, for the pull requests merged in the window only, and
  every read goes through `gh api graphql`; it runs no git; holds
- S-119-14: `skills/github-issue-resolve/SKILL.md` Phase 6 step 3 and
  `skills/github-issue-triage/references/implementer-brief.md` name `Shipmill-Session:
  ${CLAUDE_SESSION_ID}` and `Shipmill-Origin: steered` for a person's session and leave the lines
  to shipmill gh in a gate session; `skills/github-ship-watch/SKILL.md` names merges by origin
  among metrics.py's measures; holds
