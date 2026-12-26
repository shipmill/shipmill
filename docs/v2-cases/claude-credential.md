# Claude's credential and its pause

Spec 173's slice 5 (S-173-7). `claude_token`, `claude_auth` and `claude_pause` are gone: the types and rules
are `domain/gate/credential.py`, `domain/gate/credential_pause.py` and `domain/gate/usage_windows.py`, the
file's read and the calls of `claude` are `host/claude.py`, and the pauses' files `store/credential_pauses.py`.
The tests that run a whole tick, a launchd install, `doctor` or `status` keep their files and names

## Cases

| Old test | Held by |
|---|---|
| `test_logged_in_reads_ok` of `tests/test_gate_auth.py` | `tests/test_s173_credential.py::test_s173_7_the_login_is_read_from_claude_auth_status` |
| `test_not_logged_in_reads_as_the_problem_whatever_the_exit_code` of `tests/test_gate_auth.py` | `tests/test_s173_credential.py::test_s173_7_the_login_is_read_from_claude_auth_status` |
| `test_a_failed_command_names_its_exit_and_first_stderr_line_never_its_output` of `tests/test_gate_auth.py` | `tests/test_s173_credential.py::test_s173_7_the_login_is_read_from_claude_auth_status` |
| `test_an_answer_without_a_boolean_logged_in_fails` of `tests/test_gate_auth.py` | `tests/test_s173_credential.py::test_s173_7_the_login_is_read_from_claude_auth_status` |
| `test_2104_the_token_readers_words_are_unchanged_beside_the_key` of `tests/test_gate_api_key.py` | `tests/test_s173_credential.py::test_s173_7_each_kind_of_file_is_refused_in_its_own_words` |
| `test_s089_5_the_pause_lives_under_xdg_state_home_or_local_state` of `tests/test_gate_pause.py` | `tests/test_s173_credential.py::test_s173_7_the_pauses_live_under_xdg_state_home_or_local_state` |
| `test_s089_5_a_credential_is_named_by_its_token_files_hash_or_login` of `tests/test_gate_pause.py` | `tests/test_s173_credential.py::test_s173_7_a_credential_is_named_by_its_files_hash_or_login` |
| `test_s089_5_a_pause_file_shipmill_doesnt_write_is_refused` of `tests/test_gate_pause.py` | `tests/test_s173_credential.py::test_s173_7_a_pause_file_shipmill_doesnt_write_is_refused` |
| `test_s089_5_resets_at_is_the_rejected_limits_not_a_later_windows_warning` of `tests/test_gate_pause.py` | `tests/test_s173_credential.py::test_s173_7_resets_at_is_the_rejected_limits_not_a_later_windows_warning` |
| `test_s089_7_usage_shows_room_only_when_every_window_is_under_100` of `tests/test_gate_probe.py` | `tests/test_s173_credential.py::test_s173_7_usage_shows_room_only_when_every_window_is_under_100` |
| `test_s089_7_the_probe_runs_usage_with_the_token_as_the_sessions_get_it` of `tests/test_gate_probe.py` | `tests/test_s173_credential.py::test_s173_7_the_usage_probe_runs_in_the_sessions_env` |
| `test_s089_8_a_probe_that_fails_or_cant_be_read_answers_none` of `tests/test_gate_probe.py` | `tests/test_s173_credential.py::test_s173_7_a_usage_probe_that_fails_answers_none` |

## Lost fixes

| Fix | Held by |
|---|---|
| #501 and #699, sessions authenticate with a token from a file, never past a refused one | `tests/test_s173_credential.py::test_s173_7_a_missing_default_is_the_login_and_a_named_file_never_falls_back` |
| #1552, a refused credential or a usage limit pauses the credential | `tests/test_s173_credential.py::test_s173_7_an_end_is_noted_once_and_a_dry_run_writes_nothing` |
| #1553, a limit pause lifts once `/usage` shows room | `tests/test_s173_credential.py::test_s173_7_a_limit_lifts_on_room_or_by_the_clock_when_usage_is_unread` |
| #1725, the token's fingerprint, date and expiry in doctor | `tests/test_gate_token.py::test_1725_the_token_row_names_its_fingerprint_date_and_expiry_and_fails_past_a_year` |
| #2106, a key's refused key or exhausted credit pauses the key | `tests/test_s173_credential.py::test_s173_7_a_keys_limit_runs_no_probe` |
| #2487, two gates on one credential keep one pause, and none notifies | `tests/test_gate_pause.py::test_2487_two_gates_on_one_token_whose_sessions_both_ended_auth_keep_one_pause` |
| #2560, a symlinked credential path is kept as the link | `tests/test_gate_token.py::test_s035_10_s100_9_launchd_names_a_symlinked_token_and_keys_by_the_link_not_its_target` |
