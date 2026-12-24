# `script fleet report`

Moved in spec 169's slice 21 (S-169-32) to `commands/script_fleet_report.py`, its rows and steps to
`commands/_script_fleet/`, the runs it makes to `forge/fleet_reads.py` and its table to `views/script_fleet_report.py`.
The fleet file is read by `policy/fleet.py` alone. `queue` and `overview` have files of their own. A test that still
gives a child's rows as the JSON lines it once printed does so through `tests/fleet_out.py`

## Output

The table is the same. What changes around it:

| Case | Before | Now | Test |
|---|---|---|---|
| A stdout that is no terminal | the table | the object; `--text` for the table | `tests/test_script_fleet.py::test_s169_32_text_is_the_table_and_json_the_object` |
| The object | `repos` alone, `metrics` only with `--metrics` | `ok`, `command` and `outcome` too, `metrics` null without `--metrics`, and each row's `action` | `tests/test_fleet.py::test_s001_7_json_is_one_object_with_each_repos_rows` |
| A refusal: the fleet file, an argument | `error: <message>` on stderr | an object with `ok` false on stdout, exit 2, code `BAD_ARGUMENTS` | `tests/test_script_fleet.py::test_s169_32_a_fleet_file_that_cant_be_read_is_refused_before_any_run` |
| A clone's config, for the measures' incident label | the watch's old reader, which read past a key it didn't know | the strict reader; one it refuses is that repo's REPO_ERROR | `tests/test_fleet.py::test_s001_8_a_config_the_watch_refuses_is_refused_for_the_metrics_too` |
| A watch row with `expedite`, `impact` or `start` | the repo's REPO_ERROR, `not a row` | read as any row | `tests/test_fleet.py::test_fleet_reads_a_row_with_the_keys_only_some_states_have` |
| Two repos whose measures differ | the run stopped | a `-` where a repo has no such measure | `tests/test_script_fleet.py::test_s169_32_measures_two_repos_dont_share_are_a_dash_in_the_table` |

## Cases

