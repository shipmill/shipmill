# `script retro findings`

Moved in spec 169's slice 14 (S-169-25), with `proposal` ([script_retro_proposal.md](script_retro_proposal.md)) and
`dedupe` ([script_retro_dedupe.md](script_retro_dedupe.md)); `scripts/retro.py` keeps the lines importing what
`pr_gate.py` and the others read an item's thread with, until 4.2. Its JSON is one object with `ok`, `command`
and `repo` beside the `window`, `findings` and `proposed` it printed; the window's times are ISO 8601 with
their offset, and a failed read is the refusal `FAILED`, exit 2, as before

## Cases

| Old test | Held by |
|---|---|
| `tests/test_retro.py::test_s077_1_records_reviews_and_inline_comments_of_the_window_are_listed` | `tests/test_retro_findings.py::test_s077_1_records_reviews_and_inline_comments_of_the_window_are_listed` |
| `tests/test_retro.py::test_s077_1_a_review_on_a_commit_github_no_longer_holds_is_listed_without_a_head` | `tests/test_retro_findings.py::test_s077_1_a_review_on_a_commit_github_no_longer_holds_is_listed_without_a_head` |
| `tests/test_retro.py::test_s077_2_an_unmerged_pull_lists_its_newest_trusted_comment_at_the_close_as_a_refusal` | `tests/test_retro_findings.py::test_s077_2_an_unmerged_pull_lists_its_newest_trusted_comment_at_the_close_as_a_refusal` |
| `tests/test_retro.py::test_s077_3_outsiders_and_marked_text_are_left_out_and_long_text_is_cut` | `tests/test_retro_findings.py::test_s077_3_outsiders_and_marked_text_are_left_out_and_long_text_is_cut` |
| `tests/test_retro.py::test_s077_4_proposed_lists_trusted_marked_rule_proposals_in_any_state` | `tests/test_retro_findings.py::test_s077_4_proposed_lists_trusted_marked_rule_proposals_in_any_state` |
| `tests/test_retro.py::test_s077_5_json_has_its_three_keys_and_bad_input_or_a_failed_read_exits_2_with_no_list` | `tests/test_retro_findings.py::test_s077_5_s169_25_findings_json_has_ok_and_command_and_a_failed_read_is_refused_with_no_list` |
| `tests/test_retro.py::test_findings_reads_120_pull_requests_in_3_queries` | `tests/test_retro_findings.py::test_findings_reads_120_pull_requests_in_3_queries` |
| `tests/test_retro.py::test_findings_pages_on_alone_a_connection_longer_than_its_page` | `tests/test_retro_findings.py::test_findings_pages_on_alone_a_connection_longer_than_its_page` |
| `tests/test_retro.py::test_findings_pages_shrink_while_github_rejects_them_for_their_resource_limits` | `tests/test_retro_findings.py::test_findings_pages_shrink_while_github_rejects_them_for_their_resource_limits` |
| `tests/test_retro.py::test_findings_graphql_sends_typed_variables_and_hands_back_a_resource_limit` | `tests/test_retro_findings.py::test_findings_graphql_sends_typed_variables_and_hands_back_a_resource_limit` |
| `tests/test_retro.py::test_findings_reads_every_page_as_json_lines` | `tests/test_retro_findings.py::test_findings_reads_every_page_of_the_proposals_as_json_lines` |
| `tests/test_retro.py::test_s112_11_a_retro_read_refused_by_a_limit_is_not_retried_by_retro` | `tests/test_retro_findings.py::test_s112_11_a_retro_read_refused_by_a_limit_is_not_retried_by_retro` |
| `tests/test_retro.py::test_retro_and_metrics_parse_as_python_3_10` | `tests/test_ship_watch_scripts_in_package.py::test_s169_23_the_moved_scripts_hold_the_guard_and_the_command_alone` |
| `tests/test_gh_call_limit.py::test_s011_23_the_reads_metrics_and_retro_make_never_wait_in_gh_call` | `tests/test_gh_call_limit.py::test_s011_23_the_reads_metrics_and_retro_make_never_wait_in_gh_call` |
| `tests/test_ship_watch_scripts_in_package.py::test_s148_9_each_script_is_the_guard_and_the_shim_under_40_lines_on_python_3_10` | `tests/test_ship_watch_scripts_in_package.py::test_s169_23_the_moved_scripts_hold_the_guard_and_the_command_alone` |
| `tests/test_ship_watch_scripts_in_package.py::test_s148_9_a_script_loaded_by_its_path_gets_the_package_modules_names` | struck: the script runs the commands and holds no name to read, as metrics.py and trends.py since slice 12 |
| `tests/test_ship_watch_scripts_in_package.py::test_s148_9_the_command_and_the_script_print_the_scripts_usage` | `tests/test_ship_watch_scripts_in_package.py::test_s169_23_the_moved_scripts_hold_the_guard_and_the_command_alone` |
| `tests/test_retro_gather.py::test_s169_24_the_old_parser_and_the_script_table_know_neither` | `tests/test_retro_gather.py::test_s169_24_the_old_parser_and_the_script_table_know_neither`, `tests/test_retro_findings.py::test_s169_25_the_rest_of_script_retro_runs_from_commands_and_the_old_module_holds_imports_alone` |

## Lost fixes

| Fix | Held by |
|---|---|
| #3299, an author whose association reads NONE or CONTRIBUTOR trusted by write access (D-223); findings now asks it too | `tests/test_retro_findings.py::test_s169_25_a_person_whose_association_reads_none_counts_with_write_access` |
| #3042 and #3038, a legacy spelling read as nothing | `tests/test_retro_findings.py::test_s077_4_proposed_lists_trusted_marked_rule_proposals_in_any_state` |
| #3011, a rule proposal read as its pair | `tests/test_retro_findings.py::test_s077_4_proposed_lists_trusted_marked_rule_proposals_in_any_state` |
| #3004, a review record read as spec 160's opening `review` pair | `tests/test_retro_findings.py::test_s077_1_records_reviews_and_inline_comments_of_the_window_are_listed` |
| #2828 and #2117, every `gh` call on the one path, at the report's priority, a transient error run once more | `tests/test_gh_call_limit.py::test_s011_23_the_reads_metrics_and_retro_make_never_wait_in_gh_call`, `tests/test_retro_findings.py::test_s112_11_a_retro_read_refused_by_a_limit_is_not_retried_by_retro` |
| #2865 and #2781, the skill script a guard, its logic in the package | `tests/test_ship_watch_scripts_in_package.py::test_s169_23_the_moved_scripts_hold_the_guard_and_the_command_alone` |
| #1383 and #1376, 50 pull requests per GraphQL query | `tests/test_retro_findings.py::test_findings_reads_120_pull_requests_in_3_queries` |
| #1359, the findings and the proposals (S-077-1 to S-077-5) | `tests/test_retro_findings.py::test_s077_1_records_reviews_and_inline_comments_of_the_window_are_listed`, `tests/test_retro_findings.py::test_s077_4_proposed_lists_trusted_marked_rule_proposals_in_any_state` |
