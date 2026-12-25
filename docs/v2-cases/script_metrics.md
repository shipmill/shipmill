# `script metrics`

Moved in spec 169's slice 12 (S-169-23); `scripts/metrics.py` is gone, its measures in `domain`, its
reads in `forge`. The changed cases of a `## Plan` (S-169-12) are on the `test_s169_12_changed_metrics` row

## Cases

| Old test | Held by |
|---|---|
| `tests/test_metrics.py::test_an_empty_window_reads_no_data_never_zero` | `tests/test_metrics.py::test_an_empty_window_reads_no_data_never_zero` |
| `tests/test_metrics.py::test_a_repo_without_deployments_counts_stable_releases` | `tests/test_metrics.py::test_a_repo_without_deployments_counts_stable_releases` |
| `tests/test_metrics.py::test_deployments_count_per_environment_only_when_they_reached_success` | `tests/test_metrics.py::test_deployments_count_per_environment_only_when_they_reached_success` |
| `tests/test_metrics.py::test_deployed_but_none_in_the_window_is_no_data` | `tests/test_metrics.py::test_deployed_but_none_in_the_window_is_no_data` |
| `tests/test_metrics.py::test_lead_time_runs_from_the_first_commit_to_the_first_release_that_shipped_it` | `tests/test_metrics.py::test_lead_time_runs_from_the_first_commit_to_the_first_release_that_shipped_it` |
| `tests/test_metrics.py::test_the_previous_release_is_the_next_lower_version_not_the_last_published` | `tests/test_metrics.py::test_the_previous_release_is_the_next_lower_version_not_the_last_published` |
| `tests/test_metrics.py::test_change_failure_without_deployments_counts_blockers_and_hotfixes` | `tests/test_metrics.py::test_change_failure_without_deployments_counts_blockers_and_hotfixes` |
| `tests/test_metrics.py::test_change_failure_with_deployments_counts_incidents` | `tests/test_metrics.py::test_change_failure_with_deployments_counts_incidents` |
| `tests/test_metrics.py::test_time_to_restore_takes_the_healthy_comment_or_the_close_whichever_is_first` | `tests/test_metrics.py::test_time_to_restore_takes_the_healthy_comment_or_the_close_whichever_is_first` |
| `tests/test_metrics.py::test_an_earlier_window_counts_what_was_open_at_its_end` | `tests/test_metrics.py::test_an_earlier_window_counts_what_was_open_at_its_end` |
| `tests/test_metrics.py::test_until_reads_a_date_or_a_time_with_its_offset` | `tests/test_metrics.py::test_until_reads_a_date_or_a_time_with_its_offset` |
| `tests/test_metrics.py::test_until_refuses_a_naive_malformed_or_future_time` | `tests/test_metrics.py::test_until_refuses_a_naive_malformed_or_future_time` |
| `tests/test_metrics.py::test_s112_2_since_and_until_measure_the_window_between_them` | `tests/test_metrics.py::test_s112_2_since_and_until_measure_the_window_between_them` |
| `tests/test_metrics.py::test_s112_2_since_with_days_or_not_before_the_end_exits_2` | `tests/test_metrics.py::test_s112_2_since_with_days_or_not_before_the_end_is_refused`, `tests/test_metrics.py::test_s169_23_a_bad_argument_is_refused_before_any_read` |
| `tests/test_metrics.py::test_d69_issue_to_release_runs_from_the_issue_to_the_release_that_shipped_its_close` | `tests/test_metrics.py::test_d69_issue_to_release_runs_from_the_issue_to_the_release_that_shipped_its_close` |
| `tests/test_metrics.py::test_human_touch_counts_a_person_merging_or_approving` | `tests/test_metrics.py::test_human_touch_counts_a_person_merging_or_approving` |
| `tests/test_metrics.py::test_agent_share_reads_the_footer_and_trailers_and_the_human_gate` | `tests/test_metrics.py::test_agent_share_reads_the_footer_and_trailers_and_the_human_gate` |
| `tests/test_metrics.py::test_agent_share_is_zero_without_a_mark_and_no_data_without_merges` | `tests/test_metrics.py::test_agent_share_is_zero_without_a_mark_and_no_data_without_merges` |
| `tests/test_metrics.py::test_the_markdown_form_is_a_table` | `tests/test_metrics.py::test_the_markdown_form_is_a_table` |
| `tests/test_metrics.py::test_the_table_form_aligns_its_value_column` | struck: the table form went, a view has one text form (S-169-5), a line per measure |
| `tests/test_metrics.py::test_fetch_pages_shrinks_rejected_pages_and_finds_a_hotfix` | `tests/test_metrics.py::test_fetch_pages_shrinks_rejected_pages_and_finds_a_hotfix` |
| `tests/test_metrics.py::test_a_page_rejected_at_the_floor_fails` | `tests/test_metrics.py::test_a_page_rejected_at_the_floor_fails` |
| `tests/test_metrics.py::test_a_malformed_repo_fails` | `tests/test_metrics.py::test_s169_23_a_bad_argument_is_refused_before_any_read` |
| `tests/test_metrics.py::test_an_environment_deployed_only_before_the_window_still_counts_as_deployed` | `tests/test_metrics.py::test_an_environment_deployed_only_before_the_window_still_counts_as_deployed` |
| `tests/test_metrics.py::test_a_repo_that_first_deployed_after_the_window_counts_releases_in_it` | `tests/test_metrics.py::test_a_repo_that_first_deployed_after_the_window_counts_releases_in_it` |
| `tests/test_metrics.py::test_s066_1_the_stages_follow_issue_to_release_in_the_json` | `tests/test_metrics.py::test_s066_1_the_stages_follow_issue_to_release_in_the_json` |
| `tests/test_metrics.py::test_s066_2_each_stage_is_measured_against_the_earliest_released_pr` | `tests/test_metrics.py::test_s066_2_each_stage_is_measured_against_the_earliest_released_pr` |
| `tests/test_metrics.py::test_s066_3_the_three_stages_sum_to_issue_to_release` | `tests/test_metrics.py::test_s066_3_the_three_stages_sum_to_issue_to_release` |
| `tests/test_metrics.py::test_s066_4_the_first_agent_comment_by_the_release` | `tests/test_metrics.py::test_s066_4_the_first_agent_comment_by_the_release` |
| `tests/test_metrics.py::test_s066_5_issue_to_pr_opened_by_who_filed_the_issue` | `tests/test_metrics.py::test_s066_5_issue_to_pr_opened_by_who_filed_the_issue` |
| `tests/test_metrics.py::test_s066_6_comments_are_paged_only_until_the_first_agent_comment` | `tests/test_metrics.py::test_s066_6_comments_are_paged_only_until_the_first_agent_comment` |
| `tests/test_metrics.py::test_s066_6_metrics_reads_nothing_but_github_through_gh` | `tests/test_s166_forge_spawns.py::test_s166_28_no_gh_subprocess_outside_gh_call_and_the_named_exceptions` |
| `tests/test_metrics.py::test_s078_1_the_quality_measures_follow_agent_share_over_its_agent_prs` | `tests/test_metrics.py::test_s078_1_the_quality_measures_follow_agent_share_over_its_agent_prs` |
| `tests/test_metrics.py::test_s078_2_a_verdict_is_a_bot_review_record_or_a_trusted_persons_decision` | `tests/test_metrics.py::test_s078_2_a_verdict_is_a_bot_review_record_or_a_trusted_persons_decision` |
| `tests/test_metrics.py::test_s078_3_a_fix_commit_is_one_parent_authored_after_the_pr_opened` | `tests/test_metrics.py::test_s078_3_a_fix_commit_is_one_parent_authored_after_the_pr_opened` |
| `tests/test_metrics.py::test_s078_4_rework_cycles_and_first_pass_merge_rate_over_a_scripted_forge` | `tests/test_metrics.py::test_s078_4_rework_cycles_and_first_pass_merge_rate_over_a_scripted_forge` |
| `tests/test_metrics.py::test_s078_5_review_time_runs_to_the_first_verdict_and_leaves_out_prs_without_one` | `tests/test_metrics.py::test_s078_5_review_time_runs_to_the_first_verdict_and_leaves_out_prs_without_one` |
| `tests/test_metrics.py::test_s078_6_plan_match_reads_the_files_line_of_the_one_plan` | `tests/test_metrics.py::test_s078_6_plan_match_reads_the_files_line_of_the_one_plan` |
| `tests/test_metrics.py::test_s109_1_the_two_measures_follow_agent_share_in_the_json` | `tests/test_metrics.py::test_s109_1_the_two_measures_follow_agent_share_in_the_json` |
| `tests/test_metrics.py::test_s109_2_a_merge_is_decided_exactly_when_spec_049_names_a_decider` | `tests/test_metrics.py::test_s109_2_a_merge_is_decided_exactly_when_spec_049_names_a_decider` |
| `tests/test_metrics.py::test_s109_3_bots_outsiders_the_author_and_marked_records_name_no_decider` | `tests/test_metrics.py::test_s109_3_bots_outsiders_the_author_and_marked_records_name_no_decider` |
| `tests/test_metrics.py::test_s109_4_credited_only_when_every_decider_is_among_the_merge_commits_authors` | `tests/test_metrics.py::test_s109_4_credited_only_when_every_decider_is_among_the_merge_commits_authors` |
| `tests/test_metrics.py::test_s109_5_written_as_the_decider_needs_their_git_author_and_an_agent_co_author` | `tests/test_metrics.py::test_s109_5_written_as_the_decider_needs_their_git_author_and_an_agent_co_author` |
| `tests/test_metrics.py::test_s109_6_people_counts_each_deciders_prs_and_only_the_json_names_them` | `tests/test_metrics.py::test_s109_6_people_counts_each_deciders_prs_and_only_the_json_names_them` |
| `tests/test_metrics.py::test_s109_pulls_lists_each_decided_merge_by_number_with_its_sha_and_both_reads` | `tests/test_metrics.py::test_s109_pulls_lists_each_decided_merge_by_number_with_its_sha_and_both_reads` |
| `tests/test_metrics.py::test_s109_7_the_records_are_read_only_for_prs_merged_in_the_window` | `tests/test_metrics.py::test_s109_7_the_records_are_read_only_for_prs_merged_in_the_window` |
| `tests/test_metrics.py::test_metrics_reads_github_only_through_gh_and_its_run_reads_the_deciders` | `tests/test_metrics.py::test_s169_23_the_command_prints_the_window_and_every_measure`, `tests/test_s166_forge_spawns.py::test_s166_28_no_gh_subprocess_outside_gh_call_and_the_named_exceptions` |
| `tests/test_metrics.py::test_spec_109_reads_deciders_as_credit_and_triage_state_do` | struck: the credit and the measures share one `WRITE`, `NO_STATE` and `CO_AUTHOR_EMAIL`, so no copy is left to compare |
| `tests/test_metrics.py::test_s119_10_merges_by_origin_follows_decided_work_written_as_the_decider` | `tests/test_metrics.py::test_s119_10_merges_by_origin_follows_decided_work_written_as_the_decider` |
| `tests/test_metrics.py::test_s119_11_a_merge_counts_under_the_one_origin_trailer_of_its_message_or_unknown` | `tests/test_metrics.py::test_s119_11_a_merge_counts_under_the_one_origin_trailer_of_its_message_or_unknown` |
| `tests/test_metrics.py::test_s119_12_pulls_lists_each_merge_by_number_and_the_detail_counts_each_origin` | `tests/test_metrics.py::test_s119_12_pulls_lists_each_merge_by_number_and_the_detail_counts_each_origin` |
| `tests/test_metrics.py::test_s119_13_merge_messages_are_read_only_for_prs_merged_in_the_window_through_gh` | `tests/test_metrics.py::test_s119_13_merge_messages_are_read_only_for_prs_merged_in_the_window_through_gh` |
| `tests/test_metrics.py::test_s112_11_a_limit_or_another_failure_is_not_retried_by_metrics` | `tests/test_metrics.py::test_s112_11_a_limit_or_another_failure_is_not_retried_by_metrics` |
| `tests/test_s169_plan_section.py::test_s169_12_changed_metrics` | `tests/test_metrics.py::test_s169_23_a_plans_paths_are_read_as_the_gate_reads_its_fields` |
| `tests/test_ship_watch_scripts_in_package.py::test_s148_9_each_script_is_the_guard_and_the_shim_under_40_lines_on_python_3_10` | `tests/test_ship_watch_scripts_in_package.py::test_s169_23_the_moved_scripts_hold_the_guard_and_the_command_alone` (slice 14 moved retro.py, its last shim) |
| `tests/test_ship_watch_scripts_in_package.py::test_s148_9_no_package_module_loads_or_runs_the_moved_scripts` | `tests/test_ship_watch_scripts_in_package.py::test_s148_9_no_package_module_loads_or_runs_the_moved_scripts` |
| `tests/test_ship_watch_scripts_in_package.py::test_s148_9_a_script_loaded_by_its_path_gets_the_package_modules_names` | struck: slice 14 moved retro.py, the last shim it covered; each script runs its command and holds no name |
| `tests/test_ship_watch_scripts_in_package.py::test_s148_9_the_command_and_the_script_print_the_scripts_usage` | `tests/test_ship_watch_scripts_in_package.py::test_s169_23_the_moved_scripts_hold_the_guard_and_the_command_alone` |
| `tests/test_ship_watch_scripts_in_package.py::test_s148_9_retro_runs_metrics_as_the_package_module_and_its_key_hashes_that_file` | `tests/test_retro_gather.py::test_s112_4_the_key_hashes_the_files_the_measures_are_worked_out_in` |
| `tests/test_ship_watch_scripts_in_package.py::test_s148_9_retro_runs_metrics_where_shipmill_is_only_on_the_guards_path` | struck: slice 13's retro reads the measures in its own process and starts no child |

