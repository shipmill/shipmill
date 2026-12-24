# `product show`

Spec 169's slice 23 (S-169-34). The old tests keep their files and names, and run the moved command.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_product.py::test_s024_1_show_and_ids_refuse_a_broken_direction` | `tests/test_product.py::test_s024_1_show_and_ids_refuse_a_broken_direction` |
| `tests/test_product.py::test_s024_1_bad_cli_input_exits_2` | `tests/test_product.py::test_s024_1_bad_cli_input_exits_2` |
| `tests/test_product.py::test_s024_2_show_json_prints_name_mission_and_items` | `tests/test_product.py::test_s024_2_show_json_prints_name_mission_and_items` |
| `tests/test_product.py::test_s024_2_section_prints_only_that_section` | `tests/test_product.py::test_s024_2_section_prints_only_that_section` |
| `tests/test_product.py::test_s024_2_show_as_text_round_trips_the_direction` | `tests/test_product.py::test_s024_2_show_as_text_round_trips_the_direction` |
| `tests/test_product.py::test_s024_2_the_repos_own_direction_shows_as_json` | `tests/test_product.py::test_s024_2_the_repos_own_direction_shows_as_json` |
| `tests/test_product.py::test_s024_3_a_moved_section_is_read_by_check_show_and_ids` | `tests/test_product.py::test_s024_3_a_moved_section_is_read_by_check_show_and_ids` |
| `tests/test_product_kinds.py::test_s105_2_show_refuses_a_malformed_goal` | `tests/test_product_kinds.py::test_s105_2_show_refuses_a_malformed_goal` |
| `tests/test_product_kinds.py::test_s105_4_show_json_gives_every_goal_its_kinds_fields` | `tests/test_product_kinds.py::test_s105_4_show_json_gives_every_goal_its_kinds_fields` |
| `tests/test_product_kinds.py::test_s105_4_other_items_and_the_text_output_are_as_before` | `tests/test_product_kinds.py::test_s105_4_other_items_and_the_text_output_are_as_before` |
| `tests/test_product_kinds.py::test_s105_4_a_components_product_goals_read_the_same_way` | `tests/test_product_kinds.py::test_s105_4_a_components_product_goals_read_the_same_way` |
| `tests/test_product_kinds.py::test_s105_5_a_date_horizon_is_past_once_the_date_has_ended` | `tests/test_product_kinds.py::test_s105_5_a_date_horizon_is_past_once_the_date_has_ended` |
| `tests/test_product_kinds.py::test_s105_5_past_is_null_for_a_release_a_measure_and_a_goal_of_no_kind` | `tests/test_product_kinds.py::test_s105_5_past_is_null_for_a_release_a_measure_and_a_goal_of_no_kind` |
| `tests/test_product_serves.py::test_s071_2_check_refuses_any_serves_line_outside_a_component` | `tests/test_product_serves.py::test_s071_2_check_refuses_any_serves_line_outside_a_component` |
| `tests/test_product_serves.py::test_s071_9_show_json_gives_each_goal_a_serves_list_and_ids_lists_only_this_repo_s` | `tests/test_product_serves.py::test_s071_9_show_json_gives_each_goal_a_serves_list_and_ids_lists_only_this_repo_s` |
| `tests/test_product_measure.py::test_s078_7_check_takes_each_quality_metric_in_its_unit_and_refuses_another` | `tests/test_product_measure.py::test_s078_7_check_takes_each_quality_metric_in_its_unit_and_refuses_another` |
| `tests/test_product_measure.py::test_s109_8_check_takes_each_decided_metric_as_a_ratio_and_refuses_another_unit` | `tests/test_product_measure.py::test_s109_8_check_takes_each_decided_metric_as_a_ratio_and_refuses_another_unit` |
| `tests/test_product_measure.py::test_s066_7_check_takes_each_stage_metric_in_hours_and_refuses_a_ratio_or_rate` | `tests/test_product_measure.py::test_s066_7_check_takes_each_stage_metric_in_hours_and_refuses_a_ratio_or_rate` |
| `tests/test_product_measure.py::test_s027_3_show_json_gives_every_goal_a_measure_key` | `tests/test_product_measure.py::test_s027_3_show_json_gives_every_goal_a_measure_key` |
| `tests/test_product_measure.py::test_s027_3_show_json_of_a_per_week_measure_and_a_moved_section` | `tests/test_product_measure.py::test_s027_3_show_json_of_a_per_week_measure_and_a_moved_section` |
| `tests/test_product_measure.py::test_s027_3_the_text_output_prints_each_measure_line_under_its_goal` | `tests/test_product_measure.py::test_s027_3_the_text_output_prints_each_measure_line_under_its_goal` |
| `tests/test_product_goal_end.py::test_s106_2_show_json_gives_every_goal_its_state_and_end` | `tests/test_product_goal_end.py::test_s106_2_show_json_gives_every_goal_its_state_and_end` |
| `tests/test_product_inherits.py::test_s071_5_show_non_goals_prints_the_components_then_the_products_qualified` | `tests/test_product_inherits.py::test_s071_5_show_non_goals_prints_the_components_then_the_products_qualified` |
| `tests/test_product_inherits.py::test_s071_5_show_goals_prints_the_products_goals_the_same_way` | `tests/test_product_inherits.py::test_s071_5_show_goals_prints_the_products_goals_the_same_way` |
| `tests/test_product_inherits.py::test_s071_5_show_of_sections_the_product_has_no_part_of_reads_nothing` | `tests/test_product_inherits.py::test_s071_5_show_of_sections_the_product_has_no_part_of_reads_nothing` |
| `tests/test_product_inherits.py::test_s071_5_show_json_adds_one_product_key_and_leaves_the_components_keys` | `tests/test_product_inherits.py::test_s071_5_show_json_adds_one_product_key_and_leaves_the_components_keys` |
| `tests/test_product_inherits.py::test_s071_6_the_home_is_read_with_gets_on_its_default_branch_through_a_read_token_over_it_alone` | `tests/test_product_inherits.py::test_s071_6_the_home_is_read_with_gets_on_its_default_branch_through_a_read_token_over_it_alone` |
| `tests/test_product_inherits.py::test_s071_7_show_and_check_exit_2_naming_the_home_and_the_fix_printing_nothing` | `tests/test_product_inherits.py::test_s071_7_show_and_check_exit_2_naming_the_home_and_the_fix_printing_nothing` |
| `tests/test_product_inherits.py::test_s071_8_local_reads_nothing_of_the_home_and_gives_the_prior_output` | `tests/test_product_inherits.py::test_s071_8_local_reads_nothing_of_the_home_and_gives_the_prior_output` |
| `tests/test_product_inherits.py::test_s071_8_a_repo_without_product_home_reads_no_other_repo_and_prints_as_before` | `tests/test_product_inherits.py::test_s071_8_a_repo_without_product_home_reads_no_other_repo_and_prints_as_before` |
| `tests/test_product_inherits.py::test_s071_8_this_repo_reads_only_its_own_direction` | `tests/test_product_inherits.py::test_s071_8_this_repo_reads_only_its_own_direction` |
| `tests/test_evals_offline.py::test_494_every_other_command_passes_through_to_the_real_program_unchanged` | `tests/test_evals_offline.py::test_494_every_other_command_passes_through_to_the_real_program_unchanged` |
| `tests/test_evals_offline.py::test_941_shipmill_product_show_answers_from_the_case_recording_in_each_form` | `tests/test_evals_offline.py::test_941_shipmill_product_show_answers_from_the_case_recording_in_each_form` |
| `tests/test_evals_offline.py::test_941_without_a_recording_for_the_args_the_real_shipmill_answers` | `tests/test_evals_offline.py::test_941_without_a_recording_for_the_args_the_real_shipmill_answers` |
| `tests/test_evals_offline.py::test_941_the_case_recordings_match_the_real_cli_at_the_case_commit` | `tests/test_evals_offline.py::test_941_the_case_recordings_match_the_real_cli_at_the_case_commit` |
| `tests/test_evals_offline.py::test_449_each_case_records_the_direction_at_its_commit` | `tests/test_evals_offline.py::test_449_each_case_records_the_direction_at_its_commit` |
| `tests/test_evals_offline.py::test_s040_15_scaffold_commits_a_case_fixture_repo_over_the_case_commit` | `tests/test_evals_offline.py::test_s040_15_scaffold_commits_a_case_fixture_repo_over_the_case_commit` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1400, a component's refusal after part of its answer was printed | `tests/test_product_inherits.py::test_s071_7_show_and_check_exit_2_naming_the_home_and_the_fix_printing_nothing` |
| #1418, a caller of the component's own goals read the home too | `tests/test_s169_settings_readers.py::test_s169_34_product_show_local_reads_no_config` |
| #1747, a goal's kind fields missing | `tests/test_product_kinds.py::test_s105_4_show_json_gives_every_goal_its_kinds_fields` |
