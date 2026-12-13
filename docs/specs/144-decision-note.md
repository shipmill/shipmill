# S-144: A maintainer's choice on an item with no question has a command, and the relay refusal names it

status: approved
serves: G-22

## Problem

A maintainer often decides in a session on an item that carries no `needs-decision` question:
a direction kept, a rewrite deferred until a condition, a narrowing of the work. Spec 107's
`decision answer` answers an open question only, and spec 108's moves cover a project head and
an opportunity. So the only write left is a free `shipmill gh issue comment`
(shipmill/shipmill#2726):

- With the relay header (``Decision by `@<login>`, relayed by <agent>``), `shipmill gh` refuses
  it, since the item has no question to answer (S-055-5, #1947)
- Without the header it is a plain note no reader parses, so triage and product intake can
  propose the declined or deferred work again, against G-22's "never ask again what was
  already answered"

The checks also run in the wrong order: the relay grammar (D-93) is checked before the
question, so a relay that can never pass on its item is first sent back for its format. On
shipmill/shipmill#2646 a session was refused twice in a row this way.

## Behaviour

### The command

`shipmill decision note <n> --by <login> --text "<choice>" [--until "<condition>"]
[--relayed-by <agent>] [--dry-run]`, run from the repo's checkout on issue or pull request
`<n>` of its origin repo, as spec 107's `decision answer` is. It posts one comment, as
`shipmill gh` writes (the App, the agent marker, the leak check), whose lines are:

```
<!-- shipmill:decision-note -->
Decided by `@<login>`, recorded by <agent>

Choice: <choice>
Until: <condition>
```

The `Until:` line is there only with `--until`: the condition under which the choice may be
looked at again, in the maintainer's words. The login is in a code span, so nobody is emailed
(D-61). The command prints the comment's URL and then the item's state line, as spec 107's
commands do (S-108-13). It moves no label and closes nothing: a decline that closes an
opportunity stays `opportunity decline` (spec 108).

It refuses, exit 2 and nothing written: a `--by` that `shipmill roles` doesn't resolve as the
maintainer (D-68); an empty or multi-line `--text`, `--until`, or `--relayed-by`; and an item
with an open needs-decision question, which `decision answer` answers instead, the refusal
naming it. `--dry-run` prints the comment and writes nothing.

The code lives in `src/shipmill/decision_note.py`, a request record and a pure `compose` that a
later operations layer can call as it is (#2727), with its parser beside spec 107's in
`src/shipmill/cli.py` and spec 107's hub for the reads and the write.

Adds: `src/shipmill/decision_note.py`, `--text`, `decision_notes`, `<!-- shipmill:decision-note -->`

### The one reader

`skills/github-issue-triage/scripts/triage_state.py`'s `decision_notes` is the one reading of a
decision note, shipped in the wheel: the package loads it through its one loader of the script
(`triage_states.script()`), as it reads a relay through retro.py's `parse_relay`, and
`skills/product-intake/scripts/intake_state.py` through its `triage_module()`. It reads a
comment as a note only when its first line is the marker, its author is trusted (D-16: an
OWNER, MEMBER, or COLLABORATOR, or the `--bot-login`), and past the marker it holds exactly the
`Decided by` line, one `Choice:` line, and at most one `Until:` line, blank lines and the agent
marker aside; anything else reads as no note. The note carries the agent marker and still
counts, as D-181 says: an exception to D-62 for this one record, as D-68 is for a goal plan's
relay, which holds because a note only restrains, so a note missed is a proposal made again,
never work started. Before it writes, `decision note` reads its
comment back with it and refuses one it wouldn't read as composed.

`triage_state.py --json` adds `decided` to an open issue's row when the issue carries a note:
the newest note's `by`, `choice`, `until` (null without one), and `at`, its createdAt.
`intake_state.py --json` adds the same `decided` to an opportunity's or a request's row. The
text output of both appends `decided: <choice>` and `until <condition>` to the row's note.
Neither script judges the condition: whether it holds is the session's reading.

### The relay refusal

`shipmill gh` (`src/shipmill/app_gh.py`, `src/shipmill/cli.py`) reads the item's question
before the relay grammar: a comment whose first line is a `Decision by` header, posted with
`issue comment`, `pr comment`, `issue|pr close --comment`, or `gh api` on an item's comments,
on an item with no needs-decision question exits 2 for the missing question, whether or not
the relay is in the grammar, and the refusal names `decision note` for a choice with no
question. On an item with a question, a relay out of the grammar still exits 2 for its
grammar (D-93), as before, now after the item's comments are read (as the App, once its token
is had), where it was refused before any token. A veto relay (`own: veto ...`) after a decided marker by the App or
a trusted author answers that decision and posts, as D-103 and #1947 have it. A relay composed by a command of specs 107 and 108 keeps its own
route.

### The skills

`skills/github-issue-triage/references/needs-decision.md` (Answered in the session),
`skills/github-issue-triage/SKILL.md`, and `skills/product-intake/SKILL.md` name `decision note`
where a session records a choice with no question, and say that triage and intake read a row's
`decided` before proposing work: they don't propose the work it declined or deferred again
before its `Until:` condition holds, or, without one, until the maintainer says otherwise.

## Acceptance criteria

- S-144-1: `shipmill decision note <n> --by <maintainer> --text T --until C` on an item with no open needs-decision question posts one comment whose lines are the marker, ``Decided by `@<maintainer>`, recorded by Claude Code``, `Choice: T`, and `Until: C`, prints its URL and then the item's state line, and moves no label; without `--until` the comment has no `Until:` line
- S-144-2: `decision note` with a `--by` that isn't the maintainer, an empty or multi-line `--text`, `--until`, or `--relayed-by`, or on an item with an open needs-decision question exits 2 and writes nothing, the last naming `decision answer`; `--dry-run` prints the comment and writes nothing
- S-144-3: `triage_state.py`'s `decision_notes` reads the comment `decision note` composes as its by, choice, and until, and reads nothing from a note by an untrusted author, one whose first line isn't the marker, or one with a line outside its form
- S-144-4: `triage_state.py --json` gives an open issue carrying a trusted note a `decided` with the newest note's `by`, `choice`, `until`, and `at`, and `intake_state.py --json` gives an opportunity's or a request's row the same; an item with no note has no `decided`
- S-144-5: `shipmill gh issue comment` whose first line is a `Decision by` header, on an item with no needs-decision question, exits 2 naming `decision note` and the missing question, both for a relay in the grammar and for one out of it, and gh never runs; on an item with a question, a relay out of the grammar exits 2 for its grammar, and a veto relay after a decided marker posts (D-103)
- S-144-6: the needs-decision protocol's Answered in the session, github-issue-triage's SKILL.md, and product-intake's SKILL.md name `decision note` and the `decided` field

## Out of scope

- The decision retro counting notes: retro.py reads relays only; a follow-up may count notes
- Judging a note's `Until:` condition in code: the condition is the maintainer's words, read by the session
- A multi-line choice: one `Choice:` line, as a relay's answer line is one line
- Refusing a note written by hand: `shipmill gh` posts it, and it counts when it is in the form
- The domain operations layer with JSON refusals (#2727): the command is shaped to become one of its operations

## Decisions relied on

- D-5
- D-14
- D-16
- D-61
- D-68
- D-93
- D-103
- D-181: added by this spec, an exception to D-62 for the decision note

## Issues

- shipmill/shipmill#2726: S-144-1, S-144-2, S-144-3, S-144-4, S-144-5, S-144-6

## Verification
