# The host's pauses

Spec 173's slice 6 (S-173-8). `host_pause` is gone: the types and rules are `domain/gate/host_pause.py` and
`domain/gate/preflight_pause.py`, the files `store/host_pause.py` and `store/preflight_pauses.py`, their
journal `store/host_pauses.py`, the rate probe `forge/host_rate.py` and the free disk `host/disk.py`. The old
tests keep their files and names: those of a whole tick run the old gate, which calls v2's modules, and the
ones below call the modules themselves

## Cases

| Old test | Held by |
|---|---|
| `tests/test_gate_outside_ends.py::test_s095_3_the_host_pause_lives_beside_the_credentials` | `tests/test_gate_outside_ends.py::test_s095_3_the_host_pause_lives_beside_the_credentials` |
| `tests/test_gate_outside_ends.py::test_s095_3_the_rate_reads_the_latest_reset_of_a_spent_resource` | `tests/test_gate_outside_ends.py::test_s095_3_the_rate_reads_the_latest_reset_of_a_spent_resource` |
| `tests/test_gate_outside_ends.py::test_s095_3_a_host_pause_file_shipmill_doesnt_write_is_refused` | `tests/test_gate_outside_ends.py::test_s095_3_a_host_pause_file_shipmill_doesnt_write_is_refused` |
| `tests/test_session_network_end.py::test_two_gates_on_one_bucket_never_pause_again_from_ends_a_lift_came_after` | `tests/test_session_network_end.py::test_two_gates_on_one_bucket_never_pause_again_from_ends_a_lift_came_after` |
| `tests/test_session_network_end.py::test_a_network_pause_lifts_once_github_answers_asked_at_most_every_5_minutes` | `tests/test_session_network_end.py::test_a_network_pause_lifts_once_github_answers_asked_at_most_every_5_minutes` |
| `tests/test_session_network_end.py::test_one_gate_on_the_host_probes_and_the_others_stay_paused` | `tests/test_session_network_end.py::test_one_gate_on_the_host_probes_and_the_others_stay_paused` |
| `tests/test_history_pauses.py::test_s115_9_lines_older_than_30_days_are_dropped` | `tests/test_history_pauses.py::test_s115_9_lines_older_than_30_days_are_dropped` |
| `tests/test_history_pauses.py::test_s115_9_gates_writing_at_once_lose_no_line` | `tests/test_history_pauses.py::test_s115_9_gates_writing_at_once_lose_no_line` |
| `tests/test_github_budget.py::test_s114_8_an_installations_limit_pauses_its_gates_while_the_host_login_has_room` | `tests/test_github_budget.py::test_s114_8_an_installations_limit_pauses_its_gates_while_the_host_login_has_room` |
| `tests/test_github_budget.py::test_s114_8_a_bucket_its_own_token_cant_read_lifts_by_the_clock` | `tests/test_github_budget.py::test_s114_8_a_bucket_its_own_token_cant_read_lifts_by_the_clock` |
| `tests/test_github_budget.py::test_s114_8_a_pause_record_names_its_bucket` | `tests/test_github_budget.py::test_s114_8_a_pause_record_names_its_bucket` |
| `tests/test_github_budget.py::test_s114_8_a_dry_runs_probe_saves_no_record` | `tests/test_github_budget.py::test_s114_8_a_dry_runs_probe_saves_no_record` |

## New in this move

| Case | Held by |
|---|---|
| a pause the last release wrote holds the same gates, for the same reasons | `tests/test_s173_host_pauses.py::test_s173_8_pauses_the_last_release_wrote_hold_the_same_gates_for_the_same_reasons` |
| v2's files are the last release's to the byte | `tests/test_s173_host_pauses.py::test_s173_8_v2_writes_the_pauses_the_last_release_wrote_to_the_byte` |
| a write waits for the lock a gate of any release holds | `tests/test_s173_host_pauses.py::test_s173_8_a_write_waits_for_the_lock_another_gate_holds` |
| a pause's lift and the reason its journal keeps | `tests/test_s173_host_pauses.py::test_s173_8_a_pause_lifts_with_the_reason_its_journal_keeps` |
| a key its cause doesn't take names no file | `tests/test_s173_host_pauses.py::test_s173_8_a_key_its_cause_doesnt_take_names_no_file` |
| which ends pause the host, and a dry run's hold | `tests/test_s173_host_pauses.py::test_s173_8_only_a_network_end_and_claudes_403_pause_the_host_and_a_dry_run_holds_unwritten` |

## Lost fixes

| Fix | Held by |
|---|---|
| #2492, a launch preflight's refusal for a cause of the host pauses every gate | `tests/test_s173_tick_opening.py::test_the_hosts_own_pause_is_read_before_the_pre_check_with_no_session_to_settle` |
| #2492, an outage asks GitHub at most once every 5 minutes across the host | `tests/test_s173_left.py::test_2492_all_gates_together_ask_about_an_outage_once_in_five_minutes` |
| #2493, a network end pauses the host and counts toward no dead streak | `tests/test_s173_tick_walking.py::test_an_end_acts_on_its_hand_once` |
| #2499, a running session renews its claims under a host's pause | `tests/test_s173_tick_sessions.py::test_a_working_sessions_claims_are_renewed_once_under_half_the_lease_is_left` |
| #2668, a probe that ends ok lifts the pause however long it ran | `tests/test_s173_left.py::test_2668_only_an_ok_end_of_the_probe_lifts_a_refusal_however_long_it_ran` |
