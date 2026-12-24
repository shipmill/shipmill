# `script fleet queue`

Moved in spec 169's slice 21 (S-169-32) to `commands/script_fleet_queue.py`, what waits on the maintainer to
`commands/_script_fleet/waiting.py`, `specs.py` and `ordering.py`, the runs it makes to `forge/fleet_reads.py` and
its lines to `views/script_fleet_queue.py`

## Output

The lines are the same. What changes around them:

| Case | Before | Now | Test |
|---|---|---|---|
| A stdout that is no terminal | the lines | the object; `--text` for the lines | `tests/test_script_fleet.py::test_s169_32_text_is_the_table_and_json_the_object` |
| The object | `order`, `impact_error` and each item's `holds` only with `--order impact` | always there, null where they don't apply, with `ok`, `command` and `outcome` | `tests/test_fleet_queue.py::test_s069_8_login_comes_from_the_flag_before_gh` |
| A refusal: the fleet file, a login | `error: <message>` on stderr | an object with `ok` false on stdout, exit 2 | `tests/test_script_fleet.py::test_s169_32_a_login_that_is_none_is_refused_before_any_clone` |
| A clone's config the strict reader refuses | read past, unless it broke the product's home | that repo's REPO_ERROR, the others as usual, exit 2 (the maintainer's decision on #3375) | `tests/test_script_fleet.py::test_s169_32_a_config_the_strict_reader_refuses_is_its_own_repos_error` |
| Role flags that name no maintainer | the run stopped | that repo's REPO_ERROR | `tests/test_retro_findings.py::test_s169_25_role_flags_with_no_maintainer_are_each_repos_error_in_the_fleets_queue` |

## Cases

