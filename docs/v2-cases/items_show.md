# `items show`

Moved in spec 169's slice 6 (S-169-16); the answer is `ops/item_answer.py`, the item graph
`domain/graph_build.py`. The old tests run on the moved command through `tests/item_commands.py`, under
their old names but for the five whose name said what changed. What changed:

- An item that can't be read, or an item cache that can't open, exits 2, not 1 (S-158-17, spec 161
  section 2), and a refusal is the refusal object on stdout, not a line on stderr
- A GitHub read of the rules or a goal that fails is refused the same way, where it ended the process
  with exit 2 and no JSON
- `--view` with another word is refused as `invalid choice`, naming the five views, where the refusal
  named the Python type
- The settings are read by `policy.load`: a retired key is refused, and "merge when green" in
  `[agents] prompt` no longer raises the land level a pull request's row reads

## Cases

| Old test | Held by |
|---|---|
| `tests/test_s158_items_show.py::test_s158_14_items_show_drills_reads_derives_and_places_s149_3` | `tests/test_s158_items_show.py::test_s158_14_items_show_drills_reads_derives_and_places_s149_3` |
| `tests/test_s158_items_show.py::test_s158_14_the_drill_is_one_recursive_query_over_links_to_depth_20` | `tests/test_s158_items_show.py::test_s158_14_the_drill_is_one_recursive_query_over_links_to_depth_20` |
| `tests/test_s158_items_show.py::test_s158_14_the_drill_reads_what_a_newly_read_row_links_to` | `tests/test_s158_items_show.py::test_s158_14_the_drill_reads_what_a_newly_read_row_links_to` |
| `tests/test_s158_items_show.py::test_s158_11_a_warm_cache_lists_at_most_once_and_reads_no_pull_request` | `tests/test_s158_items_show.py::test_s158_11_a_warm_cache_lists_at_most_once_and_reads_no_pull_request` |
| `tests/test_s158_items_show.py::test_s158_11_the_logic_starts_no_process_and_no_merge_gate` | `tests/test_s158_items_show.py::test_s158_11_the_logic_starts_no_process_and_no_merge_gate` |
| `tests/test_s158_items_show.py::test_s158_15_the_gate_record_comes_from_tick_json_and_handed_json` | `tests/test_s158_items_show.py::test_s158_15_the_gate_record_comes_from_tick_json_and_handed_json` |
| `tests/test_s158_items_show.py::test_s158_16_fresh_reads_n_and_its_drill_again_and_nothing_else` | `tests/test_s158_items_show.py::test_s158_16_fresh_reads_n_and_its_drill_again_and_nothing_else` |
| `tests/test_s158_items_show.py::test_s158_17_an_unread_link_is_named_and_an_unread_n_raises` | `tests/test_s158_items_show.py::test_s158_17_an_unread_link_is_named_and_an_unread_n_raises` |
| `tests/test_s158_items_show.py::test_s158_17_the_cli_exits_0_with_a_link_unread_and_1_with_n_unread` | `tests/test_s158_items_show.py::test_s158_17_the_cli_exits_0_with_a_link_unread_and_2_with_n_unread` |
| `tests/test_s158_items_show.py::test_s158_16_the_cli_fresh_reads_with_max_age_0` | `tests/test_s158_items_show.py::test_s158_16_the_cli_fresh_reads_with_max_age_0` |
| `tests/test_s158_items_show.py::test_s158_31_items_show_records_the_login_its_rules_read_with` | `tests/test_s158_items_show.py::test_s158_31_items_show_records_the_login_its_rules_read_with` |
| `tests/test_s158_items_show.py::test_s158_24_items_show_imports_no_cache_and_runs_on_a_fake_source` | `tests/test_s158_items_show.py::test_s158_24_items_show_imports_no_cache_and_runs_on_a_fake_source` |
| `tests/test_s158_items_show.py::test_s158_26_the_counts_are_written_into_the_specs_verification` | `tests/test_s158_items_show.py::test_s158_26_the_counts_are_written_into_the_specs_verification` |
| `tests/test_s158_items_show.py::test_s158_14_the_drill_reads_n_s_parent_and_waiters_one_level_and_no_further` | `tests/test_s158_items_show.py::test_s158_14_the_drill_reads_n_s_parent_and_waiters_one_level_and_no_further` |
| `tests/test_s158_items_show.py::test_s158_14_the_drill_names_a_closed_item_and_goes_no_further` | `tests/test_s158_items_show.py::test_s158_14_the_drill_names_a_closed_item_and_goes_no_further` |
| `tests/test_s158_items_show.py::test_s158_17_a_failed_list_read_of_a_linked_repo_leaves_its_items_unread` | `tests/test_s158_items_show.py::test_s158_17_a_failed_list_read_of_a_linked_repo_leaves_its_items_unread` |
| `tests/test_s158_items_show.py::test_s158_17_the_cli_exits_0_when_a_linked_repos_item_cant_be_read` | `tests/test_s158_items_show.py::test_s158_17_the_cli_exits_0_when_a_linked_repos_item_cant_be_read` |
| `tests/test_s158_items_show.py::test_s158_17_the_cli_exits_1_when_ns_own_repo_cant_be_listed` | `tests/test_s158_items_show.py::test_s158_17_the_cli_exits_2_when_ns_own_repo_cant_be_listed` |
| `tests/test_s158_items_show.py::test_s158_15_a_malformed_until_in_tick_json_names_the_file` | `tests/test_s158_items_show.py::test_s158_15_a_malformed_until_in_tick_json_names_the_file` |
| `tests/test_s158_items_show.py::test_s158_14_items_show_derives_with_this_versions_triage_rules` | `tests/test_s158_items_show.py::test_s158_14_items_show_derives_with_this_versions_triage_rules` |
| `tests/test_s158_items_show.py::test_s158_11_the_host_and_app_logins_are_kept_answers` | `tests/test_s158_items_show.py::test_s158_11_the_host_and_app_logins_are_kept_answers` |
| `tests/test_s158_items_show.py::test_s158_14_a_waiter_keeps_its_repos_spelling` | `tests/test_s158_items_show.py::test_s158_14_a_waiter_keeps_its_repos_spelling` |
| `tests/test_s158_items_show.py::test_s158_14_items_show_derives_s149_3_with_the_real_triage_rules` | `tests/test_s158_items_show.py::test_s158_14_items_show_derives_s149_3_with_the_real_triage_rules` |
| `tests/test_s158_items_show.py::test_s158_14_a_linked_issues_parent_is_read_for_the_rules` | `tests/test_s158_items_show.py::test_s158_14_a_linked_issues_parent_is_read_for_the_rules` |
| `tests/test_s158_items_show_parity.py::test_s158_14_an_issue_held_on_an_open_pull_request_chains_through_its_row` | `tests/test_s158_items_show_parity.py::test_s158_14_an_issue_held_on_an_open_pull_request_chains_through_its_row` |
| `tests/test_s158_items_show_parity.py::test_s158_14_an_issue_held_on_an_issue_in_progress_chains_through_its_pull_request` | `tests/test_s158_items_show_parity.py::test_s158_14_an_issue_held_on_an_issue_in_progress_chains_through_its_pull_request` |
| `tests/test_s158_items_show_parity.py::test_s158_14_an_umbrella_whose_holds_closed_waits_on_its_check` | `tests/test_s158_items_show_parity.py::test_s158_14_an_umbrella_whose_holds_closed_waits_on_its_check` |
| `tests/test_s158_items_show_parity.py::test_the_drill_reaches_the_items_a_comments_hold_names` | `tests/test_s158_items_show_parity.py::test_the_drill_reaches_the_items_a_comments_hold_names` |
| `tests/test_s158_items_show_parity.py::test_a_notes_waits_are_the_ones_status_item_reads` | `tests/test_s158_items_show_parity.py::test_a_notes_waits_are_the_ones_status_item_reads` |
| `tests/test_s161_items_show.py::test_s161_1_a_warm_cache_lists_n_s_repo_once_under_fresh_and_reads_each_open_item_again` | `tests/test_s161_items_show.py::test_s161_1_a_warm_cache_lists_n_s_repo_once_under_fresh_and_reads_each_open_item_again` |
| `tests/test_s161_items_show.py::test_s161_1_items_show_runs_no_gate_watch_state_or_pr_gate` | `tests/test_s161_items_show.py::test_s161_1_items_show_runs_no_gate_watch_state_or_pr_gate` |
| `tests/test_s161_items_show.py::test_s161_6_a_moved_updated_at_reads_n_again_with_no_fresh` | `tests/test_s161_items_show.py::test_s161_6_a_moved_updated_at_reads_n_again_with_no_fresh` |
| `tests/test_s161_items_show.py::test_s161_8_fresh_reads_n_and_its_drill_with_max_age_0` | `tests/test_s161_items_show.py::test_s161_8_fresh_reads_n_and_its_drill_with_max_age_0` |
| `tests/test_s161_items_show.py::test_s162_16_json_is_json_of_the_graph_with_its_keys_alone` | `tests/test_s161_items_show.py::test_s162_16_json_is_json_of_the_graph_with_its_keys_alone` |
| `tests/test_s161_items_show.py::test_s162_17_text_is_graph_text_of_the_graph` | `tests/test_s161_items_show.py::test_s162_17_text_is_graph_text_of_the_graph` |
| `tests/test_s161_items_show.py::test_s162_17_off_a_terminal_json_both_flags_exit_2_and_v_is_refused` | `tests/test_s161_items_show.py::test_s162_17_off_a_terminal_json_both_flags_exit_2_and_v_is_refused` |
| `tests/test_s161_items_show.py::test_s161_22_a_terminal_reads_text_unless_json_is_forced` | `tests/test_s161_items_show.py::test_s161_22_a_terminal_reads_text_unless_json_is_forced` |
| `tests/test_s161_items_show.py::test_s162_10_a_candidate_at_the_wip_limit_is_held_by_the_wip_clause` | `tests/test_s161_items_show.py::test_s162_10_a_candidate_at_the_wip_limit_is_held_by_the_wip_clause` |
| `tests/test_s161_items_show.py::test_s162_10_a_candidate_at_the_questions_limit_is_held_by_the_questions_clause` | `tests/test_s161_items_show.py::test_s162_10_a_candidate_at_the_questions_limit_is_held_by_the_questions_clause` |
| `tests/test_s161_items_show.py::test_s162_10_under_the_limits_a_candidate_is_taken_and_a_non_candidate_is_not` | `tests/test_s161_items_show.py::test_s162_10_under_the_limits_a_candidate_is_taken_and_a_non_candidate_is_not` |
| `tests/test_s161_items_show.py::test_s162_16_the_open_set_is_read_through_the_cache_always` | `tests/test_s161_items_show.py::test_s162_16_the_open_set_is_read_through_the_cache_always` |
| `tests/test_s161_items_show.py::test_s162_10_a_hold_opened_after_the_kept_answers_holds_the_next_call` | `tests/test_s161_items_show.py::test_s162_10_a_hold_opened_after_the_kept_answers_holds_the_next_call` |
| `tests/test_s161_items_show.py::test_s161_23_the_hold_clause_is_start_py_s_own` | `tests/test_s161_items_show.py::test_s161_23_the_hold_clause_is_start_py_s_own` |
| `tests/test_s161_items_show.py::test_s162_19_a_pull_request_carries_no_verdict_until_the_gate_judges_its_head` | `tests/test_s161_items_show.py::test_s162_19_a_pull_request_carries_no_verdict_until_the_gate_judges_its_head` |
| `tests/test_s161_items_show.py::test_s162_19_an_item_with_no_tick_reads_no_tick_recorded` | `tests/test_s161_items_show.py::test_s162_19_an_item_with_no_tick_reads_no_tick_recorded` |
| `tests/test_s161_items_show.py::test_s162_19_an_item_the_last_tick_didnt_walk_names_its_time` | `tests/test_s161_items_show.py::test_s162_19_an_item_the_last_tick_didnt_walk_names_its_time` |
| `tests/test_s161_items_show.py::test_s162_19_what_keeps_it_open_names_the_open_and_unread_items_and_not_the_closed` | `tests/test_s161_items_show.py::test_s162_19_what_keeps_it_open_names_the_open_and_unread_items_and_not_the_closed` |
| `tests/test_s161_items_show.py::test_s161_24_the_step_is_the_newest_trusted_hand_offs` | `tests/test_s161_items_show.py::test_s161_24_the_step_is_the_newest_trusted_hand_offs` |
| `tests/test_s161_items_show.py::test_s162_19_the_newest_trusted_hand_off_is_detail_step` | `tests/test_s161_items_show.py::test_s162_19_the_newest_trusted_hand_off_is_detail_step` |
| `tests/test_s161_items_show.py::test_s162_9_items_show_answers_through_items_show_and_present_render` | `tests/test_s161_items_show.py::test_s162_9_items_show_answers_through_item_answer_and_the_runner_prints` |
| `tests/test_s161_items_show.py::test_s162_9_only_start_py_builds_a_start_hold` | `tests/test_s161_items_show.py::test_s162_9_only_start_py_builds_a_start_hold` |
| `tests/test_s161_items_show.py::test_s162_16_the_graph_refuses_a_field_of_the_wrong_type` | `tests/test_s161_items_show.py::test_s162_16_the_graph_refuses_a_field_of_the_wrong_type` |
| `tests/test_s161_items_show.py::test_s162_16_until_is_a_moment_printed_as_iso` | `tests/test_s161_items_show.py::test_s162_16_until_is_a_moment_printed_as_iso` |
| `tests/test_s161_items_show.py::test_s161_21_a_title_s_control_characters_print_escaped` | `tests/test_s161_items_show.py::test_s161_21_a_title_s_control_characters_print_escaped` |
| `tests/test_s161_items_show.py::test_s161_21_a_list_whose_item_holds_a_comma_prints_as_json` | `tests/test_s161_items_show.py::test_s161_21_a_list_whose_item_holds_a_comma_prints_as_json` |
| `tests/test_s161_items_show.py::test_s161_19_plain_refuses_a_set_a_non_str_key_and_nan` | `tests/test_s161_items_show.py::test_s161_19_plain_refuses_a_set_a_non_str_key_and_nan` |
| `tests/test_s161_items_show.py::test_s161_1_n_s_repo_is_listed_first_and_the_drill_lists_other_repos_by_the_kept_age` | `tests/test_s161_items_show.py::test_s161_1_n_s_repo_is_listed_first_and_the_drill_lists_other_repos_by_the_kept_age` |
| `tests/test_s161_items_show.py::test_s162_10_under_fresh_a_hold_opened_since_still_holds` | `tests/test_s161_items_show.py::test_s162_10_under_fresh_a_hold_opened_since_still_holds` |
| `tests/test_s161_items_show.py::test_s162_10_a_read_only_cache_still_lists_n_s_repo` | `tests/test_s161_items_show.py::test_s162_10_a_read_only_cache_still_lists_n_s_repo` |
| `tests/test_s161_items_show.py::test_s161_1_a_failed_list_read_of_n_s_repo_fails_the_answer` | `tests/test_s161_items_show.py::test_s161_1_a_failed_list_read_of_n_s_repo_fails_the_answer` |
| `tests/test_s161_items_show.py::test_s161_23_the_land_levels_hold_read_is_live` | `tests/test_s161_items_show.py::test_s161_23_the_land_levels_hold_read_is_live` |
| `tests/test_s161_items_show.py::test_s162_10_an_issue_waiting_on_the_maintainer_counts_toward_questions` | `tests/test_s161_items_show.py::test_s162_10_an_issue_waiting_on_the_maintainer_counts_toward_questions` |
| `tests/test_s161_items_show.py::test_s161_4_fresh_reads_the_open_set_within_cache_days` | `tests/test_s161_items_show.py::test_s161_4_fresh_reads_the_open_set_within_cache_days` |
| `tests/test_s161_items_show.py::test_s161_4_an_unread_open_item_fails_the_start_answer` | `tests/test_s161_items_show.py::test_s161_4_an_unread_open_item_fails_the_start_answer` |
| `tests/test_s161_items_show.py::test_s162_10_a_stack_base_reads_as_stacked_from_the_list_reads_branch` | `tests/test_s161_items_show.py::test_s162_10_a_stack_base_reads_as_stacked_from_the_list_reads_branch` |
| `tests/test_s161_items_show.py::test_s161_21_a_bidi_control_prints_escaped` | `tests/test_s161_items_show.py::test_s161_21_a_bidi_control_prints_escaped` |
| `tests/test_s161_items_show.py::test_s161_21_separators_and_zero_width_characters_print_escaped` | `tests/test_s161_items_show.py::test_s161_21_separators_and_zero_width_characters_print_escaped` |
| `tests/test_s161_items_show.py::test_s161_4_triage_rules_start_gives_the_triage_reads_start_record` | `tests/test_s161_items_show.py::test_s161_4_triage_rules_start_gives_the_triage_reads_start_record` |
| `tests/test_s161_items_show.py::test_s161_4_the_triage_groups_compare_start_records_with_holds` | `tests/test_s161_items_show.py::test_s161_4_the_triage_groups_compare_start_records_with_holds` |
| `tests/test_s161_items_show.py::test_s162_10_a_persons_issue_in_progress_is_not_agents_work` | `tests/test_s161_items_show.py::test_s162_10_a_persons_issue_in_progress_is_not_agents_work` |
| `tests/test_s161_items_show.py::test_s162_10_an_agents_issue_in_progress_still_counts` | `tests/test_s161_items_show.py::test_s162_10_an_agents_issue_in_progress_still_counts` |
| `tests/test_s161_items_show.py::test_s162_19_an_issues_closing_pull_request_keeps_nothing_open` | `tests/test_s161_items_show.py::test_s162_19_an_issues_closing_pull_request_keeps_nothing_open` |
| `tests/test_s161_items_show.py::test_s162_10_a_held_clauses_item_is_a_blocking_edge_from_the_root` | `tests/test_s161_items_show.py::test_s162_10_a_held_clauses_item_is_a_blocking_edge_from_the_root` |
| `tests/test_s161_items_show.py::test_3065_a_held_item_that_cant_be_read_is_a_node_named_unread` | `tests/test_s161_items_show.py::test_3065_a_held_item_that_cant_be_read_is_a_node_named_unread` |
| `tests/test_s161_items_show.py::test_3065_items_show_refuses_a_hold_the_start_predicate_refuses` | `tests/test_s161_items_show.py::test_3065_items_show_refuses_a_hold_the_start_predicate_refuses` |
| `tests/test_s161_items_show.py::test_s162_19_children_are_the_open_members_over_part_of` | `tests/test_s161_items_show.py::test_s162_19_children_are_the_open_members_over_part_of` |
| `tests/test_s161_items_show.py::test_3062_a_check_issue_answers_though_its_parent_has_a_parent_outside_the_drill` | `tests/test_s161_items_show.py::test_3062_a_check_issue_answers_though_its_parent_has_a_parent_outside_the_drill` |
| `tests/test_s161_items_show.py::test_3062_a_parents_parent_that_cant_be_read_is_named_with_why` | `tests/test_s161_items_show.py::test_3062_a_parents_parent_that_cant_be_read_is_named_with_why` |
| `tests/test_s161_items_show.py::test_3062_a_real_disagreement_names_both_parents` | `tests/test_s161_items_show.py::test_3062_a_real_disagreement_names_both_parents` |
| `tests/test_s161_items_show.py::test_3096_the_rules_read_the_repo_checkouts_direction_at_origin_head_from_another_folder` | `tests/test_s161_items_show.py::test_3096_the_rules_read_the_repo_checkouts_direction_at_origin_head_from_another_folder` |
| `tests/test_s161_items_show.py::test_3096_the_rules_read_the_direction_through_the_reader_passed_in` | `tests/test_s161_items_show.py::test_3096_the_rules_read_the_direction_through_the_reader_passed_in` |
| `tests/test_s161_items_show.py::test_3096_a_missing_or_malformed_direction_exits_1_naming_it` | `tests/test_s161_items_show.py::test_3096_a_missing_or_malformed_direction_exits_2_naming_it` |
| `tests/test_s161_items_show.py::test_3176_a_parents_open_sub_issue_is_never_its_stack_base` | `tests/test_s161_items_show.py::test_3176_a_parents_open_sub_issue_is_never_its_stack_base` |
| `tests/test_s161_goal_show.py::test_s161_28_unchanged_shas_make_one_tree_read_and_read_no_direction_file` | `tests/test_s161_goal_show.py::test_s161_28_unchanged_shas_make_one_tree_read_and_read_no_direction_file` |
| `tests/test_s161_goal_show.py::test_s161_28_a_push_reads_the_direction_again_and_drops_a_goal_it_no_longer_has` | `tests/test_s161_goal_show.py::test_s161_28_a_push_reads_the_direction_again_and_drops_a_goal_it_no_longer_has` |
| `tests/test_s161_goal_show.py::test_s161_28_as_it_is_the_kept_goal_rows_answer_with_no_tree_read` | `tests/test_s161_goal_show.py::test_s161_28_as_it_is_the_kept_goal_rows_answer_with_no_tree_read` |
| `tests/test_s161_goal_show.py::test_s161_28_as_it_is_a_goal_added_since_the_rows_were_kept_is_read` | `tests/test_s161_goal_show.py::test_s161_28_as_it_is_a_goal_added_since_the_rows_were_kept_is_read` |
| `tests/test_s161_goal_show.py::test_s161_28_a_goal_row_older_than_max_age_reads_the_direction_again` | `tests/test_s161_goal_show.py::test_s161_28_a_goal_row_older_than_max_age_reads_the_direction_again` |
| `tests/test_s161_goal_show.py::test_s161_28_a_measure_exits_2_naming_goals_report` | `tests/test_s161_goal_show.py::test_s161_28_a_measure_exits_2_naming_goals_report` |
| `tests/test_s161_goal_show.py::test_s161_28_a_repo_without_a_direction_has_no_goal` | `tests/test_s161_goal_show.py::test_s161_28_a_repo_without_a_direction_has_no_goal` |
| `tests/test_s161_goal_show.py::test_s162_19_plans_and_projects_are_the_goals_members_with_their_own_readings` | `tests/test_s161_goal_show.py::test_s162_19_plans_and_projects_are_the_goals_members_with_their_own_readings` |
| `tests/test_s161_goal_show.py::test_s162_15_an_unlabelled_pair_and_an_accept_relay_link_nothing` | `tests/test_s161_goal_show.py::test_s162_15_an_unlabelled_pair_and_an_accept_relay_link_nothing` |
| `tests/test_s161_goal_show.py::test_s162_15_the_goals_take_carries_goal_states_state_holder_and_needs` | `tests/test_s161_goal_show.py::test_s162_15_the_goals_take_carries_goal_states_state_holder_and_needs` |
| `tests/test_s161_goal_show.py::test_s162_10_a_goals_member_is_held_by_the_wip_clause_as_items_show_n_holds_it` | `tests/test_s161_goal_show.py::test_s162_10_a_goals_member_is_held_by_the_wip_clause_as_items_show_n_holds_it` |
| `tests/test_s161_goal_show.py::test_s162_17_items_show_g_n_prints_the_goals_graph_as_json_and_text` | `tests/test_s161_goal_show.py::test_s162_17_items_show_g_n_prints_the_goals_graph_as_json_and_text` |
| `tests/test_s161_goal_show.py::test_3174_a_goals_fresh_on_a_warm_cache_reads_each_open_row_again` | `tests/test_s161_goal_show.py::test_3174_a_goals_fresh_on_a_warm_cache_reads_each_open_row_again` |
| `tests/test_s161_goal_show.py::test_s161_28_the_github_reads_take_the_tree_in_one_query_and_a_file_at_its_commit` | `tests/test_s161_goal_show.py::test_s161_28_the_github_reads_take_the_tree_in_one_query_and_a_file_at_its_commit` |
| `tests/test_s161_goal_show.py::test_s161_30_without_an_app_a_plan_pair_counts_only_from_an_author_trusted_to_write_it` | `tests/test_s161_goal_show.py::test_s161_30_without_an_app_a_plan_pair_counts_only_from_an_author_trusted_to_write_it` |
| `tests/test_s161_goal_show.py::test_s161_30_where_the_app_is_set_its_own_plan_counts_and_another_authors_doesnt` | `tests/test_s161_goal_show.py::test_s161_30_where_the_app_is_set_its_own_plan_counts_and_another_authors_doesnt` |
| `tests/test_s161_goal_show.py::test_the_goal_review_is_asked_only_of_a_passed_date_or_a_tagged_release` | `tests/test_s161_goal_show.py::test_the_goal_review_is_asked_only_of_a_passed_date_or_a_tagged_release` |
| `tests/test_s161_goal_show.py::test_s161_28_a_direction_gone_entirely_clears_its_kept_rows` | `tests/test_s161_goal_show.py::test_s161_28_a_direction_gone_entirely_clears_its_kept_rows` |
| `tests/test_s161_goal_show.py::test_s161_28_the_kept_direction_is_read_in_one_snapshot` | `tests/test_s161_goal_show.py::test_s161_28_the_kept_direction_is_read_in_one_snapshot` |
| `tests/test_s161_as_is.py::test_s161_32_a_warm_default_call_makes_no_read_of_github` | `tests/test_s161_as_is.py::test_s161_32_a_warm_default_call_makes_no_read_of_github` |
| `tests/test_s161_as_is.py::test_s161_32_the_start_predicate_counts_the_kept_open_set_with_no_read` | `tests/test_s161_as_is.py::test_s161_32_the_start_predicate_counts_the_kept_open_set_with_no_read` |
| `tests/test_s161_as_is.py::test_s161_32_the_rules_kept_answers_and_hold_are_served_as_they_are` | `tests/test_s161_as_is.py::test_s161_32_the_rules_kept_answers_and_hold_are_served_as_they_are` |
| `tests/test_s161_as_is.py::test_s161_34_the_rules_hold_and_the_answer_share_one_list_read` | `tests/test_s161_as_is.py::test_s161_34_the_rules_hold_and_the_answer_share_one_list_read` |
| `tests/test_s161_as_is.py::test_s161_32_stored_reads_still_refuse_an_age_past_the_hour_other_than_as_is` | `tests/test_s161_as_is.py::test_s161_32_stored_reads_still_refuse_an_age_past_the_hour_other_than_as_is` |
| `tests/test_s161_as_is.py::test_s161_33_a_missing_row_reads_that_row_alone` | `tests/test_s161_as_is.py::test_s161_33_a_missing_row_reads_that_row_alone` |
| `tests/test_s161_as_is.py::test_s161_33_a_kept_row_is_served_however_stale` | `tests/test_s161_as_is.py::test_s161_33_a_kept_row_is_served_however_stale` |
| `tests/test_s161_as_is.py::test_s161_34_a_missing_listing_is_read_once` | `tests/test_s161_as_is.py::test_s161_34_a_missing_listing_is_read_once` |
| `tests/test_s161_as_is.py::test_s161_34_a_kept_listing_reads_back_as_it_was_listed` | `tests/test_s161_as_is.py::test_s161_34_a_kept_listing_reads_back_as_it_was_listed` |
| `tests/test_s161_as_is.py::test_s161_34_a_kept_listing_that_doesnt_parse_is_refused` | `tests/test_s161_as_is.py::test_s161_34_a_kept_listing_that_doesnt_parse_is_refused` |
| `tests/test_s161_as_is.py::test_s161_34_a_listing_older_than_its_bound_is_read_again` | `tests/test_s161_as_is.py::test_s161_34_a_listing_older_than_its_bound_is_read_again` |
| `tests/test_s161_as_is.py::test_s161_34_with_no_kept_listing_a_failed_list_read_fails_closed` | `tests/test_s161_as_is.py::test_s161_34_with_no_kept_listing_a_failed_list_read_fails_closed` |
| `tests/test_s161_as_is.py::test_s161_34_a_hold_in_the_kept_listing_holds_the_candidate` | `tests/test_s161_as_is.py::test_s161_34_a_hold_in_the_kept_listing_holds_the_candidate` |
| `tests/test_s161_as_is.py::test_s161_35_fresh_lists_and_reads_n_and_its_drill_again` | `tests/test_s161_as_is.py::test_s161_35_fresh_lists_and_reads_n_and_its_drill_again` |
| `tests/test_s161_as_is.py::test_s161_35_a_hold_opened_since_holds_under_fresh_alone` | `tests/test_s161_as_is.py::test_s161_35_a_hold_opened_since_holds_under_fresh_alone` |
| `tests/test_s161_as_is.py::test_s161_36_json_and_text_name_no_cache_age` | `tests/test_s161_as_is.py::test_s161_36_json_and_text_name_no_cache_age` |
| `tests/test_s161_as_is.py::test_3172_an_empty_cache_with_agents_set_answers_n` | `tests/test_s161_as_is.py::test_3172_an_empty_cache_with_agents_set_answers_n` |
| `tests/test_s161_as_is.py::test_3195_a_fresh_list_read_before_the_rules_asks_the_app_login_of_no_one_else` | `tests/test_s161_as_is.py::test_3195_a_fresh_list_read_before_the_rules_asks_the_app_login_of_no_one_else` |
| `tests/test_s161_fresh_live.py::test_s161_40_fresh_reads_the_open_set_and_every_repo_the_drill_reaches_live` | `tests/test_s161_fresh_live.py::test_s161_40_fresh_reads_the_open_set_and_every_repo_the_drill_reaches_live` |
| `tests/test_s161_fresh_live.py::test_s161_40_fresh_serves_no_kept_answer_of_the_rules_repo_reads` | `tests/test_s161_fresh_live.py::test_s161_40_fresh_serves_no_kept_answer_of_the_rules_repo_reads` |
| `tests/test_s161_fresh_live.py::test_s161_40_help_calls_fresh_a_debugging_read` | `tests/test_s161_fresh_live.py::test_s161_40_help_calls_fresh_a_debugging_read` |
| `tests/test_s162_output.py::test_s162_18_graph_text_prints_every_part_of_a_graph_that_has_them` | `tests/test_s162_output.py::test_s162_18_graph_text_prints_every_part_of_a_graph_that_has_them` |
| `tests/test_s162_output.py::test_s162_18_section_4_holds_on_the_hand_built_graph` | `tests/test_s162_output.py::test_s162_18_section_4_holds_on_the_hand_built_graph` |
| `tests/test_s162_output.py::test_s162_18_a_goal_whose_only_plan_is_closed_prints_the_plan_and_its_open_project` | `tests/test_s162_output.py::test_s162_18_a_goal_whose_only_plan_is_closed_prints_the_plan_and_its_open_project` |
| `tests/test_s162_output.py::test_s162_18_an_issue_with_one_closing_pull_request_prints_its_closed_by_line` | `tests/test_s162_output.py::test_s162_18_an_issue_with_one_closing_pull_request_prints_its_closed_by_line` |
| `tests/test_s162_output.py::test_s162_18_present_imports_nothing_that_reads` | `tests/test_s162_output.py::test_s162_18_present_imports_nothing_that_reads` |
| `tests/test_s162_output.py::test_s162_16_json_of_the_graph_names_its_fields_as_the_model_names_them` | `tests/test_s162_output.py::test_s162_16_json_of_the_graph_names_its_fields_as_the_model_names_them` |
| `tests/test_s162_output.py::test_s162_20_the_old_answer_its_views_and_its_text_are_gone` | `tests/test_s162_output.py::test_s162_20_the_old_answer_its_views_and_its_text_are_gone` |
| `tests/test_s162_output.py::test_s162_22_each_amended_criterion_of_spec_161_says_so_and_keeps_its_text` | `tests/test_s162_output.py::test_s162_22_each_amended_criterion_of_spec_161_says_so_and_keeps_its_text` |
| `tests/test_s162_output.py::test_s162_23_the_measurement_is_written_into_the_specs_verification` | `tests/test_s162_output.py::test_s162_23_the_measurement_is_written_into_the_specs_verification` |
| `tests/test_s162_output.py::test_3177_a_closed_node_reads_closed_and_a_pulls_null_state_is_left_out` | `tests/test_s162_output.py::test_3177_a_closed_node_reads_closed_and_a_pulls_null_state_is_left_out` |
| `tests/test_s163_views.py::test_s163_1_graph_view_names_the_five_views_in_order` | `tests/test_s163_views.py::test_s163_1_graph_view_names_the_five_views_in_order` |
| `tests/test_s163_views.py::test_s163_1_each_view_prints_its_graph_as_json_and_text` | `tests/test_s163_views.py::test_s163_1_each_view_prints_its_graph_as_json_and_text` |
| `tests/test_s163_views.py::test_s163_1_items_show_g_n_takes_each_view` | `tests/test_s163_views.py::test_s163_1_items_show_g_n_takes_each_view` |
| `tests/test_s163_views.py::test_s163_1_an_unknown_view_exits_2` | `tests/test_s163_views.py::test_s163_1_an_unknown_view_exits_2` |
| `tests/test_s163_views.py::test_s163_2_tree_is_the_whole_graph` | `tests/test_s163_views.py::test_s163_2_tree_is_the_whole_graph` |
| `tests/test_s163_views.py::test_s163_2_each_view_keeps_what_it_names_on_hand_built_graphs` | `tests/test_s163_views.py::test_s163_2_each_view_keeps_what_it_names_on_hand_built_graphs` |
| `tests/test_s163_views.py::test_s163_2_a_view_keeps_the_graphs_shape_and_gives_itself_again` | `tests/test_s163_views.py::test_s163_2_a_view_keeps_the_graphs_shape_and_gives_itself_again` |
| `tests/test_s163_views.py::test_s163_2_present_imports_nothing_that_reads` | `tests/test_s163_views.py::test_s163_2_present_imports_nothing_that_reads` |
| `tests/test_s163_views.py::test_s163_3_each_view_of_an_issue_root_prints_its_parts_alone` | `tests/test_s163_views.py::test_s163_3_each_view_of_an_issue_root_prints_its_parts_alone` |
| `tests/test_s163_views.py::test_s163_3_a_pull_request_roots_closes_line_prints_in_tree_alone` | `tests/test_s163_views.py::test_s163_3_a_pull_request_roots_closes_line_prints_in_tree_alone` |
| `tests/test_s163_views.py::test_s163_3_a_goal_root_prints_its_by_line_in_each_view` | `tests/test_s163_views.py::test_s163_3_a_goal_root_prints_its_by_line_in_each_view` |
| `tests/test_s163_views.py::test_s163_3_the_members_view_of_an_issue_closed_by_one_pull_prints_its_closed_by_line` | `tests/test_s163_views.py::test_s163_3_the_members_view_of_an_issue_closed_by_one_pull_prints_its_closed_by_line` |
| `tests/test_s163_views.py::test_s163_3_a_cycle_through_the_root_prints_both_trees_in_waits_and_waited_by` | `tests/test_s163_views.py::test_s163_3_a_cycle_through_the_root_prints_both_trees_in_waits_and_waited_by` |
| `tests/test_s163_views.py::test_3177_the_members_view_of_a_root_with_no_member_says_members_none` | `tests/test_s163_views.py::test_3177_the_members_view_of_a_root_with_no_member_says_members_none` |
| `tests/test_item_graph.py::test_s162_1_the_edge_types_in_order_six_blocking` | `tests/test_item_graph.py::test_s162_1_the_edge_types_in_order_six_blocking` |
| `tests/test_item_graph.py::test_s162_1_an_edge_refuses_a_self_edge_and_a_cycle_that_is_no_bool` | `tests/test_item_graph.py::test_s162_1_an_edge_refuses_a_self_edge_and_a_cycle_that_is_no_bool` |
| `tests/test_item_graph.py::test_s162_2_the_graph_refuses_what_doesnt_fit` | `tests/test_item_graph.py::test_s162_2_the_graph_refuses_what_doesnt_fit` |
| `tests/test_item_graph.py::test_s162_2_json_of_prints_nodes_keyed_by_each_refs_text` | `tests/test_item_graph.py::test_s162_2_json_of_prints_nodes_keyed_by_each_refs_text` |
| `tests/test_item_graph.py::test_s162_a_node_and_a_take_refuse_what_doesnt_fit` | `tests/test_item_graph.py::test_s162_a_node_and_a_take_refuse_what_doesnt_fit` |
| `tests/test_item_graph.py::test_s162_3_edges_of_gives_one_edge_per_source_row` | `tests/test_item_graph.py::test_s162_3_edges_of_gives_one_edge_per_source_row` |
| `tests/test_item_graph.py::test_s162_3_comment_holds_count_only_from_a_trusted_author` | `tests/test_item_graph.py::test_s162_3_comment_holds_count_only_from_a_trusted_author` |
| `tests/test_item_graph.py::test_s162_4_a_sub_issue_is_part_of_alone_even_when_its_parent_waits_on_it` | `tests/test_item_graph.py::test_s162_4_a_sub_issue_is_part_of_alone_even_when_its_parent_waits_on_it` |
| `tests/test_item_graph.py::test_s162_4_no_module_but_graph_build_builds_an_edge` | `tests/test_item_graph.py::test_s162_4_no_module_but_graph_build_builds_an_edge` |
| `tests/test_item_graph.py::test_s162_4_an_edge_is_found_whichever_module_it_comes_from` | `tests/test_item_graph.py::test_s162_4_an_edge_is_found_whichever_module_it_comes_from` |
| `tests/test_item_graph.py::test_s162_5_a_blocker_is_waited_by_its_waiter_alone_and_its_parent_is_an_ancestor` | `tests/test_item_graph.py::test_s162_5_a_blocker_is_waited_by_its_waiter_alone_and_its_parent_is_an_ancestor` |
| `tests/test_item_graph.py::test_s162_5_a_project_has_its_sub_issues_as_members_and_their_waits_among_them` | `tests/test_item_graph.py::test_s162_5_a_project_has_its_sub_issues_as_members_and_their_waits_among_them` |
| `tests/test_item_graph.py::test_s162_5_a_goal_has_its_plans_projects_and_their_sub_issues_as_members` | `tests/test_item_graph.py::test_s162_5_a_goal_has_its_plans_projects_and_their_sub_issues_as_members` |
| `tests/test_item_graph.py::test_s162_5_a_goal_whose_only_plan_is_closed_passes_it_to_its_open_project` | `tests/test_item_graph.py::test_s162_5_a_goal_whose_only_plan_is_closed_passes_it_to_its_open_project` |
| `tests/test_item_graph.py::test_s162_6_the_node_at_the_cap_is_truncated_and_not_followed` | `tests/test_item_graph.py::test_s162_6_the_node_at_the_cap_is_truncated_and_not_followed` |
| `tests/test_item_graph.py::test_s162_6_a_take_naming_an_unreached_item_brings_it_truncated_and_nothing_beyond` | `tests/test_item_graph.py::test_s162_6_a_take_naming_an_unreached_item_brings_it_truncated_and_nothing_beyond` |
| `tests/test_item_graph.py::test_s162_6_a_waits_walk_stops_at_a_closed_blocker` | `tests/test_item_graph.py::test_s162_6_a_waits_walk_stops_at_a_closed_blocker` |
| `tests/test_item_graph.py::test_s162_7_two_issues_waiting_on_each_other_carry_one_cycle_edge` | `tests/test_item_graph.py::test_s162_7_two_issues_waiting_on_each_other_carry_one_cycle_edge` |
| `tests/test_item_graph.py::test_s162_7_a_cycle_beside_the_root_carries_one_cycle_edge` | `tests/test_item_graph.py::test_s162_7_a_cycle_beside_the_root_carries_one_cycle_edge` |
| `tests/test_item_graph.py::test_s162_7_two_builds_print_the_same_bytes` | `tests/test_item_graph.py::test_s162_7_two_builds_print_the_same_bytes` |
| `tests/test_item_graph.py::test_s162_8_an_unread_item_is_a_node_with_why_and_its_edges_are_kept` | `tests/test_item_graph.py::test_s162_8_an_unread_item_is_a_node_with_why_and_its_edges_are_kept` |
| `tests/test_item_graph.py::test_s162_8_graph_build_imports_nothing_that_reads_github_the_cache_or_the_clock` | `tests/test_item_graph.py::test_s162_8_graph_build_imports_nothing_that_reads_github_the_cache_or_the_clock` |
| `tests/test_item_graph.py::test_s162_24_labels_are_sorted_on_every_node_and_none_on_a_goal_or_an_unread_one` | `tests/test_item_graph.py::test_s162_24_labels_are_sorted_on_every_node_and_none_on_a_goal_or_an_unread_one` |
| `tests/test_item_graph.py::test_s162_24_a_goals_plan_carries_both_sub_issues_and_project_on_one_alone` | `tests/test_item_graph.py::test_s162_24_a_goals_plan_carries_both_sub_issues_and_project_on_one_alone` |
| `tests/test_item_graph.py::test_s162_the_depth_cap_is_the_drills_bound_and_plan_goal_one_rule` | `tests/test_item_graph.py::test_s162_the_depth_cap_is_the_drills_bound_and_plan_goal_one_rule` |
| `tests/test_item_graph.py::test_s162_placed_state_and_holder_fill_the_nodes` | `tests/test_item_graph.py::test_s162_placed_state_and_holder_fill_the_nodes` |
| `tests/test_s162_take.py::test_s162_9_no_module_but_start_builds_a_take_or_a_because` | `tests/test_s162_take.py::test_s162_9_no_module_but_start_builds_a_take_or_a_because` |
| `tests/test_s162_take.py::test_s162_9_each_clause_sets_on_from_the_hold_it_read` | `tests/test_s162_take.py::test_s162_9_each_clause_sets_on_from_the_hold_it_read` |
| `tests/test_s162_take.py::test_s162_9_a_stack_hold_is_on_its_base_pull_request` | `tests/test_s162_take.py::test_s162_9_a_stack_hold_is_on_its_base_pull_request` |
| `tests/test_s162_take.py::test_s162_10_a_closed_issue_is_not_taken` | `tests/test_s162_take.py::test_s162_10_a_closed_issue_is_not_taken` |
| `tests/test_s162_take.py::test_s162_10_an_unread_relation_makes_the_take_unknown` | `tests/test_s162_take.py::test_s162_10_an_unread_relation_makes_the_take_unknown` |
| `tests/test_s162_take.py::test_s162_10_an_open_issue_with_no_start_record_reads_its_state` | `tests/test_s162_take.py::test_s162_10_an_open_issue_with_no_start_record_reads_its_state` |
| `tests/test_s162_take.py::test_s162_10_a_handed_candidate_waits_on_its_session` | `tests/test_s162_take.py::test_s162_10_a_handed_candidate_waits_on_its_session` |
| `tests/test_s162_take.py::test_s162_10_a_held_candidate_names_each_clause_that_holds_it` | `tests/test_s162_take.py::test_s162_10_a_held_candidate_names_each_clause_that_holds_it` |
| `tests/test_s162_take.py::test_s162_10_the_3114_fixture_waits_on_3113_by_its_relation` | `tests/test_s162_take.py::test_s162_10_the_3114_fixture_waits_on_3113_by_its_relation` |
| `tests/test_s162_take.py::test_s162_10_another_repos_item_is_held_elsewhere` | `tests/test_s162_take.py::test_s162_10_another_repos_item_is_held_elsewhere` |
| `tests/test_s162_take.py::test_s162_10_a_candidate_held_by_nothing_is_taken` | `tests/test_s162_take.py::test_s162_10_a_candidate_held_by_nothing_is_taken` |
| `tests/test_s162_take.py::test_s162_11_a_merged_pull_request_is_not_taken` | `tests/test_s162_take.py::test_s162_11_a_merged_pull_request_is_not_taken` |
| `tests/test_s162_take.py::test_s162_11_a_question_waits_on_the_maintainer` | `tests/test_s162_take.py::test_s162_11_a_question_waits_on_the_maintainer` |
| `tests/test_s162_take.py::test_s162_11_a_shipmill_wait_holds_it_whatever_its_verdict` | `tests/test_s162_take.py::test_s162_11_a_shipmill_wait_holds_it_whatever_its_verdict` |
| `tests/test_s162_take.py::test_s162_11_no_stored_verdict_at_its_head_is_unknown_and_the_gate_reviews_it` | `tests/test_s162_take.py::test_s162_11_no_stored_verdict_at_its_head_is_unknown_and_the_gate_reviews_it` |
| `tests/test_s162_take.py::test_s162_11_an_unreadable_verdict_is_unknown_with_why` | `tests/test_s162_take.py::test_s162_11_an_unreadable_verdict_is_unknown_with_why` |
| `tests/test_s162_take.py::test_s162_11_ready_queued_and_pending` | `tests/test_s162_take.py::test_s162_11_ready_queued_and_pending` |
| `tests/test_s162_take.py::test_s162_11_another_word_is_the_maintainers_or_the_gates` | `tests/test_s162_take.py::test_s162_11_another_word_is_the_maintainers_or_the_gates` |
| `tests/test_s162_take.py::test_s162_11_the_take_runs_no_pr_gate` | `tests/test_s162_take.py::test_s162_11_the_take_runs_no_pr_gate` |
| `tests/test_s162_take.py::test_s162_12_an_issue_in_progress_clears_by_its_open_pull_request_merging` | `tests/test_s162_take.py::test_s162_12_an_issue_in_progress_clears_by_its_open_pull_request_merging` |
| `tests/test_s162_take.py::test_s162_12_a_merged_part_pull_request_never_clears_a_non_candidate` | `tests/test_s162_take.py::test_s162_12_a_merged_part_pull_request_never_clears_a_non_candidate` |
| `tests/test_s162_take.py::test_s162_14_when_is_the_earliest_of_each_source_and_null_with_none` | `tests/test_s162_take.py::test_s162_14_when_is_the_earliest_of_each_source_and_null_with_none` |
| `tests/test_s162_take.py::test_s162_13_needs_and_clears_read_off_the_take_on_items_shows_graphs` | `tests/test_s162_take.py::test_s162_13_needs_and_clears_read_off_the_take_on_items_shows_graphs` |
| `tests/test_s162_take.py::test_s162_13_an_issue_in_progress_clears_over_its_closes_edge` | `tests/test_s162_take.py::test_s162_13_an_issue_in_progress_clears_over_its_closes_edge` |
| `tests/test_s162_take.py::test_s162_13_the_unit_takes_name_a_clause_with_a_type_or_a_membership` | `tests/test_s162_take.py::test_s162_13_the_unit_takes_name_a_clause_with_a_type_or_a_membership` |
| `tests/test_3192_derive_once.py::test_3192_items_show_n_derives_each_item_once` | `tests/test_3192_derive_once.py::test_3192_items_show_n_derives_each_item_once` |
| `tests/test_3178_items_show_closure.py::test_items_show_imports_no_gate_walk_claims_app_or_github` | `tests/test_3178_items_show_closure.py::test_items_show_imports_no_gate_walk_claims_app_or_github` |
| `tests/test_3178_items_show_closure.py::test_the_moved_names_keep_their_old_homes` | `tests/test_3178_items_show_closure.py::test_the_moved_names_keep_their_old_homes` |
| `tests/test_3178_items_show_imports.py::test_verdict_inputs_name_this_shipmill_without_the_watch` | `tests/test_3178_items_show_imports.py::test_verdict_inputs_name_this_shipmill_without_the_watch` |
| `tests/test_3178_items_show_imports.py::test_the_watch_reexports_the_moved_names` | `tests/test_3178_items_show_imports.py::test_the_watch_reexports_the_moved_names` |
| `tests/test_3178_items_show_imports.py::test_package_command_still_boots_from_the_source_root` | `tests/test_3178_items_show_imports.py::test_package_command_still_boots_from_the_source_root` |
| `tests/test_3115_one_policy_reader.py::test_items_show_reads_the_config_without_the_watch` | `tests/test_3115_one_policy_reader.py::test_items_show_reads_the_config_without_the_watch` |
| `tests/test_3115_one_policy_reader.py::test_the_watch_reexports_the_moved_reader` | `tests/test_3115_one_policy_reader.py::test_the_watch_reexports_the_moved_reader` |

