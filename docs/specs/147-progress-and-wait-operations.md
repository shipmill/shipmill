# S-147: A session's progress and its waits as operations with coded refusals

status: built
serves: G-23

## Problem

shipmill/shipmill#2730, a later slice of spec 143 (shipmill/shipmill#2727). Spec 143 moved the
relay family behind operations that check every rule before any write and refuse with a stable
code. Two acts a session performs on nearly every pass are still composed by hand:

- **Progress.** Spec 090's status comment is written with `shipmill gh issue comment <n> --status`
  or `pr comment <n> --status`, a flag of another tool's argv that `shipmill gh`
  (`src/shipmill/app_gh.py`, `status_write`) takes out and turns into a create or an edit. Its
  refusals (a bare mention, the marker in the text, no body) are prose on stderr
- **A wait.** A session that leaves an issue or a pull request waiting on another item runs
  `shipmill link <subject> --blocked-by <item>` and then posts a hold comment by hand whose first
  line is `<!-- shipmill:waits-on owner/repo#N -->` (W13 in `docs/state-model.md`), the item
  spelled as GitHub spells its owner (`skills/github-issue-triage/references/comments.md`,
  `skills/github-pr-triage/references/landing.md`). Two writes, one grammar the session must
  know from prose, and nothing checks the marker before it posts: a marker naming the wrong
  owner's spelling, or a hold with no link, reads as a session that wrote nothing, and the gate
  wakes the subject only after `idle_days` (D-111). `shipmill link` (`src/shipmill/link.py`)
  runs `chains.py link` and passes its prose through, so a refused link (a cycle, a pull request
  an issue can't hold on, another repo's item from a component) has no code either

## Behaviour

Adds: `shipmill wait --turn`, `WAIT_BY_OPERATION`, `MENTION`, `MARKER_IN_TEXT`, `TOO_LONG`, `LEAK`, `CYCLE`, `CROSS_REPO`, `ISSUE_ON_PULL_REQUEST`, `WAITS_ON_ITSELF`, `WAITED_CLOSED`. It adds two commands too, `progress` and `wait` of the
`shipmill` CLI (`src/shipmill/cli.py`), which no parser defines today.

Both operations are built in spec 143's shape: typed inputs, every rule checked before any
write, a `Done` or a `Refused` from `src/shipmill/operations.py`, `--json` printing its one
object, and each refusal's stderr line starting with its code without `--json`. Every code
added here joins `Code` with its rule source in `RULES`.

### `shipmill progress`: the status comment

`shipmill progress <n> (--body-file <file> | --text "<text>") [-R owner/name] [--dry-run] [--json]`
writes the item's one status comment exactly as spec 090 says: it finds the writer's status
comment (S-090-3), builds the body (S-090-2), and creates or edits it as the identity
`shipmill gh` writes as (D-54, D-65). An issue and a pull request are the same item to it.

- Its refusals, each checked before any write and all independent ones reported in one call
  (S-143-4):
  - `MENTION` (D-61): the text mentions a login bare, outside a code span, naming the login
  - `MARKER_IN_TEXT` (S-090-4): a line of the text is the status marker
  - `TOO_LONG` (S-050-5): the whole new body is over 65,536 characters
  - `LEAK` (D-94): the leak check refuses the text; the message names the kind of leak, never
    the term or the value
  - `BAD_ARGUMENTS` (S-107-8): no text, both forms, an empty text, or `--product`
  - `FAILED`: the item's comments can't be read, since creating then could leave a second
    status comment (S-090-4)
- `result` holds `comment` (the status comment's URL; null on a dry run), `dry_run`,
  `label_removed` (always false), and `created` (true when it created the comment, false when
  it edited it). A dry run reads the comments and prints the body it would write
- `shipmill gh issue|pr comment <n> --status` stays as an adapter: it calls the same operation,
  so no rule is checked twice, and its refusals print with their codes. Its refusals of the
  argv alone (`--edit-last`, `--web`, another command) stay as S-090-4 says

### `shipmill wait`: a subject waits on an item

`shipmill wait <n> --on <owner/repo#M> --why "<what it waits for>" [-R owner/name] [--dry-run]
[--json]` records that issue or pull request #n waits on item #M, in one call:

1. **Checks.** Before any write it reads #n and #M and refuses:
   - `WAITS_ON_ITSELF` (S-041-11): #M is #n
   - `WAITED_CLOSED` (D-111): #M is merged or closed, so nothing would wake #n
   - `ITEM_CLOSED` (S-108-3): #n is closed
   - `CYCLE` (S-041-11, S-137-3): the link would close a cycle; the message names the loop
   - `CROSS_REPO` (S-038-11): in a component, #M is in another repo of the product (one
     outside it is taken, D-238); `fix` names the
     upstream report's stand-in (`comments.md`, Upstream report)
   - `MENTION` (D-61): `--why` mentions a login bare
   - `BAD_ARGUMENTS` (S-107-8): `--on` is no `owner/repo#M` reference, or `--why` is empty
