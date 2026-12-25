# S-154: Coded refusals for shipmill gh's merge holds and pr_gate.py

status: built
serves: G-23

## Problem

shipmill/shipmill#2732, a later slice of spec 143 (shipmill/shipmill#2727), and the gap
shipmill/shipmill#2622 describes. Spec 143 gave the relay family's refusals one shape: a stable
code, the rule's source, the fix as a command, and who takes the next step. Spec 147 does the same
for progress and waits, and spec 150 (open) for the holds of `shipmill gh` that parse a write's
body. Two kinds of refusal are still prose only:

- **`shipmill gh`'s merge holds, which read no body.** `hold_short_head` (S-030-24),
  `hold_method` (S-072-6), and the merge gate: `_hold_never` in `src/shipmill/cli.py` (S-030-13,
  S-030-23), `_gate_login`, and `hold_gate` in `src/shipmill/merge_gate.py` (S-055-1 to S-055-3,
  S-056-8). Each raises a `ReleaseError`, printed as `shipmill: <message>`
- **`pr_gate.py`'s verdicts and reason lines.** github-pr-triage's gate,
  `skills/github-pr-triage/scripts/pr_gate.py`, prints a verdict line per pull request and the
  reasons under it (`  unreviewed: ...`, `  files: ...`, `  needs-decision: ...`), and exits with
  its verdict's number. It has no `--json`, and no line says whose step it is

