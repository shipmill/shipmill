# How a session ended, read from its log

Spec 173 slice 7 (#3622) moves the reading of a headless session's log out of `gate.py`: the rules to
`domain/gate/session_log.py`, `session_command.py`, `session_end.py` and `session_state.py`, the file to
`store/session_log.py`. It moves no command. `tests/fixtures/session_logs/ends.json` holds the logs of the
old tests beside what 0.415.1's published wheel read in each. No log reads differently

## Cases

| Case | Held by |
|---|---|
| A last result without an error ends `ok`; the last result counts, however long the session ran (S-089-1) | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| A 429, a rejected rate limit or a spent credit ends `limit`, before any other end | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| A 401, an authentication failure on stderr or in a failed result, or Claude's own 403 ends `auth`; one a tool or the assistant quotes does not (#822, #2493) | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| No result, a failed one, an empty log or one that is plain text ends `error` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| No log ends `error` | `tests/test_s173_session_logs.py::test_s173_9_a_session_with_no_log_ended_error_and_says_nothing` |
| A session a STALLED tick stopped ends `error`, save where its log reads a limit, a refused credential or no GitHub call that went through | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| GitHub's rate limit or a full disk in a failed tool result names an `ok` session's end (S-095-1) | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| Every GitHub call failed: `no_github`, or `github_limit` when one read the rate limit, in the tail or out of it (S-095-9) | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `gh` in a quoted text, a heredoc or another program's name is no GitHub call | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| A network failure ends `network` only from Claude Code's own error or a network call's own output, never from a test run or a hook (#2493, #2668) | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| A malformed event fails with the log's path and its fix, in the tail and out of it | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| The denied tools: listed by the result, else read from the failed calls, one per tool (S-095-7) | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| A denied command shows its first line, cut at 120 characters | `tests/test_s173_session_logs.py::test_s095_7_a_denied_command_shows_its_first_line_alone_cut_at_120` |
| The sandbox's refusals: each refused Bash call counted, the first one named (S-087-14) | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| A malformed event never fails the read of a refusal | `tests/test_s173_session_logs.py::test_s173_9_a_malformed_event_changes_no_refusal_of_the_sandbox` |
| The items `shipmill gh` writes touched, a created item from its printed URL, never another repository's (S-138-3) | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| The last line as a person reads it, a cut-off event never shown (S-048-17) | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| A long log is read from its tail | `tests/test_s173_session_logs.py::test_s173_9_a_long_log_is_read_from_its_tail` |
| A session ended when its log was last written | `tests/test_s173_session_logs.py::test_s173_9_a_log_is_written_when_its_file_last_changed` |
| A dead session shows its end, its run and its log's last line (#500) | `tests/test_s173_session_logs.py::test_s173_9_a_dead_session_shows_its_end_its_run_and_its_logs_last_line` |
| An `ok` end, and an interactive launch, are no dead headless session | `tests/test_s173_session_logs.py::test_s173_9_an_ok_end_and_an_interactive_launch_are_no_dead_headless_session` |
| Only the last launch's own stop counts for a hand's end; an interactive hand has none (S-089-2) | `tests/test_s173_session_logs.py::test_s173_9_a_hand_reads_its_own_sessions_end_and_an_interactive_one_has_none` |
| A dead session's fix names what failed it: the login, the token, the key, the log or the gate's grants | `tests/test_s173_session_logs.py::test_s173_9_a_dead_sessions_fix_is_what_failed_it` |
| An interactive session is dead when it failed, or was done within a minute of its launch (#500) | `tests/test_s173_session_logs.py::test_s173_9_an_interactive_session_is_dead_failed_or_done_within_a_minute` |
| A log silent for `stall_minutes` makes the session stalled, 0 never (S-048-19) | `tests/test_s173_session_logs.py::test_s173_9_a_session_is_stalled_once_its_log_is_silent_for_the_limit` |
| A log is found by any id the gate recorded, a UUID or not (S-173-9) | `tests/test_s173_session_logs.py::test_s173_9_a_log_is_found_by_any_id_the_gate_recorded` |
