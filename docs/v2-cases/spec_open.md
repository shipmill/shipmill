# `spec open`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_spec_open.py::test_s053_1_one_commit_on_origins_default_branch_a_pull_request_and_the_verdict` | `tests/test_spec_open.py::test_s053_1_one_commit_on_origins_default_branch_a_pull_request_and_the_verdict` |
| `tests/test_spec_open.py::test_s053_1_the_commit_subject_lowercases_the_first_letter_but_not_an_acronym` | `tests/test_spec_open.py::test_s053_1_the_commit_subject_lowercases_the_first_letter_but_not_an_acronym` |
| `tests/test_spec_open.py::test_s053_1_a_pull_request_url_it_cant_use_says_what_was_left_behind` | struck: `open_pull` reads the URL and refuses one it can't use (`tests/test_pr_open.py`); what a failed create leaves is held by `tests/test_spec_open.py::test_s171_34_a_create_that_fails_says_the_branch_is_pushed` |
| `tests/test_spec_open.py::test_s053_2_the_verdict_names_the_goals_the_spec_serves` | `tests/test_spec_open.py::test_s053_2_the_verdict_names_the_goals_the_spec_serves` |
| `tests/test_spec_open.py::test_s053_2_a_serves_line_naming_no_goal_id_is_refused` | `tests/test_spec_open.py::test_s053_2_a_serves_line_naming_no_goal_id_is_refused` |
| `tests/test_spec_open.py::test_s053_2_body_file_follows_the_spec_for_line_and_with_paths_share_the_commit` | `tests/test_spec_open.py::test_s053_2_body_file_follows_the_spec_for_line_and_with_paths_share_the_commit` |
| `tests/test_spec_open.py::test_1623_a_with_file_main_changed_since_the_working_tree_was_made_is_refused` | `tests/test_spec_open.py::test_1623_a_file_main_changed_since_the_working_tree_was_made_is_refused` |
| `tests/test_spec_open.py::test_1623_a_working_tree_on_mains_head_opens_with_the_file_as_before` | `tests/test_spec_open.py::test_1623_a_working_tree_on_mains_head_opens_with_the_file_as_before` |
| `tests/test_spec_open.py::test_1623_a_spec_file_main_changed_since_the_working_tree_was_made_is_refused` | `tests/test_spec_open.py::test_1623_a_spec_main_changed_since_the_working_tree_was_made_is_refused` |
| `tests/test_spec_open.py::test_s053_2_a_with_path_that_isnt_a_file_of_the_repo_is_refused` | `tests/test_spec_open.py::test_s053_2_a_with_path_that_isnt_a_file_of_the_repo_is_refused` |
| `tests/test_spec_open.py::test_s053_2_a_with_path_through_a_symlinked_folder_is_refused` | `tests/test_spec_open.py::test_s053_2_a_with_path_through_a_symlinked_folder_or_named_twice_is_refused` |
| `tests/test_spec_open.py::test_s053_3_without_issue_it_exits_2_naming_issue_and_the_feature_issue` | `tests/test_spec_open.py::test_s053_3_without_issue_it_exits_2_naming_issue_and_reads_no_github` |
| `tests/test_spec_open.py::test_s053_3_through_the_cli_it_exits_2_and_runs_no_gh` | `tests/test_spec_open.py::test_s053_3_without_issue_it_exits_2_naming_issue_and_reads_no_github` |
| `tests/test_spec_open.py::test_s053_4_issue_must_be_an_open_issue_of_the_repo` | `tests/test_spec_open.py::test_s053_4_issue_must_be_an_open_issue_of_the_repo` |
| `tests/test_spec_open.py::test_s053_5_a_path_not_shaped_docs_specs_nnn_slug_is_refused` | `tests/test_spec_open.py::test_s053_5_a_path_not_shaped_docs_specs_nnn_slug_is_refused` |
| `tests/test_spec_open.py::test_s053_5_a_missing_spec_file_is_refused` | `tests/test_spec_open.py::test_s053_5_a_missing_or_symlinked_spec_file_is_refused` |
| `tests/test_spec_open.py::test_s053_5_a_spec_failing_specs_py_check_is_refused_with_its_messages` | `tests/test_spec_open.py::test_s053_5_a_spec_failing_specs_py_check_is_refused_with_its_messages` |
| `tests/test_spec_open.py::test_s053_5_a_spec_not_approved_is_refused` | `tests/test_spec_open.py::test_s053_5_a_spec_not_approved_is_refused` |
| `tests/test_spec_open.py::test_s053_6_a_spec_branch_on_origin_is_refused_and_left_alone` | `tests/test_spec_open.py::test_s053_6_a_spec_branch_on_origin_is_refused_and_left_alone` |
| `tests/test_spec_open.py::test_s053_6_with_a_fake_origin_nothing_is_published` | `tests/test_spec_open.py::test_s053_6_a_spec_branch_on_origin_is_refused_and_left_alone` |
| `tests/test_spec_open.py::test_s053_7_every_github_call_runs_as_the_app_with_the_marker` | `tests/test_spec_open.py::test_s053_7_every_write_runs_as_the_app_with_the_marker` |
| `tests/test_spec_open.py::test_s053_7_without_the_apps_key_it_exits_2_with_shipmill_ghs_reason_before_any_push` | `tests/test_spec_open.py::test_s053_7_without_the_apps_key_it_exits_2_before_any_push` |
| `tests/test_spec_open.py::test_s053_7_without_app_id_it_exits_2_with_shipmill_ghs_refusal` | `tests/test_spec_open.py::test_s082_5_not_chosen_names_the_choices_and_no_one_call` |
| `tests/test_spec_open.py::test_s053_7_identity_host_writes_as_the_host_as_shipmill_gh_does` | `tests/test_spec_open.py::test_s053_7_identity_host_writes_as_the_host` |
| `tests/test_spec_open.py::test_s053_4_the_cli_reads_the_issue_through_shipmill_gh` | `tests/test_spec_open.py::test_s053_4_issue_must_be_an_open_issue_of_the_repo`, `tests/test_spec_open.py::test_s053_4_an_issue_that_cant_be_read_is_refused` |
| `tests/test_spec_open.py::test_s119_5_outside_the_gate_session_writes_the_origin_lines_as_the_bodys_last_paragraph` | `tests/test_spec_open.py::test_s119_5_the_origin_lines_are_the_bodys_last_paragraph` |
| `tests/test_spec_open.py::test_s119_5_in_a_gate_session_the_body_ends_with_the_lines_shipmill_gh_would_write` | `tests/test_spec_open.py::test_s119_5_the_origin_lines_are_the_bodys_last_paragraph` |
| `tests/test_spec_open.py::test_s119_5_the_gate_session_is_read_from_the_env` | `tests/test_spec_open.py::test_s119_5_the_origin_lines_are_the_bodys_last_paragraph` |
| `tests/test_spec_open.py::test_s119_5_a_gate_session_id_out_of_form_exits_2_before_anything_runs` | `tests/test_spec_open.py::test_s119_5_a_missing_or_misplaced_session_is_refused` |
| `tests/test_spec_open.py::test_s119_5_a_missing_or_misplaced_session_exits_2_before_any_write` | `tests/test_spec_open.py::test_s119_5_a_missing_or_misplaced_session_is_refused` |
| `tests/test_spec_open.py::test_s119_5_a_body_file_carrying_an_origin_line_is_refused_before_any_write` | `tests/test_spec_open.py::test_s119_5_a_body_file_carrying_an_origin_line_is_refused` |
| `tests/test_spec_open.py::test_s119_5_through_shipmill_gh_a_steered_session_opens_with_its_lines_above_the_marker` | `tests/test_spec_open.py::test_s119_5_the_origin_lines_are_the_bodys_last_paragraph` |
| `tests/test_spec_open.py::test_s119_5_through_shipmill_gh_the_gate_session_gets_its_lines_from_the_gate` | `tests/test_spec_open.py::test_s119_5_the_origin_lines_are_the_bodys_last_paragraph` |
| `tests/test_spec_open.py::test_s119_5_through_the_cli_without_session_outside_the_gate_nothing_is_written` | `tests/test_spec_open.py::test_s119_5_a_missing_or_misplaced_session_is_refused` |
| `tests/test_spec_open.py::test_s053_8_the_feature_issue_reads_blocked_until_the_spec_pull_request_merges` | `tests/test_spec_open.py::test_s053_8_the_feature_issue_reads_blocked_until_the_spec_pull_request_merges` |
| `tests/test_spec_open_contradictions.py::test_s099_9_a_finding_stops_spec_open_before_any_write` | `tests/test_spec_open_contradictions.py::test_s099_9_a_finding_stops_spec_open_before_any_write` |
| `tests/test_spec_open_contradictions.py::test_s099_9_a_decision_the_with_file_adds_counts_and_the_spec_opens` | `tests/test_spec_open_contradictions.py::test_s099_9_a_decision_the_with_file_adds_counts_and_the_spec_opens` |
| `tests/test_spec_open_contradictions.py::test_s099_15_an_amendment_whose_every_finding_the_default_branch_has_opens` | `tests/test_spec_open_contradictions.py::test_s099_15_an_amendment_whose_every_finding_the_default_branch_has_opens` |
| `tests/test_spec_open_contradictions.py::test_s099_15_a_finding_the_amendment_adds_exits_2_printing_only_it` | `tests/test_spec_open_contradictions.py::test_s099_15_a_finding_the_amendment_adds_is_refused_naming_only_it` |
| `tests/test_spec_open_contradictions.py::test_contradictions_that_cant_run_raise_rather_than_read_as_none` | `tests/test_spec_open_contradictions.py::test_contradictions_that_cant_run_raise_rather_than_read_as_none` |
| `tests/test_spec_open_contradictions.py::test_contradictions_that_crash_with_exit_1_raise_rather_than_read_as_none` | `tests/test_spec_open_contradictions.py::test_contradictions_that_crash_with_exit_1_raise_rather_than_read_as_none` |
| `tests/test_spec_open_contradictions.py::test_s099_9_through_the_cli_a_finding_exits_2_printing_each_and_writes_nothing` | `tests/test_spec_open_contradictions.py::test_s099_9_a_finding_stops_spec_open_before_any_write` |
| `tests/test_agent_identity.py::test_s082_5_spec_open_refuses_identity_none_before_its_first_write` | `tests/test_spec_open.py::test_s082_5_identity_none_is_the_owners_choice` |
| `tests/test_agent_identity.py::test_s082_5_spec_open_not_chosen_names_the_choices_and_no_one_call` | `tests/test_spec_open.py::test_s082_5_not_chosen_names_the_choices_and_no_one_call` |
| `tests/test_leaks_check.py::test_s081_12_spec_open_refuses_a_body_file_before_its_first_write` | `tests/test_spec_open.py::test_s081_12_a_leak_in_the_body_file_is_refused_and_not_quoted` |
| `tests/test_leaks_check.py::test_s081_12_spec_open_refuses_a_token_in_its_body_file_with_no_private_file` | `tests/test_spec_open.py::test_s081_12_a_leak_in_the_body_file_is_refused_and_not_quoted` |
| `tests/test_leaks_check.py::test_s081_12_spec_open_with_a_clean_body_file_goes_on` | `tests/test_spec_open.py::test_s081_12_a_clean_body_and_commit_go_on` |
| `tests/test_leaks_check.py::test_s081_12_spec_open_refuses_the_commit_it_would_push_before_the_push` | `tests/test_spec_open.py::test_s081_12_a_leak_in_the_commit_is_refused_before_the_push` |
| `tests/test_leaks_check.py::test_s081_12_spec_open_pushes_a_clean_commit` | `tests/test_spec_open.py::test_s081_12_a_clean_body_and_commit_go_on` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1623, a file the default branch changed since was committed over | `tests/test_spec_open.py::test_1623_a_file_main_changed_since_the_working_tree_was_made_is_refused`, `tests/test_spec_open.py::test_1623_a_spec_main_changed_since_the_working_tree_was_made_is_refused` |
| #1699 and #2127, a contradiction the spec adds, and one its copy on the default branch has | `tests/test_spec_open_contradictions.py::test_s099_9_a_finding_stops_spec_open_before_any_write`, `tests/test_spec_open_contradictions.py::test_s099_15_an_amendment_whose_every_finding_the_default_branch_has_opens` |
| f16fa6925, a `--with` path through a symlinked folder | `tests/test_spec_open.py::test_s053_2_a_with_path_through_a_symlinked_folder_or_named_twice_is_refused` |
| 7be2307b2, what a failed create leaves behind is said | `tests/test_spec_open.py::test_s171_34_a_create_that_fails_says_the_branch_is_pushed` |
| #1422, the leak check of a push no hook sees | `tests/test_spec_open.py::test_s081_12_a_leak_in_the_commit_is_refused_before_the_push` |
| a second run was refused by the branch the first pushed (S-171-3) | `tests/test_spec_open.py::test_s171_34_a_run_after_a_write_that_failed_finishes_and_repeats_nothing`, `tests/test_spec_open.py::test_s171_34_a_second_run_writes_nothing_and_says_already`, `tests/test_spec_open.py::test_s171_34_the_gates_next_session_finishes_the_run_of_one_that_failed` |