On 2026-12-11 (#2622) a relaying session read `UNREVIEWED ... the review of <head> on record
names no writer; review it again, then record it with shipmill review record` as its own step,
and offered to review and record the pull request itself. The step was a gate session's. A code
and a `next` field would have told it so.

## Behaviour

Adds: `pr_gate.py --json`, `SHORT_HEAD`, `METHOD_NOT_ALLOWED`, `LEVELS_UNREADABLE`, `MERGE_OTHER_REPO`, `DECISION_LABELLED`, `ZONE_NEVER`, `GATE_NO_VERDICT`, `GATE_NOT_READY`, `GATE_QUEUED`, `HEAD_MOVED`, `HEAD_CHECK_FAILED`, `HEAD_CHECK_PENDING`, `NO_CHECKS`, `MERGEABILITY_PENDING`, `PR_CLOSED`, `HEAD_CONFLICTS`, `BASE_CHECK_FAILED`, `BASE_CHECK_RERUNNING`, `PLAN_REFUSED`, `SERVES_OTHER_GOAL`, `CLOSES_PART_OF`, `CLOSES_CHECKED_ISSUE`, `CLOSES_PULL_REQUEST`, `CLOSES_OTHER_ISSUE`, `DEPENDABOT_NUMBER`, `SPEC_NO_ISSUE`, `APPROVED_SPEC_CHANGED`, `ZONE_ASK`, `DIRECTION_EDIT`, `PROTECTED_AREA`, `ISSUE_QUESTION_OPEN`, `ANSWER_DIFFERS`, `ANSWER_NOT_RECOMMENDED`, `RELAY_UNCOUNTED`, `QUESTION_NO_HEAD`, `ACCEPTED_SPEC_UNDECIDED`, `FILE_OUTSIDE`, `ALLOWANCE_UNREADABLE`, `ALLOWANCE_CUT_OFF`, `ALLOWANCE_EDITED`, `VETO_OPEN`, `VETO_CUT_OFF`, `UNREVIEWED_HEAD`, `REVIEW_REFUSES`, `REVIEW_UNCONFIRMED`, `REVIEW_NO_WRITER`, `COMMITS_UNREAD`, `REVIEWER_PUSHED`, `COMMIT_WITHOUT_SESSION`, `BEHIND_BASE`, `REVERT_HELD`, `INCIDENT_HOLDS`, `WINDOW_CLOSED`, `WINDOW_SPACING`, `DRAFT_OWN`, `DRAFT_PERSON`.

Every code here joins `Code` in `src/shipmill/operations.py` with its rule source in `RULES`, and
each refusal is a `Refusal` with spec 143's fields: `code`, `rule`, `message`, `fix`, `next`
(S-143-1, S-143-3). A code is never renamed and a retired one never reused. One code keeps one
rule: where a rule here is the same as one another spec codes, the code is shared, and where it
differs the name differs. So `HEAD_CHECK_PENDING` is not spec 150's `CHECKS_PENDING`, which
refuses a question, and `ALLOWANCE_UNREADABLE` is not spec 150's `FILES_UNREADABLE`, which
refuses a write. `next` names the role whose step it is (`you`, `maintainer`, `gate`), as spec
143 defines it. Whether the caller holds that role is #2622's caller-relative answer, which
stays out of scope.

### How this divides with spec 150

Spec 150 covers every hold of `shipmill gh` that reads the body of the write it refuses:
`QUESTION_BY_OPERATION`, `DECIDED_BY_OPERATION`, `VERDICT_BY_OPERATION`, `RELAY_BY_OPERATION`,
and the operations those route to. This spec covers the holds that read no body: the merge
command's arguments, the repo's settings, the pull request's labels and zones, and
`pr_gate.py`'s verdict. Neither spec codes the other's holds. `hold_label` reads the item's
comments for a label edit and is neither spec's (Out of scope). Where both name a rule, they name
it alike: the `needs-decision` label on a pull request being merged is `DECISION_LABELLED`
here, and spec 150 adds no code for it.

### What stays the same

- **Exit codes.** `shipmill gh` still exits 2 on every refusal here, and gh never runs.
  `pr_gate.py`'s exit numbers stay as its docstring lists them: 0 READY, 1 FAILED or a gh
  failure, 2 a state it can't judge, 3 PENDING, 4 BLOCKED, 5 NEEDS_DECISION, 6 REFUSED, 7
  MAINTAINER_ONLY, 8 DRAFT, 9 UNREVIEWED, 10 QUEUED. Its ranking across several pull requests
  stays, and so do `--wait`'s polling and `--park`'s writes
- **`pr_gate.py`'s prose, byte for byte.** Without `--json` the gate prints what it prints
  today: the verdict line (`#<n> <VERDICT> state=... head=... checks=...`) and every line under
  it, unchanged. Its codes are carried only in `--json`. So the lines that decisions and built
  criteria fix stay as they are: D-93's `needs-decision: relay not counted: format`, D-106's
  `files: the allowance on #N changed after this pull request opened`, S-055-5's
  `needs-decision:` lines, S-085-4's `files:` lines, S-118's `unreviewed:` lines, and the
  phrases `skills/github-pr-triage/SKILL.md` and `skills/github-pr-triage/references/landing.md`
  quote, such as `behind: the head lacks origin/<base> at <sha7>`
- **`shipmill gh`'s messages, word for word, after a code.** `shipmill gh` prints
  `shipmill: <CODE>: <message>` on stderr, through `run()`'s handling of `Refused` (S-143-3).
  The prefix changes nothing a reader matches. The criteria of these holds (S-030-13, S-030-23,
  S-030-24, S-055-1 to S-055-3, S-056-8, S-072-6) and D-96 fix what a message names (the value,
  the zone, the label, the setting, both heads), or a phrase inside it (S-055-1's `is refused:
  pr_gate.py reads #<n> <VERDICT>`), never what the line starts with. All of that stays in the
  message as today. No code under `src/shipmill/`, `skills/` or `hooks/` reads `shipmill gh`'s
  stderr by its start, and spec 143 already prints the relay family's refusals this way
- **The readers.** No code but `src/shipmill/merge_gate.py` parses `pr_gate.py`'s output, and
  it reads the `--json` object once this spec's `pr_gate.py` part lands (below)
- **The gate's tick record** keeps a refusal's `fix` as before, since `Refused` is a
  `ReleaseError` whose `fix` is its first refusal's (spec 048)
- **`Queued`.** It becomes a `Refused` with `GATE_QUEUED`, and the merge still adds the land
  window's `queued_label` before exiting 2 (S-056-8)

### `shipmill gh`'s merge holds

Each raises `Refused` with one refusal. `<n>` is the pull request, and `<version>` the CLI's pin
(D-160):

| Code | Hold | Rule | fix | next |
|---|---|---|---|---|
| `SHORT_HEAD` | `hold_short_head`: a `--match-head-commit` or `sha` field that isn't 40 hex characters | S-030-24 | `gh pr view <n> --json headRefOid -q .headRefOid` | you |
| `METHOD_NOT_ALLOWED` | `hold_method`: a method the repo's settings don't allow | S-072-6 | the other method's merge when one lands it (`uvx shipmill==<version> gh pr merge <n> --merge` or `--squash`), else null | maintainer when the method is the one `[agents] merge` names, or squash with no key (its default), since only a setting clears it (D-96); you when the other method lands it (a stack's base, or a method the setting doesn't name) |
| `LEVELS_UNREADABLE` | `_hold_never`: origin is no GitHub repo, `origin/HEAD` is unset, or the default branch has no `.github/shipmill.toml` | S-030-13 | `git -C <top> remote set-head origin --auto` for an unset `origin/HEAD`, else null | you; maintainer for a missing config, which lands only through the maintainer's merge |
| `MERGE_OTHER_REPO` | `_hold_never`: the pull request is in another repo than the checkout's origin | S-030-13 | null | you |
| `DECISION_LABELLED` | `_hold_never`: the pull request carries `needs-decision` | S-030-23 | null | maintainer |
| `ZONE_NEVER` | `_hold_never`: a `never` zone | D-48 (the refusal names S-030-13) | null | maintainer |
| `GATE_NO_VERDICT` | `hold_gate`: `pr_gate.py` can't start, prints no verdict for `<n>` (no verdict line, or with `--json` no object or no entry for `<n>`), or reads READY with no full head | S-055-3 | null | you |
| `GATE_NOT_READY` | `hold_gate`: `pr_gate.py` reads a verdict other than READY or QUEUED | S-055-1 | the `fix` of the first refusal in `<n>`'s `refusals` in `pr_gate.py --json` | that refusal's `next` |
| `GATE_QUEUED` | `hold_gate`: `pr_gate.py` reads QUEUED, exit 10 | S-056-8 | null | gate |
| `HEAD_MOVED` | `hold_gate`: the merge pins another head than the one `pr_gate.py` read READY | S-055-2 | `gh pr view <n> --json headRefOid -q .headRefOid` | you |

`_gate_login`'s refusal (the App's bot login can't be read) is a read that failed, so it is
`FAILED` (S-143-5). `GATE_NOT_READY`'s message stays `<command> is refused: pr_gate.py reads
#<n> <VERDICT> (exit <code>)` followed by the gate's verdict line and the lines under it, as the
gate prints them without `--json`.

Once this spec's `pr_gate.py` part lands, `hold_gate` runs the gate with `--json` and reads `<n>`'s
entry in the object: its `verdict`, its `head`, its `lines` for the message above, and its
`refusals`, whose first entry gives `GATE_NOT_READY`'s `fix` and `next`. `refusals` lists in one
order, which both `--json` and the merge use: first the conditions the verdict line names
(`PR_CLOSED`, `HEAD_CONFLICTS`, `MERGEABILITY_PENDING`, in that order), then the refusals of the
lines under the verdict line, in the order the gate prints those lines. Until then the
`shipmill gh` part reads the prose as today, and `GATE_NOT_READY`'s `fix` is null and its `next`
`you`.

### `pr_gate.py`'s refusals

Every condition that keeps a pull request from READY gets a code, carried in `--json` only. The
Line column names the prose line the same condition prints, unchanged, so a reader can pair the
two. `fix` names commands in their pinned form. The gate's own command is named as the skills
name it when this part is built, which is the CLI command spec 148 gives the script (S-148-1),
written `<pr-gate>` here:

| Code | Line | Rule | fix | next |
|---|---|---|---|---|
| `HEAD_CHECK_FAILED` | `failed:` | S-154-5 | null | gate |
| `HEAD_CHECK_PENDING` | `pending:` | S-154-5 | `<pr-gate> <n> --wait` | you |
| `NO_CHECKS` | `no checks:` | S-154-5 | null | gate; maintainer when `--park` parked the pull request in this run (its `parked:` line names the missing pull-request CI, D-178) |
| `MERGEABILITY_PENDING` | none (verdict line `mergeable=UNKNOWN`) | S-154-5 | `<pr-gate> <n> --wait` | you |
| `PR_CLOSED` | none (verdict line `state=` not `OPEN`) | S-154-5 | null | maintainer |
| `HEAD_CONFLICTS` | none (verdict line `mergeable=CONFLICTING`) | S-154-5 | null | gate |
| `BASE_CHECK_FAILED` | `base: red:` | D-75 | null | gate |
| `BASE_CHECK_RERUNNING` | `base: pending:` | D-75 | `<pr-gate> <n> --wait` | you |
| `PLAN_REFUSED` | `refused:`, a `## Plan` problem | S-024-7 | `uvx shipmill==<version> gh pr edit <n> --body-file <file>` | gate |
| `SERVES_OTHER_GOAL` | `refused:`, `Serves:` names none of the verdict's goals | S-154-5 | `uvx shipmill==<version> gh pr edit <n> --body-file <file>` | gate |
| `CLOSES_PART_OF` | `refused:`, a keyword closes a `Part of` issue | D-79 | null | gate |
| `CLOSES_CHECKED_ISSUE` | `refused:`, a keyword closes an open issue with a `## Check` | D-79 | null | gate |
| `CLOSES_PULL_REQUEST` | `refused:`, a keyword closes an open pull request | S-154-5 | null | gate |
| `CLOSES_OTHER_ISSUE` | `refused:`, a pull request that adds a spec closes an open issue other than the one the spec was written for (#3318) | S-053-15 | null | gate |
| `DEPENDABOT_NUMBER` | `refused:`, a Dependabot alert written as `#N` | S-154-5 | null | gate |
| `SPEC_NO_ISSUE` | `spec:`, a spec pull request naming no open feature issue | S-053-9 | `uvx shipmill==<version> gh pr edit <n> --body-file <file>` | gate |
| `APPROVED_SPEC_CHANGED` | `spec:`, a change to approved Behaviour | D-81 | null | maintainer |
| `ZONE_NEVER` | `maintainer-only:` | D-48 | null | maintainer |
| `ZONE_ASK` | `needs-decision:`, an `ask` zone | D-48 | null | maintainer |
| `DIRECTION_EDIT` | `needs-decision:`, a direction edit without `[agents]` | D-34 | null | maintainer |
| `PROTECTED_AREA` | `needs-decision:`, a Protected areas glob without `[agents]` | D-34 | null | maintainer |
| `ISSUE_QUESTION_OPEN` | `needs-decision:`, `#N waits on its question` | S-154-5 | null | maintainer |
| `ANSWER_DIFFERS` | `needs-decision:`, `answered at <sha7>, and the change differs since` | S-055-5 | null | gate |
| `ANSWER_NOT_RECOMMENDED` | `needs-decision:`, the answer takes another option | S-055-5 | null | gate |
| `RELAY_UNCOUNTED` | `needs-decision:`, `relay not counted: <reason>` | D-93 | null | gate |
| `QUESTION_NO_HEAD` | `needs-decision:`, the question names no head | S-055-5 | null | gate |
| `ACCEPTED_SPEC_UNDECIDED` | `needs-decision: accepted-spec:` | S-067-8 | null | gate |
| `FILE_OUTSIDE` | `files:`, a path outside the allowed files, and the `and <k> more` line | S-085-4 | `uvx shipmill==<version> decision ask <n> --to <maintainer> --zone scope --question '<the files>' --option ... --option ...` (amended in #3515) | maintainer |
| `ALLOWANCE_UNREADABLE` | `files:`, `#N's allowed files can't be read` | S-085-8 | null | maintainer |
| `ALLOWANCE_CUT_OFF` | `files:`, the thread cut off at 100 comments | S-085-8 | null | maintainer |
| `ALLOWANCE_EDITED` | `files:`, the allowance changed after the pull request opened | D-106 | null | maintainer |
| `VETO_OPEN` | `decided:`, `vetoed by ...` | D-48 | null | gate |
| `VETO_CUT_OFF` | `decided:`, the thread cut off at 100 comments | S-154-5 | null | maintainer |
| `UNREVIEWED_HEAD` | `unreviewed:`, no review of the head on record | D-132 | null | gate |
| `REVIEW_REFUSES` | `unreviewed:`, a refuse record on confirmed findings | S-075-7 | null | gate |
| `REVIEW_UNCONFIRMED` | `unreviewed:`, a refuse record no second reviewer checked | S-075-7 | null | gate |
| `REVIEW_NO_WRITER` | `unreviewed:`, the record names no writer | S-118-11 | null | gate |
| `COMMITS_UNREAD` | `unreviewed:`, 250 commits or more | S-118-13 | null | maintainer |
| `REVIEWER_PUSHED` | `unreviewed:`, the writer pushed a commit | S-118-9 | null | gate |
| `COMMIT_WITHOUT_SESSION` | `unreviewed:`, a commit names no session | S-118-12 | null | maintainer |
| `BEHIND_BASE` | `behind:` | D-119 | `uvx shipmill==<version> gh pr update-branch <n>` | gate |
| `REVERT_HELD` | `revert:` | S-079-12 | null | maintainer |
| `INCIDENT_HOLDS` | `incident:` | S-154-5 | null | gate |
| `WINDOW_CLOSED` | `queued:`, the window closed | S-056-4 | null | gate |
| `WINDOW_SPACING` | `queued:`, `spacing:` | S-056-5 | null | gate |
| `DRAFT_OWN` | `draft:`, the App's own | D-67 | `uvx shipmill==<version> gh pr ready <n>` | gate |
| `DRAFT_PERSON` | `draft:`, a person's | D-67 | null | maintainer |

A code shared with the merge holds (`ZONE_NEVER`) is the same rule read in two places. The three
conditions with no reason line (`MERGEABILITY_PENDING`, `PR_CLOSED`, `HEAD_CONFLICTS`) are named
by the verdict line's `state=` and `mergeable=` fields, and no line is added for them. The rules recorded only in issues so far (#1776, #1767, #1321, #1942, #1330, #1481, and
the gate's first rules for checks and state) get their source in S-154-5, so no code has a null
rule.

### `pr_gate.py --json`

With `--json`, `pr_gate.py` prints exactly one JSON object on stdout after its last pass (after
`--wait` and `--park`, as the prose is printed), writes nothing to stderr, and exits with the
same code it exits with today:

```json
{"ok": false, "operation": "pr-gate", "exit": 9,
 "prs": [{"number": 90, "verdict": "UNREVIEWED", "exit": 9, "state": "OPEN",
          "mergeable": "MERGEABLE", "base": "main", "head": "<sha>",
          "refusals": [{"code": "REVIEW_NO_WRITER", "rule": "S-118-11",
                        "message": "the review of <sha7> on record names no writer; ...",
                        "fix": null, "next": "gate"}],
          "lines": ["#90 UNREVIEWED state=OPEN mergeable=MERGEABLE base=main head=<sha> ...",
                    "  unreviewed: the review of <sha7> on record names no writer; ..."]}]}
```

- `ok` is true only when `exit` is 0. `exit` is the code it exits with; each pull request's
  `exit` is its own verdict's number
- `refusals` lists every coded condition of the pull request in one order: first the conditions
  the verdict line names (`PR_CLOSED`, `HEAD_CONFLICTS`, `MERGEABILITY_PENDING`, in that order),
  then the refusals of the lines under the verdict line, in the order the gate prints those
  lines. A READY pull request has none. `message` is the text of the condition's line after its
  `<kind>: ` (for the three without a line, a sentence naming the field and its value)
- `lines` holds the pull request's verdict line and every line under it, byte for byte as the
  gate prints them without `--json`, the lines that refuse nothing (`base: repairs:`,
  `parked:`, `accepted:`, `notify:`) included
- A state the gate can't judge (exit 2) prints the object with `prs` empty and one `FAILED`
  refusal at the top level, under `refusals`, holding the message it prints today after
  `pr_gate: `. A gh failure (exit 1, `pr_gate: gh failed for #<n>: ...`) does the same with exit
  1. Bad arguments are argparse's, exit 2 on stderr, as today
- Text read from GitHub (a title, a body, a comment) enters `message` only as the reason line
  quotes it today, and never enters `fix` (S-143-3's rule)

### Where `pr_gate.py`'s part is built

`pr_gate.py` can import `shipmill.operations` only once its logic is package code. Spec 148
moves it there (S-148-9, shipmill/shipmill#2771), and D-185 makes every rule package code. Its
file at `skills/github-pr-triage/scripts/pr_gate.py` stays as the guard and the shim. This spec's
`pr_gate.py` part is built on that moved module, after #2771 lands, and adds `--json`; spec
148's move changes nothing. Before the move, no second list of codes is written into the script.
The `shipmill gh` part needs no move and is built first, reading the gate's prose as today. The
`pr_gate.py` part then switches `hold_gate` to `--json`, as above.

### The skills

- `skills/github-pr-triage/SKILL.md` (hard rule 1) and
  `skills/github-pr-triage/references/landing.md` say that `pr_gate.py --json` gives each
  refusal's code, `fix` and `next`, that a refusal whose `next` is `gate` or `maintainer` is no
  step for a session that relays an answer, and that a `shipmill gh` refusal's line starts with
  its code. The lines they quote stay as they are

## Acceptance criteria

- S-154-1: Every code this spec adds is a `Code` member with a rule source in `RULES`, as the
  tables give it, and a test triggers each one and names its code (S-143-6)
- S-154-2: `shipmill gh pr merge <n> --match-head-commit abc123` exits 2 before any token, gh
  never runs, and stderr's line is `shipmill: SHORT_HEAD: ` followed by today's message word for
  word. A merge naming a method the repo doesn't allow prints `shipmill: METHOD_NOT_ALLOWED: `
  followed by today's message, with `next` `maintainer` when `[agents] merge` names that method
  or, with no key, the method is squash, and `you` otherwise
- S-154-3: As the App, `shipmill gh pr merge <n>` refuses with exit 2, gh never running, and a
  stderr line starting `shipmill: <CODE>: ` followed by today's message, for each of
  `LEVELS_UNREADABLE` (an unset `origin/HEAD`, and a default branch with no config),
  `MERGE_OTHER_REPO`, `DECISION_LABELLED`, `ZONE_NEVER`, `GATE_NO_VERDICT` (a gate that can't
  start, and one printing no verdict line), `HEAD_MOVED`, and `GATE_NOT_READY`, whose stderr
  starts `shipmill: GATE_NOT_READY: <command> is refused: pr_gate.py reads #<n> <VERDICT> (exit
  <code>)` followed by the gate's verdict line and the lines under it byte for byte. When the gate
  reads QUEUED for the land window (`WINDOW_CLOSED` or `WINDOW_SPACING`), the merge refuses with
  `GATE_QUEUED`, exits 2, and adds `queued_label` as S-056-8 says; a QUEUED behind a fork's pull
  request refuses `FORK_FIRST` and one that names no hold `GATE_NO_VERDICT`, neither labelled
  (D-219). A bot login that can't be read refuses as `FAILED`
- S-154-4: Once `pr_gate.py` takes `--json`, `hold_gate` runs it with `--json` and reads `<n>`'s
  entry: for an UNREVIEWED pull request whose merge record names no writer, the merge refuses
  `GATE_NOT_READY` with the `fix` and `next` of the entry's first refusal (`REVIEW_NO_WRITER`:
  null and `gate`), and its message holds the entry's `lines` byte for byte; for a closed pull
  request the first refusal is `PR_CLOSED`, before any refusal of a line. An object with no entry
  for `<n>`, or none at all, refuses `GATE_NO_VERDICT`
- S-154-5: These rules hold as `pr_gate.py` applies them today, and this criterion is their
  source. A failed check on the head reads FAILED; a check still running on the head, or a
  mergeability GitHub hasn't computed, reads PENDING; a head with no checks reads PENDING with
  its `no checks:` line (#1776); a pull request not open reads BLOCKED, and so does a conflicting
  one. An agent's plan whose `Serves:` names none of its issues' verdict goals is REFUSED
  (#1767), and so are a closing keyword naming an open pull request and a Dependabot alert
  written as `#N` (#1321). An issue waiting on its question holds the pull request in
  NEEDS_DECISION (#1942). A thread cut off at 100 comments that may hold an unhandled veto reads
  BLOCKED (#1330), and so does an open incident on the latest deploy (#1481)
- S-154-6: With `--text`, `pr_gate.py`'s stdout and a verdict's exit code are byte for byte what they
  are on `origin/main` before this spec, for every existing fixture of its tests: no line carries a
  code. Off a terminal it prints the JSON object without a flag, and a refusal goes to stdout as every
  command's does (amended in #3518, spec 171)
- S-154-7: `pr_gate.py <n> --json` prints one JSON object with `ok`, true whenever it judged, `command`
  `script pr-gate` (`operation` `pr-gate` until #3518), `exit`, and `prs`. Each pull request's object holds `number`, `verdict`, `exit`, `state`,
  `mergeable`, `base`, `head`, `refusals`, and `lines`, and each refusal holds `code`, `rule`,
  `message`, `fix`, and `next` as the table gives them. `lines` equals the lines the same run
  prints for that pull request with `--text`. Nothing goes to stderr, and the exit code is the
  one the same run exits with on `--text`, `--wait` and `--park` included. A
  `no checks:` pull request's `NO_CHECKS` has `next` `gate`, and `maintainer` when `--park`
  parked it in that run
- S-154-8: With `--json`, a closed pull request lists `PR_CLOSED`, a conflicting one
  `HEAD_CONFLICTS`, and one whose mergeability is `UNKNOWN` `MERGEABILITY_PENDING`, each before
  the refusals of its lines, and the refusals of the lines follow in the order the lines print
- S-154-9: With `--json`, a state the gate can't judge prints `ok` false, `command` and a top-level
  `refusals` holding one `FAILED` refusal with today's message, with no `exit` or `prs`, and exits 2; a
  gh failure does the same, and exits 2 as well, no longer 1 (amended in #3518, spec 171)
- S-154-10: An UNREVIEWED pull request whose newest merge record names no writer lists
  `REVIEW_NO_WRITER` with `rule` `S-118-11`, `fix` null, and `next` `gate`, in `--json`, its
  `message` the text of its `unreviewed:` line, and that line in `lines` as the prose prints it
- S-154-11: No module under `src/shipmill/` and no skill script declares a code of this spec
  outside `Code`: the moved `pr_gate.py` module takes each from `shipmill.operations`
- S-154-12: `skills/github-pr-triage/SKILL.md` and
  `skills/github-pr-triage/references/landing.md` say that `pr_gate.py --json` gives each
  refusal's code, `fix` and `next`, and that a step whose `next` is `gate` or `maintainer` is not
  a relaying session's own; every line they quote today is unchanged

## Out of scope

- The caller-relative answer of #2622 (`actor: you | other`, `yours`, `argv`, `escalate_at`, a
  session-wide form): `next` here names a role, not the caller
- The holds of `shipmill gh` that parse a write's body: spec 150 (shipmill/shipmill#2731)
- `hold_label` (#1312, #1484), which reads the item's comments for a `needs-decision` label
  edit: neither this spec nor spec 150 codes it. It goes to the slice that moves the label edit
  behind an operation
- The other refusals of `shipmill gh` that read no body and are no merge hold: the identity
  refusals (spec 037), `--product`'s (spec 038), the merge API `PUT` as the App (S-119-9), the
  credit's (spec 049), the leak check's (spec 081), and `merge_flags`'s argument errors. Each
  keeps its prose until a later slice
- The other skill scripts' output (`triage_state.py`, `watch_state.py`, `base_red.py`): their
  rows already carry a state name
- The gate calling operations in process (shipmill/shipmill#2733) and an MCP adapter (spec 143)

## Decisions relied on

- D-34
- D-48
- D-67
- D-75
- D-79
- D-81
- D-228
- D-96
- D-106
- D-119
- D-132
- D-160
- D-174
- D-178
- D-185

## Issues

- shipmill/shipmill#2810: S-154-1, S-154-2, S-154-3
- shipmill/shipmill#2811: S-154-4, S-154-5, S-154-6, S-154-7, S-154-8, S-154-9, S-154-10, S-154-11, S-154-12

## Verification

- S-154-1: read `Code` and `RULES` in `src/shipmill/operations.py` against both tables, the merge
  holds' rules and the 46 codes of `pr_gate.py`'s, and ran S-143-6's map of each code to the test
  that triggers it: every code is a member with its table's rule, each triggered by a test, holds
- S-154-2: ran `shipmill gh pr merge 7 --match-head-commit abc123` and a merge naming a method the
  repo refuses, as the App with test_coded_gh_refusals.py's stand-ins: `shipmill: SHORT_HEAD: ` and
  `shipmill: METHOD_NOT_ALLOWED: ` before today's messages, exit 2, gh never ran, holds
- S-154-3: ran each merge hold as the App with a stand-in gh and pr_gate.py: each stderr line starts
  `shipmill: <CODE>: ` with today's message, QUEUED still adds `queued_label`, holds
- S-154-4: ran `pr_gate.py 7 --json` on an UNREVIEWED pull request whose record names no writer and
  fed its object to `shipmill gh pr merge 7`: GATE_NOT_READY, fix null, next gate, its message the
  object's lines; a closed pull request's first refusal PR_CLOSED gives next maintainer; an object
  with no entry for #7, or none, is GATE_NO_VERDICT, holds
- S-154-5: read each rule in `src/shipmill/scripts/pr_gate.py` (`Gate.verdict`, `serves_missed`,
  `closing_problems`, `open_questions`, `vetoes_of`, `Incidents.holds`) and ran each condition:
  the verdicts the criterion names, holds
- S-154-6: ran every test file that runs pr_gate.py, its fixtures and assertions unchanged, without
  `--json`: stdout, stderr, and exit code as before, and no line names a code, holds
- S-154-7: ran `pr_gate.py 7 --json` on each condition, with `--wait` and `--park` too: one object,
  its keys as listed, `lines` the prose run's lines, stderr empty, the same exit code; NO_CHECKS's
  `next` gate, and maintainer once `--park` parked it, holds
- S-154-8: ran a closed, conflicting pull request with a failed check, and an UNKNOWN one with a
  pending check on a red base: PR_CLOSED, HEAD_CONFLICTS, MERGEABILITY_PENDING first, then each
  line's refusal in the order the lines print, holds
- S-154-9: ran `pr_gate.py --json` with `--checkout` naming no checkout (exit 2) and with a gh that
  fails (exit 1): `prs` empty, one FAILED refusal holding the message the prose prints after
  `pr_gate: `, stderr empty, holds
- S-154-10: ran `pr_gate.py 7 --json` on a merge record naming no writer: REVIEW_NO_WRITER, rule
  S-118-11, fix null, next gate, its message the `unreviewed:` line's text, holds
- S-154-11: searched `src/shipmill/` and `skills/` for a code of this spec as a string literal: none
  outside `operations.py`, and `pr_gate.py` imports `Code` from `shipmill.operations`, holds
- S-154-12: read `skills/github-pr-triage/SKILL.md` hard rule 1 and `references/landing.md`'s
  "Before any outward action": both say `--json` gives each refusal's code, `fix` and `next`, and
  that a `gate` or `maintainer` step is no relaying session's own; no quoted line changed, holds
