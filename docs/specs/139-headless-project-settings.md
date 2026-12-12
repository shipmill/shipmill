# S-139: A headless gate session loads the repo's settings, and carries only the user's hooks, deny rules, model, env and plugin entry

status: built
serves: G-1

## Problem

A headless gate session (`[agents] mode = "headless"`, spec 005) starts with every settings
source of the host, the user's own included. So every main thread and every subagent loads what
the person set up for their own sessions: their personal skills' listing, their global
`CLAUDE.md` and the files it imports, and their auto-memory. None of it is about the repo the gate
works on. Some of it even contradicts the gate's paragraphs; a person's rules about starting
sessions or worktrees are an example (shipmill/shipmill#2690).

On shipmill/shipmill's gate over 2026-12-05..12 (282 sessions and about 530 subagents, 542M
weighted tokens), each thread's fixed context was 22% of the week. A probe with
`--setting-sources project,local` cut the first call's context by about 6k tokens a thread.
Since every later call reads it again, that is about 4.9% of the week, and the same cut applies in
every connected repo's gate.

The user scope also holds what protects the host: hooks that refuse commands and `deny` rules
that guard secrets or paths. Dropping the scope must not drop those without naming them.

## Behaviour

`ClaudeCli`'s headless launch in `src/shipmill/gate.py` adds `--setting-sources project,local`,
so a session reads the project's `.claude/settings.json` and the checkout's
`.claude/settings.local.json`, and not the user's `~/.claude/settings.json`. Without the user
source, Claude Code also skips `~/.claude/skills`, `~/.claude/agents`, and `~/.claude/commands`.
The user's `CLAUDE.md` and auto-memory need two more keys in the gate's `--settings`
(shipmill/shipmill#2702): a gate's workspace is under the home, so the walk up the parent folders
would load the home's `CLAUDE.md` files as the project's; `claudeMdExcludes` names them (the
home's `.claude/**` and `CLAUDE*.md`), and `autoMemoryEnabled` is `false`. A gate session's working directory holds the repo's own
`CLAUDE.md`, and the session still loads it.

The gate reads the user's settings file (`~/.claude/settings.json` in the gate process's
home) at each launch. It carries these keys into the session, as they are: `env` into the
session's process environment, and the others into the `--settings` JSON it already passes
(D-176):

| User key | Carried | Why |
|---|---|---|
| `hooks` | every event and entry, unchanged | a hook refuses or checks commands; it protects the host and the person's rules |
| `permissions.deny` | every rule, unchanged, before the sandbox's and the key file's deny rules (specs 087, 100) | it guards secrets and paths |
| `model` | when set | the session runs on the model the person chose, as it does today |
| `env` | every key, into the session's process environment over the gate's own, never into an argument; the gate's own env keys (a token, `SHIPMILL_GATE`, the maintainer, a sandbox's) win | the session's tools run as today (for example its shell); a value may be a secret, and `ps` shows every process's arguments to the whole host, while a process's environment is readable only by its own user, as spec 035 already relies on for the token |
| `enabledPlugins` | only the entry of `shipmill@shipmill`, when present | the session loads the plugin install that applies to it, as D-50 says, with no other change to `enabledPlugins` |

Every other user key is dropped:

- `permissions.allow`, `permissions.ask`, `permissions.defaultMode`, and
  `permissions.additionalDirectories`, because the gate's `--allowedTools` (HEADLESS_TOOLS and the
  `--claude-arg` rules) is the allowlist, and an ask is a denial with `--permission-prompts none`
- the other `enabledPlugins` entries and `extraKnownMarketplaces`, because the session needs
  shipmill alone, and an installed plugin resolves without the marketplace entry
- interface keys such as `theme`, `statusLine`, `outputStyle`, and `autoMode`, which a headless
  session doesn't use

The `env` goes into the process environment and not a `0600` settings file passed by path,
because the gate already starts the session with a process environment it builds (spec 035
puts the token there), so the change is one merge in that environment: no file to write
before the launch, to remove after it, or to leave behind holding a secret when the gate is
killed between the two. A key in the `--settings` JSON's `env` still overrides the same key in
the process environment, so the gate's own keys there keep winning.

