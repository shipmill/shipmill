# What a session starts with, and which sessions live

Spec 173 slice 8 (#3623) moves the start of a session out of `gate.py`: its command, its flags and its
process environment to `domain/gate/session_launch.py`, its prompt to `domain/gate/prompt.py`, the
person's settings it keeps and its start to `host/claude_session.py`, which sessions live to
`store/live_sessions.py`, and what stops a launch to `domain/gate/launch_preflight.py`. It moves no
command. `tests/fixtures/launch/release.json` holds the answers of 0.417.0's published wheel to
`tests/launch_cases.py`, with whose each credential is and never its value. Nothing reads differently

## Cases

| Compared with the last release | Held by |
|---|---|
| A headless start's command, folder, `--settings` JSON, environment and log: each kind of settings file a person may have, the login, a token and a key, each through a link, with and without the sandbox (S-173-10) | `tests/test_s173_launch.py::test_s173_10_a_session_starts_as_the_last_release_starts_it` |
| A settings file or a sandbox setting of a wrong type starts no session | `tests/test_s173_launch.py::test_s173_10_a_session_starts_as_the_last_release_starts_it` |
| An interactive start's command and environment, and a key file that starts none | `tests/test_s173_launch.py::test_s173_10_a_session_starts_as_the_last_release_starts_it` |
| The whole prompt in both modes: each kind of row, a cut item, an idle hand, a stack, the limits, the roles, the levels under a hold, the snapshot | `tests/test_s173_launch.py::test_s173_10_a_session_starts_as_the_last_release_starts_it` |
| Each `--claude-arg` flag a headless gate refuses, alone and with a value, and the sandboxed gate's too | `tests/test_s173_launch.py::test_s173_10_a_session_starts_as_the_last_release_starts_it` |
| The record holds no credential | `tests/test_s173_launch.py::test_s173_10_the_record_holds_no_credential` |
| A process that runs, is gone, or whose pid another process took; a log silent for `stall_minutes`; the sessions counted at each `max_sessions` (S-173-11) | `tests/test_s173_launch.py::test_s173_11_a_session_is_told_live_dead_or_stalled_as_the_last_release_tells_it` |
| A pid another process took is never signalled | `tests/test_s173_launch.py::test_s173_11_a_pid_another_process_took_is_never_signalled` |
| A headless launch that read the plugin list and found no install that applies starts no session and pauses no host; an interactive one, or a list that can't be read, starts (S-031-32, D-244) | `tests/test_s173_command.py::test_s031_32_a_gate_without_the_plugin_starts_no_session_until_it_is_installed`, `tests/test_s173_tick_deciding.py::test_s031_32_no_headless_session_starts_where_no_install_applies` |
| No self-test of the delivery hooks runs before a session, and what an earlier release left of one stops none (S-026-16, D-244) | `tests/test_s173_command.py::test_s026_16_a_gate_launches_past_what_an_older_release_left_of_the_hooks_self_test` |
| A refused launch pauses the host for a cause of the host alone, and what lifts the pause (#2492, D-167) | `tests/test_launch_preflight.py::test_a_refusal_of_the_gates_own_pauses_no_other_gate`, `tests/test_launch_preflight.py::test_a_cause_of_the_host_pauses_it` |

One rule, a process with this pid and this recorded start time, was written out in five places. It is
`store.launches.Process.runs` now, and each of them asks it

## Lost fixes

| Fix | Held by |
|---|---|
| #246, a headless session's background subagents were stopped after its last turn | `tests/test_s173_launch.py::test_s173_10_a_session_starts_as_the_last_release_starts_it` |
| #329, the session read the App's own questions as a person's | `tests/test_s173_tick_launching.py::test_s173_23_the_prompt_names_the_login_the_snapshot_the_levels_and_the_modes_last_word`, `tests/test_s173_tick_launching.py::test_s173_23_with_an_app_the_prompt_names_its_bot` |
| #2219, a headless session waited in a loop and lost its files | `tests/test_gate_prompt_paths.py::test_2219_the_headless_paragraph_says_how_to_keep_files_and_wait` |
| #2496, an unattended session could call a tool that outlives it | `tests/test_gate_headless.py::test_2496_the_deny_list_is_exactly_the_agreed_tools` |
| #2560, a token file named through a link stayed readable by the link | `tests/test_s173_gate_given.py::test_a_key_file_is_read_alone_and_only_in_the_sandbox`, `tests/test_s173_sandbox.py::test_s173_6_each_case_answers_as_the_last_release` |
| #2702, the home's `CLAUDE.md` and auto-memory loaded in a headless session | `tests/test_headless_user_settings.py::test_the_homes_claude_md_files_and_auto_memory_stay_out` |
| #2877, a row another skill owns started the repo's own prompt | `tests/test_gate_prompt_owner.py::test_2877_a_ship_watch_row_under_a_triage_prompt_heads_with_its_fix` |
| #3447, a whole item's subjects weren't named in the prompt | `tests/test_gate_prompt_subjects.py::test_a_whole_prs_open_item_names_both_its_pull_requests` |
| Spec 048, a reused pid could be sent SIGTERM | `tests/test_s173_launch.py::test_s173_11_a_pid_another_process_took_is_never_signalled` |
