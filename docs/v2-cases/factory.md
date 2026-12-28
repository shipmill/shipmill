# `factory`

Moved in spec 169's slice 22 (S-169-33) to `commands/factory.py`, its view `views/factory.py`; `factory.py`
is gone. The checks `status` sums up too went where both commands may take them: their facts to
`policy/gate_job.py`, the reads of the gate's job to `store/gate_job.py`, the checks to
`ops/host_checks.py`, the landing branch to `forge/landing_branch.py` and the checkout with its repo to
`host/repo_checkout.py`. The gate's launches went from `gate.py` to `store/launches.py`, which `gate.py`
imports back; its rule for a session's worktree is `domain/gate/host.py`'s, over git's reads in
`host/session_tree.py` (spec 173). The watch's host sections are read in factory's process.
The table lists each test of `origin/main` that imported `shipmill.factory`, ran the command, or read a
check through `tests/test_factory.py`

## Output

| Case | Before | Now | Test |
|---|---|---|---|
| `factory --json`, or a stdout that is no terminal | with `--json` an indented object, `checks` and `refused`, else the lines | one object on one line: `ok`, `command`, `repo`, `passed`, `checks`, `lines`, `refused`; `checks` and each entry's keys are as they were | `tests/test_s169_factory.py::test_s169_33_the_object_holds_every_check_and_the_refused_keys` |
| `--text`, or a terminal | the lines | the same lines | `tests/test_s169_factory.py::test_s169_33_text_is_the_checks_lines` |
| The exit code | 1 when a check finds a problem or fails to run | the same, from `passed`; `ok` says the command answered | `tests/test_s169_factory.py::test_s169_33_factory_exits_1_exactly_when_a_check_fails` |
| The settings | the working tree's `.github/shipmill.toml`, read leniently | the working tree's, read once through `policy.load` | `tests/test_s169_factory.py::test_s169_33_a_config_it_cant_read_is_the_error_of_the_checks_that_need_it` |
| A key `policy.load` doesn't know, a removed one included | dropped or read as before, the checks went on, and a removed key was listed in `refused` | the gate, github app and checkout checks read `ERROR` naming the key, the others run, exit 1; `refused` lists what the settings refused, such as a malformed `[agents] sandbox` | `tests/test_refused_rows.py::test_s052_11_factory_names_a_removed_key_in_the_error_of_the_checks_that_need_the_config` |
| A host section that crashes | that check's `ERROR`, from a child's exit | `ok` false, `INTERNAL`, exit 1, its traceback on stderr, as `status` answers one | `tests/test_s169_factory.py::test_s169_33_an_unexpected_error_is_a_failure_not_a_report` |
| A bad argument, a folder outside git, another repo than origin's | a line on stderr, exit 2 | a refusal object, exit 2 | `tests/test_s169_factory.py::test_s169_33_a_folder_outside_git_or_another_repo_is_a_refusal_naming_factory` |

## Cases

