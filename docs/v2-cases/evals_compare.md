# `evals compare`

Its old code was `src/shipmill/evals.py` and its blocks in `cli.py`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_evals_compare.py::test_s025_8_prints_each_moved_case_and_both_rates` | `tests/test_evals_compare.py::test_s025_8_prints_each_moved_case_and_both_rates` |
| `tests/test_evals_compare.py::test_s025_8_same_results_pass` | `tests/test_evals_compare.py::test_s025_8_same_results_pass` |
| `tests/test_evals_compare.py::test_s025_8_suite_drop_of_exactly_the_tolerance_passes` | `tests/test_evals_compare.py::test_s025_8_suite_drop_of_exactly_the_tolerance_passes` |
| `tests/test_evals_compare.py::test_s025_8_tolerance_flag_changes_the_suite_rule` | `tests/test_evals_compare.py::test_s025_8_tolerance_flag_changes_the_suite_rule` |
| `tests/test_evals_compare.py::test_s025_8_case_regresses_from_three_to_at_most_one` | `tests/test_evals_compare.py::test_s025_8_case_regresses_from_three_to_at_most_one` |
| `tests/test_evals_compare.py::test_s025_8_new_case_passes_two_of_three_on_its_own` | `tests/test_evals_compare.py::test_s025_8_new_case_passes_two_of_three_on_its_own` |
| `tests/test_evals_compare.py::test_s025_8_changed_case_is_judged_against_itself` | `tests/test_evals_compare.py::test_s025_8_changed_case_is_judged_against_itself` |
| `tests/test_evals_compare.py::test_s025_8_removed_case_never_fails` | `tests/test_evals_compare.py::test_s025_8_removed_case_never_fails` |
| `tests/test_evals_compare.py::test_s025_8_changed_names_a_case_the_head_holds` | `tests/test_evals_compare.py::test_s025_8_changed_names_a_case_the_head_holds` |
| `tests/test_evals_compare.py::test_s025_8_malformed_flags_exit_2` | `tests/test_evals_compare.py::test_s025_8_malformed_flags_exit_2` |
| `tests/test_evals_compare.py::test_s025_9_a_run_passes_only_when_every_scored_grader_passed` | `tests/test_evals_compare.py::test_s025_9_a_run_passes_only_when_every_scored_grader_passed` |
| `tests/test_evals_compare.py::test_s025_9_a_real_runner_result_compares_against_itself` | `tests/test_evals_compare.py::test_s025_9_a_real_runner_result_compares_against_itself` |
| `tests/test_evals_compare.py::test_s025_9_an_errored_aborted_or_half_graded_run_fails` | `tests/test_evals_compare.py::test_s025_9_an_errored_aborted_or_half_graded_run_fails` |
| `tests/test_evals_compare.py::test_s025_9_cases_of_one_name_in_two_skills_stay_apart` | `tests/test_evals_compare.py::test_s025_9_cases_of_one_name_in_two_skills_stay_apart` |
| `tests/test_evals_compare.py::test_s025_9_a_run_without_a_scored_grader_is_malformed` | `tests/test_evals_compare.py::test_s025_9_a_run_without_a_scored_grader_is_malformed` |
| `tests/test_evals_compare.py::test_s025_9_malformed_result_names_the_file_and_the_fault` | `tests/test_evals_compare.py::test_s025_9_malformed_result_names_the_file_and_the_fault` |
| `tests/test_evals_compare.py::test_s025_9_a_case_listed_twice_is_malformed` | `tests/test_evals_compare.py::test_s025_9_a_case_listed_twice_is_malformed` |
| `tests/test_evals_compare.py::test_s025_9_missing_or_malformed_fixture_exits_2` | `tests/test_evals_compare.py::test_s025_9_missing_or_malformed_fixture_exits_2` |
| `tests/test_evals_compare.py::test_s025_14_budget_reached_fails_and_compares_nothing` | `tests/test_evals_compare.py::test_s025_14_budget_reached_fails_and_compares_nothing` |
| `tests/test_evals_compare.py::test_s025_14_a_base_stopped_at_its_budget_is_never_compared` | `tests/test_evals_compare.py::test_s025_14_a_base_stopped_at_its_budget_is_never_compared` |
| `tests/test_evals_compare.py::test_s025_14_the_planned_runs_are_each_cases_runs_per_case` | `tests/test_evals_compare.py::test_s025_14_the_planned_runs_are_each_cases_runs_per_case` |
| `tests/test_evals_compare.py::test_s025_14_a_changed_case_the_budget_left_unrun_still_names_the_budget` | `tests/test_evals_compare.py::test_s025_14_a_changed_case_the_budget_left_unrun_still_names_the_budget` |
| `tests/test_evals_compare.py::test_s025_14_a_run_stopped_for_another_reason_is_never_compared` | `tests/test_evals_compare.py::test_s025_14_a_run_stopped_for_another_reason_is_never_compared` |

## Lost fixes

| Fix | Held by |
|---|---|
| #443, #469, two skills' cases of one name read as one | `tests/test_evals_compare.py::test_s025_9_cases_of_one_name_in_two_skills_stay_apart` |
| #443, #469, a changed case the budget left unrun hid the budget | `tests/test_evals_compare.py::test_s025_14_a_changed_case_the_budget_left_unrun_still_names_the_budget` |