A user settings file that doesn't exist carries nothing. A file that can't be read, isn't a JSON object, or
whose carried key has the wrong type (`hooks` not an object, `permissions.deny` not a list of
strings, `model` not a string, `env` not an object of strings, `enabledPlugins` not an object),
stops the launch with exit 2 naming the file and the key, and the session doesn't start.

shipmill verify's simulated session (spec 064, `src/shipmill/verify.py`) reads the user settings'
deny rules and no longer reads its allow rules, so the check runs what a session may run.

An interactive gate session (`claude --bg`) is a person's session and is unchanged. So is a
person's own `claude`.

## Acceptance criteria

- S-139-1: a headless launch's command carries `--setting-sources project,local` once, and one
  `--settings`
- S-139-2: the launch's `--settings` JSON carries the user settings' `hooks` unchanged, its
  `permissions.deny` unchanged and before any sandbox or key-file deny rule, and its `model` when
  set; the user's `env` goes into the session's process environment over the gate's own, under
  the gate's own env keys (a token, `SHIPMILL_GATE`, the maintainer, a sandbox's), which win, and
  no user `env` value appears in any argument of the launch's command (D-176)
- S-139-3: of the user's `enabledPlugins` the launch carries only `shipmill@shipmill`'s entry,
  and none of `permissions.allow`, `permissions.ask`, `permissions.defaultMode`,
  `permissions.additionalDirectories`, `extraKnownMarketplaces`, or any other user key
- S-139-4: with no user settings file the launch carries only the gate's own keys; with a file
  that can't be read or isn't a JSON object, or a carried key of the wrong type, the launch exits 2 naming the file
  and the key and starts no session
- S-139-5: shipmill verify's simulated headless session counts the user settings' deny rules and
  not its allow rules
- S-139-6: an interactive (`claude --bg`) launch's command is unchanged
- S-139-7: `docs/install.md` and shipmill-setup's SKILL.md say what a headless session loads from
  the user's settings and what it doesn't

## Out of scope

- The repo's own `CLAUDE.md` and the skills' text, which sessions still load; the skill text cut
  is shipmill/shipmill#2688
- The model choice per item, and choosing the model in config: the user's `model` is carried as it
  is
- MCP servers in `~/.claude.json`, which are not a settings source

## Decisions relied on

- D-50: the session loads the plugin install that applies to it, with no other change to
  `enabledPlugins`
- D-82: the delivery hook's rules for a headless session, which come from the plugin and are
  unchanged
- D-162: HEADLESS_DENIED stays the `--disallowedTools` argument
- D-176: this spec's rule; the user's `env` reaches the session through its process environment, never an argument (superseding D-175, decided in shipmill/shipmill#2694)

## Issues

- shipmill/shipmill#2690: S-139-1, S-139-2, S-139-3, S-139-4, S-139-5, S-139-6, S-139-7

## Verification

Checked on the pull request closing shipmill/shipmill#2690 (#2694) over main with D-176. The
tests naming each criterion pass (`tests/test_headless_user_settings.py`, with
`tests/test_gate_headless.py` and `tests/test_sandbox_launch.py` updated to the new command). A
probe on the host ran `claude -p --setting-sources project,local --settings
'{"enabledPlugins":{"shipmill@shipmill":true}}'`: its init message listed the `shipmill` plugin
from the user's install and its six skills, so the plugin and its hooks load with that entry alone.

- S-139-1: read `ClaudeCli.start`, which adds `SETTING_SOURCES` once and builds one `--settings`; `test_s139_1_*`, passing; holds
- S-139-2: read `UserCarried.read` and `into` and the process environment `start` builds; `test_s139_2_*`, including a user `env` holding a token that reaches the process environment and no argument, passing; holds
- S-139-3: `test_s139_3_*`, the carried keys exactly `env`, `hooks`, `model`, `permissions` (deny alone) and the `shipmill@shipmill` entry, passing; holds
- S-139-4: `test_s139_4_*`, with no file, an unreadable file, a file that isn't JSON or an object, and each carried key of the wrong type, passing; holds
- S-139-5: read `verify.Headless.allowlist`; `test_s139_5_*`, passing; holds
- S-139-6: `test_s139_6_*`, the `claude --bg` command unchanged, passing; holds
- S-139-7: read `docs/install.md` and shipmill-setup's SKILL.md; `test_s139_7_*`, passing; holds