| Old test | Held by |
|---|---|
| `tests/test_fleet.py::test_the_fleet_file_lists_the_repos_in_order` | `tests/test_fleet.py::test_the_fleet_file_lists_the_repos_in_order` |
| `tests/test_fleet.py::test_the_fleet_file_reads_as_toml` | `tests/test_fleet.py::test_the_fleet_file_reads_as_toml` |
| `tests/test_fleet.py::test_s001_3_a_malformed_fleet_file_is_refused_naming_the_file_and_the_problem` | `tests/test_fleet.py::test_s001_3_a_malformed_fleet_file_is_refused_naming_the_file_and_the_problem` |
| `tests/test_fleet.py::test_s001_3_a_missing_fleet_file_is_refused` | `tests/test_fleet.py::test_s001_3_a_missing_fleet_file_is_refused` |
| `tests/test_fleet.py::test_s001_4_a_repo_listed_twice_is_refused` | `tests/test_fleet.py::test_s001_4_a_repo_listed_twice_is_refused` |
| `tests/test_fleet.py::test_s001_8_the_fleet_files_incident_label_is_passed_to_the_watch` | `tests/test_fleet.py::test_s001_8_the_fleet_files_incident_label_is_passed_to_the_watch` |
| `tests/test_fleet.py::test_s001_8_the_watch_uses_the_given_incident_label_over_the_configs` | `tests/test_fleet.py::test_s001_8_the_watch_uses_the_given_incident_label_over_the_configs` |
| `tests/test_fleet.py::test_the_watch_action_states_are_watch_states` | `tests/test_fleet.py::test_the_watch_action_states_are_watch_states` |
| `tests/test_fleet.py::test_s001_1_every_repos_rows_are_named_with_actions_first` | `tests/test_fleet.py::test_s001_1_every_repos_rows_are_named_with_actions_first` |
| `tests/test_fleet.py::test_s001_1_each_repo_is_watched_on_its_own_clone` | `tests/test_fleet.py::test_s001_1_each_repo_is_watched_on_its_own_clone` |
| `tests/test_fleet.py::test_s001_2_the_report_exits_1_on_any_action_row_and_0_on_none` | `tests/test_fleet.py::test_s001_2_the_report_exits_1_on_any_action_row_and_0_on_none` |
| `tests/test_fleet.py::test_s074_6_an_observe_feedback_due_is_reported_and_no_action_in_the_fleet` | `tests/test_fleet.py::test_s074_6_an_observe_feedback_due_is_reported_and_no_action_in_the_fleet` |
| `tests/test_fleet.py::test_s078_16_a_drift_row_is_reported_with_a_repos_other_rows_and_no_action` | `tests/test_fleet.py::test_s078_16_a_drift_row_is_reported_with_a_repos_other_rows_and_no_action` |
| `tests/test_fleet.py::test_s001_5_a_failed_check_is_one_repo_error_row_and_the_rest_is_reported` | `tests/test_fleet.py::test_s001_5_a_failed_check_is_one_repo_error_row_and_the_rest_is_reported` |
| `tests/test_fleet.py::test_s001_5_a_failed_watch_or_metrics_is_a_repo_error_too` | `tests/test_fleet.py::test_s001_5_a_failed_watch_or_metrics_is_a_repo_error_too` |
| `tests/test_fleet.py::test_s169_30_a_watch_that_crashed_is_a_repo_error` | `tests/test_fleet.py::test_s169_30_a_watch_that_crashed_is_a_repo_error` |
| `tests/test_fleet.py::test_s001_5_a_failure_with_nothing_on_stderr_names_its_exit` | `tests/test_fleet.py::test_s001_5_a_failure_with_nothing_on_stderr_names_its_exit` |
| `tests/test_fleet.py::test_s001_7_json_is_one_object_with_each_repos_rows` | `tests/test_fleet.py::test_s001_7_json_is_one_object_with_each_repos_rows` |
| `tests/test_fleet.py::test_s001_7_json_holds_each_repos_metrics_with_metrics` | `tests/test_fleet.py::test_s001_7_json_holds_each_repos_metrics_with_metrics` |
| `tests/test_fleet.py::test_s001_8_metrics_use_the_repos_config_label_when_the_fleet_entry_has_none` | `tests/test_fleet.py::test_s001_8_metrics_use_the_repos_config_label_when_the_fleet_entry_has_none` |
| `tests/test_fleet.py::test_s001_8_a_config_without_operate_means_incident` | `tests/test_fleet.py::test_s001_8_a_config_without_operate_means_incident` |
| `tests/test_fleet.py::test_s001_8_a_config_the_watch_refuses_is_refused_for_the_metrics_too` | `tests/test_fleet.py::test_s001_8_a_config_the_watch_refuses_is_refused_for_the_metrics_too` |
| `tests/test_fleet.py::test_s001_6_metrics_sit_side_by_side_one_column_per_repo` | `tests/test_fleet.py::test_s001_6_metrics_sit_side_by_side_one_column_per_repo` |
| `tests/test_fleet.py::test_s001_6_a_repo_whose_check_failed_has_no_metrics_column` | `tests/test_fleet.py::test_s001_6_a_repo_whose_check_failed_has_no_metrics_column` |
| `tests/test_fleet.py::test_s001_6_no_data_stays_no_data_in_json` | `tests/test_fleet.py::test_s001_6_no_data_stays_no_data_in_json` |
| `tests/test_fleet.py::test_3446_a_watch_line_that_isnt_a_row_is_unreadable_output_of_the_watch` | `tests/test_fleet.py::test_3446_a_watch_line_that_isnt_a_row_is_unreadable_output_of_the_watch` |
| `tests/test_fleet.py::test_a_watch_row_needs_a_boolean_agent` | `tests/test_fleet.py::test_a_watch_row_needs_a_boolean_agent` |
| `tests/test_fleet.py::test_a_watch_row_may_carry_a_fix` | `tests/test_fleet.py::test_a_watch_row_may_carry_a_fix` |
| `tests/test_fleet.py::test_s011_10_fleet_reads_the_lines_watch_state_prints_with_their_fix` | `tests/test_fleet.py::test_s011_10_fleet_reads_the_lines_watch_state_prints_with_their_fix` |
| `tests/test_fleet.py::test_fleet_reads_a_prs_open_row_with_its_heads` | `tests/test_fleet.py::test_fleet_reads_a_row_with_the_keys_only_some_states_have` |
| `tests/test_fleet.py::test_the_fixture_action_rows_are_agent_rows` | `tests/test_fleet.py::test_the_fixture_action_rows_are_agent_rows` |
| `tests/test_fleet.py::test_the_clones_go_in_a_temporary_folder_removed_after_the_run` | `tests/test_fleet.py::test_the_clones_go_in_a_temporary_folder_removed_after_the_run` |
| `tests/test_fleet.py::test_3446_a_watch_that_prints_what_fleet_cant_read_is_one_repo_error_row_and_the_rest_is_reported` | `tests/test_fleet.py::test_3446_a_watch_that_prints_what_fleet_cant_read_is_one_repo_error_row_and_the_rest_is_reported` |
| `tests/test_fleet.py::test_3446_metrics_that_print_what_fleet_cant_read_are_that_repos_repo_error_row` | `tests/test_fleet.py::test_3446_metrics_that_print_what_fleet_cant_read_are_that_repos_repo_error_row` |
| `tests/test_fleet.py::test_3446_metrics_that_print_no_json_are_unreadable_output_of_metrics` | `tests/test_fleet.py::test_3446_metrics_that_print_no_json_are_unreadable_output_of_metrics` |
| `tests/test_fleet.py::test_3446_a_malformed_fleet_file_still_stops_the_whole_run` | `tests/test_fleet.py::test_3446_a_malformed_fleet_file_still_stops_the_whole_run` |
| `tests/test_fleet.py::test_an_interrupted_run_removes_its_clones` | `tests/test_fleet.py::test_an_interrupted_run_removes_its_clones` |
| `tests/test_fleet.py::test_s001_3_the_report_refuses_a_malformed_fleet_file_with_exit_2` | `tests/test_fleet.py::test_s001_3_the_report_refuses_a_malformed_fleet_file_with_exit_2` |
| `tests/test_fleet.py::test_s001_9_the_skill_documents_the_fleet_file_the_report_and_a_routine` | `tests/test_fleet.py::test_s001_9_the_skill_documents_the_fleet_file_the_report_and_a_routine` |
| `tests/test_cycle_states.py::test_s041_14_cycle_and_malformed_depends_are_triage_actions_in_the_watch_status_and_fleet` | `tests/test_cycle_states.py::test_s041_14_cycle_and_malformed_depends_are_triage_actions_in_the_watch_status_and_fleet` |
| `tests/test_cycle_states.py::test_s041_15_status_and_the_fleet_count_chain_cycle_with_the_chain_rows` | `tests/test_cycle_states.py::test_s041_15_status_and_the_fleet_count_chain_cycle_with_the_chain_rows` |
| `tests/test_deprecations_report.py::test_s047_15_fleet_reads_github_ship_watchs_fleet_file_as_fleet_py_does` | `tests/test_deprecations_report.py::test_s047_15_fleet_reads_github_ship_watchs_fleet_file_as_fleet_py_does` |
| `tests/test_deprecations_report.py::test_s047_15_a_fleet_file_fleet_py_refuses_is_refused` | `tests/test_deprecations_report.py::test_s047_15_a_fleet_file_fleet_py_refuses_is_refused` |
| `tests/test_scripts_all_in_package.py::test_s148_9_fleet_runs_each_child_as_its_package_command` | `tests/test_scripts_all_in_package.py::test_s148_9_fleet_runs_each_child_as_its_package_command` |
| `tests/test_scripts_all_in_package.py::test_s148_9_fleet_loaded_by_its_path_gets_the_package_modules_names` | struck: the script holds no names once its command moved (spec 169) |
| `tests/test_scripts_all_in_package.py::test_s148_9_fleets_command_and_script_print_its_usage_and_refusal` | `tests/test_script_fleet.py::test_s169_32_the_script_runs_the_command_and_holds_no_names` |
| `tests/test_user_scope_plugin.py::test_s039_6_status_lists_it_as_waiting_on_you_with_its_fix` | `tests/test_user_scope_plugin.py::test_s039_6_status_lists_it_as_waiting_on_you_with_its_fix` |

## Lost fixes

| Fix | Held by |
|---|---|
| #91, a fleet entry's label is the one its watch reads | `tests/test_fleet.py::test_s001_8_the_fleet_files_incident_label_is_passed_to_the_watch` |
| The measures' label read from the clone's config | `tests/test_fleet.py::test_s001_8_metrics_use_the_repos_config_label_when_the_fleet_entry_has_none` |
| #546 and #1246, a `PRS_OPEN` row that carries heads | `tests/test_fleet.py::test_fleet_reads_a_row_with_the_keys_only_some_states_have` |
| #2707, a repo name with a trailing newline | `tests/test_fleet.py::test_s001_3_a_malformed_fleet_file_is_refused_naming_the_file_and_the_problem` |
| #3446, output fleet can't read is one repo's error | `tests/test_fleet.py::test_3446_a_watch_that_prints_what_fleet_cant_read_is_one_repo_error_row_and_the_rest_is_reported` |
| #2117, a read that met a transient error run once more | `src/shipmill/forge/fleet_reads.py` runs each read by `gh_call.run` |
