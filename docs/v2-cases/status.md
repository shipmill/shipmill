# `status`

Moved in spec 169's slice 20 (S-169-31) to `commands/status.py`, its view `views/status.py`; `status.py`
holds only import lines, for `factory`, the walk and `deprecations`, and `triage_line.py` went to
`domain/gate/triage_line.py`, its line reader to `domain.gate.item_status.parse_issues`. The watch, its host sections
and triage are read in status's process, the settings once at origin/HEAD through `policy.load`. The
table lists each test of `origin/main` that read status: imported `shipmill.status` or
`shipmill.triage_line`, built its facts through `tests/test_status_picture.py`, or ran it

## Output

The summary's lines are the same, each with the words it had. What changes around them:

| Case | Before | Now | Test |
|---|---|---|---|
| `status --json`, or a stdout that is no terminal | the summary's text, or with `--json` the watch's JSON lines and an AUTONOMY line | one object: `ok`, `command`, `repo`, `verdict`, `action`, `reasons`, `working`, `lines`, `rows`, `autonomy`, `checks`, `notes` | `tests/test_s169_status.py::test_s169_31_json_is_one_object_with_the_verdict_its_reasons_and_the_stages` |
| `--text`, or a terminal | the summary | the summary, after the watch's notes | `tests/test_s169_status.py::test_s169_31_text_is_the_heading_and_the_summary` |
| `--rows` off a terminal | the watch's table | one object: `ok`, `command`, `repo`, `action`, `rows`, `notes` | `tests/test_s169_status.py::test_s169_31_rows_gives_the_watchs_rows_alone_reading_no_gate` |
| The exit code | the watch's, and each host section's | 1 exactly when a row needs action, whatever the verdict | `tests/test_s169_status.py::test_s169_31_status_exits_1_exactly_when_a_row_needs_action` |
| The settings | the working tree's `.github/shipmill.toml`, read leniently | the config at origin/HEAD, read once through `policy.load` (#3237) | `tests/test_s169_status.py::test_3237_a_checkout_behind_origin_reports_the_autonomy_and_fixes_of_origins_config` |
| A key `policy.load` doesn't know, a removed one included | a FAIL line beside the verdict | refused with exit 2, naming the key, before any read | `tests/test_refused_rows.py::test_s052_9_status_refuses_a_removed_key_of_its_config_with_exit_2` |
| A checkout whose origin/HEAD names no commit | read the working tree | refused with exit 2, naming `git remote set-head origin --auto` | `tests/test_s169_status.py::test_s169_31_a_checkout_without_origin_head_is_refused_naming_the_fix` |
| A level from a word of `[agents] prompt` | read, with the upgrade as its fix | `[autonomy]` alone sets a level (R-9) | `tests/test_status_autonomy.py::test_s040_10_status_reads_the_autonomy_committed_at_origin_head` |
| A watch that fails | exit 2, its stderr on stderr | a refusal object, exit 2 | `tests/test_status.py::test_s008_6_a_watch_that_fails_is_a_refusal_with_exit_2` |
| A crash | exit 2 | `ok` false, `INTERNAL`, exit 1, its traceback on stderr | `tests/test_status.py::test_s169_30_a_moved_watchs_crash_is_a_failure_not_a_report` |
| `--item`, `--summary`, `--full` | a line on stderr, exit 2 | a refusal object, exit 2 | `tests/test_s161_dropped.py::test_s161_17_a_dropped_command_exits_2_naming_what_to_run_instead` |
| The watch's notes, an App login that can't be read | on stderr | in `notes`, the text's first lines | `tests/test_status.py::test_s008_10_the_watchs_notes_print_with_the_report_and_a_crash_its_traceback` |

## Cases

