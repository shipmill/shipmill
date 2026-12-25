# `script base-red`

Moved in spec 171's slice 7 (S-171-17) to `commands/script_base__red.py`, its rules to `domain.gate.red_base` and
its reads to `forge.branch_gh`, `forge.merge_reads` and `forge.red_checks`. Off a terminal it prints one JSON
object with `ok`, `command` and the keys `--json` gave; on one, or with `--text`, the lines it printed. It exits 0
with a reading, whatever its state, as before. Three cases changed: a read that fails is a refusal on stdout, exit
2, not a `base_red:` line on stderr; the watch takes the reading as it is, so its refusals of a malformed JSON
text went with that text; and `revert open` reads the same modules, where it loaded the script's

The old and the new command were run on one recording: 15 heads, with and without `--bot-login`, and 8 red heads
whose first attempt was recorded as the second, so that the walk ran. They gave the same states, keys, lines
and errors, 5 culprits and 6 lists of candidates among them; none held a revertable or a released merge, which
the tests hold

## Cases

| Old test | Held by |
|---|---|
| `tests/test_base_red.py::test_s079_2_a_head_with_no_completed_failure_reads_green` | `tests/test_base_red.py::test_s079_2_a_head_with_no_completed_failure_reads_green` |
| `tests/test_base_red.py::test_s079_2_a_newer_green_run_of_a_failed_check_reads_green` | `tests/test_base_red.py::test_s079_2_a_newer_green_run_of_a_failed_check_reads_green` |
| `tests/test_base_red.py::test_s079_2_a_failed_job_on_its_first_attempt_reads_rerun_due` | `tests/test_base_red.py::test_s079_2_a_failed_job_on_its_first_attempt_reads_rerun_due` |
| `tests/test_base_red.py::test_1310_a_check_rerunning_a_failure_is_never_green` | `tests/test_base_red.py::test_1310_a_check_rerunning_a_failure_is_never_green` |
| `tests/test_base_red.py::test_1485_a_failed_dispatched_release_run_on_the_head_reads_green` | `tests/test_base_red.py::test_1485_a_failed_dispatched_release_run_on_the_head_reads_green` |
| `tests/test_base_red.py::test_1485_any_other_failed_run_on_the_head_stays_red` | `tests/test_base_red.py::test_1485_any_other_failed_run_on_the_head_stays_red` |
| `tests/test_base_red.py::test_1485_a_release_run_failing_beside_a_ci_job_leaves_the_ci_job_red` | `tests/test_base_red.py::test_1485_a_release_run_failing_beside_a_ci_job_leaves_the_ci_job_red` |
| `tests/test_base_red.py::test_1485_a_head_without_the_config_reads_a_dispatched_run_red` | `tests/test_base_red.py::test_1485_a_head_without_the_config_reads_a_dispatched_run_red` |
| `tests/test_base_red.py::test_2198_a_failed_dispatched_deploy_run_on_the_head_reads_green` | `tests/test_base_red.py::test_2198_a_failed_dispatched_deploy_run_on_the_head_reads_green` |
| `tests/test_base_red.py::test_2198_the_deploy_workflow_on_another_event_stays_red` | `tests/test_base_red.py::test_2198_the_deploy_workflow_on_another_event_stays_red` |
| `tests/test_base_red.py::test_2198_a_malformed_environments_table_stops_the_reading` | `tests/test_base_red.py::test_2198_a_malformed_environments_table_stops_the_reading` |
| `tests/test_base_red.py::test_s079_3_b_directly_after_a_is_the_one_culprit` | `tests/test_base_red.py::test_s079_3_b_directly_after_a_is_the_one_culprit` |
| `tests/test_base_red.py::test_s079_3_the_unjudged_commits_between_a_and_b_are_candidates_oldest_first` | `tests/test_base_red.py::test_s079_3_the_unjudged_commits_between_a_and_b_are_candidates_oldest_first` |
| `tests/test_base_red.py::test_s079_3_a_red_after_b_is_not_a_candidate` | `tests/test_base_red.py::test_s079_3_a_red_after_b_is_not_a_candidate` |
| `tests/test_base_red.py::test_s079_3_a_check_green_on_none_of_the_limit_commits_reads_no_green` | `tests/test_base_red.py::test_s079_3_a_check_green_on_none_of_the_limit_commits_reads_no_green` |
| `tests/test_base_red.py::test_s079_3_a_commit_status_is_walked_by_its_context` | `tests/test_base_red.py::test_s079_3_a_commit_status_is_walked_by_its_context` |
| `tests/test_base_red.py::test_s079_3_another_workflows_job_of_the_same_name_is_not_the_check` | `tests/test_base_red.py::test_s079_3_another_workflows_job_of_the_same_name_is_not_the_check` |
| `tests/test_base_red.py::test_s079_4_each_candidate_names_its_pull_request_and_why_it_is_not_revertable` | `tests/test_base_red.py::test_s079_4_each_candidate_names_its_pull_request_and_why_it_is_not_revertable` |
| `tests/test_base_red.py::test_s079_4_without_a_bot_login_no_merge_is_the_gates` | `tests/test_base_red.py::test_s079_4_without_a_bot_login_no_merge_is_the_gates` |
| `tests/test_base_red.py::test_s079_4_a_tagged_commit_is_released_in_its_tag` | `tests/test_base_red.py::test_s079_4_a_tagged_commit_is_released_in_its_tag` |
| `tests/test_base_red.py::test_s079_4_a_tag_the_compare_finds_behind_holds_nothing` | `tests/test_base_red.py::test_s079_4_a_tag_the_compare_finds_behind_holds_nothing` |
| `tests/test_base_red.py::test_s079_5_repair_and_asked_name_the_open_pull_request_and_issue` | `tests/test_base_red.py::test_s079_5_repair_and_asked_name_the_open_pull_request_and_issue` |
| `tests/test_base_red.py::test_s079_5_a_green_reading_still_names_the_question_issue` | `tests/test_base_red.py::test_s079_5_a_green_reading_still_names_the_question_issue` |
| `tests/test_base_red.py::test_s079_5_json_prints_one_object_with_the_specs_keys` | `tests/test_base_red.py::test_s079_5_json_prints_one_object_with_the_specs_keys` |
| `tests/test_base_red.py::test_s079_5_the_default_branch_is_read_without_branch` | `tests/test_base_red.py::test_s079_5_the_default_branch_is_read_without_branch` |
| `tests/test_base_red.py::test_s079_5_a_failed_read_a_limit_below_2_or_an_unknown_branch_exits_2_with_no_reading` | `tests/test_base_red.py::test_s079_5_a_failed_read_a_limit_below_2_or_an_unknown_branch_exits_2_with_no_reading` |
| `tests/test_base_red.py::test_s079_14_ci_failures_holds_the_four_steps_for_a_red_default_branch` | `tests/test_base_red.py::test_s079_14_ci_failures_holds_the_four_steps_for_a_red_default_branch` |
| `tests/test_base_red.py::test_s079_14_pr_triage_and_the_watch_name_the_steps_and_the_row` | `tests/test_base_red.py::test_s079_14_pr_triage_and_the_watch_name_the_steps_and_the_row` |
| `tests/test_parallel_gh_reads.py::test_2287_base_red_reads_the_open_items_beside_the_head` | `tests/test_parallel_gh_reads.py::test_2287_base_red_reads_the_open_items_beside_the_head` |
| `tests/test_parallel_gh_reads.py::test_2287_base_red_without_a_bot_login_reads_no_open_items_for_a_green_head` | `tests/test_parallel_gh_reads.py::test_2287_base_red_without_a_bot_login_reads_no_open_items_for_a_green_head` |
| `tests/test_parallel_gh_reads.py::test_2287_base_red_a_failed_head_read_keeps_its_message_over_the_open_items` | `tests/test_parallel_gh_reads.py::test_2287_base_red_a_failed_head_read_keeps_its_message_over_the_open_items` |
| `tests/test_parallel_gh_reads.py::test_2287_base_red_reads_each_failed_jobs_run_beside_the_others` | `tests/test_parallel_gh_reads.py::test_2287_base_red_reads_each_failed_jobs_run_beside_the_others` |
| `tests/test_parallel_gh_reads.py::test_2287_base_red_the_first_failed_jobs_read_keeps_its_message` | `tests/test_parallel_gh_reads.py::test_2287_base_red_the_first_failed_jobs_read_keeps_its_message` |
| `tests/test_parallel_gh_reads.py::test_2287_base_red_walks_a_commits_two_reads_beside_each_other` | `tests/test_parallel_gh_reads.py::test_2287_base_red_walks_a_commits_two_reads_beside_each_other` |
| `tests/test_parallel_gh_reads.py::test_2287_base_red_a_walked_commits_failed_read_keeps_its_message` | `tests/test_parallel_gh_reads.py::test_2287_base_red_a_walked_commits_failed_read_keeps_its_message` |
| `tests/test_pr_triage_scripts_in_package.py::test_s148_9_a_script_loaded_by_its_path_gets_the_package_modules_names` | struck: the script holds no names once its command moved (spec 169) |