| Old test | Held by |
|---|---|
| `tests/test_factory.py::test_s044_1_status_prints_a_factory_line_after_landing_and_no_gate_app_or_shipmill_line` | `tests/test_factory.py::test_s044_1_status_prints_a_factory_line_after_landing_and_no_gate_app_or_shipmill_line` |
| `tests/test_factory.py::test_s044_2_the_factory_line_reads_ok_or_the_problems_with_the_first` | `tests/test_factory.py::test_s044_2_the_factory_line_reads_ok_or_the_problems_with_the_first` |
| `tests/test_factory.py::test_s044_3_the_verdict_is_spec_009s_read_through_the_factory_checks` | `tests/test_factory.py::test_s044_3_the_verdict_is_spec_009s_read_through_the_factory_checks` |
| `tests/test_factory.py::test_s044_4_a_check_that_fails_to_run_is_stuck_and_the_report_goes_on` | `tests/test_factory.py::test_s044_4_a_check_that_fails_to_run_is_stuck_and_the_report_goes_on` |
| `tests/test_factory.py::test_s044_4_a_failed_host_section_read_is_its_checks_error_and_the_report_goes_on` | `tests/test_factory.py::test_s044_4_a_failed_host_section_read_is_its_checks_error_and_the_report_goes_on` |
| `tests/test_factory.py::test_s044_4_the_host_sections_rows_and_exit_code_join_the_pictures` | `tests/test_factory.py::test_s044_4_the_host_sections_rows_and_exit_code_join_the_pictures` |
| `tests/test_factory.py::test_s044_4_a_failed_gate_cli_read_is_the_shipmill_checks_error` | `tests/test_factory.py::test_s044_4_a_failed_gate_cli_read_is_the_shipmill_checks_error` |
| `tests/test_factory.py::test_s044_5_status_reads_no_worktree_row` | `tests/test_factory.py::test_s044_5_status_reads_no_worktree_row` |
| `tests/test_factory.py::test_s044_6_factory_prints_its_checks_in_order_with_spec_009s_values` | `tests/test_factory.py::test_s044_6_factory_prints_its_checks_in_order_with_spec_009s_values` |
| `tests/test_factory.py::test_s044_12_the_worktrees_line_counts_kept_shipmill_ones_with_one_fix` | `tests/test_factory.py::test_s044_12_the_worktrees_line_counts_kept_shipmill_ones_with_one_fix` |
| `tests/test_factory.py::test_s044_8_a_check_that_fails_to_run_prints_its_error_and_the_rest_still_run` | `tests/test_factory.py::test_s044_8_a_check_that_fails_to_run_prints_its_error_and_the_rest_still_run` |
| `tests/test_factory.py::test_s044_8_watch_states_host_rows_that_fail_are_the_checks_error` | `tests/test_s169_factory.py::test_s169_33_factory_exits_1_exactly_when_a_check_fails` |
| `tests/test_factory.py::test_s169_30_a_host_section_that_crashed_is_the_checks_error` | `tests/test_s169_factory.py::test_s169_33_an_unexpected_error_is_a_failure_not_a_report` |
| `tests/test_factory.py::test_s039_4_factory_shows_the_host_wide_shadowing_row` | `tests/test_factory.py::test_s039_4_factory_shows_the_host_wide_shadowing_row` |
| `tests/test_factory.py::test_a_gate_job_whose_checkout_is_gone_fails_the_sessions_check` | `tests/test_factory.py::test_a_gate_job_whose_checkout_is_gone_fails_the_sessions_check` |
| `tests/test_factory.py::test_s044_9_factory_exits_1_on_a_problem_or_a_failed_check` | `tests/test_factory.py::test_s044_9_factory_exits_1_on_a_problem_or_a_failed_check` |
| `tests/test_factory.py::test_s044_10_json_prints_each_check_with_ok_value_and_fixes_in_order` | `tests/test_factory.py::test_s044_10_json_prints_each_check_with_ok_value_and_fixes_in_order` |
| `tests/test_factory.py::test_s044_11_off_a_mac_the_launchd_checks_cant_check_here_and_are_no_problem` | `tests/test_factory.py::test_s044_11_off_a_mac_the_launchd_checks_cant_check_here_and_are_no_problem` |
| `tests/test_factory.py::test_agent_config_without_app_reads_as_a_problem_in_both_commands` | `tests/test_factory.py::test_agent_config_without_app_reads_as_a_problem_in_both_commands` |
| `tests/test_factory_only_gate.py::test_the_gate_checks_state_comes_from_the_jobs_facts` | `tests/test_factory_only_gate.py::test_the_gate_checks_state_comes_from_the_jobs_facts` |
| `tests/test_factory_only_gate.py::test_an_unloaded_job_keeps_its_ok_value_and_fix_and_reads_off` | `tests/test_factory_only_gate.py::test_an_unloaded_job_reads_off_and_ok_with_no_fix` (changed: an unloaded job reads `ok` true with no fix, the maintainer's choice, #2592) |
| `tests/test_factory_only_gate.py::test_only_gate_runs_the_gate_check_alone` | `tests/test_factory_only_gate.py::test_only_gate_runs_the_gate_check_alone` |
| `tests/test_factory_only_gate.py::test_only_runs_the_named_check_as_the_full_run_does` | `tests/test_factory_only_gate.py::test_only_runs_the_named_check_as_the_full_run_does` |
| `tests/test_factory_only_gate.py::test_only_gate_json_reads_the_launchd_job_and_nothing_of_github` | `tests/test_factory_only_gate.py::test_only_gate_json_reads_the_launchd_job_and_nothing_of_github` |
| `tests/test_factory_only_gate.py::test_only_takes_a_factory_check_name_and_refuses_any_other` | `tests/test_factory_only_gate.py::test_only_takes_a_factory_check_name_and_refuses_any_other` |
| `tests/test_gate_session_worktrees.py::test_s116_12_factory_lists_a_kept_one_as_kept_gate_session_why` | `tests/test_gate_session_worktrees.py::test_s116_12_factory_lists_a_kept_one_as_kept_gate_session_why` |
| `tests/test_gate_session_worktrees.py::test_s116_12_factory_reads_nothing_without_a_gate_session_worktree` | `tests/test_gate_session_worktrees.py::test_s116_12_factory_reads_nothing_without_a_gate_session_worktree` |
| `tests/test_gate_tick_report.py::test_s048_11_a_failing_tick_is_the_gate_line_with_its_fix_and_no_exit_2` | `tests/test_gate_tick_report.py::test_s048_11_a_failing_tick_is_the_gate_line_with_its_fix_and_no_exit_2` |
| `tests/test_gate_tick_report.py::test_s048_11_an_errored_tick_replaces_the_failed_line_and_its_exit` | `tests/test_gate_tick_report.py::test_s048_11_an_errored_tick_replaces_the_failed_line_and_its_exit` |
| `tests/test_gate_tick_report.py::test_s048_11_another_exit_code_is_still_its_own_problem` | `tests/test_gate_tick_report.py::test_s048_11_another_exit_code_is_still_its_own_problem` |
| `tests/test_gate_tick_report.py::test_s048_12_a_record_older_than_the_logs_last_line_is_ignored` | `tests/test_gate_tick_report.py::test_s048_12_a_record_older_than_the_logs_last_line_is_ignored` |
| `tests/test_gate_tick_report.py::test_s048_12_a_multi_line_reason_is_current_by_the_first_line_the_log_holds` | `tests/test_gate_tick_report.py::test_s048_12_a_multi_line_reason_is_current_by_the_first_line_the_log_holds` |
| `tests/test_gate_tick_report.py::test_s048_12_a_crash_after_the_record_reads_the_traceback_as_spec_009_does` | `tests/test_gate_tick_report.py::test_s048_12_a_crash_after_the_record_reads_the_traceback_as_spec_009_does` |
| `tests/test_gate_tick_report.py::test_s048_13_a_stalled_tick_is_stuck_with_its_fix` | `tests/test_gate_tick_report.py::test_s048_13_a_stalled_tick_is_stuck_with_its_fix` |
| `tests/test_gate_tick_report.py::test_a_running_tick_names_its_session_on_the_gate_line_and_is_no_problem` | `tests/test_gate_tick_report.py::test_a_running_tick_names_its_session_on_the_gate_line_and_is_no_problem` |
| `tests/test_gate_tick_report.py::test_a_record_of_a_tick_that_doesnt_fail_adds_no_problem` | `tests/test_gate_tick_report.py::test_a_record_of_a_tick_that_doesnt_fail_adds_no_problem` |
| `tests/test_gate_tick_report.py::test_s048_26_a_quiet_tick_reads_its_in_flight_summary_and_is_no_problem` | `tests/test_gate_tick_report.py::test_s048_26_a_quiet_tick_reads_its_in_flight_summary_and_is_no_problem` |
| `tests/test_gate_tick_report.py::test_a_malformed_tick_json_is_the_gate_checks_error_and_the_rest_still_run` | `tests/test_gate_tick_report.py::test_a_malformed_tick_json_is_the_gate_checks_error_and_the_rest_still_run` |
| `tests/test_gate_tick_report.py::test_the_record_is_read_beside_the_job` | `tests/test_gate_tick_report.py::test_the_record_is_read_beside_the_job` |
| `tests/test_gate_live_record.py::test_s116_17_factorys_sessions_check_lists_each_live_session_with_item_minutes_and_worktree` | `tests/test_gate_live_record.py::test_s116_17_factorys_sessions_check_lists_each_live_session_with_item_minutes_and_worktree` |
| `tests/test_gate_prune.py::test_s045_3_a_tick_that_fails_before_its_decision_prunes_nothing` | `tests/test_s173_run_recording.py::test_an_error_is_recorded_by_its_first_line_with_the_dry_run_as_its_fix_and_goes_on` |
| `tests/test_gate_prune.py::test_s045_10_factory_prints_a_prune_line_after_worktrees` | `tests/test_gate_prune.py::test_s045_10_factory_prints_a_prune_line_after_worktrees` |
| `tests/test_gate_prune.py::test_s045_11_a_failing_prune_counts_on_the_factory_line_and_keeps_the_verdict` | `tests/test_gate_prune.py::test_s045_11_a_failing_prune_counts_on_the_factory_line_and_keeps_the_verdict` |
| `tests/test_gate_upgrades.py::test_s047_9_a_failed_proposal_changes_no_walk_or_launch_and_is_recorded` | `tests/test_s173_tick_due_writes.py::test_a_refused_proposal_is_its_own_error_which_the_gates_check_shows_with_the_fix` |
| `tests/test_gate_upgrades.py::test_s047_9_a_gate_check_reads_an_older_sweep_json_and_refuses_a_malformed_one` | `tests/test_gate_upgrades.py::test_s047_9_a_gate_check_reads_an_older_sweep_json_and_refuses_a_malformed_one` |
| `tests/test_refused_rows.py::test_s052_11_factory_and_gate_json_list_the_checkouts_refused_keys` | `tests/test_refused_rows.py::test_s052_11_gate_json_lists_no_removed_key_which_stops_the_tick_itself`, `tests/test_refused_rows.py::test_s052_11_factory_names_a_removed_key_in_the_error_of_the_checks_that_need_the_config`, `tests/test_s169_factory.py::test_s052_11_json_lists_the_keys_the_settings_refused` |
| `tests/test_user_scope_plugin.py::test_s039_4_only_shipmill_factory_reads_the_host_wide_row` | `tests/test_user_scope_plugin.py::test_s039_4_only_shipmill_factory_reads_the_host_wide_row`, `tests/test_s169_factory.py::test_s169_33_the_object_holds_every_check_and_the_refused_keys` |
| `tests/test_worktrees.py::test_s044_12_the_factory_counts_kept_shipmill_worktrees_over_seven_days` | `tests/test_worktrees.py::test_s044_12_the_factory_counts_kept_shipmill_worktrees_over_seven_days` |
| `tests/test_status_picture.py::test_s009_16_the_gate_reasons_are_lines_too` | `tests/test_status_picture.py::test_s009_16_the_gate_reasons_are_lines_too` |
| `tests/test_status_picture.py::test_s009_23_empty_lines_are_dropped_and_the_fixed_ones_always_shown` | `tests/test_status_picture.py::test_s009_23_empty_lines_are_dropped_and_the_fixed_ones_always_shown` |
| `tests/test_gate_waits_on_maintainer.py::test_2602_a_walk_whose_pull_requests_wait_on_a_decision_reads_as_a_quiet_tick` | `tests/test_s173_tick_deciding.py::test_a_walk_whose_every_hand_waits_on_the_maintainer_says_so`, `tests/test_factory_only_gate.py::test_2602_a_walk_whose_every_hand_waits_on_the_maintainer_reads_as_a_quiet_tick` |
| `tests/test_gate_waits_on_maintainer.py::test_2602_an_idle_session_on_an_item_that_holds_on_nobody_still_reads_not_ok` | `tests/test_s173_tick_deciding.py::test_a_walk_whose_every_hand_waits_on_the_maintainer_says_so`, `tests/test_factory_only_gate.py::test_2602_a_walk_whose_every_hand_waits_on_the_maintainer_reads_as_a_quiet_tick` |
| `tests/test_v2_routing.py::test_s169_2_knows_reads_the_old_parser` | `tests/test_v2_routing.py::test_s175_29_left_is_what_the_old_cli_runs`, `tests/test_v2_routing.py::test_s175_29_the_entry_answers_what_names_no_command` |
| `tests/test_scripts_all_in_package.py::test_s148_9_no_package_module_builds_a_scripts_path_but_the_reads_s148_10_moves` | `tests/test_scripts_all_in_package.py::test_s148_9_no_package_module_builds_a_scripts_path_but_the_reads_s148_10_moves` |
| `tests/test_watch_precheck_in_package.py::test_s148_7_no_package_module_loads_either_script_from_a_file` | `tests/test_watch_precheck_in_package.py::test_s148_7_no_package_module_loads_either_script_from_a_file` |

## Lost fixes

| Fix | Held by |
|---|---|
| 9546d84cb (#2592), `--only <check>` and the gate check's `state` | `tests/test_factory_only_gate.py::test_only_gate_json_reads_the_launchd_job_and_nothing_of_github` |
| 2b7836e40 (#2339), each live gate session named | `tests/test_gate_live_record.py::test_s116_17_factorys_sessions_check_lists_each_live_session_with_item_minutes_and_worktree` |
| ae4b8d8ad (#2335), a gate session's kept worktree and why | `tests/test_gate_session_worktrees.py::test_s116_12_factory_lists_a_kept_one_as_kept_gate_session_why` |
| 4acbaa9e4 (#1674), kept worktrees counted with one fix | `tests/test_factory.py::test_s044_12_the_worktrees_line_counts_kept_shipmill_ones_with_one_fix` |
| ca8b88a6d (spec 052), the config's refused keys in the object | `tests/test_s169_factory.py::test_s052_11_json_lists_the_keys_the_settings_refused` |
| 8f7bd527b (#1034), the App's bot id read from the gate's state folder, never written | `tests/test_s169_factory.py::test_1034_the_app_check_reads_the_gates_state_folder` |
| dabc96219 (#817), tick.json on the gate line | `tests/test_gate_tick_report.py::test_the_record_is_read_beside_the_job` |
| 6617e85ec (spec 047), the sweep's config-upgrade proposal on the gate line | `tests/test_gate_upgrades.py::test_s047_9_a_gate_check_reads_an_older_sweep_json_and_refuses_a_malformed_one` |
| c612c7c22 (#764), the host-wide PLUGIN_SHADOWING row | `tests/test_factory.py::test_s039_4_factory_shows_the_host_wide_shadowing_row` |
| aa8cf481d (#745), each host section read on its own | `tests/test_s169_factory.py::test_s169_33_factory_exits_1_exactly_when_a_check_fails` |
| e251ed474 (#742), the gate's last prune, a line after the worktrees | `tests/test_gate_prune.py::test_s045_10_factory_prints_a_prune_line_after_worktrees` |
| #694, the branch releases land on is the config's | `tests/test_status_fix.py::test_s009_17_694_the_repo_line_reads_the_policys_branch_not_an_older_github_default` |
| #1155, a gate job whose checkout is gone | `tests/test_factory.py::test_a_gate_job_whose_checkout_is_gone_fails_the_sessions_check` |
| #3348, a command's failure in Python's own words | `tests/test_factory.py::test_s044_8_a_check_that_fails_to_run_prints_its_error_and_the_rest_still_run` |
