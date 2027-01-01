# S-100: A gate's headless sessions can be billed to a Console API key from a file

status: built
serves: G-1

## Problem

A gate's sessions can only run on the maintainer's Claude subscription (#1478). They use the
long-lived token `claude setup-token` prints (spec 035), so every headless session draws on
the same weekly plan limit the maintainer needs for interactive work, and when that limit
runs out both the gates and the maintainer stop. Max and Ultra plans include a monthly API
credit on the Claude Console that covers the Claude API and `claude -p` run with a Console
API key, but not interactive Claude Code, and it doesn't roll over.

A gate can't use that credit today. Spec 035 puts an API key for gate sessions out of scope,
a token file drops `ANTHROPIC_API_KEY` from a session's environment on purpose (S-035-18), and
the token file refuses an API key. The only workaround is to remove the host-wide token file
and put the key in the launchd job's environment: a secret in the plist, every gate on the
host switched at once, and `shipmill doctor` warning on `claude auth`.

The maintainers affected run gates headless (U-1), often for several repositories (U-2). The
evidence is the maintainer's own ask on 2026-11-22, with the plan's weekly limit running out
and the month's API credit unused. Success is a per-gate choice to bill sessions to a Console
API key that never shows in argv, a plist, a log, or the repo, that `doctor` and `status`
name, and that never falls back to the subscription (D-14).

## Behaviour

This spec amends spec 035 (`docs/specs/035-gate-claude-token.md`), spec 087
(`docs/specs/087-headless-sandbox.md`), and spec 089 (`docs/specs/089-gate-wait-by-cause.md`)
for one new credential kind, an API key file. A gate
without `--anthropic-api-key` behaves exactly as those specs say.

### Choosing the key, per gate

- **A flag, no default.** `shipmill gate --anthropic-api-key <path>` makes that gate's
  sessions authenticate with the Console API key in the file. There is no default path: a
  host-wide file would switch every gate on the host at once, the problem this spec solves.
  A gate without the flag reads the Claude token or the login as spec 035 says
- **launchd.** `shipmill launchd install --anthropic-api-key <path>` writes the flag and the
  path made absolute, a symlink in it kept (#2560), never the key, into the job's program
  arguments, as `--claude-token` does
  (`src/shipmill/launchd.py`), checks the file as the gate would before it writes the plist,
  and `cli_fix` keeps the flag when it rewrites a job. The plist never holds the key or an
  `ANTHROPIC_API_KEY` key
- **One credential per gate.** `--anthropic-api-key` and `--claude-token` together are a
  usage error, exit 2, for `shipmill gate` and `shipmill launchd install` alike. With
  `--anthropic-api-key`, the default token file `~/.config/shipmill/claude-token` is never
  opened: the gate chose the key
- **Headless only.** The credit covers `claude -p`, not interactive Claude Code, and an
  interactive `claude --bg` with an `ANTHROPIC_API_KEY` stops to ask whether to use it. A
  gate whose `[agents] mode` is `interactive` with `--anthropic-api-key` starts no session and
  reports `CLAUDE_AUTH`, exit 2, with the reason "an API key file bills headless sessions
  only" and the fix "set `[agents] mode = \"headless\"`, or drop `--anthropic-api-key`"
- The path is a host's secret, so it has no key in `.github/shipmill.toml` (D-4)

### Reading the file, failing fast

`src/shipmill/host/claude.py` gains the key's reader beside the token's, with the same order
and the same rules as spec 035's table: the file's kind, owner, and mode (`600` or `400`) are
checked before a byte is read, then one non-empty line, ASCII only, no whitespace inside it,
one trailing newline stripped. The key must start with `sk-ant-api`; a file starting with
`sk-ant-oat` is refused with the fix that it is a subscription token, which goes to
`--claude-token`. A path that doesn't exist, is a folder, or is owned by another user is
refused. Each refusal makes the tick start no session and stop none, report `CLAUDE_AUTH`
naming the path and the rule, never a byte of the file, and exit 2 (Q-1). None falls back to
the token file or the login.

### Handing it to the session

- **Process environment only.** `headless_env` in `src/shipmill/gate.py` puts the key in the
  `claude -p` process's environment as `ANTHROPIC_API_KEY`, with
  `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1` so the session's Bash tool, hooks, and MCP servers
  don't get it. Never in the command line, the `--settings` JSON, a `--claude-arg`, or the
  prompt
- **Nothing outranks it, nothing falls back.** The same env drops `ANTHROPIC_AUTH_TOKEN` and
  the cloud-provider switches `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, and
  `CLAUDE_CODE_USE_FOUNDRY`, which Claude Code ranks above `ANTHROPIC_API_KEY`, and
  `CLAUDE_CODE_OAUTH_TOKEN`, so no subscription credential is in reach of the session
- **The preflight and the usage probe** (`src/shipmill/host/claude.py`) run in that same env. The preflight's `claude auth status
  --json` must report logged in and, when it names an auth method, the API key's; otherwise
  `CLAUDE_AUTH` with the fix "the key in `<path>` was not accepted; create a Console API key
  and save it to `<path>`"
- **The key file is out of every session's reach.** The key file's path, wherever it lives,
  joins the sandbox's `filesystem.denyRead` and `permissions.deny` as `Read(<path>)` and
  `Edit(<path>)` for every session of that gate. Spec 087's deny list covers only
  `~/.config/shipmill`, and this spec lets the path be anywhere. No `[agents.sandbox] read`
  entry and no `[agents.sandbox.grant]` grant takes it out: this amends spec 087's rule that
  each read entry is taken out of the list (S-087-3) for the key file's path
- **Only a sandboxed gate takes a key file** (#2253, D-144). The deny list holds the key
  file from a session's Bash only inside the sandbox: an unsandboxed session's allowlist still
  runs `git diff --no-index /dev/null <path>`, `gh issue comment <n> --body-file <path>`, and
  `uv run python -c` or `uvx` (D-82), each of which reads the file. So `--anthropic-api-key`
  without `--sandbox` is refused, for `shipmill gate` and `shipmill launchd install` alike:
  - `shipmill gate --anthropic-api-key <path>` without `--sandbox` starts no session and stops
    none, reports `CLAUDE_AUTH` with the reason "an API key file needs the sandbox: an
    unsandboxed session's Bash can read it" and the fix "reinstall the job with `shipmill
    launchd install --sandbox --anthropic-api-key <path>`", and exits 2, as S-100-8 does for
    an interactive gate. The key file is not opened for reading. A gate already installed with
    the key and without `--sandbox` stops this way until it is reinstalled
  - `shipmill launchd install --anthropic-api-key <path>` without `--sandbox` exits 2 naming
    `--sandbox` before the plist is written
  - `shipmill doctor` reports `claude auth` FAIL with the same reason and fix for a gate whose
    launchd job names `--anthropic-api-key` without `--sandbox`, and `shipmill status` prints
    the refusal with its fix on the next line, as it does for any refused key file
  - So every other criterion of this spec that runs a gate, a launchd job, `doctor`, or
    `status` with a valid key file (S-100-1 to S-100-3, S-100-9 to S-100-18, S-100-20) reads
    it with `--sandbox` as well; their tests pass `--sandbox` with the key
- **The gate's other `claude` calls** (`claude agents`, `claude stop`,
  `claude plugin ...`) keep the gate's own environment and never get the key
- **Never stored or printed.** The key never appears in the tick's text or `--json`, in
  `gate.json`, `handed.json`, a pause file, or any other file under the state directory, in a
  notification, or in an error message; errors name the path

### When the key fails or the credit runs out

- **Rejected.** A headless session with the key whose log holds an authentication failure
  ends `auth` (S-089-1) and is reported with the key's fix, which `src/shipmill/status.py`
  and `skills/github-ship-watch/scripts/watch_state.py` pass on as they pass the token's
- **Credit exhausted.** A session whose log holds the API's `credit balance is too low` error
  ends `limit`, not `error`: the credential pauses and no item counts an attempt
- **The key's pause.** The key file's credential, as spec 089 names it, is the first 16 hex
  digits of the SHA-256 of the key file's content, so a pause on the login or a token never
  holds a key gate and the reverse. A `limit` pause on a key lifts at the log's `resetsAt`,
  else after `retry_hours` (S-089-8), since `/usage` names no plan window for a key; an `auth`
  pause lifts when the key file's content changes, and `GATE_PAUSED` reads "until the key
  changes"

### What `doctor`, `status`, and the tick print

Both name the kind and the path, never the key or any part of it, reading the gate's choice
from its launchd job's arguments as spec 035 does:

- `shipmill status` prints the `claude auth` line as `API key file <path>`, or `API key file
  <path>: <the refusal>` with its fix on the next line (`auth_lines` in
  `src/shipmill/status.py`)
- `shipmill doctor` (`token_check` in `src/shipmill/doctor.py`) reports `claude auth` PASS as
  `API key file <path> (--anthropic-api-key): sessions billed to the Console API`, FAIL with
  the refusal and its fix, and FAIL when the repo's `[agents] mode` is `interactive`; neither
  the login's WARN nor the 330-day age WARN applies to a key
- The tick's `--json` has `"auth": "api-key"` (a third `Kind`), and the text says `as API key
  file` on a `LAUNCH` line that used one

### Docs and setup

`docs/install.md`, `docs/design/agent-modes.md`, and `skills/shipmill-setup/SKILL.md`
describe the choice: create a key in the Claude Console, save it with mode `600` to a path of
the person's choosing, suggesting one under `~/.config/shipmill`, pass `--anthropic-api-key <path>` to `shipmill launchd install` for the
gates that should bill the credit, headless gates only, always with `--sandbox` (D-144). They say the gate never falls back to
the subscription and never shows the key, and that the Console's own billing settings decide
whether use past the month's credit is charged. The setup skill tells the person to create
and save the key themselves: the agent never reads the file and never asks for the key in the
chat.

## Acceptance criteria

- S-100-1: a headless gate run with `--sandbox`, `--anthropic-api-key <path>`, and a valid key file starts `claude -p` with `ANTHROPIC_API_KEY` equal to the file's key without its trailing newline and `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1`, and without `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, or `CLAUDE_CODE_USE_FOUNDRY`, even when the gate inherited each of them
- S-100-2: with `--anthropic-api-key` and a valid token file at `~/.config/shipmill/claude-token`, the gate never opens the token file and the tick's `--json` has `"auth": "api-key"`
- S-100-3: with a valid key file, the `claude -p` argument list, including its `--settings` JSON, holds no 8-character substring of the key outside its first 13 characters
- S-100-4: a key file with any group or other permission bit exits 2 with `CLAUDE_AUTH` naming the path and `chmod 600 <path>`, starts no session, stops none, and is never opened for reading
- S-100-5: a key file that is empty, holds two non-empty lines, inner whitespace, a non-ASCII byte, or no `sk-ant-api` prefix exits 2 with `CLAUDE_AUTH` naming the path and the failed rule, starts no session, and its message holds no 8-character substring of the file outside its first 13 characters; one starting with `sk-ant-oat` names `--claude-token` in its fix
- S-100-6: a `--anthropic-api-key` path that doesn't exist, is a folder, or is owned by another user exits 2 with `CLAUDE_AUTH` naming the path and starts no session, with a valid token file at the default path and a working login alike
- S-100-7: `shipmill gate` and `shipmill launchd install` given both `--anthropic-api-key` and `--claude-token` exit 2 and write nothing
- S-100-8: a gate whose `[agents] mode` is `interactive` run with a valid `--anthropic-api-key` exits 2 with `CLAUDE_AUTH` naming headless sessions and `--anthropic-api-key`, and runs no `claude --bg`
- S-100-9: `shipmill launchd install --sandbox --anthropic-api-key <path>` writes `--anthropic-api-key` and the path made absolute, a symlink and `..` in it kept (#2560), into the plist's program arguments, the plist holds no key and no `ANTHROPIC_API_KEY` key, a file the gate would refuse exits 2 before the plist is written, and `cli_fix` keeps the flag
- S-100-10: with `--anthropic-api-key`, the gate's `claude agents`, `claude stop`, and `claude plugin` calls run in the gate's own environment, without the file's key in it
- S-100-11: with `--anthropic-api-key`, the preflight runs `claude auth status --json` with the key as `ANTHROPIC_API_KEY` and without `CLAUDE_CODE_OAUTH_TOKEN`, and a reply that says not logged in, or names an auth method other than the API key's, exits 2 with `CLAUDE_AUTH` naming the path and the key's fix
- S-100-12: with `--anthropic-api-key`, a headless session whose log holds an authentication failure ends `auth`, and its fix in the tick, `shipmill status`, and `watch_state.py` names the key file and creating a Console API key, not `claude setup-token` or `claude auth login`
- S-100-13: with `--anthropic-api-key`, a headless session whose log holds the API's `credit balance is too low` error ends `limit`, writes a pause for the key's credential, and counts no attempt against its item
- S-100-14: a key gate's pause file is named by the first 16 hex digits of the SHA-256 of the key file's content; a pause on `login` or on a token's credential doesn't hold it, its pause doesn't hold a token gate, an `auth` pause on it lifts once the key file's content changes, and `GATE_PAUSED` for it reads `until the key changes`
- S-100-15: on a tick that uses a sentinel key, the tick's text, its `--json`, every file the tick writes under the state directory (`gate.json`, `handed.json`, and the pause file among them), and every notification text hold no 8-character substring of the key outside its first 13 characters
- S-100-16: a `LAUNCH` tick with a key file says `as API key file` in its text
- S-100-17: `shipmill status` prints `claude auth` as `API key file <path>` for a gate whose launchd job names `--sandbox` and `--anthropic-api-key`, or the refusal with its fix on the next line, and never the key
  - Amended by #3967: `shipmill factory` prints it; `status` names only a refusal, with its fix (S-009-45)
- S-100-18: `shipmill doctor` with `[agents]` reports `claude auth` as PASS naming the key file and `--anthropic-api-key` for a valid key on a job that also names `--sandbox`, FAIL with the refusal for a file the gate would refuse, FAIL when `[agents] mode` is `interactive`, and never the login's or the 330-day age WARN for a key
- S-100-19: `docs/install.md`, `docs/design/agent-modes.md`, and `skills/shipmill-setup/SKILL.md` name `--anthropic-api-key`, mode `600`, a suggested path under `~/.config/shipmill`, headless gates only, no fallback to the subscription, that the key never goes in the plist or the repo, and that the Console's billing settings decide charges past the credit; the setup skill tells the person to create and save the key themselves
- S-100-20: with `--anthropic-api-key <path>`, the key file outside `~/.config/shipmill` or inside it, every session of that gate has the path in its settings' `sandbox.filesystem.denyRead` and in `permissions.deny` as `Read(<path>)` and `Edit(<path>)`, also when `[agents.sandbox] read` names the path or a folder holding it and when the item carries a trusted `sandbox:read` grant for it, and a session's Read tool and Bash (`cat <path>`) cannot read the key file
- S-100-21: `shipmill gate` run with a valid `--anthropic-api-key <path>` and without `--sandbox` exits 2 with `CLAUDE_AUTH` naming the path, `--sandbox`, and the fix `shipmill launchd install --sandbox --anthropic-api-key <path>`, starts no session, stops none, never opens the key file for reading, and runs no `claude -p`; the same gate with `--sandbox` starts its sessions as S-100-1 says
- S-100-22: `shipmill launchd install --anthropic-api-key <path>` without `--sandbox` exits 2 naming `--sandbox` and writes no plist; with `--sandbox` it writes both flags into the program arguments, and `cli_fix` keeps both
- S-100-23: `shipmill doctor` reports `claude auth` FAIL naming `--sandbox` and `shipmill status` prints the refusal with its fix on the next line, for a gate whose launchd job names `--anthropic-api-key` without `--sandbox`; neither opens the key file nor prints any part of the key
- S-100-24: `docs/install.md`, `docs/design/agent-modes.md`, and `skills/shipmill-setup/SKILL.md` give `--sandbox` beside every `--anthropic-api-key` they show and say a gate without the sandbox refuses the key file

## Out of scope

- A gate run as a job on a self-hosted runner trading the job's GitHub OIDC token through Workload Identity Federation, as `evals.yml` does since #442: no long-lived secret, but a runtime other than launchd (`docs/design/ephemeral-mode.md`), a larger change than the per-gate choice the issue asks for; it can follow as its own opportunity
- A local OIDC issuer for federation: unverified whether Anthropic's federation accepts an issuer other than a known provider, so it can't be specified yet
- Claude Code's `apiKeyHelper` setting or the macOS Keychain: a command in the session's settings or a Keychain read adds a moving part a mode-600 file doesn't need; either can follow behind its own flag, as spec 035 left the Keychain
- Interactive gates on the key: the credit doesn't cover interactive Claude Code, and `claude --bg` stops to approve the key (S-100-8 refuses it)
- A host-wide default key path or a key chosen in `.github/shipmill.toml`: a default switches every gate on the host at once, and a committed setting is no place for a host's secret (D-4)
- Reading the Console's credit balance, or switching a gate to the subscription when the credit runs out: shipmill can't see the balance, and a switch is the fallback D-14 rules out; the gate pauses instead (S-100-13)
- Rotating or creating keys: a person's step in the Console

## Decisions relied on

- D-4: the key's path is a host's secret, not a layer's setting, so it stays out of `.github/shipmill.toml`
- D-14: a gate set up with a credential starts sessions with it or not at all; a refused or rejected key never falls back to the token file or the login
- D-17: a headless session is a `claude -p` process the gate spawns, so its process environment is where the key goes
- D-20: setup asks for the mode; the key applies to headless gates only
- D-82: a headless session's `uv run` starts only Python and the project's tools, so an unsandboxed session's Bash can still read any file its user can
- D-144: a gate takes an API key file only with `--sandbox`
- D-100: a limit or auth end pauses the session's credential on the whole host, keyed by a hash of the credential file's content and never holding the secret

## Issues

- shipmill/shipmill#2104: S-100-1, S-100-2, S-100-3, S-100-4, S-100-5, S-100-6, S-100-7, S-100-8, S-100-10, S-100-11
- shipmill/shipmill#2105: S-100-9
- shipmill/shipmill#2106: S-100-12, S-100-13, S-100-14, S-100-15, S-100-16
- shipmill/shipmill#2107: S-100-17, S-100-18, S-100-19
- shipmill/shipmill#2108: S-100-20
- shipmill/shipmill#2253: S-100-21, S-100-22, S-100-23, S-100-24

## Verification

- S-100-1: `ApiKey.env` sets `ANTHROPIC_API_KEY` and `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1` and drops `KEY_DROPPED`, and `ClaudeCli.start` spawns `claude -p` with it; test_s100_1_a_headless_session_gets_the_key_and_the_scrub_and_none_of_the_inherited_credentials passes, holds
- S-100-2: `cli._credential` reads only the key file when `--anthropic-api-key` is given; test_s100_2_with_the_key_flag_the_default_token_file_is_never_opened records every stat and read, holds
- S-100-3: test_s100_3_no_start_argument_nor_its_settings_holds_8_characters_of_the_key scans the started command, its `--settings` JSON, and a whole tick's, holds
- S-100-4: `read_key` checks the mode before it reads; test_s100_4_a_key_file_with_a_group_or_other_bit_exits_2_unopened_starting_and_stopping_none and test_s100_4_mode_400_is_accepted pass, holds
- S-100-5: `line_of` and `read_key` name the path and the rule; test_s100_5_a_malformed_key_exits_2_naming_the_rule_and_nothing_past_its_first_13_characters and test_s100_5_a_subscription_token_in_the_key_file_names_claude_token pass, holds
- S-100-6: test_s100_6_a_missing_key_file_a_folder_or_another_users_never_falls_back passes, holds
- S-100-7: the parser refuses both flags together; test_s100_7_the_key_and_the_token_flag_together_exit_2_writing_nothing passes, holds
- S-100-8: `ClaudeCli.launch` refuses an `ApiKey`, and the tick reports `CLAUDE_AUTH`; test_s100_8_an_interactive_gate_with_a_key_exits_2_and_runs_no_claude_bg passes, holds
- S-100-9: `launchd.build(anthropic_api_key=...)` writes the flag and the absolute path, a link kept (#2560); test_s100_9_launchd_writes_the_flag_and_the_absolute_path_never_the_key, test_s035_10_s100_9_launchd_names_a_symlinked_token_and_keys_by_the_link_not_its_target and test_s100_9_launchd_exits_2_before_the_plist_is_written_for_a_file_the_gate_refuses pass, holds
- S-100-10: test_s100_10_claude_agents_stop_plugin_and_the_hooks_self_test_run_without_the_key passes, holds
- S-100-11: the preflight runs in the key's env and wants `authMethod` `api_key`; test_s100_11_the_preflight_runs_with_the_key_and_refuses_a_reply_not_on_it and test_s100_11_the_preflight_passes_on_the_key_and_the_usage_probe_runs_in_its_env pass, holds. The `api_key` value is not checked against a live `claude`
- S-100-12: test_s100_12_a_dead_key_sessions_fix_in_the_tick_names_the_key_file, test_s100_12_an_auth_pause_on_the_key_reads_the_keys_fix, test_s100_12_shipmill_status_passes_the_keys_fix_on, and test_s100_12_watch_state_passes_the_keys_fix_on pass, holds
- S-100-13: test_s100_13_a_credit_balance_too_low_ends_limit, test_s100_13_a_finished_session_whose_summary_quotes_the_credit_error_ends_ok, and test_s100_13_a_key_sessions_credit_end_pauses_the_key_and_counts_no_attempt pass, holds
- S-100-14: test_s100_14_a_key_gates_pause_is_named_by_the_key_files_hash, test_s100_14_a_login_or_token_pause_never_holds_a_key_gate_and_the_reverse, test_s100_14_an_auth_pause_on_the_key_lifts_once_the_key_file_changes, and test_s100_14_gate_paused_reads_until_the_key_changes pass, holds
- S-100-15: test_s100_15_a_sentinel_key_tick_writes_no_part_of_the_key_anywhere scans the tick's text, `--json`, every file under the state directory, and the notifications, holds
- S-100-16: test_s100_16_a_launch_with_a_key_file_says_as_api_key_file passes, holds
- S-100-17: `status.auth_lines` reads the launchd job's `--anthropic-api-key`; test_s100_17_status_reads_the_key_file_the_launchd_job_names and test_s100_17_status_prints_the_refusal_with_its_fix_on_the_next_line_never_the_key pass, holds
- S-100-18: `doctor.token_check` for a key; test_s100_18_doctor_passes_a_valid_key_naming_the_file_and_the_flag, test_s100_18_doctor_fails_a_file_the_gate_refuses_without_opening_it, test_s100_18_doctor_fails_a_key_the_gate_refuses_with_its_rule, and test_s100_18_doctor_fails_a_key_on_an_interactive_gate pass, holds
- S-100-19: test_s100_19_the_docs_and_the_setup_skill_describe_the_api_key_choice and test_s100_19_the_setup_skill_has_the_person_create_and_save_the_key_themselves pass, holds
- S-100-20: `ClaudeCli.start` applies `sandbox.deny_file` with the key file's path as named, a link a launchd job keeps (#2560), and then with its resolved path, last, after spec 087's read entries and grants, to a sandboxed and an unsandboxed session's settings alike; test_s100_20_an_unsandboxed_key_gates_session_has_the_key_file_denied, test_s100_20_a_sandboxed_key_gates_session_has_the_key_file_denied_whatever_read_names, test_s100_20_a_trusted_sandbox_read_grant_never_takes_the_key_file_out, test_s100_20_a_key_file_named_through_a_link_is_denied_where_it_resolves, test_s100_20_a_key_file_named_through_a_link_has_the_link_denied_too, and test_s100_20_a_gate_without_a_key_file_keeps_its_settings_as_they_were pass, holds. That the sandbox then refuses `cat <path>` and the Read tool refuses the path is read from the settings Claude Code is handed, not checked against a live `claude`; an unsandboxed session's Bash is held by its allowlist, which runs no `cat`, but not from `uv run python -c` or `uvx`, which D-82 leaves open; only a sandboxed gate keeps the file from Bash, which S-100-21 makes the only key gate there is
- S-100-21: `cli._gate_credential` refuses a key file without `--sandbox` through `gate.unsandboxed`, before the file is stat'd or opened, and the tick's existing refusal path reports `CLAUDE_AUTH` before any session is read; test_s100_21_an_unsandboxed_key_gate_exits_2_naming_the_sandbox_and_never_opens_the_key passes, holds. The fix names the job's command as `shipmill launchd <owner/repo> --sandbox --anthropic-api-key <path>`, the runnable form of the spec's `shipmill launchd install`
- S-100-22: `cli._launchd` refuses `--anthropic-api-key` without `--sandbox` before `_job_key` reads the file; test_s100_22_launchd_refuses_the_key_without_the_sandbox_writing_no_plist (a mode-000 file included, with and without `--print`) and test_s100_22_launchd_with_the_sandbox_writes_both_flags_and_cli_fix_keeps_both pass, holds
- S-100-23: `gate.job_credential` gives status's `read_gate` and doctor's `token_check` the job's credential, refused unopened without `--sandbox`, and status's `KEY_FIX` passes the tick's fix on; test_s100_23_status_prints_the_sandbox_refusal_for_a_job_naming_the_key_without_it, test_s100_23_status_passes_the_ticks_sandbox_fix_on, and test_s100_23_doctor_fails_a_job_naming_the_key_without_the_sandbox_never_opening_it pass, holds. Doctor's wiring in `cli.main` is read, not run by a test
- S-100-24: test_s100_24_the_docs_give_the_sandbox_beside_every_key_flag_they_show checks every `--anthropic-api-key <path>` in the three files follows `--sandbox` and that each says a gate without the sandbox refuses the key file, holds
