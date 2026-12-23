# S-167: An accepted scope answer carries over a reviewed fix and a merge of main that keep its files

status: built
serves: G-1

## Problem

shipmill/shipmill#2828 asked the maintainer the same `scope` question seven times between
2026-12-19 and 2026-12-21, and each answer took option 1, Accept (shipmill/shipmill#3292). Each
new head came from a review fix or from a merge of main whose conflicts someone resolved; every
question listed files outside the issue's allowance (spec 085) that the accepted head already
changed. The carry-over rules cover neither case: S-055-20 (D-140) carries an answer only when the
change since it is main's alone, S-122-1 (D-136) only main's change plus moved pins, and S-085-14
lifts a `files:` line only when the file's own change is the same at both heads. A review fix
changes the pull request's own diff, and so does the resolution of a conflict. Each repeat costs a
wait and holds the pull requests stacked on it, while the question says nothing new: the files are
the ones already accepted, and the independent review (D-132) is the check on the fix itself.

## Behaviour

Adds: `tests/test_reviewed_fix_carry.py`, `answer carried over from <sha7>: no file beyond the answered ones, and the review of <sha7> passed`

### Terms

- **Answered head** (A) and **judged head** (H): as spec 122 defines them
- **Touched at A**: a file the pull request's own change at A changes, on the lines `git diff`
  removes and adds from A's merge-base with the base (`own_lines`, the read `Since` makes for
  S-085-14)
- **H's review passes**: the `--bot-login`'s newest review record covering H, as `unreviewed`
  reads one (spec 055, a record at H or at a head whose own change is H's), is a merge record,
  and passes D-132's whole check (spec 118): it names its writer, the pull request's commits are
  read whole, every commit of fewer than two parents names its session, and none names the
  writer. A
  trusted person's approval, which `unreviewed` also counts for landing, doesn't count here: the
  maintainer's approve is no review of the fix

### The rule

When the maintainer's accepting answer doesn't cover H (no S-055-6 same change, no S-055-20 or
S-122-1 carry), `pr_gate.py` (`src/shipmill/scripts/pr_gate.py`) reads it as today, and then also
lifts each spec 085 `files:` line whose file was touched at A, when:

- the answered question's zone line names `scope` (its needs-decision marker's `zone=`), and
- H's review passes

A file touched at A was in the scope the answer accepted, so a review fix to it, or a merge of
main that resolved a conflict in it, keeps the scope. Everything else still asks:

- a `files:` line for a file not touched at A, new to the pull request's change since the answer,
  keeps `  files: <path> is outside what #<n> allows, and changed since the answer at <sha7>`
- every ask of `decide classify` (a security, protected, rule-departure, or other zone, and a
  `scope` ask of its own) and every spec ask stays as spec 055, spec 122, and D-140 read it: only
  the `files:` lines lift by this rule
- an answer to a question in another zone, a question naming no head, and a refusing record
  (the newest record covering H is a refuse, with its confirmed findings or without them) lift
  nothing by this rule

When every ask, spec ask, and `files:` line has lifted, by this rule, S-085-14, or S-122-10, and at
least one by this rule, `pr_gate.py` reads H as answered with
`  accepted: answer carried over from <sha7>: no file beyond the answered ones, and the review of <sha7> passed`,
naming A and then H. When something is left, the answered-at line stays as today.

### Before the review

On #2828 the fixing session asked again right after its push, before any review: `pr_gate.py`
read the new head NEEDS_DECISION, which ranks above UNREVIEWED, and github-pr-triage asks on that
exit (5) through `decision ask`. The `shipmill gate` tick asks nothing itself: it lists a pull
request in NEEDS_DECISION by its `needs-decision` label, which only `decision ask` puts on. So
the head waits for its review instead of asking:

- When H's review doesn't pass yet and no refusing record covers it (no record covers H, the
  newest one is a merge record that fails D-132's check, or only a trusted person's approval
  covers it), and the only things left at H, after every lift above, are `files:` lines for files
  touched at A, `pr_gate.py` lifts those lines and reads H UNREVIEWED (exit 9) with its
  `unreviewed:` line, as spec 055 and spec 118 write it for that record, instead of NEEDS_DECISION.
  Its `--json` carries no `needs-decision:` or `files:` line and no refusal coded `FILE_OUTSIDE`
  or `ZONE_ASK`, so nothing that leads to `decision ask` fires. While a check is still running or
  has failed, H reads PENDING or FAILED as any unreviewed pull request does