| Old test | Held by |
|---|---|
| `tests/test_1995_open_by_number.py::test_1995_the_open_issues_read_by_number_are_the_paged_reads_in_its_order` | `tests/test_1995_open_by_number.py::test_1995_the_open_issues_read_by_number_are_the_paged_reads_in_its_order` |
| `tests/test_1995_open_by_number.py::test_1995_up_to_a_hundred_and_ninety_nine_open_issues_are_listed_in_one_round` | `tests/test_1995_open_by_number.py::test_1995_up_to_a_hundred_and_ninety_nine_open_issues_are_listed_in_one_round` |
| `tests/test_1995_open_by_number.py::test_1995_a_first_page_with_every_open_issue_reads_none_by_number` | `tests/test_1995_open_by_number.py::test_1995_a_first_page_with_every_open_issue_reads_none_by_number` |
| `tests/test_1995_open_by_number.py::test_1995_a_list_that_fails_falls_back_to_the_paged_read_and_prints_nothing` | `tests/test_1995_open_by_number.py::test_1995_a_list_that_fails_falls_back_to_the_paged_read_and_prints_nothing` |
| `tests/test_1995_open_by_number.py::test_1995_a_numbered_read_resource_limits_reject_falls_back_to_the_paged_read` | `tests/test_1995_open_by_number.py::test_1995_a_numbered_read_resource_limits_reject_falls_back_to_the_paged_read` |
| `tests/test_1995_open_by_number.py::test_1995_a_numbered_read_that_fails_keeps_its_own_error` | `tests/test_1995_open_by_number.py::test_1995_a_numbered_read_that_fails_keeps_its_own_error` |
| `tests/test_1995_open_by_number.py::test_1995_the_summary_and_queue_read_triage_by_number_and_the_gate_does_not` | `tests/test_1995_open_by_number.py::test_1995_the_gates_walk_and_the_full_report_read_triage_page_by_page` |
| `tests/test_1995_open_by_number.py::test_1995_the_script_prints_the_same_lines_by_number` | `tests/test_1995_open_by_number.py::test_1995_the_script_prints_the_same_lines_by_number` |
| `tests/test_1995_open_by_number.py::test_1995_the_list_narrows_by_label_as_the_open_issues_pages_do` | `tests/test_1995_open_by_number.py::test_1995_the_list_narrows_by_label_as_the_open_issues_pages_do` |
| `tests/test_1995_open_by_number.py::test_1995_lists_that_do_not_overlap_are_not_taken_for_the_whole` | `tests/test_1995_open_by_number.py::test_1995_lists_that_do_not_overlap_are_not_taken_for_the_whole` |
| `tests/test_1995_open_by_number.py::test_1995_lists_that_only_abut_page_by_cursor_with_the_same_output` | `tests/test_1995_open_by_number.py::test_1995_lists_that_only_abut_page_by_cursor_with_the_same_output` |
| `tests/test_1995_open_by_number.py::test_1995_a_change_in_the_first_page_reads_no_number_twice` | `tests/test_1995_open_by_number.py::test_1995_a_change_in_the_first_page_reads_no_number_twice` |
| `tests/test_3178_items_show_closure.py::test_items_show_imports_no_gate_walk_claims_app_or_github` | `tests/test_3178_items_show_closure.py::test_items_show_imports_no_gate_walk_claims_app_or_github` |
| `tests/test_3178_items_show_closure.py::test_the_moved_names_keep_their_old_homes` | `tests/test_3178_items_show_closure.py::test_the_moved_names_keep_their_old_homes` |
| `tests/test_agent_as_person.py::test_s012_7_one_search_counts_marked_items_by_a_user_in_the_last_7_days` | `tests/test_agent_as_person.py::test_s012_7_one_search_counts_marked_items_by_a_user_in_the_last_7_days` |
| `tests/test_agent_as_person.py::test_s050_13_a_users_body_carrying_the_agent_marker_on_any_line_is_flagged` | `tests/test_agent_as_person.py::test_s050_13_a_users_body_carrying_the_agent_marker_on_any_line_is_flagged` |
| `tests/test_agent_as_person.py::test_s051_14_a_marked_record_made_through_the_repos_app_is_skipped_and_one_without_it_flagged` | `tests/test_agent_as_person.py::test_s051_14_a_marked_record_made_through_the_repos_app_is_skipped_and_one_without_it_flagged` |
| `tests/test_agent_as_person.py::test_s012_7_another_persons_claude_code_record_isnt_flagged_and_the_hosts_own_is` | `tests/test_agent_as_person.py::test_s012_7_another_persons_claude_code_record_isnt_flagged_and_the_hosts_own_is` |
| `tests/test_agent_as_person.py::test_s012_7_a_failed_login_read_keeps_every_claude_code_record_flagged` | `tests/test_agent_as_person.py::test_s012_7_a_failed_login_read_keeps_every_claude_code_record_flagged` |
| `tests/test_agent_as_person.py::test_s012_7_the_login_is_read_only_when_a_record_has_the_claude_code_line_alone` | `tests/test_agent_as_person.py::test_s012_7_the_login_is_read_only_when_a_record_has_the_claude_code_line_alone` |
| `tests/test_agent_as_person.py::test_s012_7_a_user_author_without_a_login_fails_rather_than_counting_none` | `tests/test_agent_as_person.py::test_s012_7_a_user_author_without_a_login_fails_rather_than_counting_none` |
| `tests/test_agent_as_person.py::test_s012_7_an_enterprise_managed_users_underscore_login_is_read_and_compared` | `tests/test_agent_as_person.py::test_s012_7_an_enterprise_managed_users_underscore_login_is_read_and_compared` |
| `tests/test_agent_as_person.py::test_s012_7_the_summary_names_each_shown_records_author` | `tests/test_agent_as_person.py::test_s012_7_the_summary_names_each_shown_records_author` |
| `tests/test_agent_as_person.py::test_s012_7_an_unreadable_answer_fails_rather_than_counting_none` | `tests/test_agent_as_person.py::test_s012_7_an_unreadable_answer_fails_rather_than_counting_none` |
| `tests/test_agent_as_person.py::test_s012_7_an_unreadable_answer_names_the_url_but_never_a_body` | `tests/test_agent_as_person.py::test_s012_7_an_unreadable_answer_names_the_url_but_never_a_body` |
| `tests/test_agent_as_person.py::test_s012_7_status_prints_a_warn_row_with_the_count_three_urls_and_the_fix` | `tests/test_agent_as_person.py::test_s012_7_status_prints_a_warn_row_with_the_count_three_urls_and_the_fix` |
| `tests/test_agent_as_person.py::test_s012_7_status_prints_no_row_when_nothing_is_flagged` | `tests/test_agent_as_person.py::test_s012_7_status_prints_no_row_when_nothing_is_flagged` |
| `tests/test_agent_as_person.py::test_s012_7_a_failed_search_fails_status` | `tests/test_agent_as_person.py::test_s012_7_a_failed_search_fails_status` |
| `tests/test_agent_as_person.py::test_s012_8_without_app_id_status_makes_no_request_and_prints_no_row` | `tests/test_agent_as_person.py::test_s012_8_without_app_id_status_makes_no_request_and_prints_no_row` |
| `tests/test_agent_as_person.py::test_s012_7_doctor_warns_with_the_count_three_urls_and_the_fix` | `tests/test_agent_as_person.py::test_s012_7_doctor_warns_with_the_count_three_urls_and_the_fix` |
| `tests/test_agent_as_person.py::test_s012_7_doctor_doesnt_warn_on_a_collaborators_own_claude_code_pull_request` | `tests/test_agent_as_person.py::test_s012_7_doctor_doesnt_warn_on_a_collaborators_own_claude_code_pull_request` |
| `tests/test_agent_as_person.py::test_s012_7_doctor_passes_when_nothing_is_flagged_and_warns_on_a_failed_read` | `tests/test_agent_as_person.py::test_s012_7_doctor_passes_when_nothing_is_flagged_and_warns_on_a_failed_read` |
| `tests/test_agent_as_person.py::test_s012_8_without_app_id_doctor_makes_no_request_and_shows_no_check` | `tests/test_agent_as_person.py::test_s012_8_without_app_id_doctor_makes_no_request_and_shows_no_check` |
| `tests/test_agent_as_person.py::test_s012_7_a_triage_first_line_alone_is_no_marker` | `tests/test_agent_as_person.py::test_s012_7_a_triage_first_line_alone_is_no_marker` |
| `tests/test_agent_as_person.py::test_3041_a_persons_body_a_verdict_pair_opens_is_flagged_signed_or_not` | `tests/test_agent_as_person.py::test_3041_a_persons_body_a_verdict_pair_opens_is_flagged_signed_or_not` |
| `tests/test_chain_stalled.py::test_s086_8_a_head_idle_a_week_gives_one_chain_stalled_row_from_the_one_walk` | `tests/test_chain_stalled.py::test_s086_8_a_head_idle_a_week_gives_one_chain_stalled_row_from_the_one_walk` |
| `tests/test_chain_stalled.py::test_s086_8_no_row_under_a_tier_or_the_sweep` | `tests/test_chain_stalled.py::test_s086_8_no_row_under_a_tier_or_the_sweep` |
| `tests/test_chain_stalled.py::test_s086_8_only_a_head_idle_7_days_or_more_gives_a_row` | `tests/test_chain_stalled.py::test_s086_8_only_a_head_idle_7_days_or_more_gives_a_row` |
| `tests/test_chain_stalled.py::test_s086_8_a_malformed_field_is_chain_unreadable` | struck: the watch takes `script chains show`'s typed rows, so no printed field is parsed (S-171-21) |
| `tests/test_chain_stalled.py::test_s086_8_status_lists_it_on_stalled_chains_with_the_same_verdict` | `tests/test_chain_stalled.py::test_s086_8_status_lists_it_on_stalled_chains_with_the_same_verdict` |
| `tests/test_chains_show.py::test_s017_18_show_lists_every_item_it_waits_on_and_that_waits_on_it_each_once` | `tests/test_chains_show.py::test_s017_18_show_lists_every_item_it_waits_on_and_that_waits_on_it_each_once` |
| `tests/test_chains_show.py::test_s017_18_a_person_item_without_assignees_and_a_pull_request_it_names` | `tests/test_chains_show.py::test_s017_18_a_person_item_without_assignees_and_a_pull_request_it_names` |
| `tests/test_chains_show.py::test_s036_14_show_lists_a_role_item_as_a_person_s_item` | `tests/test_chains_show.py::test_s036_14_show_lists_a_role_item_as_a_person_s_item` |
| `tests/test_chains_show.py::test_s017_19_a_ready_item_in_a_repo_without_a_gate_is_no_gate_and_exits_1` | `tests/test_chains_show.py::test_s017_19_a_ready_item_in_a_repo_without_a_gate_is_no_gate_and_exits_1` |
| `tests/test_chains_show.py::test_s017_19_a_ready_item_in_a_repo_with_a_gate_exits_0` | `tests/test_chains_show.py::test_s017_19_a_ready_item_in_a_repo_with_a_gate_exits_0` |
| `tests/test_chains_show.py::test_a_config_the_reader_refuses_fails_rather_than_reads_as_no_gate` | `tests/test_chains_show.py::test_a_config_the_reader_refuses_fails_rather_than_reads_as_no_gate` |
| `tests/test_chains_show.py::test_the_config_is_read_through_the_contents_api_and_only_a_404_means_none` | `tests/test_chains_show.py::test_the_config_is_read_through_the_contents_api_and_only_a_404_means_none` |
| `tests/test_chains_show.py::test_an_item_it_cannot_read_is_one_row_and_the_chain_goes_on` | `tests/test_chains_show.py::test_an_item_it_cannot_read_is_one_row_and_the_chain_goes_on` |
| `tests/test_chains_show.py::test_show_exits_2_naming_the_reference` | `tests/test_chains_show.py::test_show_exits_2_naming_the_reference` |
| `tests/test_chains_show.py::test_any_other_graphql_error_fails_the_run` | `tests/test_chains_show.py::test_any_other_graphql_error_fails_the_run` |
| `tests/test_chains_show.py::test_several_starts_share_their_reads_a_query_holding_twenty` | `tests/test_chains_show.py::test_several_starts_share_their_reads_a_query_holding_twenty` |
| `tests/test_chains_show.py::test_a_forge_without_relations_walks_on_text_holds_with_one_note` | `tests/test_chains_show.py::test_a_forge_without_relations_walks_on_text_holds_with_one_note` |
| `tests/test_chains_show.py::test_ship_watch_reports_chain_no_gate_from_what_chains_show_prints` | `tests/test_chains_show.py::test_ship_watch_reports_chain_no_gate_from_what_chains_show_prints` |
| `tests/test_chains_show.py::test_s017_20_the_watch_never_reads_or_follows_an_outsiders_issue` | `tests/test_chains_show.py::test_s017_20_the_watch_never_reads_or_follows_an_outsiders_issue` |
| `tests/test_chains_show.py::test_trusted_only_follows_another_repos_issue_by_a_collaborator_of_the_origin` | `tests/test_chains_show.py::test_trusted_only_follows_another_repos_issue_by_a_collaborator_of_the_origin` |
| `tests/test_chains_show.py::test_trusted_only_with_starts_in_several_repos_trusts_whom_any_of_them_trusts` | `tests/test_chains_show.py::test_trusted_only_with_starts_in_several_repos_trusts_whom_any_of_them_trusts` |
| `tests/test_chains_show.py::test_without_trusted_only_no_standing_is_looked_up` | `tests/test_chains_show.py::test_without_trusted_only_no_standing_is_looked_up` |
| `tests/test_chains_show.py::test_a_malformed_author_login_fails_the_walk` | `tests/test_chains_show.py::test_a_malformed_author_login_fails_the_walk` |
| `tests/test_chains_show.py::test_an_enterprise_managed_users_login_is_checked_not_refused` | `tests/test_chains_show.py::test_an_enterprise_managed_users_login_is_checked_not_refused` |
| `tests/test_chains_show.py::test_the_collaborator_check_is_one_rest_call_and_only_a_404_means_no` | `tests/test_chains_show.py::test_the_collaborator_check_is_one_rest_call_and_only_a_404_means_no` |
| `tests/test_chains_show.py::test_show_with_trusted_only_reads_an_outsiders_issue_for_its_state_alone` | `tests/test_chains_show.py::test_show_with_trusted_only_reads_an_outsiders_issue_for_its_state_alone` |
| `tests/test_chains_show.py::test_a_failed_chain_walk_is_one_chain_unreadable_row_and_the_watch_goes_on` | `tests/test_chains_show.py::test_a_failed_chain_walk_is_one_chain_unreadable_row_and_the_watch_goes_on` |
| `tests/test_chains_show.py::test_s017_20_no_open_issue_runs_no_walk_and_a_malformed_reference_is_refused` | `tests/test_chains_show.py::test_s017_20_no_open_issue_runs_no_walk` |
| `tests/test_chains_show.py::test_a_malformed_agents_header_is_refused` | struck: the reader for Python 3.10 is gone (spec 175); `policy.load` parses the file, and refuses what is no TOML |
| `tests/test_class_of_service.py::test_s070_1_an_expedite_label_a_person_added_reads_as_expedite` | `tests/test_class_of_service.py::test_s070_1_an_expedite_label_a_person_added_reads_as_expedite` |
| `tests/test_class_of_service.py::test_s070_1_a_fixed_date_label_a_person_added_reads_as_fixed_date` | `tests/test_class_of_service.py::test_s070_1_a_fixed_date_label_a_person_added_reads_as_fixed_date` |
| `tests/test_class_of_service.py::test_s070_1_only_accepted_opportunities_with_a_class_label_are_read` | `tests/test_class_of_service.py::test_s070_1_only_accepted_opportunities_with_a_class_label_are_read` |
| `tests/test_class_of_service.py::test_s070_1_an_answer_without_the_fields_asked_for_is_refused` | `tests/test_class_of_service.py::test_s070_1_an_answer_without_the_fields_asked_for_is_refused` |
| `tests/test_class_of_service.py::test_s070_2_both_labels_read_as_standard_and_report_class_conflict` | `tests/test_class_of_service.py::test_s070_2_both_labels_read_as_standard_and_report_class_conflict` |
| `tests/test_class_of_service.py::test_s070_2_a_label_the_app_added_is_no_conflict` | `tests/test_class_of_service.py::test_s070_2_a_label_the_app_added_is_no_conflict` |
| `tests/test_class_of_service.py::test_s070_11_a_fixed_date_due_in_2_days_or_past_with_work_open_is_at_risk` | `tests/test_class_of_service.py::test_s070_11_a_fixed_date_due_in_2_days_or_past_with_work_open_is_at_risk` |
| `tests/test_class_of_service.py::test_s070_11_a_fixed_date_further_away_or_with_every_sub_issue_closed_is_not` | `tests/test_class_of_service.py::test_s070_11_a_fixed_date_further_away_or_with_every_sub_issue_closed_is_not` |
| `tests/test_class_of_service.py::test_s070_11_the_due_date_and_open_sub_issues_are_read_from_github` | `tests/test_class_of_service.py::test_s070_11_the_due_date_and_open_sub_issues_are_read_from_github` |
| `tests/test_class_of_service.py::test_s070_12_a_fixed_date_in_no_milestone_or_one_without_a_due_date_has_no_date` | `tests/test_class_of_service.py::test_s070_12_a_fixed_date_in_no_milestone_or_one_without_a_due_date_has_no_date` |
| `tests/test_class_of_service.py::test_s070_12_an_expedite_or_standard_opportunity_needs_no_date` | `tests/test_class_of_service.py::test_s070_12_an_expedite_or_standard_opportunity_needs_no_date` |
| `tests/test_class_of_service.py::test_s070_13_the_class_rows_wait_on_the_maintainer_in_shipmill_status` | `tests/test_class_of_service.py::test_s070_13_the_class_rows_wait_on_the_maintainer_in_shipmill_status` |
| `tests/test_class_of_service.py::test_s070_13_a_gate_tick_with_only_the_class_rows_launches_no_session` | `tests/test_s173_tick_hands.py::test_a_swept_row_nobody_hands_is_no_item_and_a_plan_is` |
| `tests/test_class_of_service.py::test_1377_only_the_reads_with_the_host_rows_read_the_classes` | `tests/test_class_of_service.py::test_1377_only_the_reads_with_the_host_rows_read_the_classes` |
| `tests/test_cycle_states.py::test_s041_12_an_issue_on_a_cycle_of_the_repos_open_issues_reads_cycle` | `tests/test_cycle_states.py::test_s041_12_an_issue_on_a_cycle_of_the_repos_open_issues_reads_cycle` |
| `tests/test_cycle_states.py::test_s041_12_cycles_reads_only_open_issues_whose_holds_triage_reads` | `tests/test_cycle_states.py::test_s041_12_cycles_reads_only_open_issues_whose_holds_triage_reads` |
| `tests/test_cycle_states.py::test_s041_12_with_trusted_only_no_loop_runs_through_an_untrusted_issue` | `tests/test_cycle_states.py::test_s041_12_with_trusted_only_no_loop_runs_through_an_untrusted_issue` |
| `tests/test_cycle_states.py::test_s041_13_a_loop_waits_on_its_malformed_or_needs_decision_issue` | `tests/test_cycle_states.py::test_s041_13_a_loop_waits_on_its_malformed_or_needs_decision_issue` |
| `tests/test_cycle_states.py::test_s041_13_an_issue_on_a_cycle_reads_its_gated_state` | `tests/test_cycle_states.py::test_s041_13_an_issue_on_a_cycle_reads_its_gated_state` |
| `tests/test_cycle_states.py::test_s041_13_off_milestone_and_the_earlier_states_win_over_cycle` | `tests/test_cycle_states.py::test_s041_13_off_milestone_and_the_earlier_states_win_over_cycle` |
| `tests/test_cycle_states.py::test_s041_14_cycle_and_malformed_depends_are_triage_actions_in_the_watch_status_and_fleet` | `tests/test_cycle_states.py::test_s041_14_cycle_and_malformed_depends_are_triage_actions_in_the_watch_status_and_fleet` |
| `tests/test_cycle_states.py::test_s041_15_ship_watch_reports_one_chain_cycle_per_loop_through_another_repo` | `tests/test_cycle_states.py::test_s041_15_ship_watch_reports_one_chain_cycle_per_loop_through_another_repo` |
| `tests/test_cycle_states.py::test_s041_15_status_and_the_fleet_count_chain_cycle_with_the_chain_rows` | `tests/test_cycle_states.py::test_s041_15_status_and_the_fleet_count_chain_cycle_with_the_chain_rows` |
| `tests/test_cycle_states.py::test_s041_16_the_docs_say_the_strict_shape_cycle_and_chain_cycle` | `tests/test_cycle_states.py::test_s041_16_the_docs_say_the_strict_shape_cycle_and_chain_cycle` |
| `tests/test_direction_issue.py::test_s034_5_the_label_is_triage_states_one_definition` | `tests/test_direction_issue.py::test_s034_5_the_label_is_triage_states_one_definition` |
| `tests/test_direction_issue.py::test_s034_5_a_trusted_authors_labelled_marked_issue_is_a_direction_issue` | `tests/test_direction_issue.py::test_s034_5_a_trusted_authors_labelled_marked_issue_is_a_direction_issue` |
| `tests/test_direction_issue.py::test_s034_5_the_bot_logins_issue_is_a_direction_issue` | `tests/test_direction_issue.py::test_s034_5_the_bot_logins_issue_is_a_direction_issue` |
| `tests/test_direction_issue.py::test_s034_5_anyone_elses_labelled_marked_issue_is_no_direction_issue` | `tests/test_direction_issue.py::test_s034_5_anyone_elses_labelled_marked_issue_is_no_direction_issue` |
| `tests/test_direction_issue.py::test_s034_5_shipmills_labelled_issue_is_the_direction_issue_read_or_unread` | `tests/test_direction_issue.py::test_s034_5_shipmills_labelled_issue_is_the_direction_issue_read_or_unread` |
| `tests/test_direction_issue.py::test_s034_5_a_persons_text_is_any_issue` | `tests/test_direction_issue.py::test_s034_5_a_persons_text_is_any_issue` |
| `tests/test_direction_issue.py::test_s034_5_without_the_label_it_is_any_issue` | `tests/test_direction_issue.py::test_s034_5_without_the_label_it_is_any_issue` |
| `tests/test_direction_issue.py::test_s034_5_with_trusted_only_the_bot_logins_issue_is_trusted_and_an_outsiders_is_not` | `tests/test_direction_issue.py::test_s034_5_with_trusted_only_the_bot_logins_issue_is_trusted_and_an_outsiders_is_not` |
| `tests/test_direction_issue.py::test_s034_5_the_watch_reads_the_direction_issues_from_the_rest_api` | `tests/test_direction_issue.py::test_s034_5_the_watch_reads_the_direction_issues_from_the_rest_api` |
| `tests/test_direction_issue.py::test_s034_5_the_watch_keeps_direction_issues_out_of_issues_and_issues_open` | `tests/test_direction_issue.py::test_s034_5_the_watch_keeps_direction_issues_out_of_issues_and_issues_open` |
| `tests/test_direction_issue.py::test_s034_5_a_direction_issue_waiting_on_its_question_stays_in_needs_decision` | `tests/test_direction_issue.py::test_s034_5_a_direction_issue_waiting_on_its_question_stays_in_needs_decision` |
| `tests/test_direction_issue.py::test_s034_5_an_outsiders_labelled_marked_issue_stays_untrusted` | `tests/test_direction_issue.py::test_s034_5_an_outsiders_labelled_marked_issue_stays_untrusted` |
| `tests/test_direction_issue.py::test_s034_10_triage_posts_no_verdict_on_a_direction_issue` | `tests/test_direction_issue.py::test_s034_10_triage_posts_no_verdict_on_a_direction_issue` |
| `tests/test_direction_issue.py::test_s034_11_setup_wants_the_direction_label_with_agents` | `tests/test_wanted_labels.py::test_s005_16_agents_in_either_mode_want_theirs` |
| `tests/test_direction_issue.py::test_s034_11_setup_never_wants_it_without_agents` | `tests/test_wanted_labels.py::test_s005_16_without_agents_only_the_labels_of_every_repo_are_wanted` |
| `tests/test_ended_hand_idle.py::test_2085_only_the_ended_ok_hands_are_read_in_one_query` | `tests/test_ended_hand_idle.py::test_2085_only_the_ended_ok_hands_are_read_in_one_query` |
| `tests/test_ended_hand_idle.py::test_2085_an_ended_hand_with_an_unchanged_subject_is_gate_idle_before_retry_hours` | `tests/test_ended_hand_idle.py::test_2085_an_ended_hand_with_an_unchanged_subject_is_gate_idle_before_retry_hours` |
| `tests/test_ended_hand_idle.py::test_2085_an_ended_wake_hand_reads_as_spec_092_words_it` | `tests/test_ended_hand_idle.py::test_2085_an_ended_wake_hand_reads_as_spec_092_words_it` |
| `tests/test_ended_hand_idle.py::test_2085_the_full_report_lists_the_ended_hands_with_unchanged_subjects` | `tests/test_ended_hand_idle.py::test_2085_the_full_report_lists_the_ended_hands_with_unchanged_subjects` |
| `tests/test_factory.py::test_s044_1_status_prints_a_factory_line_after_landing_and_no_gate_app_or_shipmill_line` | `tests/test_factory.py::test_s044_1_status_prints_a_factory_line_after_landing_and_no_gate_app_or_shipmill_line` |
| `tests/test_factory.py::test_s044_2_the_factory_line_reads_ok_or_the_problems_with_the_first` | `tests/test_factory.py::test_s044_2_the_factory_line_reads_ok_or_the_problems_with_the_first` |
| `tests/test_factory.py::test_s044_3_the_verdict_is_spec_009s_read_through_the_factory_checks` | `tests/test_factory.py::test_s044_3_the_verdict_is_spec_009s_read_through_the_factory_checks` |
| `tests/test_factory.py::test_s044_4_a_check_that_fails_to_run_is_stuck_and_the_report_goes_on` | `tests/test_factory.py::test_s044_4_a_check_that_fails_to_run_is_stuck_and_the_report_goes_on` |
| `tests/test_factory.py::test_s044_4_a_failed_host_section_read_is_its_checks_error_and_the_report_goes_on` | `tests/test_factory.py::test_s044_4_a_failed_host_section_read_is_its_checks_error_and_the_report_goes_on` |
| `tests/test_factory.py::test_s044_4_the_host_sections_rows_and_exit_code_join_the_pictures` | `tests/test_factory.py::test_s044_4_the_host_sections_rows_and_exit_code_join_the_pictures` |
| `tests/test_factory.py::test_s044_4_a_failed_gate_cli_read_is_the_shipmill_checks_error` | `tests/test_factory.py::test_s044_4_a_failed_gate_cli_read_is_the_shipmill_checks_error` |
| `tests/test_factory.py::test_s044_5_status_reads_no_worktree_row` | `tests/test_factory.py::test_s044_5_status_reads_no_worktree_row` |
| `tests/test_factory.py::test_s044_6_factory_prints_its_checks_in_order_with_spec_009s_values` | `tests/test_factory.py::test_s044_6_factory_prints_its_checks_in_order_with_spec_009s_values` |
| `tests/test_factory.py::test_s044_12_the_worktrees_line_counts_kept_shipmill_ones_with_one_fix` | `tests/test_factory.py::test_s044_12_the_worktrees_line_counts_kept_shipmill_ones_with_one_fix` |
| `tests/test_factory.py::test_s044_8_a_check_that_fails_to_run_prints_its_error_and_the_rest_still_run` | `tests/test_factory.py::test_s044_8_a_check_that_fails_to_run_prints_its_error_and_the_rest_still_run` |
| `tests/test_factory.py::test_s044_8_watch_states_host_rows_that_fail_are_the_checks_error` | `tests/test_s169_factory.py::test_s169_33_factory_exits_1_exactly_when_a_check_fails` |
| `tests/test_factory.py::test_s169_30_a_host_section_that_crashed_is_the_checks_error` | `tests/test_s169_factory.py::test_s169_33_an_unexpected_error_is_a_failure_not_a_report` |
| `tests/test_factory.py::test_s039_4_factory_shows_the_host_wide_shadowing_row` | `tests/test_factory.py::test_s039_4_factory_shows_the_host_wide_shadowing_row` |
| `tests/test_factory.py::test_a_gate_job_whose_checkout_is_gone_fails_the_sessions_check` | `tests/test_factory.py::test_a_gate_job_whose_checkout_is_gone_fails_the_sessions_check` |
| `tests/test_factory.py::test_s044_9_factory_exits_1_on_a_problem_or_a_failed_check` | `tests/test_factory.py::test_s044_9_factory_exits_1_on_a_problem_or_a_failed_check` |
| `tests/test_factory.py::test_s044_10_json_prints_each_check_with_ok_value_and_fixes_in_order` | `tests/test_factory.py::test_s044_10_json_prints_each_check_with_ok_value_and_fixes_in_order` |
| `tests/test_factory.py::test_s044_11_off_a_mac_the_launchd_checks_cant_check_here_and_are_no_problem` | `tests/test_factory.py::test_s044_11_off_a_mac_the_launchd_checks_cant_check_here_and_are_no_problem` |
| `tests/test_factory.py::test_agent_config_without_app_reads_as_a_problem_in_both_commands` | `tests/test_factory.py::test_agent_config_without_app_reads_as_a_problem_in_both_commands` |
| `tests/test_factory_only_gate.py::test_the_gate_checks_state_comes_from_the_jobs_facts` | `tests/test_factory_only_gate.py::test_the_gate_checks_state_comes_from_the_jobs_facts` |
| `tests/test_factory_only_gate.py::test_an_unloaded_job_keeps_its_ok_value_and_fix_and_reads_off` | `tests/test_factory_only_gate.py::test_an_unloaded_job_reads_off_and_ok_with_no_fix` (changed: an unloaded job reads `ok` true with no fix, the maintainer's choice, #2592) |
| `tests/test_factory_only_gate.py::test_only_gate_runs_the_gate_check_alone` | `tests/test_factory_only_gate.py::test_only_gate_runs_the_gate_check_alone` |
| `tests/test_factory_only_gate.py::test_only_runs_the_named_check_as_the_full_run_does` | `tests/test_factory_only_gate.py::test_only_runs_the_named_check_as_the_full_run_does` |
| `tests/test_factory_only_gate.py::test_only_gate_json_reads_the_launchd_job_and_nothing_of_github` | `tests/test_factory_only_gate.py::test_only_gate_json_reads_the_launchd_job_and_nothing_of_github` |
| `tests/test_factory_only_gate.py::test_only_takes_a_factory_check_name_and_refuses_any_other` | `tests/test_factory_only_gate.py::test_only_takes_a_factory_check_name_and_refuses_any_other` |
| `tests/test_gate_api_key_pause.py::test_s100_12_a_dead_key_sessions_fix_in_the_tick_names_the_key_file` | `tests/test_s173_tick_settling.py::test_a_session_that_died_or_gave_no_result_records_none` |
| `tests/test_gate_api_key_pause.py::test_s100_12_an_auth_pause_on_the_key_reads_the_keys_fix` | `tests/test_s173_credential.py::test_s173_7_an_auth_pause_holds_until_its_credential_changes` |
| `tests/test_gate_api_key_pause.py::test_s100_12_shipmill_status_passes_the_keys_fix_on` | `tests/test_gate_api_key_pause.py::test_s100_12_shipmill_status_passes_the_keys_fix_on` |
| `tests/test_gate_api_key_pause.py::test_s100_12_watch_state_passes_the_keys_fix_on` | `tests/test_gate_api_key_pause.py::test_s100_12_watch_state_passes_the_keys_fix_on` |
| `tests/test_gate_api_key_pause.py::test_s100_13_a_credit_balance_too_low_ends_limit` | `tests/test_gate_api_key_pause.py::test_s100_13_a_credit_balance_too_low_ends_limit` |
| `tests/test_gate_api_key_pause.py::test_s100_13_a_finished_session_whose_summary_quotes_the_credit_error_ends_ok` | `tests/test_gate_api_key_pause.py::test_s100_13_a_finished_session_whose_summary_quotes_the_credit_error_ends_ok` |
| `tests/test_gate_api_key_pause.py::test_s100_13_a_key_sessions_credit_end_pauses_the_key_and_counts_no_attempt` | `tests/test_s173_credential.py::test_s173_7_an_end_is_noted_once_and_a_dry_run_writes_nothing`, `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_gate_api_key_pause.py::test_s100_14_a_key_gates_pause_is_named_by_the_key_files_hash` | `tests/test_s173_credential.py::test_s173_7_a_credential_is_named_by_its_files_hash_or_login` |
| `tests/test_gate_api_key_pause.py::test_s100_14_a_login_or_token_pause_never_holds_a_key_gate_and_the_reverse` | `tests/test_s173_tick_settling.py::test_a_paused_credential_starts_nothing_once_the_claims_are_let_go` |
| `tests/test_gate_api_key_pause.py::test_s100_14_an_auth_pause_on_the_key_lifts_once_the_key_file_changes` | `tests/test_s173_credential.py::test_s173_7_an_auth_pause_holds_until_its_credential_changes` |
| `tests/test_gate_api_key_pause.py::test_s100_14_gate_paused_reads_until_the_key_changes` | `tests/test_gate_api_key_pause.py::test_s100_14_gate_paused_reads_until_the_key_changes` |
| `tests/test_gate_api_key_pause.py::test_s100_14_status_names_the_keys_pause_as_waiting_on_you` | `tests/test_gate_api_key_pause.py::test_s100_14_status_names_the_keys_pause_as_waiting_on_you` |
| `tests/test_gate_api_key_pause.py::test_s100_15_a_sentinel_key_tick_writes_no_part_of_the_key_anywhere` | `tests/test_s173_command.py::test_s173_25_no_part_of_the_credential_is_written_or_printed` |
| `tests/test_gate_api_key_pause.py::test_s100_16_a_launch_with_a_key_file_says_as_api_key_file` | `tests/test_s173_gate_text.py::test_a_launch_says_whom_it_writes_as_and_the_kind_of_its_credential` |
| `tests/test_gate_api_key_report.py::test_s100_17_status_reads_the_key_file_the_launchd_job_names` | `tests/test_gate_api_key_report.py::test_s100_17_status_reads_the_key_file_the_launchd_job_names` |
| `tests/test_gate_api_key_report.py::test_s100_17_status_prints_the_refusal_with_its_fix_on_the_next_line_never_the_key` | `tests/test_gate_api_key_report.py::test_s100_17_status_prints_the_refusal_with_its_fix_on_the_next_line_never_the_key` |
| `tests/test_gate_api_key_report.py::test_s100_17_status_refuses_a_key_on_an_interactive_gate_as_the_tick_does` | `tests/test_gate_api_key_report.py::test_s100_17_status_refuses_a_key_on_an_interactive_gate_as_the_tick_does` |
| `tests/test_gate_api_key_report.py::test_s100_18_doctor_passes_a_valid_key_naming_the_file_and_the_flag` | `tests/test_gate_api_key_report.py::test_s100_18_doctor_passes_a_valid_key_naming_the_file_and_the_flag` |
| `tests/test_gate_api_key_report.py::test_s100_18_doctor_fails_a_file_the_gate_refuses_without_opening_it` | `tests/test_gate_api_key_report.py::test_s100_18_doctor_fails_a_file_the_gate_refuses_without_opening_it` |
| `tests/test_gate_api_key_report.py::test_s100_18_doctor_fails_a_key_the_gate_refuses_with_its_rule` | `tests/test_gate_api_key_report.py::test_s100_18_doctor_fails_a_key_the_gate_refuses_with_its_rule` |
| `tests/test_gate_api_key_report.py::test_s100_18_doctor_fails_a_key_on_an_interactive_gate` | `tests/test_gate_api_key_report.py::test_s100_18_doctor_fails_a_key_on_an_interactive_gate` |
| `tests/test_gate_api_key_report.py::test_s100_23_status_prints_the_sandbox_refusal_for_a_job_naming_the_key_without_it` | `tests/test_gate_api_key_report.py::test_s100_23_status_prints_the_sandbox_refusal_for_a_job_naming_the_key_without_it` |
| `tests/test_gate_api_key_report.py::test_s100_23_status_passes_the_ticks_sandbox_fix_on` | `tests/test_gate_api_key_report.py::test_s100_23_status_passes_the_ticks_sandbox_fix_on` |
| `tests/test_gate_api_key_report.py::test_s100_23_doctor_fails_a_job_naming_the_key_without_the_sandbox_never_opening_it` | `tests/test_gate_api_key_report.py::test_s100_23_doctor_fails_a_job_naming_the_key_without_the_sandbox_never_opening_it` |
| `tests/test_gate_api_key_report.py::test_s100_19_the_docs_and_the_setup_skill_describe_the_api_key_choice` | `tests/test_gate_api_key_report.py::test_s100_19_the_docs_and_the_setup_skill_describe_the_api_key_choice` |
| `tests/test_gate_api_key_report.py::test_s100_19_the_setup_skill_has_the_person_create_and_save_the_key_themselves` | `tests/test_gate_api_key_report.py::test_s100_19_the_setup_skill_has_the_person_create_and_save_the_key_themselves` |
| `tests/test_gate_api_key_report.py::test_s100_24_the_docs_give_the_sandbox_beside_every_key_flag_they_show` | `tests/test_gate_api_key_report.py::test_s100_24_the_docs_give_the_sandbox_beside_every_key_flag_they_show` |
| `tests/test_gate_host_preflight.py::test_after_one_gates_hooks_failed_another_gate_pauses_without_walking_until_the_plugin_changes` | struck: the gate tests no hooks and writes no `hooks_failed` pause (D-244) |
| `tests/test_gate_host_preflight.py::test_status_and_doctor_name_the_host_pause_and_what_lifts_it` | `tests/test_s173_host_pauses.py::test_status_and_doctor_name_the_pause_a_tick_stops_on_and_lift_nothing` |
| `tests/test_gate_host_preflight.py::test_a_hooks_pause_whose_fix_needs_no_new_plugin_names_the_record_to_remove` | struck: the gate tests no hooks and writes no `hooks_failed` pause (D-244) |
| `tests/test_gate_host_preflight.py::test_a_self_test_failure_naming_the_gates_own_checkout_pauses_no_other_gate` | struck: the gate tests no hooks and writes no `hooks_failed` pause (D-244) |
| `tests/test_gate_host_preflight.py::test_a_hooks_pause_holds_no_interactive_gate` | struck: the gate tests no hooks and writes no `hooks_failed` pause (D-244) |
| `tests/test_gate_host_preflight.py::test_a_gate_on_a_project_install_neither_is_held_by_nor_lifts_the_hosts_hooks_pause` | struck: the gate tests no hooks and writes no `hooks_failed` pause (D-244) |
| `tests/test_gate_host_preflight.py::test_s102_9_a_running_session_at_max_sessions_1_renews_its_claims_under_a_hosts_pause` | `tests/test_s173_tick_sessions.py::test_a_working_sessions_claims_are_renewed_once_under_half_the_lease_is_left` |
| `tests/test_gate_host_preflight.py::test_a_stalled_session_at_max_sessions_1_is_stopped_under_a_hosts_pause` | `tests/test_s173_tick_sessions.py::test_a_stalled_session_is_stopped_after_the_hold_and_before_the_hosts_own_pause` |
| `tests/test_gate_host_preflight.py::test_a_finished_sessions_end_at_max_sessions_1_is_recorded_under_a_hosts_pause` | `tests/test_s173_tick_opening.py::test_an_end_not_recorded_yet_is_recorded_before_the_hosts_own_pause_decides` |
| `tests/test_gate_host_preflight.py::test_s116_15_live_sessions_renew_their_claims_under_a_hosts_preflight_pause` | `tests/test_s173_tick_sessions.py::test_each_live_session_has_its_claims_renewed_and_its_new_lease_recorded` |
| `tests/test_gate_host_preflight.py::test_a_malformed_pause_record_fails_the_tick_loudly` | `tests/test_s173_host_pauses.py::test_s173_8_a_malformed_record_fails_naming_its_file` |
| `tests/test_gate_host_preflight.py::test_a_claude_auth_pause_on_one_credential_leaves_a_gate_on_another_running` | `tests/test_s173_host_pauses.py::test_s173_8_pauses_the_last_release_wrote_hold_the_same_gates_for_the_same_reasons` |
| `tests/test_gate_host_preflight.py::test_a_github_outage_asks_github_at_most_once_per_5_minutes_across_two_gates` | `tests/test_s173_left.py::test_2492_all_gates_together_ask_about_an_outage_once_in_five_minutes` |
| `tests/test_gate_host_preflight.py::test_an_app_refused_on_one_repo_pauses_only_that_gate` | `tests/test_launch_preflight.py::test_a_refusal_of_the_gates_own_pauses_no_other_gate` |
| `tests/test_gate_host_preflight.py::test_the_host_logins_repo_read_is_an_outage_on_a_5xx_or_a_timeout_alone` | `tests/test_gate_host_preflight.py::test_the_host_logins_repo_read_is_an_outage_on_a_5xx_or_a_timeout_alone` |
| `tests/test_gate_host_preflight.py::test_the_host_logins_repo_read_that_gh_call_runs_past_its_timeout_is_an_outage` | `tests/test_gate_host_preflight.py::test_the_host_logins_repo_read_that_gh_call_runs_past_its_timeout_is_an_outage` |
| `tests/test_gate_host_preflight.py::test_a_dry_run_writes_no_pause` | `tests/test_s173_host_pauses.py::test_s173_8_only_a_network_end_and_claudes_403_pause_the_host_and_a_dry_run_holds_unwritten` |
| `tests/test_gate_live_record.py::test_s116_16_tick_json_and_gate_json_carry_live_with_each_sessions_item_minutes_log_and_worktree` | `tests/test_s173_tick_sessions.py::test_at_the_cap_a_tick_says_running_with_each_live_session_and_checks_no_change` |
| `tests/test_gate_live_record.py::test_s116_16_a_launch_beside_a_live_session_lists_both_the_new_one_first` | `tests/test_s173_run_recording.py::test_the_live_sessions_are_recorded_and_the_tick_waits_on_the_first_of_them` |
| `tests/test_gate_live_record.py::test_s116_16_a_live_session_without_a_worktree_serializes_with_null` | `tests/test_s173_run_files.py::test_the_live_sessions_read_back_and_a_malformed_list_is_refused`, `tests/test_s173_run_recording.py::test_the_live_sessions_are_recorded_and_the_tick_waits_on_the_first_of_them` |
| `tests/test_gate_live_record.py::test_s116_16_a_gate_at_max_sessions_1_writes_no_live_nor_max_sessions` | `tests/test_s173_run_recording.py::test_the_live_sessions_are_recorded_and_the_tick_waits_on_the_first_of_them` |
| `tests/test_gate_live_record.py::test_s116_16_tick_json_refuses_a_malformed_live` | `tests/test_s173_run_files.py::test_the_live_sessions_read_back_and_a_malformed_list_is_refused` |
| `tests/test_gate_live_record.py::test_s116_17_factorys_sessions_check_lists_each_live_session_with_item_minutes_and_worktree` | `tests/test_gate_live_record.py::test_s116_17_factorys_sessions_check_lists_each_live_session_with_item_minutes_and_worktree` |
| `tests/test_gate_live_record.py::test_s116_17_the_sessions_check_keeps_the_gate_log_line_without_live` | `tests/test_gate_live_record.py::test_s116_17_the_sessions_check_keeps_the_gate_log_line_without_live` |
| `tests/test_gate_live_record.py::test_s116_17_the_sessions_check_lists_claude_agents_gate_sessions_beside_the_live_ones` | `tests/test_gate_live_record.py::test_s116_17_the_sessions_check_lists_claude_agents_gate_sessions_beside_the_live_ones` |
| `tests/test_gate_live_record.py::test_s116_18_a_launch_ticks_line_names_each_session_it_started_with_its_item` | `tests/test_s173_run_journal.py::test_above_max_sessions_1_the_line_names_each_session_with_its_item_and_waits_in_launch_order` |
| `tests/test_gate_live_record.py::test_s116_18_d122_keeps_the_log_of_every_session_gate_json_names_live_included` | `tests/test_s173_run_journal.py::test_retention_keeps_the_logs_gate_json_and_handed_json_name` |
| `tests/test_gate_offline.py::test_848_uvs_network_error_is_offline_not_stuck` | `tests/test_gate_offline.py::test_848_uvs_network_error_is_offline_not_stuck` |
| `tests/test_gate_offline.py::test_848_any_other_failed_run_is_still_stuck` | `tests/test_gate_offline.py::test_848_any_other_failed_run_is_still_stuck` |
| `tests/test_gate_offline.py::test_848_a_later_tick_clears_offline` | `tests/test_gate_offline.py::test_848_a_later_tick_clears_offline` |
| `tests/test_gate_offline.py::test_848_an_offline_exit_0_isnt_offline` | `tests/test_gate_offline.py::test_848_an_offline_exit_0_isnt_offline` |
| `tests/test_gate_offline.py::test_848_a_machine_offline_past_two_intervals_is_still_stale` | `tests/test_gate_offline.py::test_848_a_machine_offline_past_two_intervals_is_still_stale` |
| `tests/test_gate_outside_ends.py::test_s095_1_an_ok_session_whose_tool_calls_failed_on_an_outside_cause_records_it` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_gate_outside_ends.py::test_s095_1_a_session_whose_failed_tool_calls_read_no_outside_cause_ends_ok` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_gate_outside_ends.py::test_s095_1_spec_089s_ends_come_first` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_gate_outside_ends.py::test_s095_1_a_malformed_tool_result_or_denial_fails_fast` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_gate_outside_ends.py::test_s095_2_handed_json_and_the_watch_read_the_new_ends` | `tests/test_gate_outside_ends.py::test_s095_2_handed_json_and_the_watch_read_the_new_ends` |
| `tests/test_gate_outside_ends.py::test_s095_2_a_hand_that_ended_on_an_outside_cause_drops_never_idle_and_keeps_no_backoff` | `tests/test_gate_outside_ends.py::test_s095_2_a_hand_that_ended_on_an_outside_cause_drops_never_idle_and_keeps_no_backoff` |
| `tests/test_gate_outside_ends.py::test_s095_2_a_session_that_was_denied_a_tool_keeps_its_ok_hand_and_is_not_handed_again` | `tests/test_s173_tick_hands.py::test_a_session_that_ended_and_didnt_die_holds_its_item` |
| `tests/test_gate_outside_ends.py::test_s095_3_the_host_pause_lives_beside_the_credentials` | `tests/test_gate_outside_ends.py::test_s095_3_the_host_pause_lives_beside_the_credentials` |
| `tests/test_gate_outside_ends.py::test_s095_3_a_github_limit_end_writes_the_hosts_pause_with_the_spent_resets_reset` | `tests/test_s173_tick_settling.py::test_an_end_that_pauses_the_host_keeps_its_claims_until_that_pause_is_over` |
| `tests/test_gate_outside_ends.py::test_s095_3_a_disk_end_writes_the_hosts_pause` | `tests/test_s173_tick_settling.py::test_an_end_that_pauses_the_host_keeps_its_claims_until_that_pause_is_over` |
| `tests/test_gate_outside_ends.py::test_s095_3_the_rate_reads_the_latest_reset_of_a_spent_resource` | `tests/test_gate_outside_ends.py::test_s095_3_the_rate_reads_the_latest_reset_of_a_spent_resource` |
| `tests/test_gate_outside_ends.py::test_s095_3_a_host_pause_file_shipmill_doesnt_write_is_refused` | `tests/test_gate_outside_ends.py::test_s095_3_a_host_pause_file_shipmill_doesnt_write_is_refused` |
| `tests/test_gate_outside_ends.py::test_s095_4_while_the_hosts_pause_holds_any_gate_starts_nothing_and_reads_paused` | `tests/test_s173_tick_opening.py::test_the_buckets_pause_ends_the_tick_before_any_github_read` |
| `tests/test_gate_outside_ends.py::test_s095_4_a_host_pause_counts_no_attempt_against_the_item_that_hit_it` | `tests/test_s173_tick_opening.py::test_the_buckets_pause_ends_the_tick_before_any_github_read` |
| `tests/test_gate_outside_ends.py::test_s095_5_the_first_tick_whose_probe_shows_room_lifts_it` | `tests/test_s173_host_pauses.py::test_s173_8_a_lifted_pause_is_kept_and_holds_no_gate`, `tests/test_s173_host_pauses.py::test_s173_8_a_pause_lifts_with_the_reason_its_journal_keeps` |
| `tests/test_gate_outside_ends.py::test_s095_5_an_unread_probe_lifts_it_at_its_reset_or_an_hour_after_the_end` | `tests/test_s173_host_pauses.py::test_s173_8_a_lifted_pause_is_kept_and_holds_no_gate`, `tests/test_s173_host_pauses.py::test_s173_8_a_pause_lifts_with_the_reason_its_journal_keeps` |
| `tests/test_gate_outside_ends.py::test_s095_6_a_disk_pause_holds_below_the_floor_and_lifts_at_it` | `tests/test_s173_host_pauses.py::test_s173_8_a_pause_lifts_with_the_reason_its_journal_keeps` |
| `tests/test_gate_outside_ends.py::test_s095_6_shipmill_status_names_the_disk_pause_with_its_fix` | `tests/test_gate_outside_ends.py::test_s095_6_shipmill_status_names_the_disk_pause_with_its_fix` |
| `tests/test_gate_outside_ends.py::test_s095_7_a_denied_tool_is_recorded_once_and_the_session_keeps_its_end` | `tests/test_s173_tick_files.py::test_a_denied_tool_is_recorded_and_said_once` |
| `tests/test_gate_outside_ends.py::test_s095_7_a_denial_read_from_a_tool_result_names_its_tool_use` | `tests/test_s173_session_logs.py::test_s095_7_a_denied_command_shows_its_first_line_alone_cut_at_120`, `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_gate_outside_ends.py::test_s095_7_a_dead_session_that_was_denied_a_tool_is_recorded_too` | `tests/test_s173_tick_files.py::test_a_denied_tool_is_recorded_and_said_once` |
| `tests/test_gate_outside_ends.py::test_s095_7_a_denied_command_shows_its_first_line_cut_at_120_characters` | `tests/test_s173_session_logs.py::test_s095_7_a_denied_command_shows_its_first_line_alone_cut_at_120` |
| `tests/test_gate_outside_ends.py::test_2487_a_tool_recorded_before_d158_is_not_recorded_again` | `tests/test_s173_tick_files.py::test_a_denied_tool_is_recorded_and_said_once` |
| `tests/test_gate_outside_ends.py::test_s095_8_the_watch_prints_gate_paused_for_a_host_pause` | `tests/test_gate_outside_ends.py::test_s095_8_the_watch_prints_gate_paused_for_a_host_pause` |
| `tests/test_gate_outside_ends.py::test_s095_8_status_names_the_hosts_pause` | `tests/test_gate_outside_ends.py::test_s095_8_status_names_the_hosts_pause` |
| `tests/test_gate_outside_ends.py::test_s095_9_a_session_whose_every_github_call_failed_ends_no_github` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_gate_outside_ends.py::test_s095_9_a_session_with_no_github_call_or_one_that_succeeded_keeps_its_end` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_gate_outside_ends.py::test_s095_9_a_github_call_with_no_result_never_failed_and_keeps_the_s095_1_end` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_gate_outside_ends.py::test_s095_9_a_session_whose_failed_github_calls_read_the_rate_limit_ends_github_limit` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_gate_outside_ends.py::test_s095_9_a_rate_limit_on_failed_github_calls_pauses_the_host` | `tests/test_s173_host_pauses.py::test_s173_8_a_pause_lifts_with_the_reason_its_journal_keeps`, `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_gate_outside_ends.py::test_s095_9_a_malformed_tool_result_out_of_the_tail_fails_fast` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_gate_outside_ends.py::test_s095_9_the_tick_and_history_name_a_no_github_end_as_a_dead_end_with_its_fix` | `tests/test_s173_tick_walking.py::test_an_end_that_never_reached_github_walks_once` |
| `tests/test_gate_outside_ends.py::test_s095_9_status_and_the_watch_name_the_dead_end_with_its_fix` | `tests/test_gate_outside_ends.py::test_s095_9_status_and_the_watch_name_the_dead_end_with_its_fix` |
| `tests/test_gate_outside_ends.py::test_s095_9_the_watch_and_status_name_an_item_whose_session_never_reached_github` | `tests/test_gate_outside_ends.py::test_s095_9_the_watch_and_status_name_an_item_whose_session_never_reached_github` |
| `tests/test_gate_prune.py::test_a_refresh_tick_detaches_the_gate_worktree_a_session_left_on_a_branch` | `tests/test_s173_tick_settling.py::test_a_gate_worktree_the_refresh_detached_is_said` |
| `tests/test_gate_prune.py::test_a_refresh_tick_on_a_detached_gate_worktree_reports_no_detach` | `tests/test_s173_tick_settling.py::test_a_gate_worktree_the_refresh_detached_is_said` |
| `tests/test_gate_prune.py::test_a_dry_run_refresh_tick_leaves_the_gate_worktree_on_its_branch` | `tests/test_s173_command.py::test_s173_25_a_dry_run_leaves_the_gates_worktree_on_its_branch` |
| `tests/test_gate_prune.py::test_s002_15_a_tick_prunes_the_landed_worktrees_and_reports_them` | `tests/test_s173_run_after.py::test_whatever_the_tick_decides_it_prunes_and_then_catches_up` |
| `tests/test_gate_prune.py::test_s002_15_a_held_tick_still_prunes` | `tests/test_s173_run_after.py::test_whatever_the_tick_decides_it_prunes_and_then_catches_up` |
| `tests/test_gate_prune.py::test_s002_15_a_tick_with_nothing_landed_prunes_nothing` | `tests/test_s173_run_after.py::test_whatever_the_tick_decides_it_prunes_and_then_catches_up` |
| `tests/test_gate_prune.py::test_s002_16_a_dry_run_lists_what_it_would_prune_and_removes_nothing` | `tests/test_s173_run_after.py::test_a_dry_run_says_when_the_prune_is_due_and_what_it_would_remove_and_writes_nothing` |
| `tests/test_gate_prune.py::test_s045_1_a_held_waiting_or_running_tick_prunes_after_its_decision` | `tests/test_s173_run_after.py::test_whatever_the_tick_decides_it_prunes_and_then_catches_up` |
| `tests/test_gate_prune.py::test_s045_1_a_launch_prints_its_pruned_line_after_the_launch` | `tests/test_s173_run_after.py::test_whatever_the_tick_decides_it_prunes_and_then_catches_up` |
| `tests/test_gate_prune.py::test_s045_2_a_launch_tick_whose_prune_fails_still_launches` | `tests/test_s173_run_after.py::test_a_prune_that_fails_is_its_first_line_and_changes_nothing_else` |
| `tests/test_gate_prune.py::test_s045_3_a_tick_that_fails_before_its_decision_prunes_nothing` | `tests/test_s173_run_recording.py::test_an_error_is_recorded_by_its_first_line_with_the_dry_run_as_its_fix_and_goes_on` |
| `tests/test_gate_prune.py::test_s045_4_a_tick_prunes_only_when_prune_hours_have_passed` | `tests/test_s173_run_after.py::test_a_prune_is_due_prune_hours_after_the_last_one` |
| `tests/test_gate_prune.py::test_s045_4_prune_hours_0_prunes_on_every_tick` | `tests/test_s173_run_after.py::test_a_prune_is_due_prune_hours_after_the_last_one` |
| `tests/test_gate_prune.py::test_s045_5_prune_hours_defaults_to_6_and_accepts_0_to_168` | `tests/test_gate_prune.py::test_s045_5_prune_hours_defaults_to_6_and_accepts_0_to_168` |
| `tests/test_gate_prune.py::test_s045_5_the_config_refuses_a_prune_hours_that_is_not_an_integer_from_0_to_168` | `tests/test_gate_prune.py::test_s045_5_the_config_refuses_a_prune_hours_that_is_not_an_integer_from_0_to_168` |
| `tests/test_gate_prune.py::test_s045_6_a_failing_prune_prints_its_first_line_and_changes_nothing_else` | `tests/test_s173_run_after.py::test_a_prune_that_fails_is_its_first_line_and_changes_nothing_else` |
| `tests/test_gate_prune.py::test_s045_6_a_removal_git_refuses_is_the_prunes_error` | `tests/test_s173_run_after.py::test_a_prune_that_fails_is_its_first_line_and_changes_nothing_else` |
| `tests/test_gate_prune.py::test_s045_6_any_other_exception_still_ends_the_tick` | `tests/test_s173_run_after.py::test_any_other_exception_of_the_prune_ends_the_run` |
| `tests/test_gate_prune.py::test_s045_7_json_prints_whether_the_prune_ran_and_its_error` | `tests/test_s173_gate_text.py::test_a_launch_answers_what_the_tick_knew_did_and_left` |
| `tests/test_gate_prune.py::test_s045_8_prune_json_records_each_attempt_and_the_first_failure` | `tests/test_gate_prune.py::test_s045_8_prune_json_records_each_attempt_and_the_first_failure` |
| `tests/test_gate_prune.py::test_s045_8_a_malformed_prune_json_is_the_prunes_error_and_stays` | `tests/test_gate_prune.py::test_s045_8_a_malformed_prune_json_is_the_prunes_error_and_stays` |
| `tests/test_gate_prune.py::test_s045_9_a_dry_run_whose_prune_is_not_due_judges_nothing_and_says_when_it_is_due` | `tests/test_gate_prune.py::test_s045_9_a_dry_run_whose_prune_is_not_due_judges_nothing_and_says_when_it_is_due` |
| `tests/test_gate_prune.py::test_s045_9_a_dry_run_tick_whose_prune_is_not_due_lists_nothing` | `tests/test_s173_run_after.py::test_a_dry_run_says_when_the_prune_is_due_and_what_it_would_remove_and_writes_nothing` |
| `tests/test_gate_prune.py::test_s045_9_a_dry_run_whose_prune_is_due_lists_what_it_would_prune_and_writes_nothing` | `tests/test_s173_run_after.py::test_a_dry_run_says_when_the_prune_is_due_and_what_it_would_remove_and_writes_nothing` |
| `tests/test_gate_prune.py::test_s045_10_factory_prints_a_prune_line_after_worktrees` | `tests/test_gate_prune.py::test_s045_10_factory_prints_a_prune_line_after_worktrees` |
| `tests/test_gate_prune.py::test_s045_11_a_failing_prune_counts_on_the_factory_line_and_keeps_the_verdict` | `tests/test_gate_prune.py::test_s045_11_a_failing_prune_counts_on_the_factory_line_and_keeps_the_verdict` |
| `tests/test_gate_tick_report.py::test_s048_11_a_failing_tick_is_the_gate_line_with_its_fix_and_no_exit_2` | `tests/test_gate_tick_report.py::test_s048_11_a_failing_tick_is_the_gate_line_with_its_fix_and_no_exit_2` |
| `tests/test_gate_tick_report.py::test_s048_11_an_errored_tick_replaces_the_failed_line_and_its_exit` | `tests/test_gate_tick_report.py::test_s048_11_an_errored_tick_replaces_the_failed_line_and_its_exit` |
| `tests/test_gate_tick_report.py::test_s048_11_another_exit_code_is_still_its_own_problem` | `tests/test_gate_tick_report.py::test_s048_11_another_exit_code_is_still_its_own_problem` |
| `tests/test_gate_tick_report.py::test_s048_12_a_record_older_than_the_logs_last_line_is_ignored` | `tests/test_gate_tick_report.py::test_s048_12_a_record_older_than_the_logs_last_line_is_ignored` |
| `tests/test_gate_tick_report.py::test_s048_12_a_multi_line_reason_is_current_by_the_first_line_the_log_holds` | `tests/test_gate_tick_report.py::test_s048_12_a_multi_line_reason_is_current_by_the_first_line_the_log_holds` |
| `tests/test_gate_tick_report.py::test_s048_12_a_crash_after_the_record_reads_the_traceback_as_spec_009_does` | `tests/test_gate_tick_report.py::test_s048_12_a_crash_after_the_record_reads_the_traceback_as_spec_009_does` |
| `tests/test_gate_tick_report.py::test_s048_13_status_shows_the_cause_first_and_waits_on_you` | `tests/test_gate_tick_report.py::test_s048_13_status_shows_the_cause_first_and_waits_on_you` |
| `tests/test_gate_tick_report.py::test_s048_13_an_errored_tick_is_stuck` | `tests/test_gate_tick_report.py::test_s048_13_an_errored_tick_is_stuck` |
| `tests/test_gate_tick_report.py::test_s048_13_a_stalled_tick_is_stuck_with_its_fix` | `tests/test_gate_tick_report.py::test_s048_13_a_stalled_tick_is_stuck_with_its_fix` |
| `tests/test_gate_tick_report.py::test_a_running_tick_names_its_session_on_the_gate_line_and_is_no_problem` | `tests/test_gate_tick_report.py::test_a_running_tick_names_its_session_on_the_gate_line_and_is_no_problem` |
| `tests/test_gate_tick_report.py::test_a_record_of_a_tick_that_doesnt_fail_adds_no_problem` | `tests/test_gate_tick_report.py::test_a_record_of_a_tick_that_doesnt_fail_adds_no_problem` |
| `tests/test_gate_tick_report.py::test_s048_26_a_quiet_tick_reads_its_in_flight_summary_and_is_no_problem` | `tests/test_gate_tick_report.py::test_s048_26_a_quiet_tick_reads_its_in_flight_summary_and_is_no_problem` |
| `tests/test_gate_tick_report.py::test_a_malformed_tick_json_is_the_gate_checks_error_and_the_rest_still_run` | `tests/test_gate_tick_report.py::test_a_malformed_tick_json_is_the_gate_checks_error_and_the_rest_still_run` |
| `tests/test_gate_tick_report.py::test_the_record_is_read_beside_the_job` | `tests/test_gate_tick_report.py::test_the_record_is_read_beside_the_job` |
| `tests/test_gate_token.py::test_s035_1_without_a_token_file_sessions_get_the_gates_env_unchanged_and_auth_reads_login` | `tests/test_s173_command.py::test_s173_25_only_the_session_is_given_the_credential`, `tests/test_s173_launch.py::test_s173_10_a_session_starts_as_the_last_release_starts_it` |
| `tests/test_gate_token.py::test_s035_2_a_headless_session_gets_the_token_without_its_newline_and_the_scrub` | `tests/test_s173_command.py::test_s173_25_only_the_session_is_given_the_credential`, `tests/test_s173_launch.py::test_s173_10_a_session_starts_as_the_last_release_starts_it` |
| `tests/test_gate_token.py::test_s035_3_an_interactive_launch_runs_claude_bg_with_the_token_and_the_scrub` | `tests/test_s173_command.py::test_s173_25_only_the_session_is_given_the_credential`, `tests/test_s173_launch.py::test_s173_10_a_session_starts_as_the_last_release_starts_it` |
| `tests/test_gate_token.py::test_s035_4_no_launch_argument_holds_any_8_characters_of_the_token` | `tests/test_gate_token.py::test_s035_4_no_launch_argument_holds_any_8_characters_of_the_token` |
| `tests/test_gate_token.py::test_s035_5_a_file_with_a_group_or_other_bit_exits_2_unopened_starting_and_stopping_none` | `tests/test_s173_tick_opening.py::test_a_refused_credential_file_ends_the_tick_before_the_sessions` |
| `tests/test_gate_token.py::test_s035_5_mode_400_is_accepted` | `tests/test_gate_token.py::test_s035_5_mode_400_is_accepted` |
| `tests/test_gate_token.py::test_s035_6_an_empty_or_blank_file_exits_2_naming_the_path` | `tests/test_s173_tick_opening.py::test_a_refused_credential_file_ends_the_tick_before_the_sessions` |
| `tests/test_gate_token.py::test_s035_7_a_malformed_token_exits_2_naming_the_rule_and_none_of_its_bytes` | `tests/test_s173_tick_opening.py::test_a_refused_credential_file_ends_the_tick_before_the_sessions` |
| `tests/test_gate_token.py::test_s035_8_a_folder_or_a_file_of_another_user_exits_2_naming_the_path` | `tests/test_s173_tick_opening.py::test_a_refused_credential_file_ends_the_tick_before_the_sessions` |
| `tests/test_gate_token.py::test_s035_8_a_file_its_owner_cant_read_exits_2_rather_than_crashing` | `tests/test_s173_tick_opening.py::test_a_refused_credential_file_ends_the_tick_before_the_sessions` |
| `tests/test_gate_token.py::test_s035_9_claude_token_reads_that_file_and_a_missing_one_never_falls_back` | `tests/test_s173_tick_opening.py::test_a_refused_credential_file_ends_the_tick_before_the_sessions` |
| `tests/test_gate_token.py::test_s035_10_launchd_writes_the_flag_and_path_never_the_token` | `tests/test_gate_token.py::test_s035_10_launchd_writes_the_flag_and_path_never_the_token` |
| `tests/test_gate_token.py::test_s035_10_s100_9_launchd_names_a_symlinked_token_and_keys_by_the_link_not_its_target` | `tests/test_gate_token.py::test_s035_10_s100_9_launchd_names_a_symlinked_token_and_keys_by_the_link_not_its_target` |
| `tests/test_gate_token.py::test_s035_11_claude_agents_stop_plugin_and_the_hooks_self_test_run_without_the_token` | `tests/test_s173_command.py::test_s173_25_only_the_session_is_given_the_credential` |
| `tests/test_gate_token.py::test_s035_12_the_preflight_runs_with_the_token_and_refuses_another_method` | `tests/test_s173_tick_deciding.py::test_a_check_that_fails_stops_the_launch_pauses_the_host_and_leaves_the_change_unread` |
| `tests/test_gate_token.py::test_s035_12_the_preflight_passes_on_the_environment_token` | `tests/test_gate_token.py::test_s035_12_the_preflight_passes_on_the_environment_token` |
| `tests/test_gate_token.py::test_s035_13_a_dead_session_with_an_auth_failure_names_the_token_fix` | `tests/test_s173_tick_settling.py::test_a_dead_sessions_end_names_the_credential_file_the_gate_uses` |
| `tests/test_gate_token.py::test_s035_14_a_tick_with_a_sentinel_token_writes_none_of_it_anywhere` | `tests/test_s173_command.py::test_s173_25_no_part_of_the_credential_is_written_or_printed` |
| `tests/test_gate_token.py::test_s035_15_status_names_the_kind_or_the_refusal_never_the_token` | `tests/test_gate_token.py::test_s035_15_status_names_the_kind_or_the_refusal_never_the_token` |
| `tests/test_gate_token.py::test_s035_15_status_reads_the_token_file_the_launchd_job_names` | `tests/test_gate_token.py::test_s035_15_status_reads_the_token_file_the_launchd_job_names` |
| `tests/test_gate_token.py::test_s035_16_doctor_reports_the_kind_the_refusal_the_login_and_an_old_token` | `tests/test_gate_token.py::test_s035_16_doctor_reports_the_kind_the_refusal_the_login_and_an_old_token` |
| `tests/test_gate_token.py::test_s035_16_doctor_runs_the_token_check_with_agents_and_skips_the_preflight_on_a_refusal` | `tests/test_gate_token.py::test_s035_16_doctor_runs_the_token_check_with_agents_and_skips_the_preflight_on_a_refusal` |
| `tests/test_gate_token.py::test_1725_the_token_row_names_its_fingerprint_date_and_expiry_and_fails_past_a_year` | `tests/test_gate_token.py::test_1725_the_token_row_names_its_fingerprint_date_and_expiry_and_fails_past_a_year` |
| `tests/test_gate_token.py::test_1725_a_new_token_names_another_fingerprint_and_the_old_ones_pause_reads_stale` | `tests/test_gate_token.py::test_1725_a_new_token_names_another_fingerprint_and_the_old_ones_pause_reads_stale` |
| `tests/test_gate_token.py::test_s035_17_the_docs_and_the_setup_skill_name_the_token_steps` | `tests/test_gate_token.py::test_s035_17_the_docs_and_the_setup_skill_name_the_token_steps` |
| `tests/test_gate_token.py::test_s035_18_a_token_file_drops_the_api_key_and_auth_token_from_sessions_and_the_preflight` | `tests/test_s173_command.py::test_s173_25_only_the_session_is_given_the_credential`, `tests/test_s173_launch.py::test_s173_10_a_session_starts_as_the_last_release_starts_it` |
| `tests/test_gate_upgrades.py::test_s047_1_a_sweep_opens_the_upgrade_issue_as_the_app_before_its_own_read` | `tests/test_s173_run_whole.py::test_the_upgrade_is_proposed_before_the_sweep_reads_so_its_rows_see_the_issue` |
| `tests/test_gate_upgrades.py::test_s047_2_the_sweep_reads_the_config_at_the_default_branchs_head` | `tests/test_gate_upgrades.py::test_s047_2_the_sweep_reads_the_config_at_the_default_branchs_head` |
| `tests/test_gate_upgrades.py::test_s047_2_a_default_branch_without_a_config_proposes_nothing_and_says_why` | `tests/test_gate_upgrades.py::test_s047_2_a_default_branch_without_a_config_proposes_nothing_and_says_why` |
| `tests/test_gate_upgrades.py::test_s047_3_under_observe_the_sweep_opens_nothing_and_closes_a_decided_upgrades_issue` | `tests/test_s173_tick_due_writes.py::test_under_observe_a_proposal_closes_what_is_settled_and_opens_none` |
| `tests/test_gate_upgrades.py::test_s047_4_without_app_id_the_sweep_writes_nothing_and_status_lists_the_apply_command` | `tests/test_s173_tick_due_writes.py::test_without_an_app_a_proposal_reads_nothing_and_says_so` |
| `tests/test_gate_upgrades.py::test_s047_4_status_reads_the_pending_upgrade_from_the_checkout` | `tests/test_gate_upgrades.py::test_s047_4_status_reads_the_pending_upgrade_from_the_config` |
| `tests/test_gate_upgrades.py::test_s047_21_a_tick_with_the_same_version_and_config_runs_no_proposal` | `tests/test_s173_tick_due_writes.py::test_at_the_same_version_and_config_neither_runs_a_sweep_or_not` |
| `tests/test_gate_upgrades.py::test_s047_6_the_sweep_updates_the_release_workflows_issue_and_opens_no_second` | `tests/test_s173_tick_due_writes.py::test_a_proposal_updates_the_release_jobs_issue_and_opens_no_second` |
| `tests/test_gate_upgrades.py::test_s047_9_a_failed_proposal_changes_no_walk_or_launch_and_is_recorded` | `tests/test_s173_tick_due_writes.py::test_a_refused_proposal_is_its_own_error_which_the_gates_check_shows_with_the_fix` |
| `tests/test_gate_upgrades.py::test_s047_9_a_gate_check_reads_an_older_sweep_json_and_refuses_a_malformed_one` | `tests/test_gate_upgrades.py::test_s047_9_a_gate_check_reads_an_older_sweep_json_and_refuses_a_malformed_one` |
| `tests/test_gate_upgrades.py::test_s047_9_sweep_json_keeps_the_proposals_through_a_round_trip` | `tests/test_gate_upgrades.py::test_s047_9_sweep_json_keeps_the_proposals_through_a_round_trip` |
| `tests/test_gate_upgrades.py::test_s047_10_the_swept_ticks_decision_line_names_the_outcome` | `tests/test_s173_gate_text.py::test_the_first_line_says_its_parts_in_the_order_its_readers_know` |
| `tests/test_gate_upgrades.py::test_s047_10_a_dry_run_writes_no_issue_and_says_what_it_would_propose` | `tests/test_s173_tick_due_writes.py::test_a_dry_run_names_what_it_would_propose_and_writes_as_nobody` |
| `tests/test_gate_wait_rows.py::test_s089_13_the_watch_names_the_credential_as_the_gate_does` | `tests/test_gate_wait_rows.py::test_s089_13_the_watch_names_the_credential_as_the_gate_does` |
| `tests/test_gate_wait_rows.py::test_s089_13_a_limit_pause_is_one_gate_paused_row_with_its_end` | `tests/test_gate_wait_rows.py::test_s089_13_a_limit_pause_is_one_gate_paused_row_with_its_end` |
| `tests/test_gate_wait_rows.py::test_s089_13_an_auth_pause_waits_for_a_new_token_or_a_login_with_its_fix` | `tests/test_gate_wait_rows.py::test_s089_13_an_auth_pause_waits_for_a_new_token_or_a_login_with_its_fix` |
| `tests/test_gate_wait_rows.py::test_s089_13_a_lifted_pause_or_another_credentials_gives_no_row` | `tests/test_gate_wait_rows.py::test_s089_13_a_lifted_pause_or_another_credentials_gives_no_row` |
| `tests/test_gate_wait_rows.py::test_s089_13_a_pause_file_shipmill_doesnt_write_is_refused` | `tests/test_gate_wait_rows.py::test_s089_13_a_pause_file_shipmill_doesnt_write_is_refused` |
| `tests/test_gate_wait_rows.py::test_s089_13_each_hand_in_backoff_is_a_gate_retry_row_soonest_first` | `tests/test_gate_wait_rows.py::test_s089_13_each_hand_in_backoff_is_a_gate_retry_row_soonest_first` |
| `tests/test_gate_wait_rows.py::test_s089_13_shipmill_status_prints_both_rows_with_the_pauses_fix` | `tests/test_gate_wait_rows.py::test_s089_13_shipmill_status_prints_both_rows_with_the_pauses_fix` |
| `tests/test_gate_wait_rows.py::test_s089_13_an_auth_pause_waits_on_you_in_shipmill_status` | `tests/test_gate_wait_rows.py::test_s089_13_an_auth_pause_waits_on_you_in_shipmill_status` |
| `tests/test_gate_wait_rows.py::test_s089_13_an_unreadable_token_file_gives_no_row_not_a_crash` | `tests/test_gate_wait_rows.py::test_s089_13_an_unreadable_token_file_gives_no_row_not_a_crash` |
| `tests/test_gate_wait_rows.py::test_s089_13_a_token_file_the_gate_refuses_gives_no_row_not_the_logins` | `tests/test_gate_wait_rows.py::test_s089_13_a_token_file_the_gate_refuses_gives_no_row_not_the_logins` |
| `tests/test_gate_wait_rows.py::test_s089_13_a_gate_json_shipmill_doesnt_write_is_refused` | `tests/test_gate_wait_rows.py::test_s089_13_a_gate_json_shipmill_doesnt_write_is_refused` |
| `tests/test_gate_wait_rows.py::test_s089_13_the_watch_reads_the_pause_where_the_launchd_gate_writes_it` | `tests/test_gate_wait_rows.py::test_s089_13_the_watch_reads_the_pause_where_the_launchd_gate_writes_it` |
| `tests/test_gate_waits_on_maintainer.py::test_2602_a_walk_whose_pull_requests_wait_on_a_decision_reads_as_a_quiet_tick` | `tests/test_s173_tick_deciding.py::test_a_walk_whose_every_hand_waits_on_the_maintainer_says_so`, `tests/test_factory_only_gate.py::test_2602_a_walk_whose_every_hand_waits_on_the_maintainer_reads_as_a_quiet_tick` |
| `tests/test_gate_waits_on_maintainer.py::test_2602_a_pull_request_labelled_needs_decision_holds_on_the_maintainer` | `tests/test_s173_tick_deciding.py::test_a_walk_whose_every_hand_waits_on_the_maintainer_says_so` |
| `tests/test_gate_waits_on_maintainer.py::test_2602_a_merge_only_the_maintainer_makes_holds_on_the_maintainer` | `tests/test_s173_tick_deciding.py::test_a_walk_whose_every_hand_waits_on_the_maintainer_says_so` |
| `tests/test_gate_waits_on_maintainer.py::test_2602_a_merge_assigned_to_someone_else_holds_on_nobody` | `tests/test_s173_tick_deciding.py::test_a_walk_whose_every_hand_waits_on_the_maintainer_says_so` |
| `tests/test_gate_waits_on_maintainer.py::test_2602_an_idle_session_on_an_item_that_holds_on_nobody_still_reads_not_ok` | `tests/test_s173_tick_deciding.py::test_a_walk_whose_every_hand_waits_on_the_maintainer_says_so`, `tests/test_factory_only_gate.py::test_2602_a_walk_whose_every_hand_waits_on_the_maintainer_reads_as_a_quiet_tick` |
| `tests/test_gate_waits_on_maintainer.py::test_2602_one_item_that_holds_on_nobody_keeps_the_walk_a_cooldown` | `tests/test_s173_tick_deciding.py::test_a_walk_whose_every_hand_waits_on_the_maintainer_says_so` |
| `tests/test_gate_waits_on_maintainer.py::test_2602_the_idle_line_names_the_newest_hand_of_the_first_item` | `tests/test_s173_tick_deciding.py::test_a_walk_whose_every_hand_waits_on_the_maintainer_says_so` |
| `tests/test_gh_call.py::test_s011_11_a_transient_gh_read_failure_is_run_once_more` | `tests/test_gh_call.py::test_s011_11_a_transient_gh_read_failure_is_run_once_more` |
| `tests/test_gh_call.py::test_s011_11_a_second_transient_failure_ends_with_rerun` | `tests/test_gh_call.py::test_s011_11_a_second_transient_failure_ends_with_rerun` |
| `tests/test_gh_call.py::test_s011_11_an_auth_or_not_found_failure_is_not_retried` | `tests/test_gh_call.py::test_s011_11_an_auth_or_not_found_failure_is_not_retried` |
| `tests/test_gh_call.py::test_s011_11_only_a_gh_read_is_ever_run_twice` | `tests/test_gh_call.py::test_s011_11_only_a_gh_read_is_ever_run_twice` |
| `tests/test_gh_call.py::test_s011_11_a_runner_that_already_reran_is_not_run_again` | `tests/test_gh_call.py::test_s011_11_a_runner_that_already_reran_is_not_run_again` |
| `tests/test_gh_call.py::test_s011_11_gh_found_by_its_path_is_still_gh` | `tests/test_gh_call.py::test_s011_11_gh_found_by_its_path_is_still_gh` |
| `tests/test_gh_call.py::test_2117_each_script_family_runs_a_502_read_once_more` | `tests/test_gh_call.py::test_2117_each_script_family_runs_a_502_read_once_more` |
| `tests/test_gh_call.py::test_2117_the_package_runs_a_502_read_once_more` | `tests/test_gh_call.py::test_2117_the_package_runs_a_502_read_once_more` |
| `tests/test_gh_call.py::test_2117_no_skill_script_runs_gh_but_through_gh_call` | `tests/test_gh_call.py::test_2117_no_skill_script_runs_gh_but_through_gh_call` |
| `tests/test_gh_call.py::test_2117_watch_status_and_every_script_share_one_module` | `tests/test_gh_call.py::test_2117_watch_status_and_every_script_share_one_module` |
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
| `tests/test_item_ref_kind.py::test_s153_1_only_item_ref_declares_a_repo_and_a_number` | `tests/test_item_ref_kind.py::test_s153_1_only_item_ref_declares_a_repo_and_a_number` |
| `tests/test_item_ref_kind.py::test_s153_1_the_other_reference_types_are_gone` | `tests/test_item_ref_kind.py::test_s153_1_the_other_reference_types_are_gone` |
| `tests/test_item_ref_kind.py::test_s153_1_no_enum_but_model_kind_has_a_member_issue` | `tests/test_item_ref_kind.py::test_s153_1_no_enum_but_model_kind_has_a_member_issue` |
| `tests/test_item_ref_kind.py::test_s153_2_no_dataclass_has_a_pull_bool` | `tests/test_item_ref_kind.py::test_s153_2_no_dataclass_has_a_pull_bool` |
| `tests/test_item_ref_kind.py::test_s153_2_the_readers_records_carry_kind` | `tests/test_item_ref_kind.py::test_s153_2_the_readers_records_carry_kind` |
| `tests/test_item_ref_kind.py::test_s153_3_two_spellings_of_one_item_are_one_item_ref` | `tests/test_item_ref_kind.py::test_s153_3_two_spellings_of_one_item_are_one_item_ref` |
| `tests/test_item_ref_kind.py::test_s153_3_parse_reads_a_home_item_and_refuses_the_rest` | `tests/test_item_ref_kind.py::test_s153_3_parse_reads_a_home_item_and_refuses_the_rest` |
| `tests/test_item_ref_kind.py::test_s153_3_a_reference_outside_its_grammar_is_refused_at_construction` | `tests/test_item_ref_kind.py::test_s153_3_a_reference_outside_its_grammar_is_refused_at_construction` |
| `tests/test_item_ref_kind.py::test_s153_3_shown_is_the_number_in_home` | `tests/test_item_ref_kind.py::test_s153_3_shown_is_the_number_in_home` |
| `tests/test_item_ref_kind.py::test_s153_4_the_records_references_are_item_refs` | `tests/test_item_ref_kind.py::test_s153_4_the_records_references_are_item_refs` |
| `tests/test_item_ref_kind.py::test_s153_4_the_walks_waits_on_and_parent_are_item_refs` | `tests/test_item_ref_kind.py::test_s153_4_the_walks_waits_on_and_parent_are_item_refs` |
| `tests/test_item_ref_kind.py::test_s153_4_one_item_under_two_spellings_of_its_repo_is_listed_once` | `tests/test_item_ref_kind.py::test_s153_4_one_item_under_two_spellings_of_its_repo_is_listed_once` |
| `tests/test_item_ref_kind.py::test_s153_4_a_closed_wait_on_no_item_counts_for_nothing_as_on_main` | `tests/test_item_ref_kind.py::test_s153_4_a_closed_wait_on_no_item_counts_for_nothing_as_on_main` |
| `tests/test_item_ref_kind.py::test_s153_4_a_parent_that_is_no_reference_is_refused_with_todays_message` | `tests/test_item_ref_kind.py::test_s153_4_a_parent_that_is_no_reference_is_refused_with_todays_message` |
| `tests/test_item_ref_kind.py::test_s153_8_link_and_unlink_refuse_as_they_did` | `tests/test_s171_link.py::test_s041_17_a_malformed_reference_is_refused_before_any_call` |
| `tests/test_item_ref_kind.py::test_s153_8_link_parses_to_an_item_ref` | `tests/test_s171_link.py::test_s041_17_a_malformed_reference_is_refused_before_any_call` |
| `tests/test_item_ref_kind.py::test_s153_8_the_walk_refuses_a_waits_it_refused_an_underscore_owner_among_them` | `tests/test_item_ref_kind.py::test_s153_8_the_walk_refuses_a_waits_it_refused_an_underscore_owner_among_them` |
| `tests/test_item_ref_kind.py::test_s153_8_the_walk_ignores_a_marker_it_ignored_an_underscore_owner_among_them` | `tests/test_item_ref_kind.py::test_s153_8_the_walk_ignores_a_marker_it_ignored_an_underscore_owner_among_them` |
| `tests/test_item_ref_kind.py::test_s153_8_the_pool_record_and_proposal_ids_are_byte_for_byte_main` | `tests/test_item_ref_kind.py::test_s153_8_the_pool_record_and_proposal_ids_are_byte_for_byte_main` |
| `tests/test_item_ref_kind.py::test_s153_8_the_pool_lowercases_a_reference_as_it_did` | `tests/test_item_ref_kind.py::test_s153_8_the_pool_lowercases_a_reference_as_it_did` |
| `tests/test_item_ref_kind.py::test_s153_8_a_handed_hand_round_trips_its_waits_text` | `tests/test_item_ref_kind.py::test_s153_8_a_handed_hand_round_trips_its_waits_text` |
| `tests/test_item_ref_kind.py::test_s153_1_the_milestone_reads_a_specs_home_issue_in_its_repo` | `tests/test_item_ref_kind.py::test_s153_1_the_milestone_reads_a_specs_home_issue_in_its_repo` |
| `tests/test_item_status_start.py::test_2659_triage_state_lines_give_the_start_record_in_flight_and_the_wip_line` | `tests/test_item_status_start.py::test_2659_triage_state_lines_give_the_start_record_in_flight_and_the_wip_line` |
| `tests/test_label_name.py::test_s151_1_a_label_name_compares_and_hashes_by_its_key_and_prints_its_spelling` | `tests/test_label_name.py::test_s151_1_a_label_name_compares_and_hashes_by_its_key_and_prints_its_spelling` |
| `tests/test_label_name.py::test_s151_1_starts_is_a_prefix_s_group_in_any_case_and_longer_than_it` | `tests/test_label_name.py::test_s151_1_starts_is_a_prefix_s_group_in_any_case_and_longer_than_it` |
| `tests/test_label_name.py::test_s151_1_an_empty_label_name_raises` | `tests/test_label_name.py::test_s151_1_an_empty_label_name_raises` |
| `tests/test_label_name.py::test_s151_2_labels_hold_a_name_by_key_and_keep_github_s_spelling_and_order` | `tests/test_label_name.py::test_s151_2_labels_hold_a_name_by_key_and_keep_github_s_spelling_and_order` |
| `tests/test_label_name.py::test_s151_3_the_registry_declares_no_label_name_and_its_records_hold_the_model_s` | `tests/test_label_name.py::test_s151_3_the_registry_declares_no_label_name_and_its_records_hold_the_model_s` |
| `tests/test_label_name.py::test_s151_3_a_record_s_name_still_keeps_github_s_limit` | `tests/test_label_name.py::test_s151_3_a_record_s_name_still_keeps_github_s_limit` |
| `tests/test_label_name.py::test_s151_3_model_imports_nothing_from_the_registry` | `tests/test_label_name.py::test_s151_3_model_imports_nothing_from_the_registry` |
| `tests/test_label_name.py::test_s151_4_a_pull_request_reads_maintainer_and_ready_in_any_case` | `tests/test_label_name.py::test_s151_4_a_pull_request_reads_maintainer_and_ready_in_any_case` |
| `tests/test_label_name.py::test_s151_4_needs_decision_reads_asked_in_any_case` | `tests/test_label_name.py::test_s151_4_needs_decision_reads_asked_in_any_case` |
| `tests/test_label_name.py::test_s151_5_a_pull_request_labelled_needs_decision_in_any_case_waits_on_an_answer` | `tests/test_label_name.py::test_s151_5_a_pull_request_labelled_needs_decision_in_any_case_waits_on_an_answer` |
| `tests/test_label_name.py::test_s151_5_an_updated_issue_labelled_needs_decision_in_any_case_is_asked` | `tests/test_label_name.py::test_s151_5_an_updated_issue_labelled_needs_decision_in_any_case_is_asked` |
| `tests/test_label_name.py::test_s151_5_the_list_read_s_asked_and_text_waits_read_any_case` | `tests/test_label_name.py::test_s151_5_the_list_read_s_asked_reads_any_case` |
| `tests/test_label_name.py::test_s151_5_the_list_read_holds_github_s_spelling` | `tests/test_label_name.py::test_s151_5_the_list_read_holds_github_s_spelling` |
| `tests/test_label_name.py::test_s151_6_each_item_declaration_holds_its_labels_as_labels` | `tests/test_label_name.py::test_s151_6_each_item_declaration_holds_its_labels_as_labels` |
| `tests/test_label_name.py::test_s151_6_credit_keeps_the_spelling_and_holds_the_lowercase_names` | `tests/test_label_name.py::test_s151_6_credit_keeps_the_spelling_and_holds_the_lowercase_names` |
| `tests/test_label_name.py::test_s151_7_pull_change_labels_stay_a_tuple_of_github_s_spelling` | `tests/test_label_name.py::test_s151_7_pull_change_labels_stay_a_tuple_of_github_s_spelling` |
| `tests/test_label_name.py::test_s151_7_a_merge_as_the_app_of_a_pr_labelled_needs_decision_exits_2` | `tests/test_label_name.py::test_s151_7_a_merge_as_the_app_of_a_pr_labelled_needs_decision_exits_2` |
| `tests/test_label_name.py::test_s151_7_a_merge_as_the_app_of_a_pr_without_it_runs_gh` | `tests/test_label_name.py::test_s151_7_a_merge_as_the_app_of_a_pr_without_it_runs_gh` |
| `tests/test_label_name.py::test_s151_8_a_land_window_holds_and_frees_by_key` | `tests/test_label_name.py::test_s151_8_a_land_window_holds_and_frees_by_key` |
| `tests/test_label_name.py::test_s151_9_the_scan_finds_a_label_s_name_lowered` | `tests/test_label_name.py::test_s151_9_the_scan_finds_a_label_s_name_lowered` |
| `tests/test_label_name.py::test_s151_9_the_scan_passes_what_lowers_no_label` | `tests/test_label_name.py::test_s151_9_the_scan_passes_what_lowers_no_label` |
| `tests/test_label_name.py::test_s151_9_no_module_but_the_model_and_the_runner_s_lowers_a_label_s_name` | `tests/test_label_name.py::test_s151_9_no_module_but_the_model_and_the_runner_s_lowers_a_label_s_name` |
| `tests/test_label_name.py::test_s151_14_the_inventory_names_the_type_closing_the_split` | `tests/test_label_name.py::test_s151_14_the_inventory_names_the_type_closing_the_split` |
| `tests/test_milestone_rollover_status.py::test_s068_7_an_open_milestone_its_tagged_release_shipped_reads_released_with_the_close` | `tests/test_milestone_rollover_status.py::test_s068_7_an_open_milestone_its_tagged_release_shipped_reads_released_with_the_close` |
| `tests/test_milestone_rollover_status.py::test_s068_7_no_released_row_with_open_issues_or_without_a_tag` | `tests/test_milestone_rollover_status.py::test_s068_7_no_released_row_with_open_issues_or_without_a_tag` |
| `tests/test_milestone_rollover_status.py::test_s068_7_and_8_the_fixes_go_through_shipmill_gh_with_app_id_set` | `tests/test_milestone_rollover_status.py::test_s068_7_and_8_the_fixes_go_through_shipmill_gh_with_app_id_set` |
| `tests/test_milestone_rollover_status.py::test_s068_7_shipmill_milestones_prints_the_released_and_missing_rows` | `tests/test_milestone_rollover_status.py::test_s068_7_shipmill_milestones_prints_the_released_and_missing_rows` |
| `tests/test_milestone_rollover_status.py::test_s068_8_no_open_milestone_above_the_newest_stable_tag_reads_missing_with_the_create` | `tests/test_milestone_rollover_status.py::test_s068_8_no_open_milestone_above_the_newest_stable_tag_reads_missing_with_the_create` |
| `tests/test_milestone_rollover_status.py::test_s068_8_no_missing_row_once_a_milestone_above_the_newest_tag_is_open` | `tests/test_milestone_rollover_status.py::test_s068_8_no_missing_row_once_a_milestone_above_the_newest_tag_is_open` |
| `tests/test_milestone_rollover_status.py::test_s068_10_a_milestone_whose_open_issues_are_each_a_hold_reads_waiting_one_reason_per_issue` | `tests/test_milestone_rollover_status.py::test_s068_10_a_milestone_whose_open_issues_are_each_a_hold_reads_waiting_one_reason_per_issue` |
| `tests/test_milestone_rollover_status.py::test_s068_10_a_milestone_with_any_other_open_issue_reads_no_waiting_row` | `tests/test_milestone_rollover_status.py::test_s068_10_a_milestone_with_any_other_open_issue_reads_no_waiting_row` |
| `tests/test_milestone_rollover_status.py::test_s068_10_an_open_pull_request_in_the_milestone_is_not_a_hold` | `tests/test_milestone_rollover_status.py::test_s068_10_an_open_pull_request_in_the_milestone_is_not_a_hold` |
| `tests/test_milestone_rollover_status.py::test_s068_10_the_milestone_read_takes_each_open_issues_title_and_labels` | `tests/test_milestone_rollover_status.py::test_s068_10_the_milestone_read_takes_each_open_issues_title_and_labels` |
| `tests/test_milestone_rollover_status.py::test_s068_10_no_hold_read_for_a_milestone_with_no_open_issue` | `tests/test_milestone_rollover_status.py::test_s068_10_no_hold_read_for_a_milestone_with_no_open_issue` |
| `tests/test_milestone_rollover_watch.py::test_s068_9_the_watch_lists_the_released_and_missing_rows_from_shipmill_milestones` | `tests/test_milestone_rollover_watch.py::test_s068_9_the_watch_lists_the_released_and_missing_rows_from_shipmill_milestones` |
| `tests/test_milestone_rollover_watch.py::test_s068_9_the_close_is_an_action_and_the_create_a_persons_fix_never_an_agents` | `tests/test_milestone_rollover_watch.py::test_s068_9_the_close_is_an_action_and_the_create_a_persons_fix_never_an_agents` |
| `tests/test_milestone_rollover_watch.py::test_s068_9_the_skill_runs_the_close_under_watch_and_never_the_create` | `tests/test_milestone_rollover_watch.py::test_s068_9_the_skill_runs_the_close_under_watch_and_never_the_create` |
| `tests/test_milestone_rollover_watch.py::test_s068_9_status_says_the_close_waits_and_lists_the_create_on_its_milestone_line` | `tests/test_milestone_rollover_watch.py::test_s068_9_status_says_the_close_waits_and_lists_the_create_on_its_milestone_line` |
| `tests/test_milestone_rollover_watch.py::test_s068_9_the_readable_rows_differ_from_the_malformed_ones` | `tests/test_milestone_rollover_watch.py::test_s068_9_the_readable_rows_differ_from_the_malformed_ones` |
| `tests/test_milestone_rollover_watch.py::test_s068_9_a_released_or_missing_row_the_watch_cannot_read_stops_it` | `tests/test_milestone_rollover_watch.py::test_s068_9_a_released_or_missing_row_the_watch_cannot_read_stops_it` |
| `tests/test_milestone_status.py::test_s022_8_a_milestone_whose_goal_isnt_built_reads_waiting_with_its_reasons` | `tests/test_milestone_status.py::test_s022_8_a_milestone_whose_goal_isnt_built_reads_waiting_with_its_reasons` |
| `tests/test_milestone_status.py::test_s022_8_a_fix_after_the_rc_names_the_rc` | `tests/test_milestone_status.py::test_s022_8_a_fix_after_the_rc_names_the_rc` |
| `tests/test_milestone_status.py::test_s022_8_no_row_while_the_milestone_has_open_issues_or_its_goal_is_done` | `tests/test_milestone_status.py::test_s022_8_no_row_while_the_milestone_has_open_issues_or_its_goal_is_done` |
| `tests/test_milestone_status.py::test_s022_8_no_row_and_nothing_read_without_a_milestone_or_a_milestone_lane` | `tests/test_milestone_status.py::test_s022_8_no_row_and_nothing_read_without_a_milestone_or_a_milestone_lane` |
| `tests/test_milestone_status.py::test_a_goal_the_plan_cant_read_is_shown_not_dropped` | `tests/test_milestone_status.py::test_a_goal_the_plan_cant_read_is_shown_not_dropped` |
| `tests/test_milestone_status.py::test_s022_10_an_open_milestone_a_stable_tag_took_reads_overtaken_with_the_next_version` | `tests/test_milestone_status.py::test_s022_10_an_open_milestone_a_stable_tag_took_reads_overtaken_with_the_next_version` |
| `tests/test_milestone_status.py::test_s037_12_the_rename_goes_through_shipmill_gh_only_with_app_id_set` | `tests/test_milestone_status.py::test_s037_12_the_rename_goes_through_shipmill_gh_only_with_app_id_set` |
| `tests/test_milestone_status.py::test_s022_10_the_next_version_is_the_lanes_candidate` | `tests/test_milestone_status.py::test_s022_10_the_next_version_is_the_lanes_candidate` |
| `tests/test_milestone_status.py::test_s022_10_no_row_while_no_stable_tag_took_an_open_milestone` | `tests/test_milestone_status.py::test_s022_10_no_row_while_no_stable_tag_took_an_open_milestone` |
| `tests/test_milestone_status.py::test_s022_10_a_milestone_its_own_release_shipped_is_not_overtaken` | `tests/test_milestone_status.py::test_s022_10_a_milestone_its_own_release_shipped_is_not_overtaken` |
| `tests/test_milestone_status.py::test_s022_10_a_milestone_never_changes_the_bump` | `tests/test_milestone_status.py::test_s022_10_a_milestone_never_changes_the_bump` |
| `tests/test_milestone_status.py::test_s022_10_shipmill_milestones_prints_the_overtaken_row_and_the_watch_reads_it` | `tests/test_milestone_status.py::test_s022_10_shipmill_milestones_prints_the_overtaken_row_and_the_watch_reads_it` |
| `tests/test_milestone_status.py::test_s022_8_the_watch_reads_a_waiting_milestone_from_shipmill_milestones` | `tests/test_milestone_status.py::test_s022_8_the_watch_reads_a_waiting_milestone_from_shipmill_milestones` |
| `tests/test_milestone_status.py::test_s022_8_without_a_milestone_lane_nothing_is_run_or_read` | `tests/test_milestone_status.py::test_s022_8_without_a_milestone_lane_nothing_is_run_or_read` |
| `tests/test_milestone_status.py::test_the_malformed_cases_differ_from_a_readable_report` | `tests/test_milestone_status.py::test_the_malformed_cases_differ_from_a_readable_report` |
| `tests/test_milestone_status.py::test_a_milestones_report_the_watch_cannot_read_stops_it` | `tests/test_milestone_status.py::test_a_milestones_report_the_watch_cannot_read_stops_it` |
| `tests/test_milestone_status.py::test_the_watch_reads_a_milestone_lane` | `tests/test_milestone_status.py::test_the_watch_reads_a_milestone_lane` |
| `tests/test_milestone_status.py::test_the_watch_refuses_a_lanes_table_it_cannot_read` | `tests/test_milestone_status.py::test_the_watch_refuses_a_lanes_table_it_cannot_read` |
| `tests/test_milestone_status.py::test_parse_open_milestones_is_strict` | `tests/test_milestone_status.py::test_parse_open_milestones_is_strict` |
| `tests/test_one_holder_rule.py::test_2485_the_script_s_line_carries_s094_4_s_holder` | `tests/test_one_holder_rule.py::test_2485_the_script_s_line_carries_s094_4_s_holder` |
| `tests/test_one_holder_rule.py::test_2485_a_team_of_the_maintainer_role_holds_it_compared_case_blind` | `tests/test_one_holder_rule.py::test_2485_a_team_of_the_maintainer_role_holds_it_compared_case_blind` |
| `tests/test_one_holder_rule.py::test_2485_without_role_flags_no_maintainer_is_resolved` | `tests/test_one_holder_rule.py::test_2485_without_role_flags_no_maintainer_is_resolved` |
| `tests/test_one_holder_rule.py::test_2485_status_parses_the_script_s_holder` | `tests/test_one_holder_rule.py::test_2485_status_parses_the_script_s_holder` |
| `tests/test_one_holder_rule.py::test_2485_a_holder_no_holder_names_is_refused` | `tests/test_one_holder_rule.py::test_2485_a_holder_no_holder_names_is_refused` |
| `tests/test_one_holder_rule.py::test_2485_a_line_without_a_holder_still_parses` | `tests/test_one_holder_rule.py::test_2485_a_line_without_a_holder_still_parses` |
| `tests/test_parked_reports.py::test_s092_14_the_gate_idle_rows_three_endings` | `tests/test_parked_reports.py::test_s092_14_the_gate_idle_rows_three_endings` |
| `tests/test_parked_reports.py::test_s092_14_the_time_it_is_handed_again_is_idle_days_after_the_hand_in_utc` | `tests/test_parked_reports.py::test_s092_14_the_time_it_is_handed_again_is_idle_days_after_the_hand_in_utc` |
| `tests/test_parked_reports.py::test_s092_14_with_idle_days_0_and_no_waits_the_row_reads_as_s061_20_says` | `tests/test_parked_reports.py::test_s092_14_with_idle_days_0_and_no_waits_the_row_reads_as_s061_20_says` |
| `tests/test_parked_reports.py::test_s092_14_the_watch_reads_agents_idle_days` | `tests/test_parked_reports.py::test_s092_14_the_watch_reads_agents_idle_days` |
| `tests/test_parked_reports.py::test_1659_triage_state_prints_the_day_a_triaged_line_goes_back` | `tests/test_parked_reports.py::test_1659_triage_state_prints_the_day_a_triaged_line_goes_back` |
| `tests/test_parked_reports.py::test_1659_a_parked_triage_state_doesnt_write_is_refused` | `tests/test_parked_reports.py::test_1659_a_parked_triage_state_doesnt_write_is_refused` |
| `tests/test_parked_reports.py::test_1659_the_triage_read_passes_parked_days_when_not_0` | struck: `read_issues`' parked days served `queue`, dropped by D-205; status passes none, as before |
| `tests/test_parked_reports.py::test_s092_16_the_docs_say_what_spec_092s_docs_list_says` | `tests/test_parked_reports.py::test_s092_16_the_docs_say_what_spec_092s_docs_list_says` |
| `tests/test_path_cli.py::test_s031_25_version_prints_the_package_version_without_a_repo_command_or_config` | `tests/test_path_cli.py::test_s031_25_version_prints_the_package_version_without_a_repo_command_or_config` |
| `tests/test_path_cli.py::test_s031_26_an_older_shipmill_on_path_is_a_row_with_uvs_upgrade` | `tests/test_path_cli.py::test_s031_26_an_older_shipmill_on_path_is_a_row_with_uvs_upgrade` |
| `tests/test_path_cli.py::test_s031_26_a_newer_shipmill_on_path_names_the_loaded_installs_update` | `tests/test_path_cli.py::test_s031_26_a_newer_shipmill_on_path_names_the_loaded_installs_update` |
| `tests/test_path_cli.py::test_s031_26_the_same_version_gives_no_row_and_versions_compare_as_numbers` | `tests/test_path_cli.py::test_s031_26_the_same_version_gives_no_row_and_versions_compare_as_numbers` |
| `tests/test_path_cli.py::test_s031_26_a_folder_whose_shipmill_resolves_into_the_running_environment_is_skipped` | `tests/test_path_cli.py::test_s031_26_a_folder_whose_shipmill_resolves_into_the_running_environment_is_skipped` |
| `tests/test_path_cli.py::test_s031_26_a_relative_path_entry_never_runs_a_shipmill_from_the_working_folder` | `tests/test_path_cli.py::test_s031_26_a_relative_path_entry_never_runs_a_shipmill_from_the_working_folder` |
| `tests/test_path_cli.py::test_s031_26_another_uvx_runs_environment_is_skipped_and_a_tool_install_is_not` | `tests/test_path_cli.py::test_s031_26_another_uvx_runs_environment_is_skipped_and_a_tool_install_is_not` |
| `tests/test_path_cli.py::test_s031_26_the_environment_is_the_interpreters_and_the_one_holding_the_script` | `tests/test_path_cli.py::test_s031_26_the_environment_is_the_interpreters_and_the_one_holding_the_script` |
| `tests/test_path_cli.py::test_s031_26_version_runs_with_path_and_home_only` | `tests/test_path_cli.py::test_s031_26_version_runs_with_path_and_home_only` |
| `tests/test_path_cli.py::test_s031_29_a_shipmill_that_never_answers_is_a_row_never_a_stop` | `tests/test_path_cli.py::test_s031_29_a_shipmill_that_never_answers_is_a_row_never_a_stop` |
| `tests/test_path_cli.py::test_s031_27_a_shipmill_from_before_version_is_a_row_naming_it` | `tests/test_path_cli.py::test_s031_27_a_shipmill_from_before_version_is_a_row_naming_it` |
| `tests/test_path_cli.py::test_s031_27_an_exit_0_that_isnt_a_version_is_a_row_naming_the_path_and_output` | `tests/test_path_cli.py::test_s031_27_an_exit_0_that_isnt_a_version_is_a_row_naming_the_path_and_output` |
| `tests/test_path_cli.py::test_s031_27_the_output_shown_is_one_bounded_line_never_interpreted` | `tests/test_path_cli.py::test_s031_27_the_output_shown_is_one_bounded_line_never_interpreted` |
| `tests/test_path_cli.py::test_s031_28_no_shipmill_on_path_or_no_loaded_install_gives_no_row` | `tests/test_path_cli.py::test_s031_28_no_shipmill_on_path_or_no_loaded_install_gives_no_row` |
| `tests/test_path_cli.py::test_s031_29_doctor_warns_naming_the_path_both_versions_and_the_fix_and_exits_0` | `tests/test_path_cli.py::test_s031_29_doctor_warns_naming_the_path_both_versions_and_the_fix_and_exits_0` |
| `tests/test_path_cli.py::test_s031_29_status_waits_on_you_and_names_uvs_upgrade_once` | `tests/test_path_cli.py::test_s031_29_status_waits_on_you_and_names_uvs_upgrade_once` |
| `tests/test_path_cli.py::test_s031_29_no_gate_holds_a_session_on_the_row` | `tests/test_path_cli.py::test_s031_29_no_gate_holds_a_session_on_the_row` |
| `tests/test_person_reads_budget.py::test_2801_an_app_read_command_runs_gh_through_the_report_budget` | `tests/test_person_reads_budget.py::test_2801_an_app_read_command_runs_gh_through_the_report_budget` |
| `tests/test_person_reads_budget.py::test_2801_no_gh_on_path_runs_the_reads_without_a_shim` | `tests/test_person_reads_budget.py::test_2801_no_gh_on_path_runs_the_reads_without_a_shim` |
| `tests/test_person_reads_budget.py::test_2801_the_report_shim_stops_at_its_reserve_where_a_tick_read_still_runs` | `tests/test_person_reads_budget.py::test_2801_the_report_shim_stops_at_its_reserve_where_a_tick_read_still_runs` |
| `tests/test_pr_waits_readers.py::test_s137_5_a_pull_request_waiting_on_an_open_pull_request_is_parked_as_waits_on` | `tests/test_pr_waits_readers.py::test_s137_5_a_pull_request_waiting_on_an_open_pull_request_is_parked_as_waits_on` |
| `tests/test_pr_waits_readers.py::test_s137_5_once_that_pull_request_merges_or_closes_it_is_in_prs_open` | `tests/test_pr_waits_readers.py::test_s137_5_once_that_pull_request_merges_or_closes_it_is_in_prs_open` |
| `tests/test_pr_waits_readers.py::test_s137_6_the_query_reads_closed_at_beside_updated_at_for_an_issue_and_a_pull_request` | `tests/test_pr_waits_readers.py::test_s137_6_the_query_reads_closed_at_beside_updated_at_for_an_issue_and_a_pull_request` |
| `tests/test_pr_waits_readers.py::test_s137_6_each_items_closed_at_is_read_with_no_query_added` | `tests/test_pr_waits_readers.py::test_s137_6_each_items_closed_at_is_read_with_no_query_added` |
| `tests/test_pr_waits_readers.py::test_s137_6_a_closed_item_without_its_closed_at_is_refused` | `tests/test_pr_waits_readers.py::test_s137_6_a_closed_item_without_its_closed_at_is_refused` |
| `tests/test_pr_waits_readers.py::test_s137_6_an_open_item_carries_no_closed_at` | `tests/test_pr_waits_readers.py::test_s137_6_an_open_item_carries_no_closed_at` |
| `tests/test_pr_waits_readers.py::test_s137_6_the_gates_read_stays_one_gh_api_graphql_call` | `tests/test_pr_waits_readers.py::test_s137_6_the_gates_read_stays_one_gh_api_graphql_call` |
| `tests/test_pr_waits_wake.py::test_s137_7_a_hand_within_retry_hours_ends_once_every_waited_item_closed_after_it` | `tests/test_s173_tick_hands.py::test_a_pull_request_is_free_once_all_it_depends_on_closed_after_its_hand` |
| `tests/test_pr_waits_wake.py::test_s137_7_a_hand_whose_lines_still_name_an_item_not_read_closed_holds` | `tests/test_s173_tick_hands.py::test_a_pull_request_is_free_once_all_it_depends_on_closed_after_its_hand` |
| `tests/test_pr_waits_wake.py::test_s137_7_cleared_pulls_reads_the_latest_close_of_open_non_draft_pull_requests_lines` | `tests/test_pr_waits_wake.py::test_s137_7_cleared_pulls_reads_the_latest_close_of_open_non_draft_pull_requests_lines` |
| `tests/test_pr_waits_wake.py::test_s137_8_a_hand_past_retry_hours_reading_idle_is_handed_once_its_items_closed_after_it` | `tests/test_s173_tick_hands.py::test_a_pull_request_is_free_once_all_it_depends_on_closed_after_its_hand` |
| `tests/test_pr_waits_wake.py::test_s137_8_without_that_close_the_same_subject_reads_idle` | `tests/test_s173_tick_hands.py::test_a_pull_request_is_free_once_all_it_depends_on_closed_after_its_hand` |
| `tests/test_pr_waits_wake.py::test_s137_9_items_closed_before_the_hand_change_nothing` | `tests/test_s173_tick_hands.py::test_a_pull_request_is_free_once_all_it_depends_on_closed_after_its_hand` |
| `tests/test_pr_waits_wake.py::test_s137_10_a_new_head_whose_checks_finished_after_an_ok_end_is_handed` | `tests/test_s173_tick_hands.py::test_a_push_is_reviewed_once_its_checks_finished_after_an_ok_end` |
| `tests/test_pr_waits_wake.py::test_s137_10_the_tick_recording_its_ok_end_is_a_change_once` | `tests/test_pr_waits_wake.py::test_s137_10_the_tick_recording_its_ok_end_is_a_change_once` |
| `tests/test_pr_waits_wake.py::test_s137_11_a_new_head_whose_checks_run_holds_and_the_line_names_it` | `tests/test_s173_tick_hands.py::test_a_push_is_reviewed_once_its_checks_finished_after_an_ok_end` |
| `tests/test_pr_waits_wake.py::test_s137_12_a_session_running_or_not_ended_ok_is_not_handed_by_its_new_head` | `tests/test_s173_tick_hands.py::test_a_push_is_reviewed_once_its_checks_finished_after_an_ok_end` |
| `tests/test_pr_waits_wake.py::test_s137_12_a_live_sessions_subject_is_not_handed_by_its_new_head` | `tests/test_pr_waits_wake.py::test_s137_12_a_live_sessions_subject_is_not_handed_by_its_new_head` |
| `tests/test_pr_waits_wake.py::test_s137_13_a_hand_with_its_head_and_no_item_closed_after_it_holds_then_reads_idle` | `tests/test_s173_tick_hands.py::test_a_push_is_reviewed_once_its_checks_finished_after_an_ok_end` |
| `tests/test_pr_waits_wake.py::test_s137_14_handed_json_gains_no_key_or_field` | `tests/test_s173_tick_launching.py::test_s173_23_a_pull_requests_hand_keeps_the_head_it_was_handed_at` |
| `tests/test_pr_waits_wake.py::test_s137_14_link_and_unlink_write_no_label_on_a_pull_request` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]`, `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_product_intake_skill_plan_hold.py::test_s098_14_product_intake_gives_the_hold_answer_and_never_acts_on_a_held_plan` | `tests/test_product_intake_skill_plan_hold.py::test_s098_14_product_intake_gives_the_hold_answer_and_never_acts_on_a_held_plan` |
| `tests/test_product_intake_skill_plan_hold.py::test_s098_14_the_plans_triage_line_names_the_hold_answer` | `tests/test_product_intake_skill_plan_hold.py::test_s098_14_the_plans_triage_line_names_the_hold_answer` |
| `tests/test_product_intake_skill_plan_hold.py::test_s098_14_the_fleet_section_says_a_held_plan_is_no_plan_row` | `tests/test_product_intake_skill_plan_hold.py::test_s098_14_the_fleet_section_says_a_held_plan_is_no_plan_row` |
| `tests/test_product_intake_skill_plan_hold.py::test_s098_16_the_skill_lists_the_held_states` | `tests/test_product_intake_skill_plan_hold.py::test_s098_16_the_skill_lists_the_held_states` |
| `tests/test_product_intake_skill_plan_hold.py::test_s098_16_the_skill_gives_the_recheck_step` | `tests/test_product_intake_skill_plan_hold.py::test_s098_16_the_skill_gives_the_recheck_step` |
| `tests/test_project_started_reads.py::test_s106_30_a_head_with_no_parts_reads_closing_once_its_part_of_pr_merged` | `tests/test_project_started_reads.py::test_s106_30_a_head_with_no_parts_reads_closing_once_its_part_of_pr_merged` |
| `tests/test_project_started_reads.py::test_s106_30_a_head_with_parts_closes_once_they_closed_and_no_pr_of_its_is_open` | `tests/test_project_started_reads.py::test_s106_30_a_head_with_parts_closes_once_they_closed_and_no_pr_of_its_is_open` |
| `tests/test_project_started_reads.py::test_s106_30_a_reverted_pr_is_no_done_work_while_its_revert_stands` | `tests/test_project_started_reads.py::test_s106_30_a_reverted_pr_is_no_done_work_while_its_revert_stands` |
| `tests/test_project_started_reads.py::test_s106_30_a_head_read_without_its_prs_or_with_more_than_a_page` | `tests/test_project_started_reads.py::test_s106_30_a_head_read_without_its_prs_or_with_more_than_a_page` |
| `tests/test_project_started_reads.py::test_s106_30_a_done_head_of_another_repo_counts_nothing` | `tests/test_project_started_reads.py::test_s106_30_a_done_head_of_another_repo_counts_nothing` |
| `tests/test_project_started_reads.py::test_s106_30_a_pr_linked_to_the_head_moves_its_tree` | `tests/test_project_started_reads.py::test_s106_30_a_pr_linked_to_the_head_moves_its_tree` |
| `tests/test_project_started_reads.py::test_s106_30_the_walk_never_holds_a_started_head_on_its_check` | `tests/test_project_started_reads.py::test_s106_30_the_walk_never_holds_a_started_head_on_its_check` |
| `tests/test_project_started_reads.py::test_s106_30_a_held_head_another_repos_check_or_no_project_reads_as_before` | `tests/test_project_started_reads.py::test_s106_30_a_held_head_another_repos_check_or_no_project_reads_as_before` |
| `tests/test_project_started_reads.py::test_s106_30_the_check_issue_waits_on_the_heads_work_not_the_head_on_it` | `tests/test_project_started_reads.py::test_s106_30_the_check_issue_waits_on_the_heads_work_not_the_head_on_it` |
| `tests/test_project_started_reads.py::test_s106_30_a_done_projects_head_waits_on_its_check` | `tests/test_project_started_reads.py::test_s106_30_a_done_projects_head_waits_on_its_check` |
| `tests/test_pypi_window.py::test_only_uvs_no_version_error_for_the_pinned_release_reads_as_unserved` | `tests/test_pypi_window.py::test_only_uvs_no_version_error_for_the_pinned_release_reads_as_unserved` |
| `tests/test_pypi_window.py::test_the_pinned_cli_retries_once_with_the_index_refreshed` | `tests/test_pypi_window.py::test_the_pinned_cli_retries_once_with_the_index_refreshed` |
| `tests/test_pypi_window.py::test_any_other_uvx_failure_is_not_retried` | `tests/test_pypi_window.py::test_any_other_uvx_failure_is_not_retried` |
| `tests/test_pypi_window.py::test_a_second_no_version_raises_the_wait_and_any_other_failure_stops_the_watch` | `tests/test_pypi_window.py::test_a_second_no_version_raises_the_wait_and_any_other_failure_stops_the_watch` |
| `tests/test_pypi_window.py::test_the_row_waits_on_pypi_with_the_publish_fix_and_starts_nothing` | `tests/test_pypi_window.py::test_the_row_waits_on_pypi_with_the_publish_fix_and_starts_nothing` |
| `tests/test_pypi_window.py::test_the_waits_of_one_pass_merge_into_one_row_per_version` | `tests/test_pypi_window.py::test_the_waits_of_one_pass_merge_into_one_row_per_version` |
| `tests/test_pypi_window.py::test_status_reads_the_row_under_other_with_its_fix_and_no_verdict` | `tests/test_pypi_window.py::test_status_reads_the_row_under_other_with_its_fix_and_no_verdict` |
| `tests/test_pypi_window.py::test_a_plan_pypi_doesnt_serve_yet_is_the_row_in_place_of_the_plan` | `tests/test_pypi_window.py::test_a_plan_pypi_doesnt_serve_yet_is_the_row_in_place_of_the_plan` |
| `tests/test_pypi_window.py::test_a_plan_the_refreshed_index_lists_reads_its_release` | `tests/test_pypi_window.py::test_a_plan_the_refreshed_index_lists_reads_its_release` |
| `tests/test_pypi_window.py::test_a_plan_failing_on_anything_else_still_stops_the_watch` | `tests/test_pypi_window.py::test_a_plan_failing_on_anything_else_still_stops_the_watch` |
| `tests/test_pypi_window.py::test_milestones_pypi_doesnt_serve_are_the_row` | `tests/test_pypi_window.py::test_milestones_pypi_doesnt_serve_are_the_row` |
| `tests/test_pypi_window.py::test_plans_whose_read_pypi_doesnt_serve_raises_the_wait` | `tests/test_pypi_window.py::test_plans_whose_read_pypi_doesnt_serve_raises_the_wait` |
| `tests/test_pypi_window.py::test_upstream_reports_pypi_doesnt_serve_are_the_row_not_unreadable` | `tests/test_pypi_window.py::test_upstream_reports_pypi_doesnt_serve_are_the_row_not_unreadable` |
| `tests/test_pypi_window.py::test_the_intake_and_upstream_scripts_retry_the_pinned_cli_once` | `tests/test_pypi_window.py::test_the_intake_and_upstream_scripts_retry_the_pinned_cli_once` |
| `tests/test_pypi_window.py::test_a_job_on_v0_owes_its_rewrite_while_its_cli_is_current` | `tests/test_pypi_window.py::test_a_job_on_v0_owes_its_rewrite_while_its_cli_is_current` |
| `tests/test_pypi_window.py::test_a_job_on_latest_or_a_pinned_tool_owes_nothing_while_current` | `tests/test_pypi_window.py::test_a_job_on_latest_or_a_pinned_tool_owes_nothing_while_current` |
| `tests/test_pypi_window.py::test_a_tool_install_keeps_uv_tool_upgrade` | `tests/test_pypi_window.py::test_a_tool_install_keeps_uv_tool_upgrade` |
| `tests/test_pypi_window.py::test_doctor_warns_on_a_job_on_v0_with_its_rewrite` | `tests/test_pypi_window.py::test_doctor_warns_on_a_job_on_v0_with_its_rewrite` |
| `tests/test_questions_limit.py::test_s120_2_at_the_limit_the_walk_hands_no_build_row` | `tests/test_s173_tick_hands.py::test_at_the_questions_limit_no_build_row_is_handed_an_expedite_one_neither` |
| `tests/test_questions_limit.py::test_s120_2_an_expedite_build_row_is_held_too` | `tests/test_s173_tick_hands.py::test_at_the_questions_limit_no_build_row_is_handed_an_expedite_one_neither` |
| `tests/test_questions_limit.py::test_s120_2_below_the_limit_a_build_row_is_handed_as_before` | `tests/test_s173_tick_launching.py::test_s173_23_below_the_questions_limit_build_work_starts_and_the_prompt_says_nothing` |
| `tests/test_questions_limit.py::test_s120_2_a_held_build_row_is_not_recorded_as_handed` | `tests/test_s173_tick_hands.py::test_at_the_questions_limit_no_build_row_is_handed_an_expedite_one_neither` |
| `tests/test_questions_limit.py::test_s120_2_a_held_subjects_due_idle_hand_is_no_change_on_every_tick` | `tests/test_s173_tick_hands.py::test_an_idle_hand_the_limit_holds_drops_once_it_is_due` |
| `tests/test_questions_limit.py::test_s120_2_a_held_subjects_idle_hand_not_yet_due_keeps_its_mark` | `tests/test_s173_tick_hands.py::test_an_idle_hand_the_limit_holds_drops_once_it_is_due` |
| `tests/test_questions_limit.py::test_s120_3_at_the_limit_landing_answers_and_triage_go_on` | `tests/test_s173_tick_launching.py::test_s173_23_at_the_questions_limit_landing_answers_and_triage_start` |
| `tests/test_questions_limit.py::test_s120_4_the_quiet_line_says_what_the_limit_holds_and_how_many_answers_free_it` | `tests/test_s173_tick_hands.py::test_at_the_questions_limit_no_build_row_is_handed_an_expedite_one_neither` |
| `tests/test_questions_limit.py::test_s120_4_a_launch_at_the_limit_says_it_too` | `tests/test_s173_tick_hands.py::test_at_the_questions_limit_no_build_row_is_handed_an_expedite_one_neither` |
| `tests/test_questions_limit.py::test_s120_4_an_unchanged_tick_at_the_limit_says_it_too` | `tests/test_s173_tick_hands.py::test_at_the_questions_limit_no_build_row_is_handed_an_expedite_one_neither`, `tests/test_s173_tick_walking.py::test_a_tick_with_no_change_repeats_the_questions_limit_the_config_still_sets` |
| `tests/test_questions_limit.py::test_s120_4_the_line_counts_what_waits_and_names_the_held_issues` | `tests/test_questions_limit.py::test_s120_4_the_line_counts_what_waits_and_names_the_held_issues` |
| `tests/test_questions_limit.py::test_s120_4_a_limit_that_is_not_reached_is_no_questions_limit` | `tests/test_questions_limit.py::test_s120_4_a_limit_that_is_not_reached_is_no_questions_limit` |
| `tests/test_questions_limit.py::test_s120_5_without_the_key_the_tick_is_as_it_was` | `tests/test_s173_tick_launching.py::test_s173_23_below_the_questions_limit_build_work_starts_and_the_prompt_says_nothing` |
| `tests/test_questions_limit.py::test_s120_5_without_the_key_status_is_as_it_was` | `tests/test_questions_limit.py::test_s120_5_without_the_key_status_is_as_it_was` |
| `tests/test_questions_limit.py::test_s120_6_json_carries_the_limit_only_when_it_is_reached` | `tests/test_s173_gate_text.py::test_a_tick_with_nothing_to_say_answers_every_key_and_no_more`, `tests/test_s173_gate_text.py::test_the_limit_the_held_the_waiting_and_the_live_are_there_only_when_the_tick_found_them` |
| `tests/test_questions_limit.py::test_s120_7_a_tick_with_no_change_repeats_the_limit_the_last_walk_found` | `tests/test_s173_tick_walking.py::test_a_tick_with_no_change_repeats_the_questions_limit_the_config_still_sets` |
| `tests/test_questions_limit.py::test_s120_7_an_unchanged_pre_check_repeats_it_too` | `tests/test_s173_tick_settling.py::test_a_pre_check_that_wants_nothing_reads_nothing_else_and_is_quiet` |
| `tests/test_questions_limit.py::test_s120_7_a_walk_that_finds_the_limit_not_reached_removes_the_file` | `tests/test_s173_tick_hands.py::test_a_walk_that_doesnt_find_the_limit_reached_drops_the_kept_one` |
| `tests/test_questions_limit.py::test_s120_7_a_walk_that_stops_before_the_waiting_tier_removes_the_file` | `tests/test_s173_tick_files.py::test_the_limit_on_record_is_the_last_walks_while_the_config_sets_it`, `tests/test_s173_tick_hands.py::test_a_walk_that_doesnt_find_the_limit_reached_drops_the_kept_one` |
| `tests/test_questions_limit.py::test_s120_7_a_limit_the_config_no_longer_sets_is_not_repeated` | `tests/test_s173_tick_walking.py::test_a_tick_with_no_change_repeats_the_questions_limit_the_config_still_sets` |
| `tests/test_questions_limit.py::test_s120_7_a_dry_run_writes_no_questions_json` | `tests/test_s173_tick_files.py::test_the_limit_on_record_is_the_last_walks_while_the_config_sets_it` |
| `tests/test_questions_limit.py::test_s120_7_a_malformed_questions_json_fails_the_tick_naming_the_file` | `tests/test_s173_state_files.py::test_s173_12_a_missing_file_is_none_and_a_malformed_one_fails_with_its_fix` |
| `tests/test_questions_limit.py::test_s120_8_a_session_started_at_the_limit_is_told_to_start_no_build_work` | `tests/test_s173_tick_launching.py::test_s173_23_at_the_questions_limit_the_prompt_says_to_start_no_build_work` |
| `tests/test_questions_limit.py::test_s120_8_the_prompt_line_follows_the_autonomy_line_and_counts_one_item` | `tests/test_questions_limit.py::test_s120_8_the_prompt_line_follows_the_autonomy_line_and_counts_one_item` |
| `tests/test_questions_limit.py::test_s120_9_status_shows_the_limit_against_what_waits` | `tests/test_questions_limit.py::test_s120_9_status_shows_the_limit_against_what_waits` |
| `tests/test_questions_limit.py::test_s120_9_the_room_counts_answers_to_get_under_the_limit` | `tests/test_questions_limit.py::test_s120_9_the_room_counts_answers_to_get_under_the_limit` |
| `tests/test_questions_limit.py::test_s120_11_the_docs_and_the_skills_name_the_key` | `tests/test_questions_limit.py::test_s120_11_the_docs_and_the_skills_name_the_key` |
| `tests/test_questions_limit.py::test_s120_11_the_triage_skill_tells_a_session_to_follow_the_prompts_line` | `tests/test_questions_limit.py::test_s120_11_the_triage_skill_tells_a_session_to_follow_the_prompts_line` |
| `tests/test_queue_answer_by.py::test_s094_17_an_open_plan_carries_its_rows_answer_date` | `tests/test_queue_answer_by.py::test_s094_17_an_open_plan_carries_its_rows_answer_date` |
| `tests/test_queue_answer_by.py::test_s094_17_a_plan_no_longer_open_carries_null` | `tests/test_queue_answer_by.py::test_s094_17_a_plan_no_longer_open_carries_null` |
| `tests/test_queue_answer_by.py::test_s094_17_only_the_open_plans_carry_a_date` | `tests/test_queue_answer_by.py::test_s094_17_only_the_open_plans_carry_a_date` |
| `tests/test_queue_answer_by.py::test_s094_17_the_date_comes_from_the_row_not_from_the_prose` | `tests/test_queue_answer_by.py::test_s094_17_the_date_comes_from_the_row_not_from_the_prose` |
| `tests/test_read_as_app.py::test_s112_17_every_gh_read_and_script_gets_the_read_token` | `tests/test_read_as_app.py::test_s112_17_every_gh_read_and_script_gets_the_read_token` |
| `tests/test_read_as_app.py::test_s112_18_the_login_reads_apart_and_os_environ_gains_no_token` | `tests/test_read_as_app.py::test_s112_18_the_login_reads_apart_and_os_environ_gains_no_token` |
| `tests/test_read_as_app.py::test_s112_18_decision_answers_move_writes_with_no_read_token` | `tests/test_read_as_app.py::test_s112_18_an_operation_writes_with_no_read_token` |
| `tests/test_read_as_app.py::test_s112_19_asked_with_the_tick_table_over_tick_repos_and_cached_with_the_tick` | `tests/test_read_as_app.py::test_s112_19_asked_with_the_tick_table_over_tick_repos_and_cached_with_the_tick` |
| `tests/test_read_as_app.py::test_s112_19_the_token_never_reaches_stdout_stderr_or_a_processs_arguments` | `tests/test_read_as_app.py::test_s112_19_the_token_never_reaches_stdout_stderr_or_a_processs_arguments` |
| `tests/test_read_as_app.py::test_s112_20_one_reads_as_line_and_the_same_stdout_as_app_as_host_and_without_app` | `tests/test_read_as_app.py::test_s112_20_one_reads_as_line_and_the_same_stdout_as_app_as_host_and_without_app` |
| `tests/test_read_as_app.py::test_s112_21_a_failed_mint_reads_as_the_host_with_the_same_stdout_and_exit_code` | `tests/test_read_as_app.py::test_s112_21_a_failed_mint_reads_as_the_host_with_the_same_stdout_and_exit_code` |
| `tests/test_read_as_app.py::test_s112_21_a_component_whose_product_lists_another_owner_reads_as_the_host` | `tests/test_read_as_app.py::test_s112_21_a_component_whose_product_lists_another_owner_reads_as_the_host` |
| `tests/test_read_as_app.py::test_s112_24_install_md_and_product_intake_name_the_read_commands` | `tests/test_read_as_app.py::test_s112_24_install_md_and_product_intake_name_the_read_commands` |
| `tests/test_refused_rows.py::test_s052_8_doctor_prints_a_refused_fail_row_a_pass_policy_row_and_every_other_check` | `tests/test_refused_rows.py::test_s052_8_doctor_prints_a_refused_fail_row_a_pass_policy_row_and_every_other_check` |
| `tests/test_refused_rows.py::test_s052_8_the_rows_messages_are_the_catalogues` | `tests/test_refused_rows.py::test_s052_8_the_rows_messages_are_the_catalogues` |
| `tests/test_refused_rows.py::test_s052_8_a_config_without_a_refused_key_has_no_refused_row` | `tests/test_refused_rows.py::test_s052_8_a_config_without_a_refused_key_has_no_refused_row` |
| `tests/test_refused_rows.py::test_s052_9_status_prints_a_fail_row_for_each_refused_key_with_its_fix` | `tests/test_refused_rows.py::test_s052_9_status_prints_a_fail_row_for_each_refused_key_with_its_fix` |
| `tests/test_refused_rows.py::test_s052_9_the_rows_read_as_the_catalogue_says` | `tests/test_refused_rows.py::test_s052_9_the_rows_read_as_the_catalogue_says` |
| `tests/test_refused_rows.py::test_s052_9_status_reads_the_refused_keys_of_the_checkouts_config` | `tests/test_refused_rows.py::test_s052_9_status_refuses_a_removed_key_of_its_config_with_exit_2` |
| `tests/test_refused_rows.py::test_s052_11_each_json_object_lists_the_refused_keys_and_none_without_one` | `tests/test_refused_rows.py::test_s052_11_each_json_object_lists_the_refused_keys_and_none_without_one` |
| `tests/test_refused_rows.py::test_s052_11_a_refusal_is_its_key_spec_what_it_turns_off_and_fix` | `tests/test_refused_rows.py::test_s052_11_a_refusal_is_its_key_spec_what_it_turns_off_and_fix` |
| `tests/test_refused_rows.py::test_s052_11_factory_and_gate_json_list_the_checkouts_refused_keys` | `tests/test_refused_rows.py::test_s052_11_gate_json_lists_no_removed_key_which_stops_the_tick_itself` |
| `tests/test_refused_rows.py::test_s052_11_factory_and_gate_json_list_none_for_a_config_they_cant_read` | `tests/test_refused_rows.py::test_s052_11_factory_and_gate_json_list_none_for_a_config_they_cant_read` |
| `tests/test_refused_rows.py::test_s052_11_upgrade_apply_json_lists_what_the_edited_config_still_refuses` | `tests/test_refused_rows.py::test_s052_11_upgrade_apply_json_lists_what_the_edited_config_still_refuses` |
| `tests/test_refused_rows.py::test_s052_11_a_json_list_stays_a_list` | struck: `upgrade --json` prints an object since spec 175, as every v2 command does (S-161-19) |
| `tests/test_refused_rows.py::test_s052_11_found_reads_the_raw_tables_and_skips_one_that_isnt_a_table` | `tests/test_refused_rows.py::test_s052_11_found_reads_the_raw_tables_and_skips_one_that_isnt_a_table` |
| `tests/test_roles_wiring.py::test_s036_5_the_gate_passes_one_role_flag_per_resolved_role_to_watch_state` | `tests/test_s173_tick_launching.py::test_s173_23_the_prompt_names_each_role_the_read_passed` |
| `tests/test_roles_wiring.py::test_s036_5_a_gate_that_never_set_roles_passes_the_maintainer_only_and_ticks_as_before` | `tests/test_s173_tick_deciding.py::test_the_state_is_read_with_the_modes_trust_the_apps_login_and_the_roles` |
| `tests/test_roles_wiring.py::test_s036_5_an_unreadable_login_for_the_maintainer_reads_no_state_and_exits_2` | `tests/test_roles.py::test_s036_4_an_unreadable_login_exits_2` |
| `tests/test_roles_wiring.py::test_s036_5_a_listed_maintainer_reads_no_login_on_a_quiet_tick` | `tests/test_roles.py::test_s036_4_a_listed_maintainer_never_reads_the_login` |
| `tests/test_roles_wiring.py::test_s036_5_the_session_prompt_carries_the_role_line_in_both_modes` | `tests/test_roles_wiring.py::test_s036_5_the_session_prompt_carries_the_role_line_in_both_modes` |
| `tests/test_roles_wiring.py::test_s036_5_the_watch_has_triage_read_by_its_role_flags` | `tests/test_roles_wiring.py::test_s036_5_the_watch_has_triage_read_by_its_role_flags` |
| `tests/test_roles_wiring.py::test_s036_5_watch_state_refuses_role_flags_triage_state_would_refuse` | `tests/test_roles_wiring.py::test_s036_5_watch_state_refuses_role_flags_triage_state_would_refuse` |
| `tests/test_roles_wiring.py::test_s036_5_status_passes_the_role_flags_to_both_reads` | `tests/test_roles_wiring.py::test_s036_5_status_passes_the_role_flags_to_both_reads` |
| `tests/test_roles_wiring.py::test_s036_5_read_issues_passes_the_flags_before_the_bot_login` | `tests/test_roles_wiring.py::test_s036_5_status_passes_the_roles_and_the_bot_login_to_the_triage_read` |
| `tests/test_roles_wiring.py::test_s036_5_status_with_an_unreadable_login_exits_2_before_any_read` | `tests/test_roles_wiring.py::test_s036_5_status_with_an_unreadable_login_exits_2_before_any_read` |
| `tests/test_roles_wiring.py::test_s036_13_the_watch_counts_assign_due_as_a_triage_action` | `tests/test_roles_wiring.py::test_s036_13_the_watch_counts_assign_due_as_a_triage_action` |
| `tests/test_roles_wiring.py::test_s036_13_the_watch_lists_a_with_person_items_teams` | `tests/test_roles_wiring.py::test_s036_13_the_watch_lists_a_with_person_items_teams` |
| `tests/test_roles_wiring.py::test_s036_13_status_lists_assign_due_to_triage` | `tests/test_roles_wiring.py::test_s036_13_status_lists_assign_due_to_triage` |
| `tests/test_roles_wiring.py::test_s036_13_status_reads_a_team_only_with_person_line` | `tests/test_roles_wiring.py::test_s036_13_status_reads_a_team_only_with_person_line` |
| `tests/test_s158_items_show_parity.py::test_s158_14_an_issue_held_on_an_open_pull_request_chains_through_its_row` | `tests/test_s158_items_show_parity.py::test_s158_14_an_issue_held_on_an_open_pull_request_chains_through_its_row` |
| `tests/test_s158_items_show_parity.py::test_s158_14_an_issue_held_on_an_issue_in_progress_chains_through_its_pull_request` | `tests/test_s158_items_show_parity.py::test_s158_14_an_issue_held_on_an_issue_in_progress_chains_through_its_pull_request` |
| `tests/test_s158_items_show_parity.py::test_s158_14_an_umbrella_whose_holds_closed_waits_on_its_check` | `tests/test_s158_items_show_parity.py::test_s158_14_an_umbrella_whose_holds_closed_waits_on_its_check` |
| `tests/test_s158_items_show_parity.py::test_the_drill_reaches_the_items_a_comments_hold_names` | `tests/test_s158_items_show_parity.py::test_the_drill_reaches_the_items_a_comments_hold_names` |
| `tests/test_s158_items_show_parity.py::test_a_notes_waits_are_the_ones_status_item_reads` | `tests/test_s158_items_show_parity.py::test_a_notes_waits_are_the_ones_status_item_reads` |
| `tests/test_s166_forge_spawns.py::test_s166_28_capture_and_probe_run_gh_through_forge_call` | `tests/test_s166_forge_spawns.py::test_s166_28_capture_and_probe_run_gh_through_forge_call` |
| `tests/test_s166_forge_spawns.py::test_s166_28_feed_and_tee_run_a_write_through_forge_call_on_the_apps_bucket` | `tests/test_s166_forge_spawns.py::test_s166_28_feed_and_tee_run_a_write_through_forge_call_on_the_apps_bucket` |
| `tests/test_s166_forge_spawns.py::test_s166_28_from_a_terminal_feed_and_tee_run_once_with_the_terminals_streams` | `tests/test_s166_forge_spawns.py::test_s166_28_from_a_terminal_feed_and_tee_run_once_with_the_terminals_streams` |
| `tests/test_s166_forge_spawns.py::test_s166_28_the_gates_login_read_and_the_component_read_go_through_forge_call` | `tests/test_s166_forge_spawns.py::test_s166_28_the_gates_login_read_and_the_component_read_go_through_forge_call` |
| `tests/test_s166_forge_spawns.py::test_s166_28_the_skill_scripts_calls_name_the_script_as_caller` | `tests/test_s166_forge_spawns.py::test_s166_28_the_skill_scripts_calls_name_the_script_as_caller` |
| `tests/test_s166_forge_spawns.py::test_s166_28_no_gh_subprocess_outside_gh_call_and_the_named_exceptions` | `tests/test_s166_forge_spawns.py::test_s166_28_no_gh_subprocess_outside_gh_call_and_the_named_exceptions` |
| `tests/test_s166_forge_spawns.py::test_s155_3_as_app_names_the_apps_bucket_and_a_persons_token_none` | `tests/test_s166_forge_spawns.py::test_s155_3_as_app_names_the_apps_bucket_and_a_persons_token_none` |
| `tests/test_s166_forge_spawns.py::test_s155_3_tick_reads_name_the_bucket_beside_the_apps_read_token` | `tests/test_s166_forge_spawns.py::test_s155_3_tick_reads_name_the_bucket_beside_the_apps_read_token` |
| `tests/test_s166_forge_spawns.py::test_s155_3_a_persons_read_command_names_the_apps_bucket_and_its_lines_are_the_apps` | `tests/test_s166_forge_spawns.py::test_s155_3_a_persons_read_command_names_the_apps_bucket_and_its_lines_are_the_apps` |
| `tests/test_s166_forge_spawns.py::test_s155_3_the_component_read_names_the_read_tokens_bucket` | `tests/test_s166_forge_spawns.py::test_s155_3_the_component_read_names_the_read_tokens_bucket` |
| `tests/test_s166_forge_spawns.py::test_s166_29_the_call_pair_is_a_registered_kind_the_codec_renders` | `tests/test_s166_forge_spawns.py::test_s166_29_the_call_pair_is_a_registered_kind_the_codec_renders` |
| `tests/test_s166_forge_spawns.py::test_s166_29_each_body_form_carries_the_call_pair_last` | `tests/test_s166_forge_spawns.py::test_s166_29_each_body_form_carries_the_call_pair_last` |
| `tests/test_s166_forge_spawns.py::test_s166_29_a_write_with_none_of_the_forms_carries_no_pair` | `tests/test_s166_forge_spawns.py::test_s166_29_a_write_with_none_of_the_forms_carries_no_pair` |
| `tests/test_s166_forge_spawns.py::test_s166_29_a_body_the_pair_would_take_past_githubs_limit_carries_none` | `tests/test_s166_forge_spawns.py::test_s166_29_a_body_the_pair_would_take_past_githubs_limit_carries_none` |
| `tests/test_s166_forge_spawns.py::test_s166_29_a_body_already_ending_with_a_call_pair_keeps_it_and_gets_no_second` | `tests/test_s166_forge_spawns.py::test_s166_29_a_body_already_ending_with_a_call_pair_keeps_it_and_gets_no_second` |
| `tests/test_s166_forge_spawns.py::test_s166_29_an_ambiguous_write_whose_read_back_finds_its_marker_ends_landed_with_gh_run_once` | `tests/test_s166_forge_spawns.py::test_s166_29_an_ambiguous_write_whose_read_back_finds_its_marker_ends_landed_with_gh_run_once` |
| `tests/test_s166_forge_spawns.py::test_s166_29_a_read_back_finding_no_marker_runs_the_write_once_more_with_the_same_marker` | `tests/test_s166_forge_spawns.py::test_s166_29_a_read_back_finding_no_marker_runs_the_write_once_more_with_the_same_marker` |
| `tests/test_s166_forge_spawns.py::test_s166_29_a_read_back_that_fails_ends_write_unsure` | `tests/test_s166_forge_spawns.py::test_s166_29_a_read_back_that_fails_ends_write_unsure` |
| `tests/test_s166_forge_spawns.py::test_s166_29_a_write_refused_on_the_limit_waits_then_reads_back_before_it_runs_again` | `tests/test_s166_forge_spawns.py::test_s166_29_a_write_refused_on_the_limit_waits_then_reads_back_before_it_runs_again` |
| `tests/test_s166_forge_spawns.py::test_s166_29_a_marked_write_given_no_marker_runs_once_as_a_once_write` | `tests/test_s166_forge_spawns.py::test_s166_29_a_marked_write_given_no_marker_runs_once_as_a_once_write` |
| `tests/test_s166_forge_spawns.py::test_s166_29_shipmill_gh_s_fed_comment_that_landed_is_read_back_and_never_posted_twice` | `tests/test_s166_forge_spawns.py::test_s166_29_shipmill_gh_s_fed_comment_that_landed_is_read_back_and_never_posted_twice` |
| `tests/test_s166_forge_spawns.py::test_s166_29_readers_see_through_the_call_pair` | `tests/test_s166_forge_spawns.py::test_s166_29_readers_see_through_the_call_pair` |
| `tests/test_s166_forge_spawns.py::test_s166_28_capture_keeps_spec_155s_exceptions_out_of_the_ledger` | `tests/test_s166_forge_spawns.py::test_s166_28_capture_keeps_spec_155s_exceptions_out_of_the_ledger` |
| `tests/test_s169_items_show.py::test_the_app_login_is_asked_with_the_default_key_and_needs_an_app_and_its_key` | `tests/test_s169_items_show.py::test_the_app_login_is_asked_with_the_default_key_and_needs_an_app_and_its_key` |
| `tests/test_s169_items_show.py::test_the_app_login_is_asked_with_the_gate_jobs_key_on_a_mac_alone` | `tests/test_s169_items_show.py::test_the_app_login_is_asked_with_the_gate_jobs_key_on_a_mac_alone` |
| `tests/test_s169_items_show.py::test_a_gate_job_that_cant_be_read_gives_no_login` | `tests/test_s169_items_show.py::test_a_gate_job_that_cant_be_read_gives_no_login` |
| `tests/test_s169_items_show.py::test_the_app_login_and_the_gate_record_load_no_gate` | `tests/test_s169_items_show.py::test_the_app_login_and_the_gate_record_load_no_gate` |
| `tests/test_s169_items_show.py::test_s169_16_items_show_runs_from_commands_with_the_graph_beside_ok_and_command` | `tests/test_s169_items_show.py::test_s169_16_items_show_runs_from_commands_with_the_graph_beside_ok_and_command` |
| `tests/test_s169_items_show.py::test_s169_16_the_help_says_when_the_hold_is_read_live` | `tests/test_s169_items_show.py::test_s169_16_the_help_says_when_the_hold_is_read_live` |
| `tests/test_s169_items_show.py::test_s169_16_the_old_command_is_gone_from_the_old_parser` | `tests/test_s169_items_show.py::test_s169_16_the_old_command_is_gone_from_the_old_parser` |
| `tests/test_s169_items_show.py::test_the_settings_are_read_strictly_and_a_retired_key_is_refused` | `tests/test_s169_items_show.py::test_the_settings_are_read_strictly_and_a_retired_key_is_refused` |
| `tests/test_s169_items_show.py::test_the_writes_that_read_the_graph_keep_the_old_reader` | struck: `claim --build` reads its settings by `policy.load`, as `items show` does |
| `tests/test_s169_items_show.py::test_a_home_repo_routes_its_own_upstream_reports` | `tests/test_s169_items_show.py::test_a_home_repo_routes_its_own_upstream_reports` |
| `tests/test_s169_items_show.py::test_a_checkout_that_cant_be_read_is_refused` | `tests/test_s169_items_show.py::test_a_checkout_that_cant_be_read_is_refused` |
| `tests/test_s169_items_show.py::test_an_old_reads_own_exit_is_a_refusal` | struck: no read of the item's state exits by itself any more, each raises its refusal (spec 175) |
| `tests/test_s169_items_show.py::test_the_hosts_login_is_a_persons` | `tests/test_s169_items_show.py::test_the_hosts_login_is_a_persons` |
| `tests/test_s169_items_show.py::test_s169_17_the_architecture_page_states_what_4_0_and_the_first_reads_took` | `tests/test_s169_items_show.py::test_s169_17_the_architecture_page_states_what_4_0_and_the_first_reads_took` |
| `tests/test_session_network_end.py::test_a_retried_connection_reset_before_an_ok_result_reads_ok` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_session_network_end.py::test_an_error_result_or_none_after_network_failures_reads_network` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_session_network_end.py::test_an_error_result_with_no_network_failure_or_a_stopped_session_stays_error` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_session_network_end.py::test_the_projects_own_output_naming_a_network_failure_is_no_network_end` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_session_network_end.py::test_2668_a_chained_test_run_with_git_reads_error_not_network` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_session_network_end.py::test_2668_a_hooks_or_test_runs_output_inside_a_git_call_reads_error_not_network` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_session_network_end.py::test_2668_a_git_remote_call_failing_on_gits_own_network_error_reads_network` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_session_network_end.py::test_2668_a_push_that_failed_on_the_network_then_went_through_reads_error` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_session_network_end.py::test_claudes_api_403_for_the_organization_reads_auth` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_session_network_end.py::test_githubs_403_in_a_tool_result_is_no_auth_end` | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `tests/test_session_network_end.py::test_a_network_hand_drops_and_keeps_no_backoff` | `tests/test_session_network_end.py::test_a_network_hand_drops_and_keeps_no_backoff` |
| `tests/test_session_network_end.py::test_the_watch_and_history_read_the_network_end` | `tests/test_session_network_end.py::test_the_watch_and_history_read_the_network_end` |
| `tests/test_session_network_end.py::test_a_network_end_pauses_the_host_and_counts_toward_no_dead_streak` | `tests/test_s173_tick_walking.py::test_an_end_acts_on_its_hand_once` |
| `tests/test_session_network_end.py::test_two_gates_on_one_bucket_never_pause_again_from_ends_a_lift_came_after` | `tests/test_session_network_end.py::test_two_gates_on_one_bucket_never_pause_again_from_ends_a_lift_came_after` |
| `tests/test_session_network_end.py::test_a_network_pause_lifts_once_github_answers_asked_at_most_every_5_minutes` | `tests/test_session_network_end.py::test_a_network_pause_lifts_once_github_answers_asked_at_most_every_5_minutes` |
| `tests/test_session_network_end.py::test_an_api_403_reads_auth_and_pauses_the_host_with_no_credential_pause` | `tests/test_s173_tick_settling.py::test_a_pause_by_an_end_is_asked_last_and_an_ok_end_may_lift_it` |
| `tests/test_session_network_end.py::test_one_probe_gate_lifts_a_refused_pause_once_its_session_passes` | `tests/test_s173_tick_settling.py::test_a_pause_by_an_end_is_asked_last_and_an_ok_end_may_lift_it` |
| `tests/test_session_network_end.py::test_2668_a_probe_session_ending_ok_after_30_minutes_lifts_the_refused_pause` | `tests/test_s173_left.py::test_2668_only_an_ok_end_of_the_probe_lifts_a_refusal_however_long_it_ran` |
| `tests/test_session_network_end.py::test_2668_a_refused_pause_names_an_ok_probe_end_as_its_lift_since_an_error_end_lifts_nothing` | `tests/test_s173_left.py::test_2668_only_an_ok_end_of_the_probe_lifts_a_refusal_however_long_it_ran` |
| `tests/test_session_network_end.py::test_2668_a_probe_session_ending_ok_after_another_gate_took_the_probe_lifts_the_refused_pause` | `tests/test_session_network_end.py::test_2668_a_probe_session_ending_ok_after_another_gate_took_the_probe_lifts_the_refused_pause` |
| `tests/test_session_network_end.py::test_one_gate_on_the_host_probes_and_the_others_stay_paused` | `tests/test_session_network_end.py::test_one_gate_on_the_host_probes_and_the_others_stay_paused` |
| `tests/test_ship_watch.py::test_a_failed_latest_run_is_reported` | `tests/test_ship_watch.py::test_a_failed_latest_run_is_reported` |
| `tests/test_ship_watch.py::test_a_cancelled_settle_run_is_not_a_failure` | `tests/test_ship_watch.py::test_a_cancelled_settle_run_is_not_a_failure` |
| `tests/test_ship_watch.py::test_a_success_after_a_failure_clears_it` | `tests/test_ship_watch.py::test_a_success_after_a_failure_clears_it` |
| `tests/test_ship_watch.py::test_a_due_release_with_no_run_is_stalled` | `tests/test_ship_watch.py::test_a_due_release_with_no_run_is_stalled` |
| `tests/test_ship_watch.py::test_a_due_release_with_a_live_or_recent_run_waits` | `tests/test_ship_watch.py::test_a_due_release_with_a_live_or_recent_run_waits` |
| `tests/test_ship_watch.py::test_a_failing_plan_is_a_bot_row_and_the_watch_goes_on` | `tests/test_ship_watch.py::test_a_failing_plan_is_a_bot_row_and_the_watch_goes_on` |
| `tests/test_ship_watch.py::test_a_plan_that_passes_reads_its_release` | `tests/test_ship_watch.py::test_a_plan_that_passes_reads_its_release` |
| `tests/test_ship_watch.py::test_only_the_plan_itself_failing_is_the_row` | `tests/test_ship_watch.py::test_only_the_plan_itself_failing_is_the_row` |
| `tests/test_ship_watch.py::test_a_work_branch_no_run_owns_is_stale` | `tests/test_ship_watch.py::test_a_work_branch_no_run_owns_is_stale` |
| `tests/test_ship_watch.py::test_a_work_branch_an_active_run_may_own_is_not_stale` | `tests/test_ship_watch.py::test_a_work_branch_an_active_run_may_own_is_not_stale` |
| `tests/test_ship_watch.py::test_the_stale_work_branch_repair_rechecks_every_unfinished_status` | `tests/test_ship_watch.py::test_the_stale_work_branch_repair_rechecks_every_unfinished_status` |
| `tests/test_ship_watch.py::test_an_owner_older_than_the_newest_runs_keeps_its_work_branch` | `tests/test_ship_watch.py::test_an_owner_older_than_the_newest_runs_keeps_its_work_branch` |
| `tests/test_ship_watch.py::test_a_run_seen_under_two_statuses_is_one_owner` | `tests/test_ship_watch.py::test_a_run_seen_under_two_statuses_is_one_owner` |
| `tests/test_ship_watch.py::test_a_failed_owner_query_stops_the_watch` | `tests/test_ship_watch.py::test_a_failed_owner_query_stops_the_watch` |
| `tests/test_ship_watch.py::test_only_release_work_branches_are_read` | `tests/test_ship_watch.py::test_only_release_work_branches_are_read` |
| `tests/test_ship_watch.py::test_publish_states` | `tests/test_ship_watch.py::test_publish_states` |
| `tests/test_ship_watch.py::test_a_tag_cut_before_the_first_pypi_upload_reads_predates_publish` | `tests/test_ship_watch.py::test_a_tag_cut_before_the_first_pypi_upload_reads_predates_publish` |
| `tests/test_ship_watch.py::test_a_project_with_no_file_on_pypi_has_no_first_upload` | `tests/test_ship_watch.py::test_a_project_with_no_file_on_pypi_has_no_first_upload` |
| `tests/test_ship_watch.py::test_a_malformed_pypi_project_stops_the_watch` | `tests/test_ship_watch.py::test_a_malformed_pypi_project_stops_the_watch` |
| `tests/test_ship_watch.py::test_bot_detection` | `tests/test_ship_watch.py::test_bot_detection` |
| `tests/test_ship_watch.py::test_852_a_missing_release_workflow_still_stops_a_watch_with_releases_on` | `tests/test_ship_watch.py::test_852_a_missing_release_workflow_still_stops_a_watch_with_releases_on` |
| `tests/test_ship_watch.py::test_852_releases_off_without_a_release_workflow_has_no_bot` | `tests/test_ship_watch.py::test_852_releases_off_without_a_release_workflow_has_no_bot` |
| `tests/test_ship_watch.py::test_package_name_reads_the_project_table` | `tests/test_ship_watch.py::test_package_name_reads_the_project_table` |
| `tests/test_ship_watch.py::test_a_hold_names_who_opened_it_and_when` | `tests/test_ship_watch.py::test_a_hold_names_who_opened_it_and_when` |
| `tests/test_ship_watch.py::test_an_incident_reports_its_age_and_linking_prs` | `tests/test_ship_watch.py::test_an_incident_reports_its_age_and_linking_prs` |
| `tests/test_ship_watch.py::test_s160_d3_an_open_incident_with_no_incident_pair_is_noted_so` | `tests/test_ship_watch.py::test_s160_d3_an_open_incident_with_no_incident_pair_is_noted_so` |
| `tests/test_ship_watch.py::test_a_closed_incident_without_a_postmortem_is_due` | `tests/test_ship_watch.py::test_a_closed_incident_without_a_postmortem_is_due` |
| `tests/test_ship_watch.py::test_a_postmortem_naming_the_incident_clears_it` | `tests/test_ship_watch.py::test_a_postmortem_naming_the_incident_clears_it` |
| `tests/test_ship_watch.py::test_an_open_incident_is_not_due_yet` | `tests/test_ship_watch.py::test_an_open_incident_is_not_due_yet` |
| `tests/test_ship_watch.py::test_a_postmortem_names_an_incident_only_on_its_own_line` | `tests/test_ship_watch.py::test_a_postmortem_names_an_incident_only_on_its_own_line` |
| `tests/test_ship_watch.py::test_an_incident_closed_as_not_planned_or_a_duplicate_is_not_due` | `tests/test_ship_watch.py::test_an_incident_closed_as_not_planned_or_a_duplicate_is_not_due` |
| `tests/test_ship_watch.py::test_a_postmortem_names_an_incident_by_url_or_plain_number` | `tests/test_ship_watch.py::test_a_postmortem_names_an_incident_by_url_or_plain_number` |
| `tests/test_ship_watch.py::test_only_a_missing_postmortems_folder_reads_as_none` | `tests/test_ship_watch.py::test_only_a_missing_postmortems_folder_reads_as_none` |
| `tests/test_ship_watch.py::test_842_the_postmortems_are_one_query_and_only_a_partial_blob_is_read_again` | `tests/test_ship_watch.py::test_842_the_postmortems_are_one_query_and_only_a_partial_blob_is_read_again` |
| `tests/test_ship_watch.py::test_s011_11_every_gh_call_the_watch_makes_is_a_read` | `tests/test_ship_watch.py::test_s011_11_every_gh_call_the_watch_makes_is_a_read` |
| `tests/test_ship_watch.py::test_s011_11_a_transient_postmortem_listing_says_rerun` | `tests/test_ship_watch.py::test_s011_11_a_transient_postmortem_listing_says_rerun` |
| `tests/test_ship_watch.py::test_status_reads_a_person_items_logins_as_the_watch_does` | `tests/test_ship_watch.py::test_status_reads_a_person_items_logins_as_the_watch_does` |
| `tests/test_ship_watch.py::test_the_template_names_no_incident` | `tests/test_ship_watch.py::test_the_template_names_no_incident` |
| `tests/test_ship_watch.py::test_the_report_leads_with_incidents_and_holds` | `tests/test_ship_watch.py::test_the_report_leads_with_incidents_and_holds` |
| `tests/test_ship_watch.py::test_a_failed_operate_run_is_reported` | `tests/test_ship_watch.py::test_a_failed_operate_run_is_reported` |
| `tests/test_ship_watch.py::test_the_current_deployment_is_the_newest_that_succeeded` | `tests/test_ship_watch.py::test_the_current_deployment_is_the_newest_that_succeeded` |
| `tests/test_ship_watch.py::test_an_environment_whose_newest_health_status_failed_is_unhealthy` | `tests/test_ship_watch.py::test_an_environment_whose_newest_health_status_failed_is_unhealthy` |
| `tests/test_ship_watch.py::test_an_open_proposal_is_due_with_its_approve_command` | `tests/test_ship_watch.py::test_an_open_proposal_is_due_with_its_approve_command` |
| `tests/test_ship_watch.py::test_proposals_are_found_by_their_label_and_by_title` | `tests/test_ship_watch.py::test_proposals_are_found_by_their_label_and_by_title` |
| `tests/test_ship_watch.py::test_a_baked_source_nothing_promotes_is_due_while_operate_is_idle` | `tests/test_ship_watch.py::test_a_baked_source_nothing_promotes_is_due_while_operate_is_idle` |
| `tests/test_ship_watch.py::test_observe_is_never_due_without_operate` | `tests/test_ship_watch.py::test_observe_is_never_due_without_operate` |
| `tests/test_ship_watch.py::test_propose_with_operate_idle_says_operate_would_propose` | `tests/test_ship_watch.py::test_propose_with_operate_idle_says_operate_would_propose` |
| `tests/test_ship_watch.py::test_a_hold_with_operate_idle_says_operate_would_propose` | `tests/test_ship_watch.py::test_a_hold_with_operate_idle_says_operate_would_propose` |
| `tests/test_ship_watch.py::test_a_target_on_or_ahead_of_the_source_is_not_due` | `tests/test_ship_watch.py::test_a_target_on_or_ahead_of_the_source_is_not_due` |
| `tests/test_ship_watch.py::test_a_target_behind_the_source_is_due` | `tests/test_ship_watch.py::test_a_target_behind_the_source_is_due` |
| `tests/test_ship_watch.py::test_a_failed_health_check_restarts_the_bake` | `tests/test_ship_watch.py::test_a_failed_health_check_restarts_the_bake` |
| `tests/test_ship_watch.py::test_operate_idle_reasons` | `tests/test_ship_watch.py::test_operate_idle_reasons` |
| `tests/test_ship_watch.py::test_the_operate_caller_is_found` | `tests/test_ship_watch.py::test_the_operate_caller_is_found` |
| `tests/test_ship_watch.py::test_environments_and_the_incident_label_come_from_the_config` | `tests/test_ship_watch.py::test_environments_and_the_incident_label_come_from_the_config` |
| `tests/test_ship_watch.py::test_every_form_shipmill_accepts_is_read_on_311` | `tests/test_ship_watch.py::test_every_form_toml_accepts_is_read` |
| `tests/test_ship_watch.py::test_deploy_autonomy_comes_from_the_config` | `tests/test_ship_watch.py::test_deploy_autonomy_comes_from_the_config` |
| `tests/test_ship_watch.py::test_the_310_fallback_refuses_what_it_cannot_read` | struck: the reader for Python 3.10 is gone (spec 175) |
| `tests/test_ship_watch.py::test_694_the_watch_reads_the_policys_branch_not_githubs_default` | `tests/test_ship_watch.py::test_694_the_watch_reads_the_policys_branch_not_githubs_default` |
| `tests/test_ship_watch.py::test_694_a_branch_the_watch_cannot_use_is_refused` | `tests/test_ship_watch.py::test_694_a_branch_the_watch_cannot_use_is_refused` |
| `tests/test_ship_watch.py::test_892_a_branch_git_refuses_is_refused_before_it_reaches_git` | `tests/test_ship_watch.py::test_892_a_branch_git_refuses_is_refused_before_it_reaches_git` |
| `tests/test_ship_watch.py::test_892_a_branch_git_accepts_is_read` | `tests/test_ship_watch.py::test_892_a_branch_git_accepts_is_read` |
| `tests/test_ship_watch.py::test_892_the_landing_fetch_passes_the_branch_inside_a_refspec` | `tests/test_ship_watch.py::test_892_the_landing_fetch_passes_the_branch_inside_a_refspec` |
| `tests/test_ship_watch.py::test_the_issue_states_reported_are_the_ones_triage_state_acts_on` | `tests/test_ship_watch.py::test_the_issue_states_reported_are_the_ones_triage_state_acts_on` |
| `tests/test_ship_watch.py::test_each_json_row_says_whether_it_needs_an_agent` | `tests/test_ship_watch.py::test_each_json_row_says_whether_it_needs_an_agent` |
| `tests/test_ship_watch.py::test_agent_rows_are_action_rows` | `tests/test_ship_watch.py::test_agent_rows_are_action_rows` |
| `tests/test_ship_watch.py::test_s044_5_the_watch_never_runs_shipmill_worktrees_nor_prints_worktree_stale` | `tests/test_ship_watch.py::test_s044_5_the_watch_never_runs_shipmill_worktrees_nor_prints_worktree_stale` |
| `tests/test_ship_watch.py::test_s044_4_no_host_leaves_the_host_sections_to_status_and_goes_without_host` | `tests/test_ship_watch.py::test_s044_4_no_host_leaves_the_host_sections_to_status_and_goes_without_host` |
| `tests/test_ship_watch.py::test_s002_18_the_skills_document_the_report_and_the_gates_prune` | `tests/test_ship_watch.py::test_s002_18_the_skills_document_the_report_and_the_gates_prune` |
| `tests/test_ship_watch.py::test_the_open_issues_triage_owes_nothing_are_reported_by_state` | `tests/test_ship_watch.py::test_the_open_issues_triage_owes_nothing_are_reported_by_state` |
| `tests/test_ship_watch.py::test_issues_triage_acts_on_or_that_wait_keep_their_own_rows` | `tests/test_ship_watch.py::test_issues_triage_acts_on_or_that_wait_keep_their_own_rows` |
| `tests/test_ship_watch.py::test_no_open_issues_print_no_issue_rows` | `tests/test_ship_watch.py::test_no_open_issues_print_no_issue_rows` |
| `tests/test_ship_watch.py::test_queued_and_running_workflow_runs_are_reported_oldest_first` | `tests/test_ship_watch.py::test_queued_and_running_workflow_runs_are_reported_oldest_first` |
| `tests/test_ship_watch.py::test_finished_runs_print_no_active_rows` | `tests/test_ship_watch.py::test_finished_runs_print_no_active_rows` |
| `tests/test_ship_watch.py::test_a_running_job_is_named_and_a_queued_run_behind_it_reads_no_job_started` | `tests/test_ship_watch.py::test_a_running_job_is_named_and_a_queued_run_behind_it_reads_no_job_started` |
| `tests/test_ship_watch.py::test_a_run_between_its_jobs_reads_no_job_running` | `tests/test_ship_watch.py::test_a_run_between_its_jobs_reads_no_job_running` |
| `tests/test_ship_watch.py::test_a_jobs_read_github_refuses_reads_jobs_unreadable` | `tests/test_ship_watch.py::test_a_jobs_read_github_refuses_reads_jobs_unreadable` |
| `tests/test_ship_watch.py::test_any_other_failed_jobs_read_stops_the_watch` | `tests/test_ship_watch.py::test_any_other_failed_jobs_read_stops_the_watch` |
| `tests/test_ship_watch.py::test_s040_4_the_triage_mode_names_the_agent_levels_not_the_prompt` | `tests/test_ship_watch.py::test_s040_4_the_triage_mode_names_the_agent_levels_not_the_prompt` |
| `tests/test_ship_watch.py::test_s040_4_the_triage_mode_levels_are_shipmills` | `tests/test_ship_watch.py::test_s040_4_the_triage_mode_levels_are_shipmills` |
| `tests/test_ship_watch.py::test_s040_2_a_triage_or_fix_of_another_value_is_refused` | `tests/test_ship_watch.py::test_s040_2_a_triage_or_fix_of_another_value_is_refused` |
| `tests/test_ship_watch.py::test_a_gate_without_an_app_is_an_action_for_a_person` | `tests/test_ship_watch.py::test_a_gate_without_an_app_is_an_action_for_a_person` |
| `tests/test_ship_watch.py::test_no_gate_no_app_row_without_a_prompt_or_with_an_app` | `tests/test_ship_watch.py::test_no_gate_no_app_row_without_a_prompt_or_with_an_app` |
| `tests/test_ship_watch.py::test_1429_a_gate_the_owner_chose_to_run_as_the_host_reads_no_gate_no_app` | `tests/test_ship_watch.py::test_1429_a_gate_the_owner_chose_to_run_as_the_host_reads_no_gate_no_app` |
| `tests/test_ship_watch.py::test_1429_a_gate_in_a_repo_where_agents_dont_write_says_its_sessions_cant_write` | `tests/test_ship_watch.py::test_1429_a_gate_in_a_repo_where_agents_dont_write_says_its_sessions_cant_write` |
| `tests/test_ship_watch.py::test_1429_an_unchosen_or_app_identity_without_app_id_still_reads_gate_no_app` | `tests/test_ship_watch.py::test_1429_an_unchosen_or_app_identity_without_app_id_still_reads_gate_no_app` |
| `tests/test_ship_watch.py::test_no_agents_table_reads_no_gate` | `tests/test_ship_watch.py::test_no_agents_table_reads_no_gate` |
| `tests/test_ship_watch.py::test_agent_sessions_are_the_gates_and_those_in_the_checkout` | `tests/test_ship_watch.py::test_agent_sessions_are_the_gates_and_those_in_the_checkout` |
| `tests/test_ship_watch.py::test_a_session_list_without_start_times_is_refused` | `tests/test_ship_watch.py::test_a_session_list_without_start_times_is_refused` |
| `tests/test_ship_watch.py::test_the_gate_label_is_the_one_shipmill_launchd_installs` | `tests/test_ship_watch.py::test_the_gate_label_is_the_one_shipmill_launchd_installs` |
| `tests/test_ship_watch.py::test_the_gate_loop_reports_its_interval_state_and_last_decision` | `tests/test_ship_watch.py::test_the_gate_loop_reports_its_interval_state_and_last_decision` |
| `tests/test_ship_watch.py::test_an_unloaded_or_missing_gate_loop_says_so` | `tests/test_ship_watch.py::test_an_unloaded_or_missing_gate_loop_says_so` |
| `tests/test_ship_watch.py::test_a_gate_whose_sessions_end_dead_is_an_action_for_a_person` | `tests/test_ship_watch.py::test_a_gate_whose_sessions_end_dead_is_an_action_for_a_person` |
| `tests/test_ship_watch.py::test_a_dead_session_without_an_auth_failure_points_at_its_log` | `tests/test_ship_watch.py::test_a_dead_session_without_an_auth_failure_points_at_its_log` |
| `tests/test_ship_watch.py::test_a_dead_interactive_session_points_at_its_claude_logs` | `tests/test_ship_watch.py::test_a_dead_interactive_session_points_at_its_claude_logs` |
| `tests/test_ship_watch.py::test_no_dead_row_once_a_session_runs_or_without_a_log` | `tests/test_ship_watch.py::test_no_dead_row_once_a_session_runs_or_without_a_log` |
| `tests/test_ship_watch.py::test_a_gate_job_whose_checkout_is_gone_is_an_action_for_a_person` | `tests/test_ship_watch.py::test_a_gate_job_whose_checkout_is_gone_is_an_action_for_a_person` |
| `tests/test_ship_watch.py::test_a_gone_checkouts_fix_keeps_the_jobs_intervals_as_cli_fix_does` | `tests/test_ship_watch.py::test_a_gone_checkouts_fix_keeps_the_jobs_intervals_as_cli_fix_does` |
| `tests/test_ship_watch.py::test_1156_a_gone_gate_checkout_outside_the_repo_is_added_back_from_the_persons_checkout` | `tests/test_ship_watch.py::test_1156_a_gone_gate_checkout_outside_the_repo_is_added_back_from_the_persons_checkout` |
| `tests/test_ship_watch.py::test_no_checkout_row_off_a_mac_or_without_a_gate_job` | `tests/test_ship_watch.py::test_no_checkout_row_off_a_mac_or_without_a_gate_job` |
| `tests/test_ship_watch.py::test_a_malformed_gate_job_is_refused` | `tests/test_ship_watch.py::test_a_malformed_gate_job_is_refused` |
| `tests/test_ship_watch.py::test_the_agent_rows_are_report_only` | `tests/test_ship_watch.py::test_the_agent_rows_are_report_only` |
| `tests/test_ship_watch.py::test_delete_branch_on_merge_off_is_an_action_for_a_person` | `tests/test_ship_watch.py::test_delete_branch_on_merge_off_is_an_action_for_a_person` |
| `tests/test_ship_watch.py::test_delete_branch_on_merge_on_prints_no_row` | `tests/test_ship_watch.py::test_delete_branch_on_merge_on_prints_no_row` |
| `tests/test_ship_watch.py::test_a_setting_that_is_not_a_boolean_is_refused` | `tests/test_ship_watch.py::test_a_setting_that_is_not_a_boolean_is_refused` |
| `tests/test_ship_watch.py::test_shipmills_skills_are_the_folders_with_a_skill_md` | `tests/test_ship_watch.py::test_shipmills_skills_are_the_folders_with_a_skill_md` |
| `tests/test_ship_watch.py::test_a_link_and_a_copy_in_the_users_skills_shadow_the_plugins` | `tests/test_ship_watch.py::test_a_link_and_a_copy_in_the_users_skills_shadow_the_plugins` |
| `tests/test_ship_watch.py::test_a_link_into_the_plugins_cache_and_other_skills_shadow_nothing` | `tests/test_ship_watch.py::test_a_link_into_the_plugins_cache_and_other_skills_shadow_nothing` |
| `tests/test_ship_watch.py::test_a_broken_link_a_file_and_a_folder_without_skill_md_shadow_nothing` | `tests/test_ship_watch.py::test_a_broken_link_a_file_and_a_folder_without_skill_md_shadow_nothing` |
| `tests/test_ship_watch.py::test_an_install_behind_the_latest_release_needs_an_update` | `tests/test_ship_watch.py::test_an_install_behind_the_latest_release_needs_an_update` |
| `tests/test_ship_watch.py::test_installs_for_other_folders_are_left_out_of_the_version_row` | `tests/test_ship_watch.py::test_installs_for_other_folders_are_left_out_of_the_version_row` |
| `tests/test_ship_watch.py::test_a_current_install_is_only_reported` | `tests/test_ship_watch.py::test_a_current_install_is_only_reported` |
| `tests/test_ship_watch.py::test_a_marketplace_on_the_old_repo_name_is_named` | `tests/test_ship_watch.py::test_a_marketplace_on_the_old_repo_name_is_named` |
| `tests/test_ship_watch.py::test_without_claude_the_plugin_is_not_read` | `tests/test_ship_watch.py::test_without_claude_the_plugin_is_not_read` |
| `tests/test_ship_watch.py::test_a_malformed_plugin_list_or_release_is_refused` | `tests/test_ship_watch.py::test_a_malformed_plugin_list_or_release_is_refused` |
| `tests/test_ship_watch.py::test_a_linked_worktree_is_its_main_checkouts_project` | `tests/test_ship_watch.py::test_a_linked_worktree_is_its_main_checkouts_project` |
| `tests/test_ship_watch.py::test_the_repos_install_and_the_gate_checkouts_are_one_shadowing_row` | `tests/test_ship_watch.py::test_the_repos_install_and_the_gate_checkouts_are_one_shadowing_row` |
| `tests/test_ship_watch.py::test_a_user_installs_fix_refreshes_the_marketplace_first` | `tests/test_ship_watch.py::test_a_user_installs_fix_refreshes_the_marketplace_first` |
| `tests/test_ship_watch.py::test_the_install_a_session_loads_is_the_most_specific_scope_for_its_project` | `tests/test_ship_watch.py::test_the_install_a_session_loads_is_the_most_specific_scope_for_its_project` |
| `tests/test_ship_watch.py::test_the_gate_folder_is_launchds_then_the_conventional_checkout` | `tests/test_ship_watch.py::test_the_gate_folder_is_launchds_then_the_conventional_checkout` |
| `tests/test_ship_watch.py::test_1156_the_gate_folder_outside_the_repo_is_found_without_a_launchd_job` | `tests/test_ship_watch.py::test_1156_the_gate_folder_outside_the_repo_is_found_without_a_launchd_job` |
| `tests/test_ship_watch.py::test_without_gates_a_gate_keyed_install_is_still_left_out_of_the_version_row` | `tests/test_ship_watch.py::test_without_gates_a_gate_keyed_install_is_still_left_out_of_the_version_row` |
| `tests/test_ship_watch.py::test_a_project_path_that_is_not_a_string_is_refused` | `tests/test_ship_watch.py::test_a_project_path_that_is_not_a_string_is_refused` |
| `tests/test_ship_watch.py::test_the_gate_checkout_is_found_beside_the_main_checkout` | `tests/test_ship_watch.py::test_the_gate_checkout_is_found_beside_the_main_checkout` |
| `tests/test_ship_watch.py::test_1156_a_gate_checkout_outside_the_repo_is_keyed_as_the_gates` | `tests/test_ship_watch.py::test_1156_a_gate_checkout_outside_the_repo_is_keyed_as_the_gates` |
| `tests/test_ship_watch.py::test_s031_16_a_gate_checkout_that_is_its_own_clone_is_a_project_not_unloaded` | `tests/test_ship_watch.py::test_s031_16_a_gate_checkout_that_is_its_own_clone_is_a_project_not_unloaded` |
| `tests/test_ship_watch.py::test_a_folder_outside_git_is_its_own_project` | `tests/test_ship_watch.py::test_a_folder_outside_git_is_its_own_project` |
| `tests/test_ship_watch.py::test_s011_1_every_json_line_adds_a_fix_and_keeps_the_rest` | `tests/test_ship_watch.py::test_s011_1_every_json_line_adds_a_fix_and_keeps_the_rest` |
| `tests/test_ship_watch.py::test_s011_2_every_action_state_is_fixed_and_a_fixed_row_needs_its_fix` | `tests/test_ship_watch.py::test_s011_2_every_action_state_is_fixed_and_a_fixed_row_needs_its_fix` |
| `tests/test_ship_watch.py::test_s011_3_each_fixed_state_carries_the_fix_behaviour_names` | `tests/test_ship_watch.py::test_s011_3_each_fixed_state_carries_the_fix_behaviour_names` |
| `tests/test_ship_watch.py::test_s011_4_a_failed_runs_fix_reruns_the_run_its_detail_links` | `tests/test_ship_watch.py::test_s011_4_a_failed_runs_fix_reruns_the_run_its_detail_links` |
| `tests/test_ship_watch.py::test_s011_5_a_missing_releases_fix_reruns_a_failed_publish_or_says_where_to_look` | `tests/test_ship_watch.py::test_s011_5_a_missing_releases_fix_reruns_a_failed_publish_or_says_where_to_look` |
| `tests/test_ship_watch.py::test_s011_7_open_prs_carry_a_fix_by_the_land_level` | `tests/test_ship_watch.py::test_s011_7_open_prs_carry_a_fix_by_the_land_level` |
| `tests/test_ship_watch.py::test_s040_9_the_land_autonomy_is_read` | `tests/test_ship_watch.py::test_s040_9_the_land_autonomy_is_read` |
| `tests/test_ship_watch.py::test_s040_9_a_land_autonomy_of_another_value_is_refused` | `tests/test_ship_watch.py::test_s040_9_a_land_autonomy_of_another_value_is_refused` |
| `tests/test_ship_watch.py::test_s040_9_an_open_hold_turns_land_act_into_propose` | `tests/test_ship_watch.py::test_s040_9_an_open_hold_turns_land_act_into_propose` |
| `tests/test_ship_watch.py::test_546_the_prs_open_row_carries_each_heads_sha_in_json_only` | `tests/test_ship_watch.py::test_546_the_prs_open_row_carries_each_heads_sha_in_json_only` |
| `tests/test_ship_watch.py::test_546_an_unreadable_head_sha_is_refused` | `tests/test_ship_watch.py::test_546_an_unreadable_head_sha_is_refused` |
| `tests/test_ship_watch.py::test_s011_8_every_fix_names_its_target_and_quotes_no_title` | `tests/test_ship_watch.py::test_s011_8_every_fix_names_its_target_and_quotes_no_title` |
| `tests/test_ship_watch.py::test_s011_8_a_proposals_fix_never_copies_a_shell_word_from_its_body` | `tests/test_ship_watch.py::test_s011_8_a_proposals_fix_never_copies_a_shell_word_from_its_body` |
| `tests/test_ship_watch.py::test_s011_9_the_table_prints_a_fix_line_unless_the_detail_ends_with_it` | `tests/test_ship_watch.py::test_s011_9_the_table_prints_a_fix_line_unless_the_detail_ends_with_it` |
| `tests/test_ship_watch.py::test_s014_10_an_open_upgrade_issue_with_nothing_on_it_is_an_action_row` | `tests/test_ship_watch.py::test_s014_10_an_open_upgrade_issue_with_nothing_on_it_is_an_action_row` |
| `tests/test_ship_watch.py::test_s014_10_the_detail_says_what_the_session_does_under_the_autonomy` | `tests/test_ship_watch.py::test_s014_10_the_detail_says_what_the_session_does_under_the_autonomy` |
| `tests/test_ship_watch.py::test_s014_10_observe_takes_up_no_upgrade_issue` | `tests/test_ship_watch.py::test_s014_10_observe_takes_up_no_upgrade_issue` |
| `tests/test_ship_watch.py::test_s014_10_not_now_or_an_open_pull_request_closing_it_waits` | `tests/test_ship_watch.py::test_s014_10_not_now_or_an_open_pull_request_closing_it_waits` |
| `tests/test_ship_watch.py::test_s014_10_needs_decision_waits_until_a_trusted_reply_then_reads_pending_again` | `tests/test_ship_watch.py::test_s014_10_needs_decision_waits_until_a_trusted_reply_then_reads_pending_again` |
| `tests/test_ship_watch.py::test_s014_10_needs_decision_joins_its_row_and_upgrade_issues_leave_the_issue_rows` | `tests/test_ship_watch.py::test_s014_10_needs_decision_joins_its_row_and_upgrade_issues_leave_the_issue_rows` |
| `tests/test_ship_watch.py::test_s014_10_d16_an_untrusted_upgrade_issue_stays_untrusted_for_an_unattended_gate` | `tests/test_ship_watch.py::test_s014_10_d16_an_untrusted_upgrade_issue_stays_untrusted_for_an_unattended_gate` |
| `tests/test_ship_watch.py::test_s014_10_d30_the_release_workflows_upgrade_issue_is_pending_for_an_unattended_gate` | `tests/test_ship_watch.py::test_s014_10_d30_the_release_workflows_upgrade_issue_is_pending_for_an_unattended_gate` |
| `tests/test_ship_watch.py::test_s014_10_without_upgrade_issues_the_intake_rows_are_unchanged` | `tests/test_ship_watch.py::test_s014_10_without_upgrade_issues_the_intake_rows_are_unchanged` |
| `tests/test_ship_watch.py::test_s014_10_an_issue_without_the_pair_first_or_the_label_is_triages` | `tests/test_ship_watch.py::test_s014_10_an_issue_without_the_pair_first_or_the_label_is_triages` |
| `tests/test_ship_watch.py::test_s014_12_a_pull_request_closed_unmerged_declines_and_a_merged_one_never_does` | `tests/test_ship_watch.py::test_s014_12_a_pull_request_closed_unmerged_declines_and_a_merged_one_never_does` |
| `tests/test_ship_watch.py::test_s014_10_the_upgrade_autonomy_is_read` | `tests/test_ship_watch.py::test_s014_10_the_upgrade_autonomy_is_read` |
| `tests/test_ship_watch.py::test_s014_10_an_upgrade_autonomy_of_another_value_is_refused` | `tests/test_ship_watch.py::test_s014_10_an_upgrade_autonomy_of_another_value_is_refused` |
| `tests/test_ship_watch.py::test_368_a_range_whose_pr_names_a_missing_number_still_lists_its_fixes` | `tests/test_ship_watch.py::test_368_a_range_whose_pr_names_a_missing_number_still_lists_its_fixes` |
| `tests/test_ship_watch.py::test_d69_the_watch_has_no_unannounced_row_and_the_gate_no_tier_8` | `tests/test_ship_watch.py::test_d69_the_watch_has_no_unannounced_row_and_the_gate_no_tier_8` |
| `tests/test_ship_watch.py::test_s160_d11_the_watch_reads_no_pre_release_notice` | `tests/test_ship_watch.py::test_s160_d11_the_watch_reads_no_pre_release_notice` |
| `tests/test_shipmill_link.py::test_s041_17_link_and_unlink_run_chains_py_with_whole_references` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_shipmill_link.py::test_s041_17_its_output_and_exit_code_pass_through` | struck: nothing runs `chains.py` as a process any more: the operation writes in process through the frame |
| `tests/test_shipmill_link.py::test_s041_17_a_malformed_reference_is_refused_before_anything_runs` | `tests/test_s171_link.py::test_s041_17_a_malformed_reference_is_refused_before_any_call` |
| `tests/test_shipmill_link.py::test_s041_17_link_runs_the_real_chains_py` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_shipmill_link.py::test_s041_18_link_on_a_pull_request_writes_its_line_alone_and_again_nothing` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_shipmill_link.py::test_s041_18_a_pull_request_takes_no_relation` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_shipmill_link.py::test_s041_19_unlink_removes_both_forms_and_again_nothing` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_shipmill_link.py::test_s041_19_unlink_leaves_a_depends_on_line_as_it_is` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_shipmill_link.py::test_s041_19_unlink_of_a_child_and_of_a_pull_request` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_shipmill_link.py::test_s041_19_unlinks_comment_takes_the_hold_up_so_triage_asks_no_link_again` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_shipmill_link.py::test_s041_19_a_refused_relation_with_nothing_to_remove_posts_nothing` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_shipmill_link.py::test_s041_20_show_reads_an_open_pull_requests_depends_on_lines_as_holds` | `tests/test_shipmill_link.py::test_s041_20_show_reads_an_open_pull_requests_depends_on_lines_as_holds` |
| `tests/test_shipmill_link.py::test_s041_21_a_pull_request_whose_line_names_an_open_item_is_parked_not_handed` | `tests/test_shipmill_link.py::test_s041_21_a_pull_request_whose_line_names_an_open_item_is_parked_not_handed` |
| `tests/test_shipmill_link.py::test_s041_21_after_with_person_and_to_merge_and_an_agents_draft_is_held` | `tests/test_shipmill_link.py::test_s041_21_after_with_person_and_to_merge_and_an_agents_draft_is_held` |
| `tests/test_shipmill_link.py::test_s041_21_the_gates_change_check_reads_each_pull_requests_body` | `tests/test_shipmill_link.py::test_s041_21_the_gates_change_check_reads_each_pull_requests_body` |
| `tests/test_shipmill_link.py::test_s041_23_an_agents_hold_comment_with_no_link_reads_blocked` | `tests/test_shipmill_link.py::test_s041_23_an_agents_hold_comment_with_no_link_reads_blocked` |
| `tests/test_shipmill_link.py::test_1976_a_relay_is_no_agents_hold_and_its_note_holds_nothing` | `tests/test_shipmill_link.py::test_1976_a_relay_is_no_agents_hold_and_its_note_holds_nothing` |
| `tests/test_shipmill_link.py::test_s041_23_the_script_reads_a_hold_comment_on_an_issue_and_on_a_pull_request_as_blocked` | `tests/test_shipmill_link.py::test_s041_23_the_script_reads_a_hold_comment_on_an_issue_and_on_a_pull_request_as_blocked` |
| `tests/test_shipmill_link.py::test_s041_23_the_watch_status_and_gate_count_it_as_a_triage_action` | `tests/test_shipmill_link.py::test_s041_23_the_watch_status_and_gate_count_it_as_a_triage_action` |
| `tests/test_shipmill_link.py::test_s041_24_the_skills_record_a_hold_with_shipmill_link` | `tests/test_shipmill_link.py::test_s041_24_the_skills_record_a_hold_with_shipmill_link` |
| `tests/test_spec_unsplit.py::test_s053_11_an_approved_spec_nobody_split_is_an_issues_row_with_triage_as_its_fix` | `tests/test_spec_unsplit.py::test_s053_11_an_approved_spec_nobody_split_is_an_issues_row_with_triage_as_its_fix` |
| `tests/test_spec_unsplit.py::test_s053_11_the_spec_rows_read_nothing_of_github_when_every_approved_spec_is_split` | `tests/test_spec_unsplit.py::test_s053_11_the_spec_rows_read_nothing_of_github_when_every_approved_spec_is_split` |
| `tests/test_spec_unsplit.py::test_s053_11_a_spec_no_merged_pull_request_added_is_still_reported` | `tests/test_spec_unsplit.py::test_s053_11_a_spec_no_merged_pull_request_added_is_still_reported` |
| `tests/test_spec_unsplit.py::test_s053_11_a_tier_6_read_reports_it_and_exits_1` | `tests/test_spec_unsplit.py::test_s053_11_a_tier_6_read_reports_it_and_exits_1` |
| `tests/test_spec_unsplit.py::test_s053_12_an_approved_spec_an_open_issue_follows_is_no_row` | `tests/test_spec_unsplit.py::test_s053_12_an_approved_spec_an_open_issue_follows_is_no_row` |
| `tests/test_spec_unsplit.py::test_s053_12_an_issue_that_follows_something_else_leaves_the_row` | `tests/test_spec_unsplit.py::test_s053_12_an_issue_that_follows_something_else_leaves_the_row` |
| `tests/test_spec_unsplit.py::test_s053_12_a_shallow_clone_is_refused_not_read_as_the_wrong_pull_request` | `tests/test_spec_unsplit.py::test_s053_12_a_shallow_clone_is_refused_not_read_as_the_wrong_pull_request` |
| `tests/test_spec_unsplit.py::test_s053_12_a_draft_built_or_split_spec_is_no_row` | `tests/test_spec_unsplit.py::test_s053_12_a_draft_built_or_split_spec_is_no_row` |
| `tests/test_spec_unsplit.py::test_s053_12_triage_state_prints_the_specs_an_open_issue_links` | `tests/test_spec_unsplit.py::test_s053_12_triage_state_prints_the_specs_an_open_issue_links` |
| `tests/test_spec_unsplit.py::test_s053_13_the_gate_takes_spec_unsplit_up_in_tier_6_after_the_states_before_it` | `tests/test_spec_unsplit.py::test_s053_13_the_gate_takes_spec_unsplit_up_in_tier_6_after_the_states_before_it` |
| `tests/test_spec_unsplit.py::test_s053_13_the_session_is_handed_the_spec_and_github_issue_triage` | `tests/test_spec_unsplit.py::test_s053_13_the_session_is_handed_the_spec_and_github_issue_triage` |
| `tests/test_spec_unsplit.py::test_s053_13_shipmill_status_lists_it_to_split` | `tests/test_spec_unsplit.py::test_s053_13_shipmill_status_lists_it_to_split` |
| `tests/test_spec_unsplit.py::test_s053_14_the_spec_gate_opens_a_spec_pr_with_spec_open_and_takes_spec_unsplit_up` | `tests/test_spec_unsplit.py::test_s053_14_the_spec_gate_opens_a_spec_pr_with_spec_open_and_takes_spec_unsplit_up` |
| `tests/test_spec_unsplit.py::test_s053_14_the_skills_list_the_row` | `tests/test_spec_unsplit.py::test_s053_14_the_skills_list_the_row` |
| `tests/test_state_table_package.py::test_s127_7_issue_lines_is_gone` | `tests/test_state_table_package.py::test_s127_7_issue_lines_is_gone` |
| `tests/test_state_table_package.py::test_s127_7_every_open_states_bucket_is_the_one_it_read_on_main` | `tests/test_state_table_package.py::test_s127_7_every_open_states_bucket_is_the_one_it_read_on_main` |
| `tests/test_state_table_package.py::test_s127_7_the_pictures_issue_groups_are_unchanged` | `tests/test_state_table_package.py::test_s127_7_the_pictures_issue_groups_are_unchanged` |
| `tests/test_state_table_package.py::test_s127_7_the_specs_step_and_holder_table` | `tests/test_state_table_package.py::test_s127_7_the_specs_step_and_holder_table` |
| `tests/test_state_table_package.py::test_s127_7_a_state_the_table_doesnt_name_reads_open` | `tests/test_state_table_package.py::test_s127_7_a_state_the_table_doesnt_name_reads_open` |
| `tests/test_state_table_package.py::test_s127_8_the_stage_is_the_states_step` | `tests/test_state_table_package.py::test_s127_8_the_stage_is_the_states_step` |
| `tests/test_state_table_package.py::test_s127_11_the_package_reads_the_wheels_triage_state_through_one_loader` | `tests/test_state_table_package.py::test_s127_11_the_package_reads_the_wheels_triage_state_through_one_loader` |
| `tests/test_state_table_package.py::test_s127_11_a_row_with_an_unknown_holder_or_step_raises_at_load` | `tests/test_state_table_package.py::test_s127_11_a_row_with_an_unknown_holder_or_step_raises_at_load` |
| `tests/test_state_table_package.py::test_s127_11_a_state_named_twice_raises_at_load` | `tests/test_state_table_package.py::test_s127_11_a_state_named_twice_raises_at_load` |
| `tests/test_state_triage.py::test_s169_19_the_answer_is_one_object_with_every_field_of_a_row` | `tests/test_state_triage.py::test_s169_19_the_answer_is_one_object_with_every_field_of_a_row` |
| `tests/test_state_triage.py::test_s169_19_nothing_to_do_exits_0` | `tests/test_state_triage.py::test_s169_19_nothing_to_do_exits_0` |
| `tests/test_state_triage.py::test_s169_19_the_room_is_a_field_of_the_answer` | `tests/test_state_triage.py::test_s169_19_the_room_is_a_field_of_the_answer` |
| `tests/test_state_triage.py::test_s169_19_the_text_has_a_line_per_issue` | `tests/test_state_triage.py::test_s169_19_the_text_has_a_line_per_issue` |
| `tests/test_state_triage.py::test_s169_19_the_old_readers_get_a_line_per_row_without_the_fields_that_dont_apply` | `tests/test_state_triage.py::test_s169_19_the_old_readers_get_a_line_per_row_without_the_fields_that_dont_apply` |
| `tests/test_state_triage.py::test_s169_19_a_run_with_no_answer_is_no_empty_read_for_an_old_reader` | struck: no reader runs `state triage` as a child and reads its answer; that reading went with its last reader (#3487) |
| `tests/test_state_triage.py::test_s169_19_a_commit_that_names_the_issue_only_mid_line_still_reads_suspect_close` | `tests/test_state_triage.py::test_s169_19_a_commit_that_names_the_issue_only_mid_line_still_reads_suspect_close` |
| `tests/test_state_triage.py::test_s169_19_a_failed_gh_call_is_a_refusal_with_ghs_words` | `tests/test_state_triage.py::test_s169_19_a_failed_gh_call_is_a_refusal_with_ghs_words` |
| `tests/test_state_triage.py::test_s169_19_a_bad_argument_is_refused_before_any_read` | `tests/test_state_triage.py::test_s169_19_a_bad_argument_is_refused_before_any_read` |
| `tests/test_state_triage.py::test_s169_19_settings_it_cant_read_refuse_the_read` | `tests/test_state_triage.py::test_s169_19_settings_it_cant_read_refuse_the_read` |
| `tests/test_state_triage.py::test_s169_19_status_refuses_an_answer_it_cant_read` | struck: status reads `state triage` in its process, so there is no printed answer to read |
| `tests/test_state_triage.py::test_s169_19_the_fleet_queue_reads_an_answer_it_cant_read_as_the_repos_error` | `tests/test_state_triage.py::test_s169_19_the_fleet_queue_reads_an_answer_it_cant_read_as_the_repos_error` |
| `tests/test_state_triage.py::test_s169_19_no_other_module_runs_the_command` | `tests/test_state_triage.py::test_s169_19_no_other_module_runs_the_command` |
| `tests/test_state_triage.py::test_s169_19_the_watch_has_the_triage_read_its_own_config_never_the_checkouts` | `tests/test_state_triage.py::test_s169_19_the_watch_has_the_triage_read_its_own_config_never_the_checkouts` |
| `tests/test_state_triage.py::test_s169_19_the_config_given_is_read_in_the_checkouts_place` | `tests/test_state_triage.py::test_s169_19_the_config_given_is_read_in_the_checkouts_place` |
| `tests/test_state_triage.py::test_s169_19_a_config_given_that_cant_be_read_is_refused` | `tests/test_state_triage.py::test_s169_19_a_config_given_that_cant_be_read_is_refused` |
| `tests/test_state_triage.py::test_s169_19_the_direction_and_its_product_stay_the_checkouts` | `tests/test_state_triage.py::test_s169_19_the_direction_and_its_product_stay_the_checkouts` |
| `tests/test_state_triage.py::test_s169_19_the_fleet_queue_hands_the_clones_config_to_the_triage_read` | `tests/test_state_triage.py::test_s169_19_the_fleet_queue_hands_the_clones_config_to_the_triage_read` |
| `tests/test_state_triage.py::test_s169_19_status_has_the_triage_read_the_config_of_the_repo_it_was_given` | `tests/test_state_triage.py::test_s169_19_status_has_the_triage_read_the_config_of_the_repo_it_was_given` |
| `tests/test_state_triage.py::test_s169_19_a_row_whose_number_is_none_is_refused` | struck: status reads `state triage` in its process, so there is no printed answer to read |
| `tests/test_state_triage.py::test_s169_19_refusals_of_another_shape_are_still_a_refusal` | struck: no reader runs `state triage` as a child and reads its answer; that reading went with its last reader (#3487) |
| `tests/test_status_autonomy.py::test_s040_10_the_autonomy_line_follows_the_repo_line_with_every_stage` | `tests/test_status_autonomy.py::test_s040_10_the_autonomy_line_follows_the_repo_line_with_every_stage` |
| `tests/test_status_autonomy.py::test_s040_10_a_held_stage_says_so_and_the_hold_line_keeps_its_fix` | `tests/test_status_autonomy.py::test_s040_10_a_held_stage_says_so_and_the_hold_line_keeps_its_fix` |
| `tests/test_status_autonomy.py::test_s040_10_a_stage_from_the_prompt_says_so_with_the_upgrade_as_its_fix` | struck: the prompt's words set no level, so no stage comes from the prompt (D-232, #3490) |
| `tests/test_status_autonomy.py::test_s040_10_status_reads_the_checkouts_autonomy_and_the_prompt` | `tests/test_status_autonomy.py::test_s040_10_status_reads_the_autonomy_committed_at_origin_head` |
| `tests/test_status_autonomy.py::test_s040_10_status_refuses_environments_shipmill_autonomy_refuses` | `tests/test_status_autonomy.py::test_s040_10_status_refuses_environments_shipmill_autonomy_refuses` |
| `tests/test_status_autonomy.py::test_s040_10_json_carries_the_same_stages_after_watch_states_lines` | `tests/test_status_autonomy.py::test_s040_10_json_carries_every_stage_under_the_hold_its_rows_show` |
| `tests/test_status_autonomy.py::test_s040_11_under_observe_open_pull_requests_wait_on_you_with_the_land_fix` | `tests/test_status_autonomy.py::test_s040_11_under_observe_open_pull_requests_wait_on_you_with_the_land_fix` |
| `tests/test_status_autonomy.py::test_s040_11_under_propose_the_ready_ones_wait_on_you_to_merge_and_the_rest_are_the_gates` | `tests/test_status_autonomy.py::test_s040_11_under_propose_the_ready_ones_wait_on_you_to_merge_and_the_rest_are_the_gates` |
| `tests/test_status_autonomy.py::test_s061_11_status_reads_watch_states_to_merge_part_as_before` | `tests/test_status_autonomy.py::test_s061_11_status_reads_watch_states_to_merge_part_as_before` |
| `tests/test_status_autonomy.py::test_s040_11_under_act_every_open_pull_request_is_the_gates_work` | `tests/test_status_autonomy.py::test_s040_11_under_act_every_open_pull_request_is_the_gates_work` |
| `tests/test_status_autonomy.py::test_s040_11_the_ready_label_comes_from_the_one_pull_request_read` | `tests/test_status_autonomy.py::test_s040_11_the_ready_label_comes_from_the_one_pull_request_read` |
| `tests/test_status_fix.py::test_s011_12_every_stuck_or_waiting_reason_has_a_fix_the_summary_shows` | `tests/test_status_fix.py::test_s011_12_every_stuck_or_waiting_reason_has_a_fix_the_summary_shows` |
| `tests/test_status_fix.py::test_s011_12_a_reason_without_a_fix_cant_be_built` | `tests/test_status_fix.py::test_s011_12_a_reason_without_a_fix_cant_be_built` |
| `tests/test_status_fix.py::test_s011_12_a_group_sharing_a_fix_shows_it_once_after_its_last_item` | `tests/test_status_fix.py::test_s011_12_a_group_sharing_a_fix_shows_it_once_after_its_last_item` |
| `tests/test_status_fix.py::test_s011_12_each_item_with_its_own_fix_shows_it_after_that_item` | `tests/test_status_fix.py::test_s011_12_each_item_with_its_own_fix_shows_it_after_that_item` |
| `tests/test_status_fix.py::test_s011_12_a_row_under_other_shows_its_fix_and_rows_read_the_fix_field` | `tests/test_status_fix.py::test_s011_12_a_row_under_other_shows_its_fix_and_rows_read_the_fix_field` |
| `tests/test_status_fix.py::test_s011_12_a_stuck_row_takes_the_watchs_fix_or_names_the_watch_without_one` | `tests/test_status_fix.py::test_s011_12_a_stuck_row_takes_the_watchs_fix_or_names_the_watch_without_one` |
| `tests/test_status_fix.py::test_s011_13_the_landing_line_carries_the_fix_only_when_no_gate_lands` | `tests/test_status_fix.py::test_s011_13_the_landing_line_carries_the_fix_only_when_no_gate_lands` |
| `tests/test_status_fix.py::test_s011_14_each_gate_problem_has_its_fix` | `tests/test_status_fix.py::test_s011_14_each_gate_problem_has_its_fix` |
| `tests/test_status_fix.py::test_s031_15_a_lagging_install_is_a_row_with_its_fix_and_no_gate_pause` | `tests/test_status_fix.py::test_s031_15_a_lagging_install_is_a_row_with_its_fix_and_no_gate_pause` |
| `tests/test_status_fix.py::test_s031_16_status_names_the_unloaded_install_with_the_entry_to_delete` | `tests/test_status_fix.py::test_s031_16_status_names_the_unloaded_install_with_the_entry_to_delete` |
| `tests/test_status_fix.py::test_s031_17_status_reports_the_gates_lagging_cli_with_its_fix` | `tests/test_status_fix.py::test_s031_17_status_reports_the_gates_lagging_cli_with_its_fix` |
| `tests/test_status_fix.py::test_597_status_reports_a_current_gate_on_v0_with_its_rewrite` | `tests/test_status_fix.py::test_597_status_reports_a_current_gate_on_v0_with_its_rewrite` |
| `tests/test_status_fix.py::test_s026_16_a_gate_paused_on_a_failed_hook_self_test_waits_on_you_with_the_fix` | struck: the gate tests no hooks (D-244) |
| `tests/test_status_fix.py::test_a_gate_paused_on_a_failed_claude_login_waits_on_you_with_the_login` | `tests/test_status_fix.py::test_a_gate_paused_on_a_failed_claude_login_waits_on_you_with_the_login` |
| `tests/test_status_fix.py::test_2497_status_reads_no_pypi_hold_from_the_gates_last_line` | `tests/test_status_fix.py::test_2497_status_reads_no_pypi_hold_from_the_gates_last_line` |
| `tests/test_status_fix.py::test_a_gate_without_claude_on_its_path_names_the_install_not_the_login` | `tests/test_status_fix.py::test_a_gate_without_claude_on_its_path_names_the_install_not_the_login` |
| `tests/test_status_fix.py::test_a_gate_whose_sessions_end_dead_is_stuck_with_the_fix` | `tests/test_status_fix.py::test_a_gate_whose_sessions_end_dead_is_stuck_with_the_fix` |
| `tests/test_status_fix.py::test_s011_14_a_job_without_a_log_points_at_launchd` | `tests/test_status_fix.py::test_s011_14_a_job_without_a_log_points_at_launchd` |
| `tests/test_status_fix.py::test_s011_15_an_outdated_cli_names_the_form_installed` | `tests/test_status_fix.py::test_s011_15_an_outdated_cli_names_the_form_installed` |
| `tests/test_status_fix.py::test_s011_16_the_repo_line_pulls_in_the_checkout_named` | `tests/test_status_fix.py::test_s011_16_the_repo_line_pulls_in_the_checkout_named` |
| `tests/test_status_fix.py::test_s011_16_the_repo_lines_fix_catches_up_off_the_default_branch_too` | `tests/test_status_fix.py::test_s011_16_the_repo_lines_fix_catches_up_off_the_default_branch_too` |
| `tests/test_status_fix.py::test_s009_17_694_the_repo_line_reads_the_policys_branch_not_an_older_github_default` | `tests/test_status_fix.py::test_s009_17_694_the_repo_line_reads_the_policys_branch_not_an_older_github_default` |
| `tests/test_status_fix.py::test_s011_17_a_pull_request_to_land_says_what_keeps_it` | `tests/test_status_fix.py::test_s011_17_a_pull_request_to_land_says_what_keeps_it` |
| `tests/test_status_fix.py::test_s011_11_status_reruns_a_transient_gh_read_once` | `tests/test_status_fix.py::test_s011_11_status_reruns_a_transient_gh_read_once` |
| `tests/test_status_fix.py::test_s011_11_status_says_rerun_after_a_second_transient_failure` | `tests/test_status_fix.py::test_s011_11_status_says_rerun_after_a_second_transient_failure` |
| `tests/test_status_fix.py::test_s011_11_status_never_reruns_an_auth_or_not_found_failure` | `tests/test_status_fix.py::test_s011_11_status_never_reruns_an_auth_or_not_found_failure` |
| `tests/test_status_fix.py::test_s011_17_the_pull_request_read_asks_for_the_merge_state` | `tests/test_status_fix.py::test_s011_17_the_pull_request_read_asks_for_the_merge_state` |
| `tests/test_status_fix.py::test_s011_18_in_progress_names_its_pull_requests_and_parked_says_why` | `tests/test_status_fix.py::test_s011_18_in_progress_names_its_pull_requests_and_parked_says_why` |
| `tests/test_status_fix.py::test_a_parked_issues_native_marks_and_parent_progress_read_plainly` | `tests/test_status_fix.py::test_a_parked_issues_native_marks_and_parent_progress_read_plainly` |
| `tests/test_status_fix.py::test_s011_18_no_title_reaches_the_summary` | `tests/test_status_fix.py::test_s011_18_no_title_reaches_the_summary` |
| `tests/test_status_fix.py::test_s011_19_each_draft_names_the_command_that_readies_it` | `tests/test_status_fix.py::test_s011_19_each_draft_names_the_command_that_readies_it` |
| `tests/test_status_goal_states.py::test_2225_an_unreadable_plan_state_row_is_refused` | `tests/test_status_goal_states.py::test_2225_an_unreadable_plan_state_row_is_refused` |
| `tests/test_status_goal_states.py::test_2009_an_unreadable_opportunity_state_row_is_refused` | `tests/test_status_goal_states.py::test_2009_an_unreadable_opportunity_state_row_is_refused` |
| `tests/test_status_item.py::test_s088_7_a_triaged_line_carries_its_verdict_only_when_the_skills_write_it` | `tests/test_status_item.py::test_s088_7_a_triaged_line_carries_its_verdict_only_when_the_skills_write_it` |
| `tests/test_status_item.py::test_s088_7_triage_state_prints_the_verdict_on_a_triaged_line_only` | `tests/test_status_item.py::test_s088_7_triage_state_prints_the_verdict_on_a_triaged_line_only` |
| `tests/test_status_item.py::test_s088_8_the_parked_line_says_a_triaged_issues_verdict` | `tests/test_status_item.py::test_s088_8_the_parked_line_says_a_triaged_issues_verdict` |
| `tests/test_status_item.py::test_s088_8_a_verdict_triage_state_doesnt_write_is_refused` | `tests/test_status_item.py::test_s088_8_a_verdict_triage_state_doesnt_write_is_refused` |
| `tests/test_status_item_titles.py::test_s104_7_a_title_is_cut_at_80_characters_with_its_control_characters_dropped` | `tests/test_status_item_titles.py::test_s104_7_a_title_is_cut_at_80_characters_with_its_control_characters_dropped` |
| `tests/test_status_item_titles.py::test_s104_7_a_title_of_another_type_fails_the_read` | `tests/test_status_item_titles.py::test_s104_7_a_title_of_another_type_fails_the_read` |
| `tests/test_status_picture.py::test_s009_2_a_broken_pipeline_row_is_stuck` | `tests/test_status_picture.py::test_s009_2_a_broken_pipeline_row_is_stuck` |
| `tests/test_status_picture.py::test_s009_3_a_gate_that_isnt_ticking_is_stuck` | `tests/test_status_picture.py::test_s009_3_a_gate_that_isnt_ticking_is_stuck` |
| `tests/test_status_picture.py::test_s009_3_a_gate_after_sleep_or_before_its_first_run_isnt_stuck` | `tests/test_status_picture.py::test_s009_3_a_gate_after_sleep_or_before_its_first_run_isnt_stuck` |
| `tests/test_status_picture.py::test_s009_3_no_job_on_this_host_waits_on_you_rather_than_stuck` | `tests/test_status_picture.py::test_s009_3_no_job_on_this_host_waits_on_you_rather_than_stuck` |
| `tests/test_status_picture.py::test_s009_3_the_log_failure_after_a_decision_is_its_last_line` | `tests/test_status_picture.py::test_s009_3_the_log_failure_after_a_decision_is_its_last_line` |
| `tests/test_status_picture.py::test_s009_3_a_traceback_shows_its_error_and_a_named_exit_code_is_still_a_number` | `tests/test_status_picture.py::test_s009_3_a_traceback_shows_its_error_and_a_named_exit_code_is_still_a_number` |
| `tests/test_status_picture.py::test_s009_4_a_failed_app_check_is_stuck_and_shown` | `tests/test_status_picture.py::test_s009_4_a_failed_app_check_is_stuck_and_shown` |
| `tests/test_status_picture.py::test_s009_4_an_app_key_missing_on_this_host_is_not_a_failure` | `tests/test_status_picture.py::test_s009_4_an_app_key_missing_on_this_host_is_not_a_failure` |
| `tests/test_status_picture.py::test_s009_5_what_a_person_owes_waits_on_you` | `tests/test_status_picture.py::test_s009_5_what_a_person_owes_waits_on_you` |
| `tests/test_status_picture.py::test_s009_6_agent_work_or_a_gate_session_or_a_run_is_working` | `tests/test_status_picture.py::test_s009_6_agent_work_or_a_gate_session_or_a_run_is_working` |
| `tests/test_status_picture.py::test_s009_13_a_row_the_report_doesnt_place_is_printed_under_other` | `tests/test_status_picture.py::test_s009_13_a_row_the_report_doesnt_place_is_printed_under_other` |
| `tests/test_status_picture.py::test_a_tag_cut_before_the_first_pypi_upload_is_no_problem_and_not_under_other` | `tests/test_status_picture.py::test_a_tag_cut_before_the_first_pypi_upload_is_no_problem_and_not_under_other` |
| `tests/test_status_picture.py::test_s009_13_a_row_the_sessions_line_shows_is_not_under_other_too` | `tests/test_status_picture.py::test_s009_13_a_row_the_sessions_line_shows_is_not_under_other_too` |
| `tests/test_status_picture.py::test_s009_14_rows_json_and_the_exit_code_stay_spec_008s` | `tests/test_status_picture.py::test_s009_14_rows_json_and_the_exit_code_stay_spec_008s` |
| `tests/test_status_picture.py::test_s009_15_with_the_app_the_reads_pass_its_bot_login` | `tests/test_status_picture.py::test_s009_15_with_the_app_the_reads_pass_its_bot_login` |
| `tests/test_status_picture.py::test_s009_27_rows_and_json_read_the_apps_question_as_answered` | `tests/test_status_picture.py::test_s009_27_rows_reads_with_the_apps_bot_login` |
| `tests/test_status_picture.py::test_s009_27_without_an_app_id_or_its_key_rows_and_json_read_as_before` | `tests/test_status_picture.py::test_s009_27_without_an_app_id_or_its_key_rows_and_json_read_as_before` |
| `tests/test_status_picture.py::test_s009_27_a_refused_login_read_warns_and_reads_as_before` | `tests/test_status_picture.py::test_s009_27_a_refused_login_read_says_so_and_reads_as_before` |
| `tests/test_status_picture.py::test_s009_27_the_login_reads_with_the_key_the_app_check_would_use` | `tests/test_status_picture.py::test_s009_27_the_login_reads_with_the_key_the_app_check_would_use` |
| `tests/test_status_picture.py::test_s009_27_a_failed_app_check_still_reads_with_the_bot_login` | `tests/test_status_picture.py::test_s009_27_a_failed_app_check_still_reads_with_the_bot_login` |
| `tests/test_status_picture.py::test_s009_16_the_heading_is_the_repo_its_link_and_the_verdict_with_no_reasons_list` | `tests/test_status_picture.py::test_s009_16_the_heading_is_the_repo_its_link_and_the_verdict_with_no_reasons_list` |
| `tests/test_status_picture.py::test_s009_16_the_whole_summary_reads_as_the_spec_shows_it` | `tests/test_status_picture.py::test_s009_16_the_whole_summary_reads_as_the_spec_shows_it` |
| `tests/test_status_picture.py::test_s009_16_each_reason_is_a_line_of_the_summary` | `tests/test_status_picture.py::test_s009_16_each_reason_is_a_line_of_the_summary` |
| `tests/test_status_picture.py::test_s009_16_the_gate_reasons_are_lines_too` | `tests/test_status_picture.py::test_s009_16_the_gate_reasons_are_lines_too` |
| `tests/test_status_picture.py::test_s009_17_the_repo_line_compares_local_with_github` | `tests/test_status_picture.py::test_s009_17_the_repo_line_compares_local_with_github` |
| `tests/test_status_picture.py::test_s009_17_the_repo_line_names_the_version_and_the_release_problem` | `tests/test_status_picture.py::test_s009_17_the_repo_line_names_the_version_and_the_release_problem` |
| `tests/test_status_picture.py::test_a_failing_plan_is_stuck_and_named_on_the_repo_line` | `tests/test_status_picture.py::test_a_failing_plan_is_stuck_and_named_on_the_repo_line` |
| `tests/test_status_picture.py::test_s009_17_a_repo_without_a_release_workflow_says_so_and_is_no_reason` | `tests/test_status_picture.py::test_s009_17_a_repo_without_a_release_workflow_says_so_and_is_no_reason` |
| `tests/test_status_picture.py::test_s009_18_each_item_has_its_own_link_never_a_search` | `tests/test_status_picture.py::test_s009_18_each_item_has_its_own_link_never_a_search` |
| `tests/test_status_picture.py::test_s009_18_an_untrusted_pull_request_links_to_the_pull` | `tests/test_status_picture.py::test_s009_18_an_untrusted_pull_request_links_to_the_pull` |
| `tests/test_status_picture.py::test_s009_19_open_issues_and_pull_requests_are_counted_with_the_list_link` | `tests/test_status_picture.py::test_s009_19_open_issues_and_pull_requests_are_counted_with_the_list_link` |
| `tests/test_status_picture.py::test_s009_20_the_gate_line_reads_ok_or_the_problem` | `tests/test_status_picture.py::test_s009_20_the_gate_line_reads_ok_or_the_problem` |
| `tests/test_status_picture.py::test_s009_21_the_mode_and_github_app_lines` | `tests/test_status_picture.py::test_s009_21_the_mode_and_github_app_lines` |
| `tests/test_status_picture.py::test_s009_22_the_shipmill_line_shows_the_version_and_the_updates` | `tests/test_status_picture.py::test_s009_22_the_shipmill_line_shows_the_version_and_the_updates` |
| `tests/test_status_picture.py::test_s009_23_empty_lines_are_dropped_and_the_fixed_ones_always_shown` | `tests/test_status_picture.py::test_s009_23_empty_lines_are_dropped_and_the_fixed_ones_always_shown` |
| `tests/test_status_picture.py::test_s009_23_gate_sessions_and_runs_are_counted_with_their_links` | `tests/test_status_picture.py::test_s009_23_gate_sessions_and_runs_are_counted_with_their_links` |
| `tests/test_status_picture.py::test_s009_24_open_pull_requests_are_listed_to_land_newest_first` | `tests/test_status_picture.py::test_s009_24_open_pull_requests_are_listed_to_land_newest_first` |
| `tests/test_status_picture.py::test_s009_24_an_unreadable_pull_request_row_fails` | `tests/test_status_picture.py::test_s009_24_an_unreadable_pull_request_row_fails` |
| `tests/test_status_picture.py::test_s009_25_the_landing_line_says_whether_the_gate_lands_pull_requests` | `tests/test_status_picture.py::test_s009_25_the_landing_line_says_whether_the_gate_lands_pull_requests` |
| `tests/test_status_picture.py::test_s009_26_pull_requests_no_gate_lands_wait_on_you` | `tests/test_status_picture.py::test_s009_26_pull_requests_no_gate_lands_wait_on_you` |
| `tests/test_status_picture.py::test_s009_26_pull_requests_the_gate_lands_are_work_not_waiting` | `tests/test_status_picture.py::test_s009_26_pull_requests_the_gate_lands_are_work_not_waiting` |
| `tests/test_status_picture.py::test_a_person_items_session_work_is_listed_to_triage` | `tests/test_status_picture.py::test_a_person_items_session_work_is_listed_to_triage` |
| `tests/test_status_picture.py::test_s042_8_a_parent_whose_check_is_due_or_failed_is_listed_to_triage` | `tests/test_status_picture.py::test_s042_8_a_parent_whose_check_is_due_or_failed_is_listed_to_triage` |
| `tests/test_status_picture.py::test_a_person_item_with_its_person_is_parked_with_the_logins_it_waits_on` | `tests/test_status_picture.py::test_a_person_item_with_its_person_is_parked_with_the_logins_it_waits_on` |
| `tests/test_status_picture.py::test_853_a_persons_pull_request_is_parked_with_whom_it_waits_on_not_to_land` | `tests/test_status_picture.py::test_853_a_persons_pull_request_is_parked_with_whom_it_waits_on_not_to_land` |
| `tests/test_status_picture.py::test_a_person_items_close_to_check_is_listed_with_suspect_close_and_not_open` | `tests/test_status_picture.py::test_a_person_items_close_to_check_is_listed_with_suspect_close_and_not_open` |
| `tests/test_status_picture.py::test_a_chain_item_without_a_gate_waits_on_you_with_its_fix` | `tests/test_status_picture.py::test_a_chain_item_without_a_gate_waits_on_you_with_its_fix` |
| `tests/test_status_picture.py::test_a_chain_walk_that_fails_waits_on_you_with_its_fix` | `tests/test_status_picture.py::test_a_chain_walk_that_fails_waits_on_you_with_its_fix` |
| `tests/test_status_picture.py::test_status_reads_a_with_person_lines_assignees_and_refuses_one_without` | `tests/test_status_picture.py::test_status_reads_a_with_person_lines_assignees_and_refuses_one_without` |
| `tests/test_status_picture.py::test_s030_15_a_closed_vetoed_issue_says_closed_and_is_not_counted_open` | `tests/test_status_picture.py::test_s030_15_a_closed_vetoed_issue_says_closed_and_is_not_counted_open` |
| `tests/test_status_picture.py::test_status_places_every_state_triage_state_acts_on` | `tests/test_status_picture.py::test_status_places_every_state_triage_state_acts_on` |
| `tests/test_status_placed.py::test_1824_every_watch_state_is_placed_or_left_to_other_on_purpose` | `tests/test_status_placed.py::test_1824_every_watch_state_is_placed_or_left_to_other_on_purpose` |
| `tests/test_status_placed.py::test_1824_both_lists_name_only_states_watch_state_prints` | `tests/test_status_placed.py::test_1824_both_lists_name_only_states_watch_state_prints` |
| `tests/test_status_placed.py::test_1824_the_collector_reads_every_kind_of_call` | `tests/test_status_placed.py::test_1824_the_collector_reads_every_kind_of_call` |
| `tests/test_status_placed.py::test_1824_a_row_left_to_other_shows_there` | `tests/test_status_placed.py::test_1824_a_row_left_to_other_shows_there` |
| `tests/test_status_placed.py::test_1824_a_placed_row_never_shows_under_other` | `tests/test_status_placed.py::test_1824_a_placed_row_never_shows_under_other` |
| `tests/test_status_plan_filed.py::test_1724_the_watch_carries_an_unlinked_filed_plan_report_only` | `tests/test_status_plan_filed.py::test_1724_the_watch_carries_an_unlinked_filed_plan_report_only` |
| `tests/test_status_plan_filed.py::test_1724_the_plan_filed_row_trusts_a_plan_as_plan_open_does` | `tests/test_status_plan_filed.py::test_1724_the_plan_filed_row_trusts_a_plan_as_plan_open_does` |
| `tests/test_status_plan_filed.py::test_1724_once_its_work_closed_the_plans_row_reads_plan_done` | `tests/test_status_plan_filed.py::test_1724_once_its_work_closed_the_plans_row_reads_plan_done` |
| `tests/test_status_plan_filed_summary.py::test_1787_a_plan_filed_row_lists_nothing_under_other` | `tests/test_status_plan_filed_summary.py::test_1787_a_plan_filed_row_lists_nothing_under_other` |
| `tests/test_status_plan_hold.py::test_s098_12_status_waits_on_you_only_for_the_rechecked_plan` | `tests/test_status_plan_hold.py::test_s098_12_status_waits_on_you_only_for_the_rechecked_plan` |
| `tests/test_status_plan_question.py::test_a_plan_with_a_question_waits_on_the_question_alone` | `tests/test_status_plan_question.py::test_a_plan_with_a_question_waits_on_the_question_alone` |
| `tests/test_status_plan_waits.py::test_an_open_plan_reads_as_the_queue_reads_it` | `tests/test_status_plan_waits.py::test_an_open_plan_reads_as_the_queue_reads_it` |
| `tests/test_status_plan_waits.py::test_an_open_plan_is_never_an_action_of_the_gate` | `tests/test_status_plan_waits.py::test_an_open_plan_is_never_an_action_of_the_gate` |
| `tests/test_status_plan_waits.py::test_intake_names_a_plans_openers_association` | `tests/test_status_plan_waits.py::test_intake_names_a_plans_openers_association` |
| `tests/test_status_plan_waits.py::test_status_waits_on_you_for_an_open_plan` | `tests/test_status_plan_waits.py::test_status_waits_on_you_for_an_open_plan` |
| `tests/test_status_plan_waits.py::test_status_refuses_an_unreadable_plan_row` | `tests/test_status_plan_waits.py::test_status_refuses_an_unreadable_plan_row` |
| `tests/test_status_records.py::test_s094_3_waits_on_names_the_open_targets` | `tests/test_status_records.py::test_s094_3_waits_on_names_the_open_targets` |
| `tests/test_status_records.py::test_s094_4_an_item_assigned_to_the_maintainer_waits_on_them` | `tests/test_status_records.py::test_s094_4_an_item_assigned_to_the_maintainer_waits_on_them` |
| `tests/test_status_records.py::test_s094_5_the_first_holder_in_order` | `tests/test_status_records.py::test_s094_5_the_first_holder_in_order` |
| `tests/test_status_records.py::test_s094_6_opportunities_and_plans_are_marked_to_accept` | `tests/test_status_records.py::test_s094_6_opportunities_and_plans_are_marked_to_accept` |
| `tests/test_status_records.py::test_s094_14_triage_states_parent_is_strict` | `tests/test_status_records.py::test_s094_14_triage_states_parent_is_strict` |
| `tests/test_status_records.py::test_s094_14_triage_state_prints_an_open_parent` | `tests/test_status_records.py::test_s094_14_triage_state_prints_an_open_parent` |
| `tests/test_status_records.py::test_s094_6_a_request_waits_on_its_opportunity_and_accepts_nothing` | `tests/test_status_records.py::test_s094_6_a_request_waits_on_its_opportunity_and_accepts_nothing` |
| `tests/test_status_records.py::test_s094_6_a_proposal_or_grouped_triage_state_doesnt_write_is_refused` | `tests/test_status_records.py::test_s094_6_a_proposal_or_grouped_triage_state_doesnt_write_is_refused` |
| `tests/test_status_records.py::test_s094_6_triage_state_marks_proposals_and_the_requests_an_opportunity_names` | `tests/test_status_records.py::test_s094_6_triage_state_marks_proposals_and_the_requests_an_opportunity_names` |
| `tests/test_upgrade_proposals.py::test_s014_5_propose_opens_one_issue_per_pending_upgrade_with_its_pair_first` | `tests/test_upgrade_proposals.py::test_s014_5_propose_opens_one_issue_per_pending_upgrade_with_its_pair_first` |
| `tests/test_upgrade_proposals.py::test_s014_5_the_next_run_updates_the_same_issue_in_place` | `tests/test_upgrade_proposals.py::test_s014_5_the_next_run_updates_the_same_issue_in_place` |
| `tests/test_upgrade_proposals.py::test_s014_5_observe_opens_none_and_act_opens_them` | `tests/test_upgrade_proposals.py::test_s014_5_observe_opens_none_and_act_opens_them` |
| `tests/test_upgrade_proposals.py::test_s014_5_propose_prints_json` | `tests/test_upgrade_proposals.py::test_s014_5_propose_prints_json` |
| `tests/test_upgrade_proposals.py::test_propose_and_apply_go_alone` | `tests/test_upgrade_proposals.py::test_propose_and_apply_go_alone` |
| `tests/test_upgrade_proposals.py::test_s014_6_an_issue_closed_without_the_key_is_never_proposed_again_nor_listed` | `tests/test_upgrade_proposals.py::test_s014_6_an_issue_closed_without_the_key_is_never_proposed_again_nor_listed` |
| `tests/test_upgrade_proposals.py::test_s014_6_a_reopened_issue_is_proposed_again` | `tests/test_upgrade_proposals.py::test_s014_6_a_reopened_issue_is_proposed_again` |
| `tests/test_upgrade_proposals.py::test_s014_6_an_issue_its_pair_doesnt_open_is_not_a_proposal` | `tests/test_upgrade_proposals.py::test_s014_6_an_issue_its_pair_doesnt_open_is_not_a_proposal` |
| `tests/test_upgrade_proposals.py::test_s014_7_a_config_that_holds_the_key_closes_its_open_issue_as_completed` | `tests/test_upgrade_proposals.py::test_s014_7_a_config_that_holds_the_key_closes_its_open_issue_as_completed` |
| `tests/test_upgrade_proposals.py::test_s031_21_propose_closes_an_open_plugin_update_issue_as_withdrawn` | `tests/test_upgrade_proposals.py::test_s031_21_propose_closes_an_open_plugin_update_issue_as_withdrawn` |
| `tests/test_upgrade_proposals.py::test_s014_14_propose_keeps_the_later_label_while_the_upgrade_is_not_newer` | `tests/test_upgrade_proposals.py::test_s014_14_propose_keeps_the_later_label_while_the_upgrade_is_not_newer` |
| `tests/test_upgrade_proposals.py::test_s014_14_propose_takes_the_later_label_off_once_the_upgrade_is_newer` | `tests/test_upgrade_proposals.py::test_s014_14_propose_takes_the_later_label_off_once_the_upgrade_is_newer` |
| `tests/test_upgrade_proposals.py::test_s014_14_an_unreadable_recorded_version_keeps_the_label` | `tests/test_upgrade_proposals.py::test_s014_14_an_unreadable_recorded_version_keeps_the_label` |
| `tests/test_upgrade_proposals.py::test_s014_14_only_an_issue_with_the_label_renews` | `tests/test_upgrade_proposals.py::test_s014_14_only_an_issue_with_the_label_renews` |
| `tests/test_upgrade_proposals.py::test_s047_7_an_issue_a_newer_shipmill_wrote_keeps_its_title_body_and_labels` | `tests/test_upgrade_proposals.py::test_s047_7_an_issue_a_newer_shipmill_wrote_keeps_its_title_body_and_labels` |
| `tests/test_upgrade_proposals.py::test_s047_8_an_issue_naming_an_id_shipmill_doesnt_know_stays_open_and_unchanged` | `tests/test_upgrade_proposals.py::test_s047_8_an_issue_naming_an_id_shipmill_doesnt_know_stays_open_and_unchanged` |
| `tests/test_upgrade_proposals.py::test_s014_14_the_labels_are_read_with_the_issues` | `tests/test_upgrade_proposals.py::test_s014_14_the_labels_are_read_with_the_issues` |
| `tests/test_upgrade_proposals.py::test_s014_8_land_yml_proposes_in_its_own_job_after_a_release_landed` | `tests/test_upgrade_proposals.py::test_s014_8_land_yml_proposes_in_its_own_job_after_a_release_landed` |
| `tests/test_upgrade_proposals.py::test_s014_8_the_caller_needs_no_job_of_its_own_only_its_land_grant` | `tests/test_upgrade_proposals.py::test_s014_8_the_caller_needs_no_job_of_its_own_only_its_land_grant` |
| `tests/test_upgrade_proposals.py::test_s014_8_a_failure_names_the_upgrade_and_the_fix` | `tests/test_upgrade_proposals.py::test_s014_8_a_failure_names_the_upgrade_and_the_fix` |
| `tests/test_upgrade_proposals.py::test_s014_8_a_failed_read_names_the_pending_upgrades` | `tests/test_upgrade_proposals.py::test_s014_8_a_failed_read_names_the_pending_upgrades` |
| `tests/test_upgrade_proposals.py::test_s014_9_doctor_warns_about_issues_write_only_when_upgrades_propose_and_one_is_pending` | `tests/test_upgrade_proposals.py::test_s014_9_doctor_warns_about_issues_write_only_when_upgrades_propose_and_one_is_pending` |
| `tests/test_upgrade_proposals.py::test_s014_9_pending_upgrades_alone_never_make_doctor_exit_1` | `tests/test_upgrade_proposals.py::test_s014_9_pending_upgrades_alone_never_make_doctor_exit_1` |
| `tests/test_upgrade_proposals.py::test_doctor_says_when_it_cant_read_the_upgrade_issues` | `tests/test_upgrade_proposals.py::test_doctor_says_when_it_cant_read_the_upgrade_issues` |
| `tests/test_upgrade_proposals.py::test_s014_15_status_lists_each_pending_upgrade_with_its_issue_or_the_apply_command` | `tests/test_upgrade_proposals.py::test_s014_15_status_lists_each_pending_upgrade_with_its_issue_or_the_apply_command` |
| `tests/test_upgrade_proposals.py::test_s014_15_status_lists_an_upgrade_issue_on_its_upgrade_line_only` | `tests/test_upgrade_proposals.py::test_s014_15_status_lists_an_upgrade_issue_on_its_upgrade_line_only` |
| `tests/test_upgrade_proposals.py::test_s014_15_status_reads_the_issues_and_leaves_out_a_declined_upgrade` | `tests/test_upgrade_proposals.py::test_s014_15_status_reads_the_issues_and_leaves_out_a_declined_upgrade` |
| `tests/test_user_scope_plugin.py::test_s039_1_no_file_names_a_project_or_local_install_or_update` | `tests/test_user_scope_plugin.py::test_s039_1_no_file_names_a_project_or_local_install_or_update` |
| `tests/test_user_scope_plugin.py::test_s039_1_the_gate_runs_no_plugin_install_update_or_uninstall` | `tests/test_s173_tick_plugin.py::test_a_current_user_install_says_nothing_after_the_two_reads` |
| `tests/test_user_scope_plugin.py::test_s039_2_a_lagging_user_installs_fix_is_the_single_command_everywhere` | `tests/test_user_scope_plugin.py::test_s039_2_a_lagging_user_installs_fix_is_the_single_command_everywhere` |
| `tests/test_user_scope_plugin.py::test_s039_2_requires_names_the_user_scope` | `tests/test_user_scope_plugin.py::test_s039_2_requires_names_the_user_scope` |
| `tests/test_user_scope_plugin.py::test_s039_4_every_keyed_install_on_the_host_is_one_row_at_any_version` | `tests/test_user_scope_plugin.py::test_s039_4_every_keyed_install_on_the_host_is_one_row_at_any_version` |
| `tests/test_user_scope_plugin.py::test_s039_4_keyed_installs_get_no_outdated_or_unloaded_row` | `tests/test_user_scope_plugin.py::test_s039_4_keyed_installs_get_no_outdated_or_unloaded_row` |
| `tests/test_user_scope_plugin.py::test_s039_4_no_keyed_install_no_row` | `tests/test_user_scope_plugin.py::test_s039_4_no_keyed_install_no_row` |
| `tests/test_user_scope_plugin.py::test_s039_4_a_repos_row_counts_its_own_keyed_installs_and_the_hosts_counts_all` | `tests/test_user_scope_plugin.py::test_s039_4_a_repos_row_counts_its_own_keyed_installs_and_the_hosts_counts_all` |
| `tests/test_user_scope_plugin.py::test_s039_4_a_repos_folders_are_its_main_checkout_worktrees_and_gates` | `tests/test_user_scope_plugin.py::test_s039_4_a_repos_folders_are_its_main_checkout_worktrees_and_gates` |
| `tests/test_user_scope_plugin.py::test_s039_4_only_shipmill_factory_reads_the_host_wide_row` | `tests/test_user_scope_plugin.py::test_s039_4_only_shipmill_factory_reads_the_host_wide_row` |
| `tests/test_user_scope_plugin.py::test_s039_5_without_a_user_install_the_fix_installs_it_first` | `tests/test_user_scope_plugin.py::test_s039_5_without_a_user_install_the_fix_installs_it_first` |
| `tests/test_user_scope_plugin.py::test_s039_6_doctor_warns_under_plugin_and_keeps_its_exit_code` | `tests/test_user_scope_plugin.py::test_s039_6_doctor_warns_under_plugin_and_keeps_its_exit_code` |
| `tests/test_user_scope_plugin.py::test_s039_6_status_lists_it_as_waiting_on_you_with_its_fix` | `tests/test_user_scope_plugin.py::test_s039_6_status_lists_it_as_waiting_on_you_with_its_fix` |
| `tests/test_user_scope_plugin.py::test_s039_6_setup_state_shows_it_not_done_and_fix_runs_no_plugin_command` | `tests/test_state_setup.py::test_s039_6_installs_behind_or_shadowing_take_the_place_of_an_ok` |
| `tests/test_user_scope_plugin.py::test_s039_7_a_tick_whose_session_loads_a_keyed_install_reports_plugin_clean_and_starts` | `tests/test_s173_tick_plugin.py::test_a_keyed_install_shadows_the_users_at_any_version` |
| `tests/test_user_scope_plugin.py::test_s039_15_the_docs_describe_one_user_install_the_row_and_plugin_clean` | `tests/test_user_scope_plugin.py::test_s039_15_the_docs_describe_one_user_install_the_row_and_plugin_clean` |
| `tests/test_v2_derive_readers.py::test_the_readers_that_derive_or_read_alone_are_listed` | `tests/test_v2_derive_readers.py::test_the_readers_that_derive_or_read_alone_are_listed` |
| `tests/test_v2_derive_readers.py::test_each_entry_names_its_reason_and_what_removes_it` | `tests/test_v2_derive_readers.py::test_each_entry_names_its_reason_and_what_removes_it` |
| `tests/test_v2_derive_readers.py::test_a_module_deriving_with_an_old_derivation_is_found` | `tests/test_v2_derive_readers.py::test_a_module_deriving_with_an_old_derivation_is_found` |
| `tests/test_v2_derive_readers.py::test_derive_another_held_by_and_a_bare_reexport_are_no_derivation` | `tests/test_v2_derive_readers.py::test_derive_another_held_by_and_a_bare_reexport_are_no_derivation` |
| `tests/test_v2_derive_readers.py::test_domain_itself_derives_from_the_old_rules` | `tests/test_v2_derive_readers.py::test_domain_itself_derives_from_the_old_rules` |
| `tests/test_v2_derive_readers.py::test_a_skill_script_calling_an_old_derivation_is_found` | `tests/test_v2_derive_readers.py::test_a_skill_script_calling_an_old_derivation_is_found` |
| `tests/test_v2_derive_readers.py::test_a_stale_entry_fails` | `tests/test_v2_derive_readers.py::test_a_stale_entry_fails` |
| `tests/test_v2_derive_readers.py::test_a_module_reading_the_forge_without_itemsource_is_found` | `tests/test_v2_derive_readers.py::test_a_module_reading_the_forge_without_itemsource_is_found` |
| `tests/test_v2_derive_readers.py::test_forge_and_store_read_the_forge_themselves` | `tests/test_v2_derive_readers.py::test_forge_and_store_read_the_forge_themselves` |
| `tests/test_watch_feedback.py::test_s074_3_intake_is_read_without_plans_and_with_them` | `tests/test_watch_feedback.py::test_s074_3_intake_is_read_without_plans_and_with_them` |
| `tests/test_watch_feedback.py::test_s074_3_the_watch_runs_intake_state_on_a_checkout_without_a_direction` | `tests/test_watch_feedback.py::test_s074_3_the_watch_runs_intake_state_on_a_checkout_without_a_direction` |
| `tests/test_watch_feedback.py::test_s074_3_a_failing_intake_state_run_stops_the_watch_with_exit_2` | `tests/test_watch_feedback.py::test_s074_3_a_failing_intake_state_run_stops_the_watch_with_exit_2` |
| `tests/test_watch_feedback.py::test_s074_4_spec_due_names_every_accepted_opportunity_oldest_first` | `tests/test_watch_feedback.py::test_s074_4_spec_due_names_every_accepted_opportunity_oldest_first` |
| `tests/test_watch_feedback.py::test_s074_4_the_full_report_lists_spec_due` | `tests/test_watch_feedback.py::test_s074_4_the_full_report_lists_spec_due` |
| `tests/test_watch_feedback.py::test_s074_5_feedback_due_names_the_requests_handed_over_a_day_ago_oldest_hand_off_first` | `tests/test_watch_feedback.py::test_s074_5_feedback_due_names_the_requests_handed_over_a_day_ago_oldest_hand_off_first` |
| `tests/test_watch_feedback.py::test_s074_5_the_full_report_lists_only_the_request_handed_over_two_days_ago` | `tests/test_watch_feedback.py::test_s074_5_the_full_report_lists_only_the_request_handed_over_two_days_ago` |
| `tests/test_watch_feedback.py::test_s074_6_feedback_due_is_report_only_under_observe` | `tests/test_watch_feedback.py::test_s074_6_feedback_due_is_report_only_under_observe` |
| `tests/test_watch_feedback.py::test_s074_6_spec_due_prints_in_every_read_and_feedback_due_only_where_its_level_lets_it` | `tests/test_watch_feedback.py::test_s074_6_spec_due_prints_in_every_read_and_feedback_due_only_where_its_level_lets_it` |
| `tests/test_watch_feedback.py::test_s074_6_an_observe_feedback_due_alone_changes_no_exit_code` | `tests/test_watch_feedback.py::test_s074_6_an_observe_feedback_due_alone_changes_no_exit_code` |
| `tests/test_watch_feedback.py::test_s074_7_an_outsiders_request_or_opportunity_is_in_untrusted_and_no_row` | `tests/test_watch_feedback.py::test_s074_7_an_outsiders_request_or_opportunity_is_in_untrusted_and_no_row` |
| `tests/test_watch_feedback.py::test_s074_7_the_full_report_lists_an_outsiders_request_in_untrusted` | `tests/test_watch_feedback.py::test_s074_7_the_full_report_lists_an_outsiders_request_in_untrusted` |
| `tests/test_watch_feedback.py::test_s074_8_tier_7_and_the_swept_sections_match_in_both_files` | `tests/test_watch_feedback.py::test_s074_8_tier_7_and_the_swept_sections_match_in_both_files` |
| `tests/test_watch_feedback.py::test_s074_8_a_tick_takes_them_from_the_sweep_and_hands_the_first_not_handed` | `tests/test_watch_feedback.py::test_s074_8_a_tick_takes_them_from_the_sweep_and_hands_the_first_not_handed` |
| `tests/test_watch_feedback.py::test_s074_8_shipmill_status_lists_both_rows_with_their_fix` | `tests/test_watch_feedback.py::test_s074_8_shipmill_status_lists_both_rows_with_their_fix` |
| `tests/test_watch_feedback.py::test_s074_9_no_row_holds_an_issues_title_or_body` | `tests/test_watch_feedback.py::test_s074_9_no_row_holds_an_issues_title_or_body` |
| `tests/test_watch_feedback.py::test_s074_9_the_rows_are_built_from_numbers_only` | `tests/test_watch_feedback.py::test_s074_9_the_rows_are_built_from_numbers_only` |

## Lost fixes

The `fix:` and `Fixes #N` commits in `git log` over `status.py` and `triage_line.py`, each with what holds it now

| Fix | Held by |
|---|---|
| 33c2b78c8, status reads `state triage`'s rows with the roles and the bot login it was given | `tests/test_s169_status.py::test_s169_31_the_reads_pass_the_roles_and_no_bot_login_without_an_app` |
| 5d7072468 (#3437), `items show` moved off status's triage line | `tests/test_3178_items_show_closure.py::test_items_show_imports_no_gate_walk_claims_app_or_github` |
| de4e90cce (#3191), the triage line read without importing the gate | `tests/test_3178_items_show_closure.py::test_the_moved_names_keep_their_old_homes` |
| 61e70c65a (#3146), dead readers removed | struck: it removed uncalled code and holds no behaviour |
| 508df925e (#3093), what dropping `status --item` and `queue` left | `tests/test_s161_dropped.py::test_s161_17_a_dropped_command_exits_2_naming_what_to_run_instead` |
| 032d9f48c (#2936), a login check that takes any login GitHub serves | `tests/test_2934_review_leftovers.py::test_the_remaining_login_checks_take_any_login_github_serves` |
| c85b3b059 (#2846), a triage line's parent as one `ItemRef` | `src/shipmill/domain/gate/triage_line.py` `Issue.parent` is an `ItemRef`, and `issue_of` parses it with `ItemRef.parse` |
| 7d726697e (#2844), a pull request's labels compared case-blind | `src/shipmill/commands/status.py` `read_pulls` reads each label through `Labels.of` |
| aeca174d1 (#2777), one holder | `tests/test_domain_model.py::test_s146_2_holder_has_seven_values_and_line_folds_to_the_summary_s_four` |
| 6e0760c00 (#2668), a session's network end read from its result | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| 75ef99395 (#2715), an opportunity kept open on a condition is held on it | `src/shipmill/domain/gate/triage_line.py` `kept_of` reads the condition, which `issue_of` gives each issue |
| bbe8945b6 (#2541), a preflight's pause of the host on the gate line | `tests/test_s173_host_pauses.py::test_status_and_doctor_name_the_pause_a_tick_stops_on_and_lift_nothing` |
| bdf436c83 (#2523), the goal plans' rows out of the gate | `tests/test_status_plan_waits.py::test_status_waits_on_you_for_an_open_plan` |
| 36371b2c9 (#2529), PYPI_WAIT dropped from the gate | `tests/test_status_placed.py::test_1824_every_watch_state_is_placed_or_left_to_other_on_purpose` |
| bbef07ace (#2528), S-094-4's holder computed once, by the triage read | `tests/test_status_records.py::test_s094_4_an_item_assigned_to_the_maintainer_waits_on_them` |
| 8078fa257 (#2438), sessions that never reach GitHub | `tests/test_gate_outside_ends.py::test_s095_9_status_and_the_watch_name_the_dead_end_with_its_fix` |
| 2c2a6192c (#2436), the issue buckets from the state table | `tests/test_state_table_package.py::test_s127_7_the_pictures_issue_groups_are_unchanged` |
| 2b7836e40 (#2339), each live gate session named | `tests/test_gate_live_record.py::test_s116_17_factorys_sessions_check_lists_each_live_session_with_item_minutes_and_worktree` |
| f33ca137b (#2325), an API key file without `--sandbox` refused | `tests/test_gate_api_key_report.py::test_s100_23_status_prints_the_sandbox_refusal_for_a_job_naming_the_key_without_it` |
| aefbd1150 (#2223), the questions limit against what waits | `tests/test_questions_limit.py::test_s120_9_status_shows_the_limit_against_what_waits` |
| 76e0c0c42 (#2229), the open items read's help | struck: a help text of the triage read, which status no longer runs as a child |
| 683452a78 (#2060), a request grouped into a closed opportunity | `tests/test_opportunity_closed.py::test_2054_a_request_whose_opportunity_closed_reads_opportunity_closed` |
| db36cb820 (#1991), a waiter's title cut and cleaned | `tests/test_status_item_titles.py::test_s104_7_a_title_is_cut_at_80_characters_with_its_control_characters_dropped` |
| 291380f50 (#2122), a refused key or an exhausted credit pauses a key gate | `tests/test_gate_api_key_pause.py::test_s100_12_shipmill_status_passes_the_keys_fix_on` |
| b4aa0be21 (#2118), a transient gh error read once more | `tests/test_status_fix.py::test_s011_11_status_reruns_a_transient_gh_read_once` |
| 229a7aa10 (#1966), the gate's history | struck: the history's journals, which `history` reads, and status shows none of them |
| 0ede04acb (#1901), `status --summary` says why no tick is recorded | struck: `status --summary` was dropped by D-205 |
| 0f90b0f0b (#1897), a verdict's ids read against today's direction | `tests/test_direction_ids_revisit.py::test_s111_4_a_verdict_serving_a_goal_gone_or_dropped_reads_revisit` |
| 868d10c9e (#1864), each goal's measure and a goal due for a direction proposal | `tests/test_status_placed.py::test_1824_every_watch_state_is_placed_or_left_to_other_on_purpose` |
| d70487a9c (#1826), every watch state placed or listed under other | `tests/test_status_placed.py::test_1824_every_watch_state_is_placed_or_left_to_other_on_purpose` |
| 08e5c639c (#1582), GATE_PAUSED and GATE_RETRY | `tests/test_gate_wait_rows.py::test_s089_13_shipmill_status_prints_both_rows_with_the_pauses_fix` |
| 77aa08fa4 (#1466), why one item is not closed | struck: `status --item`'s, dropped by D-205; `items show` answers it |
| 061d95808 (#1404), SPEC_DUE and FEEDBACK_DUE | `tests/test_watch_feedback.py::test_s074_8_shipmill_status_lists_both_rows_with_their_fix` |
| 3ce29da00 (#1369), spec 068's milestone rows | `tests/test_milestone_rollover_status.py::test_s068_7_an_open_milestone_its_tagged_release_shipped_reads_released_with_the_close` |
| cc5a54812, the App's own drafts resumed (D-67) | `tests/test_status_fix.py::test_s011_19_each_draft_names_the_command_that_readies_it` |
| 6617e85ec, the sweep's config-upgrade proposal (spec 047) | `tests/test_gate_upgrades.py::test_s047_9_a_gate_check_reads_an_older_sweep_json_and_refuses_a_malformed_one` |
| 5fe32a76a, a person's assigned pull request waits on them | `tests/test_status_picture.py::test_853_a_persons_pull_request_is_parked_with_whom_it_waits_on_not_to_land` |
| 37f77f04b (#829), QUIET's in-flight summary on the gate line | `tests/test_gate_tick_report.py::test_s048_11_a_failing_tick_is_the_gate_line_with_its_fix_and_no_exit_2` |
| e251ed474 (#742), a failing prune counted on the factory line | `tests/test_gate_prune.py::test_s045_11_a_failing_prune_counts_on_the_factory_line_and_keeps_the_verdict` |
| f10d0a65f (#736), status keeps to the pipeline with one factory line | `tests/test_factory.py::test_s044_1_status_prints_a_factory_line_after_landing_and_no_gate_app_or_shipmill_line` |
| a0a4983b5 (#729), a rename through `shipmill gh` only with the App | `tests/test_milestone_status.py::test_s037_12_the_rename_goes_through_shipmill_gh_only_with_app_id_set` |
| 5c1a9fe0c (#730), keyed plugin installs wait on the person | `tests/test_user_scope_plugin.py::test_s039_6_status_lists_it_as_waiting_on_you_with_its_fix` |
| b32987a62 (#727), MALFORMED_DEPENDS | `tests/test_status_placed.py::test_1824_every_watch_state_is_placed_or_left_to_other_on_purpose` |
| 39110b0ea (#728), a parent's check due or failed | `tests/test_status_picture.py::test_s042_8_a_parent_whose_check_is_due_or_failed_is_listed_to_triage` |
| 4cdfc8492 (#706), the token file the gate's sessions read | `tests/test_gate_token.py::test_s035_15_status_names_the_kind_or_the_refusal_never_the_token` |
| 43914a778 (#696), landing compared against the policy's branch | `tests/test_s169_status.py::test_3237_a_checkout_behind_origin_reports_the_autonomy_and_fixes_of_origins_config` |
| 195cce71d (#688), every stage's autonomy | `tests/test_status_autonomy.py::test_s040_10_the_autonomy_line_follows_the_repo_line_with_every_stage` |
| ebe99652e (#649), the role flags passed to both reads | `tests/test_roles_wiring.py::test_s036_5_status_passes_the_role_flags_to_both_reads` |
| 09d14edf2 (#625), a shipmill on PATH whose version differs | `tests/test_path_cli.py::test_s031_29_status_waits_on_you_and_names_uvs_upgrade_once` |
| 909390329 (#618), a closed vetoed issue | `tests/test_status_picture.py::test_s030_15_a_closed_vetoed_issue_says_closed_and_is_not_counted_open` |
| 42e3279d8 (#568), a lagging plugin install reported, no pause | `tests/test_status_fix.py::test_s031_15_a_lagging_install_is_a_row_with_its_fix_and_no_gate_pause` |
| 144e35c63 (#492), the milestones' rows in the watch | `tests/test_milestone_status.py::test_s037_12_the_rename_goes_through_shipmill_gh_only_with_app_id_set` |
| a6033c9f3 (#473), the hooks' self-test pauses the gate | struck: the gate tests no hooks (D-244) |
| e24623fab (#427), a stale plugin a session would load | `tests/test_status_fix.py::test_s031_15_a_lagging_install_is_a_row_with_its_fix_and_no_gate_pause` |
| 352fbc713 (#309), an answered needs-decision issue reads DECIDED | `tests/test_needs_decision.py::test_309_an_unanswered_question_still_reads_needs_decision` |
| 19c123cd0, a gh read run once more on a transient error (S-011-11) | `tests/test_status_fix.py::test_s011_11_status_reruns_a_transient_gh_read_once` |
| f12241402, BOT_PLAN_FAILED | `tests/test_status_picture.py::test_a_failing_plan_is_stuck_and_named_on_the_repo_line` |
| f7dc64b1b, AGENT_AS_PERSON | `tests/test_agent_as_person.py::test_s012_7_status_prints_a_warn_row_with_the_count_three_urls_and_the_fix` |
| 5f8ee1ae5, every reason carries its fix | `tests/test_status_fix.py::test_s011_12_every_stuck_or_waiting_reason_has_a_fix_the_summary_shows` |
| 799c375e6, open pull requests to land, and waiting on you when no gate lands them | `tests/test_status_picture.py::test_s009_26_pull_requests_no_gate_lands_wait_on_you` |
| #3237, a checkout behind origin reports origin's autonomy and fixes | `tests/test_s169_status.py::test_3237_a_checkout_behind_origin_reports_the_autonomy_and_fixes_of_origins_config` |
