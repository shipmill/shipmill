# `script shipped`

Moved in spec 169's slice 9 (S-169-20) to `commands/script_shipped.py`, its rules to
`domain/release/shipped.py` (a tag's stage and range) and `domain/items/closing.py` (the issues its commits close), and
its reads to `forge/shipped_reads.py`. Two cases changed: `--json` prints one
object whose `fixed` holds the record per closed issue the script printed a line for, and a commit
message is read by `domain.items.closing.line_closes`, which takes no `#0` and no number past 18 digits.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_pr_triage_scripts_in_package.py::test_s148_9_a_script_loaded_by_its_path_gets_the_package_modules_names` | struck: the script holds no names once its command moved (spec 169) |
| `tests/test_ship_watch.py::test_368_a_range_whose_pr_names_a_missing_number_still_lists_its_fixes` | `tests/test_ship_watch.py::test_368_a_range_whose_pr_names_a_missing_number_still_lists_its_fixes` |
| `tests/test_shipped.py::test_368_a_numeric_repo_name_reaches_graphql_as_a_string` | `tests/test_shipped.py::test_368_a_numeric_repo_name_reaches_graphql_as_a_string` |
| `tests/test_shipped.py::test_368_an_unresolvable_number_is_skipped_and_the_rest_still_reported` | `tests/test_shipped.py::test_368_an_unresolvable_number_is_skipped_and_the_rest_still_reported` |
| `tests/test_shipped.py::test_368_any_other_graphql_error_stops_the_whole_batch` | `tests/test_shipped.py::test_368_any_other_graphql_error_stops_the_whole_batch` |
| `tests/test_shipped.py::test_368_collect_reads_commit_trailers_and_merged_prs_once` | `tests/test_shipped.py::test_368_collect_reads_commit_trailers_and_merged_prs_once` |
| `tests/test_shipped.py::test_368_github_s_closing_links_count_only_in_the_repo` | `tests/test_shipped.py::test_368_github_s_closing_links_count_only_in_the_repo` |
| `tests/test_shipped.py::test_368_only_graphql_s_not_found_answer_passes_a_failed_gh` | `tests/test_shipped.py::test_368_only_graphql_s_not_found_answer_passes_a_failed_gh` |
| `tests/test_shipped.py::test_754_120_commits_are_read_in_ceil_120_over_the_batch_queries` | `tests/test_shipped.py::test_754_120_commits_are_read_in_ceil_120_over_the_batch_queries` |
| `tests/test_shipped.py::test_754_a_commit_github_does_not_have_stops_the_run` | `tests/test_shipped.py::test_754_a_commit_github_does_not_have_stops_the_run` |
| `tests/test_shipped.py::test_754_an_empty_range_makes_no_call` | `tests/test_shipped.py::test_754_an_empty_range_makes_no_call` |
| `tests/test_shipped.py::test_754_each_query_stays_well_under_github_s_node_limit` | `tests/test_shipped.py::test_754_each_query_stays_well_under_github_s_node_limit` |
| `tests/test_shipped.py::test_754_more_issues_than_a_query_takes_are_read_in_batches` | `tests/test_shipped.py::test_754_more_issues_than_a_query_takes_are_read_in_batches` |
| `tests/test_shipped.py::test_754_the_issues_are_read_in_one_query` | `tests/test_shipped.py::test_754_the_issues_are_read_in_one_query` |
| `tests/test_shipped.py::test_s021_9_a_deployment_s_records_carry_the_environment_as_their_stage` | `tests/test_shipped.py::test_s021_9_a_deployment_s_records_carry_the_environment_as_their_stage` |
| `tests/test_shipped.py::test_s021_9_a_first_stable_reads_its_whole_history` | `tests/test_shipped.py::test_s021_9_a_first_stable_reads_its_whole_history` |
| `tests/test_shipped.py::test_s021_9_a_first_stable_reports_the_fixes_its_oldest_rc_held` | `tests/test_shipped.py::test_s021_9_a_first_stable_reports_the_fixes_its_oldest_rc_held` |
| `tests/test_shipped.py::test_s021_9_a_stable_promotion_reports_every_fix_its_rc_held` | `tests/test_shipped.py::test_s021_9_a_stable_promotion_reports_every_fix_its_rc_held` |
| `tests/test_shipped.py::test_s021_9_environment_must_be_an_environment_s_name` | `tests/test_shipped.py::test_s021_9_environment_must_be_an_environment_s_name` |
| `tests/test_shipped.py::test_s021_9_json_prints_one_record_per_closed_issue_with_its_stage` | `tests/test_shipped.py::test_s021_9_json_prints_one_record_per_closed_issue_with_its_stage` |
| `tests/test_shipped.py::test_s021_9_the_flags_that_posted_a_notice_are_gone` | `tests/test_shipped.py::test_s021_9_the_flags_that_posted_a_notice_are_gone` |
| `tests/test_shipped.py::test_s160_23_a_bodys_keyword_names_nothing_and_the_titles_does` | `tests/test_shipped.py::test_s160_23_a_bodys_keyword_names_nothing_and_the_titles_does` |

## Lost fixes

| Fix | Held by |
|---|---|
| A moved major tag fetched with `--force` | `tests/test_shipped.py::test_s169_20_script_shipped_fetches_a_moved_major_tag` |
| #368, a number that resolves to nothing is skipped | `tests/test_shipped.py::test_368_an_unresolvable_number_is_skipped_and_the_rest_still_reported` |
| #392, a stage per tag | `tests/test_shipped.py::test_s021_9_json_prints_one_record_per_closed_issue_with_its_stage` |
| #393, a deployment's own stage | `tests/test_shipped.py::test_s021_9_a_deployment_s_records_carry_the_environment_as_their_stage` |
| #416, a keyword at a line's start alone | `tests/test_shipped.py::test_s169_20_script_shipped_reads_a_commits_keyword_at_a_lines_start_alone` |
| #548, the CLI pinned to the plugin's release | struck: the pin served the notice's write, gone since #921 |
| #754, the reads batched | `tests/test_shipped.py::test_754_120_commits_are_read_in_ceil_120_over_the_batch_queries` |
| #799, a write through `shipmill gh` | struck: the command writes nothing since #921 |
| #921, no notice on a fixed issue (D-69) | `tests/test_shipped.py::test_s021_9_the_flags_that_posted_a_notice_are_gone` |
| #2117, a read that met a transient error run once more | `tests/test_gh_call.py::test_2117_each_script_family_runs_a_502_read_once_more` |
| Spec 160, a body's keyword counts only as GitHub links it | `tests/test_shipped.py::test_s160_23_a_bodys_keyword_names_nothing_and_the_titles_does` |
| #2765, the script guarded to run with the package | `tests/test_scripts_all_in_package.py::test_s148_9_every_script_is_the_guard_and_the_shim` |
| #2771, no skill script loaded from its file | `tests/test_scripts_all_in_package.py::test_s148_9_no_package_module_loads_a_skill_script_from_its_file` |
