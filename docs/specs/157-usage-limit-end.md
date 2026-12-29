# S-157: A session the usage limit stops gives back its claims, reports its agents' unpushed work, and no fan-out starts near the limit

status: approved
serves: G-1, G-23

## Problem

A gate session that runs into Claude's usage limit loses work and holds items it no longer
works on (shipmill/shipmill#2874, under shipmill/shipmill#2480):

1. On 2026-12-13 a triage session claimed #2771 for 240 minutes, split it, and started nine
   implementers in parallel. The 5-hour usage limit ended the session and all its agents 50
   minutes later. One agent's commits for #2771 stayed in its worktree, never pushed; #2771 got
   no comment after its verdict; and the claim held for three more hours
2. On 2026-12-12 another session dispatched five reviewers three minutes before the limit; all
   five reviews (#2715, #2668, #2456, #2394, #2669) were lost and redone later
3. Seven gate sessions ended on the limit in the week to 2026-12-14, on plugin 0.304 and later

The claim held because of the tick's order in `src/shipmill/gate.py`: spec 102 (S-102-9) has the
tick that records a session's end release its claims, but spec 089's credential pause, which a
limit end writes on that same tick, returns PAUSED before the release runs, so the claims stay
until their `until` lapses. The release also covers only gate.json's `claims.numbers`, the
launch's own items, while a session takes more claims under the same holder (`shipmill claim`
before each dispatch, with `SHIPMILL_CLAIM_HOLDER`). Nothing reads an ended session's agent
worktrees: the gate's prune (D-56) keeps a worktree that didn't land and says nothing of it. And
a session has no way to see how much of the usage window is left before it fans out.

#2007 asked for parts of this and was stopped with its goal (G-12, #2297); these runs show it
still happens.

## Behaviour

Adds: `shipmill usage`, `shipmill usage --json`, `[agents] fanout_usage`, the `unpushed` key of `sessions.jsonl`

This amends spec 102 (when a gate session's claims are released) and spec 089 (what a limit end
does besides pausing the credential), in `src/shipmill/gate.py`, `src/shipmill/claims.py`,
`src/shipmill/domain/gate/usage_windows.py`, `src/shipmill/host/worktrees.py`, `src/shipmill/agents.py`, and the
skills `skills/github-issue-triage/SKILL.md` and `skills/github-pr-triage/SKILL.md`.

### Claims come back on the tick that records the end

The tick that records a gate session's end (the newest launch's, or a live launch's above
`max_sessions` 1) releases its claims before spec 089's credential pause, the one a `limit` or
`auth` end writes or one already on disk, decides the tick, so a tick that reads PAUSED on the
credential releases them too. A pause of the gate's GitHub bucket or of the host (spec 114,
D-124, D-167) still reads nothing from GitHub and releases nothing; the first tick it lets read
does. It releases every claim whose holder is that session's holder, `gate <session id>`, the
ones the session took itself included, read from the claim refs; a claim another holder took over
is left alone. A release is spec 102's: a move whose `until` is the time of the write, the ref
kept until a sweep deletes it (D-172). A dry run releases none, as today.

### A limit end reports what it leaves undone

When a session ended on a usage limit (End `limit`, spec 089), the same tick:

- finds its agents' worktrees: each worktree of the gate's checkout created between the session's
  launch and its end, whose branch has commits not on `origin` (no upstream, or ahead of it), as
  `src/shipmill/host/worktrees.py` reads worktrees and their creation times
- writes them under the `unpushed` key of the session's line in `sessions.jsonl`, one object per
  worktree with `path`, `branch`, `head` (the full SHA), and `ahead` (the commits not on
  `origin`); an empty list when there are none. `shipmill history` prints them on the session's
  end line as `unpushed: <branch> @ <sha7> (<n> commits)`
- posts on each item the session held a claim on the item's status comment (spec 090, through
  the `shipmill progress` operation of spec 147), as the App, saying the session ended on the
  usage limit at `<time>` UTC before its work was done, that its claim was released, and naming
  each unpushed worktree whose branch name holds `#<n>` or `-<n>-` for that item's number, with
  its branch, short SHA, and path, so the next session on the item can continue from it. A
  worktree that names no claimed item is in `sessions.jsonl` alone

It pushes nothing: the commits stay in the local worktree and its branch. The prune keeps a
worktree whose commits didn't land and that has no finished pull request (D-56); one whose pull
request merged or closed loses its directory and keeps its branch (D-246), so the comment names
the branch first and the path second. A repository with no writer of claims and no App (D-54)
writes `sessions.jsonl` and posts nothing.

### No fan-out near the limit

