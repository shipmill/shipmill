# `states`

Its old code was `state_counts.py`. The counts are `domain/state_counts.py`, the reads and the strict
reader of an `--add` file `commands/states.py`, and the table `views/states.py`. A row named by no
kind, which might be an item's text, is refused in the table too, where only `--json` refused it.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_state_counts.py::test_s129_2_a_launch_line_hands_its_session_and_each_launch_its_own_session_alone_with_subjects` | `tests/test_state_counts.py::test_s129_2_a_launch_line_hands_its_session_and_each_launch_its_own_session_alone_with_subjects` |
| `tests/test_state_counts.py::test_s129_2_a_watch_row_that_hands_a_triage_state_counts_in_that_states_row` | `tests/test_state_counts.py::test_s129_2_a_watch_row_that_hands_a_triage_state_counts_in_that_states_row` |
| `tests/test_state_counts.py::test_s129_2_a_kind_that_fell_to_tier_6_unplaced_gets_its_own_row` | `tests/test_state_counts.py::test_s129_2_a_kind_that_fell_to_tier_6_unplaced_gets_its_own_row` |
| `tests/test_state_counts.py::test_s129_2_a_hand_of_a_state_no_tier_names_shares_the_row_its_reads_have` | `tests/test_state_counts.py::test_s129_2_a_hand_of_a_state_no_tier_names_shares_the_row_its_reads_have` |
| `tests/test_state_counts.py::test_s129_3_lines_other_than_launch_add_no_hand_though_their_findings_name_an_item` | `tests/test_state_counts.py::test_s129_3_lines_other_than_launch_add_no_hand_though_their_findings_name_an_item` |
| `tests/test_state_counts.py::test_s129_4_a_session_no_launch_line_started_is_one_hand_without_subjects_and_a_started_one_counts_once` | `tests/test_state_counts.py::test_s129_4_a_session_no_launch_line_started_is_one_hand_without_subjects_and_a_started_one_counts_once` |
| `tests/test_state_counts.py::test_s129_5_reads_count_the_lines_whose_states_have_it_with_the_largest_count` | `tests/test_state_counts.py::test_s129_5_reads_count_the_lines_whose_states_have_it_with_the_largest_count` |
| `tests/test_state_counts.py::test_s129_5_without_a_states_line_the_snapshot_is_one_sample_marked_in_the_table` | `tests/test_state_counts.py::test_s129_5_without_a_states_line_the_snapshot_is_one_sample_marked_in_the_table` |
| `tests/test_state_counts.py::test_s129_6_a_window_above_30_days_exits_2_naming_the_retention_and_the_default_is_30_days` | `tests/test_state_counts.py::test_s129_6_a_window_above_30_days_exits_2_naming_the_retention_and_the_default_is_30_days` |
| `tests/test_state_counts.py::test_s129_6_the_report_names_each_repos_first_and_last_counted_record` | `tests/test_state_counts.py::test_s129_6_the_report_names_each_repos_first_and_last_counted_record` |
| `tests/test_state_counts.py::test_s129_7_a_named_repo_without_a_gate_state_directory_here_is_listed_and_counted_nowhere` | `tests/test_state_counts.py::test_s129_7_a_named_repo_without_a_gate_state_directory_here_is_listed_and_counted_nowhere` |
| `tests/test_state_counts.py::test_s129_7_a_gate_job_whose_checkout_is_no_git_checkout_is_listed_and_counted_nowhere` | `tests/test_state_counts.py::test_s129_7_a_gate_job_whose_checkout_is_no_git_checkout_is_listed_and_counted_nowhere` |
| `tests/test_state_counts.py::test_s129_7_no_repo_to_read_exits_2` | `tests/test_state_counts.py::test_s129_7_no_repo_to_read_exits_2` |
| `tests/test_state_counts.py::test_s129_8_the_table_has_a_row_for_every_triage_state_and_tier_6_kind_zero_ones_showing_0` | `tests/test_state_counts.py::test_s129_8_the_table_has_a_row_for_every_triage_state_and_tier_6_kind_zero_ones_showing_0` |
| `tests/test_state_counts.py::test_s129_9_json_holds_only_repo_and_host_names_windows_and_counts` | `tests/test_state_counts.py::test_s129_9_json_holds_only_repo_and_host_names_windows_and_counts` |
| `tests/test_state_counts.py::test_s129_9_json_refuses_a_row_named_by_no_kind` | `tests/test_state_counts.py::test_s129_9_json_refuses_a_row_named_by_no_kind` |
| `tests/test_state_counts.py::test_s129_10_add_sums_another_hosts_json_into_the_table_naming_both_hosts` | `tests/test_state_counts.py::test_s129_10_add_sums_another_hosts_json_into_the_table_naming_both_hosts` |
| `tests/test_state_counts.py::test_s129_10_an_add_file_that_isnt_json_output_exits_2_naming_it_and_prints_nothing` | `tests/test_state_counts.py::test_s129_10_an_add_file_that_isnt_json_output_exits_2_naming_it_and_prints_nothing` |
| `tests/test_state_counts.py::test_s129_10_an_add_file_of_a_host_already_counted_or_missing_exits_2` | `tests/test_state_counts.py::test_s129_10_an_add_file_of_a_host_already_counted_or_missing_exits_2` |
| `tests/test_state_counts.py::test_s129_10_add_alone_sums_on_a_host_without_a_gate` | `tests/test_state_counts.py::test_s129_10_add_alone_sums_on_a_host_without_a_gate` |
| `tests/test_state_counts.py::test_s129_11_json_and_add_write_no_file` | `tests/test_state_counts.py::test_s129_11_json_and_add_write_no_file` |
| `tests/test_state_counts.py::test_s129_11_a_malformed_journal_line_exits_2_naming_its_file_and_line_and_prints_no_table` | `tests/test_state_counts.py::test_s129_11_a_malformed_journal_line_exits_2_naming_its_file_and_line_and_prints_no_table` |
| `tests/test_state_counts.py::test_s129_11_states_writes_no_file_and_makes_no_github_request` | `tests/test_state_counts.py::test_s129_11_states_writes_no_file`, `tests/test_s169_history_states.py::test_s169_22_history_and_states_run_from_commands_and_load_nothing_of_the_gate` |
| `tests/test_state_model_frequency.py::test_s129_12_section_1_2_states_its_window_hosts_and_repo_set` | `tests/test_state_model_frequency.py::test_s129_12_section_1_2_states_its_window_hosts_and_repo_set` |
| `tests/test_state_model_frequency.py::test_s129_12_the_table_has_a_row_for_every_triage_state_and_tier_6_kind` | `tests/test_state_model_frequency.py::test_s129_12_the_table_has_a_row_for_every_triage_state_and_tier_6_kind` |
| `tests/test_state_model_frequency.py::test_s129_12_the_table_names_only_the_public_repos_it_lists` | `tests/test_state_model_frequency.py::test_s129_12_the_table_names_only_the_public_repos_it_lists` |
| `tests/test_state_model_frequency.py::test_s129_12_every_row_with_no_hand_has_a_verdict_naming_an_existing_state` | `tests/test_state_model_frequency.py::test_s129_12_every_row_with_no_hand_has_a_verdict_naming_an_existing_state` |

## Lost fixes

None: the module had two feature commits (#2686, #2701) and the grammar's lift (#3282), and no fix
