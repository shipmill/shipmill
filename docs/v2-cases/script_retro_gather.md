# `script retro gather`

Moved in spec 169's slice 13 (S-169-24); `goals report` runs the same `read` ([goals_report.md](goals_report.md)).
`findings`, `proposal` and `dedupe` moved in slice 14, their cases in [script_retro_findings.md](script_retro_findings.md),
[script_retro_proposal.md](script_retro_proposal.md) and [script_retro_dedupe.md](script_retro_dedupe.md)

## Cases

| Old test | Held by |
|---|---|
| `tests/test_retro.py::test_refused_and_reworked_pulls_are_the_windows` | `tests/test_retro_gather.py::test_refused_and_reworked_pulls_are_the_windows` |
| `tests/test_retro.py::test_the_windows_compare_measure_by_measure` | `tests/test_retro_gather.py::test_the_windows_compare_measure_by_measure` |
| `tests/test_retro.py::test_s027_7_no_direction_reports_false_and_exits_0` | `tests/test_retro_gather.py::test_s027_7_no_direction_reports_false` |
| `tests/test_retro.py::test_s027_7_without_goals_the_output_has_no_goals_key` | `tests/test_retro_gather.py::test_s169_24_gather_prints_the_weeks_the_pulls_and_null_for_a_report_not_asked_for` |
| `tests/test_retro.py::test_s027_7_a_checkout_without_origin_head_exits_2` | `tests/test_retro_gather.py::test_s027_7_a_checkout_without_origin_head_is_refused_naming_the_fix` |
| `tests/test_retro.py::test_s027_7_a_checkout_behind_origin_head_gathers_origin_heads_files` | `tests/test_retro_gather.py::test_s027_7_a_checkout_behind_origin_head_gathers_origin_heads_files` |
| `tests/test_retro.py::test_s027_7_a_direction_shipmill_refuses_exits_2` | `tests/test_retro_gather.py::test_s027_7_a_direction_that_breaks_a_rule_is_refused_naming_the_check` |
| `tests/test_retro.py::test_a_components_retro_reads_its_own_goals_so_an_unreadable_home_never_stops_it` | `tests/test_retro_gather.py::test_a_components_retro_reads_its_own_goals_so_an_unreadable_home_never_stops_it` |
| `tests/test_retro.py::test_s027_8_work_counts_under_the_goals_its_trusted_verdict_spec_or_plan_names` | `tests/test_retro_gather.py::test_s027_8_work_counts_under_the_goals_its_trusted_verdict_spec_or_plan_names` |
| `tests/test_retro.py::test_s027_8_a_plan_is_read_as_the_gate_reads_it` | `tests/test_retro_gather.py::test_s027_8_a_plan_is_read_as_the_gate_reads_it` |
| `tests/test_retro.py::test_a_plan_serving_quality_bar_ids_counts_as_the_quality_bar` | `tests/test_retro_gather.py::test_a_plan_serving_quality_bar_ids_counts_as_the_quality_bar` |
| `tests/test_retro.py::test_s027_9_status_compares_in_the_metrics_unit` | `tests/test_retro_gather.py::test_s027_9_status_compares_in_the_metrics_unit` |
| `tests/test_retro.py::test_s027_9_met_weeks_counts_back_and_asks_only_while_a_goal_is_met` | `tests/test_retro_gather.py::test_s027_9_met_weeks_counts_back_and_asks_only_while_a_goal_is_met` |
| `tests/test_retro.py::test_s027_9_no_measure_runs_no_extra_week_and_a_measure_does` | `tests/test_retro_gather.py::test_s027_9_no_measure_runs_no_extra_week_and_a_measure_does` |
| `tests/test_retro.py::test_s027_10_a_goal_unserved_for_the_weeks_is_stalled_unless_it_is_new` | `tests/test_retro_gather.py::test_s027_10_a_goal_unserved_for_the_weeks_is_stalled_unless_it_is_new` |
| `tests/test_retro.py::test_s027_11_off_direction_verdicts_and_unlinked_agent_pulls` | `tests/test_retro_gather.py::test_s027_11_off_direction_verdicts_and_unlinked_agent_pulls` |
| `tests/test_retro.py::test_s027_12_the_weekly_retro_reports_goals_and_proposes_but_never_edits_the_direction` | `tests/test_retro_gather.py::test_s027_12_the_weekly_retro_reports_goals_and_proposes_but_never_edits_the_direction` |
| `tests/test_retro.py::test_s066_8_metric_measures_maps_each_registry_metric_and_reads_metrics_py_json` | `tests/test_retro_gather.py::test_s066_8_each_registry_metric_names_its_measure_and_reads_metrics_numbers` |
| `tests/test_retro.py::test_s078_7_metric_measures_maps_each_quality_metric_and_setup_offers_it` | `tests/test_retro_gather.py::test_s078_7_each_quality_metric_names_its_measure_and_setup_offers_it` |
| `tests/test_retro.py::test_s109_9_metric_measures_maps_each_decided_metric_to_its_measures_value` | `tests/test_retro_gather.py::test_s109_9_each_decided_metric_names_its_measures_value` |
| `tests/test_retro.py::test_s109_10_setup_offers_both_decided_metrics_and_ship_watch_names_both_measures` | `tests/test_retro_gather.py::test_s109_10_setup_offers_both_decided_metrics_and_ship_watch_names_both_measures` |
| `tests/test_retro.py::test_s066_9_a_missed_lead_time_goal_names_the_stage_that_grew_most` | `tests/test_retro_gather.py::test_s066_9_a_missed_lead_time_goal_names_the_stage_that_grew_most` |
| `tests/test_retro.py::test_s066_10_grew_most_skips_missing_stages_ties_to_the_earlier_and_is_null_when_none_compares` | `tests/test_retro_gather.py::test_s066_10_grew_most_skips_missing_stages_ties_to_the_earlier_and_names_none_when_none_compares` |
| `tests/test_retro.py::test_s066_10_grew_most_is_absent_unless_a_lead_time_goal_is_missed` | `tests/test_retro_gather.py::test_s066_10_grew_most_is_null_unless_a_lead_time_goal_is_missed` |
| `tests/test_retro.py::test_s066_11_the_retro_and_setup_skills_name_the_grew_most_line_and_the_stage_metrics` | `tests/test_retro_gather.py::test_s066_11_the_retro_and_setup_skills_name_the_grew_most_line_and_the_stage_metrics` |
| `tests/test_retro.py::test_s030_18_gather_counts_each_zones_markers_in_the_window` | `tests/test_retro_gather.py::test_s030_18_gather_counts_each_zones_markers_in_the_window` |
| `tests/test_retro.py::test_s067_10_gather_counts_accepted_spec_in_its_own_row_not_in_scope` | `tests/test_retro_gather.py::test_s067_10_gather_counts_accepted_spec_in_its_own_row_not_in_scope` |
| `tests/test_retro.py::test_s030_18_gather_reads_the_levels_from_the_checkouts_config` | `tests/test_retro_gather.py::test_s030_18_gather_reads_the_levels_from_the_checkouts_config` |
| `tests/test_retro.py::test_s030_18_proposals_raise_at_vetoes_and_lower_on_the_rate` | `tests/test_retro_gather.py::test_s030_18_proposals_raise_at_vetoes_and_lower_on_the_rate` |
| `tests/test_retro.py::test_s058_1_ask_to_notify_at_the_rate_over_the_minimum_sample` | `tests/test_retro_gather.py::test_s058_1_ask_to_notify_at_the_rate_over_the_minimum_sample` |
| `tests/test_retro.py::test_s058_3_never_below_a_floor_and_never_notify_to_act` | `tests/test_retro_gather.py::test_s058_3_never_below_a_floor_and_never_notify_to_act` |
| `tests/test_retro.py::test_s030_18_a_question_without_answer_reads_the_first_answer_after_it` | `tests/test_retro_gather.py::test_s030_18_a_question_without_answer_reads_the_first_answer_after_it` |
| `tests/test_retro.py::test_s030_18_an_explicit_answer_on_the_zone_line_wins_over_the_thread` | `tests/test_retro_gather.py::test_s030_18_an_explicit_answer_on_the_zone_line_wins_over_the_thread` |
| `tests/test_retro.py::test_s030_18_gather_reads_a_relay_only_for_the_role_flags_maintainer` | `tests/test_retro_gather.py::test_s030_18_gather_reads_a_relay_only_for_the_role_flags_maintainer` |
| `tests/test_retro.py::test_s030_18_the_relay_and_agent_marker_patterns_are_triage_states` | struck: it compared the script's names with the triage read's; both import the one codec in `domain` now |
| `tests/test_retro.py::test_s058_2_an_unanswered_question_is_left_out_and_an_unreadable_one_is_answered` | `tests/test_retro_gather.py::test_s058_2_an_unanswered_question_is_left_out_and_an_unreadable_one_is_answered` |
| `tests/test_retro.py::test_s058_4_the_new_flags_default_and_refuse_values_out_of_range` | `tests/test_retro_gather.py::test_s058_4_the_flags_defaults`, `tests/test_retro_gather.py::test_s058_4_a_flag_out_of_range_is_refused_before_any_read` |
| `tests/test_retro.py::test_s058_5_each_zone_reports_its_answered_questions_and_rate` | `tests/test_retro_gather.py::test_s058_5_each_zone_reports_its_answered_questions_and_rate` |
| `tests/test_retro.py::test_s058_6_questions_with_no_zone_line_are_counted_apart_and_in_all` | `tests/test_retro_gather.py::test_s058_6_questions_with_no_zone_line_are_counted_apart_and_in_all` |
| `tests/test_retro.py::test_s058_7_a_decided_issue_reopened_within_the_days_is_reverted_unless_vetoed` | `tests/test_retro_gather.py::test_s058_7_a_decided_issue_reopened_within_the_days_is_reverted_unless_vetoed` |
| `tests/test_retro.py::test_s058_8_a_merged_pull_request_reverted_by_another_merged_one` | `tests/test_retro_gather.py::test_s058_8_a_merged_pull_request_reverted_by_another_merged_one` |
| `tests/test_retro.py::test_s058_9_a_decided_marker_is_held_once_the_days_pass_and_counted_nowhere_before` | `tests/test_retro_gather.py::test_s058_9_a_decided_marker_is_held_once_the_days_pass_and_counted_nowhere_before` |
| `tests/test_retro.py::test_s058_10_reverted_items_propose_nothing_and_raise_at_reads_vetoes_alone` | `tests/test_retro_gather.py::test_s058_10_reverted_items_propose_nothing_and_raise_at_reads_vetoes_alone` |
| `tests/test_retro.py::test_s058_11_the_weekly_retro_and_the_usage_name_the_rate_and_the_outcomes` | `tests/test_retro_gather.py::test_s058_11_the_weekly_retro_and_the_usage_name_the_rate_and_the_outcomes` |
| `tests/test_retro.py::test_s075_8_gather_reviews_counts_the_bots_records_of_the_window` | `tests/test_retro_gather.py::test_s075_8_gather_reviews_counts_the_bots_records_of_the_window` |
| `tests/test_retro.py::test_s075_8_no_findings_line_is_no_data_and_without_reviews_nothing_is_read` | `tests/test_retro_gather.py::test_s075_8_no_findings_line_is_no_data`, `tests/test_retro_gather.py::test_s169_24_gather_prints_the_weeks_the_pulls_and_null_for_a_report_not_asked_for` |
| `tests/test_retro.py::test_s075_8_a_pull_with_more_reviews_than_its_page_reads_the_older_ones_alone` | `tests/test_retro_gather.py::test_s075_8_a_pull_with_more_reviews_than_its_page_reads_the_older_ones_alone` |
| `tests/test_retro.py::test_s075_8_reviews_needs_a_bot_login` | `tests/test_retro_gather.py::test_s058_4_a_flag_out_of_range_is_refused_before_any_read` |
| `tests/test_retro.py::test_s112_1_this_week_runs_from_a_utc_midnight_and_each_earlier_week_ends_where_the_later_starts` | `tests/test_retro_gather.py::test_s112_1_this_week_runs_from_a_utc_midnight_and_each_earlier_week_ends_where_the_later_starts` |
| `tests/test_retro.py::test_s112_3_a_closed_week_runs_metrics_once_and_the_next_gather_reads_its_file` | `tests/test_retro_gather.py::test_s112_3_a_closed_week_is_measured_once_and_the_next_gather_reads_its_file` |
| `tests/test_retro.py::test_s112_4_the_key_changes_with_the_repo_bounds_arguments_and_metrics_content` | `tests/test_retro_gather.py::test_s112_4_the_key_changes_with_the_repo_bounds_arguments_and_the_codes_digest` |
| `tests/test_retro.py::test_s112_5_the_open_week_and_one_ended_under_an_hour_ago_always_run_and_are_never_written` | `tests/test_retro_gather.py::test_s112_5_the_open_week_and_one_ended_under_an_hour_ago_are_always_measured_and_never_written` |
| `tests/test_retro.py::test_s112_6_a_malformed_cache_file_exits_2_naming_it` | `tests/test_retro_gather.py::test_s112_6_a_malformed_cache_file_is_refused_naming_it` |
| `tests/test_retro.py::test_s112_7_a_gather_prunes_weeks_ended_over_60_days_ago_and_keeps_nothing_outside_git` | `tests/test_retro_gather.py::test_s112_7_a_gather_prunes_weeks_ended_over_60_days_ago_and_keeps_nothing_outside_git` |
| `tests/test_retro.py::test_s112_8_a_second_gather_waits_for_the_host_lock_and_runs_once_the_first_exits` | `tests/test_retro_gather.py::test_s112_8_a_second_gather_waits_for_the_host_lock_and_runs_once_the_first_exits` |
| `tests/test_retro.py::test_s112_8_retro_gather_takes_the_host_lock_before_any_read` | `tests/test_retro_gather.py::test_s112_8_each_command_takes_the_host_lock_before_any_read` |
| `tests/test_retro.py::test_s112_8_after_10_minutes_waiting_a_gather_exits_2_naming_the_holder` | `tests/test_retro_gather.py::test_s112_8_after_10_minutes_waiting_a_gather_is_refused_naming_the_holder` |
| `tests/test_retro.py::test_s112_9_a_killed_holder_frees_the_lock_at_once` | `tests/test_retro_gather.py::test_s112_9_a_killed_holder_frees_the_lock_at_once` |
| `tests/test_retro.py::test_s112_8_a_holder_that_hasnt_named_itself_is_said_so` | `tests/test_retro_gather.py::test_s112_8_a_holder_that_hasnt_named_itself_is_said_so` |
| `tests/test_ship_watch_scripts_in_package.py::test_s148_9_retro_runs_the_metrics_command_and_its_key_hashes_the_files_it_works_in` | `tests/test_retro_gather.py::test_s112_4_the_key_hashes_the_files_the_measures_are_worked_out_in` |
| `tests/test_ship_watch_scripts_in_package.py::test_s148_9_retro_runs_metrics_where_shipmill_is_only_on_the_guards_path` | struck: the weeks' measures are read in the same process, by the `read` of `script metrics`; there is no child to start or to fail |
| `tests/test_ship_watch_scripts_in_package.py::test_s169_23_a_failed_metrics_window_names_the_commands_refusal` | struck: the weeks' measures are read in the same process, by the `read` of `script metrics`; there is no child to start or to fail |
| `tests/test_pinned_release.py::test_s031_4_retro_and_intake_run_the_pinned_cli_too` | struck: `state intake` reads the direction and the goal report in process, with no pinned CLI |
| `tests/test_intake_goal_report.py::test_the_reader_runs_ship_watchs_retro` | `tests/test_state_intake.py::test_s169_26_a_report_of_no_direction_is_a_refusal` |
| `tests/test_intake_goal_report.py::test_the_default_reader_runs_the_retro_module` | `tests/test_state_intake.py::test_s169_26_triages_room_and_the_goals_report_are_read_only_for_the_goals_triggers` |

