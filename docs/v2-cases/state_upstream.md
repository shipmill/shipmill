# `state upstream`

Moved in spec 169's slice 9 (S-169-20) to `commands/state_upstream.py`, its rules to
`domain/items/upstream_reports.py` and its reads to `forge/upstream_reads.py`. Two cases changed: the
command prints one object, where the script printed a JSON line per report, and it reads the whole
config, where the script read `[product]` alone.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_3299_trust_by_write_access.py::test_3299_an_author_is_never_trusted_by_another_repos_permission` | `tests/test_3299_trust_by_write_access.py::test_3299_an_author_is_never_trusted_by_another_repos_permission` |
| `tests/test_chains_upstream_setup_in_package.py::test_s148_9_a_script_loaded_by_its_path_gets_the_package_modules_names` | struck: the script holds no names once its command moved (spec 169) |
| `tests/test_coordinator_e2e.py::test_s038_26_a_fault_in_one_component_is_routed_to_another_and_closed_back` | `tests/test_coordinator_e2e.py::test_s038_26_a_fault_in_one_component_is_routed_to_another_and_closed_back` |
| `tests/test_label_case_blind_readers.py::test_s151_11_upstream_reads_a_report_labelled_needs_decision_in_another_case` | `tests/test_label_case_blind_readers.py::test_s151_11_upstream_reads_a_report_labelled_needs_decision_in_another_case` |
| `tests/test_pypi_window.py::test_the_intake_and_upstream_scripts_retry_the_pinned_cli_once` | `tests/test_pypi_window.py::test_the_intake_and_upstream_scripts_retry_the_pinned_cli_once` |
| `tests/test_pypi_window.py::test_upstream_reports_pypi_doesnt_serve_are_the_row_not_unreadable` | `tests/test_pypi_window.py::test_upstream_reports_pypi_doesnt_serve_are_the_row_not_unreadable` |
| `tests/test_s148_reads_in_process.py::test_the_watch_reads_upstream_and_chains_in_process` | `tests/test_s148_reads_in_process.py::test_the_watch_reads_upstream_in_process` |
| `tests/test_s148_reads_in_process.py::test_upstream_reads_the_rows_of_the_folder_it_was_given` | `tests/test_s148_reads_in_process.py::test_upstream_reads_the_rows_of_the_folder_it_was_given` |
| `tests/test_s160_body_readers.py::test_s160_an_upstream_reports_check_is_its_reading` | `tests/test_s160_body_readers.py::test_s160_an_upstream_reports_check_is_its_reading` |
| `tests/test_status_comment_readers.py::test_s090_6_upstream_state_reads_the_same_with_a_status_comment` | `tests/test_status_comment_readers.py::test_s090_6_upstream_state_reads_the_same_with_a_status_comment` |
| `tests/test_status_comment_readers.py::test_s090_7_upstream_and_watch_readers_ignore_a_later_edit` | `tests/test_status_comment_readers.py::test_s090_7_upstream_and_watch_readers_ignore_a_later_edit` |
| `tests/test_upstream_state.py::test_s038_18_a_child_that_cant_be_read_exits_2` | `tests/test_upstream_state.py::test_s038_18_a_child_that_cant_be_read_exits_2` |
| `tests/test_upstream_state.py::test_s038_18_a_config_it_refuses_exits_2_before_any_read` | `tests/test_upstream_state.py::test_s038_18_a_config_it_refuses_exits_2_before_any_read` |
| `tests/test_upstream_state.py::test_s038_18_a_gh_failure_exits_2_with_no_partial_report` | `tests/test_upstream_state.py::test_s038_18_a_gh_failure_exits_2_with_no_partial_report` |
| `tests/test_upstream_state.py::test_s038_18_a_labelled_report_with_no_question_waits_too` | `tests/test_upstream_state.py::test_s038_18_a_labelled_report_with_no_question_waits_too` |
| `tests/test_upstream_state.py::test_s038_18_a_pull_request_closed_unmerged_closes_the_report_as_not_planned` | `tests/test_upstream_state.py::test_s038_18_a_pull_request_closed_unmerged_closes_the_report_as_not_planned` |
| `tests/test_upstream_state.py::test_s038_18_comments_are_paged_back_to_the_question` | `tests/test_upstream_state.py::test_s038_18_comments_are_paged_back_to_the_question` |
| `tests/test_upstream_state.py::test_s038_18_one_line_per_open_report_of_the_home_and_every_listed_repo` | `tests/test_upstream_state.py::test_s038_18_one_line_per_open_report_of_the_home_and_every_listed_repo` |
| `tests/test_upstream_state.py::test_s038_18_the_listed_repos_are_read_with_the_product_token` | `tests/test_upstream_state.py::test_s038_18_the_listed_repos_are_read_with_the_product_token` |
| `tests/test_upstream_state.py::test_s038_18_the_text_lines_and_exit_0_when_nothing_is_due` | `tests/test_upstream_state.py::test_s038_18_the_text_lines_and_exit_0_when_nothing_is_due` |
| `tests/test_upstream_state.py::test_s038_19_an_outsiders_comment_never_answers_and_their_marker_never_asks` | `tests/test_upstream_state.py::test_s038_19_an_outsiders_comment_never_answers_and_their_marker_never_asks` |
| `tests/test_upstream_state.py::test_s038_19_an_untrusted_report_reads_untrusted_and_nothing_of_it_is_read` | `tests/test_upstream_state.py::test_s038_19_an_untrusted_report_reads_untrusted_and_nothing_of_it_is_read` |
| `tests/test_upstream_state.py::test_s038_19_the_bot_login_and_trusted_authors_are_read` | `tests/test_upstream_state.py::test_s038_19_the_bot_login_and_trusted_authors_are_read` |
| `tests/test_upstream_state.py::test_s038_20_a_depends_reading_alone_makes_a_child` | `tests/test_upstream_state.py::test_s038_20_a_depends_reading_alone_makes_a_child` |
| `tests/test_upstream_state.py::test_s038_20_a_stand_in_line_puts_link_in_the_route_due_note` | `tests/test_upstream_state.py::test_s038_20_a_stand_in_line_puts_link_in_the_route_due_note` |
| `tests/test_upstream_state.py::test_s038_20_children_are_sub_issues_and_depends_readings_each_once_across_repos` | `tests/test_upstream_state.py::test_s038_20_children_are_sub_issues_and_depends_readings_each_once_across_repos` |
| `tests/test_upstream_state.py::test_s038_21_a_failing_run_is_one_unreadable_row` | `tests/test_upstream_state.py::test_s038_21_a_failing_run_is_one_unreadable_row` |
| `tests/test_upstream_state.py::test_s038_21_a_malformed_repos_is_refused` | `tests/test_upstream_state.py::test_s038_21_a_malformed_repos_is_refused` |
| `tests/test_upstream_state.py::test_s038_21_product_repos_reads_the_same_on_310` | `tests/test_upstream_state.py::test_s038_21_product_repos_is_read` (changed: the Python 3.10 reader went, R-10) |
| `tests/test_upstream_state.py::test_s038_21_the_310_reader_refuses_repos_it_cant_read` | struck: the Python 3.10 reader went (R-10), and the package needs Python 3.14 |
| `tests/test_upstream_state.py::test_s038_21_the_gate_starts_a_session_for_due_reports_only` | `tests/test_upstream_state.py::test_s038_21_the_gate_starts_a_session_for_due_reports_only` |
| `tests/test_upstream_state.py::test_s038_21_the_watch_reports_the_due_asked_and_untrusted_reports` | `tests/test_upstream_state.py::test_s038_21_the_watch_reports_the_due_asked_and_untrusted_reports` |
| `tests/test_upstream_state.py::test_s038_21_without_product_repos_no_upstream_state_runs` | `tests/test_upstream_state.py::test_s038_21_without_product_repos_no_upstream_state_runs` |
| `tests/test_upstream_state.py::test_s042_14_a_check_failed_comment_after_it_reads_check_failed` | `tests/test_upstream_state.py::test_s042_14_a_check_failed_comment_after_it_reads_check_failed` |
| `tests/test_upstream_state.py::test_s042_14_a_trusted_check_waiting_comment_reads_asked` | `tests/test_upstream_state.py::test_s042_14_a_trusted_check_waiting_comment_reads_asked` |
| `tests/test_upstream_state.py::test_s042_14_any_other_check_waiting_comment_leaves_it_verify_due` | `tests/test_upstream_state.py::test_s042_14_any_other_check_waiting_comment_leaves_it_verify_due` |
| `tests/test_upstream_state.py::test_s042_7_a_child_closed_as_not_planned_reads_close_due_not_planned_over_the_check` | `tests/test_upstream_state.py::test_s042_7_a_child_closed_as_not_planned_reads_close_due_not_planned_over_the_check` |
| `tests/test_upstream_state.py::test_s042_7_a_closed_child_without_a_close_time_exits_2` | `tests/test_upstream_state.py::test_s042_7_a_closed_child_without_a_close_time_exits_2` |
| `tests/test_upstream_state.py::test_s042_7_a_fix_child_closed_after_the_check_failed_makes_it_verify_due_again` | `tests/test_upstream_state.py::test_s042_7_a_fix_child_closed_after_the_check_failed_makes_it_verify_due_again` |
| `tests/test_upstream_state.py::test_s042_7_a_report_with_a_check_whose_children_landed_reads_verify_due` | `tests/test_upstream_state.py::test_s042_7_a_report_with_a_check_whose_children_landed_reads_verify_due` |
| `tests/test_upstream_state.py::test_s042_7_a_trusted_check_failed_comment_after_the_newest_close_reads_check_failed` | `tests/test_upstream_state.py::test_s042_7_a_trusted_check_failed_comment_after_the_newest_close_reads_check_failed` |
| `tests/test_upstream_state.py::test_s042_7_an_untrusted_report_with_a_check_stays_untrusted` | `tests/test_upstream_state.py::test_s042_7_an_untrusted_report_with_a_check_stays_untrusted` |
| `tests/test_upstream_state.py::test_s042_7_any_other_check_failed_comment_leaves_it_verify_due` | `tests/test_upstream_state.py::test_s042_7_any_other_check_failed_comment_leaves_it_verify_due` |
| `tests/test_upstream_state.py::test_s042_7_the_bot_s_check_failed_comment_counts_only_with_the_bot_login` | `tests/test_upstream_state.py::test_s042_7_the_bot_s_check_failed_comment_counts_only_with_the_bot_login` |
| `tests/test_upstream_state.py::test_s042_7_the_comments_and_children_queries_ask_for_their_times` | `tests/test_upstream_state.py::test_s042_7_the_comments_and_children_queries_ask_for_their_times` |
| `tests/test_upstream_state.py::test_s042_8_the_upstream_due_row_names_verify_due_and_check_failed_reports` | `tests/test_upstream_state.py::test_s042_8_the_upstream_due_row_names_verify_due_and_check_failed_reports` |
| `tests/test_upstream_state.py::test_s042_8_the_watch_counts_check_failed_as_a_triage_action` | `tests/test_upstream_state.py::test_s042_8_the_watch_counts_check_failed_as_a_triage_action` |

## Lost fixes

| Fix | Held by |
|---|---|
| #588, a product's reports read for its coordinator | `tests/test_upstream_state.py::test_s038_18_one_line_per_open_report_of_the_home_and_every_listed_repo` |
| #597, a pinned shipmill uv's index doesn't list yet, run once more | `tests/test_pypi_window.py::test_the_intake_and_upstream_scripts_retry_the_pinned_cli_once` |
| #718, a report's `## Check` run before it closes (spec 042) | `tests/test_upstream_state.py::test_s042_7_a_report_with_a_check_whose_children_landed_reads_verify_due` |
| #740, a check a person runs by hand waits on them | `tests/test_upstream_state.py::test_s042_14_a_trusted_check_waiting_comment_reads_asked` |
| Spec 151, a label's name compared case-blind | `tests/test_label_case_blind_readers.py::test_s151_11_upstream_reads_a_report_labelled_needs_decision_in_another_case` |
| Spec 160, a child named by a reading, never by a `Depends on` line | `tests/test_upstream_state.py::test_s038_20_a_depends_reading_alone_makes_a_child` |
| Spec 160, a check read from a pair or a reading | `tests/test_s160_body_readers.py::test_s160_an_upstream_reports_check_is_its_reading` |
| #3299, an author judged by the write access of the report's own repo (D-223) | `tests/test_3299_trust_by_write_access.py::test_3299_an_author_is_never_trusted_by_another_repos_permission` |
| #2879, read in the watch's process, in its checkout | `tests/test_s148_reads_in_process.py::test_the_watch_reads_upstream_in_process` |
| #2765, the script guarded to run with the package | `tests/test_scripts_all_in_package.py::test_s148_9_every_script_is_the_guard_and_the_shim` |
| #3114, the item rules in one module | struck: a move with no change of behaviour; the rules are `domain.items.item_rules`' |
