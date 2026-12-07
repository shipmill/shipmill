# S-118: An agent's code pull request lands only on a review by a session that pushed none of its commits

status: built
serves: G-2

## Problem

Spec 055 holds an agent's pull request that changes code UNREVIEWED until a review record
covers its head (S-055-13, S-055-14), but nothing compares the record's writer with whoever
wrote the commits. `src/shipmill/review_record.py` posts the record as the App with the head's
SHA and names no session, and every session writes as the App (D-14, D-54), so a record by the
session that pushed the change reads exactly like an independent one. On romamo/ena, from
2026-11-21 to 23, one CI change was reviewed by the session that wrote it, and four pull
requests landed with no record at their head (plan #2000, W-1).

G-2's measure, a change failure rate of at most 5%, rests on a review the maintainer can trust
without reading every diff. A review by the author of the change is no such review. This is
item W-1 of the accepted plan #2000, filed as #2040 with its check #2173: every merged agent
code pull request has a review record at its merged head, and the writer that record names is
none of the sessions that pushed the pull request's commits.

The App's author can't tell two sessions apart (D-62 already says an agent's text is read from
its marker, not its author), so both sides have to name their session in the text: each commit
a session writes, and each review record.

## Behaviour

**A session's id.** A session is a Claude Code session, named by the `session_id` Claude Code
gives every hook input: for a session `shipmill gate` starts, the id it starts the session with
(`--session-id`); for a session
started by hand, the id Claude Code gave it. A subagent's hook input carries its session's id,
so the agents a session dispatches (implementers, reviewers) are that session. A session id is
letters, digits, and dashes, 1 to 64 characters, compared in lowercase.

Adds: `Shipmill-Session`, `--writer`, `shipmill review record --writer`, `session-trailer`, `review-writer`, `<!-- shipmill:writer <id> -->`, `D-132`

**Each commit names its session** (`hooks/delivery.py`, spec 026's PreToolUse hook). A new rule,
`session-trailer`, guards `git commit` in every form (`--amend`, `-m`, `-F`, `-C`, `--fixup`,
after `git -C <dir>` and the wrappers S-026-8 reads), where the app-writes rule is on: in a repo
whose `.github/shipmill.toml` sets `[agents] app_id`, with the App available to the session
(D-54). It refuses, exit 2 and the three lines of S-026-9, a commit whose arguments carry no
`--trailer` naming the hook input's session id as `Shipmill-Session: <id>` or
`Shipmill-Session=<id>` (as `--trailer <value>` or `--trailer=<value>`), and one whose
`Shipmill-Session` trailer names another id. Its `Instead:` line is the same command with
`--trailer "Shipmill-Session: <id>"` in place of any other `Shipmill-Session` trailer, so the
session learns its id from the refusal. A hook input whose `session_id` is missing or not a
session id refuses the commit the same way, its `Rule:` line saying the input names no session.
Where the app-writes rule is off (no `app_id`, or a person's own session without the App's key),
`session-trailer` refuses nothing. A commit Git writes without `git commit` (a rebase, a
cherry-pick, a revert, a merge) is not guarded: a rebase and a cherry-pick keep the message, and
so the trailer, of the commit they copy.

**Each review record names its writer** (`src/shipmill/review_record.py`, `src/shipmill/cli.py`).
`shipmill review record` takes a new required option, `--writer <session id>`, checked with the
other arguments before any GitHub read: a missing or malformed `--writer` exits 2 with nothing
read or written. Then, after the checks S-055-16 runs and once the head is the current one, it
reads the pull request's commits (`repos/<owner>/<repo>/pulls/<n>/commits`, paged), and exits 2
writing nothing when the read fails, when it lists 250 commits (GitHub's cap, so the list may be
cut), or when a commit's message holds the line `Shipmill-Session: <writer>`:
`session <writer> pushed commit <sha7> to #<n>, so its review is another session's; nothing was
written`. This holds for `--verdict merge` and `--verdict refuse` alike. The record's body gains
the line `<!-- shipmill:writer <id> -->` right after the verdict's marker and, when given, the
findings line (spec 075), so `pr_gate.py`'s reading of the findings line as the second line is
unchanged.

A new rule of the delivery hook, `review-writer`, on where `session-trailer` is, refuses `shipmill
review record` (plain, `uvx shipmill==<version> review record`, or `uvx --from <spec> shipmill
review record`) whose `--writer` is missing or names another id than the hook input's session
id, exit 2, its `Instead:` line the same command with `--writer <id>`. The CLI can't read the
session id itself; the hook makes the session write its own.

**The merge gate compares them** (`skills/github-pr-triage/scripts/pr_gate.py`). Where spec 055
lets the `--bot-login`'s newest record covering the judged head, a `merge`, read READY, it now
counts only when, in this order:

1. its body names a writer: a line `<!-- shipmill:writer <id> -->` among the lines before its
   first blank line, else `  unreviewed: the review of <sha7> on record names no writer; review
   it again, then record it with shipmill review record`
2. the pull request's commits can be read whole: the read above lists fewer than 250, else `
   unreviewed: #<n> has 250 commits or more, more than the gate reads, so no record shows its
   review is another session's; a person's approval of <sha7> lands it`
3. no commit's message holds the line `Shipmill-Session: <writer>`, else `  unreviewed: the
   review of <sha7> on record is by session <writer>, which pushed commit <c7> to it; review it
   in another session, then record it with shipmill review record`
4. every commit with fewer than two parents holds a `Shipmill-Session: <id>` line, else `
   unreviewed: commit <c7> names no session, so no record shows its review is another
   session's; a person's approval of <sha7> lands it`, naming the first such commit

The first that fails gives the line. A merge commit (two parents or more) needs no trailer: its
own change is the base's, as `same_change` reads a rebase. A record that fails reads as no
`merge` record: a trusted person's APPROVED review covering the head still lets the pull request
read READY (S-055-14), and without one it reads UNREVIEWED, exit 9, with that line. A `refuse`
record keeps it UNREVIEWED as before, whoever wrote it. The commits are read once, only for an
agent's code pull request whose newest covering record is a `merge`. Docs-only pull requests and
a person's pull request need no record, as S-055-15 says. Records written before this build name
no writer, so an agent's code pull request open at the release needs a new record of its head.

**What this changes in specs 055 and 075.** S-055-14's `merge` record lets a pull request read
READY only when it passes the four checks above. S-055-16's `review record` takes `--writer` and
refuses a writer the commits name. The bodies S-075-4 and S-075-6 describe gain the writer line:
after the verdict's marker and the findings line when there is one, then the report, so "the
same body as before" of S-075-6 now holds the writer line too. S-075-7's "a merge record reads
READY with or without a findings line" holds only for a record that passes the four checks;
its reading of a refuse record, and of the findings line as the record's second line, is
unchanged.

**What the skills say.** `skills/github-issue-resolve/SKILL.md` (Phase 6) and
`skills/github-issue-triage/references/implementer-brief.md`: commit with `--trailer
"Shipmill-Session: <session id>"`, the id the hook's refusal names.
`skills/github-pr-triage/SKILL.md`, `skills/github-pr-triage/references/landing.md` (Recording
the review), and `skills/github-pr-triage/references/reviewer-brief.md`: record with `--writer
<session id>`; a reviewer's fix commits carry the trailer too, so a session that pushed a commit
to the pull request (a reviewer's fix included) records no review of it: it pushes, leaves the
pull request UNREVIEWED with its `unreviewed:` line, and another session reviews and records it.
A MERGE AFTER SMALL FIX is then recorded by the next session's review of the fixed head.

**Doctor** (`src/shipmill/doctor.py`) prints `session-trailer` and `review-writer` in its hooks
block, on or off by the same reading as app-writes (S-033-12), and the hook self-test (S-026-15)
runs a refused `git commit` without the trailer.

## Acceptance criteria

- S-118-1: With `[agents] app_id` set and the App available, the hook refuses `git commit -m x` with exit 2 naming `session-trailer` in the three lines of S-026-9, its `Instead:` line `git commit -m x --trailer "Shipmill-Session: <id>"` with the hook input's `session_id`; `git commit -m x --trailer "Shipmill-Session: <id>"` and `--trailer=Shipmill-Session=<id>` exit 0; a trailer naming another id exits 2 with an `Instead:` line naming the input's id in its place
- S-118-2: The `session-trailer` rule finds `git commit` after `git -C <dir>`, `cd <dir> &&`, leading `NAME=value` assignments, and inside `&&`, `;`, and `|` chains as S-026-8 does, and refuses `git commit --amend --no-edit` and `git commit -F <file>` without the trailer
- S-118-3: A hook input with no `session_id`, or one that isn't letters, digits, and dashes of 1 to 64 characters, makes `git commit` with any trailer exit 2 naming `session-trailer`, its `Rule:` line saying the input names no session
- S-118-4: Without `[agents] app_id`, or with it set and the App not available to the session (no `SHIPMILL_APP_KEY`, no key file), `git commit -m x` exits 0, and `git rebase`, `git cherry-pick`, `git revert`, and `git merge` exit 0 under every config
- S-118-5: The hook refuses `shipmill review record 5 --head <sha> --verdict merge --body-file r.md`, its `uvx shipmill==<version>` and `uvx --from <spec> shipmill` forms, and one whose `--writer` names another id, with exit 2 naming `review-writer` and an `Instead:` line carrying `--writer <id>` with the hook input's `session_id`; with `--writer <id>` it exits 0, and where the app-writes rule is off it exits 0
- S-118-6: `shipmill review record` without `--writer`, or with one that isn't a session id, exits 2 before any GitHub read or write
- S-118-7: `shipmill review record <n> --writer W` exits 2 and writes nothing, printing `session W pushed commit <sha7> to #<n>, so its review is another session's; nothing was written`, when a commit of pull request n holds the line `Shipmill-Session: W` (in any case), for `--verdict merge` and `--verdict refuse` alike; it exits 2 writing nothing when the commits read fails or lists 250 commits
- S-118-8: A review `shipmill review record` posts has the line `<!-- shipmill:writer <W> -->` right after the verdict's marker, or right after the findings line when `--findings` is given, followed by the report (amending the bodies of S-075-4 and S-075-6), and `pr_gate.py` still reads that findings line's confirmed count (S-075-7)
- S-118-9: `pr_gate.py` reads an agent's code pull request whose only review record at its head is the `--bot-login`'s `merge` written by `<!-- shipmill:writer W -->` while a commit of the pull request holds `Shipmill-Session: W` as UNREVIEWED, exit 9, with the line `  unreviewed: the review of <sha7> on record is by session W, which pushed commit <c7> to it; review it in another session, then record it with shipmill review record`
- S-118-10: The same pull request reads READY when the record's writer is another session than every commit's `Shipmill-Session` line, every other check passing
- S-118-11: The `--bot-login`'s newest covering `merge` record whose body has no `<!-- shipmill:writer <id> -->` line before its first blank line reads UNREVIEWED with `  unreviewed: the review of <sha7> on record names no writer; review it again, then record it with shipmill review record`
- S-118-12: A pull request with a commit of fewer than two parents and no `Shipmill-Session:` line reads UNREVIEWED with `  unreviewed: commit <c7> names no session, so no record shows its review is another session's; a person's approval of <sha7> lands it`, naming the first such commit; a merge commit of two parents with no trailer holds nothing
- S-118-13: A commits read listing 250 commits reads UNREVIEWED with `  unreviewed: #<n> has 250 commits or more, more than the gate reads, so no record shows its review is another session's; a person's approval of <sha7> lands it`
- S-118-14: When the record fails S-118-9, S-118-11, S-118-12, or S-118-13, a trusted person's APPROVED review without the agent marker covering the head lets the pull request read READY, as S-055-14 says; when several fail, the line is the first of: no writer, 250 commits, the writer a pusher, a commit naming no session
- S-118-15: `pr_gate.py` reads no commits list for a docs-only pull request, a person's pull request, or an agent's code pull request whose newest covering record is a `refuse` or that has no covering record, and reads it at most once per pull request per run
- S-118-16: `shipmill doctor`'s hooks block prints a `session-trailer` and a `review-writer` line, each on or off by the reading app-writes uses, and its hook self-test fails when a `git commit -m x` without the trailer, under a config with `app_id` and the App available, doesn't exit 2
- S-118-17: `skills/github-issue-resolve/SKILL.md`, `skills/github-issue-triage/references/implementer-brief.md`, `skills/github-pr-triage/SKILL.md`, `skills/github-pr-triage/references/landing.md`, and `skills/github-pr-triage/references/reviewer-brief.md` say what "What the skills say" says: the commit trailer, `review record --writer`, and that a session which pushed a commit to a pull request leaves its review record to another session

## Out of scope

- **A change a rebase's conflict resolution or a merge commit brings in.** Both keep, or add no,
  session trailer, so the session that resolved the conflict can still record the head. Spec
  055's coverage already asks for a new record when a head's own change differs from the
  recorded one (S-055-6, S-055-14); reading who resolved a conflict is a follow-up if the
  records show it happening
- **A session that evades the hook** (`bash -c`, `eval`, a hook that can't start, S-026-8,
  S-026-19): its commits name no session and hold the pull request (S-118-12), so an evasion
  fails closed, and a forged trailer or `--writer` is no case this spec defends against: it
  makes an agent's review independent by code, not proof against a hostile session
- **Telling subagents of one session apart.** A fresh reviewer agent dispatched by the session
  that pushed the change counts as that session; the plan's check reads sessions
- **Who pushed, from GitHub's events.** Every session pushes as the App, so the push events
  can't tell sessions apart; the commits' trailers are the record
- **The 14-day read of #2173's check across the fleet.** It is the check's, read by hand from
  the records and the trailers; no command here reports it

## Decisions relied on

- D-14: every session writes as the App, so the record's author can't name its writer
- D-54: the delivery hook's rules, read where the app-writes rule is on; this spec adds two rules
  to them as D-132 records
- D-62: an agent's text is read from what it says, never from its author; the writer is read from
  the record's line and the session from the commit's trailer
- D-132: an agent's code pull request lands only on a review record whose writer is none of the
  sessions its commits name

## Issues

- shipmill/shipmill#2191: S-118-6, S-118-7, S-118-8
- shipmill/shipmill#2192: S-118-1, S-118-2, S-118-3, S-118-4, S-118-5, S-118-16
- shipmill/shipmill#2193: S-118-9, S-118-10, S-118-11, S-118-12, S-118-13, S-118-14, S-118-15, S-118-17

## Verification

- S-118-1: read `session-trailer` in `hooks/delivery.py`, and in the session that built #2193, under the released 0.248.0 plugin with the App available, each `git commit` passed only with `--trailer "Shipmill-Session: <its id>"`; holds
- S-118-2: read the rule's command split, which is S-026-8's shared reader, and `tests/test_session_trailer_hook.py` runs `--amend --no-edit`, `-F`, and every chain form; holds
- S-118-3: read the hook's session-id check, `[A-Za-z0-9-]{1,64}`, run before any trailer is compared; holds
- S-118-4: read the rule's guard, the app-writes reading of S-033-12, and that it matches `commit` alone among git's subcommands; holds
- S-118-5: ran `shipmill review record 5 --head <sha> --verdict merge --body-file <file>` without `--writer` in the #2193 session: the hook refused it, exit 2, `Rule:` naming `review-writer` and `Instead:` adding `--writer <the session's id>`; holds
- S-118-6: read `SessionId` in `src/shipmill/review_record.py` and the parser's required `--writer`, both checked before the first `gh` call; holds
- S-118-7: read `_not_a_pusher`, run after the head check and before the post, its case-insensitive `Shipmill-Session` line and its 250-commit cap, for both verdicts; holds
- S-118-8: read `record`'s body: the marker, the findings line when given, then the writer line, then the report; `pr_gate.py`'s `confirmed_of` still reads the second line; holds
- S-118-9: read `not_independent` in `pr_gate.py`: a commit whose own `Shipmill-Session` line names the writer gives the spec's line with the commit's sha7; holds
- S-118-10: the same function returns no line when every check passes, and `unreviewed` then reads the record as before; holds
- S-118-11: read `writer_of`: it stops at the body's first blank line and reads only a whole `<!-- shipmill:writer <id> -->` line; holds
- S-118-12: the fourth check skips a commit of two parents or more and names the first other commit with no session line; holds
- S-118-13: the second check gives the line once the read lists 250 commits; holds
- S-118-14: `unreviewed` keeps a failing merge record's line only when no trusted person's approval covers the head, and the checks run in the spec's order; holds
- S-118-15: the commits are read only inside `not_independent`, past a writer, for the newest covering `merge` record of an agent's code pull request, through `commits_once`, kept per pull request and head for the run; holds
- S-118-16: read `doctor.py`'s hooks block and its self-test commit case, run with `app_id`, the App, and a session id; holds
- S-118-17: read the five skill files: the commit trailer, `review record --writer`, and the rule that a session which pushed a commit leaves its review record to another session; holds
