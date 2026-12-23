# `evals check`

Its old code was `src/shipmill/evals.py` and its blocks in `cli.py`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_evals.py::test_s025_1_well_formed_suite_exits_0` | `tests/test_evals_check.py::test_s025_1_well_formed_suite_exits_0` |
| `tests/test_evals.py::test_s025_1_graders_in_files_and_block_lists_are_read` | `tests/test_evals_check.py::test_s025_1_graders_in_files_and_block_lists_are_read` |
| `tests/test_evals.py::test_s025_1_no_evals_directory_is_an_empty_suite` | `tests/test_evals_check.py::test_s025_1_no_evals_directory_is_an_empty_suite` |
| `tests/test_evals.py::test_s025_1_shared_tools_without_cases_are_an_empty_suite` | `tests/test_evals_check.py::test_s025_1_shared_tools_without_cases_are_an_empty_suite` |
| `tests/test_evals.py::test_s025_1_a_case_without_the_manifest_still_fails` | `tests/test_evals_check.py::test_s025_1_a_case_without_the_manifest_still_fails` |
| `tests/test_evals.py::test_s025_1_a_graders_directory_is_never_a_case` | `tests/test_evals_check.py::test_s025_1_a_graders_directory_is_never_a_case` |
| `tests/test_evals.py::test_s025_1_case_directory_missing_from_manifest` | `tests/test_evals_check.py::test_s025_1_case_directory_missing_from_manifest` |
| `tests/test_evals.py::test_s025_1_manifest_entry_without_directory` | `tests/test_evals_check.py::test_s025_1_manifest_entry_without_directory` |
| `tests/test_evals.py::test_s025_1_skill_not_under_skills` | `tests/test_evals_check.py::test_s025_1_skill_not_under_skills` |
| `tests/test_evals.py::test_s025_1_tags_not_naming_the_skill` | `tests/test_evals_check.py::test_s025_1_tags_not_naming_the_skill` |
| `tests/test_evals.py::test_s025_1_tags_from_case_yaml_when_prompt_has_none` | `tests/test_evals_check.py::test_s025_1_tags_from_case_yaml_when_prompt_has_none` |
| `tests/test_evals.py::test_s025_1_malformed_source` | `tests/test_evals_check.py::test_s025_1_malformed_source` |
| `tests/test_evals.py::test_s025_1_postmortem_source` | `tests/test_evals_check.py::test_s025_1_postmortem_source` |
| `tests/test_evals.py::test_s025_1_unknown_kind` | `tests/test_evals_check.py::test_s025_1_unknown_kind` |
| `tests/test_evals.py::test_s025_1_commit_that_does_not_resolve` | `tests/test_evals_check.py::test_s025_1_commit_that_does_not_resolve` |
| `tests/test_evals.py::test_s025_1_no_deterministic_grader` | `tests/test_evals_check.py::test_s025_1_no_deterministic_grader` |
| `tests/test_evals.py::test_s025_1_no_grader_at_all` | `tests/test_evals_check.py::test_s025_1_no_grader_at_all` |
| `tests/test_evals.py::test_s025_30_a_slash_command_prompt_with_a_skill_grader` | `tests/test_evals_check.py::test_s025_30_a_slash_command_prompt_with_a_skill_grader` |
| `tests/test_evals.py::test_s025_30_a_skill_grader_file_counts_too` | `tests/test_evals_check.py::test_s025_30_a_skill_grader_file_counts_too` |
| `tests/test_evals.py::test_s025_30_a_skill_grader_on_a_plain_prompt_passes` | `tests/test_evals_check.py::test_s025_30_a_skill_grader_on_a_plain_prompt_passes` |
| `tests/test_evals.py::test_s025_27_scaffold_script_outside_the_case_directory` | `tests/test_evals_check.py::test_s025_27_scaffold_script_outside_the_case_directory` |
| `tests/test_evals.py::test_s025_1_max_turns_above_40` | `tests/test_evals_check.py::test_s025_1_max_turns_above_40` |
| `tests/test_evals.py::test_s025_1_timeout_seconds_above_900` | `tests/test_evals_check.py::test_s025_1_timeout_seconds_above_900` |
| `tests/test_evals.py::test_s025_1_limits_from_case_yaml_execution` | `tests/test_evals_check.py::test_s025_1_limits_from_case_yaml_execution` |
| `tests/test_evals.py::test_s025_1_without_limits_the_runner_defaults_pass` | `tests/test_evals_check.py::test_s025_1_without_limits_the_runner_defaults_pass` |
| `tests/test_evals.py::test_s025_1_unreadable_case_file_names_the_rule` | `tests/test_evals_check.py::test_s025_1_unreadable_case_file_names_the_rule` |
| `tests/test_evals.py::test_s025_1_a_grader_that_is_not_a_regular_file_is_refused_unread` | `tests/test_evals_check.py::test_s025_1_a_grader_that_is_not_a_regular_file_is_refused_unread` |
| `tests/test_evals.py::test_s025_1_a_commit_that_is_not_a_sha_never_reaches_git` | `tests/test_evals_check.py::test_s025_1_a_commit_that_is_not_a_sha_never_reaches_git` |
| `tests/test_evals.py::test_s025_1_violations_name_each_case` | `tests/test_evals_check.py::test_s025_1_violations_name_each_case` |
| `tests/test_evals.py::test_s025_1_results_mocks_and_bin_are_not_cases` | `tests/test_evals_check.py::test_s025_1_results_mocks_and_bin_are_not_cases` |
| `tests/test_evals.py::test_s025_1_missing_manifest_names_it` | `tests/test_evals_check.py::test_s025_1_missing_manifest_names_it` |
| `tests/test_evals.py::test_malformed_manifest_exits_2` | `tests/test_evals_check.py::test_s025_1_a_malformed_manifest_exits_2` |
| `tests/test_evals.py::test_s025_1_this_repository_suite_is_well_formed` | `tests/test_evals_check.py::test_s025_1_this_repository_suite_is_well_formed` |
| `tests/test_evals.py::test_933_skill_grader_only_where_the_prompt_names_no_skill` | `tests/test_evals_check.py::test_933_skill_grader_only_where_the_prompt_names_no_skill` |
| `tests/test_evals.py::test_938_every_case_records_its_autonomy` | `tests/test_evals_check.py::test_938_every_case_records_its_autonomy` |
| `tests/test_evals.py::test_s025_7_the_suite_holds_the_first_cases_from_shipmills_history` | `tests/test_evals_check.py::test_s025_7_the_suite_holds_the_first_cases_from_shipmills_history` |
| `tests/test_evals.py::test_s025_2_ci_runs_evals_check_on_every_pull_request` | `tests/test_evals_check.py::test_s025_2_ci_runs_evals_check_on_every_pull_request` |
| `tests/test_evals.py::test_s025_16_gate_names_the_kinds_short_of_the_first_suite` | `tests/test_evals_check.py::test_s025_16_gate_names_the_kinds_short_of_the_first_suite` |
| `tests/test_evals.py::test_s025_16_gate_is_on_at_the_first_suite_counts` | `tests/test_evals_check.py::test_s025_16_gate_is_on_at_the_first_suite_counts` |
| `tests/test_evals.py::test_s025_16_gate_off_without_a_suite` | `tests/test_evals_check.py::test_s025_16_gate_off_without_a_suite` |
| `tests/test_evals.py::test_s025_16_gate_reports_violations_before_counts` | `tests/test_evals_check.py::test_s025_16_gate_reports_violations_before_counts` |
| `tests/test_evals.py::test_s025_16_check_without_gate_ignores_the_counts` | `tests/test_evals_check.py::test_s025_16_check_without_gate_ignores_the_counts` |

## Lost fixes

| Fix | Held by |
|---|---|
| #929, #930, a scaffold script outside its case ran no case | `tests/test_evals_check.py::test_s025_27_scaffold_script_outside_the_case_directory` |
| #933, #939, a Skill grader on a slash-command prompt never passes | `tests/test_evals_check.py::test_s025_30_a_slash_command_prompt_with_a_skill_grader`, `tests/test_evals_check.py::test_s025_30_a_skill_grader_file_counts_too` |
| #448, #543, `--gate` names the kinds short of the first suite | `tests/test_evals_check.py::test_s025_16_gate_names_the_kinds_short_of_the_first_suite` |
| #455, a grader file that is a FIFO or a device blocked the read | `tests/test_evals_check.py::test_s025_1_a_grader_that_is_not_a_regular_file_is_refused_unread` |
