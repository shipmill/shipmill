# `review history`

Moved in spec 169's slice 13a (S-169-38); `review_history.py` is gone. Its rules are in
`domain.area_history`, its git reads in `store.area_log`, its GitHub reads in `forge.area_reads`.
C-5 of `docs/v2-lift-findings.md` is fixed on the way: `domain.area_history.sentence` reads what a
question asks. The config is read whole and strictly, so a key `shipmill upgrade` removes is
refused

Run beside 0.390.0 on eight pull requests of this repo, the JSON was the same but for the new `ok` and
`command`, and the text was the same; the sentence was the same on 98 real questions and decided
comments

## Cases

| Old test | Held by |
|---|---|
| `tests/test_review_history.py::test_s073_1_reverts_of_a_touched_file_in_the_window_are_listed` | `tests/test_review_history.py::test_s073_1_reverts_of_a_touched_file_in_the_window_are_listed` |
| `tests/test_review_history.py::test_s073_1_a_revert_older_than_days_or_off_the_touched_files_is_not_listed` | `tests/test_review_history.py::test_s073_1_a_revert_older_than_days_or_off_the_touched_files_is_not_listed` |
| `tests/test_review_history.py::test_s073_1_a_reverts_line_for_another_repo_is_not_read` | `tests/test_review_history.py::test_s073_1_a_reverts_line_for_another_repo_is_not_read` |
| `tests/test_review_history.py::test_s073_1_a_merge_commits_pull_request_is_read` | `tests/test_review_history.py::test_s073_1_a_merge_commits_pull_request_is_read` |
| `tests/test_review_history.py::test_s073_2_a_question_answered_by_a_collaborator_is_a_settled_decision` | `tests/test_review_history.py::test_s073_2_a_question_answered_by_a_collaborator_is_a_settled_decision` |
| `tests/test_review_history.py::test_s073_2_the_question_sentence_skips_the_needs_decision_and_relay_refused_pairs` | `tests/test_review_history.py::test_s073_2_the_question_sentence_skips_the_needs_decision_and_relay_refused_pairs` |
| `tests/test_review_history.py::test_s073_2_a_reply_by_an_outsider_or_with_the_agent_marker_is_no_answer` | `tests/test_review_history.py::test_s073_2_a_reply_by_an_outsider_or_with_the_agent_marker_is_no_answer` |
| `tests/test_review_history.py::test_s073_2_a_decided_comment_is_listed_with_whether_a_veto_followed` | `tests/test_review_history.py::test_s073_2_a_decided_comment_is_listed_with_whether_a_veto_followed` |
| `tests/test_review_history.py::test_s073_3_incident_issues_naming_a_touched_file_or_its_directory_are_listed` | `tests/test_review_history.py::test_s073_3_incident_issues_naming_a_touched_file_or_its_directory_are_listed` |
| `tests/test_review_history.py::test_s073_3_a_top_level_directory_counts_only_with_its_slash` | `tests/test_review_history.py::test_s073_3_a_top_level_directory_counts_only_with_its_slash` |
| `tests/test_review_history.py::test_s073_3_the_configured_incident_label_is_read` | `tests/test_review_history.py::test_s073_3_the_configured_incident_label_is_read` |
| `tests/test_review_history.py::test_s073_3_postmortems_changed_in_the_window_naming_a_touched_file_are_listed` | `tests/test_review_history.py::test_s073_3_postmortems_changed_in_the_window_naming_a_touched_file_are_listed` |
| `tests/test_review_history.py::test_s073_4_open_pull_requests_sharing_a_touched_file_are_listed` | `tests/test_review_history.py::test_s073_4_open_pull_requests_sharing_a_touched_file_are_listed` |
| `tests/test_review_history.py::test_s073_5_ids_run_across_kinds_with_a_limit_per_kind` | `tests/test_review_history.py::test_s073_5_ids_run_across_kinds_with_a_limit_per_kind` |
| `tests/test_review_history.py::test_s073_5_every_kind_empty_prints_none` | `tests/test_review_history.py::test_s073_5_every_kind_empty_prints_none` |
| `tests/test_review_history.py::test_s073_6_an_untrusted_authors_text_is_left_out` | `tests/test_review_history.py::test_s073_6_an_untrusted_authors_text_is_left_out` |
| `tests/test_review_history.py::test_s073_6_a_revert_quoting_an_untrusted_pull_requests_title_leaves_it_out` | `tests/test_review_history.py::test_s073_6_a_revert_quoting_an_untrusted_pull_requests_title_leaves_it_out` |
| `tests/test_review_history.py::test_s073_7_before_lists_only_items_dated_before_that_commit` | `tests/test_review_history.py::test_s073_7_before_lists_only_items_dated_before_that_commit` |
| `tests/test_review_history.py::test_s073_8_bad_input_exits_2_naming_the_fix_and_prints_nothing` | `tests/test_review_history.py::test_s073_8_bad_input_is_refused_naming_the_fix` |
| `tests/test_review_history.py::test_s073_8_a_failed_github_read_exits_2_and_prints_nothing` | `tests/test_review_history.py::test_s073_8_a_failed_github_read_fails_whole` |
| `tests/test_review_history.py::test_s073_8_a_checkout_without_the_default_branch_names_the_fetch` | `tests/test_review_history.py::test_s073_8_a_checkout_without_the_default_branch_names_the_fetch` |
| `tests/test_review_history.py::test_s073_9_the_open_pr_brief_holds_the_history_its_check_and_its_report` | `tests/test_review_history.py::test_s073_9_the_open_pr_brief_holds_the_history_its_check_and_its_report` |
| `tests/test_review_history.py::test_open_pull_requests_are_read_a_page_at_a_time` | `tests/test_review_history.py::test_open_pull_requests_are_read_a_page_at_a_time` |
| `tests/test_review_history.py::test_merged_pull_requests_are_read_fifty_a_query` | `tests/test_review_history.py::test_merged_pull_requests_are_read_fifty_a_query` |
| `tests/test_review_history.py::test_a_pull_requests_comments_past_the_first_page_are_read_a_page_at_a_time` | `tests/test_review_history.py::test_a_pull_requests_comments_past_the_first_page_are_read_a_page_at_a_time` |
| `tests/test_review_history.py::test_incident_issues_are_read_a_page_at_a_time_by_their_label` | `tests/test_review_history.py::test_incident_issues_are_read_a_page_at_a_time_by_their_label` |
| `tests/test_review_history.py::test_a_malformed_page_is_refused` | `tests/test_review_history.py::test_a_malformed_page_is_refused` |
| `tests/test_review_history.py::test_a_number_with_no_pull_request_reads_as_none` | `tests/test_review_history.py::test_a_number_with_no_pull_request_reads_as_none` |
| `tests/test_review_history.py::test_another_graphql_error_fails` | `tests/test_review_history.py::test_another_graphql_error_fails` |
| `tests/test_review_history.py::test_a_pull_request_github_lacks_is_missing` | `tests/test_review_history.py::test_a_pull_request_or_an_app_github_lacks_is_none_and_another_failure_fails` |

