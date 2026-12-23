# `evals explain`

Its old code was `src/shipmill/evals.py` and its blocks in `cli.py`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_evals_explain.py::test_s025_31_one_entry_per_case_that_did_not_pass_with_its_verdict` | `tests/test_evals_explain.py::test_s025_31_one_entry_per_case_that_did_not_pass_with_its_verdict` |
| `tests/test_evals_explain.py::test_s025_31_an_api_error_is_the_harness` | `tests/test_evals_explain.py::test_s025_31_an_api_error_is_the_harness` |
| `tests/test_evals_explain.py::test_s025_31_a_miss_in_gh_jsonl_is_the_harness` | `tests/test_evals_explain.py::test_s025_31_a_miss_in_gh_jsonl_is_the_harness` |
| `tests/test_evals_explain.py::test_s025_31_a_session_that_ran_and_did_the_wrong_thing_is_the_agent` | `tests/test_evals_explain.py::test_s025_31_a_session_that_ran_and_did_the_wrong_thing_is_the_agent` |
| `tests/test_evals_explain.py::test_s025_31_a_session_that_stopped_early_with_no_gh_write_is_the_harness` | `tests/test_evals_explain.py::test_s025_31_a_session_that_stopped_early_with_no_gh_write_is_the_harness` |
| `tests/test_evals_explain.py::test_s025_31_a_run_that_used_its_turns_or_wrote_to_gh_is_the_agent` | `tests/test_evals_explain.py::test_s025_31_a_run_that_used_its_turns_or_wrote_to_gh_is_the_agent` |
| `tests/test_evals_explain.py::test_s025_31_an_early_stop_needs_the_gh_logs` | `tests/test_evals_explain.py::test_s025_31_an_early_stop_needs_the_gh_logs` |
| `tests/test_evals_explain.py::test_s025_31_an_early_stop_wrote_none_of_its_graders_targets` | `tests/test_evals_explain.py::test_s025_31_an_early_stop_wrote_none_of_its_graders_targets` |
| `tests/test_evals_explain.py::test_s025_31_a_grader_target_it_cannot_read_is_bad_input` | `tests/test_evals_explain.py::test_s025_31_a_grader_target_it_cannot_read_is_bad_input` |
| `tests/test_evals_explain.py::test_s025_31_a_failed_case_missing_from_the_suite_is_bad_input` | `tests/test_evals_explain.py::test_s025_31_a_failed_case_missing_from_the_suite_is_bad_input` |
| `tests/test_evals_explain.py::test_s025_31_without_traces_it_reads_each_runs_trace_path` | `tests/test_evals_explain.py::test_s025_31_without_traces_it_reads_each_runs_trace_path` |
| `tests/test_evals_explain.py::test_s025_31_a_case_it_cannot_place_reads_agent_with_the_reason` | `tests/test_evals_explain.py::test_s025_31_a_case_it_cannot_place_reads_agent_with_the_reason` |
| `tests/test_evals_explain.py::test_s025_31_a_pattern_the_grader_read_and_did_not_find_is_the_agent` | `tests/test_evals_explain.py::test_s025_31_a_pattern_the_grader_read_and_did_not_find_is_the_agent` |
| `tests/test_evals_explain.py::test_s025_31_every_case_passed` | `tests/test_evals_explain.py::test_s025_31_every_case_passed` |
| `tests/test_evals_explain.py::test_s025_31_a_case_the_budget_stopped_before_is_named` | `tests/test_evals_explain.py::test_s025_31_a_case_the_budget_stopped_before_is_named` |
| `tests/test_evals_explain.py::test_s025_31_a_malformed_result_is_bad_input_naming_the_file_and_the_fault` | `tests/test_evals_explain.py::test_s025_31_a_malformed_result_is_bad_input_naming_the_file_and_the_fault` |
| `tests/test_evals_explain.py::test_s025_31_a_missing_result_is_bad_input` | `tests/test_evals_explain.py::test_s025_31_a_missing_result_is_bad_input` |

## Lost fixes

| Fix | Held by |
|---|---|
| #950, `pattern not found in file` read as the harness's fault | `tests/test_evals_explain.py::test_s025_31_a_pattern_the_grader_read_and_did_not_find_is_the_agent` |
| #954, a session that stopped early read as the agent's fault | `tests/test_evals_explain.py::test_s025_31_a_session_that_stopped_early_with_no_gh_write_is_the_harness`, `tests/test_evals_explain.py::test_s025_31_an_early_stop_wrote_none_of_its_graders_targets` |
| No number: `--traces` naming no directory, checked in `cli.py` with no test | `tests/test_evals_explain.py::test_s025_31_a_missing_traces_directory_is_bad_input` |
