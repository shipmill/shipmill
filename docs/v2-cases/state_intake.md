# `state intake`

Moved in spec 169's slice 15 (S-169-26) to `commands/state_intake.py`. The table lists each old test that ran the
command or stood in for its run; the tests of its rules and reads call `domain` and `forge`, whose changed cases
are in `intake-read.md`. A test that still parses a JSON line per row does so through `tests/intake_out.py`, whose
`answered` and `in_process` moved there from `state/intake.py` when it went (#3585).

Before the merge the old and the new code read one recording of this repository with 15 sets of flags, as it was
and in copies with random parts changed (a time, a state, a login, a label, a text cut or doubled, a call that
failed). Every line and exit code was the same but one: a line break inside a title prints as `\n` in the text
now, so a title can't start a line of its own

## Cases

| Old test | Held by |
|---|---|
| `tests/test_accepted_plan_work.py::test_s122_5_a_plans_state_is_read_by_intake_states_rules` | `tests/test_accepted_plan_work.py::test_s122_5_a_plans_state_is_read_by_intake_states_rules` |
| `tests/test_accepted_plan_work.py::test_s122_6_a_plan_in_any_other_state_reads_as_intake_state_reads_it` | `tests/test_accepted_plan_work.py::test_s122_6_a_plan_in_any_other_state_reads_as_intake_state_reads_it` |
| `tests/test_accepted_plan_work.py::test_s122_5_a_relayed_accept_counts_for_the_bases_role_maintainer` | `tests/test_accepted_plan_work.py::test_s122_5_a_relayed_accept_counts_for_the_bases_role_maintainer` |
| `tests/test_answer.py::test_s107_4_a_plans_answers_read_as_intake_reads_them` | `tests/test_goal_plan_answer.py::test_s107_4_an_answer_is_one_marker_that_intake_reads` |
| `tests/test_cli_docs.py::test_the_cli_output_names_shipmill_through_cli_command` | `tests/test_cli_docs.py::test_the_cli_output_names_shipmill_through_cli_command` |
| `tests/test_decide_cli.py::test_s030_5_levels_json_names_every_zone_with_its_level_floor_and_source` | `tests/test_decide_cli.py::test_s030_5_levels_json_names_every_zone_with_its_level_floor_and_source` |
| `tests/test_decide_cli.py::test_s030_5_levels_read_the_working_tree_or_the_ref` | `tests/test_decide_cli.py::test_s030_5_levels_read_origin_head_or_the_ref` |
| `tests/test_decide_cli.py::test_s030_5_the_deploy_row_shows_its_most_held_back_environment` | `tests/test_decide_cli.py::test_s030_5_the_deploy_row_shows_its_most_held_back_environment` |
| `tests/test_decide_cli.py::test_s030_5_levels_text_form` | `tests/test_decide_cli.py::test_s030_5_levels_text_form` |
| `tests/test_decide_cli.py::test_s083_1_levels_json_gives_each_zone_its_earned_bound_or_null` | `tests/test_decide_cli.py::test_s083_1_levels_json_gives_each_zone_its_earned_bound_or_null` |
| `tests/test_decide_cli.py::test_s083_1_levels_text_shows_a_bound_under_its_zone` | `tests/test_decide_cli.py::test_s083_1_levels_text_shows_a_bound_under_its_zone` |
| `tests/test_decide_cli.py::test_s083_3_levels_list_area_record_after_protected_at_act` | `tests/test_decide_cli.py::test_s083_3_levels_list_area_record_after_protected_at_act` |
| `tests/test_decide_cli.py::test_s067_1_levels_json_lists_accepted_spec_right_after_scope_at_ask_with_floor_notify` | `tests/test_decide_cli.py::test_s067_1_levels_json_lists_accepted_spec_right_after_scope_at_ask_with_floor_notify` |
| `tests/test_decide_cli.py::test_s040_12_levels_list_triage_fix_and_land_from_autonomy_mapped_as_release_is` | `tests/test_decide_cli.py::test_s040_12_levels_list_triage_fix_and_land_from_autonomy_mapped_as_release_is` |
| `tests/test_decide_cli.py::test_s030_6_classify_files_detects_direction_and_security_and_nothing_for_code` | `tests/test_decide_cli.py::test_s030_6_classify_files_detects_direction_and_security_and_nothing_for_code` |
| `tests/test_decide_cli.py::test_s030_6_the_strictest_level_wins_and_each_zone_has_its_reason` | `tests/test_decide_cli.py::test_s030_6_the_strictest_level_wins_and_each_zone_has_its_reason` |
| `tests/test_decide_cli.py::test_s030_6_paths_alone_count_the_config_as_both_of_its_zones` | `tests/test_decide_cli.py::test_s030_6_paths_alone_count_the_config_as_both_of_its_zones` |
| `tests/test_decide_cli.py::test_s030_6_classify_text_form` | `tests/test_decide_cli.py::test_s030_6_classify_text_form` |
| `tests/test_decide_cli.py::test_s030_7_a_changed_key_under_decisions_is_decision_policy` | `tests/test_decide_cli.py::test_s030_7_a_changed_key_under_decisions_is_decision_policy` |
| `tests/test_decide_cli.py::test_s030_7_another_section_of_the_config_is_security_and_not_decision_policy` | `tests/test_decide_cli.py::test_s030_7_another_section_of_the_config_is_security_and_not_decision_policy` |
| `tests/test_decide_cli.py::test_s030_7_a_comment_in_decisions_is_neither` | `tests/test_decide_cli.py::test_s030_7_a_comment_in_decisions_is_neither` |
| `tests/test_decide_cli.py::test_s030_7_an_added_or_unparseable_config_counts_as_both` | `tests/test_decide_cli.py::test_s030_7_an_added_or_unparseable_config_counts_as_both` |
| `tests/test_decide_cli.py::test_s030_8_a_spec_whose_status_line_becomes_approved_is_scope` | `tests/test_decide_cli.py::test_s030_8_a_spec_whose_status_line_becomes_approved_is_scope` |
| `tests/test_decide_cli.py::test_s030_8_a_body_line_reading_status_approved_in_a_draft_spec_is_no_approval` | `tests/test_decide_cli.py::test_s030_8_a_body_line_reading_status_approved_in_a_draft_spec_is_no_approval` |
| `tests/test_decide_cli.py::test_s030_8_a_header_going_from_draft_to_approved_is_scope_whatever_else_the_diff_removes` | `tests/test_decide_cli.py::test_s030_8_a_header_going_from_draft_to_approved_is_scope_whatever_else_the_diff_removes` |
| `tests/test_decide_cli.py::test_s067_4_a_spec_of_accepted_work_is_accepted_spec_not_scope` | `tests/test_decide_cli.py::test_s067_4_a_spec_of_accepted_work_is_accepted_spec_not_scope` |
| `tests/test_decide_cli.py::test_s067_4_accepted_spec_takes_the_bases_level_and_the_issues_are_read_once_per_pull_request` | `tests/test_decide_cli.py::test_s067_4_accepted_spec_takes_the_bases_level_and_the_issues_are_read_once_per_pull_request` |
| `tests/test_decide_cli.py::test_s067_5_a_spec_whose_work_is_not_accepted_stays_scope` | `tests/test_decide_cli.py::test_s067_5_a_spec_whose_work_is_not_accepted_stays_scope` |
| `tests/test_decide_cli.py::test_s067_5_a_body_naming_no_spec_for_issue_stays_scope_and_reads_none` | `tests/test_decide_cli.py::test_s067_5_a_body_naming_no_spec_for_issue_stays_scope_and_reads_none` |
| `tests/test_decide_cli.py::test_s067_6_direction_and_decision_policy_are_reported_beside_accepted_spec` | `tests/test_decide_cli.py::test_s067_6_direction_and_decision_policy_are_reported_beside_accepted_spec` |
| `tests/test_decide_cli.py::test_2479_a_pull_request_adding_or_changing_a_draft_spec_is_scope` | `tests/test_decide_cli.py::test_2479_a_pull_request_adding_or_changing_a_draft_spec_is_scope` |
| `tests/test_decide_cli.py::test_2479_a_draft_spec_of_accepted_work_is_accepted_spec_at_the_bases_level` | `tests/test_decide_cli.py::test_2479_a_draft_spec_of_accepted_work_is_accepted_spec_at_the_bases_level` |
| `tests/test_decide_cli.py::test_2479_a_spec_already_approved_and_a_file_that_is_no_spec_are_no_zone` | `tests/test_decide_cli.py::test_2479_a_spec_already_approved_and_a_file_that_is_no_spec_are_no_zone` |
| `tests/test_decide_cli.py::test_2479_a_built_or_stopped_spec_never_approved_at_the_base_is_scope` | `tests/test_decide_cli.py::test_2479_a_built_or_stopped_spec_never_approved_at_the_base_is_scope` |
| `tests/test_decide_cli.py::test_s067_5_a_spec_for_issue_github_has_not_stays_scope_rather_than_exiting_2` | `tests/test_decide_cli.py::test_s067_5_a_spec_for_issue_github_has_not_stays_scope_rather_than_exiting_2` |
| `tests/test_decide_cli.py::test_s030_8_a_changelog_line_under_a_major_heading_is_contract_change` | `tests/test_decide_cli.py::test_s030_8_a_changelog_line_under_a_major_heading_is_contract_change` |
| `tests/test_decide_cli.py::test_s030_8_a_fragment_under_a_major_heading_is_contract_change` | `tests/test_decide_cli.py::test_s030_8_a_fragment_under_a_major_heading_is_contract_change` |
| `tests/test_decide_cli.py::test_s030_8_a_path_a_base_review_glob_covers_is_protected` | `tests/test_decide_cli.py::test_s030_8_a_path_a_base_review_glob_covers_is_protected` |
| `tests/test_decide_cli.py::test_s030_8_a_review_glob_only_the_pull_request_adds_protects_nothing` | `tests/test_decide_cli.py::test_s030_8_a_review_glob_only_the_pull_request_adds_protects_nothing` |
| `tests/test_decide_cli.py::test_s030_9_the_levels_come_from_the_ref_never_from_the_change` | `tests/test_decide_cli.py::test_s030_9_the_levels_come_from_the_ref_never_from_the_change` |
| `tests/test_decide_cli.py::test_s030_9_a_ref_the_checkout_lacks_exits_2` | `tests/test_decide_cli.py::test_s030_9_a_ref_the_checkout_lacks_exits_2` |
| `tests/test_decide_cli.py::test_s030_10_candidates_list_active_decisions_covering_a_changed_path_and_never_as_zones` | `tests/test_decide_cli.py::test_s030_10_candidates_list_active_decisions_covering_a_changed_path_and_never_as_zones` |
| `tests/test_decide_cli.py::test_s030_10_without_a_log_there_are_no_candidates` | `tests/test_decide_cli.py::test_s030_10_without_a_log_there_are_no_candidates` |
| `tests/test_decide_cli.py::test_s030_8_a_pure_rename_has_an_empty_diff_and_classifies` | `tests/test_decide_cli.py::test_s030_8_a_pure_rename_has_an_empty_diff_and_classifies` |
| `tests/test_decide_cli.py::test_s030_8_a_missing_diff_for_a_file_a_rule_reads_exits_2` | `tests/test_decide_cli.py::test_s030_8_a_missing_diff_for_a_file_a_rule_reads_exits_2` |
| `tests/test_decide_cli.py::test_s057_5_a_part_sets_its_paths_level_and_classify_names_where_it_came_from` | `tests/test_decide_cli.py::test_s057_5_a_part_sets_its_paths_level_and_classify_names_where_it_came_from` |
| `tests/test_decide_cli.py::test_s057_5_the_text_reason_ends_with_the_part_that_set_the_level` | `tests/test_decide_cli.py::test_s057_5_the_text_reason_ends_with_the_part_that_set_the_level` |
| `tests/test_decide_cli.py::test_s057_5_a_zone_level_the_config_sets_reads_source_config_and_a_pathless_zone_lists_no_paths` | `tests/test_decide_cli.py::test_s057_5_a_zone_level_the_config_sets_reads_source_config_and_a_pathless_zone_lists_no_paths` |
| `tests/test_decide_cli.py::test_s057_6_the_strictest_level_among_the_paths_and_the_matching_parts_wins` | `tests/test_decide_cli.py::test_s057_6_the_strictest_level_among_the_paths_and_the_matching_parts_wins` |
| `tests/test_decide_cli.py::test_s057_6_a_protected_part_raises_its_paths_above_the_zone_level` | `tests/test_decide_cli.py::test_s057_6_a_protected_part_raises_its_paths_above_the_zone_level` |
| `tests/test_decide_cli.py::test_s057_7_a_part_never_adds_a_zone` | `tests/test_decide_cli.py::test_s057_7_a_part_never_adds_a_zone` |
| `tests/test_decide_cli.py::test_s057_8_a_pull_request_that_adds_a_part_is_judged_by_the_bases_parts` | `tests/test_decide_cli.py::test_s057_8_a_pull_request_that_adds_a_part_is_judged_by_the_bases_parts` |
| `tests/test_direction_ids_revisit.py::test_without_docs_product_md_the_script_runs_no_search_and_reads_no_direction` | `tests/test_direction_ids_revisit.py::test_without_docs_product_md_the_script_runs_no_search_and_reads_no_direction` |
| `tests/test_direction_recheck_steps.py::test_s111_12_intakes_rows_are_actions_of_the_plans_row` | `tests/test_direction_recheck_steps.py::test_s111_12_intakes_rows_are_actions_of_the_plans_row` |
| `tests/test_direction_recheck_steps.py::test_s111_12_the_gate_hands_them_in_tier_7` | `tests/test_direction_recheck_steps.py::test_s111_12_the_gate_hands_them_in_tier_7` |
| `tests/test_direction_recheck_steps.py::test_s111_12_an_outsiders_opportunity_starts_no_session` | `tests/test_direction_recheck_steps.py::test_s111_12_an_outsiders_opportunity_starts_no_session` |
| `tests/test_direction_recheck_steps.py::test_s111_14_the_posted_question_settles_goal_gone_and_decline_recheck` | `tests/test_direction_recheck_steps.py::test_s111_14_the_posted_question_settles_goal_gone_and_decline_recheck` |
| `tests/test_fleet.py::test_s001_1_every_repos_rows_are_named_with_actions_first` | `tests/test_fleet.py::test_s001_1_every_repos_rows_are_named_with_actions_first` |
| `tests/test_fleet.py::test_s001_1_each_repo_is_watched_on_its_own_clone` | `tests/test_fleet.py::test_s001_1_each_repo_is_watched_on_its_own_clone` |
| `tests/test_fleet.py::test_s001_2_the_report_exits_1_on_any_action_row_and_0_on_none` | `tests/test_fleet.py::test_s001_2_the_report_exits_1_on_any_action_row_and_0_on_none` |
| `tests/test_fleet.py::test_s074_6_an_observe_feedback_due_is_reported_and_no_action_in_the_fleet` | `tests/test_fleet.py::test_s074_6_an_observe_feedback_due_is_reported_and_no_action_in_the_fleet` |
| `tests/test_fleet.py::test_s078_16_a_drift_row_is_reported_with_a_repos_other_rows_and_no_action` | `tests/test_fleet.py::test_s078_16_a_drift_row_is_reported_with_a_repos_other_rows_and_no_action` |
| `tests/test_fleet.py::test_s001_5_a_failed_check_is_one_repo_error_row_and_the_rest_is_reported` | `tests/test_fleet.py::test_s001_5_a_failed_check_is_one_repo_error_row_and_the_rest_is_reported` |
| `tests/test_fleet.py::test_s001_5_a_failed_watch_or_metrics_is_a_repo_error_too` | `tests/test_fleet.py::test_s001_5_a_failed_watch_or_metrics_is_a_repo_error_too` |
| `tests/test_fleet.py::test_s001_7_json_is_one_object_with_each_repos_rows` | `tests/test_fleet.py::test_s001_7_json_is_one_object_with_each_repos_rows` |
| `tests/test_fleet.py::test_s001_7_json_holds_each_repos_metrics_with_metrics` | `tests/test_fleet.py::test_s001_7_json_holds_each_repos_metrics_with_metrics` |
| `tests/test_fleet.py::test_s001_8_metrics_use_the_repos_config_label_when_the_fleet_entry_has_none` | `tests/test_fleet.py::test_s001_8_metrics_use_the_repos_config_label_when_the_fleet_entry_has_none` |
| `tests/test_fleet.py::test_s001_8_a_config_the_watch_refuses_is_refused_for_the_metrics_too` | `tests/test_fleet.py::test_s001_8_a_config_the_watch_refuses_is_refused_for_the_metrics_too` |
| `tests/test_fleet.py::test_s001_6_metrics_sit_side_by_side_one_column_per_repo` | `tests/test_fleet.py::test_s001_6_metrics_sit_side_by_side_one_column_per_repo` |
| `tests/test_fleet.py::test_s001_6_a_repo_whose_check_failed_has_no_metrics_column` | `tests/test_fleet.py::test_s001_6_a_repo_whose_check_failed_has_no_metrics_column` |
| `tests/test_fleet.py::test_s001_6_no_data_stays_no_data_in_json` | `tests/test_fleet.py::test_s001_6_no_data_stays_no_data_in_json` |
| `tests/test_fleet.py::test_s011_10_fleet_reads_the_lines_watch_state_prints_with_their_fix` | `tests/test_fleet.py::test_s011_10_fleet_reads_the_lines_watch_state_prints_with_their_fix` |
| `tests/test_fleet.py::test_the_clones_go_in_a_temporary_folder_removed_after_the_run` | `tests/test_fleet.py::test_the_clones_go_in_a_temporary_folder_removed_after_the_run` |
| `tests/test_fleet.py::test_3446_a_watch_that_prints_what_fleet_cant_read_is_one_repo_error_row_and_the_rest_is_reported` | `tests/test_fleet.py::test_3446_a_watch_that_prints_what_fleet_cant_read_is_one_repo_error_row_and_the_rest_is_reported` |
| `tests/test_fleet.py::test_3446_metrics_that_print_what_fleet_cant_read_are_that_repos_repo_error_row` | `tests/test_fleet.py::test_3446_metrics_that_print_what_fleet_cant_read_are_that_repos_repo_error_row` |
| `tests/test_fleet.py::test_an_interrupted_run_removes_its_clones` | `tests/test_fleet.py::test_an_interrupted_run_removes_its_clones` |
| `tests/test_fleet.py::test_1479_jobs_must_be_a_positive_number` | `tests/test_fleet.py::test_1479_jobs_must_be_a_positive_number` |
| `tests/test_fleet.py::test_s001_9_the_skill_documents_the_fleet_file_the_report_and_a_routine` | `tests/test_fleet.py::test_s001_9_the_skill_documents_the_fleet_file_the_report_and_a_routine` |
| `tests/test_fleet_queue.py::test_s069_1_an_unanswered_question_is_a_row_and_an_answered_one_is_none` | `tests/test_fleet_queue.py::test_s069_1_an_unanswered_question_is_a_row_and_an_answered_one_is_none` |
| `tests/test_fleet_queue.py::test_s069_1_an_outsiders_marker_never_times_the_question` | `tests/test_fleet_queue.py::test_s069_1_an_outsiders_marker_never_times_the_question` |
| `tests/test_fleet_queue.py::test_s069_1_a_question_with_no_marker_waits_since_its_label` | `tests/test_fleet_queue.py::test_s069_1_a_question_with_no_marker_waits_since_its_label` |
| `tests/test_fleet_queue.py::test_s069_2_a_with_person_item_assigned_to_the_reader_is_your_item` | `tests/test_fleet_queue.py::test_s069_2_a_with_person_item_assigned_to_the_reader_is_your_item` |
| `tests/test_fleet_queue.py::test_s069_2_the_reader_is_the_login_flag_before_gh` | `tests/test_fleet_queue.py::test_s069_2_the_reader_is_the_login_flag_before_gh` |
| `tests/test_fleet_queue.py::test_s069_3_open_opportunities_plans_and_unreasoned_declines_are_rows_and_no_other_state` | `tests/test_fleet_queue.py::test_s069_3_open_opportunities_plans_and_unreasoned_declines_are_rows_and_no_other_state` |
| `tests/test_fleet_queue.py::test_s069_3_a_repo_with_no_direction_reads_its_opportunities_without_plans` | `tests/test_fleet_queue.py::test_s069_3_a_repo_with_no_direction_reads_its_opportunities_without_plans` |
| `tests/test_fleet_queue.py::test_the_items_query_asks_github_for_every_field_a_row_reads` | `tests/test_fleet_queue.py::test_the_items_query_asks_github_for_every_field_a_row_reads` |
| `tests/test_fleet_queue.py::test_s069_3_an_unreasoned_decline_reopened_since_is_no_row` | `tests/test_fleet_queue.py::test_s069_3_an_unreasoned_decline_reopened_since_is_no_row` |
| `tests/test_fleet_queue.py::test_s069_6_an_opportunity_or_person_item_in_question_is_only_a_question` | `tests/test_fleet_queue.py::test_s069_6_an_opportunity_or_person_item_in_question_is_only_a_question` |
| `tests/test_fleet_queue.py::test_s096_13_a_partially_accepted_plan_is_no_row_and_an_asked_unclear_accept_is_only_a_question` | `tests/test_fleet_queue.py::test_s096_13_a_partially_accepted_plan_is_no_row_and_an_asked_unclear_accept_is_only_a_question` |
| `tests/test_fleet_queue.py::test_s069_4_an_open_spec_pull_request_nothing_lands_is_a_row` | `tests/test_fleet_queue.py::test_s069_4_an_open_spec_pull_request_nothing_lands_is_a_row` |
| `tests/test_fleet_queue.py::test_s069_4_an_untrusted_answer_or_decided_comment_never_lands_a_spec` | `tests/test_fleet_queue.py::test_s069_4_an_untrusted_answer_or_decided_comment_never_lands_a_spec` |
| `tests/test_fleet_queue.py::test_s069_4_a_spec_pull_request_in_question_is_only_a_question` | `tests/test_fleet_queue.py::test_s069_4_a_spec_pull_request_in_question_is_only_a_question` |
| `tests/test_fleet_queue.py::test_s069_4_without_a_bot_login_no_decided_comment_counts` | `tests/test_fleet_queue.py::test_s069_4_without_a_bot_login_no_decided_comment_counts` |
| `tests/test_fleet_queue.py::test_s069_4_a_failed_pull_requests_read_is_a_repo_error` | `tests/test_fleet_queue.py::test_s069_4_a_failed_pull_requests_read_is_a_repo_error` |
| `tests/test_fleet_queue.py::test_s069_5_a_pull_request_to_merge_and_a_proposal_are_rows` | `tests/test_fleet_queue.py::test_s069_5_a_pull_request_to_merge_and_a_proposal_are_rows` |
| `tests/test_fleet_queue.py::test_s069_7_rows_from_several_repos_print_in_one_list_oldest_first` | `tests/test_fleet_queue.py::test_s069_7_rows_from_several_repos_print_in_one_list_oldest_first` |
| `tests/test_fleet_queue.py::test_s069_8_json_is_one_object_in_the_tables_order` | `tests/test_fleet_queue.py::test_s069_8_json_is_one_object_in_the_tables_order` |
| `tests/test_fleet_queue.py::test_s069_8_login_comes_from_the_flag_before_gh` | `tests/test_fleet_queue.py::test_s069_8_login_comes_from_the_flag_before_gh` |
| `tests/test_fleet_queue.py::test_s069_9_an_outsiders_item_is_in_no_row` | `tests/test_fleet_queue.py::test_s069_9_an_outsiders_item_is_in_no_row` |
| `tests/test_fleet_queue.py::test_s069_5_a_promotion_the_app_opened_is_a_row` | `tests/test_fleet_queue.py::test_s069_5_a_promotion_the_app_opened_is_a_row` |
| `tests/test_fleet_queue.py::test_s069_10_a_failed_repo_is_one_repo_error_line_and_the_rest_print` | `tests/test_fleet_queue.py::test_s069_10_a_failed_repo_is_one_repo_error_line_and_the_rest_print` |
| `tests/test_fleet_queue.py::test_s069_11_exit_0_on_an_empty_queue_and_1_with_a_row` | `tests/test_fleet_queue.py::test_s069_11_exit_0_on_an_empty_queue_and_1_with_a_row` |
| `tests/test_fleet_queue.py::test_s069_11_a_fleet_file_report_refuses_queue_refuses_alike` | `tests/test_fleet_queue.py::test_s069_11_a_fleet_file_report_refuses_queue_refuses_alike` |
| `tests/test_fleet_queue.py::test_s069_12_queue_makes_only_reads_on_github` | `tests/test_fleet_queue.py::test_s069_12_queue_makes_only_reads_on_github` |
| `tests/test_fleet_queue.py::test_1409_both_state_scripts_carry_the_clones_roles` | `tests/test_fleet_queue.py::test_1409_both_state_scripts_carry_the_clones_roles` |
| `tests/test_fleet_queue.py::test_1409_a_roles_read_that_fails_is_a_repo_error_and_never_a_queue_without_roles` | `tests/test_fleet_queue.py::test_1409_a_roles_read_that_fails_is_a_repo_error_and_never_a_queue_without_roles` |
| `tests/test_fleet_queue.py::test_1409_a_plan_the_maintainer_answered_through_a_relay_leaves_the_queue` | `tests/test_fleet_queue.py::test_1409_a_plan_the_maintainer_answered_through_a_relay_leaves_the_queue` |
| `tests/test_fleet_queue.py::test_a_closed_item_or_one_whose_label_came_off_is_no_row` | `tests/test_fleet_queue.py::test_a_closed_item_or_one_whose_label_came_off_is_no_row` |
| `tests/test_fleet_queue.py::test_1487_an_unowned_upstream_report_waits_on_the_maintainer_until_linked_or_assigned` | `tests/test_fleet_queue.py::test_1487_an_unowned_upstream_report_waits_on_the_maintainer_until_linked_or_assigned` |
| `tests/test_fleet_queue.py::test_1487_an_unowned_report_whose_label_came_off_is_no_row` | `tests/test_fleet_queue.py::test_1487_an_unowned_report_whose_label_came_off_is_no_row` |
| `tests/test_fleet_queue.py::test_1487_in_a_component_triage_reads_with_the_clones_home` | `tests/test_fleet_queue.py::test_1487_in_a_component_triage_reads_with_the_clones_home` |
| `tests/test_fleet_queue.py::test_1487_in_a_home_repo_triage_reads_with_the_repo_itself_as_home` | `tests/test_fleet_queue.py::test_1487_in_a_home_repo_triage_reads_with_the_repo_itself_as_home` |
| `tests/test_fleet_queue.py::test_3446_a_repo_whose_check_prints_what_fleet_cant_read_is_one_repo_error_line_in_the_queue` | `tests/test_fleet_queue.py::test_3446_a_repo_whose_check_prints_what_fleet_cant_read_is_one_repo_error_line_in_the_queue` |
| `tests/test_fleet_queue.py::test_3446_a_time_a_repos_check_prints_that_fleet_cant_read_is_its_repo_error_line` | `tests/test_fleet_queue.py::test_3446_a_time_a_repos_check_prints_that_fleet_cant_read_is_its_repo_error_line` |
| `tests/test_fleet_queue.py::test_3446_a_repo_whose_check_prints_what_fleet_cant_read_is_its_repo_error_in_the_overview` | `tests/test_fleet_queue.py::test_3446_a_repo_whose_check_prints_what_fleet_cant_read_is_its_repo_error_in_the_overview` |
| `tests/test_fleet_queue.py::test_3446_a_bad_login_still_stops_the_whole_run` | `tests/test_fleet_queue.py::test_3446_a_bad_login_still_stops_the_whole_run` |
| `tests/test_fleet_queue.py::test_a_bot_login_that_isnt_a_login_is_refused` | `tests/test_fleet_queue.py::test_a_bot_login_that_isnt_a_login_is_refused` |
| `tests/test_fleet_queue.py::test_1479_overview_prints_the_reports_rows_and_the_queues_items_as_the_two_commands_apart` | `tests/test_fleet_queue.py::test_1479_overview_prints_the_reports_rows_and_the_queues_items_as_the_two_commands_apart` |
| `tests/test_fleet_queue.py::test_1479_overview_clones_each_repo_once_and_runs_both_watches_on_that_clone` | `tests/test_fleet_queue.py::test_1479_overview_clones_each_repo_once_and_runs_both_watches_on_that_clone` |
| `tests/test_fleet_queue.py::test_1479_a_repo_whose_read_fails_gets_its_error_rows_and_the_others_print` | `tests/test_fleet_queue.py::test_1479_a_repo_whose_read_fails_gets_its_error_rows_and_the_others_print` |
| `tests/test_fleet_queue.py::test_1479_repos_are_read_concurrently_and_printed_in_the_fleet_files_order` | `tests/test_fleet_queue.py::test_1479_repos_are_read_concurrently_and_printed_in_the_fleet_files_order` |
| `tests/test_fleet_queue.py::test_s086_13_order_impact_sorts_by_holds_then_oldest_and_prints_holds` | `tests/test_fleet_queue.py::test_s086_13_order_impact_sorts_by_holds_then_oldest_and_prints_holds` |
| `tests/test_fleet_queue.py::test_s086_13_a_tie_in_holds_keeps_the_oldest_first` | `tests/test_fleet_queue.py::test_s086_13_a_tie_in_holds_keeps_the_oldest_first` |
| `tests/test_fleet_queue.py::test_s086_13_json_gains_holds_and_order` | `tests/test_fleet_queue.py::test_s086_13_json_gains_holds_and_order` |
| `tests/test_fleet_queue.py::test_s086_13_without_order_impact_the_queue_and_its_commands_are_spec_069s` | `tests/test_fleet_queue.py::test_s086_13_without_order_impact_the_queue_and_its_commands_are_spec_069s` |
| `tests/test_fleet_queue.py::test_s086_13_a_failed_walk_prints_impact_error_keeps_the_oldest_first_and_exits_2` | `tests/test_fleet_queue.py::test_s086_13_a_failed_walk_prints_impact_error_keeps_the_oldest_first_and_exits_2` |
| `tests/test_fleet_queue.py::test_s086_13_a_walk_that_prints_no_rows_is_an_impact_error` | `tests/test_fleet_queue.py::test_s086_13_a_walk_that_prints_no_rows_is_an_impact_error` |
| `tests/test_fleet_queue.py::test_s086_13_the_walk_runs_when_a_repo_failed_and_keeps_its_repo_error` | `tests/test_fleet_queue.py::test_s086_13_the_walk_runs_when_a_repo_failed_and_keeps_its_repo_error` |
| `tests/test_fleet_queue.py::test_s086_13_chains_py_takes_the_walk_the_queue_runs` | `tests/test_fleet_queue.py::test_s086_13_chains_py_takes_the_walk_the_queue_runs` |
| `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_held_or_hold_met_plan_is_no_row` | `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_held_or_hold_met_plan_is_no_row` |
| `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_rechecked_plan_waits_since_the_later_of_its_revision_and_met_at` | `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_rechecked_plan_waits_since_the_later_of_its_revision_and_met_at` |
| `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_hold_not_met_or_malformed_on_a_plan_open_line` | `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_hold_not_met_or_malformed_on_a_plan_open_line` |
| `tests/test_gate_goal_states.py::test_s106_26_the_gate_starts_a_session_for_each_spec_106_action` | `tests/test_gate_goal_states.py::test_s106_26_the_gate_starts_a_session_for_each_spec_106_action` |
| `tests/test_gh_call.py::test_2117_each_script_family_runs_a_502_read_once_more` | `tests/test_gh_call.py::test_2117_each_script_family_runs_a_502_read_once_more` |
| `tests/test_goal_holder.py::test_s152_2_the_tables_keys_are_the_scripts_words` | `tests/test_goal_holder.py::test_s152_2_the_tables_keys_are_the_scripts_words` |
| `tests/test_goal_holder.py::test_s152_5_a_heads_holder_is_read_through_the_table` | `tests/test_goal_holder.py::test_s152_5_a_heads_holder_is_read_through_the_table` |
| `tests/test_goal_holder.py::test_s152_5_moves_head_and_head_state_carry_the_same_holder` | struck: `moves.Head` is gone, and a project command takes the head as an object, so no line is read back |
| `tests/test_goal_holder_outputs.py::test_s152_8_every_output_is_as_before` | `tests/test_goal_holder_outputs.py::test_s152_8_every_output_is_as_before` |
| `tests/test_goal_project_docs.py::test_s106_27_the_documented_names_are_the_ones_intake_reads` | `tests/test_goal_project_docs.py::test_s106_27_the_documented_names_are_the_ones_intake_reads` |
| `tests/test_goal_report_sweep.py::test_2021_tier_4_and_6_plan_trust_reads_no_goal_report` | `tests/test_goal_report_sweep.py::test_2021_tier_4_and_6_plan_trust_reads_no_goal_report` |
| `tests/test_goal_report_sweep.py::test_2488_a_sweep_reads_no_goal_trigger` | `tests/test_goal_report_sweep.py::test_2488_a_sweep_reads_no_goal_trigger` |
| `tests/test_goal_report_sweep.py::test_2021_a_failed_gather_reads_the_kept_report_and_says_it_is_stale` | struck: `--stale-report` went with the move, as nothing has passed it since D-165 |
| `tests/test_goal_report_sweep.py::test_2021_without_stale_report_a_failed_gather_still_exits_2_and_keeps_nothing` | `tests/test_state_intake.py::test_s169_26_a_report_of_no_direction_is_a_refusal` |
| `tests/test_goal_report_sweep.py::test_2021_a_kept_report_that_cant_serve_exits_2` | struck: `--stale-report` went with the move, as nothing has passed it since D-165 |
| `tests/test_goal_report_sweep.py::test_2021_stale_report_goes_with_plans_and_the_goal_triggers` | `tests/test_state_intake.py::test_s169_26_a_flag_it_cant_take_is_refused_before_any_call` |
| `tests/test_goal_report_sweep.py::test_2021_a_report_that_cant_be_kept_exits_2` | struck: `--stale-report` went with the move, as nothing has passed it since D-165 |
| `tests/test_goals_help.py::test_each_plan_command_says_which_plan_and_names_the_other_two` | `tests/test_goals_help.py::test_each_plan_command_says_which_plan_and_names_the_other_two` |
| `tests/test_intake_cost.py::test_1459_each_query_costs_1_point_and_its_pinned_nodes` | `tests/test_intake_cost.py::test_1459_each_query_costs_1_point_and_its_pinned_nodes` |
| `tests/test_intake_cost.py::test_1459_a_bigger_page_of_issues_would_cost_2_points` | `tests/test_intake_cost.py::test_1459_a_bigger_page_of_issues_would_cost_2_points` |
| `tests/test_intake_cost.py::test_1459_the_aliased_reads_cost_1_point` | `tests/test_intake_cost.py::test_1459_the_aliased_reads_cost_1_point` |
| `tests/test_intake_cost.py::test_1459_every_issue_and_discussion_past_a_page_is_still_read` | `tests/test_intake_cost.py::test_1459_every_issue_and_discussion_past_a_page_is_still_read` |
| `tests/test_intake_direction_origin.py::test_2270_a_symlinked_moved_section_reads_at_origin_head` | `tests/test_intake_direction_origin.py::test_s169_26_a_linked_moved_section_is_refused_at_origin_head` |
| `tests/test_intake_direction_origin.py::test_2270_a_file_under_a_linked_folder_is_never_written_outside_the_copy` | struck: no copy of the direction is written; its files are read from git |
| `tests/test_intake_direction_origin.py::test_2270_a_run_in_a_lagging_checkout_reads_each_plan_open_with_its_date` | `tests/test_intake_direction_origin.py::test_2270_a_run_in_a_lagging_checkout_reads_each_plan_open_with_its_date` |
| `tests/test_intake_direction_recheck.py::test_s111_8_an_open_opportunity_serving_a_goal_gone_reads_goal_gone` | `tests/test_intake_direction_recheck.py::test_s111_8_an_open_opportunity_serving_a_goal_gone_reads_goal_gone` |
| `tests/test_intake_direction_recheck.py::test_s111_8_accepted_and_accepted_into_read_goal_gone_and_handed_off_stands` | `tests/test_intake_direction_recheck.py::test_s111_8_accepted_and_accepted_into_read_goal_gone_and_handed_off_stands` |
| `tests/test_intake_direction_recheck.py::test_s111_8_the_bot_logins_marker_settles_it_and_a_body_naming_no_gone_goal_too` | `tests/test_intake_direction_recheck.py::test_s111_8_the_bot_logins_marker_settles_it_and_a_body_naming_no_gone_goal_too` |
| `tests/test_intake_direction_recheck.py::test_s111_8_a_legacy_recheck_line_settles_nothing` | `tests/test_intake_direction_recheck.py::test_s111_8_a_legacy_recheck_line_settles_nothing` |
| `tests/test_intake_direction_recheck.py::test_s111_8_the_direction_is_read_once_and_only_when_an_opportunity_names_an_id` | `tests/test_intake_direction_recheck.py::test_s111_8_the_direction_is_read_once_and_only_when_an_opportunity_names_an_id` |
| `tests/test_intake_direction_recheck.py::test_s111_8_one_product_show_serves_the_goals_and_the_recheck` | `tests/test_intake_direction_recheck.py::test_s111_8_the_run_reads_goal_gone_and_decline_recheck_and_exits_1` |
| `tests/test_intake_direction_recheck.py::test_s111_8_a_direction_out_of_shape_exits_2` | struck: the direction is read in process with `product show`'s own read, whose types hold its shape; no output is parsed |
| `tests/test_intake_direction_recheck.py::test_s111_8_a_failed_product_show_exits_2` | `tests/test_intake_reads_parallel.py::test_s169_26_a_direction_it_cant_read_refuses_the_run_before_any_call` |
| `tests/test_intake_direction_recheck.py::test_s111_9_a_decline_on_a_non_goal_gone_reads_decline_recheck_and_its_members_declined` | `tests/test_intake_direction_recheck.py::test_s111_9_a_decline_on_a_non_goal_gone_reads_decline_recheck_and_its_members_declined` |
| `tests/test_intake_direction_recheck.py::test_s111_9_a_bot_login_marker_after_the_close_reads_declined_again` | `tests/test_intake_direction_recheck.py::test_s111_9_a_bot_login_marker_after_the_close_reads_declined_again` |
| `tests/test_intake_direction_recheck.py::test_s111_10_a_marker_by_anyone_else_settles_neither` | `tests/test_intake_direction_recheck.py::test_s111_10_a_marker_by_anyone_else_settles_neither` |
| `tests/test_intake_direction_recheck.py::test_s111_10_without_a_bot_login_nothing_settles` | `tests/test_intake_direction_recheck.py::test_s111_10_without_a_bot_login_nothing_settles` |
| `tests/test_intake_direction_recheck.py::test_s111_8_the_script_reads_goal_gone_and_decline_recheck_and_exits_1` | `tests/test_intake_direction_recheck.py::test_s111_8_the_run_reads_goal_gone_and_decline_recheck_and_exits_1` |
| `tests/test_intake_direction_recheck.py::test_s111_11_without_docs_product_md_intake_reads_no_direction_and_prints_as_before` | `tests/test_intake_direction_recheck.py::test_s111_11_without_docs_product_md_intake_reads_no_direction_and_prints_as_before` |
| `tests/test_intake_goal_report.py::test_a_report_that_cant_be_read_exits_2` | struck: the goal report is read in process with `script retro gather`'s own read, whose types hold its shape; no output is parsed |
| `tests/test_intake_goal_report.py::test_the_report_is_retro_gathers` | struck: the goal report is read in process with `script retro gather`'s own read, whose types hold its shape; no output is parsed |
| `tests/test_intake_goal_report.py::test_3415_a_refused_gathers_reason_is_the_commands_message` | `tests/test_state_intake.py::test_s169_26_a_report_of_no_direction_is_a_refusal` |
| `tests/test_intake_goal_report.py::test_the_reader_runs_the_retros_gather` | `tests/test_state_intake.py::test_s169_26_a_report_of_no_direction_is_a_refusal` |
| `tests/test_intake_goal_report.py::test_the_default_reader_runs_the_command` | `tests/test_state_intake.py::test_s169_26_triages_room_and_the_goals_report_are_read_only_for_the_goals_triggers` |
| `tests/test_intake_goal_report_lines.py::test_s110_2_a_line_the_report_doesnt_carry_exits_2` | struck: the goal report is read in process with `script retro gather`'s own read, whose types hold its shape; no output is parsed |
| `tests/test_intake_goal_report_lines.py::test_s110_2_a_report_that_cant_be_read_exits_2_and_prints_no_no_data_line` | `tests/test_state_intake.py::test_s169_26_a_report_of_no_direction_is_a_refusal` |
| `tests/test_intake_goals.py::test_s106_4_the_goals_horizon_is_read_strictly` | `tests/test_state_intake.py::test_s169_26_the_goals_come_from_the_direction_with_their_kind_end_and_horizon` |
| `tests/test_intake_held.py::test_s101_6_a_held_request_reads_held_at_room_0` | `tests/test_intake_held.py::test_s101_6_a_held_request_reads_held_at_room_0` |
| `tests/test_intake_held.py::test_s101_6_the_held_comment_must_be_newer_than_the_newest_trusted_triage_comment` | `tests/test_intake_held.py::test_s101_6_the_held_comment_must_be_newer_than_the_newest_trusted_triage_comment` |
| `tests/test_intake_held.py::test_s101_6_the_newest_held_comment_dates_the_hold` | `tests/test_intake_held.py::test_s101_6_the_newest_held_comment_dates_the_hold` |
| `tests/test_intake_held.py::test_s101_6_a_held_row_never_makes_the_run_exit_1` | `tests/test_intake_held.py::test_s101_6_a_held_row_never_makes_the_run_exit_1` |
| `tests/test_intake_held.py::test_s101_7_an_untrusted_or_unmarked_held_comment_holds_nothing` | `tests/test_intake_held.py::test_s101_7_an_untrusted_or_unmarked_held_comment_holds_nothing` |
| `tests/test_intake_held.py::test_s101_7_a_trusted_persons_session_holds_too` | `tests/test_intake_held.py::test_s101_7_a_trusted_persons_session_holds_too` |
| `tests/test_intake_held.py::test_s101_8_room_back_reads_held_requests_new_feedback_oldest_held_first` | `tests/test_intake_held.py::test_s101_8_room_back_reads_held_requests_new_feedback_oldest_held_first` |
| `tests/test_intake_held.py::test_s101_8_a_held_request_keeps_its_hand_off_time` | `tests/test_intake_held.py::test_s101_8_a_held_request_keeps_its_hand_off_time` |
| `tests/test_intake_held.py::test_s101_9_a_trusted_propose_reply_asks_for_it_by_name` | `tests/test_intake_held.py::test_s101_9_a_trusted_propose_reply_asks_for_it_by_name` |
| `tests/test_intake_held.py::test_s101_9_any_other_reply_changes_nothing` | `tests/test_intake_held.py::test_s101_9_any_other_reply_changes_nothing` |
| `tests/test_intake_held.py::test_s101_9_a_reply_whose_author_cant_be_read_is_an_agents` | `tests/test_intake_held.py::test_s101_9_a_reply_whose_author_cant_be_read_is_an_agents` |
| `tests/test_intake_outcomes.py::test_s101_3_without_the_key_both_outputs_and_the_exit_are_as_before` | `tests/test_intake_outcomes.py::test_s101_3_without_the_key_both_outputs_and_the_exit_are_as_before` |
| `tests/test_intake_outcomes.py::test_s101_3_a_component_whose_home_sets_no_limit_prints_as_before` | `tests/test_intake_outcomes.py::test_s101_3_a_component_whose_home_sets_no_limit_prints_as_before` |
| `tests/test_intake_outcomes.py::test_s101_4_every_open_opportunity_counts_once` | `tests/test_intake_outcomes.py::test_s101_4_every_open_opportunity_counts_once` |
| `tests/test_intake_outcomes.py::test_s101_4_the_room_is_what_the_limit_leaves` | `tests/test_intake_outcomes.py::test_s101_4_the_room_is_what_the_limit_leaves` |
| `tests/test_intake_outcomes.py::test_s101_5_the_home_counts_its_listed_repos_one_call_per_owner` | `tests/test_intake_outcomes.py::test_s101_5_the_home_counts_its_listed_repos_one_call_per_owner` |
| `tests/test_intake_outcomes.py::test_s101_5_a_component_reads_the_homes_limit_and_counts_the_same_set` | `tests/test_intake_outcomes.py::test_s101_5_a_component_reads_the_homes_limit_and_counts_the_same_set` |
| `tests/test_intake_outcomes.py::test_s101_5_a_read_that_fails_exits_2_naming_the_repo` | `tests/test_intake_outcomes.py::test_s101_5_a_read_that_fails_exits_2_naming_the_repo` |
| `tests/test_intake_outcomes.py::test_s101_3_a_component_whose_homes_config_cant_be_read_prints_as_before` | `tests/test_intake_outcomes.py::test_s101_3_a_component_whose_homes_config_cant_be_read_prints_as_before` |
| `tests/test_intake_outcomes.py::test_s101_5_a_component_never_sets_the_limit_itself` | `tests/test_intake_outcomes.py::test_s101_5_a_component_never_sets_the_limit_itself` |
| `tests/test_intake_outcomes.py::test_s101_4_a_bad_limit_is_refused_naming_the_key` | `tests/test_intake_outcomes.py::test_s101_4_a_bad_limit_is_refused_naming_the_key` |
| `tests/test_intake_plans.py::test_s028_1_a_goal_nothing_serves_reads_no_work` | `tests/test_intake_plans.py::test_s028_1_a_goal_nothing_serves_reads_no_work` |
| `tests/test_intake_plans.py::test_s028_1_each_kind_of_open_work_serves_its_goal` | `tests/test_intake_plans.py::test_s028_1_each_kind_of_open_work_serves_its_goal` |
| `tests/test_intake_plans.py::test_s028_1_closed_built_or_unrelated_work_serves_nothing` | `tests/test_intake_plans.py::test_s028_1_closed_built_or_unrelated_work_serves_nothing` |
| `tests/test_intake_plans.py::test_s028_1_an_open_plan_item_serves_its_plans_goal` | `tests/test_intake_plans.py::test_s028_1_an_open_plan_item_serves_its_plans_goal` |
| `tests/test_intake_plans.py::test_s028_1_an_item_of_another_repos_plan_serves_no_goal_here` | `tests/test_intake_plans.py::test_s028_1_an_item_of_another_repos_plan_serves_no_goal_here` |
| `tests/test_intake_plans.py::test_s028_2_no_work_is_not_raised_after_a_declined_newest_plan` | `tests/test_intake_plans.py::test_s028_2_no_work_is_not_raised_after_a_declined_newest_plan` |
| `tests/test_intake_plans.py::test_s028_2_a_request_still_proposes_after_a_decline` | `tests/test_intake_plans.py::test_s028_2_a_request_still_proposes_after_a_decline` |
| `tests/test_intake_plans.py::test_s028_3_a_trusted_goal_plan_issue_is_a_request` | `tests/test_intake_plans.py::test_s028_3_a_trusted_goal_plan_issue_is_a_request` |
| `tests/test_intake_plans.py::test_s028_3_anyone_elses_goal_plan_issue_is_no_request` | `tests/test_intake_plans.py::test_s028_3_anyone_elses_goal_plan_issue_is_no_request` |
| `tests/test_intake_plans.py::test_s028_3_a_request_names_exactly_one_listed_goal` | `tests/test_intake_plans.py::test_s028_3_a_request_names_exactly_one_listed_goal` |
| `tests/test_intake_plans.py::test_s028_3_two_requests_make_one_row_naming_the_oldest` | `tests/test_intake_plans.py::test_s028_3_two_requests_make_one_row_naming_the_oldest` |
| `tests/test_intake_plans.py::test_s028_4_no_work_waits_for_room_and_a_request_never_does` | `tests/test_intake_plans.py::test_s028_4_no_work_waits_for_room_and_a_request_never_does` |
| `tests/test_intake_plans.py::test_s028_4_the_room_is_triage_states` | `tests/test_state_intake.py::test_s169_26_under_wip_the_room_is_triages` |
| `tests/test_intake_plans.py::test_s028_4_the_room_is_read_only_when_a_goal_waits_on_it` | `tests/test_intake_plans.py::test_s028_4_the_room_is_read_only_when_a_goal_waits_on_it` |
| `tests/test_intake_plans.py::test_s028_5_an_open_plan_issue_means_no_plan_due` | `tests/test_intake_plans.py::test_s028_5_an_open_plan_issue_means_no_plan_due` |
| `tests/test_intake_plans.py::test_plans_add_two_queries_to_intakes` | `tests/test_intake_plans.py::test_plans_add_two_queries_to_intakes` |
| `tests/test_intake_plans.py::test_s105_10_a_measure_reads_no_no_work_plan` | `tests/test_intake_plans.py::test_s105_10_a_measure_reads_no_no_work_plan` |
| `tests/test_intake_plans.py::test_s105_10_a_measure_reads_its_request_as_before` | `tests/test_intake_plans.py::test_s105_10_a_measure_reads_its_request_as_before` |
| `tests/test_intake_plans.py::test_s105_10_the_goals_kind_is_read_strictly` | `tests/test_state_intake.py::test_s169_26_the_goals_come_from_the_direction_with_their_kind_end_and_horizon` |
| `tests/test_intake_plans.py::test_the_goals_are_read_strictly` | `tests/test_state_intake.py::test_s169_26_the_goals_come_from_the_direction_with_their_kind_end_and_horizon` |
| `tests/test_intake_plans.py::test_plans_read_the_components_own_goals_so_an_unreadable_home_never_stops_them` | `tests/test_state_intake.py::test_1417_a_component_reads_its_own_goals_whatever_its_home_says` |
| `tests/test_intake_plans.py::test_any_product_show_failure_still_exits_2` | `tests/test_intake_reads_parallel.py::test_s169_26_a_direction_it_cant_read_refuses_the_run_before_any_call` |
| `tests/test_intake_plans.py::test_the_plan_rows_print_after_the_opportunity_rows` | `tests/test_intake_plans.py::test_the_plan_rows_print_after_the_opportunity_rows` |
| `tests/test_intake_plans.py::test_s028_8_a_plan_with_no_trusted_answer_reads_open` | `tests/test_intake_plans.py::test_s028_8_a_plan_with_no_trusted_answer_reads_open` |
| `tests/test_intake_plans.py::test_s028_8_the_sessions_own_comments_are_never_an_answer` | `tests/test_intake_plans.py::test_s028_8_the_sessions_own_comments_are_never_an_answer` |
| `tests/test_intake_plans.py::test_s028_8_a_trusted_comment_older_than_the_newest_revision_is_stale` | `tests/test_intake_plans.py::test_s028_8_a_trusted_comment_older_than_the_newest_revision_is_stale` |
| `tests/test_intake_plans.py::test_s028_9_an_accept_reads_accepted` | `tests/test_intake_plans.py::test_s028_9_an_accept_reads_accepted` |
| `tests/test_intake_plans.py::test_s028_9_a_decline_or_any_other_answer_reads_answered` | `tests/test_intake_plans.py::test_s028_9_a_decline_or_any_other_answer_reads_answered` |
| `tests/test_intake_plans.py::test_s028_9_the_newest_trusted_answer_decides` | `tests/test_intake_plans.py::test_s028_9_the_newest_trusted_answer_decides` |
| `tests/test_intake_plans.py::test_s028_9_a_higher_revision_makes_an_earlier_answer_stale` | `tests/test_intake_plans.py::test_s028_9_a_higher_revision_makes_an_earlier_answer_stale` |
| `tests/test_intake_plans.py::test_s028_9_only_the_bot_login_revises` | `tests/test_intake_plans.py::test_s028_9_only_the_bot_login_revises` |
| `tests/test_intake_plans.py::test_s028_10_an_accept_older_than_the_last_edit_reads_open` | `tests/test_intake_plans.py::test_s028_10_an_accept_older_than_the_last_edit_reads_open` |
| `tests/test_intake_plans.py::test_s028_10_an_edit_after_an_edit_or_decline_answer_changes_nothing` | `tests/test_intake_plans.py::test_s028_10_an_edit_after_an_edit_or_decline_answer_changes_nothing` |
| `tests/test_intake_plans.py::test_s028_18_a_relayed_accept_naming_a_maintainer_reads_accepted` | `tests/test_intake_plans.py::test_s028_18_a_relayed_accept_naming_a_maintainer_reads_accepted` |
| `tests/test_intake_plans.py::test_s028_18_a_relayed_decline_or_edit_reads_answered` | `tests/test_intake_plans.py::test_s028_18_a_relayed_decline_or_edit_reads_answered` |
| `tests/test_intake_plans.py::test_s160_31_a_legacy_relay_is_no_answer` | `tests/test_intake_plans.py::test_s160_31_a_legacy_relay_is_no_answer` |
| `tests/test_intake_plans.py::test_s028_18_the_answer_is_the_relay_markers_keys_and_no_prose` | `tests/test_intake_plans.py::test_s028_18_the_answer_is_the_relay_markers_keys_and_no_prose` |
| `tests/test_intake_plans.py::test_s028_18_a_relayed_declines_reason_leaves_the_agent_marker_out` | `tests/test_intake_plans.py::test_s028_18_a_relayed_declines_reason_leaves_the_agent_marker_out` |
| `tests/test_intake_plans.py::test_d93_a_relays_note_is_prose_no_reader_reads` | `tests/test_intake_plans.py::test_d93_a_relays_note_is_prose_no_reader_reads` |
| `tests/test_intake_plans.py::test_s028_18_a_relay_older_than_the_newest_revision_is_stale` | `tests/test_intake_plans.py::test_s028_18_a_relay_older_than_the_newest_revision_is_stale` |
| `tests/test_intake_plans.py::test_s028_18_the_newest_answer_decides_relayed_or_not` | `tests/test_intake_plans.py::test_s028_18_the_newest_answer_decides_relayed_or_not` |
| `tests/test_intake_plans.py::test_s028_18_an_edit_after_a_relayed_accept_reads_open` | `tests/test_intake_plans.py::test_s028_18_an_edit_after_a_relayed_accept_reads_open` |
| `tests/test_intake_plans.py::test_s028_18_a_relay_naming_anyone_else_changes_nothing` | `tests/test_intake_plans.py::test_s028_18_a_relay_naming_anyone_else_changes_nothing` |
| `tests/test_intake_plans.py::test_s028_18_without_a_maintainer_role_no_relay_counts` | `tests/test_intake_plans.py::test_s028_18_without_a_maintainer_role_no_relay_counts` |
| `tests/test_intake_plans.py::test_s028_18_only_the_bot_logins_relay_is_one` | `tests/test_intake_plans.py::test_s028_18_only_the_bot_logins_relay_is_one` |
| `tests/test_intake_plans.py::test_s028_18_any_other_app_comment_is_still_never_an_answer` | `tests/test_intake_plans.py::test_s028_18_any_other_app_comment_is_still_never_an_answer` |
| `tests/test_intake_plans.py::test_s028_18_the_maintainer_roles_are_triage_states` | struck: `state intake` takes the roles with the code triage's flags use, `policy.role_table`, not a copy |
| `tests/test_intake_plans.py::test_s028_18_a_bad_role_flag_exits_2_before_any_read` | `tests/test_state_intake.py::test_s169_26_a_flag_it_cant_take_is_refused_before_any_call` |
| `tests/test_intake_plans.py::test_s028_11_an_accepted_plan_reads_accepted_until_every_item_is_filed` | `tests/test_intake_plans.py::test_s028_11_an_accepted_plan_reads_accepted_until_every_item_is_filed` |
| `tests/test_intake_plans.py::test_s028_11_an_item_filed_and_not_linked_reads_not_linked_never_not_filed` | `tests/test_intake_plans.py::test_s028_11_an_item_filed_and_not_linked_reads_not_linked_never_not_filed` |
| `tests/test_intake_plans.py::test_s028_11_a_named_milestone_holds_every_item_of_this_repo` | `tests/test_intake_plans.py::test_s028_11_a_named_milestone_holds_every_item_of_this_repo` |
| `tests/test_intake_plans.py::test_s028_12_a_plans_state_reads_its_pair_never_its_sections` | `tests/test_intake_plans.py::test_s028_12_a_plans_state_reads_its_pair_never_its_sections` |
| `tests/test_intake_plans.py::test_s028_12_a_plan_with_no_well_formed_pair_reads_no_row` | `tests/test_intake_plans.py::test_s028_12_a_plan_with_no_well_formed_pair_reads_no_row` |
| `tests/test_intake_plans.py::test_s028_12_a_plan_closed_as_not_planned_reads_declined_with_the_reason` | `tests/test_intake_plans.py::test_s028_12_a_plan_closed_as_not_planned_reads_declined_with_the_reason` |
| `tests/test_intake_plans.py::test_plan_rows_needing_action_exit_1` | `tests/test_intake_plans.py::test_plan_rows_needing_action_exit_1` |
| `tests/test_intake_plans.py::test_a_plans_older_comments_are_paged_back` | `tests/test_intake_plans.py::test_a_plans_older_comments_are_paged_back` |
| `tests/test_intake_plans.py::test_s097_1_an_accepted_plan_whose_work_closed_reads_done` | `tests/test_intake_plans.py::test_s097_1_an_accepted_plan_whose_work_closed_reads_done` |
| `tests/test_intake_plans.py::test_s097_1_with_an_item_still_open_it_reads_filed` | `tests/test_intake_plans.py::test_s097_1_with_an_item_still_open_it_reads_filed` |
| `tests/test_intake_plans.py::test_s097_1_partial_accept_kept_items_only` | `tests/test_intake_plans.py::test_s097_1_partial_accept_kept_items_only` |
| `tests/test_intake_plans.py::test_s097_1_states_are_read_only_once_the_plan_reads_filed` | `tests/test_intake_plans.py::test_s097_1_states_are_read_only_once_the_plan_reads_filed` |
| `tests/test_intake_plans.py::test_s097_2_an_existing_item_of_another_repo_is_never_read` | `tests/test_intake_plans.py::test_s097_2_an_existing_item_of_another_repo_is_never_read` |
| `tests/test_intake_plans.py::test_s097_3_the_newest_completed_plan_without_an_outcome_reads_done` | `tests/test_intake_plans.py::test_s097_3_the_newest_completed_plan_without_an_outcome_reads_done` |
| `tests/test_intake_plans.py::test_s097_4_only_a_trusted_outcome_after_the_close_counts` | `tests/test_intake_plans.py::test_s097_4_only_a_trusted_outcome_after_the_close_counts` |
| `tests/test_intake_plans.py::test_s097_4_the_pair_opens_the_outcome` | `tests/test_intake_plans.py::test_s097_4_the_pair_opens_the_outcome` |
| `tests/test_intake_plans.py::test_s097_6_no_no_work_row_while_the_newest_plan_reads_done` | `tests/test_intake_plans.py::test_s097_6_no_no_work_row_while_the_newest_plan_reads_done` |
| `tests/test_intake_plans.py::test_s096_1_accept_naming_ids_keeps_them_and_drops_the_rest` | `tests/test_intake_plans.py::test_s096_1_accept_naming_ids_keeps_them_and_drops_the_rest` |
| `tests/test_intake_plans.py::test_s096_2_accept_except_drops_the_ids_and_keeps_the_rest` | `tests/test_intake_plans.py::test_s096_2_accept_except_drops_the_ids_and_keeps_the_rest` |
| `tests/test_intake_plans.py::test_s096_3_a_full_accept_keeps_every_item_and_names_no_drop` | `tests/test_intake_plans.py::test_s096_3_a_full_accept_keeps_every_item_and_names_no_drop` |
| `tests/test_intake_plans.py::test_s096_3_only_an_accepted_row_has_kept_and_dropped` | `tests/test_intake_plans.py::test_s096_3_only_an_accepted_row_has_kept_and_dropped` |
| `tests/test_intake_plans.py::test_s096_4_an_unclear_accept_reads_answered_with_its_rule` | `tests/test_intake_plans.py::test_s096_4_an_unclear_accept_reads_answered_with_its_rule` |
| `tests/test_intake_plans.py::test_s096_4_accepted_or_acceptable_is_still_an_edit` | `tests/test_intake_plans.py::test_s096_4_accepted_or_acceptable_is_still_an_edit` |
| `tests/test_intake_plans.py::test_s096_5_the_bot_logins_question_makes_an_unclear_accept_wait` | `tests/test_intake_plans.py::test_s096_5_the_bot_logins_question_makes_an_unclear_accept_wait` |
| `tests/test_intake_plans.py::test_s096_5_an_answer_after_the_question_is_read_anew` | `tests/test_intake_plans.py::test_s096_5_an_answer_after_the_question_is_read_anew` |
| `tests/test_intake_plans.py::test_s096_5_anyone_elses_or_an_older_question_changes_nothing` | `tests/test_intake_plans.py::test_s096_5_anyone_elses_or_an_older_question_changes_nothing` |
| `tests/test_intake_plans.py::test_s096_6_the_filing_reads_the_kept_items_alone` | `tests/test_intake_plans.py::test_s096_6_the_filing_reads_the_kept_items_alone` |
| `tests/test_intake_plans.py::test_s096_7_a_relayed_partial_accept_reads_the_same` | `tests/test_intake_plans.py::test_s096_7_a_relayed_partial_accept_reads_the_same` |
| `tests/test_intake_plans.py::test_s096_7_anyone_elses_relayed_partial_accept_is_nothing` | `tests/test_intake_plans.py::test_s096_7_anyone_elses_relayed_partial_accept_is_nothing` |
| `tests/test_intake_plans.py::test_s096_8_a_partial_accept_goes_stale_as_an_accept_does` | `tests/test_intake_plans.py::test_s096_8_a_partial_accept_goes_stale_as_an_accept_does` |
| `tests/test_intake_plans.py::test_s096_9_a_due_plan_lists_what_earlier_plans_dropped` | `tests/test_intake_plans.py::test_s096_9_a_due_plan_lists_what_earlier_plans_dropped` |
| `tests/test_intake_plans.py::test_s096_9_an_open_plans_drop_counts_and_a_closed_plans_comments_are_paged` | `tests/test_intake_plans.py::test_s096_9_an_open_plans_drop_counts_and_a_closed_plans_comments_are_paged` |
| `tests/test_intake_plans.py::test_s097_7_the_next_plan_follows_the_finished_one` | `tests/test_intake_plans.py::test_s097_7_the_next_plan_follows_the_finished_one` |
| `tests/test_intake_plans.py::test_s097_7_nothing_missing_is_an_empty_list` | `tests/test_intake_plans.py::test_s097_7_nothing_missing_is_an_empty_list` |
| `tests/test_intake_plans.py::test_s097_3_a_finished_plans_comments_are_paged_back` | `tests/test_intake_plans.py::test_s097_3_a_finished_plans_comments_are_paged_back` |
| `tests/test_intake_plans.py::test_1706_an_accepted_plan_reads_accepted_until_its_existing_items_are_its_sub_issues` | `tests/test_intake_plans.py::test_1706_an_accepted_plan_reads_accepted_until_its_existing_items_are_its_sub_issues` |
| `tests/test_intake_plans.py::test_1706_a_closed_existing_item_is_linked_too_before_the_plan_reads_done` | `tests/test_intake_plans.py::test_1706_a_closed_existing_item_is_linked_too_before_the_plan_reads_done` |
| `tests/test_intake_plans.py::test_1706_an_existing_item_with_another_parent_is_named_and_never_holds_the_plan` | `tests/test_intake_plans.py::test_1706_an_existing_item_with_another_parent_is_named_and_never_holds_the_plan` |
| `tests/test_intake_plans.py::test_1706_a_partial_accept_links_its_kept_existing_items_alone` | `tests/test_intake_plans.py::test_1706_a_partial_accept_links_its_kept_existing_items_alone` |
| `tests/test_intake_plans.py::test_s097_1_a_dropped_item_never_costs_the_filed_but_unlinked_read` | `tests/test_intake_plans.py::test_s097_1_a_dropped_item_never_costs_the_filed_but_unlinked_read` |
| `tests/test_intake_plans_goal_end.py::test_s106_3_the_goals_state_is_read_strictly` | `tests/test_state_intake.py::test_s169_26_the_goals_come_from_the_direction_with_their_kind_end_and_horizon` |
| `tests/test_intake_plans_in_package.py::test_s148_6_the_logic_is_in_the_package_and_the_script_is_the_guard_and_the_shim` | `tests/test_intake_plans_in_package.py::test_s169_26_intake_state_py_holds_the_guard_and_the_command_alone` |
| `tests/test_intake_plans_in_package.py::test_s148_6_a_script_loaded_by_its_path_gets_the_package_modules_names_as_the_same_objects` | `tests/test_intake_plans_in_package.py::test_s169_26_a_script_loaded_by_its_path_holds_no_names` |
| `tests/test_intake_plans_in_package.py::test_s148_6_answer_imports_the_package_module_and_loads_no_file` | struck: the module `answer.py` is gone, and `tests/test_v2_imports.py` holds what an operation imports |
| `tests/test_intake_plans_in_package.py::test_s148_6_cli_runs_intake_in_process_as_the_script_ran` | `tests/test_intake_plans_in_package.py::test_s169_26_the_old_readers_run_reads_as_the_scripts_process_did` |
| `tests/test_intake_plans_in_package.py::test_s148_6_the_moves_projects_read_runs_intake_in_process_in_the_checkout` | `tests/test_intake_plans_in_package.py::test_s148_6_a_projects_read_runs_intake_in_process_in_the_checkout` |
| `tests/test_intake_plans_in_package.py::test_s148_6_the_command_calls_the_modules_main_loading_no_file` | `tests/test_intake_plans_in_package.py::test_s169_26_the_module_the_old_readers_imported_is_gone` (#3585) |
| `tests/test_intake_projects_paging.py::test_s106_12_a_connection_still_short_after_paging_is_refused` | `tests/test_intake_projects_paging.py::test_s106_12_a_connection_still_short_after_paging_is_refused` |
| `tests/test_intake_projects_start.py::test_s106_9_the_products_plans_are_read_for_overdue_and_accept_time` | `tests/test_intake_projects_start.py::test_s106_9_the_products_plans_are_read_for_overdue_and_accept_time` |
| `tests/test_intake_projects_start.py::test_s106_14_one_slot_starts_the_oldest_accepted_plans_first_item` | `tests/test_intake_projects_start.py::test_s106_14_one_slot_starts_the_oldest_accepted_plans_first_item` |
| `tests/test_intake_projects_start.py::test_s106_9_the_checkouts_own_plans_read_as_plans_prints_them` | `tests/test_intake_projects_start.py::test_s106_9_the_checkouts_own_plans_read_as_plans_prints_them` |
| `tests/test_intake_reads_parallel.py::test_1979_the_rows_and_the_exit_are_the_serial_reads` | `tests/test_intake_reads_parallel.py::test_1979_the_rows_and_the_exit_are_the_serial_reads` |
| `tests/test_intake_reads_parallel.py::test_1979_the_reads_run_beside_each_other` | `tests/test_intake_reads_parallel.py::test_1979_the_reads_run_beside_each_other` |
| `tests/test_intake_reads_parallel.py::test_1979_without_a_goal_the_plans_reads_are_not_made` | `tests/test_intake_reads_parallel.py::test_s169_26_a_direction_it_cant_read_refuses_the_run_before_any_call` |
| `tests/test_intake_reads_parallel.py::test_1979_a_failed_read_stops_the_run_with_the_serial_runs_message` | `tests/test_intake_reads_parallel.py::test_1979_a_failed_read_stops_the_run_with_the_serial_runs_message` |
| `tests/test_intake_state.py::test_evidence_reads_the_pairs_items_of_this_repo_and_never_the_section` | `tests/test_intake_state.py::test_evidence_reads_the_pairs_items_of_this_repo_and_never_the_section` |
| `tests/test_intake_state.py::test_the_verdict_is_the_first_bold_word_of_a_triage_comment` | struck: a comment's verdict is its `verdict` pair (spec 160), and nothing called the function |
| `tests/test_intake_state.py::test_feedback_is_what_triage_left_to_intake` | `tests/test_intake_state.py::test_feedback_is_what_triage_left_to_intake` |
| `tests/test_intake_state.py::test_1628_a_postponed_issue_or_a_persons_item_is_never_feedback` | `tests/test_intake_state.py::test_1628_a_postponed_issue_or_a_persons_item_is_never_feedback` |
| `tests/test_intake_state.py::test_2832_a_postponed_label_in_another_case_is_triage_s_as_triage_reads_it` | `tests/test_intake_state.py::test_2832_a_postponed_label_in_another_case_is_triage_s_as_triage_reads_it` |
| `tests/test_intake_state.py::test_1774_a_filed_plan_item_or_a_project_head_is_never_feedback` | `tests/test_intake_state.py::test_1774_a_filed_plan_item_or_a_project_head_is_never_feedback` |
| `tests/test_intake_state.py::test_2047_a_goal_proposal_is_never_feedback` | `tests/test_intake_state.py::test_2047_a_goal_proposal_is_never_feedback` |
| `tests/test_intake_state.py::test_s074_1_a_postponed_issue_is_feedback_again_only_after_a_newer_opportunity` | `tests/test_intake_state.py::test_s074_1_a_postponed_issue_is_feedback_again_only_after_a_newer_opportunity` |
| `tests/test_intake_state.py::test_1374_only_a_trusted_triage_comment_hides_or_hands_over_a_request` | `tests/test_intake_state.py::test_1374_only_a_trusted_triage_comment_hides_or_hands_over_a_request` |
| `tests/test_intake_state.py::test_1374_paging_back_reads_past_a_strangers_triage_comment` | `tests/test_intake_state.py::test_1374_paging_back_reads_past_a_strangers_triage_comment` |
| `tests/test_intake_state.py::test_1384_only_a_trusted_triage_comment_hands_off_an_accepted_opportunity` | `tests/test_intake_state.py::test_1384_only_a_trusted_triage_comment_hands_off_an_accepted_opportunity` |
| `tests/test_intake_state.py::test_1384_a_decline_reason_skips_only_a_trusted_triage_comment` | `tests/test_intake_state.py::test_1384_a_decline_reason_skips_only_a_trusted_triage_comment` |
| `tests/test_intake_state.py::test_1384_only_a_trusted_triage_comment_serves_a_goal` | `tests/test_intake_state.py::test_1384_only_a_trusted_triage_comment_serves_a_goal` |
| `tests/test_intake_state.py::test_s074_2_feedback_and_accepted_lines_carry_author_association_and_handed` | `tests/test_intake_state.py::test_s074_2_feedback_and_accepted_lines_carry_author_association_and_handed` |
| `tests/test_intake_state.py::test_an_opportunity_groups_its_members_instead_of_a_second_one` | `tests/test_intake_state.py::test_an_opportunity_groups_its_members_instead_of_a_second_one` |
| `tests/test_intake_state.py::test_a_request_in_two_live_opportunities_overlaps` | `tests/test_intake_state.py::test_a_request_in_two_live_opportunities_overlaps` |
| `tests/test_intake_state.py::test_the_maintainers_call_sets_each_opportunity_state` | `tests/test_intake_state.py::test_the_maintainers_call_sets_each_opportunity_state` |
| `tests/test_intake_state.py::test_an_old_comment_is_not_a_decline_reason` | `tests/test_intake_state.py::test_an_old_comment_is_not_a_decline_reason` |
| `tests/test_intake_state.py::test_a_later_reply_does_not_replace_the_decline_reason` | `tests/test_intake_state.py::test_a_later_reply_does_not_replace_the_decline_reason` |
| `tests/test_intake_state.py::test_a_roadmap_tracking_issue_is_not_feedback` | `tests/test_intake_state.py::test_a_roadmap_tracking_issue_is_not_feedback` |
| `tests/test_intake_state.py::test_a_declined_groups_members_are_never_proposed_again` | `tests/test_intake_state.py::test_a_declined_groups_members_are_never_proposed_again` |
| `tests/test_intake_state.py::test_discussions_count_when_enabled_outside_announcements` | `tests/test_intake_state.py::test_discussions_count_when_enabled_outside_announcements` |
| `tests/test_intake_state.py::test_no_discussions_query_when_they_are_off` | `tests/test_intake_state.py::test_no_discussions_query_when_they_are_off` |
| `tests/test_intake_state.py::test_more_than_100_labels_is_refused` | `tests/test_intake_state.py::test_more_than_100_labels_is_refused` |
| `tests/test_intake_state.py::test_intake_autonomy_defaults_to_propose_and_never_acts` | `tests/test_state_intake.py::test_s169_26_a_config_it_cant_read_refuses_the_run_before_any_call` |
| `tests/test_intake_state.py::test_a_request_triage_hands_over_is_feedback_until_an_opportunity_lists_it` | `tests/test_intake_state.py::test_a_request_triage_hands_over_is_feedback_until_an_opportunity_lists_it` |
| `tests/test_intake_state.py::test_s106_29_a_project_check_issue_is_no_feedback` | `tests/test_intake_state.py::test_s106_29_a_project_check_issue_is_no_feedback` |
| `tests/test_label_name_moved.py::test_s151_10_no_skill_script_compares_a_label_s_name` | `tests/test_label_name_moved.py::test_s151_10_no_skill_script_compares_a_label_s_name` |
| `tests/test_moves.py::test_s108_1_add_posts_the_relay_then_labels_the_issue_project` | `tests/test_project_moves.py::test_s108_2_a_move_posts_its_relay_and_moves_its_label` |
| `tests/test_moves.py::test_s108_2_each_move_posts_its_relay_and_moves_its_label` | `tests/test_project_moves.py::test_s108_2_a_move_posts_its_relay_and_moves_its_label` |
| `tests/test_moves.py::test_s108_11_without_the_apps_key_it_exits_2_and_writes_nothing` | `tests/test_forge_writer.py::test_s171_6_the_app_without_its_key_is_refused_before_any_call` |
| `tests/test_moves.py::test_s108_11_with_identity_none_it_exits_2_with_the_owners_choice` | `tests/test_relay_commands.py::test_s107_9_a_repo_whose_owner_lets_no_agent_write_is_refused_before_any_call` |
| `tests/test_moves.py::test_through_the_cli_focus_posts_the_relay_then_the_label` | `tests/test_project_moves.py::test_s108_2_a_move_posts_its_relay_and_moves_its_label` |
| `tests/test_moves.py::test_s108_12_through_the_cli_a_failed_label_exits_with_ghs_code` | `tests/test_relay_commands.py::test_s171_3_the_last_write_that_fails_is_the_one_a_retry_makes` |
| `tests/test_moves.py::test_through_the_cli_hold_creates_the_missing_label_then_relays_once` | `tests/test_project_moves.py::test_1828_a_label_the_repo_lacks_is_made_before_the_one_relay` |
| `tests/test_moves.py::test_through_the_cli_a_failed_label_create_exits_2_and_posts_no_relay` | `tests/test_project_moves.py::test_1828_a_label_that_cant_be_made_posts_no_relay_unless_a_concurrent_run_made_it` |
| `tests/test_moves.py::test_s108_5_check_files_the_check_issue_and_links_it_to_the_head` | `tests/test_s171_project_check.py::test_s108_5_check_files_the_check_issue_and_links_it_to_the_head` |
| `tests/test_moves.py::test_s108_6_a_missing_check_file_exits_2_before_any_read` | `tests/test_s171_project_check.py::test_s108_6_a_missing_file_and_every_bad_argument_are_refused_before_any_read` |
| `tests/test_moves.py::test_through_the_cli_check_files_the_issue_then_runs_chains_link` | `tests/test_s171_project_check.py::test_s108_5_check_files_the_check_issue_and_links_it_to_the_head` |
| `tests/test_moves.py::test_s108_15_an_opportunity_move_prints_what_it_wrote_and_reads_no_state` | `tests/test_relay_commands.py::test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write` |
| `tests/test_moves.py::test_s108_15_spec_107s_answer_prints_its_url_alone` | `tests/test_read_facts.py::test_s131_6_a_move_prints_no_state_line_and_runs_no_label_command` |
| `tests/test_open_items_skip_goals.py::test_1866_without_the_goal_triggers_no_goal_row_is_read_and_the_plans_rows_stay` | `tests/test_open_items_skip_goals.py::test_1866_without_the_goal_triggers_no_goal_row_is_read_and_the_plans_rows_stay` |
| `tests/test_open_items_skip_goals.py::test_1866_without_the_goal_triggers_the_goal_states_are_the_proposals_alone` | `tests/test_open_items_skip_goals.py::test_1866_without_the_goal_triggers_the_goal_states_are_the_proposals_alone` |
| `tests/test_open_items_skip_goals.py::test_1866_no_goal_triggers_goes_with_plans` | `tests/test_state_intake.py::test_s169_26_a_flag_it_cant_take_is_refused_before_any_call` |
| `tests/test_operations.py::test_s143_6_every_code_has_a_test_that_triggers_it` | `tests/test_operations.py::test_s143_6_every_code_has_a_test_that_triggers_it` |
| `tests/test_operations.py::test_s143_2_decision_answer_json_prints_one_result` | `tests/test_decision_note.py::test_s144_1_a_note_posts_its_marker_by_choice_and_until_and_moves_no_label` |
| `tests/test_operations.py::test_s143_2_note_and_veto_json_print_one_result` | `tests/test_decision_note.py::test_s144_1_a_note_posts_its_marker_by_choice_and_until_and_moves_no_label` |
| `tests/test_operations.py::test_s143_2_a_dry_run_json_carries_the_lines` | `tests/test_relay_commands.py::test_s171_4_a_dry_run_shows_the_comment_and_writes_nothing` |
| `tests/test_operations.py::test_s143_2_project_and_opportunity_moves_take_json` | `tests/test_project_moves.py::test_s108_2_a_move_posts_its_relay_and_moves_its_label` |
| `tests/test_operations.py::test_s143_3_a_refusal_json_prints_every_refusal_writes_nothing_and_exits_2` | `tests/test_decision_veto.py::test_s143_7_a_veto_with_no_decision_to_stop_is_refused` |
| `tests/test_operations.py::test_s143_3_without_json_each_refusal_line_starts_with_its_code` | `tests/test_operations.py::test_s143_1_refused_is_a_release_error_whose_fix_is_its_first_refusals` |
| `tests/test_operations.py::test_s143_5_a_failed_read_is_refused_as_failed` | `tests/test_relay_commands.py::test_s171_3_a_first_write_that_may_have_landed_says_so_and_a_retry_finds_it` |
| `tests/test_parallel_gh_reads.py::test_2287_intake_reads_each_connections_pages_beside_the_others` | `tests/test_parallel_gh_reads.py::test_2287_intake_reads_each_connections_pages_beside_the_others` |
| `tests/test_parallel_gh_reads.py::test_2287_intake_a_failed_read_stops_the_run_with_the_serial_runs_message` | `tests/test_parallel_gh_reads.py::test_2287_intake_a_failed_read_stops_the_run_with_the_serial_runs_message` |
| `tests/test_pinned_release.py::test_s031_4_intake_runs_the_pinned_cli_too` | struck: the direction is read in process, with no pinned CLI |
| `tests/test_plan_link_keeps_body.py::test_2100_an_accepted_filed_plan_linked_blocked_by_still_reads_filed` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_plan_skill.py::test_s028_15_the_filed_item_template_carries_the_marker_plans_py_reads` | `tests/test_plan_skill.py::test_s028_15_the_filed_item_template_carries_the_marker_plans_py_reads` |
| `tests/test_plan_skill.py::test_s028_15_the_commands_the_skill_names_exist` | `tests/test_plan_skill.py::test_s028_15_the_commands_the_skill_names_exist` |
| `tests/test_plan_skill.py::test_s105_11_the_skill_gives_the_goal_sections_lines_for_each_kind` | `tests/test_plan_skill.py::test_s105_11_the_skill_gives_the_goal_sections_lines_for_each_kind` |
| `tests/test_postponed_needs_reason.py::test_1766_intake_reads_the_label_as_triage_does` | `tests/test_postponed_needs_reason.py::test_1766_intake_reads_the_label_as_triage_does` |
| `tests/test_product_intake_skill_held.py::test_s101_11_opportunity_md_holds_the_held_comment` | `tests/test_product_intake_skill_held.py::test_s101_11_opportunity_md_holds_the_held_comment` |
| `tests/test_product_intake_skill_outcome.py::test_s097_10_plan_md_gives_the_outcome_template` | `tests/test_product_intake_skill_outcome.py::test_s097_10_plan_md_gives_the_outcome_template` |
| `tests/test_product_intake_skill_plan_hold.py::test_s098_16_the_skill_gives_the_recheck_step` | `tests/test_product_intake_skill_plan_hold.py::test_s098_16_the_skill_gives_the_recheck_step` |
| `tests/test_pypi_window.py::test_plans_whose_goals_pypi_doesnt_serve_raise_the_wait` | `tests/test_pypi_window.py::test_plans_whose_read_pypi_doesnt_serve_raises_the_wait` |
| `tests/test_pypi_window.py::test_the_intake_and_upstream_scripts_retry_the_pinned_cli_once` | `tests/test_pypi_window.py::test_the_intake_and_upstream_scripts_retry_the_pinned_cli_once` |
| `tests/test_queue_answer_by.py::test_s094_17_an_open_plan_carries_its_rows_answer_date` | `tests/test_queue_answer_by.py::test_s094_17_an_open_plan_carries_its_rows_answer_date` |
| `tests/test_queue_answer_by.py::test_s094_17_a_plan_no_longer_open_carries_null` | `tests/test_queue_answer_by.py::test_s094_17_a_plan_no_longer_open_carries_null` |
| `tests/test_queue_answer_by.py::test_s094_17_only_the_open_plans_carry_a_date` | `tests/test_queue_answer_by.py::test_s094_17_only_the_open_plans_carry_a_date` |
| `tests/test_queue_answer_by.py::test_s094_17_the_date_comes_from_the_row_not_from_the_prose` | `tests/test_queue_answer_by.py::test_s094_17_the_date_comes_from_the_row_not_from_the_prose` |
| `tests/test_read_only_checks_docs.py::test_2154_a_check_running_a_state_script_passes_the_bot_login` | `tests/test_read_only_checks_docs.py::test_2154_a_check_running_a_state_script_passes_the_bot_login` |
| `tests/test_s148_reads_in_process.py::test_intake_in_process_takes_its_own_threads_output_alone` | `tests/test_s148_reads_in_process.py::test_intake_in_process_takes_its_own_threads_output_alone` |
| `tests/test_s148_reads_in_process.py::test_the_watch_reads_intake_in_process_in_its_checkout` | `tests/test_s148_reads_in_process.py::test_the_watch_reads_intake_in_process_in_its_checkout` |
| `tests/test_s158_settle.py::test_s158_23_each_operations_run_deletes_the_rows_of_the_items_it_touched` | `tests/test_writers_follow.py::test_s158_23_no_row_shows_what_an_item_was_before_a_commands_write` |
| `tests/test_s158_settle.py::test_s158_23_a_dry_run_touches_nothing_and_drops_no_row` | `tests/test_decision_ask.py::test_s158_23_the_cached_item_follows_each_write_and_no_dry_run` |
| `tests/test_progress.py::test_s158_23_the_status_route_brings_the_cache_up_to_its_write` | `tests/test_progress.py::test_s158_23_the_status_route_brings_the_cache_up_to_its_write` |
| `tests/test_s158_settle.py::test_s158_23_done_requires_touched_and_settle_forgets_exactly_those` | `tests/test_s158_settle.py::test_s158_23_done_requires_touched_and_settle_forgets_exactly_those` |
| `tests/test_s158_settle.py::test_s158_7_a_lifecycle_moves_done_names_its_item` | `tests/test_relay_commands.py::test_s171_5_the_caches_row_shows_the_writes_that_landed` |
| `tests/test_s158_settle.py::test_s158_7_the_row_goes_after_the_moves_writes_and_the_move_reads_nothing_after_them` | `tests/test_relay_commands.py::test_s171_5_the_caches_row_shows_the_writes_that_landed`, `tests/test_relay_commands.py::test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write` |
| `tests/test_s160_ast_check.py::test_s160_21_no_reader_defines_a_retired_regex` | `tests/test_s160_ast_check.py::test_s160_21_no_reader_defines_a_retired_regex` |
| `tests/test_s160_ast_check.py::test_s160_21_every_body_read_flows_only_into_the_codec` | `tests/test_s160_ast_check.py::test_s160_21_every_body_read_flows_only_into_the_codec` |
| `tests/test_s166_forge_spawns.py::test_s166_28_no_gh_subprocess_outside_gh_call_and_the_named_exceptions` | `tests/test_s166_forge_spawns.py::test_s166_28_no_gh_subprocess_outside_gh_call_and_the_named_exceptions` |
| `tests/test_s169_goal_plan.py::test_s169_27_an_existing_items_reference_is_in_ascii_digits` | `tests/test_s169_goal_plan.py::test_s169_27_an_existing_items_reference_is_in_ascii_digits` |
| `tests/test_s169_plan_section.py::test_s169_12_changed_two_plans_for_intake_and_test_proof` | `tests/test_s169_plan_section.py::test_s169_12_changed_two_plans_for_intake_and_test_proof` |
| `tests/test_s3415_refusal_reason.py::test_3415_intake_names_why_product_show_refused` | struck: `state intake` reads the direction in this process, with no `product show` child to refuse |
| `tests/test_scripts_all_in_package.py::test_s148_9_fleet_runs_each_child_as_its_package_command` | `tests/test_scripts_all_in_package.py::test_s148_9_fleet_runs_each_child_as_its_package_command` |
| `tests/test_scripts_all_in_package.py::test_s148_9_the_merge_gate_and_intake_read_their_siblings_by_import` | struck: the merge gate is a command since spec 171, with no sibling scripts |
| `tests/test_state_triage.py::test_s169_19_intake_stops_on_a_room_it_cant_read` | struck: the room is a field of the triage read's result, never parsed |
| `tests/test_state_triage.py::test_s169_19_no_other_module_runs_the_command` | `tests/test_state_triage.py::test_s169_19_no_other_module_runs_the_command` |
| `tests/test_state_triage.py::test_s169_19_intake_hands_its_config_to_the_room_read` | `tests/test_state_intake.py::test_s169_26_under_wip_the_room_is_triages` |
| `tests/test_status_comment_readers.py::test_s090_6_watch_states_intake_rows_read_the_same_with_a_status_comment` | `tests/test_status_comment_readers.py::test_s090_6_watch_states_intake_rows_read_the_same_with_a_status_comment` |
| `tests/test_status_json_time.py::test_2256_the_full_report_runs_triage_state_and_intake_state_at_once` | `tests/test_status_json_time.py::test_2256_the_full_report_runs_triage_state_and_intake_state_at_once` |
| `tests/test_status_json_time.py::test_2256_the_rows_are_the_same_whichever_read_ends_last` | `tests/test_status_json_time.py::test_2256_the_rows_are_the_same_whichever_read_ends_last` |
| `tests/test_status_json_time.py::test_2256_the_full_report_is_byte_identical_over_runs` | `tests/test_status_json_time.py::test_2256_the_full_report_is_byte_identical_over_runs` |
| `tests/test_status_json_time.py::test_2256_a_failing_triage_read_still_ends_the_watch_with_its_own_message` | `tests/test_status_json_time.py::test_2256_a_failing_triage_read_still_ends_the_watch_with_its_own_message` |
| `tests/test_status_json_time.py::test_2256_a_failing_intake_read_still_ends_the_watch_with_its_own_message` | `tests/test_status_json_time.py::test_2256_a_failing_intake_read_still_ends_the_watch_with_its_own_message` |
| `tests/test_status_json_time.py::test_2256_metrics_reads_the_releases_at_once_and_measures_the_same` | `tests/test_status_json_time.py::test_2256_metrics_reads_the_releases_at_once_and_measures_the_same` |
| `tests/test_status_plan_filed.py::test_1724_the_watch_carries_an_unlinked_filed_plan_report_only` | `tests/test_status_plan_filed.py::test_1724_the_watch_carries_an_unlinked_filed_plan_report_only` |
| `tests/test_status_plan_filed.py::test_1724_the_plan_filed_row_trusts_a_plan_as_plan_open_does` | `tests/test_status_plan_filed.py::test_1724_the_plan_filed_row_trusts_a_plan_as_plan_open_does` |
| `tests/test_status_plan_filed.py::test_1724_once_its_work_closed_the_plans_row_reads_plan_done` | `tests/test_status_plan_filed.py::test_1724_once_its_work_closed_the_plans_row_reads_plan_done` |
| `tests/test_status_plan_filed_summary.py::test_1787_a_plan_filed_row_lists_nothing_under_other` | `tests/test_status_plan_filed_summary.py::test_1787_a_plan_filed_row_lists_nothing_under_other` |
| `tests/test_status_plan_hold.py::test_s098_12_status_waits_on_you_only_for_the_rechecked_plan` | `tests/test_status_plan_hold.py::test_s098_12_status_waits_on_you_only_for_the_rechecked_plan` |
| `tests/test_status_plan_waits.py::test_intake_names_a_plans_openers_association` | `tests/test_status_plan_waits.py::test_intake_names_a_plans_openers_association` |
| `tests/test_status_records.py::test_s094_6_triage_state_marks_proposals_and_the_requests_an_opportunity_names` | `tests/test_status_records.py::test_s094_6_triage_state_marks_proposals_and_the_requests_an_opportunity_names` |
| `tests/test_triage_state.py::test_2073_the_apps_goal_proposal_is_noted_as_the_apps` | `tests/test_triage_state.py::test_2073_the_apps_goal_proposal_is_noted_as_the_apps` |
| `tests/test_watch_deployments.py::test_973_a_forbidden_deployments_read_is_one_notice_row_and_the_report_stands` | `tests/test_watch_deployments.py::test_973_a_forbidden_deployments_read_is_one_notice_row_and_the_report_stands` |
| `tests/test_watch_deployments.py::test_973_any_other_deployments_failure_still_stops_the_watch` | `tests/test_watch_deployments.py::test_973_any_other_deployments_failure_still_stops_the_watch` |
| `tests/test_watch_deployments.py::test_973_readable_deployments_give_no_forbidden_row` | `tests/test_watch_deployments.py::test_973_readable_deployments_give_no_forbidden_row` |
| `tests/test_watch_feedback.py::test_s074_3_intake_state_runs_without_plans_and_with_them` | `tests/test_watch_feedback.py::test_s074_3_intake_is_read_without_plans_and_with_them` |
| `tests/test_watch_feedback.py::test_s074_3_the_watch_runs_intake_state_on_a_checkout_without_a_direction` | `tests/test_watch_feedback.py::test_s074_3_the_watch_runs_intake_state_on_a_checkout_without_a_direction` |
| `tests/test_watch_feedback.py::test_s074_3_a_failing_intake_state_run_stops_the_watch_with_exit_2` | `tests/test_watch_feedback.py::test_s074_3_a_failing_intake_state_run_stops_the_watch_with_exit_2` |
| `tests/test_watch_feedback.py::test_s074_4_spec_due_names_every_accepted_opportunity_oldest_first` | `tests/test_watch_feedback.py::test_s074_4_spec_due_names_every_accepted_opportunity_oldest_first` |
| `tests/test_watch_feedback.py::test_s074_4_the_full_report_lists_spec_due` | `tests/test_watch_feedback.py::test_s074_4_the_full_report_lists_spec_due` |
| `tests/test_watch_feedback.py::test_s074_5_feedback_due_names_the_requests_handed_over_a_day_ago_oldest_hand_off_first` | `tests/test_watch_feedback.py::test_s074_5_feedback_due_names_the_requests_handed_over_a_day_ago_oldest_hand_off_first` |
| `tests/test_watch_feedback.py::test_s074_5_the_full_report_lists_only_the_request_handed_over_two_days_ago` | `tests/test_watch_feedback.py::test_s074_5_the_full_report_lists_only_the_request_handed_over_two_days_ago` |
| `tests/test_watch_feedback.py::test_s074_5_a_malformed_feedback_line_is_refused` | struck: the watch takes the read's typed rows in this process, so no printed line can come out malformed |
| `tests/test_watch_feedback.py::test_s074_5_intake_states_first_line_must_be_its_autonomy_line` | struck: the watch takes the read's typed rows in this process, so no printed line can come out malformed |
| `tests/test_watch_feedback.py::test_s074_6_feedback_due_is_report_only_under_observe` | `tests/test_watch_feedback.py::test_s074_6_feedback_due_is_report_only_under_observe` |
| `tests/test_watch_feedback.py::test_s074_6_spec_due_prints_in_every_read_and_feedback_due_only_where_its_level_lets_it` | `tests/test_watch_feedback.py::test_s074_6_spec_due_prints_in_every_read_and_feedback_due_only_where_its_level_lets_it` |
| `tests/test_watch_feedback.py::test_s074_6_an_observe_feedback_due_alone_changes_no_exit_code` | `tests/test_watch_feedback.py::test_s074_6_an_observe_feedback_due_alone_changes_no_exit_code` |
| `tests/test_watch_feedback.py::test_s074_7_an_outsiders_request_or_opportunity_is_in_untrusted_and_no_row` | `tests/test_watch_feedback.py::test_s074_7_an_outsiders_request_or_opportunity_is_in_untrusted_and_no_row` |
| `tests/test_watch_feedback.py::test_s074_7_the_full_report_lists_an_outsiders_request_in_untrusted` | `tests/test_watch_feedback.py::test_s074_7_the_full_report_lists_an_outsiders_request_in_untrusted` |
| `tests/test_watch_feedback.py::test_s074_8_a_tick_takes_them_from_the_sweep_and_hands_the_first_not_handed` | `tests/test_watch_feedback.py::test_s074_8_a_tick_takes_them_from_the_sweep_and_hands_the_first_not_handed` |
| `tests/test_watch_feedback.py::test_s074_9_no_row_holds_an_issues_title_or_body` | `tests/test_watch_feedback.py::test_s074_9_no_row_holds_an_issues_title_or_body` |
| `tests/test_watch_feedback.py::test_s074_9_the_rows_are_built_from_numbers_only` | `tests/test_watch_feedback.py::test_s074_9_the_rows_are_built_from_numbers_only` |
| `tests/test_watch_feedback_outcomes.py::test_s101_10_a_held_request_makes_no_feedback_due_until_it_reads_new_feedback_again` | `tests/test_watch_feedback_outcomes.py::test_s101_10_a_held_request_makes_no_feedback_due_until_it_reads_new_feedback_again` |
| `tests/test_watch_gate_idle.py::test_s061_20_the_full_report_gives_the_two_gate_idle_rows` | `tests/test_watch_gate_idle.py::test_s061_20_the_full_report_gives_the_two_gate_idle_rows` |
| `tests/test_watch_gate_idle.py::test_s061_21_a_gate_idle_row_is_no_agents_and_changes_no_exit_code` | `tests/test_watch_gate_idle.py::test_s061_21_a_gate_idle_row_is_no_agents_and_changes_no_exit_code` |
| `tests/test_watch_gate_idle.py::test_s061_21_tier_sweep_and_host_reads_print_no_gate_idle_row` | `tests/test_watch_gate_idle.py::test_s061_21_tier_sweep_and_host_reads_print_no_gate_idle_row` |
| `tests/test_watch_gate_idle.py::test_s061_21_no_handed_json_or_no_idle_hand_gives_no_row` | `tests/test_watch_gate_idle.py::test_s061_21_no_handed_json_or_no_idle_hand_gives_no_row` |
| `tests/test_watch_gate_idle.py::test_s061_20_the_hands_are_read_from_the_gate_folders_state_directory` | `tests/test_watch_gate_idle.py::test_s061_20_the_hands_are_read_from_the_gate_folders_state_directory` |
| `tests/test_watch_gate_idle.py::test_s061_22_the_watch_exits_2_on_a_malformed_handed_json` | `tests/test_watch_gate_idle.py::test_s061_22_the_watch_exits_2_on_a_malformed_handed_json` |
| `tests/test_watch_goal_report.py::test_s110_3_goals_lists_each_goal_in_the_directions_order` | `tests/test_watch_goal_report.py::test_s110_3_goals_lists_each_goal_in_the_directions_order` |
| `tests/test_watch_goal_report.py::test_s110_3_a_goal_of_kind_goal_shows_its_spec_106_state` | `tests/test_watch_goal_report.py::test_s110_3_a_goal_of_kind_goal_shows_its_spec_106_state` |
| `tests/test_watch_goal_report.py::test_s110_3_no_goal_report_line_gives_no_goals_row` | `tests/test_watch_goal_report.py::test_s110_3_no_goal_report_line_gives_no_goals_row` |
| `tests/test_watch_goal_report.py::test_s110_3_the_lines_are_intake_states_own` | `tests/test_watch_goal_report.py::test_s110_3_the_lines_are_intake_states_own` |
| `tests/test_watch_goal_report.py::test_s110_4_goals_adds_nothing_to_the_exit_code_and_is_no_agents` | `tests/test_watch_goal_report.py::test_s110_4_goals_adds_nothing_to_the_exit_code_and_is_no_agents` |
| `tests/test_watch_goal_report.py::test_s110_4_a_tier_or_sweep_read_prints_no_goals_row` | `tests/test_watch_goal_report.py::test_s110_4_a_tier_or_sweep_read_prints_no_goals_row` |
| `tests/test_watch_goal_report.py::test_s110_5_a_malformed_goal_report_line_stops_the_watch` | struck: the watch takes the read's typed rows in this process, so no printed line can come out malformed |
| `tests/test_watch_goal_report.py::test_s110_5_a_goal_report_line_missing_a_key_stops_the_watch` | struck: the watch takes the read's typed rows in this process, so no printed line can come out malformed |
| `tests/test_watch_goal_report.py::test_s110_5_a_well_formed_line_reads` | `tests/test_watch_goal_report.py::test_s110_5_a_well_formed_line_reads` |
| `tests/test_watch_goal_report.py::test_s110_6_a_met_and_a_stalled_goal_are_due` | `tests/test_watch_goal_report.py::test_s110_6_a_met_and_a_stalled_goal_are_due` |
| `tests/test_watch_goal_report.py::test_s110_6_who_is_never_due` | `tests/test_watch_goal_report.py::test_s110_6_who_is_never_due` |
| `tests/test_watch_goal_report.py::test_s110_6_a_goal_met_and_stalled_is_listed_once_as_met` | `tests/test_watch_goal_report.py::test_s110_6_a_goal_met_and_stalled_is_listed_once_as_met` |
| `tests/test_watch_goal_report.py::test_s110_7_a_trusted_open_or_declined_proposal_leaves_the_row` | `tests/test_watch_goal_report.py::test_s110_7_a_trusted_open_or_declined_proposal_leaves_the_row` |
| `tests/test_watch_goal_report.py::test_s110_7_an_outsiders_or_completed_proposal_leaves_the_goal_due` | `tests/test_watch_goal_report.py::test_s110_7_an_outsiders_or_completed_proposal_leaves_the_goal_due` |
| `tests/test_watch_goal_report.py::test_s110_7_an_unreadable_search_line_stops_the_watch` | `tests/test_watch_goal_report.py::test_s110_7_an_unreadable_search_line_stops_the_watch` |
| `tests/test_watch_goal_report.py::test_s110_8_the_full_report_still_prints_direction_due_and_a_stalled_goals_plan` | `tests/test_watch_goal_report.py::test_s110_8_the_full_report_still_prints_direction_due_and_a_stalled_goals_plan` |
| `tests/test_watch_goal_states.py::test_s106_26_the_plans_row_lists_every_spec_106_action` | `tests/test_watch_goal_states.py::test_s106_26_the_plans_row_lists_every_spec_106_action` |
| `tests/test_watch_goal_states.py::test_s106_26_the_watch_knows_every_state_intake_prints` | `tests/test_watch_goal_states.py::test_s106_26_the_watch_knows_every_state_intake_prints` |
| `tests/test_watch_goal_states.py::test_s106_26_an_outsiders_opportunity_or_plan_starts_no_session` | `tests/test_watch_goal_states.py::test_s106_26_an_outsiders_opportunity_or_plan_starts_no_session` |
| `tests/test_watch_goal_states.py::test_s106_26_an_opportunity_row_without_its_opener_is_refused` | struck: the watch takes the read's typed rows in this process, so no printed line can come out malformed |
| `tests/test_watch_goal_states.py::test_1743_intake_level_reads_the_autonomy_line_and_its_overdue_plans` | struck: the read's typed rows carry the level, so no autonomy line crosses a process to be read or refused |
| `tests/test_watch_item.py::test_the_fixture_has_a_row_of_each_kind_the_gate_reads` | `tests/test_watch_item.py::test_the_fixture_has_a_row_of_each_kind_the_gate_reads` |
| `tests/test_watch_item.py::test_1831_an_item_read_of_the_heads_alone_runs_intake_state_with_projects` | `tests/test_watch_item.py::test_1831_without_a_direction_intake_reads_no_plan_and_no_project` |
| `tests/test_watch_plan_hold.py::test_s098_15_the_plans_row_lists_plan_hold_met_as_an_action` | `tests/test_watch_plan_hold.py::test_s098_15_the_plans_row_lists_plan_hold_met_as_an_action` |
| `tests/test_watch_plan_hold.py::test_s098_15_a_held_plan_alone_makes_no_plans_row` | `tests/test_watch_plan_hold.py::test_s098_15_a_held_plan_alone_makes_no_plans_row` |
| `tests/test_watch_plan_hold.py::test_s098_15_shipmill_gate_starts_a_session_for_plan_hold_met` | `tests/test_watch_plan_hold.py::test_s098_15_shipmill_gate_starts_a_session_for_plan_hold_met` |
| `tests/test_watch_plan_hold.py::test_s098_10_a_goal_whose_only_open_plan_is_held_reads_no_plan_due` | `tests/test_watch_plan_hold.py::test_s098_10_a_goal_whose_only_open_plan_is_held_reads_no_plan_due` |
| `tests/test_watch_plan_hold.py::test_s098_10_shipmill_gate_starts_no_session_for_a_held_plan` | `tests/test_watch_plan_hold.py::test_s098_10_shipmill_gate_starts_no_session_for_a_held_plan` |
| `tests/test_watch_plan_hold.py::test_s098_15_a_rechecked_plan_waits_on_the_maintainer_again` | `tests/test_watch_plan_hold.py::test_s098_15_a_rechecked_plan_waits_on_the_maintainer_again` |
| `tests/test_watch_plans.py::test_s028_13_the_sweeps_plans_row_carries_no_plan_due` | `tests/test_watch_plans.py::test_s028_13_the_sweeps_plans_row_carries_no_plan_due` |
| `tests/test_watch_plans.py::test_s028_13_the_watch_runs_intake_state_in_the_checkout` | `tests/test_watch_plans.py::test_s028_13_the_watch_has_intake_read_the_checkout` |
| `tests/test_watch_plans.py::test_s028_18_the_watch_passes_the_role_flags_to_intake_state` | `tests/test_watch_plans.py::test_s028_18_the_watch_has_intake_count_the_role_flags_maintainers` |
| `tests/test_watch_plans.py::test_s028_13_a_plan_row_names_its_opener` | `tests/test_watch_plans.py::test_s028_13_a_plan_row_names_its_opener` |
| `tests/test_watch_plans.py::test_s028_14_intake_never_reads_a_goal_plan_issue_as_feedback` | `tests/test_watch_plans.py::test_s028_14_intake_never_reads_a_goal_plan_issue_as_feedback` |
| `tests/test_watch_plans.py::test_s097_9_intakes_plan_done_row_reads_as_a_plan_line` | `tests/test_watch_plans.py::test_s097_9_intakes_plan_done_row_reads_as_a_plan_line` |
| `tests/test_watch_plans.py::test_s096_13_the_plans_row_lists_a_partial_and_an_unclear_accept_and_no_filed_or_asked_plan` | `tests/test_watch_plans.py::test_s096_13_the_plans_row_lists_a_partial_and_an_unclear_accept_and_no_filed_or_asked_plan` |
| `tests/test_watch_plans.py::test_s096_13_shipmill_gate_starts_a_session_for_a_partial_accept` | `tests/test_watch_plans.py::test_s096_13_shipmill_gate_starts_a_session_for_a_partial_accept` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1417, a component's plans read of its own goals, whatever its home says | `tests/test_state_intake.py::test_1417_a_component_reads_its_own_goals_whatever_its_home_says` |
| #2270, the direction read at `origin/HEAD`, not in a lagging working tree | `tests/test_intake_direction_origin.py::test_2270_a_run_in_a_lagging_checkout_reads_each_plan_open_with_its_date` |
| #1866, no goal row nor goal report under `--no-goal-triggers` | `tests/test_state_intake.py::test_s169_26_triages_room_and_the_goals_report_are_read_only_for_the_goals_triggers` |
| #1979 and #1995, the reads run beside each other with the serial run's rows and failures | `tests/test_intake_reads_parallel.py::test_1979_a_failed_read_stops_the_run_with_the_serial_runs_message` |
| #2502, the config the gate read, in the place of the checkout's | `tests/test_gate_config_once.py::test_2502_intake_with_config_reads_that_config_and_never_the_checkouts` |
| #3415, a refused goal report whose reason was lost | `tests/test_state_intake.py::test_s169_26_a_report_of_no_direction_is_a_refusal` |
| #2879, a read in the watch's process runs its children with the watch's own environment | `tests/test_s148_reads_in_process.py::test_the_watch_reads_intake_in_process_in_its_checkout` |
| #597, a pinned release PyPI doesn't have yet is waited for, now by the home's read alone | `tests/test_pypi_window.py::test_the_intake_and_upstream_scripts_retry_the_pinned_cli_once` |
| Q-1, a run with no answer is no empty read for an old reader | `tests/test_state_intake.py::test_s169_26_a_run_with_no_answer_is_no_empty_read_for_an_old_reader` |