## Lost fixes

| Fix | Held by |
|---|---|
| 1f7cb40fe, a question's sentence read as its hidden line and mention | `tests/test_review_history.py::test_s169_38_a_questions_sentence_is_read_past_its_opening_pairs`, `tests/test_review_history.py::test_s073_2_the_question_sentence_skips_the_needs_decision_and_relay_refused_pairs` |
| 1f7cb40fe, a top-level directory matched as a word of prose | `tests/test_review_history.py::test_s073_3_a_top_level_directory_counts_only_with_its_slash` |
| #1361, a revert quoting an outsider's title printed it (D-16) | `tests/test_review_history.py::test_s073_6_a_revert_quoting_an_untrusted_pull_requests_title_leaves_it_out` |
| #2980 and #2977, a question and a decided comment read by their opening pair (spec 160) | `tests/test_review_history.py::test_s073_2_a_question_answered_by_a_collaborator_is_a_settled_decision` |
| #3033, a veto counts by its reading, a typed one by nothing | `tests/test_review_history.py::test_s073_2_a_decided_comment_is_listed_with_whether_a_veto_followed` |
| #1000, a host without `gh` gets the fix, not a traceback | `tests/test_review_history.py::test_a_host_without_gh_is_told_to_install_it` |
| #2828, every `gh` call on the one path (spec 155) | `tests/test_s166_forge_spawns.py::test_s166_28_no_gh_subprocess_outside_gh_call_and_the_named_exceptions` |
| #3319, an author trusted by write access (D-223) | `src/shipmill/domain/items/area_history.py`: `Trust` asks `author_rules.trusted` |