| Old test | Held by |
|---|---|
| `tests/test_fleet_queue.py::test_s069_1_an_unanswered_question_is_a_row_and_an_answered_one_is_none` | `tests/test_fleet_queue.py::test_s069_1_an_unanswered_question_is_a_row_and_an_answered_one_is_none` |
| `tests/test_fleet_queue.py::test_s069_1_an_outsiders_marker_never_times_the_question` | `tests/test_fleet_queue.py::test_s069_1_an_outsiders_marker_never_times_the_question` |
| `tests/test_fleet_queue.py::test_s069_1_a_question_with_no_marker_waits_since_its_label` | `tests/test_fleet_queue.py::test_s069_1_a_question_with_no_marker_waits_since_its_label` |
| `tests/test_fleet_queue.py::test_s069_2_a_with_person_item_assigned_to_the_reader_is_your_item` | `tests/test_fleet_queue.py::test_s069_2_a_with_person_item_assigned_to_the_reader_is_your_item` |
| `tests/test_fleet_queue.py::test_s069_2_the_reader_is_the_login_flag_before_gh` | `tests/test_fleet_queue.py::test_s069_2_the_reader_is_the_login_flag_before_gh` |
| `tests/test_fleet_queue.py::test_s069_2_a_with_person_line_without_assignees_or_since_stops_the_run` | `tests/test_fleet_queue.py::test_s069_2_a_with_person_line_without_assignees_or_since_stops_the_run` |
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
| `tests/test_fleet_queue.py::test_s069_6_an_item_in_question_is_in_no_other_row` | `tests/test_fleet_queue.py::test_s069_6_an_item_in_question_is_in_no_other_row` |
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
| `tests/test_fleet_queue.py::test_1409_roles_output_that_isnt_role_flags_stops_the_run` | `tests/test_fleet_queue.py::test_1409_roles_output_that_isnt_role_flags_stops_the_run` |
| `tests/test_fleet_queue.py::test_s069_13_the_fleet_section_documents_the_queue_its_rows_and_a_routine` | `tests/test_fleet_queue.py::test_s069_13_the_fleet_section_documents_the_queue_its_rows_and_a_routine` |
| `tests/test_fleet_queue.py::test_waited_text_reads_days_hours_and_minutes` | `tests/test_fleet_queue.py::test_waited_text_reads_days_hours_and_minutes` |
| `tests/test_fleet_queue.py::test_a_closed_item_or_one_whose_label_came_off_is_no_row` | `tests/test_fleet_queue.py::test_a_closed_item_or_one_whose_label_came_off_is_no_row` |
| `tests/test_fleet_queue.py::test_1487_an_unowned_upstream_report_waits_on_the_maintainer_until_linked_or_assigned` | `tests/test_fleet_queue.py::test_1487_an_unowned_upstream_report_waits_on_the_maintainer_until_linked_or_assigned` |
| `tests/test_fleet_queue.py::test_1487_an_unowned_report_whose_label_came_off_is_no_row` | `tests/test_fleet_queue.py::test_1487_an_unowned_report_whose_label_came_off_is_no_row` |
| `tests/test_fleet_queue.py::test_1487_in_a_component_triage_reads_with_the_clones_home` | `tests/test_fleet_queue.py::test_1487_in_a_component_triage_reads_with_the_clones_home` |
| `tests/test_fleet_queue.py::test_1487_in_a_home_repo_triage_reads_with_the_repo_itself_as_home` | `tests/test_fleet_queue.py::test_1487_in_a_home_repo_triage_reads_with_the_repo_itself_as_home` |
| `tests/test_fleet_queue.py::test_3446_a_repo_whose_check_prints_what_fleet_cant_read_is_one_repo_error_line_in_the_queue` | `tests/test_fleet_queue.py::test_3446_a_repo_whose_check_prints_what_fleet_cant_read_is_one_repo_error_line_in_the_queue` |
| `tests/test_fleet_queue.py::test_3446_a_time_a_repos_check_prints_that_fleet_cant_read_is_its_repo_error_line` | `tests/test_fleet_queue.py::test_3446_a_time_a_repos_check_prints_that_fleet_cant_read_is_its_repo_error_line` |
| `tests/test_fleet_queue.py::test_3446_a_bad_login_still_stops_the_whole_run` | `tests/test_fleet_queue.py::test_3446_a_bad_login_still_stops_the_whole_run` |
| `tests/test_fleet_queue.py::test_a_bot_login_that_isnt_a_login_is_refused` | `tests/test_fleet_queue.py::test_a_bot_login_that_isnt_a_login_is_refused` |
| `tests/test_fleet_queue.py::test_s086_13_order_impact_sorts_by_holds_then_oldest_and_prints_holds` | `tests/test_fleet_queue.py::test_s086_13_order_impact_sorts_by_holds_then_oldest_and_prints_holds` |
| `tests/test_fleet_queue.py::test_s086_13_a_tie_in_holds_keeps_the_oldest_first` | `tests/test_fleet_queue.py::test_s086_13_a_tie_in_holds_keeps_the_oldest_first` |
| `tests/test_fleet_queue.py::test_s086_13_json_gains_holds_and_order` | `tests/test_fleet_queue.py::test_s086_13_json_gains_holds_and_order` |
| `tests/test_fleet_queue.py::test_s086_13_without_order_impact_the_queue_and_its_commands_are_spec_069s` | `tests/test_fleet_queue.py::test_s086_13_without_order_impact_the_queue_and_its_commands_are_spec_069s` |
| `tests/test_fleet_queue.py::test_s086_13_a_failed_walk_prints_impact_error_keeps_the_oldest_first_and_exits_2` | `tests/test_fleet_queue.py::test_s086_13_a_failed_walk_prints_impact_error_keeps_the_oldest_first_and_exits_2` |
| `tests/test_fleet_queue.py::test_s086_13_a_walk_that_prints_no_rows_is_an_impact_error` | `tests/test_fleet_queue.py::test_s086_13_a_walk_that_prints_no_rows_is_an_impact_error` |
| `tests/test_fleet_queue.py::test_s086_13_the_walk_runs_when_a_repo_failed_and_keeps_its_repo_error` | `tests/test_fleet_queue.py::test_s086_13_the_walk_runs_when_a_repo_failed_and_keeps_its_repo_error` |
| `tests/test_fleet_queue.py::test_s086_13_chains_py_takes_the_walk_the_queue_runs` | `tests/test_fleet_queue.py::test_s086_13_chains_py_takes_the_walk_the_queue_runs` |
| `tests/test_fleet_queue.py::test_s086_14_the_skills_document_order_impact_and_the_chain_views` | `tests/test_fleet_queue.py::test_s086_14_the_skills_document_order_impact_and_the_chain_views` |
| `tests/test_fleet_queue_goal_states.py::test_s106_26_an_overdue_plan_and_an_opportunity_needing_a_goal_are_rows` | `tests/test_fleet_queue_goal_states.py::test_s106_26_an_overdue_plan_and_an_opportunity_needing_a_goal_are_rows` |
| `tests/test_fleet_queue_goal_states.py::test_s106_26_a_question_on_the_plan_keeps_its_own_phrase` | `tests/test_fleet_queue_goal_states.py::test_s106_26_a_question_on_the_plan_keeps_its_own_phrase` |
| `tests/test_fleet_queue_goal_states.py::test_s106_26_an_overdue_plan_without_its_date_is_refused` | `tests/test_fleet_queue_goal_states.py::test_s106_26_an_overdue_plan_without_its_date_is_refused` |
| `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_held_or_hold_met_plan_is_no_row` | `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_held_or_hold_met_plan_is_no_row` |
| `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_rechecked_plan_waits_since_the_later_of_its_revision_and_met_at` | `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_rechecked_plan_waits_since_the_later_of_its_revision_and_met_at` |
| `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_hold_not_met_or_malformed_on_a_plan_open_line` | `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_hold_not_met_or_malformed_on_a_plan_open_line` |
| `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_plan_given_its_met_at_waits_since_the_later_of_the_two` | `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_plan_given_its_met_at_waits_since_the_later_of_the_two` |
| `tests/test_intake_plans_answer_by.py::test_s106_8_the_queue_still_lists_an_overdue_plan` | `tests/test_intake_plans_answer_by.py::test_s106_8_the_queue_still_lists_an_overdue_plan` |
| `tests/test_retro_findings.py::test_s169_25_role_flags_the_fleets_queue_reads_through_retro_py_are_refused_with_exit_2` | `tests/test_retro_findings.py::test_s169_25_role_flags_with_no_maintainer_are_each_repos_error_in_the_fleets_queue` |
| `tests/test_s3415_refusal_reason.py::test_3415_the_fleets_queue_names_why_roles_refused` | `tests/test_s3415_refusal_reason.py::test_3415_the_fleets_queue_names_why_roles_refused` |
| `tests/test_state_triage.py::test_s169_19_the_fleet_queue_reads_an_answer_it_cant_read_as_the_repos_error` | `tests/test_state_triage.py::test_s169_19_the_fleet_queue_reads_an_answer_it_cant_read_as_the_repos_error` |
| `tests/test_state_triage.py::test_s169_19_the_fleet_queue_hands_the_clones_config_to_the_triage_read` | `tests/test_state_triage.py::test_s169_19_the_fleet_queue_hands_the_clones_config_to_the_triage_read` |
| `tests/test_status_plan_waits.py::test_an_open_plan_reads_as_the_queue_reads_it` | `tests/test_status_plan_waits.py::test_an_open_plan_reads_as_the_queue_reads_it` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1409, the clone's roles go to both state reads | `tests/test_fleet_queue.py::test_1409_both_state_scripts_carry_the_clones_roles` |
| #1487, the triage read gets the clone's `[product]` home | `tests/test_fleet_queue.py::test_1487_in_a_component_triage_reads_with_the_clones_home` |
| #3415, a moved command's refusal is named | `tests/test_s3415_refusal_reason.py::test_3415_the_fleets_queue_names_why_roles_refused` |
| #3446, output fleet can't read is one repo's error | `tests/test_fleet_queue.py::test_3446_a_repo_whose_check_prints_what_fleet_cant_read_is_one_repo_error_line_in_the_queue` |
| Spec 098, a plan held for a month isn't the oldest item | `tests/test_fleet_queue_plan_hold.py::test_s098_11_a_held_or_hold_met_plan_is_no_row` |
| #597, the pinned CLI run once more when uv's index lacks it | `src/shipmill/forge/fleet_reads.py` runs the roles read by `pinned` |