## Lost fixes

| Fix | Held by |
|---|---|
| #2750, a pull request merged into another branch counted as a merge; open until this move | `tests/test_metrics.py::test_2750_a_pull_request_merged_into_another_branch_is_no_merge` |
| #3299, an author whose association reads NONE or CONTRIBUTOR trusted by write access (D-223) | `tests/test_metrics.py::test_s169_23_a_verdicts_author_is_trusted_by_write_access` |
| #2828, every `gh` call on the one path, at the report's priority (spec 155) | `tests/test_metrics.py::test_s112_11_a_limit_or_another_failure_is_not_retried_by_metrics`, `tests/test_s166_forge_spawns.py::test_s166_28_no_gh_subprocess_outside_gh_call_and_the_named_exceptions` |
| #3004, a review record read as spec 160's opening `review` pair | `tests/test_metrics.py::test_s078_2_a_verdict_is_a_bot_review_record_or_a_trusted_persons_decision` |
| #2977, #2980 and #2982, a question and a relay read in spec 160's grammar | `tests/test_metrics.py::test_s109_2_a_merge_is_decided_exactly_when_spec_049_names_a_decider`, `tests/test_metrics.py::test_s109_3_bots_outsiders_the_author_and_marked_records_name_no_decider` |
| #2890, a label's name compared by `LabelName` alone (spec 151) | `tests/test_metrics.py::test_s109_7_the_records_are_read_only_for_prs_merged_in_the_window` |
| #2849 and #2781, the script a guard and a shim, its logic in the package | `tests/test_ship_watch_scripts_in_package.py::test_s169_23_the_moved_scripts_hold_the_guard_and_the_command_alone` |
| #2256, the reads a few at once, their order and first failure kept | `tests/test_status_json_time.py::test_2256_each_raises_the_first_failure_in_the_items_order`, `tests/test_status_json_time.py::test_2256_metrics_reads_the_releases_at_once_and_measures_the_same` |
| #2117, a read that met a transient error run once more | `tests/test_gh_call.py::test_2117_each_script_family_runs_a_502_read_once_more` |
| #2010, GitHub's secondary limit waited out | `tests/test_gh_call_limit.py::test_s011_23_the_reads_metrics_and_retro_make_never_wait_in_gh_call` |
| #2448, merges by origin (spec 119), however many blank lines stand above the trailers | `tests/test_metrics.py::test_s119_11_a_merge_counts_under_the_one_origin_trailer_of_its_message_or_unknown` |
| #1875, the JSON names each decided merge | `tests/test_metrics.py::test_s109_pulls_lists_each_decided_merge_by_number_with_its_sha_and_both_reads` |
| #1955, `--since` and a time with its offset (spec 112) | `tests/test_metrics.py::test_s112_2_since_and_until_measure_the_window_between_them` |
| #1843, decided work credited (spec 109) | `tests/test_metrics.py::test_s109_4_credited_only_when_every_decider_is_among_the_merge_commits_authors` |
| #1353, the agent quality measures (spec 078) | `tests/test_metrics.py::test_s078_4_rework_cycles_and_first_pass_merge_rate_over_a_scripted_forge` |
| #1109, the stages of issue to release (spec 066) | `tests/test_metrics.py::test_s066_2_each_stage_is_measured_against_the_earliest_released_pr` |
| #921, no notice read, and a PR a release shipped closes the issue (D-69) | `tests/test_metrics.py::test_d69_issue_to_release_runs_from_the_issue_to_the_release_that_shipped_its_close` |
| #392, the notice's stages | struck: metrics reads no notice since #921 (D-69) |
| #411, the roadmap's plan (D-32) | struck: metrics reads no roadmap |
| 1be305df2, a repo that first deployed after the window counts its releases | `tests/test_metrics.py::test_a_repo_that_first_deployed_after_the_window_counts_releases_in_it` |
| fc9eeb084, an issue's first notice paged for | struck: metrics reads no notice since #921 (D-69) |
| fc9eeb084, the backport lead time misreads, said where the measure is defined | `skills/github-ship-watch/SKILL.md` its lead time line |
| 39dfa5395, an environment last deployed before the window still counts as deployed | `tests/test_metrics.py::test_an_environment_deployed_only_before_the_window_still_counts_as_deployed` |
| fd856b427, the previous release is the next lower version, not the last published | `tests/test_metrics.py::test_the_previous_release_is_the_next_lower_version_not_the_last_published` |
| fd856b427, a page GitHub's resource limits reject is asked for at half its size | `tests/test_metrics.py::test_fetch_pages_shrinks_rejected_pages_and_finds_a_hotfix` |
