# Structure reads in gate sessions

The domain module of #2646 is meant to save gate sessions the work of rediscovering shipmill's
structure: where a concept is declared, who reads it, which states, holders, labels or steps
exist. #2532 counted 43 M chars of `Read` and 12 M chars of `Grep` output in a week of gate
sessions without splitting that work from reading the code a session then changes. This document
measures the split for one week of shipmill/shipmill's own gate sessions (#2723), so the domain
module (#2648) can be sized against a number.

It changes no code. The measuring script was a one-off and is not part of the package; the
Method below is enough to repeat it.

## The week measured

- Window: 2026-12-06 06:00 UTC to 2026-12-13 06:00 UTC, by each tool call's timestamp
- Source: the Claude Code session logs (JSONL) of shipmill/shipmill's gate checkouts on the
  maintainer's host, and the subagent transcripts beside them. No other repository's session was
  read or counted
- 792 sessions had at least one `Read` or `Grep` call in the window: 7,550 calls returning
  35.6 M chars

| Kind | Sessions | Gate sessions | Subagents |
|---|---:|---:|---:|
| triage | 152 | 83 | 69 |
| implement | 145 | 0 | 145 |
| review | 486 | 162 | 324 |
| other (8 product intake, 1 ship watch) | 9 | 8 | 1 |
| **total** | **792** | **253** | **539** |

## The split

Structure and change, in calls and in chars of tool output, per session kind. "All reads" counts
every `Read` and `Grep`; "repo files" keeps only reads of shipmill's own tracked files (in the
gate's checkout or any of its worktrees), leaving out the reads listed under "Outside the repo".

### All reads

| Kind | Structure calls | Change calls | Structure share (calls) | Structure chars | Change chars | Structure share (chars) |
|---|---:|---:|---:|---:|---:|---:|
| triage | 1,049 | 277 | 79% | 5.01 M | 1.53 M | 77% |
| implement | 1,019 | 1,596 | 39% | 3.83 M | 10.05 M | 28% |
| review | 2,999 | 575 | 84% | 12.83 M | 2.27 M | 85% |
| other | 34 | 1 | 97% | 0.11 M | 0.00 M | 100% |
| **total** | **5,101** | **2,449** | **68%** | **21.78 M** | **13.85 M** | **61%** |

By tool: `Read` 1,851 structure and 1,310 change calls (15.25 M and 10.68 M chars); `Grep` 3,250
structure and 1,139 change calls (6.53 M and 3.18 M chars).

### Repo files only

| Kind | Structure calls | Change calls | Structure share (calls) | Structure chars | Change chars | Structure share (chars) | Structure chars per session |
|---|---:|---:|---:|---:|---:|---:|---:|
| triage | 719 | 275 | 72% | 2.52 M | 1.52 M | 62% | 16.6 K |
| implement | 948 | 1,591 | 37% | 3.64 M | 10.04 M | 27% | 25.1 K |
| review | 2,235 | 572 | 80% | 6.65 M | 2.27 M | 75% | 13.7 K |
| other | 8 | 1 | 89% | 0.01 M | 0.00 M | 97% | 1.2 K |
| **total** | **3,910** | **2,439** | **62%** | **12.82 M** | **13.83 M** | **48%** | **16.2 K** |

Where the repo's structure chars went: `src/` 5.82 M, the skills' scripts 2.05 M, `tests/`
1.47 M, `docs/specs/` 1.26 M, `Grep` over the whole checkout 0.65 M, the skills' prose 0.59 M,
`docs/decisions.md` 0.39 M, the rest 0.58 M. The files read most for structure, by chars:
`src/shipmill/gate.py` (0.93 M), `src/shipmill/walk.py` (0.62 M), `src/shipmill/cli.py`
(0.34 M), `skills/github-ship-watch/scripts/watch_state.py` (0.32 M),
`skills/github-issue-triage/scripts/triage_state.py` (0.24 M),
`skills/github-pr-triage/scripts/pr_gate.py` (0.19 M).

### Outside the repo

The rule classes these as structure, since no session edits them; they are not the structure a
domain module would describe, so they are counted apart:

- Skill files read from the plugin cache (the skills' `SKILL.md` and `references/`): 613 calls,
  4.87 M chars, of which review 2.89 M and triage 1.90 M
- Claude Code's own files, mostly a large tool output saved to disk and read back: 3.86 M chars
- Paths outside any checkout: 0.20 M chars
- The session's scratch files under `tmp/` (a PR body, a brief): 35 calls, 0.06 M chars, 10 of
  them change

## Method

1. **Sessions.** Every top-level transcript and every subagent transcript is one session; a
   subagent's reads and edits are its own, not its parent's
2. **Kind.** The first skill the session loads with the Skill tool: github-issue-triage is
   triage, github-issue-resolve is implement, github-pr-triage is review, anything else is
   other. A session that loads no skill takes the skill its turns are attributed to in the log.
   The brief's text was not used, since every gate brief names several skills
3. **Calls.** Each `Read` and `Grep` tool call with a timestamp in the window, and the length
   in chars of the tool result the session received. A path is made repo-relative by cutting
   it after the gate's checkout or the worktree (`tmp/wt-*`, `.claude/worktrees/*`) it lies in
4. **Edits and test runs.** Every `Edit`, `Write`, `MultiEdit` and `NotebookEdit` call's path,
   and every `Bash` command that runs `pytest`, with the `tests/...` paths it names, in the same
   session, wherever in the session they fall
5. **The rule.** A call is **change** when:
   - a `Read` of a file the session edits later in the same session
   - a `Grep` one of whose hit files (the paths in its result, or the searched file itself when
     the result shows only line numbers) the session edits later
   - a `Read` of a test file that a later `pytest` command in the session runs: the command
     names the file or a directory holding it, or names no test path (the whole suite)

   Every other call is **structure**

## Limits

The rule is cheap and checkable, not exact. What it gets wrong:

- **Review is an upper bound.** A reviewer reads the pull request's own code to judge it and
  rarely edits it; those reads count as structure. So do a triage session's reads that inform a
  verdict, a comment, or an implementer's brief rather than an edit of its own
- **Change is generous for wide greps.** One later-edited hit makes the whole `Grep` result
  change, however many other files it listed
- **Edits outside the edit tools are missed.** A file changed by a `Bash` command (`sed -i`,
  `git apply`, a script) leaves its earlier reads in structure
- **Reading to change is not always reading the changed file.** An implementer reading the
  caller of the function it edits, to learn how it is used, counts as structure; that is the
  structure the domain module targets only when the caller is where a concept is declared
- **Not every read tool is counted.** `Glob`, and shell `grep`, `rg`, `cat` or `sed -n` run
  through `Bash`, are left out, as in #2532
- **Re-reads count each time**, as the session paid for each
- **228 `Grep` calls named no file** (count mode, or no match): structure, 0.01 M chars in all
- **The week is one week.** #2532's week was larger (55 M chars of `Read` and `Grep` against
  35.6 M here); the shares, not the totals, are the result to carry over

## Sample

The paths below are that week's. The flat modules are gone since spec 176: `gate.py` is
`src/shipmill/commands/gate.py` with `src/shipmill/reconcile/`, `walk.py` is `reconcile/walk.py`,
`cli.py` is `commands/entry.py` with a module for each command, and `product.py` is
`policy/direction.py`.

Twenty calls drawn at random (seeded) from the repo and skill-file reads, twelve structure and
eight change, so the rule can be checked by hand against the same kind of call. A `Grep` row
names its pattern and the path it searched.

1. review, `Grep` `Repairs` in `skills/github-pr-triage/scripts/pr_gate.py`: structure
2. implement, `Grep` `_labels_command|^def |^class |^[A-Z_]+ =` in `tests/test_state_labels.py`:
   structure
3. review, `Read` `src/shipmill/gate.py`: structure
4. triage, `Grep` `Decided: |source` in `skills/github-issue-triage/scripts/decisions.py`:
   structure
5. review, `Grep`
   `def test_s085_14_a_rebase_and_an_added_test_commit_keep_the_answer|def test_s122_3_a_protected_ask_and_a_files_line`
   in `tests`: structure
6. triage, `Grep` `"git"|def release_workflows|def head_checks|def dispatched_release` in
   `skills/github-pr-triage/scripts/pr_gate.py`: structure
7. implement, `Read` `src/shipmill/product.py`: structure
8. implement, `Read` `src/shipmill/notify.py`: structure
9. review, `Read` `src/shipmill/hooks.py`: structure
10. triage, `Grep` `def subject_key|SUBJECT_KEY =` in `src/shipmill/walk.py`: structure
11. implement, `Grep` `def test_s041_2[12]` in `tests`: structure
12. implement, `Grep` `D-34|merged by the maintainer|maintainer merges|MAINTAINER_MERGE|by hand`
    in `src/shipmill`: structure
13. review, `Grep` `^(<<<<<<<|=======|>>>>>>>)` in `docs/decisions.md`: change (hit edited)
14. implement, `Grep` `^from shipmill.walk import|^    Questions,|^    LISTED_TIERS,` in
    `src/shipmill/gate.py`: change (hit edited)
15. implement, `Grep` `MESSAGES =|environments unknown key` in `tests/test_config.py`: change
    (hit edited)
16. implement, `Read` `tests/test_pr_gate.py`: change (test run)
17. implement, `Grep` `maintainer|assigned to you|people` in `src/shipmill/item_status.py`:
    change (hit edited)
18. implement, `Read` `tests/test_gate_claims.py`: change (test run)
19. implement, `Grep` `def walked_decision|went to session|which wrote nothing` in
    `src/shipmill`: change (hit edited)
20. review, `Read` `tests/test_gate_max_sessions.py`: change (edited)

Rows 1, 4, 6 and 10 are the reads the domain module targets: finding where a concept or a
step is declared. Rows 3, 7, 8 and 9 are whole-module reads the rule calls structure, whose
purpose the log doesn't show.

## What the number says

Reading shipmill's own files to find structure came to at most 12.8 M chars in the week, about
16 K chars per session and 36% of all `Read` and `Grep` output. Implementers spend under a third
of their read chars on it (3.6 M, 25 K per session), and review's 6.6 M is an upper bound inflated by reading the code under review. The
files read most for structure are the large behaviour modules (`gate.py`, `walk.py`, `cli.py`,
the state scripts), not declaration sites, so a types module answers only the part of those
reads that looks for a declaration. That supports building the module for the concepts that
disagree today (Part 5, steps 1 to 6 of `docs/domain-inventory.md`), which carry their own
correctness case, but not growing it past them for the read savings alone: measure again with
this rule once those steps land, and grow it only if implement sessions' structure share falls.