`shipmill usage` runs the `/usage` probe the gate already runs for a paused credential
(`claude -p "/usage"`, spec 089, S-089-7) in the environment a session gets, and prints one line
per usage window it names, `<window>: <n>% used`, then `fanout: yes` or `fanout: no`. `--json`
prints `{"windows": [{"name": ..., "used": <n>}], "threshold": <n>, "fanout": <bool>}`. `fanout`
is false when any window's use is at or above `[agents] fanout_usage`, a whole percent from 1 to
100; a config with any other value is refused by the config read (`src/shipmill/agents.py`, where
the `[agents]` keys are parsed). The key has no default (D-63): a config that doesn't set it has
no threshold, `"threshold": null` and `fanout` true whatever the windows read, so an upgrade
changes no repo's dispatch; shipmill/shipmill's own `.github/shipmill.toml` sets it to 80 in the
build. With an API key (no plan window) or output the probe can't read, `windows` is empty,
`fanout` is true, and the text line adds `(no window read)`. It exits 0 in each of these; it exits
2 only when `claude` can't be found.

github-issue-triage (step 4, dispatching implementers) and github-pr-triage (dispatching
reviewers) run `shipmill usage --json` through the pinned CLI before each dispatch of more than
one agent. With `fanout` false they dispatch one agent at a time, each after the previous one
reported, and say so in the pass's report.

## Acceptance criteria

- S-157-1: A tick that records a gate session's end with End `limit`, while the credential's pause it writes holds, releases that session's claims and reads PAUSED; after the tick each of its numbers' claim refs holds a claim whose `until` is the time of the write, so `shipmill claim` by another holder takes it; a tick held by the bucket's or the host's pause releases none
- S-157-2: The tick that records a gate session's end releases each claim whose holder is `gate <session id>` of that session, including numbers not in gate.json's `claims.numbers`, and leaves a claim on one of those numbers held by another holder
- S-157-3: A dry-run tick that records a limit end releases no claim, writes no `unpushed` key, and posts nothing
- S-157-4: After a limit end, the session's `sessions.jsonl` line carries `unpushed`, listing each worktree of the checkout created between its launch and its end whose branch has commits not on `origin`, with `path`, `branch`, `head`, and `ahead`, and no worktree created before the launch or with every commit on `origin`; the list is empty when there are none
- S-157-5: `shipmill history` prints a limit-ended session's unpushed worktrees on its end line as `unpushed: <branch> @ <sha7> (<n> commits)`
- S-157-6: After a limit end, each item the session held a claim on gets its status comment through the progress operation, as the App, naming the usage limit, the end time in UTC, the released claim, and each unpushed worktree whose branch names that item's number, by its branch and its path; a worktree naming none of the claimed items appears in no comment
- S-157-7: A session that ended for any cause other than `limit` writes no `unpushed` key and posts no status comment under this spec
- S-157-8: `shipmill usage --json` given `/usage` output with a window at or above `[agents] fanout_usage` prints that window's `used` and `"fanout": false`; with every window below it, `"fanout": true`; with no `fanout_usage` set, `"threshold": null` and `"fanout": true` whatever the windows read
- S-157-9: `shipmill usage` with output naming no window (an API key, or unreadable text) prints `fanout: yes (no window read)`, its `--json` an empty `windows` and `"fanout": true`, and exits 0; with no `claude` found it exits 2
- S-157-10: `[agents] fanout_usage` has no default, and a value that is not a whole number from 1 to 100 is refused by the config read with a message naming the key; shipmill/shipmill's `.github/shipmill.toml` sets it to 80
- S-157-11: github-issue-triage's dispatch step and github-pr-triage's reviewer dispatch say to run `shipmill usage --json` before dispatching more than one agent, and to dispatch one at a time when `fanout` is false

## Out of scope

- Pushing an ended session's unpushed commits to a branch on GitHub: they stay local and are named on the item; a push would put unreviewed commits on the remote, and is a later change if a local note proves not enough
- A hook that refuses an Agent call when `fanout` is false: the skills' step is prose; a hook can follow if sessions still fan out near the limit
- A gate-side probe of `/usage` before each launch, or a `Usage:` prompt line: the session reads it when it is about to fan out, which is when it matters
- Continuing from the named worktree automatically: the next session reads the status comment like any other comment on the item

## Decisions relied on

- D-5
- D-14
- D-54
- D-56
- D-61
- D-249 (supersedes D-63)
- D-124
- D-246 (supersedes D-127)
- D-167
- D-172

## Issues

- shipmill/shipmill#2880: S-157-1, S-157-2
- shipmill/shipmill#2882: S-157-3, S-157-4, S-157-5, S-157-6, S-157-7
- shipmill/shipmill#2881: S-157-8, S-157-9, S-157-10, S-157-11

## Verification

Filled in when the spec reaches `built`: one line per criterion id, saying how it was
checked against the default branch (beyond its tests) and the result.
