# The gate's checkout and its sessions' worktrees

Spec 173's slice 3: the refresh and the catch-up of `ops/checkout.py`, and the session worktrees of
`ops/worktrees.py`, which the old gate runs on until the switch. The old tests keep their files and names.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_gate.py::test_refresh_moves_a_detached_checkout_to_the_default_branch` | `tests/test_gate.py::test_refresh_moves_a_detached_checkout_to_the_default_branch` |
| `tests/test_gate.py::test_refresh_694_moves_to_the_policys_branch_not_an_older_origin_head` | `tests/test_gate.py::test_refresh_694_moves_to_the_policys_branch_not_an_older_origin_head` |
| `tests/test_gate.py::test_refresh_refuses_a_working_copy` | `tests/test_gate.py::test_refresh_refuses_a_working_copy` |
| `tests/test_gate.py::test_refresh_offers_a_worktree_for_a_dirty_working_copy` | `tests/test_gate.py::test_refresh_offers_a_worktree_for_a_dirty_working_copy` |
| `tests/test_gate.py::test_refresh_detaches_a_linked_worktree_left_on_a_branch` | `tests/test_gate.py::test_refresh_detaches_a_linked_worktree_left_on_a_branch` |
| `tests/test_gate.py::test_refresh_694_never_takes_the_branch_from_a_sessions_own_config` | `tests/test_gate.py::test_refresh_694_never_takes_the_branch_from_a_sessions_own_config` |
| `tests/test_gate.py::test_956_refresh_moves_untracked_files_in_the_way_aside_in_a_linked_worktree` | `tests/test_gate.py::test_956_refresh_moves_untracked_files_in_the_way_aside_in_a_linked_worktree` |
| `tests/test_gate.py::test_956_refresh_without_files_in_the_way_says_nothing` | `tests/test_gate.py::test_956_refresh_without_files_in_the_way_says_nothing` |
| `tests/test_gate.py::test_956_refresh_moves_nothing_in_the_main_working_tree` | `tests/test_gate.py::test_956_refresh_moves_nothing_in_the_main_working_tree` |
| `tests/test_gate.py::test_889_refresh_passes_the_branch_to_git_only_inside_a_refspec` | `tests/test_gate.py::test_889_refresh_passes_the_branch_to_git_only_inside_a_refspec` |
| `tests/test_gate.py::test_refresh_without_detach_refuses_a_linked_worktree_on_a_branch` | `tests/test_gate.py::test_refresh_without_detach_refuses_a_linked_worktree_on_a_branch` |
| `tests/test_gate.py::test_refresh_refuses_a_dirty_linked_worktree_naming_the_files` | `tests/test_gate.py::test_refresh_refuses_a_dirty_linked_worktree_naming_the_files` |
| `tests/test_gate_catch_up.py::test_886_a_default_branch_checked_out_nowhere_moves_by_ref_fetch` | `tests/test_gate_catch_up.py::test_886_a_default_branch_checked_out_nowhere_moves_by_ref_fetch` |
| `tests/test_gate_catch_up.py::test_886_a_clean_main_checkout_on_the_default_branch_pulls` | `tests/test_gate_catch_up.py::test_886_a_clean_main_checkout_on_the_default_branch_pulls` |
| `tests/test_gate_catch_up.py::test_886_a_held_tick_still_catches_up_and_a_launch_does_too` | `tests/test_gate_catch_up.py::test_886_a_held_tick_still_catches_up_and_a_launch_does_too` |
| `tests/test_gate_catch_up.py::test_886_a_dirty_checkout_changes_nothing` | `tests/test_gate_catch_up.py::test_886_a_dirty_checkout_changes_nothing` |
| `tests/test_gate_catch_up.py::test_886_a_branch_ahead_changes_nothing` | `tests/test_gate_catch_up.py::test_886_a_branch_ahead_changes_nothing` |
| `tests/test_gate_catch_up.py::test_886_a_diverged_branch_changes_nothing` | `tests/test_gate_catch_up.py::test_886_a_diverged_branch_changes_nothing` |
| `tests/test_gate_catch_up.py::test_886_a_default_branch_checked_out_in_another_worktree_changes_nothing` | `tests/test_gate_catch_up.py::test_886_a_default_branch_checked_out_in_another_worktree_changes_nothing` |
| `tests/test_gate_catch_up.py::test_886_an_up_to_date_branch_prints_nothing` | `tests/test_gate_catch_up.py::test_886_an_up_to_date_branch_prints_nothing` |
| `tests/test_gate_catch_up.py::test_886_a_dry_run_says_what_it_would_move_and_moves_nothing` | `tests/test_gate_catch_up.py::test_886_a_dry_run_says_what_it_would_move_and_moves_nothing` |
| `tests/test_gate_catch_up.py::test_886_catch_up_false_runs_no_step` | `tests/test_gate_catch_up.py::test_886_catch_up_false_runs_no_step` |
| `tests/test_gate_catch_up.py::test_886_a_failed_catch_up_prints_one_line_and_leaves_the_tick_as_it_was` | `tests/test_gate_catch_up.py::test_886_a_failed_catch_up_prints_one_line_and_leaves_the_tick_as_it_was` |
| `tests/test_gate_catch_up.py::test_886_a_config_read_that_fails_is_the_catch_ups_error` | `tests/test_gate_catch_up.py::test_886_a_config_read_that_fails_is_the_catch_ups_error` |
| `tests/test_gate_catch_up.py::test_886_a_branch_name_is_never_read_as_a_git_option` | `tests/test_gate_catch_up.py::test_886_a_branch_name_is_never_read_as_a_git_option` |
| `tests/test_gate_catch_up.py::test_886_catch_up_defaults_to_true` | `tests/test_gate_catch_up.py::test_886_catch_up_defaults_to_true` |
| `tests/test_gate_catch_up.py::test_886_the_config_refuses_a_catch_up_that_is_not_a_boolean` | `tests/test_gate_catch_up.py::test_886_the_config_refuses_a_catch_up_that_is_not_a_boolean` |
| `tests/test_gate_fetch_once.py::test_2502_a_quiet_tick_whose_head_did_not_move_runs_no_fetch` | `tests/test_gate_fetch_once.py::test_2502_a_quiet_tick_whose_head_did_not_move_runs_no_fetch` |
| `tests/test_gate_fetch_once.py::test_2502_a_tick_whose_head_moved_fetches_once_reads_the_config_once_and_catches_up` | `tests/test_gate_fetch_once.py::test_2502_a_tick_whose_head_moved_fetches_once_reads_the_config_once_and_catches_up` |
| `tests/test_gate_fetch_once.py::test_2502_a_clean_checkout_on_main_fast_forwards_from_the_fetched_ref` | `tests/test_gate_fetch_once.py::test_2502_a_clean_checkout_on_main_fast_forwards_from_the_fetched_ref` |
| `tests/test_gate_fetch_once.py::test_2502_a_release_that_moved_fetches_the_tags_though_the_head_did_not` | `tests/test_gate_fetch_once.py::test_2502_a_release_that_moved_fetches_the_tags_though_the_head_did_not` |
| `tests/test_gate_fetch_once.py::test_2502_a_failed_head_read_fetches_as_before` | `tests/test_gate_fetch_once.py::test_2502_a_failed_head_read_fetches_as_before` |
| `tests/test_gate_fetch_once.py::test_2502_with_no_pre_check_the_catch_up_fetches_as_before` | `tests/test_gate_fetch_once.py::test_2502_with_no_pre_check_the_catch_up_fetches_as_before` |
| `tests/test_gate_fetch_once.py::test_2502_a_refreshed_walk_shares_its_fetch_with_the_catch_up` | `tests/test_gate_fetch_once.py::test_2502_a_refreshed_walk_shares_its_fetch_with_the_catch_up` |
| `tests/test_gate_fetch_once.py::test_2502_the_sweeps_git_reads_run_one_ls_remote_and_one_fetch` | `tests/test_gate_fetch_once.py::test_2502_the_sweeps_git_reads_run_one_ls_remote_and_one_fetch` |
| `tests/test_gate_fetch_once.py::test_2502_the_walk_passes_the_branch_it_fetched_and_no_snapshot_flag_names_it` | `tests/test_gate_fetch_once.py::test_2502_the_walk_passes_the_branch_it_fetched_and_no_snapshot_flag_names_it` |
| `tests/test_gate_fetch_once.py::test_2502_watch_state_fetches_no_branch_the_gate_fetched` | `tests/test_gate_fetch_once.py::test_2502_watch_state_fetches_no_branch_the_gate_fetched` |
| `tests/test_gate_session_worktrees.py::test_s116_10_each_session_starts_in_its_own_worktree_detached_at_the_gates_commit` | `tests/test_gate_session_worktrees.py::test_s116_10_each_session_starts_in_its_own_worktree_detached_at_the_gates_commit` |
| `tests/test_gate_session_worktrees.py::test_s116_10_a_tick_with_live_sessions_under_the_cap_refreshes_the_gates_checkout` | `tests/test_gate_session_worktrees.py::test_s116_10_a_tick_with_live_sessions_under_the_cap_refreshes_the_gates_checkout` |
| `tests/test_gate_session_worktrees.py::test_s116_10_a_launch_whose_session_didnt_start_leaves_no_worktree` | `tests/test_gate_session_worktrees.py::test_s116_10_a_launch_whose_session_didnt_start_leaves_no_worktree` |
| `tests/test_gate_session_worktrees.py::test_s116_10_a_session_worktree_path_names_its_session` | `tests/test_gate_session_worktrees.py::test_s116_10_a_session_worktree_path_names_its_session` |
| `tests/test_gate_session_worktrees.py::test_s116_11_a_sandboxed_session_writes_its_own_worktree_and_not_the_gates_checkout` | `tests/test_gate_session_worktrees.py::test_s116_11_a_sandboxed_session_writes_its_own_worktree_and_not_the_gates_checkout` |
| `tests/test_gate_session_worktrees.py::test_s116_12_the_tick_that_records_a_sessions_end_removes_its_clean_landed_worktree` | `tests/test_gate_session_worktrees.py::test_s116_12_the_tick_that_records_a_sessions_end_removes_its_clean_landed_worktree` |
| `tests/test_gate_session_worktrees.py::test_s116_12_an_untracked_file_keeps_it_and_the_tick_says_why` | `tests/test_gate_session_worktrees.py::test_s116_12_an_untracked_file_keeps_it_and_the_tick_says_why` |
| `tests/test_gate_session_worktrees.py::test_s116_12_each_prune_step_tries_a_kept_one_again` | `tests/test_gate_session_worktrees.py::test_s116_12_each_prune_step_tries_a_kept_one_again` |
| `tests/test_gate_session_worktrees.py::test_s116_12_a_nested_worktree_keeps_it` | `tests/test_gate_session_worktrees.py::test_s116_12_a_nested_worktree_keeps_it` |
| `tests/test_gate_session_worktrees.py::test_s116_12_a_head_on_no_local_branch_and_not_in_origin_keeps_it` | `tests/test_gate_session_worktrees.py::test_s116_12_a_head_on_no_local_branch_and_not_in_origin_keeps_it` |
| `tests/test_gate_session_worktrees.py::test_s116_12_a_head_in_origin_default_and_on_no_local_branch_is_removed` | `tests/test_gate_session_worktrees.py::test_s116_12_a_head_in_origin_default_and_on_no_local_branch_is_removed` |
| `tests/test_gate_session_worktrees.py::test_s116_12_a_running_sessions_worktree_is_never_tried` | `tests/test_gate_session_worktrees.py::test_s116_12_a_running_sessions_worktree_is_never_tried` |
| `tests/test_gate_session_worktrees.py::test_s116_12_factory_lists_a_kept_one_as_kept_gate_session_why` | `tests/test_gate_session_worktrees.py::test_s116_12_factory_lists_a_kept_one_as_kept_gate_session_why` |
| `tests/test_gate_session_worktrees.py::test_s116_12_factory_reads_nothing_without_a_gate_session_worktree` | `tests/test_gate_session_worktrees.py::test_s116_12_factory_reads_nothing_without_a_gate_session_worktree` |
| `tests/test_gate_limit_end_report.py::test_s157_3_a_dry_run_tick_recording_a_limit_end_releases_nothing_writes_no_unpushed_and_posts_nothing` | `tests/test_gate_limit_end_report.py::test_s157_3_a_dry_run_tick_recording_a_limit_end_releases_nothing_writes_no_unpushed_and_posts_nothing` |
| `tests/test_gate_limit_end_report.py::test_s157_4_a_limit_ends_line_carries_its_unpushed_worktrees` | `tests/test_gate_limit_end_report.py::test_s157_4_a_limit_ends_line_carries_its_unpushed_worktrees` |
| `tests/test_gate_limit_end_report.py::test_s157_4_a_limit_end_with_no_unpushed_worktree_keeps_an_empty_list` | `tests/test_gate_limit_end_report.py::test_s157_4_a_limit_end_with_no_unpushed_worktree_keeps_an_empty_list` |
| `tests/test_gate_limit_end_report.py::test_s157_4_unpushed_reads_the_worktrees_made_in_the_window_with_commits_not_on_origin` | `tests/test_gate_limit_end_report.py::test_s157_4_unpushed_reads_the_worktrees_made_in_the_window_with_commits_not_on_origin` |
| `tests/test_gate_limit_end_report.py::test_s157_5_history_prints_a_limit_ends_unpushed_worktrees_on_its_end_line` | `tests/test_gate_limit_end_report.py::test_s157_5_history_prints_a_limit_ends_unpushed_worktrees_on_its_end_line` |
| `tests/test_gate_limit_end_report.py::test_s157_5_a_malformed_unpushed_fails_naming_its_line` | `tests/test_gate_limit_end_report.py::test_s157_5_a_malformed_unpushed_fails_naming_its_line` |
| `tests/test_gate_limit_end_report.py::test_s157_6_each_released_item_gets_its_status_comment_naming_the_limit_and_its_worktrees` | `tests/test_gate_limit_end_report.py::test_s157_6_each_released_item_gets_its_status_comment_naming_the_limit_and_its_worktrees` |
| `tests/test_gate_limit_end_report.py::test_s157_6_worktrees_that_could_not_be_read_are_said_so` | `tests/test_gate_limit_end_report.py::test_s157_6_worktrees_that_could_not_be_read_are_said_so` |
| `tests/test_gate_limit_end_report.py::test_s157_7_another_end_writes_no_unpushed_and_posts_nothing` | `tests/test_gate_limit_end_report.py::test_s157_7_another_end_writes_no_unpushed_and_posts_nothing` |

## Lost fixes

| Fix | Held by |
|---|---|
| #247, a tick refused for a branch a session left its worktree on | `tests/test_gate.py::test_refresh_detaches_a_linked_worktree_left_on_a_branch` |
| #694, the refresh moved to an older origin/HEAD | `tests/test_gate.py::test_refresh_694_moves_to_the_policys_branch_not_an_older_origin_head`, `tests/test_gate.py::test_refresh_694_never_takes_the_branch_from_a_sessions_own_config` |
| #886, the local default branch left behind | `tests/test_gate_catch_up.py::test_886_a_default_branch_checked_out_nowhere_moves_by_ref_fetch`, `tests/test_gate_catch_up.py::test_886_a_clean_main_checkout_on_the_default_branch_pulls` |
| #889, a branch name git reads as an option | `tests/test_gate.py::test_889_refresh_passes_the_branch_to_git_only_inside_a_refspec`, `tests/test_gate_catch_up.py::test_886_a_branch_name_is_never_read_as_a_git_option` |
| #956, an untracked file in the way of the refresh | `tests/test_gate.py::test_956_refresh_moves_untracked_files_in_the_way_aside_in_a_linked_worktree`, `tests/test_gate.py::test_956_refresh_without_files_in_the_way_says_nothing`, `tests/test_gate.py::test_956_refresh_moves_nothing_in_the_main_working_tree` |
| #2491, a reset connection ended the tick | `tests/test_gitrepo_read.py::test_2491_the_tick_goes_on_past_one_reset_connection`, `tests/test_gitrepo_read.py::test_2491_a_fetch_that_keeps_failing_ends_the_tick_naming_the_failure` |
| #2502, the default branch fetched more than once a tick | `tests/test_gate_fetch_once.py::test_2502_a_quiet_tick_whose_head_did_not_move_runs_no_fetch`, `tests/test_gate_fetch_once.py::test_2502_a_refreshed_walk_shares_its_fetch_with_the_catch_up` |
