# S-002: Prune landed worktrees

status: built

## Problem

Every session shipmill's skills start can leave a git worktree and a local branch behind.
github-issue-resolve removes its own `tmp/wt-<slug>`, and github-issue-triage and
github-pr-triage remove the worktrees their own agents created once the PR merges; a
session that exits first leaves its worktrees with no owner, and a later pass won't touch
what it didn't create. `shipmill gate` starts sessions unattended, so worktrees under
`.claude/worktrees/` and `tmp/wt-*` pile up with nothing to collect them: this repo's
checkout held five from merged PRs (#112, #113, #115) plus github-pr-triage's `review-<n>`
worktrees. shipmill/shipmill#116 asks for a command that removes only what provably landed,
run by the gate on each tick, and a report of what stays behind too long.

## Behaviour

### The command

`shipmill [--repo <checkout>] worktrees [--prune [--dry-run]] [--json]`, a new subcommand in
`src/shipmill/commands/worktrees.py` backed by `src/shipmill/domain/gate/worktrees.py`. `--repo` is any
checkout of the repository (the main one or a linked worktree, such as the gate's
`tmp/shipmill-gate`); the command reads every worktree of the repository from
`git worktree list --porcelain`, through `src/shipmill/host/git.py`.

Before judging, it reads the default branch the way `refresh` in `src/shipmill/ops/checkout.py` does
(`git ls-remote --symref origin HEAD`), fetches it, and compares against the fetched
`origin/<default>`. It then gives each worktree one verdict, REMOVABLE or KEPT, with the
reason for KEPT. A worktree is REMOVABLE only when every check below passes; the first check
that fails, in this order, is its reason:

| Check | Kept with reason |
|---|---|
| It is the main checkout | `main checkout` |
| It is the checkout `--repo` names | `current checkout` |
| Its path is `<W>/.claude/worktrees/<name>` or `<W>/tmp/wt-<name>`, where `<W>` is the main checkout or another worktree of the repository | `not a shipmill worktree` |
| Its directory exists (git doesn't list it `prunable`) | `directory missing` |
| It isn't locked (no `locked` line) | `locked: <git's lock reason>` |
| Its HEAD is on a branch | `detached HEAD` |
| Its branch isn't the default branch | `holds the default branch` |
| It was created 24 hours ago or earlier, or (D-246) the session that started its subagent exited and a pull request found for it merged or closed (below) | `created <N>h ago` |
| No live Claude Code session's `cwd` is the worktree or inside it | `live session <name>` |
| No other worktree of the repository lies inside it (`git status` can't see one under an ignored path, and `git worktree remove` would delete it), except (D-246) a detached, unlocked, clean one whose HEAD landed (below) | `holds worktree <path>` |
| `git status --porcelain` in it prints nothing (untracked files count) | `uncommitted changes` |
| Every commit on its branch landed on `origin/<default>` (below) | `<N> commit(s) not landed` |
| No open pull request has its branch as head | `open PR #<n>` |

Why only `.claude/worktrees/` and `tmp/wt-*`: those are the paths shipmill's skills and
Claude Code's agent isolation create. The gate's own dedicated checkout (`tmp/shipmill-gate`
in `skills/shipmill-setup/SKILL.md`, The gate; required detached and clean by
`require_dedicated` in `src/shipmill/ops/checkout.py`) is a linked worktree that a looser rule
would judge on the remaining checks alone, and a user's own linked worktrees are theirs.

Age is the modification time of the worktree's `commondir` file under
`<git-common-dir>/worktrees/<id>/`, which git writes once when it creates the worktree. The
24-hour floor covers a session that just created a worktree and hasn't committed yet: its
branch has no commit outside the default branch, which the landed check alone would pass.

Since #3768 (D-246, superseding D-127), the floor doesn't keep a worktree whose work is over:
one under a day old goes on to the later checks when the session that started the subagent
working in it has exited, and is then REMOVABLE only when a pull request found for it as below
(by name, upstream, or number) merged or closed unmerged into the default branch; with no such
pull request it stays KEPT as `created <N>h ago`, and so it does when any later check fails.
The parent is read from Claude Code's files, which are no public contract: a worktree
`<W>/.claude/worktrees/agent-<id>` is a subagent's, its transcript
`~/.claude/projects/<folder>/<parent session id>/subagents/agent-<id>.jsonl` names its parent,
and a running session has a `~/.claude/sessions/<pid>.json` whose `sessionId` is its id. The
parent exited when exactly one transcript names it and no session file has its id; any other
name, no transcript or two, a parent folder that isn't a session id, a missing sessions folder,
or a session file that isn't a JSON object with a string `sessionId` leaves the floor in place,
and none of it is an error.

**Inner worktrees.** Since #3768 (D-246), a worktree inside a candidate, such as a baseline
checkout a subagent made at `tmp/wt-main` or `tmp/main-<N>` to compare against, no longer keeps
it for good: when every inner worktree is detached, has its directory, isn't locked, and has no
uncommitted or untracked change, and its HEAD is an ancestor of `origin/<default>` or one of
the heads of a pull request found for the candidate that merged into the default branch, the
candidate is judged on its remaining checks. When it is REMOVABLE, its reason names them
(`with worktree <path>, ...`, after the branch-kept note when it has one), and the prune
removes each inner worktree with `git worktree remove`, the deepest first, before the
candidate; their own rows then print REMOVED (WOULD_REMOVE on a dry run) with the reason
`inside worktree <path>`. One inner worktree on a branch, locked, missing, changed, or at a
commit found nowhere else keeps the candidate as `holds worktree <path>`, naming it.

**Landed.** The branch's commits are `git rev-list --no-merges origin/<default>..<branch>`;
none means its tip is on the default branch. The rules are those of
`skills/github-pr-triage/scripts/landed.py`, reimplemented in `src/shipmill/domain/gate/worktrees.py`
(the package doesn't import skill scripts), with its window of the 500 newest non-merge
commits of `origin/<default>`. A commit landed when:

- It is an ancestor of `origin/<default>`, or
- Its `git patch-id --verbatim` matches a commit in the window, or
- Its patch id without `CHANGELOG.md` matches one in the window computed the same way (a
  commit that changes only `CHANGELOG.md` has no such id and counts as not landed)

Since #1213 (D-92), every patch id here, and in the merged pull request rule below, keeps
whitespace (`--verbatim`, as landed.py's do since #1215): a re-indented line can change
what code means, as in Python, so a commit that differs from every landed one only in
whitespace has not landed. `--verbatim` needs git 2.40 or later; the command asks git once
per run (`git patch-id --verbatim` on an empty patch), and on a git that refuses it no commit
lands by patch id at all, in the window, in the squash rule, or against a merged pull
request's commits, so those worktrees stay KEPT for a person to clean up; ancestry and a
merged pull request's heads still prove a commit landed.

When some commit fails those, the branch still landed as a squash merge if the patch id of
its whole diff (`git diff <merge-base> <tip>`) matches one commit in the window, exactly or
without `CHANGELOG.md`. landed.py matches commit by commit, so a multi-commit PR squashed
into one reads NOT LANDED there; this rule closes that gap without trusting the PR state.

When review force-pushed the pull request (a rebase, an amend, a part dropped) before it was
squash-merged, none of those rules can see the worktree's commits, which are in no merged
history. So a branch also landed when its tip is, or was before a force-push, the head of a
pull request merged into the default branch whose head branch is the worktree's branch name
or its upstream branch on origin (added in #244); one merged into another branch, such as a
stacked pull request's parent, proves nothing. A merged pull request's heads are its head when merged, its
commits, and the commit before and after each of its force-pushes
(`HeadRefForcePushedEvent` in its timeline); they are matched by commit SHA, never by the
branch name alone, so a merged pull request from an earlier use of the same name proves
nothing. When the tip is not one of them but an earlier commit of the branch is, that commit
and every commit before it landed with the pull request, and only the commits after the
newest such one count as not landed. All of it comes from one `gh api graphql` request per
run, made before judging and only when some worktree's branch holds a commit
`origin/<default>` doesn't: for each such branch name and upstream name, the newest 20
merged pull requests with that head, each with its last 100 commits and its last 100
force-pushes. A gh failure, or an answer shipmill can't read, exits 2 and removes nothing,
as a failing `gh pr list` does.

Since #1207 (D-91, superseding D-24), a local branch named `review-<N>`,
`review-<N>-<suffix>`, `push-<N>`, `land-<N>`, or, since #2875 (D-212, superseding D-91),
`land-<N>-<8 hex>` (github-pr-triage's, with no upstream) is
also read as pull request #N: the same request reads #N by number, and a number GitHub has
no pull request for (its `NOT_FOUND` error on that alias, and no other error) or an unmerged
one finds nothing. And once a pull request merged into the default branch is found by name,
upstream, or number, a commit of the branch also landed when its patch id matches one of
that pull request's own non-merge commits, exactly or with `CHANGELOG.md` left out of both,
compared commit by commit: a rebase made locally and never pushed has no SHA GitHub knows.
Those commits come from `git fetch --no-write-fetch-head origin refs/pull/<N>/head`, once per
such pull request and only when the SHA rule leaves a commit unlanded; it writes no ref, and
a fetch that fails gives no patch id, so the commits stay unlanded. A commit with a change the
pull request never had, such as an unpushed review fix, still counts as not landed.

Since #1926 (D-127, refining D-91), a worktree whose pull request merged
into the default branch, found by name, upstream, or number as above, is REMOVABLE even when
some of its commits aren't proven landed, as when its branch was rewritten on origin after it
committed (a later push from another worktree, a rebase with a resolved conflict): it has
already passed the local checks (no live session, no modified or untracked file), and no open
pull request may have its branch. Its reason is the note `branch <name> kept: <N> commit(s)
not proven landed (<sha>, ...)`, each commit by its first 12 hex digits, and the prune removes
its directory only, never its branch. Without a merged pull request such a worktree stays KEPT
as `<N> commit(s) not landed`, and one whose commits are all proven landed still goes with
its branch.

Since #2062 (D-127), the same holds for a worktree whose pull request into the default branch
closed unmerged, found by name, upstream, or number as above: the same request reads, for
each branch name and upstream name, the newest 20 pull requests with that head closed
unmerged (only their number, head, and base, no extra call), and reads a number's state.
Such a pull request proves no commit landed, so the branch holds the only copy of its
commits: the worktree is REMOVABLE with the same note, and the prune removes its directory
and never its branch. A merged pull request found for the same worktree takes precedence, so
its rules above are unchanged; an open pull request from its branch (a newer one, or the
same one reopened, which is then no longer closed) keeps it as `open PR #<n>`, or as
`<N> commit(s) not landed` when only its number found it.

**Live sessions.** The command runs `claude agents --json` (no `--cwd`, which filters to
background sessions only) and reads every row's `cwd`. On this machine it prints a JSON
array of the active sessions, interactive and background, each with `pid`, `cwd`, `kind`,
`name`, `status`, `sessionId`, `startedAt`, and for background sessions `id` and `state`. A
subagent running in an isolated worktree has no row of its own (its parent's `cwd` is where
the parent started); Claude Code locks such a worktree (`locked claude agent <name> (pid
...)`) while the agent runs, which the lock check covers. If `claude` isn't on `PATH`, exits
non-zero, prints something other than a JSON array, or prints a row without a string
`cwd`, the command exits 2 with a message naming the problem and removes nothing.

**Open pull requests.** One `gh pr list --state open --json number,headRefName` call
through `src/shipmill/github.py`; a pull request matches when its head is the worktree's
branch name or that branch's upstream branch on origin. A gh failure exits 2 and removes
nothing.

**Output.** A table, one row per worktree, with the columns `verdict`, `path` (relative to
the main checkout), `branch` (`-` when detached), `age` (whole hours under two days, else
days), and `reason`. `--json` prints one object instead:
`{"worktrees": [{"path", "branch", "head", "verdict", "reason", "created", "age_hours"}]}`,
with `created` in ISO 8601 with offset, `branch` and `reason` null when they don't apply.

**Prune.** `--prune` removes each REMOVABLE worktree with `git worktree remove <path>`
(never `--force`, so git refuses anything that changed since the check), then deletes the
local branch it held with `git branch -D` (the landed check already proved its commits on
the default branch; `-d` would refuse a squash-merged branch), except a row whose note says
its branch is kept (#1926, #2062), whose branch stays. Those rows print with the
verdict REMOVED; KEPT rows print unchanged. No other branch is deleted. `--prune --dry-run`
runs every check and prints the REMOVABLE rows as WOULD_REMOVE, removing and deleting
nothing; `--dry-run` without `--prune` is refused with exit 2. If a removal or branch
deletion fails, the prune stops there and exits 2 naming the worktree and git's error;
what it removed before stays removed.

**Exit codes**, as the other commands: 0 done, whether or not anything was kept or removed;
2 bad arguments, a refused state, or a failing `git`, `gh`, or `claude` (raised as
`ReleaseError`, printed by `cli.run`).

### The gate

`gate()` in `src/shipmill/gate.py` prunes on each tick with the same code, after
`check_checkout` and before the hold check, so it prunes while a `shipmill-hold` issue is
open: D-15 stops the gate from starting sessions, and a prune starts none and removes only
landed, clean work. `shipmill gate --dry-run` runs the prune as `--prune --dry-run` does.
The gate's text output adds a `pruned <path> (<branch>)` line per removed worktree (`would
prune` under `--dry-run`); its `--json` record gains `"pruned": [<path>, ...]`, the paths
removed or, under `--dry-run`, the ones it would remove. A prune error exits 2 like any
other gate error, and the gate starts no session on that tick.

### The report

Spec 044 moved this report: `watch_state.py` no longer reads worktrees, and `shipmill
factory`'s worktrees line lists each kept shipmill worktree over 7 days old with its fix
(S-044-7).

`skills/github-ship-watch/scripts/watch_state.py`, for a repo whose release workflow is
shipmill's (where it already runs `uvx --from <tool> shipmill plan`), runs
`uvx --from <tool> shipmill --repo <repo-dir> worktrees --json` and adds one
`WORKTREE_STALE` row per worktree whose verdict is KEPT, whose path is a shipmill worktree
(the reasons `main checkout`, `current checkout`, and `not a shipmill worktree` never
report), and whose age is over 7 days: the subject is its path, the detail its reason. The
row is report-only: not in `ACTION`, not in `AGENT`, so it never starts a gate session. The
7 days are a constant in the script. A failing `shipmill worktrees` fails the watch run as
a failing plan does.

### Docs

- `skills/github-ship-watch/SKILL.md`: the `WORKTREE_STALE` row and what a person does with
  it (finish, push, or remove the work by hand)
- `skills/shipmill-setup/SKILL.md`, The gate: the gate prunes landed worktrees on each tick,
  and `shipmill worktrees` shows why the rest are kept
- `skills/github-issue-resolve/SKILL.md`, `skills/github-pr-triage/SKILL.md`, and
  `skills/github-issue-triage/SKILL.md` keep their own cleanup (D-12); each says that what a
  session leaves behind once it exits is the gate's prune's to remove

## Acceptance criteria

- S-002-1: `shipmill worktrees` prints one table row per worktree of the repository with its verdict, path relative to the main checkout, branch, age, and the reason for each KEPT row, exits 0, and removes nothing
- S-002-2: `shipmill worktrees --json` prints one JSON object whose `worktrees` list holds each worktree's path, branch, head, verdict, reason, created time, and age in hours
- S-002-3: the main checkout is KEPT as `main checkout`, the checkout `--repo` names as `current checkout`, and a linked worktree outside `.claude/worktrees/` and `tmp/wt-*` (such as a detached, clean `tmp/shipmill-gate` whose every other check passes) as `not a shipmill worktree`
- S-002-4: a candidate worktree whose directory is missing, that is locked, that is on a detached HEAD, or that holds the default branch is KEPT with `directory missing`, `locked: <reason>`, `detached HEAD`, or `holds the default branch`
- S-002-5: a candidate worktree created less than 24 hours ago, by its `commondir` file's modification time, is KEPT as `created <N>h ago`
  - Amended by D-246 (#3768): unless the session that started its subagent exited and a pull request found for it merged or closed (S-002-25)
- S-002-6: a candidate worktree whose path is, or contains, the `cwd` of a session `claude agents --json` lists is KEPT as `live session <name>`
- S-002-7: a candidate worktree with a modified, staged, or untracked file is KEPT as `uncommitted changes`
- S-002-8: a candidate worktree whose branch has a commit not on `origin/<default>` by ancestry, by patch id, or by patch id without `CHANGELOG.md`, and whose whole diff matches no default-branch commit either, is KEPT as `<N> commit(s) not landed`; a commit that changes only `CHANGELOG.md` counts as not landed
  - Amended by D-92 (#1213): every patch id is `git patch-id --verbatim`, whitespace kept, in place of `--stable`
- S-002-9: a candidate worktree whose branch was rebase-merged, merged with a merge commit, or squash-merged from several commits (with or without a hand-resolved `CHANGELOG.md`), and that passes every other check, is REMOVABLE
- S-002-10: a candidate worktree whose branch, or its upstream branch, is the head of an open pull request is KEPT as `open PR #<n>`
- S-002-11: when `claude` is missing, `claude agents --json` exits non-zero, prints anything but a JSON array, or prints a row without a string `cwd`, `shipmill worktrees` (with or without `--prune`) exits 2 with a message naming the problem and removes no worktree and no branch; a failing `gh pr list` does the same
- S-002-12: `shipmill worktrees --prune` removes every REMOVABLE worktree and the local branch it held, prints them as REMOVED, leaves every KEPT worktree, every other local branch (including landed branches no worktree holds), and every remote branch in place, and exits 0
  - Amended by D-127 (#1926): a REMOVABLE worktree whose note says `branch <name> kept` loses its directory and keeps its local branch (S-002-23)
- S-002-13: `shipmill worktrees --prune --dry-run` prints the REMOVABLE worktrees as WOULD_REMOVE and removes no worktree and no branch; `--dry-run` without `--prune` exits 2
- S-002-14: when `git worktree remove` or the branch deletion fails for a worktree, `--prune` exits 2 naming that worktree and git's error, and removes no worktree after it
- S-002-15: `shipmill gate` prunes on each tick, including a tick that reports HELD while a `shipmill-hold` issue is open, prints a `pruned <path> (<branch>)` line per removed worktree, and lists them under `pruned` in `--json`
- S-002-16: `shipmill gate --dry-run` removes no worktree and lists the worktrees it would prune; a prune error makes `shipmill gate` exit 2 without launching a session
  - Amended by spec 045 (D-56): the gate prunes after its decision, only every `[agents] prune_hours`, and a prune error prints `prune failed: <first line>` and leaves the tick's decision, launch, and exit code as they are (S-045-1, S-045-4, S-045-6); `shipmill worktrees --prune` still exits 2 on an error
- S-002-17: dropped in #731, see S-044-7 (`shipmill factory` lists the kept shipmill worktrees older than 7 days)
- S-002-18: `skills/github-ship-watch/SKILL.md` documents where the kept worktrees are reported (the `WORKTREE_STALE` row until #731, a pointer to `shipmill factory` since spec 044), and `skills/shipmill-setup/SKILL.md`'s gate section documents the gate's prune and `shipmill worktrees`, and the github-issue-resolve, github-pr-triage, and github-issue-triage skills each say that the worktrees a session leaves behind once it exits are the gate's prune's to remove
- S-002-19: a candidate worktree that holds another worktree of the repository inside it, even under an ignored path, is KEPT as `holds worktree <path>`, its path relative to the main checkout (added in #131)
  - Amended by D-246 (#3768): unless every inner worktree is detached, unlocked, clean, and at a landed commit (S-002-26)
- S-002-20: a candidate worktree whose branch tip is, or was before a force-push, the head of a pull request merged into the default branch whose head branch is its branch or that branch's upstream, matched by commit SHA, and that passes every other check, is REMOVABLE; one with commits after such a head is KEPT as `<N> commit(s) not landed`, counting only those commits; the merged pull requests are read in one request before judging, and a failing read exits 2 and removes nothing (added in #244)
  - Amended by D-91 (#1207): a local branch named `review-<N>`, `review-<N>-<suffix>`, `push-<N>`, or `land-<N>` also finds pull request #N, read by number in the same request (a number with no pull request finds nothing); once a pull request merged into the default branch is found by name, upstream, or number, a commit whose patch id matches one of its commits (from `refs/pull/<N>/head`), exactly or without `CHANGELOG.md`, landed too, so a locally rebased copy is REMOVABLE and one with a commit of its own is KEPT as `1 commit(s) not landed`; a `refs/pull/<N>/head` that can't be fetched proves nothing
  - Amended by D-127 (#1926): a worktree whose commits after a merged head, or of its own, aren't proven landed, while a pull request from it merged into the default branch, is REMOVABLE with its branch kept (S-002-23) instead of KEPT as `<N> commit(s) not landed`
  - Amended by D-212 (#2875): a local branch named `land-<N>-<8 hex>`, the 8 hex characters the first 8 of its session's id, also finds pull request #N, as `land-<N>` does
- S-002-21: a candidate worktree whose commit differs from a landed commit, on the default branch or among a merged pull request's commits, only in whitespace (such as a re-indented line) is KEPT as `1 commit(s) not landed`, while a copy identical byte for byte, whitespace included, is REMOVABLE (added in #1213)
  - Amended by D-127 (#1926): against a merged pull request's commit, the whitespace-only copy is REMOVABLE with its branch kept (S-002-23), its commit named as not proven landed
- S-002-22: on a git without `git patch-id --verbatim` (older than 2.40), no commit lands by patch id, so a rebased copy of a landed commit or of a merged pull request's commit is KEPT as `1 commit(s) not landed` and no `refs/pull/<N>/head` is fetched, while a branch whose commits are ancestors of `origin/<default>`, or whose tip was a merged pull request's head, is still REMOVABLE (added in #1213)
  - Amended by D-127 (#1926): the rebased copy of a merged pull request's commit is REMOVABLE with its branch kept (S-002-23), its commit named as not proven landed
- S-002-23: a candidate worktree with commits not proven landed, whose branch, upstream, or number finds a pull request merged into the default branch, and that passes every local check and has no open pull request, is REMOVABLE with the reason `branch <name> kept: <N> commit(s) not proven landed (<sha>, ...)`; `--prune` removes its directory and keeps its local branch at the same commit, while a worktree with a modified or untracked file stays KEPT as `uncommitted changes` and one whose branch is the head of an open pull request as `open PR #<n>` (added in #1926)
- S-002-24: a candidate worktree with commits not proven landed, whose branch, upstream, or number finds a pull request into the default branch closed unmerged, read in the same request as the merged ones, and that passes every local check and has no open pull request, is REMOVABLE with the reason `branch <name> kept: <N> commit(s) not proven landed (<sha>, ...)`; `--prune` removes its directory and keeps its local branch at the same commit, while one with a modified or untracked file stays KEPT as `uncommitted changes`, one whose branch heads a newer open pull request as `open PR #<n>`, and a `review-<N>` whose #N was reopened, or one whose pull request closed into another branch, as `<N> commit(s) not landed`; a merged pull request found for the same worktree takes precedence (added in #2062)
- S-002-25: a candidate worktree `<W>/.claude/worktrees/agent-<id>` created less than 24 hours ago, whose pull request into the default branch, found by name, upstream, or number, merged or closed unmerged, and the session that started its subagent exited (exactly one transcript `~/.claude/projects/*/<parent>/subagents/agent-<id>.jsonl` names it and no `~/.claude/sessions/*.json` has its `sessionId`), is judged on the later checks and REMOVABLE when it passes them; it stays KEPT as `created <N>h ago` while that session runs, when the parent can't be found or Claude Code's files can't be read (never an error), when no such pull request is found, and when a later check fails (added in #3768)
- S-002-26: a candidate worktree whose every inner worktree is detached, unlocked, clean, and at a commit `origin/<default>` holds or among a merged pull request's heads found for it, and that passes every other check, is REMOVABLE with `with worktree <path>` in its reason; `--prune` removes each inner worktree with `git worktree remove` before it, and their rows print REMOVED (WOULD_REMOVE under `--dry-run`, which touches nothing) as `inside worktree <path>`; one inner worktree with a change, on a branch, locked, or at a commit found nowhere else keeps the candidate as `holds worktree <path>` (added in #3768)

## Out of scope

- Local branches no worktree holds, landed or not: the prune deletes only the branch a pruned worktree held
- Remote branches of merged pull requests: shipmill/shipmill#117
- A config key for the 7-day report threshold or the 24-hour floor: both are constants; a key in `.github/shipmill.toml` (D-4) is a later change if a repo needs another value
- Worktrees whose directory is missing: reported, left to `git worktree prune` by hand
- Making github-issue-resolve lock its `tmp/wt-*` worktree while its session runs: the 24-hour floor and the `cwd` check cover it for now
- Pruning across a fleet of repos or checkouts other than the one `--repo` names

## Decisions relied on

- D-15
- D-212 (supersedes D-91, which superseded D-24, adding `land-<N>-<8 hex>`)
- D-92
- D-246 (supersedes D-127, which refined D-91, adding the floor for a finished subagent worktree and inner baseline checkouts)

## Issues

- shipmill/shipmill#122: S-002-1, S-002-2, S-002-3, S-002-4, S-002-5, S-002-6, S-002-7, S-002-8, S-002-9, S-002-10, S-002-11, S-002-19
- shipmill/shipmill#123: S-002-12, S-002-13, S-002-14
- shipmill/shipmill#124: S-002-15, S-002-16
- shipmill/shipmill#125: S-002-17, S-002-18
- shipmill/shipmill#244: S-002-20
- shipmill/shipmill#1213: S-002-21, S-002-22
- shipmill/shipmill#1926: S-002-23
- shipmill/shipmill#2062: S-002-24
- shipmill/shipmill#3768: S-002-25, S-002-26

## Verification

Checked on main plus #125's PR, in a scratch clone of shipmill/shipmill (origin on GitHub,
so `gh pr list` and `claude agents --json` ran for real) with one worktree per case and
`commondir` back-dated with `touch`, and by the tests `specs.py coverage --spec 002` lists
(all passing):

- S-002-1: `shipmill --repo <scratch> worktrees` printed one row per worktree with verdict, path relative to the main checkout, branch (`-` for detached), age (`0h`, `3d`, `10d`), and a reason on each KEPT row, exited 0, and `git worktree list` was unchanged after it; holds
- S-002-2: `worktrees --json` printed one object whose `worktrees` rows each held path, branch, head, verdict, reason, created (ISO 8601 with offset), and age_hours, null for the main checkout's created and age; holds
- S-002-3: run from `tmp/shipmill-gate`, the JSON kept `.` as `main checkout` and `tmp/shipmill-gate` as `current checkout`; run from the main checkout, the detached clean `tmp/shipmill-gate` (10 days old) read `not a shipmill worktree`; holds
- S-002-4: a removed `tmp/wt-gone` read `directory missing`, a `git worktree lock --reason "testing the lock"` one `locked: testing the lock`, a detached one `detached HEAD`, and `git worktree add -f tmp/wt-main main` `holds the default branch`; holds
- S-002-5: a worktree added just before read `created 0h ago`; holds
- S-002-6: the real `claude agents --json` was read on every run; a session `cwd` inside a candidate keeping it as `live session <name>` is checked by the tests only (no session could be started inside the scratch clone); holds in the tests
- S-002-7: `tmp/wt-dirty` with one untracked file read `uncommitted changes`; modified and staged files by the tests; holds
- S-002-8: `tmp/wt-wip` with one new commit read `1 commit(s) not landed`; the patch-id and CHANGELOG-only cases by the tests; holds
- S-002-9: a branch at `origin/main~3` read REMOVABLE; rebase, merge-commit, and multi-commit squash merges, with and without a hand-resolved CHANGELOG, by the tests; holds
- S-002-10: a worktree on `feat/max-wait-minutes` at `origin/main`, the head of open PR #149, read `open PR #149`; the upstream-branch match by the tests; holds
- S-002-11: `--prune` with `claude` off `PATH` exited 2 with `claude is not on PATH: ...`, and with `GH_TOKEN=invalid` exited 2 with `gh pr list ... failed: HTTP 401`; the worktree list and branches were unchanged after both; the other `claude agents` failures by the tests; holds
- S-002-12: `worktrees --prune` printed `.claude/worktrees/landed` and `tmp/wt-outer/tmp/wt-inner` as REMOVED, removed both and their branches, and left the 10 other worktrees, `main`, the landed branch `spare` no worktree held, and origin's branches in place, exiting 0; holds
- S-002-13: `--prune --dry-run` printed the two REMOVABLE rows as WOULD_REMOVE and removed nothing; `worktrees --dry-run` exited 2 with `--dry-run goes with --prune`; holds
- S-002-14: by the tests only (a branch git can't delete, a worktree changed after the check), each stopping the prune with exit 2 naming the worktree and git's error and touching nothing after it; holds in the tests
- S-002-15: `shipmill --repo <scratch>/tmp/shipmill-gate gate shipmill/shipmill --dry-run` listed `would prune .claude/worktrees/landed (landed)` and `--json` `"pruned": [".claude/worktrees/landed"]`; a real tick's `pruned` line and the held tick by the tests, since a real tick would start a session; holds
- S-002-16: that dry-run removed nothing; with `GH_TOKEN=invalid` the gate exited 2 on the prune's `gh pr list` before any launch; holds
- S-002-17: dropped in #731; before it, `watch_state.py shipmill/shipmill --repo-dir <scratch>/tmp/shipmill-gate --json` printed `WORKTREE_STALE` rows with `agent: false` for `tmp/wt-dirty` (`uncommitted changes; created 9d ago`) and `tmp/wt-wip` (`1 commit(s) not landed; created 10d ago`) and none for `.`, `tmp/shipmill-gate`, the 2-day-old detached worktree, or the REMOVABLE one; WORKTREE_STALE is in neither `ACTION` nor `AGENT`, and the gate's dry run counted it as no work; holds
- S-002-18: `test_s002_18_the_skills_document_the_report_and_the_gates_prune` reads the five SKILL.md files: github-ship-watch's repair and agent tables list WORKTREE_STALE, shipmill-setup's The gate describes the prune and `shipmill worktrees`, and github-issue-resolve, github-pr-triage, and github-issue-triage each say the worktrees a session leaves behind once it exits are the gate's prune's to remove (D-12); holds
- S-002-19: `tmp/wt-outer` holding the worktree `tmp/wt-outer/tmp/wt-inner` (under the ignored `tmp/`) read `holds worktree tmp/wt-outer/tmp/wt-inner`; holds
- S-002-20: the GraphQL read against romamo/treaty for `feat/54-audit-false` returned #75 with heads `7a275f8` and the force-pushed-away `b2e3b25`, the worktree's only commit; the treaty case, a rebased and review-fixed squash merge through an upstream of another name, a commit after the merged head (`1 commit(s) not landed`), a reused branch name, and a failing read, by the tests; holds. Amended in #1207: the read against shipmill/shipmill for `review-1203` and the numbers 1203, 1207 (an issue), and 999999 returned #1203 alone, merged into `main` with its 2 commits, and `git fetch --no-write-fetch-head origin refs/pull/1203/head` succeeded; the numbered names, a `review-<N>` at #N's head, a locally rebased copy (one commit's `CHANGELOG.md` resolved against a newer main), a rebased copy with a commit of its own, an open #N, #N merged elsewhere, a missing #N, and a `refs/pull/<N>/head` that can't be fetched, by the tests; holds
- S-002-21: by the tests only, on git 2.50.1: a commit that moves one Python line out of an `if` by its indentation alone read `1 commit(s) not landed` against both a default-branch commit and a merged pull request's commit, each of which read REMOVABLE with `--stable`, and the byte-identical copies read REMOVABLE; holds in the tests
- S-002-23: by the tests only, in a scratch repository with origin beside it: a worktree pushed, then rewritten on origin as pull request #7 that squash-merged, read REMOVABLE with `branch feat/rw kept: 1 commit(s) not proven landed (<sha>)`, printed WOULD_REMOVE under `--prune --dry-run` with nothing touched, and under `--prune` lost its directory while `feat/rw` stayed at its commit and a landed worktree beside it went with its branch; the same with a modified file or an untracked one read `uncommitted changes` and `--prune` left both whole; one whose branch heads open #9 read `open PR #9`; holds in the tests
- S-002-24: by the tests only, in a scratch repository with a fake gh answering the real GhCli read: `feat/gone` (closed #6) and `review-7` (closed #7, by number) read REMOVABLE with the branch-kept note from one GraphQL call, and `--prune` removed both directories while both branches stayed at their commits; a modified and an untracked file read `uncommitted changes` and `--prune` touched nothing; a reopened #8 for `review-8` and a closed #11 into `feat/parent` read `1 commit(s) not landed`, closed #9 beside open #10 `open PR #10`; a branch at merged #13's head beside closed #12 read REMOVABLE with no note; holds in the tests
- S-002-25: by the tests only, in a scratch repository with origin beside it: an `agent-a1` worktree 5 hours old whose pull request merged at its commit, its parent EXITED, read REMOVABLE and `--prune` removed it with its branch; closed unmerged, REMOVABLE with the branch-kept note; a RUNNING or UNKNOWN parent, no finished pull request, an untracked file, or a session inside kept `created 5h ago`; `ClaudeSessions.parent` over a fixture home read EXITED and RUNNING from a transcript and session files, and UNKNOWN for a path that isn't an agent's worktree, no transcript, two parents, a parent folder that isn't a session id, a broken or odd session file, and no sessions folder, raising nothing; the transcript layout was checked against this host's Claude Code (version 2.1.330), whose subagent transcripts sit under their parent's id; holds in the tests
- S-002-26: by the tests only: an outer agent worktree holding a clean detached `tmp/wt-main` at `origin/main` read REMOVABLE `with worktree <path>`, the dry run printed both WOULD_REMOVE (the inner one `inside worktree <path>`) touching nothing, and `--prune` removed the inner one, then the outer one and its branch; a `tmp/main-3543` at an older landed commit and a `tmp/wt-pr` at the merged pull request's head went too; an untracked file in the inner one, a commit only there, a lock, or an inner one on a branch kept the outer one as `holds worktree <path>` and the prune touched nothing; holds in the tests
- S-002-22: by the tests only, with the capability injected as missing (no git older than 2.40 on the host): a cherry-picked copy and a rebased copy of a merged pull request's commit read `1 commit(s) not landed` with no `refs/pull/<N>/head` fetched, while a branch merged with a merge commit and one whose tip was a merged head read REMOVABLE; the real `git patch-id --verbatim` probe returned true on git 2.50.1; holds in the tests
