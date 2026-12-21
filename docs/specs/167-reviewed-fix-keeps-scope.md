# S-167: An accepted scope answer carries over a reviewed fix and a merge of main that keep its files

status: approved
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
- an answer to a question in another zone, a question naming no head, a head with no review
  record, a refusing record, and a record a session wrote that pushed one of the commits lift
  nothing by this rule

When every ask, spec ask, and `files:` line has lifted, by this rule, S-085-14, or S-122-10, and at
least one by this rule, `pr_gate.py` reads H as answered with
`  accepted: answer carried over from <sha7>: no file beyond the answered ones, and the review of <sha7> passed`,
naming A and then H. When something is left, the answered-at line stays as today.

The review stays the check on the fix: `pr_gate.py` still requires it to land (spec 055), and a
review fix the review didn't ask for is the reviewer's to refuse. The rule reads no commit message
or comment to tell a review fix from other work: the file list and the passing review are what it
checks.

This amends S-085-9's "a head whose own change differs from the answered head's keeps them" and
S-085-14's "keeps a file new or changed since" for a file touched at A under the conditions above,
and departs there only from D-136, which keeps the per-file reading of `files:` lines at any other
head, and from D-140, which reads a head answered only when every line lifted by its rule or
D-136's: D-221 refines both by name.

## Acceptance criteria

- S-167-1: `pr_gate.py` reads READY, with `  accepted: answer carried over from <sha7>: no file beyond the answered ones, and the review of <sha7> passed`, a green agent's pull request held only by `files:` lines, whose `scope` question answered with the recommended option names a head A, when every file outside the issue's allowance at the judged head was touched at A, its own change since differs by a later commit to one of those files or by a merge of main that resolved a conflict in one, and the bot's merge record that passes D-132's check covers the judged head
- S-167-2: The same pull request reads NEEDS_DECISION with `  needs-decision: answered at <sha7>, and the change differs since` and the file's `changed since the answer at <sha7>` line when a file outside the allowance was not touched at A; and it keeps every `files:` line it reads today when the answered question's zone isn't `scope`, when no review record covers the judged head, when the newest one refuses, when its writer pushed one of the commits, and when only a trusted person's approval covers it
- S-167-3: The rule lifts only `files:` lines: a `decide classify` ask at the judged head, `security` or `scope` alike, keeps the answered-at line and its own line, as it does today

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

- shipmill/shipmill#3292: S-167-1, S-167-2, S-167-3

## Verification

Filled in when the spec reaches `built`.