## Lost fixes

Commits that only moved code or named types have no row: #2972 and #3040 (the marks' tables), #3118's schema, #3144 and #3149 (the graph itself, S-162's tests above), #3297 and #3329 (spec 166's lifts), #3078 (the commands `items show` replaced, held by `tests/test_s161_dropped.py`)

| Fix | Held by |
|---|---|
| #2913, the item derived with this version's triage rules, set from the config | `tests/test_s158_items_show.py::test_s158_14_items_show_derives_with_this_versions_triage_rules` |
| #2947, an issue held by its comments chains through the pull request or issue they name | `tests/test_s158_items_show_parity.py::test_s158_14_an_issue_held_on_an_open_pull_request_chains_through_its_row`, `tests/test_s158_items_show_parity.py::test_the_drill_reaches_the_items_a_comments_hold_names` |
| #2947, an umbrella whose holds closed no longer reads them `unknown` | `tests/test_s158_items_show_parity.py::test_s158_14_an_umbrella_whose_holds_closed_waits_on_its_check` |
| #2960, a marker of a kind or key this release doesn't know is named, not a malformed line | `tests/test_s160_cache_marks.py::test_s160_2_items_show_names_a_marker_a_newer_shipmill_wrote`, `tests/test_s160_cache_marks.py::test_s160_2_an_unknown_kind_is_no_malformed_line_and_a_persons_comment_holds_none` |
| #3017 (D-62), a person's text with the pasted agent line counts for nothing where the App is set | `tests/test_s160_prose_readers.py::test_s160_2_items_show_names_an_unknown_kind_on_the_app_s_text_alone` |
| #3053, a goal's rows are kept while its direction files' SHAs match | `tests/test_s161_goal_show.py::test_s161_28_unchanged_shas_make_one_tree_read_and_read_no_direction_file` |
| #3053, a sub-issue is listed while it is open, and one that can't be read is named | `tests/test_s161_items_show.py::test_s162_19_children_are_the_open_members_over_part_of`, `tests/test_item_graph.py::test_s162_8_an_unread_item_is_a_node_with_why_and_its_edges_are_kept` |
| #3056, the open set the start predicate counts is read through the cache, and one unread item fails the answer | `tests/test_s161_items_show.py::test_s162_16_the_open_set_is_read_through_the_cache_always`, `tests/test_s161_items_show.py::test_s161_4_an_unread_open_item_fails_the_start_answer` |
| #3058, the agents' work alone counts against `wip` | `tests/test_s161_items_show.py::test_s162_10_a_persons_issue_in_progress_is_not_agents_work`, `tests/test_s161_items_show.py::test_s162_10_an_agents_issue_in_progress_still_counts` |
| #3058, a pull request that closes the issue is not what keeps it open; the item a hold names is | `tests/test_s161_items_show.py::test_s162_19_an_issues_closing_pull_request_keeps_nothing_open`, `tests/test_s161_items_show.py::test_s162_10_a_held_clauses_item_is_a_blocking_edge_from_the_root` |
| #3062, an issue whose parent has a parent outside the drill is answered | `tests/test_s161_items_show.py::test_3062_a_check_issue_answers_though_its_parent_has_a_parent_outside_the_drill` |
| #3062, a parent's parent that can't be read is named, and a real disagreement names both | `tests/test_s161_items_show.py::test_3062_a_parents_parent_that_cant_be_read_is_named_with_why`, `tests/test_s161_items_show.py::test_3062_a_real_disagreement_names_both_parents` |
| #3065, a hold the gate refuses is refused with its reason, not a traceback | `tests/test_s161_items_show.py::test_3065_items_show_refuses_a_hold_the_start_predicate_refuses`, `tests/test_s161_items_show.py::test_3065_a_held_item_that_cant_be_read_is_a_node_named_unread` |
| #3074, a plan pair counts only from an author who may write it | `tests/test_s161_goal_show.py::test_s161_30_without_an_app_a_plan_pair_counts_only_from_an_author_trusted_to_write_it`, `tests/test_s161_goal_show.py::test_s161_30_where_the_app_is_set_its_own_plan_counts_and_another_authors_doesnt` |
| #3074, the goal review is read only once the goal's date passed or its release is tagged | `tests/test_s161_goal_show.py::test_the_goal_review_is_asked_only_of_a_passed_date_or_a_tagged_release` |
| #3074, a direction gone entirely clears its kept rows, and the kept one is read in one snapshot | `tests/test_s161_goal_show.py::test_s161_28_a_direction_gone_entirely_clears_its_kept_rows`, `tests/test_s161_goal_show.py::test_s161_28_the_kept_direction_is_read_in_one_snapshot` |
| #3009, the stored verdict is shown while its key matches, else `not judged at` | `tests/test_s161_items_show.py::test_s162_19_a_pull_request_carries_no_verdict_until_the_gate_judges_its_head`, `tests/test_s159_verdict_store.py::test_s159_10_a_key_differing_in_any_part_prints_not_judged` |
| #3076, what failed in the verdict store or the base head's read is said | `tests/test_3076_spec_159_leftovers.py::test_3076_f5_a_corrupt_row_names_what_failed_in_verdict_error`, `tests/test_3076_spec_159_leftovers.py::test_3076_f5_a_base_read_that_failed_says_so` |
| #3114, the rules load no process, no parser and no triage script | `tests/test_item_rules_boundary.py::test_3114_the_item_rules_load_no_subprocess_argparse_or_triage_script` |
| #3116, the kept rows and listing answer by default, and only a missing one is read | `tests/test_s161_as_is.py::test_s161_32_a_warm_default_call_makes_no_read_of_github`, `tests/test_s161_as_is.py::test_s161_33_a_missing_row_reads_that_row_alone`, `tests/test_s161_as_is.py::test_s161_34_a_missing_listing_is_read_once` |
| #3174, a goal's `--fresh` read an unchanged open row again | struck: S-161-40 (#3197) reads every open row live under `--fresh`, which `tests/test_s161_goal_show.py::test_3174_a_goals_fresh_on_a_warm_cache_reads_each_open_row_again` holds |
| #3177, no cache age in the answer, a closed node reads `closed`, an empty members view says `none` | `tests/test_s161_as_is.py::test_s161_36_json_and_text_name_no_cache_age`, `tests/test_s162_output.py::test_3177_a_closed_node_reads_closed_and_a_pulls_null_state_is_left_out`, `tests/test_s163_views.py::test_3177_the_members_view_of_a_root_with_no_member_says_members_none` |
| #3178, no gate, walk, claims, App or GitHub client is imported | `tests/test_3178_items_show_closure.py::test_items_show_imports_no_gate_walk_claims_app_or_github`, `tests/test_s169_items_show.py::test_the_app_login_and_the_gate_record_load_no_gate` |
| #3192, each item is derived once | `tests/test_3192_derive_once.py::test_3192_items_show_n_derives_each_item_once` |
| #3196, `claim --build` and `progress --holds` read the holds live | `tests/test_s161_live_at_write.py::test_s161_37_a_hold_filed_by_hand_since_the_listing_was_kept_writes_no_claim`, `tests/test_s161_live_at_write.py::test_s161_39_the_list_is_read_live_not_from_the_cache` |
| #3197, `--fresh` serves no kept row and no kept answer | `tests/test_s161_fresh_live.py::test_s161_40_fresh_reads_the_open_set_and_every_repo_the_drill_reaches_live`, `tests/test_s161_fresh_live.py::test_s161_40_fresh_serves_no_kept_answer_of_the_rules_repo_reads` |
| #3299, an author with write access is trusted whichever token asks | `tests/test_3299_trust_by_write_access.py::test_3299_one_author_read_member_by_one_token_and_none_by_another_is_trusted_alike` |
