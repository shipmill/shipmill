# `history`

Its old code was `history.py`'s read side and `history_chart.py`. What the gate writes is in
`domain/gate/tick_journal.py` and `reconcile/journal.py` since spec 173, and the tests of the journals' writer
keep their place here and in their files. The reads run through the runner in `tests/host_commands.py`, on a host the test makes up.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_history.py::test_s113_1_a_quiet_tick_appends_its_record_with_its_end_and_no_findings` | `tests/test_s173_run_journal.py::test_every_tick_adds_a_line_with_its_record_and_its_end` |
| `tests/test_history.py::test_s113_1_every_tick_appends_and_none_rewrites` | `tests/test_s173_run_journal.py::test_every_tick_adds_a_line_with_its_record_and_its_end` |
| `tests/test_history.py::test_s113_1_an_error_tick_appends_its_error_record` | `tests/test_s173_run_recording.py::test_an_error_is_recorded_by_its_first_line_with_the_dry_run_as_its_fix_and_goes_on` |
| `tests/test_history.py::test_s113_1_a_dry_run_appends_nothing` | `tests/test_s173_run_recording.py::test_a_dry_run_reads_and_writes_no_tick_json_and_journals_nothing` |
| `tests/test_history.py::test_s113_1_findings_keep_kind_and_numbers_never_the_detail` | `tests/test_history.py::test_s113_1_findings_keep_kind_and_numbers_never_the_detail` |
| `tests/test_history.py::test_s113_1_a_prs_open_finding_keeps_its_pull_requests_numbers` | `tests/test_history.py::test_s113_1_a_prs_open_finding_keeps_its_pull_requests_numbers` |
| `tests/test_history.py::test_s113_2_a_launch_names_its_session_and_item` | `tests/test_s173_run_journal.py::test_a_launchs_line_names_its_session_its_item_its_tier_and_when_it_began` |
| `tests/test_history.py::test_s113_3_a_settled_tick_records_a_launched_sessions_end_once` | `tests/test_history.py::test_s113_3_a_settled_tick_records_a_launched_sessions_end_once` |
| `tests/test_history.py::test_s113_3_each_session_a_launch_tick_started_gets_its_end_once` | `tests/test_history.py::test_s113_3_each_session_a_launch_tick_started_gets_its_end_once` |
| `tests/test_history.py::test_s116_18_a_malformed_launches_entry_fails_naming_the_line` | `tests/test_history.py::test_s116_18_a_malformed_launches_entry_fails_naming_the_line` |
| `tests/test_history.py::test_s113_3_without_duration_ms_the_seconds_run_from_launch_to_the_last_write` | `tests/test_history.py::test_s113_3_without_duration_ms_the_seconds_run_from_launch_to_the_last_write` |
| `tests/test_history.py::test_s113_3_a_multi_turn_sessions_seconds_are_its_wall_clock_span` | `tests/test_history.py::test_s113_3_a_multi_turn_sessions_seconds_are_its_wall_clock_span` |
| `tests/test_history.py::test_s113_3_a_single_results_seconds_are_its_wall_clock_span_too` | `tests/test_history.py::test_s113_3_a_single_results_seconds_are_its_wall_clock_span_too` |
| `tests/test_history.py::test_s113_3_a_running_tick_records_no_end` | `tests/test_history.py::test_s113_3_a_running_tick_records_no_end` |
| `tests/test_history.py::test_s113_3_the_session_a_launch_just_started_is_not_ended` | `tests/test_history.py::test_s113_3_the_session_a_launch_just_started_is_not_ended` |
| `tests/test_history.py::test_s113_4_a_session_with_no_log_ends_unknown` | `tests/test_history.py::test_s113_4_a_session_with_no_log_ends_unknown` |
| `tests/test_history.py::test_s113_4_a_result_of_the_wrong_type_is_the_ticks_history_error` | `tests/test_history.py::test_s113_4_a_result_of_the_wrong_type_is_the_ticks_history_error` |
| `tests/test_history.py::test_s113_5_the_journals_drop_lines_older_than_30_days` | `tests/test_history.py::test_s113_5_the_journals_drop_lines_older_than_30_days` |
| `tests/test_history.py::test_s113_5_old_session_logs_go_save_those_gate_json_and_handed_json_name` | `tests/test_history.py::test_s113_5_old_session_logs_go_save_those_gate_json_and_handed_json_name` |
| `tests/test_history.py::test_s113_6_history_prints_a_line_per_tick_with_the_sessions_end` | `tests/test_history.py::test_s113_6_history_prints_a_line_per_tick_with_the_sessions_end` |
| `tests/test_history.py::test_s113_6_a_launch_line_names_the_numbers_of_its_findings` | `tests/test_history.py::test_s113_6_a_launch_line_names_the_numbers_of_its_findings` |
| `tests/test_history.py::test_s113_6_a_launch_on_a_numbered_subject_names_its_number_once` | `tests/test_history.py::test_s113_6_a_launch_on_a_numbered_subject_names_its_number_once` |
| `tests/test_history.py::test_s113_6_a_journal_line_with_malformed_findings_fails_naming_it` | `tests/test_history.py::test_s113_6_a_journal_line_with_malformed_findings_fails_naming_it` |
| `tests/test_history.py::test_s113_6_since_leaves_out_older_ticks_and_json_is_one_object` | `tests/test_history.py::test_s113_6_since_leaves_out_older_ticks_and_json_is_one_object` |
| `tests/test_history.py::test_s113_6_fleet_reads_every_gate_jobs_journal` | `tests/test_history.py::test_s113_6_fleet_reads_every_gate_jobs_journal` |
| `tests/test_history.py::test_s113_6_an_unknown_since_is_refused` | `tests/test_history.py::test_s113_6_an_unknown_since_is_refused` |
| `tests/test_history.py::test_s113_6_a_malformed_journal_line_fails_naming_it` | `tests/test_history.py::test_s113_6_a_malformed_journal_line_fails_naming_it` |
| `tests/test_history.py::test_s113_7_each_text_line_starts_with_its_utc_time` | `tests/test_history.py::test_s113_7_each_text_line_starts_with_its_utc_time` |
| `tests/test_history.py::test_s113_7_status_and_ship_watch_read_a_stamped_gate_log` | `tests/test_history.py::test_s113_7_status_and_ship_watch_read_a_stamped_gate_log` |
| `tests/test_history_chart.py::test_s115_1_history_chart_writes_one_svg_with_no_script_or_reference` | `tests/test_history_chart.py::test_s115_1_history_chart_writes_one_svg_with_no_script_or_reference` |
| `tests/test_history_chart.py::test_s115_1_journal_text_is_escaped_and_a_control_character_kept_out_of_the_xml` | `tests/test_history_chart.py::test_s115_1_journal_text_is_escaped_and_a_control_character_kept_out_of_the_xml` |
| `tests/test_history_chart.py::test_s115_1_chart_and_json_together_are_refused` | `tests/test_history_chart.py::test_s115_1_chart_and_json_together_are_refused` |
| `tests/test_history_chart.py::test_s115_2_view_a_draws_reads_sessions_and_pauses_on_their_lanes` | `tests/test_history_chart.py::test_s115_2_view_a_draws_reads_sessions_and_pauses_on_their_lanes` |
| `tests/test_history_chart.py::test_s115_2_an_unended_session_runs_to_the_newest_tick_and_one_with_no_log_is_a_mark` | `tests/test_history_chart.py::test_s115_2_an_unended_session_runs_to_the_newest_tick_and_one_with_no_log_is_a_mark` |
| `tests/test_history_chart.py::test_s115_2_marks_outside_the_window_are_left_out_and_the_rest_clipped` | `tests/test_history_chart.py::test_s115_2_marks_outside_the_window_are_left_out_and_the_rest_clipped` |
| `tests/test_history_chart.py::test_s115_3_every_mark_carries_a_title_with_its_times_and_outcome` | `tests/test_history_chart.py::test_s115_3_every_mark_carries_a_title_with_its_times_and_outcome` |
| `tests/test_history_chart.py::test_s115_4_a_marks_fill_is_its_state_never_its_item_kind` | `tests/test_history_chart.py::test_s115_4_a_marks_fill_is_its_state_never_its_item_kind` |
| `tests/test_history_chart.py::test_s115_4_light_and_dark_palettes_and_a_legend_of_five_states` | `tests/test_history_chart.py::test_s115_4_light_and_dark_palettes_and_a_legend_of_five_states` |
| `tests/test_history_chart.py::test_s115_5_the_axis_is_local_named_and_steps_by_the_span` | `tests/test_history_chart.py::test_s115_5_the_axis_is_local_named_and_steps_by_the_span` |
| `tests/test_history_chart.py::test_s115_6_shares_sum_to_100_counting_an_overlap_once_by_precedence` | `tests/test_history_chart.py::test_s115_6_shares_sum_to_100_counting_an_overlap_once_by_precedence` |
| `tests/test_history_chart.py::test_s116_8_a_tick_that_launched_several_draws_and_counts_each_session_once` | `tests/test_history_chart.py::test_s116_8_a_tick_that_launched_several_draws_and_counts_each_session_once` |
| `tests/test_history_chart.py::test_s116_8_each_session_bar_a_tick_started_shows_above_the_longer_ones` | `tests/test_history_chart.py::test_s116_8_each_session_bar_a_tick_started_shows_above_the_longer_ones` |
| `tests/test_history_chart.py::test_s115_6_percents_round_to_a_whole_100` | `tests/test_history_chart.py::test_s115_6_percents_round_to_a_whole_100` |
| `tests/test_history_chart.py::test_s115_7_fleet_draws_a_row_per_gate_and_a_stopped_one_reads_stopped` | `tests/test_history_chart.py::test_s115_7_fleet_draws_a_row_per_gate_and_a_stopped_one_reads_stopped` |
| `tests/test_history_chart.py::test_s115_7_a_loaded_gate_has_no_stopped_time` | `tests/test_history_chart.py::test_s115_7_a_loaded_gate_has_no_stopped_time` |
| `tests/test_history_chart.py::test_s115_8_over_two_days_a_cell_per_hour_filled_by_its_busy_share` | `tests/test_history_chart.py::test_s115_8_over_two_days_a_cell_per_hour_filled_by_its_busy_share` |
| `tests/test_history_chart.py::test_s115_5_a_window_across_a_change_of_the_clock_keeps_each_times_offset` | `tests/test_history_chart.py::test_s115_5_a_window_across_a_change_of_the_clock_keeps_each_times_offset` |
| `tests/test_history_chart.py::test_s115_5_the_cli_charts_in_the_hosts_zone_at_each_instant` | `tests/test_history_chart.py::test_s115_5_the_cli_charts_in_the_hosts_zone_at_each_instant` |
| `tests/test_history_chart.py::test_s115_5_an_hour_the_clock_repeats_is_labelled_once_and_one_it_skips_moves_on` | `tests/test_history_chart.py::test_s115_5_an_hour_the_clock_repeats_is_labelled_once_and_one_it_skips_moves_on` |
| `tests/test_history_chart.py::test_s115_5_after_a_half_hour_change_of_the_clock_the_labels_stay_on_whole_hours` | `tests/test_history_chart.py::test_s115_5_after_a_half_hour_change_of_the_clock_the_labels_stay_on_whole_hours` |
| `tests/test_history_follow.py::test_s138_7_follow_prints_the_history_then_each_new_tick_and_session_end_once` | `tests/test_history_follow.py::test_s138_7_follow_prints_the_history_then_each_new_tick_and_session_end_once` |
| `tests/test_history_follow.py::test_s138_7_follow_waits_for_a_journal_that_does_not_exist_yet` | `tests/test_history_follow.py::test_s138_7_follow_waits_for_a_journal_that_does_not_exist_yet` |
| `tests/test_history_follow.py::test_s138_7_sigint_stops_it_with_exit_0` | `tests/test_history_follow.py::test_s138_7_sigint_stops_it_with_exit_0` |
| `tests/test_history_follow.py::test_s138_7_json_prints_one_object_per_line` | `tests/test_history_follow.py::test_s138_7_json_prints_one_object_per_line` |
| `tests/test_history_follow.py::test_s138_7_fleet_starts_each_line_with_its_repo` | `tests/test_history_follow.py::test_s138_7_fleet_starts_each_line_with_its_repo` |
| `tests/test_history_follow.py::test_s138_7_fleet_with_no_gate_job_fails_instead_of_following_nothing` | `tests/test_history_follow.py::test_s138_7_fleet_with_no_gate_job_fails_instead_of_following_nothing` |
| `tests/test_history_follow.py::test_s138_7_a_malformed_line_while_following_fails_naming_it` | `tests/test_history_follow.py::test_s138_7_a_malformed_line_while_following_fails_naming_it` |
| `tests/test_history_follow.py::test_s138_8_follow_refuses_chart_waits_and_until_naming_both` | `tests/test_history_follow.py::test_s138_8_follow_refuses_chart_waits_and_until_naming_both` |
| `tests/test_history_follow.py::test_s138_9_history_prints_utc_and_json_keeps_the_offset` | `tests/test_history_follow.py::test_s138_9_history_prints_utc_and_json_keeps_the_offset` |
| `tests/test_history_follow.py::test_s138_9_waits_prints_utc` | `tests/test_history_follow.py::test_s138_9_waits_prints_utc` |
| `tests/test_history_follow.py::test_s138_9_since_reads_today_and_a_date_as_utc_midnight_and_the_chart_as_local` | `tests/test_history_follow.py::test_s138_9_since_reads_today_and_a_date_as_utc_midnight_and_the_chart_as_local` |
| `tests/test_history_follow.py::test_s138_9_the_chart_keeps_the_local_midnight` | `tests/test_history_follow.py::test_s138_9_the_chart_keeps_the_local_midnight` |
| `tests/test_history_no_data.py::test_s115_12_before_the_first_tick_and_a_gap_over_an_hour_are_no_data` | `tests/test_history_no_data.py::test_s115_12_before_the_first_tick_and_a_gap_over_an_hour_are_no_data` |
| `tests/test_history_no_data.py::test_s115_12_no_data_is_never_idle_and_a_journal_that_covers_the_gap_wins` | `tests/test_history_no_data.py::test_s115_12_no_data_is_never_idle_and_a_journal_that_covers_the_gap_wins` |
| `tests/test_history_no_data.py::test_s115_12_view_a_draws_no_data_as_a_dashed_outline_on_each_lane` | `tests/test_history_no_data.py::test_s115_12_view_a_draws_no_data_as_a_dashed_outline_on_each_lane` |
| `tests/test_history_no_data.py::test_s115_12_view_b_draws_no_data_and_a_stopped_gate_keeps_its_hatch` | `tests/test_history_no_data.py::test_s115_12_view_b_draws_no_data_and_a_stopped_gate_keeps_its_hatch` |
| `tests/test_history_no_data.py::test_s115_12_view_c_draws_an_hour_no_journal_covers_as_no_data` | `tests/test_history_no_data.py::test_s115_12_view_c_draws_an_hour_no_journal_covers_as_no_data` |
| `tests/test_history_no_data.py::test_s115_13_the_shares_sum_to_100_over_the_journalled_span_and_the_line_names_it` | `tests/test_history_no_data.py::test_s115_13_the_shares_sum_to_100_over_the_journalled_span_and_the_line_names_it` |
| `tests/test_history_no_data.py::test_s115_13_a_gap_inside_the_span_counts_in_no_share` | `tests/test_history_no_data.py::test_s115_13_a_gap_inside_the_span_counts_in_no_share` |
| `tests/test_history_no_data.py::test_s115_13_a_gate_with_no_journal_in_the_window_says_so` | `tests/test_history_no_data.py::test_s115_13_a_gate_with_no_journal_in_the_window_says_so` |
| `tests/test_history_no_data.py::test_s115_14_view_b_draws_a_quick_no_op_tick_at_a_third_of_the_opacity` | `tests/test_history_no_data.py::test_s115_14_view_b_draws_a_quick_no_op_tick_at_a_third_of_the_opacity` |
| `tests/test_history_no_data.py::test_s115_14_view_b_names_its_row_end_shares_in_words` | `tests/test_history_no_data.py::test_s115_14_view_b_names_its_row_end_shares_in_words` |
| `tests/test_history_no_data.py::test_s115_14_a_mark_in_one_minute_names_one_time` | `tests/test_history_no_data.py::test_s115_14_a_mark_in_one_minute_names_one_time` |
| `tests/test_history_pauses.py::test_s115_9_a_github_limit_pause_journals_its_start_and_its_lift` | `tests/test_s173_run_files.py::test_a_host_pause_is_journalled_once_as_it_starts_and_once_as_it_lifts` |
| `tests/test_history_pauses.py::test_s115_9_a_pause_that_starts_and_lifts_between_ticks_is_journalled` | `tests/test_s173_run_files.py::test_a_host_pause_is_journalled_once_as_it_starts_and_once_as_it_lifts` |
| `tests/test_history_pauses.py::test_s115_9_a_disk_pause_journals_its_start_and_its_lift_with_no_bucket` | `tests/test_s173_run_files.py::test_a_host_pause_is_journalled_once_as_it_starts_and_once_as_it_lifts` |
| `tests/test_history_pauses.py::test_s115_9_lines_older_than_30_days_are_dropped` | `tests/test_history_pauses.py::test_s115_9_lines_older_than_30_days_are_dropped` |
| `tests/test_history_pauses.py::test_s115_9_gates_writing_at_once_lose_no_line` | `tests/test_history_pauses.py::test_s115_9_gates_writing_at_once_lose_no_line` |
| `tests/test_history_pauses.py::test_s115_9_a_malformed_line_fails_naming_it` | `tests/test_history_pauses.py::test_s115_9_a_malformed_line_fails_naming_it` |
| `tests/test_history_pauses.py::test_s115_10_a_pause_holds_a_gate_by_cause_bucket_and_owner` | `tests/test_history_pauses.py::test_s115_10_a_pause_holds_a_gate_by_cause_bucket_and_owner` |
| `tests/test_history_pauses.py::test_s115_10_a_journalled_pause_is_a_mark_on_the_pause_lane_an_unlifted_one_to_now` | `tests/test_history_pauses.py::test_s115_10_a_journalled_pause_is_a_mark_on_the_pause_lane_an_unlifted_one_to_now` |
| `tests/test_history_pauses.py::test_s115_10_a_pause_over_a_paused_tick_counts_once_in_the_paused_share` | `tests/test_history_pauses.py::test_s115_10_a_pause_over_a_paused_tick_counts_once_in_the_paused_share` |
| `tests/test_history_pauses.py::test_s115_10_a_pause_counts_in_the_fleet_rows_and_the_heatmap_totals` | `tests/test_history_pauses.py::test_s115_10_a_pause_counts_in_the_fleet_rows_and_the_heatmap_totals` |
| `tests/test_history_pauses.py::test_s115_10_history_chart_draws_the_pauses_that_hold_the_gate_and_not_another_owners` | `tests/test_history_pauses.py::test_s115_10_history_chart_draws_the_pauses_that_hold_the_gate_and_not_another_owners` |
| `tests/test_history_pauses.py::test_s115_11_the_text_view_prints_each_pause_line_in_time_order` | `tests/test_history_pauses.py::test_s115_11_the_text_view_prints_each_pause_line_in_time_order` |
| `tests/test_history_pauses.py::test_s115_11_json_carries_the_pauses` | `tests/test_history_pauses.py::test_s115_11_json_carries_the_pauses` |
| `tests/test_history_pauses.py::test_s115_11_a_malformed_journal_fails_the_history` | `tests/test_history_pauses.py::test_s115_11_a_malformed_journal_fails_the_history` |
| `tests/test_history_session_did.py::test_s138_1_the_headless_paragraph_asks_for_a_first_line_naming_each_item_and_ends_with_s062_11` | `tests/test_history_session_did.py::test_s138_1_the_headless_paragraph_asks_for_a_first_line_naming_each_item_and_ends_with_s062_11` |
| `tests/test_history_session_did.py::test_s138_2_summary_is_the_first_line_cleaned_and_cut` | `tests/test_history_session_did.py::test_s138_2_summary_is_the_first_line_cleaned_and_cut` |
| `tests/test_history_session_did.py::test_s138_2_a_sessions_line_carries_its_last_results_first_line` | `tests/test_history_session_did.py::test_s138_2_a_sessions_line_carries_its_last_results_first_line` |
| `tests/test_history_session_did.py::test_s138_2_no_result_or_an_empty_text_is_a_null_summary` | `tests/test_history_session_did.py::test_s138_2_no_result_or_an_empty_text_is_a_null_summary` |
| `tests/test_history_session_did.py::test_s138_2_a_result_that_is_not_a_string_is_the_ticks_history_error` | `tests/test_history_session_did.py::test_s138_2_a_result_that_is_not_a_string_is_the_ticks_history_error` |
| `tests/test_history_session_did.py::test_s138_3_the_writes_a_command_runs_on_the_gates_repo` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_history_session_did.py::test_s138_3_touched_is_the_successful_writes_numbers_and_the_created_urls_ascending` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_history_session_did.py::test_s138_3_a_failed_call_a_read_and_another_repo_add_none` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_history_session_did.py::test_s138_3_touched_is_empty_with_no_write_and_null_with_no_log` | `tests/test_history_session_did.py::test_s138_3_touched_is_empty_with_no_write_and_null_with_no_log` |
| `tests/test_history_session_did.py::test_s138_3_a_malformed_tool_result_fails_naming_the_log` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_history_session_did.py::test_s138_3_a_gate_tick_records_its_repos_touched_numbers` | `tests/test_s173_run_journal.py::test_a_sessions_end_is_read_once_from_its_log_and_counted_from_its_own_start` |
| `tests/test_history_session_did.py::test_s138_4_a_line_without_summary_and_touched_reads_as_both_null` | `tests/test_history_session_did.py::test_s138_4_a_line_without_summary_and_touched_reads_as_both_null` |
| `tests/test_history_session_did.py::test_s138_4_a_line_with_only_one_of_them_or_a_wrong_type_fails_naming_it` | `tests/test_history_session_did.py::test_s138_4_a_line_with_only_one_of_them_or_a_wrong_type_fails_naming_it` |
| `tests/test_history_session_did.py::test_s138_5_history_ends_a_session_with_its_summary_and_the_numbers_it_wasnt_handed` | `tests/test_history_session_did.py::test_s138_5_history_ends_a_session_with_its_summary_and_the_numbers_it_wasnt_handed` |
| `tests/test_history_session_did.py::test_s138_5_a_session_with_no_summary_and_nothing_more_touched_reads_as_before` | `tests/test_history_session_did.py::test_s138_5_a_session_with_no_summary_and_nothing_more_touched_reads_as_before` |
| `tests/test_history_session_did.py::test_s138_6_a_launch_of_several_sessions_prints_a_line_each_and_json_gives_session_ends` | `tests/test_history_session_did.py::test_s138_6_a_launch_of_several_sessions_prints_a_line_each_and_json_gives_session_ends` |
| `tests/test_history_session_did.py::test_s138_6_a_tick_that_launched_nothing_has_no_session_ends` | `tests/test_history_session_did.py::test_s138_6_a_tick_that_launched_nothing_has_no_session_ends` |
| `tests/test_history_waits.py::test_s136_8_percentiles_are_nearest_rank` | `tests/test_history_waits.py::test_s136_8_percentiles_are_nearest_rank` |
| `tests/test_history_waits.py::test_s136_8_waits_prints_the_summary_then_each_wait_in_time_order` | `tests/test_history_waits.py::test_s136_8_waits_prints_the_summary_then_each_wait_in_time_order` |
| `tests/test_history_waits.py::test_s136_8_with_no_wait_it_says_so_and_the_sessions_part_follows` | `tests/test_history_waits.py::test_s136_8_with_no_wait_it_says_so_and_the_sessions_part_follows` |
| `tests/test_history_waits.py::test_s136_9_each_session_runs_launched_to_ended_an_unended_one_to_the_newest_tick` | `tests/test_history_waits.py::test_s136_9_each_session_runs_launched_to_ended_an_unended_one_to_the_newest_tick` |
| `tests/test_history_waits.py::test_s136_9_the_time_at_each_count_is_clipped_to_the_window_and_the_journalled_span` | `tests/test_history_waits.py::test_s136_9_the_time_at_each_count_is_clipped_to_the_window_and_the_journalled_span` |
| `tests/test_history_waits.py::test_s136_9_the_cli_prints_the_sessions_at_once_from_sessions_jsonl` | `tests/test_history_waits.py::test_s136_9_the_cli_prints_the_sessions_at_once_from_sessions_jsonl` |
| `tests/test_history_waits.py::test_s136_10_until_takes_the_forms_of_since_naming_itself` | `tests/test_history_waits.py::test_s136_10_until_takes_the_forms_of_since_naming_itself` |
| `tests/test_history_waits.py::test_s136_10_until_limits_the_tick_lines_and_defaults_to_now` | `tests/test_history_waits.py::test_s136_10_until_limits_the_tick_lines_and_defaults_to_now` |
| `tests/test_history_waits.py::test_s136_10_until_bounds_the_waits_too` | `tests/test_history_waits.py::test_s136_10_until_bounds_the_waits_too` |
| `tests/test_history_waits.py::test_s136_10_an_until_not_after_since_is_refused_naming_both` | `tests/test_history_waits.py::test_s136_10_an_until_not_after_since_is_refused_naming_both` |
| `tests/test_history_waits.py::test_s136_10_until_or_waits_with_chart_is_refused` | `tests/test_history_waits.py::test_s136_10_until_or_waits_with_chart_is_refused` |
| `tests/test_history_waits.py::test_s136_11_json_is_one_object_of_the_named_keys` | `tests/test_history_waits.py::test_s136_11_json_is_one_object_of_the_named_keys` |
| `tests/test_history_waits.py::test_s136_11_json_with_no_wait_has_null_percentiles` | `tests/test_history_waits.py::test_s136_11_json_with_no_wait_has_null_percentiles` |
| `tests/test_history_waits.py::test_s136_11_fleet_reads_every_gate_job_one_entry_each` | `tests/test_history_waits.py::test_s136_11_fleet_reads_every_gate_job_one_entry_each` |
| `tests/test_history_waits.py::test_s136_12_ship_watch_names_waits_until_and_what_g1s_check_reads` | `tests/test_history_waits.py::test_s136_12_ship_watch_names_waits_until_and_what_g1s_check_reads` |

## Lost fixes

The commits that added a feature (#1966, #2026, #2544, #2587, #2589, #2639, #2663) and #3393, the
gate records' lift, fixed nothing of their own; their tests are cases above.

| Fix | Held by |
|---|---|
| #1972, a launch's line named no item its findings listed (670d9f4b0) | `tests/test_history.py::test_s113_6_a_launch_line_names_the_numbers_of_its_findings`, `tests/test_history.py::test_s113_6_a_launch_on_a_numbered_subject_names_its_number_once` |
| #2030, each time of the chart at its own offset (fc02a246b) | `tests/test_history_chart.py::test_s115_5_a_window_across_a_change_of_the_clock_keeps_each_times_offset`, `tests/test_history_chart.py::test_s115_5_the_cli_charts_in_the_hosts_zone_at_each_instant` |
| #2031, an hour the clock repeats labelled twice (e6536971a) | `tests/test_history_chart.py::test_s115_5_an_hour_the_clock_repeats_is_labelled_once_and_one_it_skips_moves_on`, `tests/test_history_chart.py::test_s115_5_after_a_half_hour_change_of_the_clock_the_labels_stay_on_whole_hours` |
| #2049, a span with no journal drawn as idle (9bce51304) | `tests/test_history_no_data.py::test_s115_12_before_the_first_tick_and_a_gap_over_an_hour_are_no_data`, `tests/test_history_no_data.py::test_s115_12_no_data_is_never_idle_and_a_journal_that_covers_the_gap_wins` |
| #2050, a pause that starts and lifts between ticks left no trace (f510c0915) | `tests/test_s173_run_files.py::test_a_host_pause_is_journalled_once_as_it_starts_and_once_as_it_lifts`, `tests/test_history_pauses.py::test_s115_11_the_text_view_prints_each_pause_line_in_time_order` |
| #2116, a session's seconds read from its last turn (3e5b9e622) | `tests/test_history.py::test_s113_3_a_multi_turn_sessions_seconds_are_its_wall_clock_span` |
| #2340, one end for a tick that started several sessions (5e9a2593c) | `tests/test_history.py::test_s113_3_each_session_a_launch_tick_started_gets_its_end_once`, `tests/test_history_session_did.py::test_s138_6_a_launch_of_several_sessions_prints_a_line_each_and_json_gives_session_ends` |
| #2361, the chart drew one session of several and counted one twice (57ca91e43) | `tests/test_history_chart.py::test_s116_8_a_tick_that_launched_several_draws_and_counts_each_session_once`, `tests/test_history_chart.py::test_s116_8_each_session_bar_a_tick_started_shows_above_the_longer_ones` |
| #2484, how a session ended and why a tick checked (73d324f34) | `tests/test_gate_journal_why.py::test_s113_1_a_line_written_before_why_reads_as_before`, `tests/test_gate_journal_why.py::test_s113_3_a_session_line_written_before_end_reads_its_subtype` |
| #2492, a launch preflight's pause under its own cause (bbe8945b6) | `src/shipmill/domain/gate/host_pauses.py` PAUSE_CAUSES |
| #2668, a network end, and Claude's 403 as auth (6e0760c00) | `src/shipmill/domain/gate/host_pauses.py` PAUSE_CAUSES |
| #2954, a limit end's unpushed worktrees on its line (157c059a7) | `tests/test_gate_limit_end_report.py::test_s157_5_history_prints_a_limit_ends_unpushed_worktrees_on_its_end_line` |
| #3348, a test read this host's own pauses | `tests/test_history.py::test_s113_6_history_prints_a_line_per_tick_with_the_sessions_end` |
| #2861, a RUNNING line on every tick of one session, open until this move | `tests/test_s169_history_states.py::test_2861_consecutive_running_ticks_of_one_session_are_one_line_and_json_keeps_each`, `tests/test_s169_history_states.py::test_2861_a_run_ends_at_another_session_another_tick_and_where_the_log_stops_growing`, `tests/test_s169_history_states.py::test_2861_running_ticks_that_name_no_one_session_stay_a_line_each` |
