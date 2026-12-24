# `state triage`

Moved in spec 169's slice 8 (S-169-19) to `commands/state_triage.py`. The table lists each old test that ran the
command; the tests of its rules and reads call `domain` and `forge`, moved in slices 4, 5 and 7, whose
changed cases are in `item-rules.md`, `repo-reads.md` and `triage-read.md`. A test that still parses
a JSON line per issue does so through `state.triage.answered`, which the old readers use.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_1995_open_by_number.py::test_1995_the_script_prints_the_same_lines_by_number` | `tests/test_1995_open_by_number.py::test_1995_the_script_prints_the_same_lines_by_number` |
| `tests/test_chain_integrity.py::test_s160_23_the_script_reads_a_line_of_680_as_prose` | `tests/test_chain_integrity.py::test_s160_23_the_script_reads_a_line_of_680_as_prose` |
| `tests/test_chains_e2e.py::test_s017_22_the_triage_docs_document_links_a_person_s_item_and_parents` | `tests/test_chains_e2e.py::test_s017_22_the_triage_docs_document_links_a_person_s_item_and_parents` |
| `tests/test_chains_e2e.py::test_s017_23_a_chain_across_three_repos_advances_with_the_person_acting_only_on_their_item` | `tests/test_chains_e2e.py::test_s017_23_a_chain_across_three_repos_advances_with_the_person_acting_only_on_their_item` |
| `tests/test_check_after.py::test_s133_1_a_counting_check_after_comment_with_a_future_time_reads_blocked` | `tests/test_check_after.py::test_s133_1_a_counting_check_after_comment_with_a_future_time_reads_blocked` |
| `tests/test_check_after.py::test_s133_2_once_its_time_passed_it_reads_as_without_the_comment` | `tests/test_check_after.py::test_s133_2_once_its_time_passed_it_reads_as_without_the_comment` |
| `tests/test_check_after.py::test_s133_7_patch_keeps_a_check_after_reading_due_at_its_time` | `tests/test_check_after.py::test_s133_7_patch_keeps_a_check_after_reading_due_at_its_time` |
| `tests/test_check_after.py::test_s133_8_one_forge_reads_verify_due_blocked_then_verify_due_once_the_time_passes` | `tests/test_check_after.py::test_s133_8_one_forge_reads_verify_due_blocked_then_verify_due_once_the_time_passes` |
| `tests/test_component_reads_product.py::test_s065_10_no_shipmill_gh_without_a_component_home` | `tests/test_component_reads_product.py::test_s065_10_no_shipmill_gh_without_a_component_home` |
| `tests/test_component_reads_product.py::test_s065_8_a_hold_in_its_own_repo_is_read_by_plain_gh_alone` | `tests/test_component_reads_product.py::test_s065_8_a_hold_in_its_own_repo_is_read_by_plain_gh_alone` |
| `tests/test_component_reads_product.py::test_s065_8_a_hold_on_the_home_is_read_with_the_read_token` | `tests/test_component_reads_product.py::test_s065_8_a_hold_on_the_home_is_read_with_the_read_token` |
| `tests/test_component_reads_product.py::test_s065_8_one_call_per_owner` | `tests/test_component_reads_product.py::test_s065_8_one_call_per_owner` |
| `tests/test_component_reads_product.py::test_s065_9_a_failed_read_reads_unknown_with_d60s_note` | `tests/test_component_reads_product.py::test_s065_9_a_failed_read_reads_unknown_with_d60s_note` |
| `tests/test_component_reads_product.py::test_s065_9_an_unread_hold_elsewhere_counts_as_open_without_the_note` | `tests/test_component_reads_product.py::test_s065_9_an_unread_hold_elsewhere_counts_as_open_without_the_note` |
| `tests/test_coordinator_e2e.py::test_s038_26_a_fault_in_one_component_is_routed_to_another_and_closed_back` | `tests/test_coordinator_e2e.py::test_s038_26_a_fault_in_one_component_is_routed_to_another_and_closed_back` |
| `tests/test_cycle_states.py::test_s041_12_an_issue_on_a_cycle_of_the_repos_open_issues_reads_cycle` | `tests/test_cycle_states.py::test_s041_12_an_issue_on_a_cycle_of_the_repos_open_issues_reads_cycle` |
| `tests/test_cycle_states.py::test_s041_12_with_trusted_only_no_loop_runs_through_an_untrusted_issue` | `tests/test_cycle_states.py::test_s041_12_with_trusted_only_no_loop_runs_through_an_untrusted_issue` |
| `tests/test_cycle_states.py::test_s041_13_a_loop_waits_on_its_malformed_or_needs_decision_issue` | `tests/test_cycle_states.py::test_s041_13_a_loop_waits_on_its_malformed_or_needs_decision_issue` |
| `tests/test_cycle_states.py::test_s041_13_an_issue_on_a_cycle_reads_its_gated_state` | `tests/test_cycle_states.py::test_s041_13_an_issue_on_a_cycle_reads_its_gated_state` |
| `tests/test_decision_note.py::test_s144_4_triage_rows_carry_the_newest_trusted_note` | `tests/test_decision_note.py::test_s144_4_triage_rows_carry_the_newest_trusted_note` |
| `tests/test_direction_ids_revisit.py::test_s111_7_a_label_run_makes_no_search` | `tests/test_direction_ids_revisit.py::test_s111_7_a_label_run_makes_no_search` |
| `tests/test_direction_ids_revisit.py::test_s111_7_the_script_reads_decline_recheck_and_revisit_and_exits_1` | `tests/test_direction_ids_revisit.py::test_s111_7_the_script_reads_decline_recheck_and_revisit_and_exits_1` |
| `tests/test_direction_ids_revisit.py::test_without_docs_product_md_the_script_runs_no_search_and_reads_no_direction` | `tests/test_direction_ids_revisit.py::test_without_docs_product_md_the_script_runs_no_search_and_reads_no_direction` |
| `tests/test_direction_revisit.py::test_s111_3_the_script_runs_no_query_without_docs_product_md` | `tests/test_direction_revisit.py::test_s111_3_the_script_runs_no_query_without_docs_product_md` |
| `tests/test_direction_revisit.py::test_s111_3_the_script_runs_the_query_once_in_a_checkout_with_the_direction` | `tests/test_direction_revisit.py::test_s111_3_the_script_runs_the_query_once_in_a_checkout_with_the_direction` |
| `tests/test_direction_rows.py::test_s034_5_triage_state_marks_a_direction_issues_line` | `tests/test_direction_rows.py::test_s034_5_triage_state_marks_a_direction_issues_line` |
| `tests/test_gh_call.py::test_2117_each_script_family_runs_a_502_read_once_more` | `tests/test_gh_call.py::test_2117_each_script_family_runs_a_502_read_once_more` |
| `tests/test_intake_direction_recheck.py::test_s111_11_without_docs_product_md_triage_reads_no_direction_and_prints_as_before` | `tests/test_intake_direction_recheck.py::test_s111_11_without_docs_product_md_triage_reads_no_direction_and_prints_as_before` |
| `tests/test_kept_open_until.py::test_2266_a_comment_written_on_the_web_notes_the_condition_without_its_carriage_return` | `tests/test_kept_open_until.py::test_2266_a_comment_written_on_the_web_notes_the_condition_without_its_carriage_return` |
| `tests/test_kept_open_until.py::test_2266_a_patched_read_notes_a_kept_opportunity_as_a_full_read_does` | `tests/test_kept_open_until.py::test_2266_a_patched_read_notes_a_kept_opportunity_as_a_full_read_does` |
| `tests/test_kept_open_until.py::test_2266_triage_state_notes_the_condition_of_a_kept_opportunity` | `tests/test_kept_open_until.py::test_2266_triage_state_notes_the_condition_of_a_kept_opportunity` |
| `tests/test_one_holder_rule.py::test_2485_a_team_of_the_maintainer_role_holds_it_compared_case_blind` | `tests/test_one_holder_rule.py::test_2485_a_team_of_the_maintainer_role_holds_it_compared_case_blind` |
| `tests/test_one_holder_rule.py::test_2485_status_parses_the_script_s_holder` | `tests/test_one_holder_rule.py::test_2485_status_parses_the_script_s_holder` |
| `tests/test_one_holder_rule.py::test_2485_the_script_s_line_carries_s094_4_s_holder` | `tests/test_one_holder_rule.py::test_2485_the_script_s_line_carries_s094_4_s_holder` |
| `tests/test_one_holder_rule.py::test_2485_without_role_flags_no_maintainer_is_resolved` | `tests/test_one_holder_rule.py::test_2485_without_role_flags_no_maintainer_is_resolved` |
| `tests/test_opportunity_closed.py::test_2054_it_is_an_action_named_in_the_help_and_the_docstring` | `tests/test_opportunity_closed.py::test_2054_it_is_an_action_named_in_the_help_and_the_docstring` |
| `tests/test_opportunity_closed.py::test_2054_the_script_reads_each_closed_opportunity_in_one_states_read` | `tests/test_opportunity_closed.py::test_2054_the_script_reads_each_closed_opportunity_in_one_states_read` |
| `tests/test_opportunity_closed.py::test_2054_without_a_grouped_request_no_states_read_runs` | `tests/test_opportunity_closed.py::test_2054_without_a_grouped_request_no_states_read_runs` |
| `tests/test_parent_check.py::test_s042_12_a_parent_closes_on_its_check_over_a_scripted_forge` | `tests/test_parent_check.py::test_s042_12_a_parent_closes_on_its_check_over_a_scripted_forge` |
| `tests/test_parent_check.py::test_s042_13_a_trusted_check_waiting_comment_after_the_newest_close_reads_with_person` | `tests/test_parent_check.py::test_s042_13_a_trusted_check_waiting_comment_after_the_newest_close_reads_with_person` |
| `tests/test_parent_check.py::test_s042_1_a_parent_with_a_check_whose_children_closed_reads_verify_due` | `tests/test_parent_check.py::test_s042_1_a_parent_with_a_check_whose_children_closed_reads_verify_due` |
| `tests/test_parent_check.py::test_s042_3_a_trusted_check_failed_comment_after_the_newest_close_reads_check_failed` | `tests/test_parent_check.py::test_s042_3_a_trusted_check_failed_comment_after_the_newest_close_reads_check_failed` |
| `tests/test_parked_due.py::test_s092_11_a_bad_parked_days_exits_2_with_argparses_error` | `tests/test_parked_due.py::test_s092_11_a_bad_parked_days_exits_2_with_argparses_error` |
| `tests/test_parked_due.py::test_s092_11_the_help_and_docstring_name_the_state` | `tests/test_parked_due.py::test_s092_11_the_help_and_docstring_name_the_state` |
| `tests/test_parked_due.py::test_s092_11_the_script_reads_parked_due_and_exits_1_with_the_flag` | `tests/test_parked_due.py::test_s092_11_the_script_reads_parked_due_and_exits_1_with_the_flag` |
| `tests/test_parked_due.py::test_s092_11_without_the_flag_or_with_0_it_reads_triaged_as_before` | `tests/test_parked_due.py::test_s092_11_without_the_flag_or_with_0_it_reads_triaged_as_before` |
| `tests/test_parked_due.py::test_s092_12_the_script_keeps_a_grouped_request_triaged` | `tests/test_parked_due.py::test_s092_12_the_script_keeps_a_grouped_request_triaged` |
| `tests/test_parked_due.py::test_s092_12_the_script_keeps_a_proposal_triaged` | `tests/test_parked_due.py::test_s092_12_the_script_keeps_a_proposal_triaged` |
| `tests/test_parked_reports.py::test_1659_triage_state_prints_the_day_a_triaged_line_goes_back` | `tests/test_parked_reports.py::test_1659_triage_state_prints_the_day_a_triaged_line_goes_back` |
| `tests/test_person_reads_budget.py::test_2801_an_app_read_command_runs_gh_through_the_report_budget` | `tests/test_person_reads_budget.py::test_2801_an_app_read_command_runs_gh_through_the_report_budget` |
| `tests/test_person_reads_budget.py::test_2801_no_gh_on_path_runs_the_reads_without_a_shim` | `tests/test_person_reads_budget.py::test_2801_no_gh_on_path_runs_the_reads_without_a_shim` |
| `tests/test_pool.py::test_s145_16_an_outsiders_issue_with_the_label_is_work_to_triage` | `tests/test_pool.py::test_s145_16_an_outsiders_issue_with_the_label_is_work_to_triage` |
| `tests/test_pool.py::test_s145_16_triage_state_reads_the_record_as_a_proposal_never_as_work` | `tests/test_pool.py::test_s145_16_triage_state_reads_the_record_as_a_proposal_never_as_work` |
| `tests/test_product_absent.py::test_s038_4_triage_state_reads_the_same_states_without_home` | `tests/test_product_absent.py::test_s038_4_triage_state_reads_the_same_states_without_home` |
| `tests/test_product_absent.py::test_s038_4_watch_state_runs_triage_as_before_and_adds_no_product_row` | `tests/test_product_absent.py::test_s038_4_watch_state_runs_triage_as_before_and_adds_no_product_row` |
| `tests/test_read_as_app.py::test_s112_17_every_gh_read_and_script_gets_the_read_token` | `tests/test_read_as_app.py::test_s112_17_every_gh_read_and_script_gets_the_read_token` |
| `tests/test_read_as_app.py::test_s112_18_the_login_reads_apart_and_os_environ_gains_no_token` | `tests/test_read_as_app.py::test_s112_18_the_login_reads_apart_and_os_environ_gains_no_token` |
| `tests/test_read_as_app.py::test_s112_19_asked_with_the_tick_table_over_tick_repos_and_cached_with_the_tick` | `tests/test_read_as_app.py::test_s112_19_asked_with_the_tick_table_over_tick_repos_and_cached_with_the_tick` |
| `tests/test_read_as_app.py::test_s112_19_the_token_never_reaches_stdout_stderr_or_a_processs_arguments` | `tests/test_read_as_app.py::test_s112_19_the_token_never_reaches_stdout_stderr_or_a_processs_arguments` |
| `tests/test_read_as_app.py::test_s112_20_goals_report_outside_git_with_an_app_reads_as_the_host` | `tests/test_goals_report.py::test_s112_20_goals_report_without_the_key_or_outside_git_reads_as_the_host_saying_why` |
| `tests/test_read_as_app.py::test_s112_20_one_reads_as_line_and_the_same_stdout_as_app_as_host_and_without_app` | `tests/test_read_as_app.py::test_s112_20_one_reads_as_line_and_the_same_stdout_as_app_as_host_and_without_app` |
| `tests/test_read_as_app.py::test_s112_21_a_component_whose_product_lists_another_owner_reads_as_the_host` | `tests/test_read_as_app.py::test_s112_21_a_component_whose_product_lists_another_owner_reads_as_the_host` |
| `tests/test_read_as_app.py::test_s112_21_a_failed_mint_reads_as_the_host_with_the_same_stdout_and_exit_code` | `tests/test_read_as_app.py::test_s112_21_a_failed_mint_reads_as_the_host_with_the_same_stdout_and_exit_code` |
| `tests/test_revisit_on.py::test_s061_14_the_script_reads_the_compare_for_a_postponed_issue` | `tests/test_revisit_on.py::test_s061_14_the_script_reads_the_compare_for_a_postponed_issue` |
| `tests/test_roles_wiring.py::test_s036_13_status_reads_a_team_only_with_person_line` | `tests/test_roles_wiring.py::test_s036_13_status_reads_a_team_only_with_person_line` |
| `tests/test_s158_pull_facts.py::test_the_triage_read_prints_the_states_its_rows_pull_requests_give` | `tests/test_s158_pull_facts.py::test_the_triage_read_prints_the_states_its_rows_pull_requests_give` |
| `tests/test_s158_triage_facts.py::test_a_comment_whose_author_is_refused_holds_its_issue_unread` | `tests/test_s158_triage_facts.py::test_a_comment_whose_author_is_refused_holds_its_issue_unread` |
| `tests/test_s158_triage_facts.py::test_a_refused_comment_answers_no_question` | `tests/test_s158_triage_facts.py::test_a_refused_comment_answers_no_question` |
| `tests/test_s158_triage_facts.py::test_an_issue_whose_association_is_refused_without_trusted_only_holds_it_unread` | `tests/test_s158_triage_facts.py::test_an_issue_whose_association_is_refused_without_trusted_only_holds_it_unread` |
| `tests/test_s158_triage_facts.py::test_an_issue_whose_author_is_refused_past_the_gate_holds_it_unread` | `tests/test_s158_triage_facts.py::test_an_issue_whose_author_is_refused_past_the_gate_holds_it_unread` |
| `tests/test_s158_triage_facts.py::test_an_issue_whose_facts_are_refused_is_held_unread` | `tests/test_s158_triage_facts.py::test_an_issue_whose_facts_are_refused_is_held_unread` |
| `tests/test_s158_triage_facts.py::test_the_triage_read_goes_on_past_an_issue_whose_facts_are_refused` | `tests/test_s158_triage_facts.py::test_the_triage_read_goes_on_past_an_issue_whose_facts_are_refused` |
| `tests/test_s158_triage_facts.py::test_the_triage_read_prints_the_gate_its_rows_facts_give` | `tests/test_s158_triage_facts.py::test_the_triage_read_prints_the_gate_its_rows_facts_give` |
| `tests/test_s158_triage_rules.py::test_s158_6_derive_gives_the_triage_reads_states` | `tests/test_s158_triage_rules.py::test_s158_6_derive_gives_the_triage_reads_states` |
| `tests/test_s161_items_show.py::test_3176_a_parents_open_sub_issue_is_never_its_stack_base` | `tests/test_s161_items_show.py::test_3176_a_parents_open_sub_issue_is_never_its_stack_base` |
| `tests/test_s161_items_show.py::test_s161_4_triage_rules_start_gives_the_triage_reads_start_record` | `tests/test_s161_items_show.py::test_s161_4_triage_rules_start_gives_the_triage_reads_start_record` |
| `tests/test_s165_self_found_hold.py::test_s165_14_a_patched_read_notices_a_plus_one_that_left_updated_at_as_it_was` | `tests/test_s165_self_found_hold.py::test_s165_14_a_patched_read_notices_a_plus_one_that_left_updated_at_as_it_was` |
| `tests/test_s165_self_found_hold.py::test_s165_7_an_issue_the_gate_filed_stays_held_through_the_apps_writes_until_the_maintainers_plus_one` | `tests/test_s165_self_found_hold.py::test_s165_7_an_issue_the_gate_filed_stays_held_through_the_apps_writes_until_the_maintainers_plus_one` |
| `tests/test_s165_self_found_hold.py::test_s165_8_without_the_key_the_read_sends_its_queries_as_before` | `tests/test_s165_self_found_hold.py::test_s165_8_without_the_key_the_read_sends_its_queries_as_before` |
| `tests/test_s169_triage_read.py::test_3108_a_comment_whose_id_is_refused_holds_its_issue_unread` | `tests/test_s169_triage_read.py::test_3108_a_comment_whose_id_is_refused_holds_its_issue_unread` |
| `tests/test_script_commands.py::test_s148_1_a_group_without_a_known_name_lists_its_commands` | `tests/test_script_commands.py::test_s148_1_a_group_without_a_known_name_lists_its_commands` |
| `tests/test_script_commands.py::test_s148_2_on_python_310_a_script_beside_the_package_runs_the_pinned_command` | `tests/test_script_commands.py::test_s148_2_on_python_310_a_script_beside_the_package_runs_the_pinned_command` |
| `tests/test_scripts_all_in_package.py::test_s148_9_a_child_command_prints_and_exits_as_the_cli_in_any_folder` | `tests/test_scripts_all_in_package.py::test_s148_9_a_child_command_prints_and_exits_as_the_cli_in_any_folder` |
| `tests/test_spec_unsplit.py::test_s053_12_triage_state_prints_the_specs_an_open_issue_links` | `tests/test_spec_unsplit.py::test_s053_12_triage_state_prints_the_specs_an_open_issue_links` |
| `tests/test_state_table.py::test_s127_12_state_hold_unlinked` | `tests/test_state_table.py::test_s127_12_state_hold_unlinked` |
| `tests/test_state_table.py::test_s127_1_a_broken_table_is_refused` | `tests/test_state_table.py::test_s127_1_a_broken_table_is_refused` |
| `tests/test_state_table.py::test_s127_1_every_state_the_script_returns_has_one_row_in_order` | `tests/test_state_table.py::test_s127_1_every_state_the_script_returns_has_one_row_in_order` |
| `tests/test_state_table.py::test_s127_2_each_json_issue_line_carries_its_states_row` | `tests/test_state_table.py::test_s127_2_each_json_issue_line_carries_its_states_row` |
| `tests/test_state_table.py::test_s127_2_states_json_prints_one_object_per_row_with_every_column` | `tests/test_state_table.py::test_s127_2_states_json_prints_one_object_per_row_with_every_column` |
| `tests/test_state_table.py::test_s127_2_states_prints_every_row_with_no_repo_and_no_github_read` | `tests/test_state_table.py::test_s127_2_states_prints_every_row_with_no_repo_and_no_github_read` |
| `tests/test_state_table.py::test_s127_2_states_takes_no_repo_and_a_read_needs_one` | `tests/test_state_table.py::test_s127_2_states_takes_no_repo_and_a_read_needs_one` |
| `tests/test_status_records.py::test_s094_14_triage_state_prints_an_open_parent` | `tests/test_status_records.py::test_s094_14_triage_state_prints_an_open_parent` |
| `tests/test_status_records.py::test_s094_6_triage_state_marks_proposals_and_the_requests_an_opportunity_names` | `tests/test_status_records.py::test_s094_6_triage_state_marks_proposals_and_the_requests_an_opportunity_names` |
| `tests/test_triage_human.py::test_s017_11_a_text_hold_another_issue_holds_natively_keeps_its_close_time` | `tests/test_triage_human.py::test_s017_11_a_text_hold_another_issue_holds_natively_keeps_its_close_time` |
| `tests/test_triage_human.py::test_s017_16_the_script_exits_1_on_each_new_action_state` | `tests/test_triage_human.py::test_s017_16_the_script_exits_1_on_each_new_action_state` |
| `tests/test_triage_human.py::test_s017_16_with_person_is_no_action_and_wip_counts_no_person_item` | `tests/test_triage_human.py::test_s017_16_with_person_is_no_action_and_wip_counts_no_person_item` |
| `tests/test_triage_human.py::test_s017_17_the_script_prints_the_assignees_on_a_with_person_line_only` | `tests/test_triage_human.py::test_s017_17_the_script_prints_the_assignees_on_a_with_person_line_only` |
| `tests/test_triage_native.py::test_s017_5_a_forge_without_the_fields_falls_back_by_its_message_alone` | `tests/test_triage_native.py::test_s017_5_a_forge_without_the_fields_falls_back_by_its_message_alone` |
| `tests/test_triage_native.py::test_s017_5_an_error_on_one_blocker_exits_2_rather_than_dropping_every_native_hold` | `tests/test_triage_native.py::test_s017_5_an_error_on_one_blocker_exits_2_rather_than_dropping_every_native_hold` |
| `tests/test_triage_native.py::test_s017_5_any_other_gh_error_still_exits_2` | `tests/test_triage_native.py::test_s017_5_any_other_gh_error_still_exits_2` |
| `tests/test_triage_native.py::test_s017_5_the_script_classifies_on_text_holds_and_notes_it_once` | `tests/test_triage_native.py::test_s017_5_the_script_classifies_on_text_holds_and_notes_it_once` |
| `tests/test_triage_off_milestone.py::test_s022_12_an_off_milestone_issue_with_an_open_pr_still_counts_against_the_wip_limit` | `tests/test_triage_off_milestone.py::test_s022_12_an_off_milestone_issue_with_an_open_pr_still_counts_against_the_wip_limit` |
| `tests/test_triage_off_milestone.py::test_s022_12_the_script_reports_off_milestone_and_exits_1` | `tests/test_triage_off_milestone.py::test_s022_12_the_script_reports_off_milestone_and_exits_1` |
| `tests/test_triage_patch.py::test_s103_17_a_new_issue_is_read` | `tests/test_triage_patch.py::test_s103_17_a_new_issue_is_read` |
| `tests/test_triage_patch.py::test_s103_17_an_updated_issue_reads_it_and_the_issues_whose_links_name_it` | `tests/test_triage_patch.py::test_s103_17_an_updated_issue_reads_it_and_the_issues_whose_links_name_it` |
| `tests/test_triage_patch.py::test_s103_17_nothing_changed_reads_no_open_issue` | `tests/test_triage_patch.py::test_s103_17_nothing_changed_reads_no_open_issue` |
| `tests/test_triage_patch.py::test_s103_17_the_session_snapshot_beside_the_readings_stays` | `tests/test_triage_patch.py::test_s103_17_the_session_snapshot_beside_the_readings_stays` |
| `tests/test_triage_patch.py::test_s103_18_closing_a_blocker_unblocks_the_issue_that_depends_on_it` | `tests/test_triage_patch.py::test_s103_18_closing_a_blocker_unblocks_the_issue_that_depends_on_it` |
| `tests/test_triage_patch.py::test_s103_18_closing_the_opportunity_a_request_was_grouped_into_reads_it_again` | `tests/test_triage_patch.py::test_s103_18_closing_the_opportunity_a_request_was_grouped_into_reads_it_again` |
| `tests/test_triage_patch.py::test_s103_19_a_triaged_issue_falls_parked_due_by_the_clock_alone` | `tests/test_triage_patch.py::test_s103_19_a_triaged_issue_falls_parked_due_by_the_clock_alone` |
| `tests/test_triage_patch.py::test_s103_19_an_issue_not_yet_due_keeps_its_reading` | `tests/test_triage_patch.py::test_s103_19_an_issue_not_yet_due_keeps_its_reading` |
| `tests/test_triage_patch.py::test_s103_19_an_issue_past_its_due_is_read_again_though_nothing_updated_it` | `tests/test_triage_patch.py::test_s103_19_an_issue_past_its_due_is_read_again_though_nothing_updated_it` |
| `tests/test_triage_patch.py::test_s103_20_a_changed_parked_days_reads_every_open_issue` | `tests/test_triage_patch.py::test_s103_20_a_changed_parked_days_reads_every_open_issue` |
| `tests/test_triage_patch.py::test_s103_20_a_full_read_a_day_old_reads_every_open_issue` | `tests/test_triage_patch.py::test_s103_20_a_full_read_a_day_old_reads_every_open_issue` |
| `tests/test_triage_patch.py::test_s103_20_a_triage_read_with_other_flags_reads_every_open_issue` | `tests/test_triage_patch.py::test_s103_20_a_triage_read_with_other_flags_reads_every_open_issue` |
| `tests/test_triage_patch.py::test_s103_20_a_veto_window_opened_since_read_reads_in_full` | `tests/test_triage_patch.py::test_s103_20_a_veto_window_opened_since_read_reads_in_full` |
| `tests/test_triage_patch.py::test_s103_20_an_unreadable_snapshot_reads_every_open_issue` | `tests/test_triage_patch.py::test_s103_20_an_unreadable_snapshot_reads_every_open_issue` |
| `tests/test_triage_patch.py::test_s103_20_changed_inputs_read_every_open_issue` | `tests/test_triage_patch.py::test_s103_20_changed_inputs_read_every_open_issue` |
| `tests/test_triage_patch.py::test_s103_20_no_triage_reads_every_open_issue` | `tests/test_triage_patch.py::test_s103_20_no_triage_reads_every_open_issue` |
| `tests/test_triage_patch.py::test_s103_21_a_full_read_that_differs_from_the_patched_one_says_so_and_replaces_it` | `tests/test_triage_patch.py::test_s103_21_a_full_read_that_differs_from_the_patched_one_says_so_and_replaces_it` |
| `tests/test_triage_patch.py::test_s103_21_an_issue_updated_since_is_no_drift` | `tests/test_triage_patch.py::test_s103_21_an_issue_updated_since_is_no_drift` |
| `tests/test_triage_patch.py::test_s103_patch_an_unwritable_snapshot_exits_2_naming_it` | `tests/test_triage_patch.py::test_s103_patch_an_unwritable_snapshot_exits_2_naming_it` |
| `tests/test_triage_patch.py::test_s103_patch_goes_with_json_alone` | `tests/test_triage_patch.py::test_s103_patch_goes_without_a_label`; the rows are JSON whatever is asked, so `--patch` needs no `--json` |
| `tests/test_triage_roles.py::test_s036_11_the_script_carries_the_teams_list` | `tests/test_triage_roles.py::test_s036_11_the_script_carries_the_teams_list` |
| `tests/test_triage_roles.py::test_s036_12_with_role_flags_no_item_reads_no_assignee` | `tests/test_triage_roles.py::test_s036_12_with_role_flags_no_item_reads_no_assignee` |
| `tests/test_triage_roles.py::test_s036_6_a_malformed_or_incomplete_role_set_exits_2_naming_role` | `tests/test_triage_roles.py::test_s036_6_a_malformed_or_incomplete_role_set_exits_2_naming_role` |
| `tests/test_triage_roles.py::test_s036_7_wip_counts_no_role_item` | `tests/test_triage_roles.py::test_s036_7_wip_counts_no_role_item` |
| `tests/test_triage_roles.py::test_s036_8_assign_due_comes_after_the_decision_and_milestone_states` | `tests/test_triage_roles.py::test_s036_8_assign_due_comes_after_the_decision_and_milestone_states` |
| `tests/test_triage_roles.py::test_s036_8_the_script_exits_1_with_an_assign_list` | `tests/test_triage_roles.py::test_s036_8_the_script_exits_1_with_an_assign_list` |
| `tests/test_triage_roles.py::test_s036_9_an_assigned_human_item_s_script_line_keeps_its_state_and_note` | `tests/test_triage_roles.py::test_s036_9_an_assigned_human_item_s_script_line_keeps_its_state_and_note` |
| `tests/test_triage_state.py::test_1487_a_linked_or_assigned_upstream_report_reads_upstream` | `tests/test_triage_state.py::test_1487_a_linked_or_assigned_upstream_report_reads_upstream` |
| `tests/test_triage_state.py::test_1487_an_unlinked_unassigned_upstream_report_reads_unowned_and_no_action` | `tests/test_triage_state.py::test_1487_an_unlinked_unassigned_upstream_report_reads_unowned_and_no_action` |
| `tests/test_triage_state.py::test_1487_an_unowned_reports_open_question_still_asks_the_maintainer` | `tests/test_triage_state.py::test_1487_an_unowned_reports_open_question_still_asks_the_maintainer` |
| `tests/test_triage_state.py::test_1487_in_the_home_repo_an_unlinked_report_stays_upstream` | `tests/test_triage_state.py::test_1487_in_the_home_repo_an_unlinked_report_stays_upstream` |
| `tests/test_triage_state.py::test_1487_the_help_and_docstring_name_the_state` | `tests/test_triage_state.py::test_1487_the_help_and_docstring_name_the_state` |
| `tests/test_triage_state.py::test_1487_with_a_coordinator_an_unlinked_report_stays_upstream` | `tests/test_triage_state.py::test_1487_with_a_coordinator_an_unlinked_report_stays_upstream` |
| `tests/test_triage_state.py::test_1871_the_json_line_carries_no_assignees_and_exits_1` | `tests/test_triage_state.py::test_1871_the_json_line_carries_no_assignees_and_exits_1` |
| `tests/test_triage_state.py::test_3141_the_read_in_process_reads_as_the_script_run_as_a_process` | `tests/test_triage_state.py::test_3141_the_read_in_process_reads_as_the_script_run_as_a_process` |
| `tests/test_triage_state.py::test_s130_11_a_feature_issue_held_by_its_open_spec_pull_request_gets_a_start_record` | `tests/test_triage_state.py::test_s130_11_a_feature_issue_held_by_its_open_spec_pull_request_gets_a_start_record` |
| `tests/test_triage_state.py::test_s130_11_the_json_lines_carry_the_start_record_and_keep_states_and_notes` | `tests/test_triage_state.py::test_s130_11_the_json_lines_carry_the_start_record_and_keep_states_and_notes` |
| `tests/test_triage_state_ahead.py::test_1469_a_call_started_ahead_fails_where_the_run_reads_it` | `tests/test_triage_state_ahead.py::test_1469_a_call_started_ahead_fails_where_the_run_reads_it` |
| `tests/test_triage_state_ahead.py::test_1469_the_full_output_is_the_same_whichever_call_answers_first` | `tests/test_triage_state_ahead.py::test_1469_the_full_output_is_the_same_whichever_call_answers_first` |
| `tests/test_triage_state_in_package.py::test_s148_5_a_bad_argument_names_the_script_as_before` | `tests/test_triage_state_in_package.py::test_s169_19_a_bad_argument_is_a_refusal_as_json` |
| `tests/test_triage_state_in_package.py::test_s148_5_a_script_loaded_by_its_path_gets_the_package_modules_names_as_the_same_objects` | `tests/test_triage_state_in_package.py::test_s169_19_a_script_loaded_by_its_path_holds_no_names` |
| `tests/test_triage_state_in_package.py::test_s148_5_run_as_a_program_the_script_prints_what_the_module_prints` | `tests/test_triage_state_in_package.py::test_s169_19_the_script_prints_what_the_command_prints` |
| `tests/test_triage_state_in_package.py::test_s148_5_the_command_calls_the_modules_main_loading_no_file` | `tests/test_triage_state_in_package.py::test_s169_19_the_script_prints_what_the_command_prints` |
| `tests/test_triage_state_in_package.py::test_s148_5_the_logic_is_in_the_package_and_the_script_is_the_guard_and_the_shim` | `tests/test_triage_state_in_package.py::test_s169_19_the_old_modules_functions_are_its_readers_own`, `tests/test_scripts_all_in_package.py::test_s148_9_every_script_is_the_guard_and_the_shim` |
| `tests/test_triage_state_projects.py::test_s106_16_the_run_reads_the_held_projects_issues_blocked` | `tests/test_triage_state_projects.py::test_s106_16_the_run_reads_the_held_projects_issues_blocked` |
| `tests/test_triage_state_projects.py::test_s106_29_the_run_reads_a_started_project` | `tests/test_triage_state_projects.py::test_s106_29_the_run_reads_a_started_project` |
| `tests/test_triage_upstream.py::test_773_the_script_prints_the_coordinator_note_with_home` | `tests/test_triage_upstream.py::test_773_the_script_prints_the_coordinator_note_with_home` |
| `tests/test_triage_upstream.py::test_s038_13_a_repo_whose_only_open_issue_reads_upstream_exits_0` | `tests/test_triage_upstream.py::test_s038_13_a_repo_whose_only_open_issue_reads_upstream_exits_0` |
| `tests/test_triage_upstream.py::test_s038_14_a_malformed_home_exits_2` | `tests/test_triage_upstream.py::test_s038_14_a_malformed_home_exits_2` |
| `tests/test_triage_upstream.py::test_s038_15_the_watch_passes_the_product_home_as_home` | `tests/test_triage_upstream.py::test_s038_15_the_watch_passes_the_product_home_as_home` |
| `tests/test_watch_precheck_in_package.py::test_s148_7_a_triage_read_that_crashes_exits_1_with_its_traceback_as_the_child_did` | `tests/test_watch_precheck_in_package.py::test_s148_7_a_triage_read_that_crashes_stops_the_watch`; an unexpected failure is no read, so the watch stops with exit 2 where it read a run with no row |
| `tests/test_watch_precheck_in_package.py::test_s148_7_the_logic_is_in_the_package_and_the_script_is_the_guard_and_the_shim` | `tests/test_watch_precheck_in_package.py::test_s148_7_the_logic_is_in_the_package_and_the_script_is_the_guard_and_the_shim` |
| `tests/test_watch_state_start.py::test_s130_9_triage_marks_the_agents_issues_in_progress_under_wip_and_the_read_lists_them` | `tests/test_watch_state_start.py::test_s130_9_triage_marks_the_agents_issues_in_progress_under_wip_and_the_read_lists_them` |

## Lost fixes

| Fix | Held by |
|---|---|
| #3108, a comment whose id is refused ends no read | `tests/test_s169_triage_read.py::test_3108_a_comment_whose_id_is_refused_holds_its_issue_unread` |
| #3415, a `product show` child that fails with an empty message | `tests/test_direction_ids_revisit.py::test_s111_7_the_script_reads_decline_recheck_and_revisit_and_exits_1` |
| #3323, a self-found issue held until a maintainer's +1 (spec 165) | `tests/test_s165_self_found_hold.py::test_s165_3_each_held_state_reads_blocked` |
| #3386, a withdrawn question left out | `tests/test_s158_triage_facts.py::test_3386_a_withdrawn_question_is_gone_for_the_gate` |
| #3299, an author trusted by write access where the association reads NONE (D-223) | `tests/test_3299_trust_by_write_access.py::test_3299_one_author_read_member_by_one_token_and_none_by_another_is_trusted_alike` |
| #3176 and #3186, a parent never stacked on its own open sub-issue | `tests/test_s161_items_show.py::test_3176_a_parents_open_sub_issue_is_never_its_stack_base` |
| #3114, the rules load no subprocess, argparse or script | `tests/test_item_rules_boundary.py::test_3114_the_item_rules_load_no_subprocess_argparse_or_triage_script` |
| #3134, dead readers and uncalled functions removed | struck: a removal, it changed no answer |
| #3098, the cache row keeps the login and extraction version | `tests/test_s158_item_cache.py::test_s158_31_the_writers_record_the_login_they_extracted_with` |
| #3113, the item codec out of the triage read | `tests/test_item_facts_imports.py::test_3113_the_codec_runs_no_process_and_exits_nothing` |
| #3096, `items show` reads the direction of the `--repo` checkout | `tests/test_s161_items_show.py::test_3096_the_rules_read_the_repo_checkouts_direction_at_origin_head_from_another_folder` |
| #3062, each open item's parents read before the states | `tests/test_s161_items_show.py::test_3062_a_check_issue_answers_though_its_parent_has_a_parent_outside_the_drill` |
| #3049, no test monkeypatches (D-208) | `tests/test_no_monkeypatch.py::test_d208_no_test_names_a_banned_word` |
| #2961, a legacy text read as nothing, its item LEGACY | `tests/test_state_table.py::test_s127_12_state_legacy` |
| #2960, a declined request's older comments paged back | `tests/test_direction_ids_revisit.py::test_2960_a_declined_requests_older_comments_are_paged_back` |
| #2939, a pull request's waiting row from facts | `tests/test_s158_pull_rows.py::test_s158_14_the_pull_requests_row_is_its_needs_decision_question` |
| #2915 and #2924, the states derived from the facts | `tests/test_s158_triage_rules.py::test_s158_6_derive_gives_the_triage_reads_states` |
| #2934, a role holder may be any login GitHub serves | `tests/test_2934_review_leftovers.py::test_a_role_holder_may_be_any_login_github_serves` |
| #2923, the cross-issue context from the items' facts | `tests/test_s158_triage_context.py::test_cycles_read_from_the_facts_as_from_the_text` |
| #2921, VERIFY_CLOSED from a closed issue's facts | `tests/test_s158_triage_closed.py::test_the_closed_rows_read_the_facts_as_the_text` |
| #2922, a person's items and decisions from the facts | `tests/test_s158_triage_person.py::test_the_triage_rule_reads_the_facts_person_and_decisions_as_the_texts` |
| #2920, the pull request states from the facts | `tests/test_s158_pull_facts.py::test_the_pull_requests_read_from_the_facts_as_the_text_reads_them` |
| #2912, the item cache keeps the facts alone (spec 158) | `tests/test_s158_item_cache.py::test_s158_2_a_row_holds_the_facts_alone` |
| #2770 and #2771, no skill script loaded from a file | `tests/test_scripts_all_in_package.py::test_s148_9_no_package_module_loads_a_skill_script_from_its_file` |
| #2765, the script a CLI command, guarded | `tests/test_triage_state_in_package.py::test_s169_19_the_script_prints_what_the_command_prints` |
| #2655, a start record on each build candidate (S-130-11) | `tests/test_triage_state.py::test_s130_11_a_blocked_issue_reads_as_today_and_its_read_without_holds_names_each` |
| #2726, a decision note on an item with no question | `tests/test_decision_note.py::test_s144_1_an_answered_question_leaves_the_item_open_to_a_note` |
| #2266, an opportunity kept open on a condition | `tests/test_kept_open_until.py::test_2266_triage_state_notes_the_condition_of_a_kept_opportunity`, `tests/test_kept_open_until.py::test_2266_a_patched_read_notes_a_kept_opportunity_as_a_full_read_does` |
| #2616, a patched read keeps a check-after time as the reading's due | `tests/test_check_after.py::test_s133_7_patch_keeps_a_check_after_reading_due_at_its_time` |
| #2615, a check waits until the time its check-after comment names | `tests/test_check_after.py::test_s133_1_a_counting_check_after_comment_with_a_future_time_reads_blocked` |
| #2478, a spec pull request or a hold sentence only from a trusted author | `tests/test_triage_state.py::test_2478_an_outsider_s_spec_pr_holds_nothing`, `tests/test_triage_state.py::test_2478_a_hold_sentence_counts_only_from_a_trusted_author` |
| #2485, the holder computed once, on the row | `tests/test_one_holder_rule.py::test_2485_the_script_s_line_carries_s094_4_s_holder` |
| #2379, a feature issue held on its spec pull request (spec 126) | `tests/test_triage_state.py::test_s126_13_an_open_spec_pr_holds_its_triaged_issue_with_no_hold_sentence` |
| #2431, the readers take the states from the table | `tests/test_state_table_readers.py::test_s127_3_action_and_order_are_read_from_states` |
| #2430, the state table and `--states` (spec 127) | `tests/test_state_table.py::test_s127_2_states_prints_every_row_with_no_repo_and_no_github_read` |
| #2287, the independent calls started together, the output the same | `tests/test_triage_state_ahead.py::test_1469_the_full_output_is_the_same_whichever_call_answers_first` |
| #2248, a merged spec pull request is no build of an issue with a check | `tests/test_triage_state.py::test_2248_a_merged_spec_pr_is_no_build_of_an_issue_with_a_check` |
| #2162, a started head never held on its own check | `tests/test_triage_state_projects.py::test_s106_29_a_head_is_never_held_on_its_check_named_on_a_depends_on_line` |
| #1951, `--patch` reads again only what changed (spec 103) | `tests/test_triage_patch.py::test_s103_17_an_updated_issue_reads_it_and_the_issues_whose_links_name_it` |
| #2054, a request grouped into a closed opportunity | `tests/test_opportunity_closed.py::test_2054_a_request_whose_opportunity_closed_reads_opportunity_closed` |
| #2117, a read that met a transient error run once more | `tests/test_gh_call.py::test_2117_each_script_family_runs_a_502_read_once_more` |
| #1823, a started project read alike everywhere | `tests/test_project_started_reads.py::test_s106_30_a_head_with_no_parts_reads_closing_once_its_part_of_pr_merged` |
| #1802, a project's check issue waits on its work | `tests/test_triage_state_projects.py::test_s106_29_a_head_with_parts_waits_on_them_and_then_on_its_check` |
| #1741, a held project's issues held | `tests/test_triage_state_projects.py::test_s106_16_the_run_reads_the_held_projects_issues_blocked` |
| #1711, a goal plan whose work closed left to intake | `tests/test_triage_skill_plan_outcome.py::test_s097_5_a_plan_whose_work_closed_reads_triaged_never_unblocked` |
| #1591, a status comment changes no state (spec 090) | `tests/test_status_comment_readers.py::test_s090_6_triage_state_reads_the_same_state_and_note_with_a_status_comment` |
| #1482, a maintainer's relayed veto | `tests/test_triage_veto_window.py::test_1482_a_maintainers_relayed_veto_holds_past_the_window` |
| #1493, a newer triage comment takes up a closed hold | `tests/test_triage_state.py::test_1493_a_hold_closed_before_the_newest_triage_comment_holds_nothing` |
| #1491, a relay naming its person bare | struck: `shipmill gh` refuses it when it is written, and the read takes the relay's pair alone (spec 160) |
| #1492, a merged closer reads done only with no hold open | `tests/test_triage_state.py::test_1492_a_merged_closer_leaves_an_issue_with_an_open_child_blocked` |
| #1461, the verdict on a TRIAGED row | `tests/test_status_item.py::test_s088_7_triage_state_prints_the_verdict_on_a_triaged_line_only` |
| #1250, an expedite outcome's issues first in the room | `tests/test_expedite_order.py::test_s070_6_the_expedite_outcomes_are_read_by_the_label_events` |
| #1340, a relay read against its own question | `tests/test_relayed_answer.py::test_no_relay_after_the_question_still_reads_ask` |
| #1192, build issues wait out the veto window | `tests/test_triage_veto_window.py::test_s067_9_a_build_issue_waits_out_the_window_then_reads_as_without_it` |
| #1163, a postpone waits until its paths change | `tests/test_revisit_on.py::test_s061_14_a_postpone_whose_path_changed_is_revisited_naming_it` |
| #1087, a component's holds on the product's other repos | `tests/test_component_reads_product.py::test_s065_8_a_hold_on_the_home_is_read_with_the_read_token` |
| #914, the App's own drafts resumed (D-67) | `tests/test_triage_state.py::test_914_an_issue_whose_only_open_pr_is_the_apps_draft_reads_agent_draft` |
| #849, a relayed answer counts once the label is off | `tests/test_relayed_answer.py::test_a_relay_with_the_label_off_reads_answered_on_an_upgrade_issue` |
| #773, a component's hold on its home is the coordinator's (D-60) | `tests/test_triage_upstream.py::test_773_the_script_prints_the_coordinator_note_with_home` |
| #756, `--label` narrows the open issues | `tests/test_watch_tiers.py::test_triage_state_reads_only_the_labelled_open_issues_with_label` |
| #680 and #714, a `Depends on` line by its strict shape | `tests/test_chain_integrity.py::test_s041_4_prose_and_fenced_lines_hold_nothing` |
| #717, a parent's check before it closes | `tests/test_parent_check.py::test_s042_1_a_parent_with_a_check_whose_children_closed_reads_verify_due` |
| #635, the direction issue out of the rows | `tests/test_direction_issue.py::test_s034_5_a_trusted_authors_labelled_marked_issue_is_a_direction_issue` |
| #639, `role:<name>` items and `--role` (spec 036) | `tests/test_triage_roles.py::test_s036_7_a_role_item_is_a_person_s_item_exactly_as_a_human_one` |
| #608, a veto reads VETOED | `tests/test_vetoed.py::test_s030_14_a_collaborators_veto_after_the_bots_decided_marker_reads_vetoed` |
| #586, an upstream report waits outside (spec 038) | `tests/test_triage_upstream.py::test_s038_13_an_upstream_report_reads_upstream_whatever_else_it_would` |
| #377, the WIP limit without the roadmap (D-32) | `tests/test_state_triage.py::test_s169_19_the_room_is_a_field_of_the_answer`, `tests/test_triage_state.py::test_the_wip_limit_leaves_room_for_the_oldest_ready_issues` |
| #309, an answered question reads DECIDED | `tests/test_needs_decision.py::test_309_an_answer_linking_an_open_issue_reads_decided_not_blocked` |
| #161, a question waits, and the trust filter (spec 005) | `tests/test_needs_decision.py::test_s005_7_an_unanswered_question_reads_needs_decision_and_is_no_action` |
| #83, an incident closed by hand is no suspect close | `tests/test_triage_state.py::test_an_incident_closed_by_hand_is_not_a_suspect_close` |
| #71, a build issue held until its dependency closes | `tests/test_triage_state.py::test_a_build_issue_is_blocked_until_its_dependency_closes` |
| #68, a hold line with a plain `#N` | struck: a hold is read from its pair, a relation or a reading (spec 160), never from a line's text |
| #54, a hold on a spec pull request lifts when it merges | `tests/test_triage_state.py::test_a_hold_on_a_spec_pr_lifts_only_when_it_merges` |
| #24, GitHub's resource limits backed off from | `tests/test_triage_state.py::test_a_rejected_first_query_is_asked_again_at_half_the_size` |
| #19, the capped connections paged | `tests/test_triage_state.py::test_open_issues_past_the_first_100_are_classified` |
| #363 and #416, a commit naming the issue only mid-line closes nothing | `tests/test_state_triage.py::test_s169_19_a_commit_that_names_the_issue_only_mid_line_still_reads_suspect_close` |
| #3359, #3360 and #3362, the rules in `domain` and the reads in `forge` | `tests/test_s169_triage_read.py::test_s169_18_the_rules_are_domains_and_the_reads_forges` |