## Lost fixes

| Fix | Held by |
|---|---|
| #1310, a check rerunning after a failure read as green | `tests/test_base_red.py::test_1310_a_check_rerunning_a_failure_is_never_green` |
| #1485, a dispatched release run counted as the head's failure | `tests/test_base_red.py::test_1485_a_failed_dispatched_release_run_on_the_head_reads_green` |
| #2198, a dispatched deploy run counted the same | `tests/test_base_red.py::test_2198_a_failed_dispatched_deploy_run_on_the_head_reads_green` |
| #2198, a malformed `[environments]` table stops the reading | `tests/test_base_red.py::test_2198_a_malformed_environments_table_stops_the_reading` |
| #2287, the independent reads run beside each other | `tests/test_parallel_gh_reads.py::test_2287_base_red_walks_a_commits_two_reads_beside_each_other` |
| #2287, the first read in serial order still names the error | `tests/test_parallel_gh_reads.py::test_2287_base_red_the_first_failed_jobs_read_keeps_its_message` |
| #2117, every `gh` call goes through the shared retry | `tests/test_gh_call.py::test_2117_no_skill_script_runs_gh_but_through_gh_call` |
| #2960, the ask is found by its pair, a legacy one is not | `tests/test_s160_pool_markers.py::test_s160_7_the_base_red_lookup_names_only_the_bots_grammar_ask_of_the_branch` |
| #3491, a SHA-256 repo's commit | `tests/test_s169_watch_tiers.py::test_3491_a_base_reading_takes_the_commit_of_a_sha_256_repo` |
