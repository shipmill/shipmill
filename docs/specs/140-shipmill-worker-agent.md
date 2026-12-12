# S-140: shipmill's subagents run as a lean `shipmill:worker` agent, not `general-purpose`

status: built
serves: G-1

## Problem

A session following github-issue-triage or github-pr-triage dispatches its subagents with
`subagent_type: general-purpose`. That covers the implementer (implementer-brief.md), the
reviewer and the second look (reviewer-brief.md), and the spec reader (spec-reader-brief.md).
The `general-purpose` type brings Claude Code's whole general system prompt and every tool
definition the host has, including `Agent`, `ListAgents`, `ToolSearch`, and any tool the host
adds. A shipmill subagent uses almost none of them. Over 2026-12-05..12, about 530 subagents of
shipmill/shipmill's gate made 64,886 `Bash`, 24,212 `Edit`, 18,037 `Read`, 14,340 `Grep`, 3,961
`Write`, 614 `Glob`, and 238 `Skill` calls. They called `Agent` 50 times and `ToolSearch` 42
times (to load tools the headless allowlist then refuses), and never called `ListAgents` or
`ReportFindings` (shipmill/shipmill#2692).

Subagents were 67% of that gate's week (542M weighted tokens: input 1, cache write 1.25, cache
read 0.1, output 5). A subagent's fixed context is read again on each of its calls, about 45 per
thread. A probe on the same host dispatched one trivial subagent each way and measured the first
call's context: 37.5k tokens as `general-purpose`, and 17.9k as a custom agent type with a short
prompt and the tools below.

## Behaviour

The plugin ships one agent type, `agents/worker.md` at the plugin's root, which Claude Code
names `shipmill:worker`:

- `tools`: `Bash, Read, Edit, Write, Grep, Glob, Skill`
- no `model` key, so it runs on the dispatching session's model, as `general-purpose` does today
- a prompt of a few lines: the brief is the agent's whole task; work only in the worktree it was
  given; end with the report the brief asks for. Every rule stays in the brief and the skills it
  loads, as today

The four briefs dispatch `subagent_type: shipmill:worker` in place of `general-purpose`:
`skills/github-issue-triage/references/implementer-brief.md`,
`skills/github-pr-triage/references/reviewer-brief.md` (the reviewer and the second look), and
`skills/github-issue-triage/references/spec-reader-brief.md`. `isolation: "worktree"`, the brief's
text, and everything else about dispatch stay as they are.

What an agent may run is unchanged. The headless allowlist (`HEADLESS_TOOLS`) and the delivery
hook still apply to it, and its tool list holds only tools that allowlist passes. `Agent` is out
of the list, so a worker can't dispatch further agents; no brief asks it to.

## Acceptance criteria

- S-140-1: `agents/worker.md` exists at the plugin's root, with a `name` of `worker`, a `tools`
  list of exactly `Bash, Read, Edit, Write, Grep, Glob, Skill`, and no `model` key
- S-140-2: implementer-brief.md, reviewer-brief.md and spec-reader-brief.md name
  `subagent_type: shipmill:worker`, and no skill or reference names `subagent_type:
  general-purpose`
- S-140-3: every tool in the worker's `tools` list is one `HEADLESS_TOOLS` allows

## Out of scope

- The model a subagent runs on
- How many subagents a session dispatches, and the review rules (spec 118 and D-150 stand)
- The main session's own context, which spec 139 covers

## Decisions relied on

- D-162: the headless allowlist and deny list stay as they are

## Issues

- shipmill/shipmill#2692: S-140-1, S-140-2, S-140-3

## Verification

Checked on main at c19df0c6 plus the pull request closing shipmill/shipmill#2692, its only build
issue. The tests naming each criterion pass there (`tests/test_worker_agent.py`, with
`tests/test_specs_reader_brief.py` and `tests/test_review_record.py` following the quoted
dispatch line). Nothing ran against GitHub.

- S-140-1: read `agents/worker.md` at the repo's root, the plugin's root the marketplace entry
  installs: `name: worker`, `tools: Bash, Read, Edit, Write, Grep, Glob, Skill`, no `model` key,
  a four-line prompt; `test_s140_1_the_worker_agent_is_lean`, passing; holds
- S-140-2: `git grep general-purpose -- skills` finds nothing; implementer-brief.md,
  reviewer-brief.md (the reviewer and Verify a refusal), spec-reader-brief.md and
  github-issue-triage step 4 name `subagent_type: shipmill:worker` beside `isolation:
  "worktree"`; `test_s140_2_the_briefs_dispatch_the_worker`, passing; holds
- S-140-3: read `HEADLESS_TOOLS` in `src/shipmill/gate.py`, which lists `Read Edit Write Glob
  Grep Skill` and `Bash(gh *) Bash(git *) Bash(uv *) Bash(uvx *)`, so each worker tool is one it
  allows; `test_s140_3_every_worker_tool_is_one_the_headless_allowlist_passes`, importing it,
  passing; holds