- Once the review passes, the answer carries with the line above
- When the review refuses, or anything else is left at H (a file not touched at A, a `decide
  classify` ask, a spec ask, an issue's open question), H reads NEEDS_DECISION with every
  `files:` line it reads today, and the question is asked as today

The review stays the check on the fix: `pr_gate.py` still requires it to land (spec 055), and a
review fix the review didn't ask for is the reviewer's to refuse. The rule reads no commit message
or comment to tell a review fix from other work: the file list and the passing review are what it
checks.

This amends S-085-9's "a head whose own change differs from the answered head's keeps them" and
S-085-14's "keeps a file new or changed since" for a file touched at A under the conditions above,
and departs there only from D-136, which keeps the per-file reading of `files:` lines at any other
head, and from D-140, which reads a head answered only when every line lifted by its rule or
D-136's: D-221 refines both by name. Reading such a head UNREVIEWED before its review keeps spec
055's order of verdicts: the `files:` lines it lifts there wait on the review instead of on the
maintainer, and come back whenever the review refuses.

## Acceptance criteria

- S-167-1: `pr_gate.py` reads READY, with `  accepted: answer carried over from <sha7>: no file beyond the answered ones, and the review of <sha7> passed`, a green agent's pull request held only by `files:` lines, whose `scope` question answered with the recommended option names a head A, when every file outside the issue's allowance at the judged head was touched at A, its own change since differs by a later commit to one of those files or by a merge of main that resolved a conflict in one, and the bot's merge record that passes D-132's check covers the judged head
- S-167-2: The same pull request reads NEEDS_DECISION with `  needs-decision: answered at <sha7>, and the change differs since` and the file's `changed since the answer at <sha7>` line when a file outside the allowance was not touched at A; and it keeps every `files:` line it reads today when the answered question's zone isn't `scope` and when the newest review record covering the judged head refuses
- S-167-3: The rule lifts only `files:` lines: a `decide classify` ask at the judged head, `security` or `scope` alike, keeps the answered-at line and its own line, as it does today
- S-167-4: Before the review, the same pull request reads UNREVIEWED (exit 9), not NEEDS_DECISION, with its `unreviewed:` line and no `needs-decision:` or `files:` line, and its `--json` holds no refusal coded `FILE_OUTSIDE` or `ZONE_ASK`, when every file outside the allowance was touched at A and no record covering the judged head passes or refuses: none covers it, its merge record's writer pushed one of the commits, or only a trusted person's approval covers it; with a file not touched at A beside them it reads NEEDS_DECISION with both `files:` lines

## Out of scope

- Telling a fix a review asked for from other work by its commit message or a review comment:
  the passing review of the judged head is the check, as #3292's notes say
- Carrying `security`, `protected`, or any other zone's ask over a change of the pull request's
  own diff: those stay with S-055-20 and S-122-1
- A question asked on an issue before the pull request opened (S-085-14's first case), which
  names no head of the pull request

## Decisions relied on

- D-132
- D-136
- D-140
- D-221

## Issues

- shipmill/shipmill#3292: S-167-1, S-167-2, S-167-3, S-167-4

## Verification

- S-167-1: `REVIEWED_SCOPE`, `Since.touched` and the files: lift in `pr_gate.py` read; a review fix to an answered file and a merge of main resolving a conflict in one read READY with the carried line, in `tests/test_reviewed_fix_carry.py`; holds
- S-167-2: a file the answered head didn't touch, a rename, an answer in another zone or naming none, and a refusing record with or without its confirmed count keep the files: line, in `tests/test_reviewed_fix_carry.py`; holds
- S-167-3: a `security` or `scope` ask from `decide classify` keeps its line and the answered-at line, in `tests/test_reviewed_fix_carry.py`; holds
- S-167-4: `REFUSING`, `waiting` and the lift before the review in `pr_gate.py` read; with no record, a record by a session that pushed a commit, one naming no writer, one of the answered head only, a person's approval alone, and a commit naming no session, the head reads UNREVIEWED with its `unreviewed:` line alone, and its `--json` holds no `FILE_OUTSIDE`, `ZONE_ASK`, `ISSUE_QUESTION_OPEN` or `APPROVED_SPEC_CHANGED` refusal; a file the answered head didn't touch beside them asks with both files: lines, in `tests/test_reviewed_fix_carry.py`; holds
