# `worktrees`

Spec 173's slice 3 (S-173-5). The old tests keep their files and names, and run the moved command. Beside
them `tests/test_worktrees.py::test_s173_5_each_recorded_worktree_gets_the_verdict_reason_and_removal_it_had`
compares a scene of 29 worktrees with what shipmill 0.415.1's wheel said of it and removed
(`tests/fixtures/worktrees/`).

## Cases

| Old test | Held by |
|---|---|
| `tests/test_worktrees.py::test_s002_1_the_table_lists_every_worktree_and_removes_nothing` | `tests/test_worktrees.py::test_s002_1_the_table_lists_every_worktree_and_removes_nothing` |
| `tests/test_worktrees.py::test_s002_1_age_is_whole_hours_under_two_days_then_days` | `tests/test_worktrees.py::test_s002_1_age_is_whole_hours_under_two_days_then_days` |
| `tests/test_worktrees.py::test_s002_2_json_holds_each_worktrees_fields` | `tests/test_worktrees.py::test_s002_2_json_holds_each_worktrees_fields` |
| `tests/test_worktrees.py::test_s002_3_main_current_and_foreign_worktrees_are_kept` | `tests/test_worktrees.py::test_s002_3_main_current_and_foreign_worktrees_are_kept` |
| `tests/test_worktrees.py::test_s002_3_a_gate_checkout_outside_the_repo_is_kept` | `tests/test_worktrees.py::test_s002_3_a_gate_checkout_outside_the_repo_is_kept` |
| `tests/test_worktrees.py::test_s002_4_missing_locked_detached_and_default_branch_are_kept` | `tests/test_worktrees.py::test_s002_4_missing_locked_detached_and_default_branch_are_kept` |
| `tests/test_worktrees.py::test_s002_5_a_worktree_younger_than_a_day_is_kept` | `tests/test_worktrees.py::test_s002_5_a_worktree_younger_than_a_day_is_kept` |
| `tests/test_worktrees.py::test_s002_6_a_live_sessions_cwd_in_the_worktree_keeps_it` | `tests/test_worktrees.py::test_s002_6_a_live_sessions_cwd_in_the_worktree_keeps_it` |
| `tests/test_worktrees.py::test_s002_6_sessions_parse_from_claude_agents_json` | `tests/test_worktrees.py::test_s002_6_sessions_parse_from_claude_agents_json` |
| `tests/test_worktrees.py::test_s002_7_uncommitted_changes_keep_a_worktree` | `tests/test_worktrees.py::test_s002_7_uncommitted_changes_keep_a_worktree` |
| `tests/test_worktrees.py::test_s002_19_a_worktree_holding_another_worktree_is_kept` | `tests/test_worktrees.py::test_s002_19_a_worktree_holding_another_worktree_is_kept` |
| `tests/test_worktrees.py::test_s002_8_commits_not_on_the_default_branch_keep_a_worktree` | `tests/test_worktrees.py::test_s002_8_commits_not_on_the_default_branch_keep_a_worktree` |
| `tests/test_worktrees.py::test_s002_8_a_repo_flag_naming_a_subdirectory_still_compares_whole_commits` | `tests/test_worktrees.py::test_s002_8_a_repo_flag_naming_a_subdirectory_still_compares_whole_commits` |
| `tests/test_worktrees.py::test_s002_8_a_commit_only_on_the_local_default_branch_has_not_landed` | `tests/test_worktrees.py::test_s002_8_a_commit_only_on_the_local_default_branch_has_not_landed` |
| `tests/test_worktrees.py::test_s002_9_a_rebase_merged_branch_is_removable` | `tests/test_worktrees.py::test_s002_9_a_rebase_merged_branch_is_removable` |
| `tests/test_worktrees.py::test_s002_9_a_branch_merged_with_a_merge_commit_is_removable` | `tests/test_worktrees.py::test_s002_9_a_branch_merged_with_a_merge_commit_is_removable` |
| `tests/test_worktrees.py::test_s002_9_a_branch_squashed_from_several_commits_is_removable` | `tests/test_worktrees.py::test_s002_9_a_branch_squashed_from_several_commits_is_removable` |
| `tests/test_worktrees.py::test_s002_9_a_branch_with_no_commits_of_its_own_is_removable` | `tests/test_worktrees.py::test_s002_9_a_branch_with_no_commits_of_its_own_is_removable` |
| `tests/test_worktrees.py::test_s002_9_694_a_branch_merged_into_the_policys_branch_is_removable` | `tests/test_worktrees.py::test_s002_9_694_a_branch_merged_into_the_policys_branch_is_removable` |
| `tests/test_worktrees.py::test_s002_20_694_a_pr_merged_into_the_policys_branch_proves_landing` | `tests/test_worktrees.py::test_s002_20_694_a_pr_merged_into_the_policys_branch_proves_landing` |
| `tests/test_worktrees.py::test_s002_8_694_a_config_without_branch_still_compares_against_origin_head` | `tests/test_worktrees.py::test_s002_8_694_a_config_without_branch_still_compares_against_origin_head` |
| `tests/test_worktrees.py::test_s002_9_697_landing_reads_the_branch_at_origins_default_never_the_checkout` | `tests/test_worktrees.py::test_s002_9_697_landing_reads_the_branch_at_origins_default_never_the_checkout` |
| `tests/test_worktrees.py::test_697_a_malformed_branch_at_origins_default_is_refused_naming_the_ref` | `tests/test_worktrees.py::test_697_a_malformed_branch_at_origins_default_is_refused_naming_the_ref` |
| `tests/test_worktrees.py::test_s002_20_a_force_pushed_head_squash_merged_is_removable` | `tests/test_worktrees.py::test_s002_20_a_force_pushed_head_squash_merged_is_removable` |
| `tests/test_worktrees.py::test_s002_20_a_rebased_and_fixed_pr_squash_merged_is_removable` | `tests/test_worktrees.py::test_s002_20_a_rebased_and_fixed_pr_squash_merged_is_removable` |
| `tests/test_worktrees.py::test_s002_20_a_commit_after_the_merged_head_keeps_the_branch` | `tests/test_worktrees.py::test_s002_20_a_commit_after_the_merged_head_keeps_the_branch` |
| `tests/test_worktrees.py::test_s002_20_a_merged_pr_from_a_reused_branch_name_proves_nothing` | `tests/test_worktrees.py::test_s002_20_a_merged_pr_from_a_reused_branch_name_proves_nothing` |
| `tests/test_worktrees.py::test_s002_20_a_pr_merged_into_another_branch_proves_nothing` | `tests/test_worktrees.py::test_s002_20_a_pr_merged_into_another_branch_proves_nothing` |
| `tests/test_worktrees.py::test_s002_20_1207_a_review_worktree_at_the_merged_head_is_removable` | `tests/test_worktrees.py::test_s002_20_1207_a_review_worktree_at_the_merged_head_is_removable` |
| `tests/test_worktrees.py::test_s002_20_1207_a_locally_rebased_copy_of_the_merged_commits_is_removable` | `tests/test_worktrees.py::test_s002_20_1207_a_locally_rebased_copy_of_the_merged_commits_is_removable` |
| `tests/test_worktrees.py::test_s002_20_1207_a_rebased_copy_with_a_commit_of_its_own_keeps_its_branch` | `tests/test_worktrees.py::test_s002_20_1207_a_rebased_copy_with_a_commit_of_its_own_keeps_its_branch` |
| `tests/test_worktrees.py::test_s002_20_1207_a_changelog_only_difference_is_the_only_one_forgiven` | `tests/test_worktrees.py::test_s002_20_1207_a_changelog_only_difference_is_the_only_one_forgiven` |
| `tests/test_worktrees.py::test_s002_20_1207_an_open_or_elsewhere_merged_number_proves_nothing` | `tests/test_worktrees.py::test_s002_20_1207_an_open_or_elsewhere_merged_number_proves_nothing` |
| `tests/test_worktrees.py::test_s002_20_1207_a_pull_head_that_cannot_be_fetched_keeps_the_branch` | `tests/test_worktrees.py::test_s002_20_1207_a_pull_head_that_cannot_be_fetched_keeps_the_branch` |
| `tests/test_worktrees.py::test_s002_21_1213_a_whitespace_only_change_of_a_landed_commit_is_kept` | `tests/test_worktrees.py::test_s002_21_1213_a_whitespace_only_change_of_a_landed_commit_is_kept` |
| `tests/test_worktrees.py::test_s002_21_1213_a_whitespace_only_change_of_a_merged_prs_commit_is_kept` | `tests/test_worktrees.py::test_s002_21_1213_a_whitespace_only_change_of_a_merged_prs_commit_is_kept` |
| `tests/test_worktrees.py::test_s002_22_1213_a_git_without_verbatim_matches_no_commit_by_patch_id` | `tests/test_worktrees.py::test_s002_22_1213_a_git_without_verbatim_matches_no_commit_by_patch_id` |
| `tests/test_worktrees.py::test_s002_20_1207_the_numbered_branch_names` | `tests/test_worktrees.py::test_s002_20_1207_the_numbered_branch_names` |
| `tests/test_worktrees.py::test_s002_20_merged_prs_are_read_once_for_the_branches_ahead_only` | `tests/test_worktrees.py::test_s002_20_merged_prs_are_read_once_for_the_branches_ahead_only` |
| `tests/test_worktrees.py::test_s002_20_merged_prs_are_read_only_for_worktrees_the_local_checks_leave` | `tests/test_worktrees.py::test_s002_20_merged_prs_are_read_only_for_worktrees_the_local_checks_leave` |
| `tests/test_worktrees.py::test_s002_11_a_failing_merged_pr_read_judges_nothing` | `tests/test_worktrees.py::test_s002_11_a_failing_merged_pr_read_judges_nothing` |
| `tests/test_worktrees.py::test_s002_20_gh_reads_each_merged_heads_history` | `tests/test_worktrees.py::test_s002_20_gh_reads_each_merged_heads_history` |
| `tests/test_worktrees.py::test_s002_20_gh_reads_many_branches_in_queries_github_accepts` | `tests/test_worktrees.py::test_s002_20_gh_reads_many_branches_in_queries_github_accepts` |
| `tests/test_worktrees.py::test_s002_11_a_merged_pr_answer_shipmill_cannot_read_is_refused` | `tests/test_worktrees.py::test_s002_11_a_merged_pr_answer_shipmill_cannot_read_is_refused` |
| `tests/test_worktrees.py::test_s002_20_1207_gh_reads_pull_requests_by_number_in_the_same_request` | `tests/test_worktrees.py::test_s002_20_1207_gh_reads_pull_requests_by_number_in_the_same_request` |
| `tests/test_worktrees.py::test_s002_20_a_query_of_numbers_alone_defines_no_unused_fragment` | `tests/test_worktrees.py::test_s002_20_a_query_of_numbers_alone_defines_no_unused_fragment` |
| `tests/test_worktrees.py::test_s002_11_1207_any_other_error_on_a_number_is_refused` | `tests/test_worktrees.py::test_s002_11_1207_any_other_error_on_a_number_is_refused` |
| `tests/test_worktrees.py::test_s002_10_an_open_pull_request_keeps_a_worktree` | `tests/test_worktrees.py::test_s002_10_an_open_pull_request_keeps_a_worktree` |
| `tests/test_worktrees.py::test_the_checks_run_in_the_spec_order` | `tests/test_worktrees.py::test_the_checks_run_in_the_spec_order` |
| `tests/test_worktrees.py::test_s002_11_a_failing_claude_agents_is_refused` | `tests/test_worktrees.py::test_s002_11_a_failing_claude_agents_is_refused` |
| `tests/test_worktrees.py::test_s002_11_a_missing_claude_is_refused` | `tests/test_worktrees.py::test_s002_11_a_missing_claude_is_refused` |
| `tests/test_worktrees.py::test_s002_11_the_command_exits_2_and_removes_nothing_when_claude_fails` | `tests/test_worktrees.py::test_s002_11_the_command_exits_2_and_removes_nothing_when_claude_fails` |
| `tests/test_worktrees.py::test_s002_11_a_failing_gh_pr_list_judges_nothing` | `tests/test_worktrees.py::test_s002_11_a_failing_gh_pr_list_judges_nothing` |
| `tests/test_worktrees.py::test_s002_11_gh_pr_list_fails_or_prints_bad_rows` | `tests/test_worktrees.py::test_s002_11_gh_pr_list_fails_or_prints_bad_rows` |
| `tests/test_worktrees.py::test_worktree_list_parses_every_kind_of_record` | `tests/test_worktrees.py::test_worktree_list_parses_every_kind_of_record` |
| `tests/test_worktrees.py::test_a_worktree_list_shipmill_cannot_read_is_refused` | `tests/test_worktrees.py::test_a_worktree_list_shipmill_cannot_read_is_refused` |
| `tests/test_worktrees.py::test_s002_12_prune_removes_each_removable_worktree_and_its_branch_only` | `tests/test_worktrees.py::test_s002_12_prune_removes_each_removable_worktree_and_its_branch_only` |
| `tests/test_worktrees.py::test_s002_12_prune_json_marks_the_removed_rows` | `tests/test_worktrees.py::test_s002_12_prune_json_marks_the_removed_rows` |
| `tests/test_worktrees.py::test_s002_13_dry_run_prints_would_remove_and_touches_nothing` | `tests/test_worktrees.py::test_s002_13_dry_run_prints_would_remove_and_touches_nothing` |
| `tests/test_worktrees.py::test_s002_13_dry_run_without_prune_exits_2_before_judging` | `tests/test_worktrees.py::test_s002_13_dry_run_without_prune_exits_2_before_judging` |
| `tests/test_worktrees.py::test_s002_14_a_branch_git_cannot_delete_stops_the_prune` | `tests/test_worktrees.py::test_s002_14_a_branch_git_cannot_delete_stops_the_prune` |
| `tests/test_worktrees.py::test_s002_14_a_worktree_git_refuses_to_remove_stops_the_prune` | `tests/test_worktrees.py::test_s002_14_a_worktree_git_refuses_to_remove_stops_the_prune` |
| `tests/test_worktrees.py::test_s002_23_1926_a_rewritten_branch_whose_pr_merged_loses_its_worktree_and_keeps_its_branch` | `tests/test_worktrees.py::test_s002_23_1926_a_rewritten_branch_whose_pr_merged_loses_its_worktree_and_keeps_its_branch` |
| `tests/test_worktrees.py::test_s002_23_1926_a_rewritten_branch_with_an_uncommitted_change_is_kept` | `tests/test_worktrees.py::test_s002_23_1926_a_rewritten_branch_with_an_uncommitted_change_is_kept` |
| `tests/test_worktrees.py::test_s002_23_1926_a_rewritten_branch_with_an_open_pr_is_kept` | `tests/test_worktrees.py::test_s002_23_1926_a_rewritten_branch_with_an_open_pr_is_kept` |
| `tests/test_worktrees.py::test_s002_24_2062_a_worktree_whose_pr_closed_unmerged_loses_its_directory_and_keeps_its_branch` | `tests/test_worktrees.py::test_s002_24_2062_a_worktree_whose_pr_closed_unmerged_loses_its_directory_and_keeps_its_branch` |
| `tests/test_worktrees.py::test_s002_24_2062_a_closed_unmerged_pr_with_an_uncommitted_change_is_kept` | `tests/test_worktrees.py::test_s002_24_2062_a_closed_unmerged_pr_with_an_uncommitted_change_is_kept` |
| `tests/test_worktrees.py::test_s002_24_2062_a_reopened_or_newer_open_pr_or_another_base_keeps_the_worktree` | `tests/test_worktrees.py::test_s002_24_2062_a_reopened_or_newer_open_pr_or_another_base_keeps_the_worktree` |
| `tests/test_worktrees.py::test_s002_24_2062_a_merged_pr_by_the_same_name_takes_precedence` | `tests/test_worktrees.py::test_s002_24_2062_a_merged_pr_by_the_same_name_takes_precedence` |
| `tests/test_worktrees.py::test_s002_24_2062_gh_reads_closed_unmerged_prs_in_the_same_request` | `tests/test_worktrees.py::test_s002_24_2062_gh_reads_closed_unmerged_prs_in_the_same_request` |
| `tests/test_worktrees.py::test_s002_11_prune_removes_nothing_when_claude_or_gh_fails` | `tests/test_worktrees.py::test_s002_11_prune_removes_nothing_when_claude_or_gh_fails` |
| `tests/test_worktrees.py::test_s044_12_the_factory_counts_kept_shipmill_worktrees_over_seven_days` | `tests/test_worktrees.py::test_s044_12_the_factory_counts_kept_shipmill_worktrees_over_seven_days` |