2. **Links.** It links #n to #M as `shipmill link` does: an issue on an issue gets the blocked-by
   relation and its `Depends on` line (spec 041), a pull request on any item its strict `Depends
   on` line (S-137-1). An issue on a pull request gets no link, which S-017-9 refuses; the
   comment alone holds it, as `comments.md` says today
3. **Posts the hold.** It posts one new comment (a hold stays a new comment, spec 090), as the
   App where the repo sets it:

   ```markdown
   <!-- shipmill:waits-on owner/repo#M -->
   On hold: waits on owner/repo#M, <why>.

   <!-- shipmill:agent -->
   ```

   with `owner/repo` the waited item's `nameWithOwner` as GitHub returns it, never as typed,
   so the gate's marker read (`src/shipmill/walk.py`'s `WAITS_ON`, `src/shipmill/gate.py`'s
   waited items) matches it

The link is written by the same code `shipmill link` runs (`chains.py link`), so D-159's
"written by shipmill link" holds: `shipmill wait` is the one call that runs it and then posts.

**A pull request waiting its turn.** `shipmill wait <pr> --on <owner/repo#M> --turn` is
`landing.md`'s merge-order wait, a pull request left behind the pull request #M ahead of it
(#2087): it writes no link, since the order is no dependency, and posts the marker line, then
`Behind, waiting its turn after <nameWithOwner>#M.` with no hold phrase, and the agent marker.
`--turn` on an issue, or with `--why`, refuses `BAD_ARGUMENTS`; without `--turn`, `--why` is
required.

`result` holds `comment`, `dry_run`, `label_removed` (always false), and `link`: `linked`,
`already linked`, `text only` (the forge refused the relation, S-041-18), or `none` (an issue on
a pull request, or `--turn`). Run twice, the link reads `already linked` and a second hold comment posts, as
a later hold does today: the newest marker counts. A dry run prints the link it would write and
the comment.

### `shipmill link --json`: the link's refusals as codes

`chains.py link` and `unlink` (`skills/github-issue-triage/scripts/chains.py`) take `--json`
and print one object: `{"ok": true, "link": "linked"|"already linked"|"text only"|"not linked"}`,
with `"error": "<text>"` beside `text only` (the forge's refusal S-126-2 prints), or `{"ok":
false, "code": "<CODE>", "message": "<text>"}` with exit 2, the code one of `CYCLE`,
`CROSS_REPO`, `ISSUE_ON_PULL_REQUEST` (S-017-9, an issue held on a pull request), `BAD_ARGUMENTS`,
or `FAILED`. The script stays Python 3.10 with no dependency. `shipmill link --json` and
`shipmill wait` read that object, never the script's prose, and `shipmill link --json` prints
spec 143's object from it: with `--json` this replaces S-041-17's passing of the script's output
and exit code on, which stands without it. Without `--json` the script prints as today, save
that a refusal's stderr line, today `error: <message>`, becomes `error: <CODE>: <message>`.
`shipmill link --migrate` (spec 126) reads the script as today.

### `shipmill gh` routes a hand-written wait to its operation

`shipmill gh` refuses with exit 2 and `WAIT_BY_OPERATION` a comment whose first line is a
waits-on marker, before any token, thread read, or gh, in every mode and through every route
S-143-8 names (`issue comment`, `pr comment`, `issue close --comment`, `pr close --comment`,
`gh api` on an item's comments, an edit that makes a comment one). The message and `fix` name
`shipmill wait <n> --on <owner/repo#M> --why "<...>"`. The comment `shipmill wait` composes
passes on its own route, as `composed_relay` does for a relay. A marker already on GitHub reads
as before: `walk.py`, `gate.py`, and `src/shipmill/item_status.py` are unchanged.

### The skills and the state model

- `skills/github-issue-triage/references/comments.md` ("Name the item it waits on for the gate"),
  `skills/github-issue-triage/references/needs-decision.md`,
  `skills/github-pr-triage/SKILL.md`, and `skills/github-pr-triage/references/landing.md` name
  `shipmill wait` as the way a session records a wait, never a hand comment with the marker
  and never `shipmill link` followed by one. The marker block they show stays, as the record the
  command writes. This amends S-137-17 and S-041-24, which tell a session to record a wait or a
  hold with `shipmill link`: they read `shipmill wait`, which runs that link, and a hold between
  issues with no marker comment (spec 041's) still runs `shipmill link` alone. `landing.md`'s
  merge-order comment becomes `shipmill wait <pr> --on <owner/repo#M> --turn`
- `comments.md`'s "Status comment" section and the `SKILL.md` files that S-090-9 names post
  progress with `shipmill progress`
- `docs/state-model.md`'s W13 row names `shipmill wait` as its writer: code writes, code reads

## Acceptance criteria

- S-147-1: three `shipmill progress <n> --text "..."` calls on an item with no status comment run
  one create and two edits of that comment, with the bodies S-090-2 says, on an issue and on a
  pull request; `--json` prints one object with `ok` true, `operation` `progress`, `item`, and
  `result` holding `comment`, `dry_run`, `label_removed` false, and `created` (true on the
  first call, false after), and exits 0
- S-147-2: `shipmill progress` with a text that mentions a login bare and has a line equal to the
  status marker refuses with both `MENTION` and `MARKER_IN_TEXT` in one `--json` object, exits
  2, writes nothing to stderr, and makes no write; a text over the limit refuses `TOO_LONG`, a
  leak `LEAK` with a message naming no term or value, a call with no text or both forms
  `BAD_ARGUMENTS`, and a comments read that fails `FAILED`, each before any write
- S-147-3: `shipmill gh issue comment <n> --status --body-file <f>` and `pr comment <n> --status`
  write through the same operation as S-147-1 (one create, then edits), and a refusal of the
  text prints `shipmill: <CODE>: <message>` with S-147-2's code
- S-147-4: `shipmill wait <n> --on owner/repo#M --why "<text>"` on an open issue #n and open
  issue #M writes the blocked-by relation and the `Depends on` line, then one comment whose first
  line is `<!-- shipmill:waits-on <nameWithOwner>#M -->`, whose second is `On hold: waits on
  <nameWithOwner>#M, <text>.`, and which carries the agent marker; `result.link` is `linked`,
  and `walk.py`'s `WAITS_ON` reads the item from it. Narrowed by S-160-23 (#2960): `shipmill wait` writes no `Depends on` line, and where the forge refuses the relation its own comment is the record, so the link it runs (`--by-wait`) posts no second one
- S-147-5: `shipmill wait` on a pull request #n writes its strict `Depends on` line and no
  relation or label (S-137-1, S-137-14) and the hold comment; on an issue #n waiting on a pull
  request it writes no link, `result.link` is `none`, and it posts the hold comment. Narrowed by
  S-160-23 (#2960): on a pull request #n it writes no link either, `result.link` is `none`, and
  the hold comment's `waits-on` pair is what the pull request depends on
- S-147-6: `--on` typed with another case of the owner than GitHub's writes the marker with
  GitHub's `nameWithOwner`
- S-147-7: `shipmill wait` refuses `WAITS_ON_ITSELF`, `WAITED_CLOSED`, `ITEM_CLOSED`, `CYCLE`,
  `CROSS_REPO`, `MENTION`, and `BAD_ARGUMENTS` each before any write, the link included, and
  reports every independent one that fails in one call
- S-147-8: run twice with the same arguments, `shipmill wait` prints `already linked` and posts a
  second hold comment, adding no second `Depends on` line
- S-147-9: `chains.py link --json` and `unlink --json` print one object with `ok` and `link` on
  success (`error` beside `text only`), and with `ok` false, `code`, and `message` on a refusal,
  exit 2, for `CYCLE`, `CROSS_REPO`, `ISSUE_ON_PULL_REQUEST`, and `BAD_ARGUMENTS`; without
  `--json` a refusal's stderr line is `error: <CODE>: <message>`; the script runs on Python 3.10
  with no dependency; `shipmill link --json` prints spec 143's object from it, and `shipmill link`
  and `shipmill wait` read no prose of the script. Amended by spec 171 (S-171-27): `--json` prints
  section 5's one flat object, `ok`, `command` and the result's own keys, `link`, `other`, `error` and
  `lines` among them, and each refusal in `refusals`; `comment`, `dry_run` and `label_removed`, always
  null or false, are gone
- S-147-10: `shipmill gh` refuses a comment whose first line is a waits-on marker with exit 2 and
  `WAIT_BY_OPERATION`, naming `shipmill wait`, through each route S-143-8 names, as the App and
  as the host, before any token or thread read, and gh never runs; the comment `shipmill wait`
  composes posts
- S-147-11: every code this spec adds is in `Code` with a rule source in `RULES`, and a test
  triggers each and names it (S-143-6)
- S-147-12: `comments.md`, `needs-decision.md`, `github-pr-triage`'s `SKILL.md`, and `landing.md`
  name `shipmill wait` for a wait, and no skill file tells a session to post the waits-on marker
  by hand or with `gh issue comment` or `gh pr comment`; the `SKILL.md` files S-090-9 names and
  `comments.md` post progress with `shipmill progress`; `docs/state-model.md`'s W13 row names
  `shipmill wait` as its writer
- S-147-13: `shipmill wait <pr> --on owner/repo#M --turn` writes no link, posts one comment whose
  first line is the waits-on marker naming `<nameWithOwner>#M` and whose second is `Behind,
  waiting its turn after <nameWithOwner>#M.`, and gives `result.link` `none`; `--turn` on an
  issue, `--turn` with `--why`, and neither `--turn` nor `--why` refuse `BAD_ARGUMENTS` before
  any write; `landing.md` names this command for the merge-order comment

## Out of scope

- Removing `shipmill gh`'s `--status`: it stays an adapter of `shipmill progress` until
  #2727's last slice settles which of `shipmill gh`'s flags remain
- An issue's spec 134 `waits-on` outcome (`--outcome`, not built): a session's outcome on its
  hand, not a wait it records; it is spec 134's to build, and it may then call `shipmill wait`
- Lifting a wait (an `unwait`): a wait ends when its item closes (D-111, D-159), and `shipmill
  unlink` removes a link as today
- `shipmill status --item` showing the status comment's text: spec 090's Out of scope stands
- Asking and deciding (shipmill/shipmill#2731), the holds that read no body
  (shipmill/shipmill#2732), the gate calling operations in process (shipmill/shipmill#2733),
  and an MCP adapter (spec 143)

## Decisions relied on

- D-54
- D-61
- D-62
- D-65
- D-94
- D-111
- D-135
- D-159
- D-174

## Issues

- shipmill/shipmill#2730: S-147-1, S-147-2, S-147-3, S-147-4, S-147-5, S-147-6, S-147-7, S-147-8, S-147-9, S-147-10, S-147-11, S-147-12, S-147-13

## Verification

Checked on main at 0460e0d3 plus the build's pull request, with the tests in
`tests/test_progress_wait.py` (one or more per criterion, each naming its id) and the suites the
change touches (`test_status_comment*`, `test_chain*`, `test_shipmill_link`, `test_link_migrate`,
`test_operations`, `test_command_forms`, `test_idle_wake`).

- S-147-1, S-147-2: `shipmill progress` runs one create then edits, its `--json` object carries
  `created`; the text rules refuse together, before any write, with stderr empty
- S-147-3: `shipmill gh ... --status` runs the same `status_write`, whose refusals carry codes;
  spec 090's leak tests now read `LEAK`
- S-147-4, S-147-5, S-147-6, S-147-7, S-147-8, S-147-13: `shipmill wait` against a stand-in gh and chains.py: link, then
  one hold, `walk.py`'s `WAITS_ON` reading its marker; a `CYCLE` from chains.py's walk comes
  alone, since it needs the link's walk, still before any write
- S-147-9: `chains.py link --json` against the forge stand-in; `shipmill link --migrate` strips
  the code from the stderr line it reads
- S-147-10: each route, as the App and as the host, refused before any read
- S-147-11, S-147-12: `test_operations.py`'s code table, and the skills' and state model's text