## Lost fixes

| Fix | Held by |
|---|---|
| #3299, an author whose association reads NONE or CONTRIBUTOR trusted by write access (D-223) | `tests/test_retro_gather.py::test_s169_24_a_verdicts_author_is_trusted_by_write_access` |
| #3415, an empty reason where a child command refuses on stdout; open until this move for intake's report reader | `tests/test_state_intake.py::test_s169_26_a_report_of_no_direction_is_a_refusal` |
| #2828, every `gh` call on the one path, at the report's priority (spec 155) | `tests/test_s166_forge_spawns.py::test_s166_28_no_gh_subprocess_outside_gh_call_and_the_named_exceptions` |
| #3042, #3038 and #3033, a legacy spelling and a typed reply no reading covers count for nothing | `tests/test_retro_gather.py::test_s030_18_a_question_without_answer_reads_the_first_answer_after_it`, `tests/test_retro_gather.py::test_s075_8_gather_reviews_counts_the_bots_records_of_the_window`, `tests/test_s160_ast_check.py::test_s160_21_every_body_read_flows_only_into_the_codec` |
| #3013, a handled veto read as its `veto-handled` pair | `tests/test_s160_thread_markers.py::test_s160_7_the_readers_read_each_pairs_keys` |
| #3011, a rule proposal read as its pair | `tests/test_retro_findings.py::test_s077_4_proposed_lists_trusted_marked_rule_proposals_in_any_state` |
| #3004, a review record read as spec 160's opening `review` pair | `tests/test_retro_gather.py::test_s075_8_gather_reviews_counts_the_bots_records_of_the_window` |
| #2986, a verdict read as its `verdict` pair | `tests/test_retro_gather.py::test_s027_8_work_counts_under_the_goals_its_trusted_verdict_spec_or_plan_names` |
| #2982, #2980 and #2977, a question, its notes and a relay read in spec 160's grammar | `tests/test_retro_gather.py::test_s030_18_gather_counts_each_zones_markers_in_the_window`, `tests/test_retro_gather.py::test_s030_18_a_question_without_answer_reads_the_first_answer_after_it` |
| #2974, an agent's own text answers nothing | `tests/test_retro_gather.py::test_s030_18_a_question_without_answer_reads_the_first_answer_after_it` |
| #2936, a revert found by its line or its title | `tests/test_retro_gather.py::test_s058_8_a_merged_pull_request_reverted_by_another_merged_one` |
| #2865, #2863, #2849 and #2781, the skill script a guard and a shim, its logic in the package | `tests/test_ship_watch_scripts_in_package.py::test_s169_23_the_moved_scripts_hold_the_guard_and_the_command_alone`, `tests/test_retro_gather.py::test_s169_24_the_old_parser_and_the_script_table_know_neither` |
| #2737, an answered ask read once and a withdrawn question skipped | `tests/test_answered_question.py::test_2737_the_gate_reads_an_answered_ask_once`, `tests/test_answered_question.py::test_2737_live_leaves_out_each_withdrawn_question` |
| #2625, a relay naming another question than the open one skipped | `tests/test_relay_names_question.py::test_2625_the_retro_counts_the_answer_the_gate_counts` |
| #2256, the metrics' reads a few at once | `tests/test_status_json_time.py::test_2256_metrics_reads_the_releases_at_once_and_measures_the_same` |
| #2117, a read that met a transient error run once more | `tests/test_gh_call.py::test_2117_the_package_runs_a_502_read_once_more` |
| #2015, one budget per GitHub limit on a host (spec 114) | `tests/test_s166_forge_spawns.py::test_s166_28_no_gh_subprocess_outside_gh_call_and_the_named_exceptions` |
| #2010, one report at a time on a host, and GitHub's secondary limit waited out | `tests/test_retro_gather.py::test_s112_8_a_second_gather_waits_for_the_host_lock_and_runs_once_the_first_exits`, `tests/test_retro_gather.py::test_s112_9_a_killed_holder_frees_the_lock_at_once` |
| #1955, the weeks on the UTC day and a closed week's measures kept (spec 112) | `tests/test_retro_gather.py::test_s112_1_this_week_runs_from_a_utc_midnight_and_each_earlier_week_ends_where_the_later_starts`, `tests/test_retro_gather.py::test_s112_3_a_closed_week_is_measured_once_and_the_next_gather_reads_its_file`, `tests/test_retro_gather.py::test_s112_7_a_week_an_earlier_release_kept_stops_no_gather_and_goes_after_60_days` |
| #1876, the direction, the specs and the config read at origin/HEAD | `tests/test_retro_gather.py::test_s027_7_a_checkout_behind_origin_head_gathers_origin_heads_files` |
| #1860, the decided work metrics (spec 109) | `tests/test_retro_gather.py::test_s109_9_each_decided_metric_names_its_measures_value` |
| #1803, #1383, #1359 and #1280, `dedupe`, `findings` and `proposal` | `tests/test_retro_findings.py::test_a_proposal_closed_as_not_planned_reads_declined`, `tests/test_retro_findings.py::test_findings_reads_120_pull_requests_in_3_queries`, `tests/test_retro_findings.py::test_s077_9_three_open_proposals_waiting_on_an_answer_hold_back_another` |
| #1417, a component's report never reads its product home | `tests/test_retro_gather.py::test_a_components_retro_reads_its_own_goals_so_an_unreadable_home_never_stops_it` |
| #1291, the agent quality metrics (spec 078) | `tests/test_retro_gather.py::test_s078_7_each_quality_metric_names_its_measure_and_setup_offers_it` |
| #1275, the review records' second looks (spec 075) | `tests/test_retro_gather.py::test_s075_8_gather_reviews_counts_the_bots_records_of_the_window` |
| #1261 and #1222, a relayed answer read by the one relay grammar | `tests/test_retro_gather.py::test_s030_18_a_question_without_answer_reads_the_first_answer_after_it` |
| #1202 and #1116, the merge gate reads an answer as the retro does | `tests/test_relay_names_question.py::test_2625_newest_answer_at_skips_a_relay_naming_another_question` |
| #1159, a level lowered on a rate, every question counted, reverted decisions counted (spec 058) | `tests/test_retro_gather.py::test_s058_1_ask_to_notify_at_the_rate_over_the_minimum_sample`, `tests/test_retro_gather.py::test_s058_7_a_decided_issue_reopened_within_the_days_is_reverted_unless_vetoed` |
| #1153, an answer naming the option by number and text takes it | `tests/test_retro_gather.py::test_s030_18_a_question_without_answer_reads_the_first_answer_after_it` |
| #1132, the stage that grew most (spec 066) | `tests/test_retro_gather.py::test_s066_9_a_missed_lead_time_goal_names_the_stage_that_grew_most` |
| #1016, a plan's quality-bar ids | `tests/test_retro_gather.py::test_a_plan_serving_quality_bar_ids_counts_as_the_quality_bar` |
| #1004, a zoned question's answer read from its thread | `tests/test_retro_gather.py::test_s030_18_a_question_without_answer_reads_the_first_answer_after_it` |
| #616, the decisions counted per zone (spec 030) | `tests/test_retro_gather.py::test_s030_18_gather_counts_each_zones_markers_in_the_window` |
| #560, the retro ran the plugin's pinned CLI | struck: it starts no CLI any more, so there is no version to pin |
| #509, the report per goal (spec 027) | `tests/test_retro_gather.py::test_s027_8_work_counts_under_the_goals_its_trusted_verdict_spec_or_plan_names` |
| 1be305df2, an incident closed as not planned | `tests/test_metrics.py::test_change_failure_with_deployments_counts_incidents` |
| f0830df21, the retro itself | `tests/test_retro_gather.py::test_refused_and_reworked_pulls_are_the_windows`, `tests/test_retro_gather.py::test_the_windows_compare_measure_by_measure` |
