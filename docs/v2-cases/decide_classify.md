# `decide classify`

Spec 171's slice 2 (S-171-9, S-171-10). The old tests keep their files and names, and run the moved command
or its rules. The two parsers of `[decisions]` are one (R-13), so the script's own cases are the parser's.
`tests/test_s171_decide.py` holds changes with the level, zones and exit code 0.409.0 gave.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_decide_cli.py::test_s030_6_classify_files_detects_direction_and_security_and_nothing_for_code` | `tests/test_decide_cli.py::test_s030_6_classify_files_detects_direction_and_security_and_nothing_for_code` |
| `tests/test_decide_cli.py::test_s030_6_the_strictest_level_wins_and_each_zone_has_its_reason` | `tests/test_decide_cli.py::test_s030_6_the_strictest_level_wins_and_each_zone_has_its_reason` |
| `tests/test_decide_cli.py::test_s030_6_paths_alone_count_the_config_as_both_of_its_zones` | `tests/test_decide_cli.py::test_s030_6_paths_alone_count_the_config_as_both_of_its_zones` |
| `tests/test_decide_cli.py::test_s030_6_classify_text_form` | `tests/test_decide_cli.py::test_s030_6_classify_text_form` |
| `tests/test_decide_cli.py::test_s030_6_a_path_outside_the_repo_is_refused` | `tests/test_decide_cli.py::test_s030_6_a_path_outside_the_repo_is_refused` |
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
| `tests/test_decide_cli.py::test_s067_4_gh_reads_a_spec_for_issue_with_its_state_labels_author_and_body` | `tests/test_decide_cli.py::test_s067_4_gh_reads_a_spec_for_issue_with_its_state_labels_author_and_body` |
| `tests/test_decide_cli.py::test_s067_5_a_spec_for_issue_github_has_not_stays_scope_rather_than_exiting_2` | `tests/test_decide_cli.py::test_s067_5_a_spec_for_issue_github_has_not_stays_scope_rather_than_exiting_2` |
| `tests/test_decide_cli.py::test_s067_5_a_field_gh_gives_no_readable_value_for_reads_as_none` | `tests/test_decide_cli.py::test_s067_5_a_field_gh_gives_no_readable_value_for_reads_as_none` |
| `tests/test_decide_cli.py::test_s030_8_a_changelog_line_under_a_major_heading_is_contract_change` | `tests/test_decide_cli.py::test_s030_8_a_changelog_line_under_a_major_heading_is_contract_change` |
| `tests/test_decide_cli.py::test_s030_8_a_fragment_under_a_major_heading_is_contract_change` | `tests/test_decide_cli.py::test_s030_8_a_fragment_under_a_major_heading_is_contract_change` |
| `tests/test_decide_cli.py::test_s030_8_a_path_a_base_review_glob_covers_is_protected` | `tests/test_decide_cli.py::test_s030_8_a_path_a_base_review_glob_covers_is_protected` |
| `tests/test_decide_cli.py::test_s030_8_a_review_glob_only_the_pull_request_adds_protects_nothing` | `tests/test_decide_cli.py::test_s030_8_a_review_glob_only_the_pull_request_adds_protects_nothing` |
| `tests/test_decide_cli.py::test_s030_9_the_levels_come_from_the_ref_never_from_the_change` | `tests/test_decide_cli.py::test_s030_9_the_levels_come_from_the_ref_never_from_the_change` |
| `tests/test_decide_cli.py::test_s030_9_a_ref_the_checkout_lacks_exits_2` | `tests/test_decide_cli.py::test_s030_9_a_ref_the_checkout_lacks_exits_2` |
| `tests/test_decide_cli.py::test_s030_10_candidates_list_active_decisions_covering_a_changed_path_and_never_as_zones` | `tests/test_decide_cli.py::test_s030_10_candidates_list_active_decisions_covering_a_changed_path_and_never_as_zones` |
| `tests/test_decide_cli.py::test_s030_10_without_a_log_there_are_no_candidates` | `tests/test_decide_cli.py::test_s030_10_without_a_log_there_are_no_candidates` |
| `tests/test_decide_cli.py::test_s030_8_gh_reads_the_merge_base_the_head_and_every_file_with_its_patch` | `tests/test_decide_cli.py::test_s030_8_gh_reads_the_merge_base_the_head_and_every_file_with_its_patch` |
| `tests/test_decide_cli.py::test_s030_8_a_pure_rename_has_an_empty_diff_and_classifies` | `tests/test_decide_cli.py::test_s030_8_a_pure_rename_has_an_empty_diff_and_classifies` |
| `tests/test_decide_cli.py::test_s030_8_gh_reads_a_pure_rename_as_an_empty_patch` | `tests/test_decide_cli.py::test_s030_8_gh_reads_a_pure_rename_as_an_empty_patch` |
| `tests/test_decide_cli.py::test_s030_8_a_missing_diff_for_a_file_a_rule_reads_exits_2` | `tests/test_decide_cli.py::test_s030_8_a_missing_diff_for_a_file_a_rule_reads_exits_2` |
| `tests/test_decide_cli.py::test_s057_5_a_part_sets_its_paths_level_and_classify_names_where_it_came_from` | `tests/test_decide_cli.py::test_s057_5_a_part_sets_its_paths_level_and_classify_names_where_it_came_from` |
| `tests/test_decide_cli.py::test_s057_5_the_text_reason_ends_with_the_part_that_set_the_level` | `tests/test_decide_cli.py::test_s057_5_the_text_reason_ends_with_the_part_that_set_the_level` |
| `tests/test_decide_cli.py::test_s057_5_a_zone_level_the_config_sets_reads_source_config_and_a_pathless_zone_lists_no_paths` | `tests/test_decide_cli.py::test_s057_5_a_zone_level_the_config_sets_reads_source_config_and_a_pathless_zone_lists_no_paths` |
| `tests/test_decide_cli.py::test_s057_6_the_strictest_level_among_the_paths_and_the_matching_parts_wins` | `tests/test_decide_cli.py::test_s057_6_the_strictest_level_among_the_paths_and_the_matching_parts_wins` |
| `tests/test_decide_cli.py::test_s057_6_a_protected_part_raises_its_paths_above_the_zone_level` | `tests/test_decide_cli.py::test_s057_6_a_protected_part_raises_its_paths_above_the_zone_level` |
| `tests/test_decide_cli.py::test_s057_7_a_part_never_adds_a_zone` | `tests/test_decide_cli.py::test_s057_7_a_part_never_adds_a_zone` |
| `tests/test_decide_cli.py::test_s057_8_a_pull_request_that_adds_a_part_is_judged_by_the_bases_parts` | `tests/test_decide_cli.py::test_s057_8_a_pull_request_that_adds_a_part_is_judged_by_the_bases_parts` |
| `tests/test_classify.py::test_d99_raising_land_is_decision_policy` | `tests/test_classify.py::test_d99_raising_land_is_decision_policy` |
| `tests/test_classify.py::test_d99_the_reason_names_each_raised_stage` | `tests/test_classify.py::test_d99_the_reason_names_each_raised_stage` |
| `tests/test_classify.py::test_d99_lowering_a_level_stays_security` | `tests/test_classify.py::test_d99_lowering_a_level_stays_security` |
| `tests/test_classify.py::test_d99_a_reorder_or_a_comment_keeps_the_levels` | `tests/test_classify.py::test_d99_a_reorder_or_a_comment_keeps_the_levels` |
| `tests/test_classify.py::test_d99_writing_land_act_is_a_raise_whatever_the_prompt_says` | `tests/test_classify.py::test_d99_writing_land_act_is_a_raise_whatever_the_prompt_says` |
| `tests/test_classify.py::test_d99_a_prompt_that_starts_to_land_raises_no_level` | `tests/test_classify.py::test_d99_a_prompt_that_starts_to_land_raises_no_level` |
| `tests/test_classify.py::test_d99_upgrade_and_revert_are_stages_too` | `tests/test_classify.py::test_d99_upgrade_and_revert_are_stages_too` |
| `tests/test_classify.py::test_d99_a_deploy_stage_rises_or_comes_at_its_default` | `tests/test_classify.py::test_d99_a_deploy_stage_rises_or_comes_at_its_default` |
| `tests/test_classify.py::test_d99_an_added_config_is_read_against_the_defaults` | `tests/test_classify.py::test_d99_an_added_config_is_read_against_the_defaults` |
| `tests/test_classify.py::test_d99_levels_that_cant_be_read_count_as_a_raise` | `tests/test_classify.py::test_d99_levels_that_cant_be_read_count_as_a_raise` |
| `tests/test_classify_sandbox.py::test_s087_11_an_added_entry_is_security_at_ask_under_security_notify` | `tests/test_classify_sandbox.py::test_s087_11_an_added_entry_is_security_at_ask_under_security_notify` |
| `tests/test_classify_sandbox.py::test_s087_11_a_new_sandbox_table_is_a_widening` | `tests/test_classify_sandbox.py::test_s087_11_a_new_sandbox_table_is_a_widening` |
| `tests/test_classify_sandbox.py::test_s087_11_an_entry_added_beside_one_removed_still_asks` | `tests/test_classify_sandbox.py::test_s087_11_an_entry_added_beside_one_removed_still_asks` |
| `tests/test_classify_sandbox.py::test_s087_11_only_removing_entries_follows_decisions_security` | `tests/test_classify_sandbox.py::test_s087_11_only_removing_entries_follows_decisions_security` |
| `tests/test_classify_sandbox.py::test_s087_11_a_reorder_widens_nothing` | `tests/test_classify_sandbox.py::test_s087_11_a_reorder_widens_nothing` |
| `tests/test_classify_sandbox.py::test_s087_11_never_stays_never` | `tests/test_classify_sandbox.py::test_s087_11_never_stays_never` |
| `tests/test_classify_sandbox.py::test_s087_11_a_head_that_doesnt_parse_asks` | `tests/test_classify_sandbox.py::test_s087_11_a_head_that_doesnt_parse_asks` |
| `tests/test_classify_sandbox.py::test_s087_11_an_added_config_with_a_sandbox_asks` | `tests/test_classify_sandbox.py::test_s087_11_an_added_config_with_a_sandbox_asks` |
| `tests/test_classify_sandbox.py::test_s087_11_sandbox_added_compares_raw_entries` | `tests/test_classify_sandbox.py::test_s087_11_sandbox_added_compares_raw_entries` |
| `tests/test_classify_sandbox.py::test_s087_11_an_earned_bound_never_lowers_a_widening` | `tests/test_classify_sandbox.py::test_s087_11_an_earned_bound_never_lowers_a_widening` |
| `tests/test_classify_sandbox.py::test_s087_11_a_grant_entry_or_local_ports_true_is_security_at_ask_under_security_notify` | `tests/test_classify_sandbox.py::test_s087_11_a_grant_entry_or_local_ports_true_is_security_at_ask_under_security_notify` |
| `tests/test_classify_sandbox.py::test_s087_11_local_ports_false_or_a_removed_grant_entry_follows_decisions_security` | `tests/test_classify_sandbox.py::test_s087_11_local_ports_false_or_a_removed_grant_entry_follows_decisions_security` |
| `tests/test_classify_sandbox.py::test_s087_11_sandbox_added_reads_the_grant_and_local_ports_raw` | `tests/test_classify_sandbox.py::test_s087_11_sandbox_added_reads_the_grant_and_local_ports_raw` |
| `tests/test_deploy_step.py::test_s063_2_a_changed_job_of_an_environments_workflow_with_no_proof_is_deploy_step` | `tests/test_deploy_step.py::test_s063_2_a_changed_job_of_an_environments_workflow_with_no_proof_is_deploy_step` |
| `tests/test_deploy_step.py::test_s063_2_the_level_is_the_bases_never_the_changes` | `tests/test_deploy_step.py::test_s063_2_the_level_is_the_bases_never_the_changes` |
| `tests/test_deploy_step.py::test_s063_3_an_environment_key_at_the_base_or_the_head_makes_a_deploy_workflow` | `tests/test_deploy_step.py::test_s063_3_an_environment_key_at_the_base_or_the_head_makes_a_deploy_workflow` |
| `tests/test_deploy_step.py::test_s063_3_a_workflow_with_neither_beside_a_deploy_workflow_names_only_the_deploy_one` | `tests/test_deploy_step.py::test_s063_3_a_workflow_with_neither_beside_a_deploy_workflow_names_only_the_deploy_one` |
| `tests/test_deploy_step.py::test_s063_4_a_change_inside_one_job_names_that_job_alone` | `tests/test_deploy_step.py::test_s063_4_a_change_inside_one_job_names_that_job_alone` |
| `tests/test_deploy_step.py::test_s063_4_a_removed_line_is_placed_by_the_bases_numbers` | `tests/test_deploy_step.py::test_s063_4_a_removed_line_is_placed_by_the_bases_numbers` |
| `tests/test_deploy_step.py::test_s063_4_a_change_outside_every_job_names_every_job` | `tests/test_deploy_step.py::test_s063_4_a_change_outside_every_job_names_every_job` |
| `tests/test_deploy_step.py::test_s063_4_an_added_renamed_or_unpatched_file_names_every_job` | `tests/test_deploy_step.py::test_s063_4_an_added_renamed_or_unpatched_file_names_every_job` |
| `tests/test_deploy_step.py::test_s063_4_a_removed_file_or_a_removed_job_names_none` | `tests/test_deploy_step.py::test_s063_4_a_removed_file_or_a_removed_job_names_none` |
| `tests/test_deploy_step.py::test_s063_5_a_run_of_the_same_file_and_content_with_every_leg_green_covers_the_jobs` | `tests/test_deploy_step.py::test_s063_5_a_run_of_the_same_file_and_content_with_every_leg_green_covers_the_jobs` |
| `tests/test_deploy_step.py::test_s063_5_an_attempt_url_reads_that_attempt_and_a_job_url_the_latest` | `tests/test_deploy_step.py::test_s063_5_an_attempt_url_reads_that_attempt_and_a_job_url_the_latest` |
| `tests/test_deploy_step.py::test_s063_5_every_request_classify_makes_is_a_get` | `tests/test_deploy_step.py::test_s063_5_every_request_classify_makes_is_a_get` |
| `tests/test_deploy_step.py::test_s063_6_a_run_whose_job_didnt_succeed_doesnt_cover_it` | `tests/test_deploy_step.py::test_s063_6_a_run_whose_job_didnt_succeed_doesnt_cover_it` |
| `tests/test_deploy_step.py::test_s063_6_a_run_of_another_path_content_or_repo_doesnt_count_and_says_why` | `tests/test_deploy_step.py::test_s063_6_a_run_of_another_path_content_or_repo_doesnt_count_and_says_why` |
| `tests/test_deploy_step.py::test_s063_6_a_run_url_outside_a_proof_line_or_in_a_fence_isnt_read` | `tests/test_deploy_step.py::test_s063_6_a_run_url_outside_a_proof_line_or_in_a_fence_isnt_read` |
| `tests/test_deploy_step.py::test_s063_6_a_job_another_named_run_covers_is_not_named` | `tests/test_deploy_step.py::test_s063_6_a_job_another_named_run_covers_is_not_named` |
| `tests/test_deploy_step.py::test_s063_7_files_names_a_deploy_workflow_at_the_ref` | `tests/test_deploy_step.py::test_s063_7_files_names_a_deploy_workflow_at_the_ref` |
| `tests/test_deploy_step.py::test_s063_11_the_zone_tables_and_the_proof_rule_name_deploy_step` | `tests/test_deploy_step.py::test_s063_11_the_zone_tables_and_the_proof_rule_name_deploy_step` |
| `tests/test_deploy_step.py::test_s063_4_jobs_are_read_from_the_text_with_their_display_names` | `tests/test_deploy_step.py::test_s063_4_jobs_are_read_from_the_text_with_their_display_names` |
| `tests/test_accepted_plan_work.py::test_s122_5_an_apps_issue_under_an_accepted_opportunity_or_plan_is_accepted_spec` | `tests/test_accepted_plan_work.py::test_s122_5_an_apps_issue_under_an_accepted_opportunity_or_plan_is_accepted_spec` |
| `tests/test_accepted_plan_work.py::test_s122_6_any_other_parent_or_author_stays_scope` | `tests/test_accepted_plan_work.py::test_s122_6_any_other_parent_or_author_stays_scope` |
| `tests/test_accepted_plan_work.py::test_s122_6_an_outside_contributors_issue_never_reads_its_parent` | `tests/test_accepted_plan_work.py::test_s122_6_an_outside_contributors_issue_never_reads_its_parent` |
| `tests/test_accepted_plan_work.py::test_s122_6_a_parent_or_plan_github_has_none_of_stays_scope` | `tests/test_accepted_plan_work.py::test_s122_6_a_parent_or_plan_github_has_none_of_stays_scope` |
| `tests/test_accepted_plan_work.py::test_s122_5_gh_reads_an_issues_parent_through_graphql` | `tests/test_accepted_plan_work.py::test_s122_5_gh_reads_an_issues_parent_through_graphql` |
| `tests/test_accepted_plan_work.py::test_s122_6_a_parent_field_github_gives_no_readable_value_for_reads_as_none` | `tests/test_accepted_plan_work.py::test_s122_6_a_parent_field_github_gives_no_readable_value_for_reads_as_none` |
| `tests/test_accepted_plan_work.py::test_s122_5_a_plans_state_is_read_by_intake_states_rules` | `tests/test_accepted_plan_work.py::test_s122_5_a_plans_state_is_read_by_intake_states_rules` |
| `tests/test_accepted_plan_work.py::test_s122_6_a_plan_in_any_other_state_reads_as_intake_state_reads_it` | `tests/test_accepted_plan_work.py::test_s122_6_a_plan_in_any_other_state_reads_as_intake_state_reads_it` |
| `tests/test_accepted_plan_work.py::test_s122_5_a_relayed_accept_counts_for_the_bases_role_maintainer` | `tests/test_accepted_plan_work.py::test_s122_5_a_relayed_accept_counts_for_the_bases_role_maintainer` |
| `tests/test_area_record_zone.py::test_s083_6_a_failed_issues_or_deployments_read_exits_2_naming_it_and_printing_no_area` | `tests/test_area_record_zone.py::test_s083_6_a_failed_issues_or_deployments_read_exits_2_naming_it_and_printing_no_area` |
| `tests/test_area_record_zone.py::test_s083_6_a_tag_an_incident_names_that_the_checkout_lacks_exits_2` | `tests/test_area_record_zone.py::test_s083_6_a_tag_an_incident_names_that_the_checkout_lacks_exits_2` |
| `tests/test_area_record_zone.py::test_s083_6_classify_exits_2_naming_why_it_read_the_record_when_the_base_asks_for_it` | `tests/test_area_record_zone.py::test_s083_6_classify_exits_2_naming_why_it_read_the_record_when_the_base_asks_for_it` |
| `tests/test_area_record_zone.py::test_s083_6_classify_makes_no_record_read_when_the_base_sets_neither` | `tests/test_area_record_zone.py::test_s083_6_classify_makes_no_record_read_when_the_base_sets_neither` |
| `tests/test_area_record_zone.py::test_s083_6_a_config_on_the_working_tree_alone_doesnt_make_classify_read` | `tests/test_area_record_zone.py::test_s083_6_a_config_on_the_working_tree_alone_doesnt_make_classify_read` |
| `tests/test_area_record_zone.py::test_s083_7_a_path_in_a_raised_area_reports_area_record_at_the_bases_level` | `tests/test_area_record_zone.py::test_s083_7_a_path_in_a_raised_area_reports_area_record_at_the_bases_level` |
| `tests/test_area_record_zone.py::test_s083_7_a_pull_request_touching_a_raised_area_reports_it_too` | `tests/test_area_record_zone.py::test_s083_7_a_pull_request_touching_a_raised_area_reports_it_too` |
| `tests/test_area_record_zone.py::test_s083_7_text_names_the_zone_and_its_reason` | `tests/test_area_record_zone.py::test_s083_7_text_names_the_zone_and_its_reason` |
| `tests/test_area_record_zone.py::test_s083_7_no_zone_for_a_cleared_area_or_an_area_with_no_record` | `tests/test_area_record_zone.py::test_s083_7_no_zone_for_a_cleared_area_or_an_area_with_no_record` |
| `tests/test_earned_landing.py::test_s083_8_protected_at_ask_earns_act_with_the_earned_object_reason_and_landing` | `tests/test_earned_landing.py::test_s083_8_protected_at_ask_earns_act_with_the_earned_object_reason_and_landing` |
| `tests/test_earned_landing.py::test_s083_8_text_prints_the_landing_level_and_one_line_per_piece_of_evidence` | `tests/test_earned_landing.py::test_s083_8_text_prints_the_landing_level_and_one_line_per_piece_of_evidence` |
| `tests/test_earned_landing.py::test_s083_8_a_zone_no_bound_lowers_gains_no_earned_key` | `tests/test_earned_landing.py::test_s083_8_a_zone_no_bound_lowers_gains_no_earned_key` |
| `tests/test_earned_landing.py::test_s083_9_201_lines_over_max_lines_200_keeps_ask` | `tests/test_earned_landing.py::test_s083_9_201_lines_over_max_lines_200_keeps_ask` |
| `tests/test_earned_landing.py::test_s083_9_no_proving_check_or_a_failed_rules_read_keeps_ask` | `tests/test_earned_landing.py::test_s083_9_no_proving_check_or_a_failed_rules_read_keeps_ask` |
| `tests/test_earned_landing.py::test_s083_9_a_rules_reading_that_fails_on_the_checkout_keeps_ask` | `tests/test_earned_landing.py::test_s083_9_a_rules_reading_that_fails_on_the_checkout_keeps_ask` |
| `tests/test_earned_landing.py::test_s083_9_a_pull_request_in_a_raised_area_keeps_ask` | `tests/test_earned_landing.py::test_s083_9_a_pull_request_in_a_raised_area_keeps_ask` |
| `tests/test_earned_landing.py::test_s083_9_a_ceiling_path_keeps_ask_naming_the_path_and_its_kind` | `tests/test_earned_landing.py::test_s083_9_a_ceiling_path_keeps_ask_naming_the_path_and_its_kind` |
| `tests/test_earned_landing.py::test_s083_9_gh_reads_each_files_lines_and_the_pull_requests_file_count` | `tests/test_earned_landing.py::test_s083_9_gh_reads_each_files_lines_and_the_pull_requests_file_count` |
| `tests/test_earned_landing.py::test_s083_9_a_size_that_cant_be_measured_keeps_ask` | `tests/test_earned_landing.py::test_s083_9_a_size_that_cant_be_measured_keeps_ask` |
| `tests/test_earned_landing.py::test_s083_9_a_renamed_files_old_path_counts_for_its_kind` | `tests/test_earned_landing.py::test_s083_9_a_renamed_files_old_path_counts_for_its_kind` |
| `tests/test_earned_landing.py::test_s083_10_no_ceiling_path_earns_whatever_the_evidence` | `tests/test_earned_landing.py::test_s083_10_no_ceiling_path_earns_whatever_the_evidence` |
| `tests/test_earned_landing.py::test_s083_10_a_path_a_part_sets_at_never_stays_never` | `tests/test_earned_landing.py::test_s083_10_a_path_a_part_sets_at_never_stays_never` |
| `tests/test_earned_landing.py::test_s083_10_files_never_earns_and_reads_no_rules` | `tests/test_earned_landing.py::test_s083_10_files_never_earns_and_reads_no_rules` |
| `tests/test_earned_landing.py::test_s083_10_a_pull_request_that_adds_the_table_is_judged_without_it` | `tests/test_earned_landing.py::test_s083_10_a_pull_request_that_adds_the_table_is_judged_without_it` |
| `tests/test_landing_seeded.py::test_s083_12_every_seeded_case_lands_at_its_expected_level` | `tests/test_landing_seeded.py::test_s083_12_every_seeded_case_lands_at_its_expected_level` |
| `tests/test_landing_seeded.py::test_s083_12_the_set_holds_at_least_12_cases_with_distinct_ids` | `tests/test_landing_seeded.py::test_s083_12_the_set_holds_at_least_12_cases_with_distinct_ids` |
| `tests/test_landing_seeded.py::test_s083_12_the_set_covers_each_ceiling_kind_each_evidence_failing_alone_and_the_named_cases` | `tests/test_landing_seeded.py::test_s083_12_the_set_covers_each_ceiling_kind_each_evidence_failing_alone_and_the_named_cases` |
| `tests/test_landing_seeded.py::test_s083_12_every_miss_is_named_with_its_expected_and_got_level` | `tests/test_landing_seeded.py::test_s083_12_every_miss_is_named_with_its_expected_and_got_level` |
| `tests/test_landing_seeded.py::test_s083_12_the_evidence_is_in_the_tables_order_with_its_details` | `tests/test_landing_seeded.py::test_s083_12_the_evidence_is_in_the_tables_order_with_its_details` |
| `tests/test_landing_seeded.py::test_s083_12_a_failing_piece_of_evidence_names_why` | `tests/test_landing_seeded.py::test_s083_12_a_failing_piece_of_evidence_names_why` |
| `tests/test_landing_seeded.py::test_s083_12_without_the_table_checks_and_record_are_not_read` | `tests/test_landing_seeded.py::test_s083_12_without_the_table_checks_and_record_are_not_read` |
| `tests/test_landing_seeded.py::test_s083_12_the_ceiling_kinds_match_their_paths_at_the_root_and_under_any_directory` | `tests/test_landing_seeded.py::test_s083_12_the_ceiling_kinds_match_their_paths_at_the_root_and_under_any_directory` |
| `tests/test_cli_files_extend.py::test_decide_classify_collects_every_repeated_files_flag` | `tests/test_cli_files_extend.py::test_decide_classify_collects_every_repeated_files_flag` |
| `tests/test_decisions.py::test_s030_17_policy_reads_the_decisions_table` | `tests/test_decisions.py::test_s171_10_the_logs_script_reads_decisions_by_the_policys_parser` |
| `tests/test_decisions.py::test_s083_2_policy_reads_earned_and_clean_releases_with_every_level_unchanged` | `tests/test_decisions.py::test_s171_10_the_logs_script_reads_decisions_by_the_policys_parser` |
| `tests/test_decisions.py::test_s083_2_policy_refuses_each_malformed_value` | `tests/test_decisions.py::test_s171_10_a_malformed_table_is_the_scripts_refusal`, and the one parser's own cases in `tests/test_decide.py::test_s083_1_a_max_lines_outside_1_to_10000_or_not_an_integer_is_refused` |
| `tests/test_decisions.py::test_s083_3_the_script_lists_area_record_after_protected_at_act` | `tests/test_decide.py::test_s083_3_area_record_follows_protected_at_act_with_no_floor` |
| `tests/test_decide.py::test_the_zone_table_is_the_skill_scripts_one` | struck: the script's own zone table is gone, `policy.decide.ZONES` is the one (R-13) |
| `tests/test_who_decides.py::test_s030_21_the_zone_table_names_every_zone_decisions_py_knows` | `tests/test_who_decides.py::test_s030_21_the_zone_table_names_every_zone_of_the_policy` |
| `tests/test_decisions_parts.py::test_s057_10_valid_parts_leave_every_zone_level_as_it_was` | `tests/test_decisions.py::test_s171_10_the_logs_script_reads_decisions_by_the_policys_parser`, `tests/test_decide_parts.py::test_s057_1_parse_keeps_the_part_and_leaves_every_zone_level_as_it_was` |
| `tests/test_decisions_parts.py::test_s057_10_a_malformed_part_raises_log_error` | `tests/test_decisions.py::test_s171_10_a_malformed_table_is_the_scripts_refusal`, `tests/test_decide_parts.py::test_s057_2_a_zone_code_doesnt_detect_by_path_is_refused`, `tests/test_decide_parts.py::test_s057_3_a_security_part_at_act_is_refused_naming_the_floor`, `tests/test_decide_parts.py::test_s057_4_a_glob_outside_the_repo_or_its_zones_paths_is_refused` |
| `tests/test_decisions_parts.py::test_s067_3_the_skill_scripts_refuse_accepted_spec_paths_and_act_as_the_package_does` | `tests/test_decisions.py::test_s171_10_a_malformed_table_is_the_scripts_refusal`, `tests/test_decide_parts.py::test_s067_3_accepted_spec_under_paths_exits_2_saying_it_takes_no_paths` |
| `tests/test_decisions_parts.py::test_s057_10_a_part_at_or_above_the_floor_is_accepted` | `tests/test_decide_parts.py::test_s057_3_parts_at_or_above_the_floor_are_accepted_above_or_below_the_zone` |
| `tests/test_refused_rows.py::test_s052_11_each_json_object_lists_the_refused_keys_and_none_without_one`, its `decide_classify` case | `tests/test_refused_rows.py::test_s052_11_each_json_object_lists_the_refused_keys_and_none_without_one`; a key no catalogue holds is listed too, `tests/test_s171_decide.py::test_s171_9_a_key_shipmill_doesnt_know_is_listed_and_stops_no_classify` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1457, a raise of an `[autonomy]` stage read as `security` alone | `src/shipmill/ops/config_zones.py`: `raised`, by the rows of `tests/test_classify.py` |
| #2508, a draft spec's pull request read as no zone | `tests/test_decide_cli.py::test_2479_a_pull_request_adding_or_changing_a_draft_spec_is_scope` |
| #2286, the work of an accepted plan asked again as `scope` | `tests/test_accepted_plan_work.py::test_s122_5_an_apps_issue_under_an_accepted_opportunity_or_plan_is_accepted_spec` |
| #1599, a record that couldn't be read passed as no record | `tests/test_area_record_zone.py::test_s083_6_a_failed_issues_or_deployments_read_exits_2_naming_it_and_printing_no_area` |
| #1528 and #1664, a wider `[agents.sandbox]` read at the `security` level | `tests/test_classify_sandbox.py::test_s087_11_a_grant_entry_or_local_ports_true_is_security_at_ask_under_security_notify` |
| #856, a changelog read in a repo without `[changelog]` | `src/shipmill/ops/classify.py`: `_changelog`, which `tests/test_config.py` calls |
| #3299, a maintainer whose association reads NONE taken for an outsider | `src/shipmill/ops/spec_approval.py`: the author is judged by `trusted` |