## Lost fixes

| Fix | Held by |
|---|---|
| #244, a force-pushed head that merged read as not landed | `tests/test_worktrees.py::test_s002_20_a_force_pushed_head_squash_merged_is_removable` |
| #694, landing measured against origin/HEAD and not the policy's branch | `tests/test_worktrees.py::test_s002_9_694_a_branch_merged_into_the_policys_branch_is_removable`, `tests/test_worktrees.py::test_s002_20_694_a_pr_merged_into_the_policys_branch_proves_landing`, `tests/test_worktrees.py::test_s002_8_694_a_config_without_branch_still_compares_against_origin_head` |
| #697, the branch read from the checkout's own config | `tests/test_worktrees.py::test_s002_9_697_landing_reads_the_branch_at_origins_default_never_the_checkout`, `tests/test_worktrees.py::test_697_a_malformed_branch_at_origins_default_is_refused_naming_the_ref` |
| #709, 126 branches in one query refused by GitHub | `tests/test_worktrees.py::test_s002_20_gh_reads_many_branches_in_queries_github_accepts` |
| #1207, a review worktree and a locally rebased copy of a merged pull request kept | `tests/test_worktrees.py::test_s002_20_1207_a_review_worktree_at_the_merged_head_is_removable`, `tests/test_worktrees.py::test_s002_20_1207_a_locally_rebased_copy_of_the_merged_commits_is_removable`, `tests/test_worktrees.py::test_s002_20_1207_a_rebased_copy_with_a_commit_of_its_own_keeps_its_branch`, `tests/test_worktrees.py::test_s002_20_1207_a_changelog_only_difference_is_the_only_one_forgiven`, `tests/test_worktrees.py::test_s002_20_1207_an_open_or_elsewhere_merged_number_proves_nothing`, `tests/test_worktrees.py::test_s002_20_1207_a_pull_head_that_cannot_be_fetched_keeps_the_branch`, `tests/test_worktrees.py::test_s002_20_1207_the_numbered_branch_names`, `tests/test_worktrees.py::test_s002_20_1207_gh_reads_pull_requests_by_number_in_the_same_request`, `tests/test_worktrees.py::test_s002_11_1207_any_other_error_on_a_number_is_refused` |
| #1213, a whitespace-only change matched by patch id | `tests/test_worktrees.py::test_s002_21_1213_a_whitespace_only_change_of_a_landed_commit_is_kept`, `tests/test_worktrees.py::test_s002_21_1213_a_whitespace_only_change_of_a_merged_prs_commit_is_kept`, `tests/test_worktrees.py::test_s002_22_1213_a_git_without_verbatim_matches_no_commit_by_patch_id` |
| #1926, a rewritten worktree whose pull request merged kept for ever | `tests/test_worktrees.py::test_s002_23_1926_a_rewritten_branch_whose_pr_merged_loses_its_worktree_and_keeps_its_branch`, `tests/test_worktrees.py::test_s002_23_1926_a_rewritten_branch_with_an_uncommitted_change_is_kept`, `tests/test_worktrees.py::test_s002_23_1926_a_rewritten_branch_with_an_open_pr_is_kept` |
| #2062, a worktree whose pull request closed unmerged kept for ever | `tests/test_worktrees.py::test_s002_24_2062_a_worktree_whose_pr_closed_unmerged_loses_its_directory_and_keeps_its_branch`, `tests/test_worktrees.py::test_s002_24_2062_a_closed_unmerged_pr_with_an_uncommitted_change_is_kept`, `tests/test_worktrees.py::test_s002_24_2062_a_reopened_or_newer_open_pr_or_another_base_keeps_the_worktree`, `tests/test_worktrees.py::test_s002_24_2062_a_merged_pr_by_the_same_name_takes_precedence`, `tests/test_worktrees.py::test_s002_24_2062_gh_reads_closed_unmerged_prs_in_the_same_request` |
| #2875, a review or land branch named with its session's id not read as its pull request's | `tests/test_worktrees.py::test_s002_20_1207_the_numbered_branch_names` |
