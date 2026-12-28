# `gate`

The host's tick, once `src/shipmill/gate.py`, and its walk, once `src/shipmill/walk.py`, which spec 173 moves

The golden files hold no count of the reads a tick makes of GitHub, so they prove nothing of it: slices 11 and 12 hold the change check's and the pre-check's, and `tests/golden/gate-reads.json` holds each whole tick's, recorded with the gate of v0.417.0: v2's tick may read less, never more

The golden files keep a hold's holder as the text it was before slice 10 typed it (S-173-14). The comparison in `tests/tick_cases.py` writes a blocker, spec or revert hold that is nobody's by itself with the item of its `on`, and compares any other holder as it is: `tests/test_s173_start.py::test_s173_14_a_wrong_holder_or_item_still_differs_from_the_golden_file`. Slice 22 deletes it with the golden files

Until the switch each case with a call of the whole gate ran twice, once by the old gate and once by v2: its decision, launch, record and journal (S-173-21, S-173-23, S-173-24). Since it, v2 alone runs, held to the same files (S-173-25)

## Cases

None: `tests/tick_cases.py` runs the whole-tick cases of the old tests against `tests/golden/gate/`, and spec 173's last slice names here the test that holds each

## Lost fixes

Each commit on the two files that says `Fixes #N` (S-173-3), newest first

| Fix | Held by |
|---|---|
| `9c15ee7f3`, #3535: `shipmill gh` runs from the v2 core | struck: it changed one comment of the gate and nothing a tick does |
| `567049267`, #3534: `shipmill gh pr merge` runs from the v2 core | struck: it changed one import line of the gate and nothing a tick does |
| `6fc221af9`, #3217, #3523: a claim is one compare-and-swap for sessions and the gate | `tests/test_gate_claims.py::test_s102_8_a_land_due_launch_claims_its_pull_request_and_a_lost_race_starts_nothing`, `tests/test_gate_limit_end_claims.py::test_s157_2_the_ending_tick_releases_every_claim_of_the_sessions_holder_and_leaves_another_holders` |
| `82021c92a`, #3522: the limit report's comment goes through the write frame | `tests/test_gate_limit_end_report.py::test_s157_6_each_released_item_gets_its_status_comment_naming_the_limit_and_its_worktrees` |
| `71a4507f7`, #3496: a cursor that doesn't move on fails the change check's read | `tests/test_3496_whole_reads.py::test_3496_a_change_check_with_no_cursor_fails` |
| `32e5871fd`, #3376: `factory` runs from `commands/` | struck: it moved the launch records' types and readers out of the gate as they were; `gate.json`'s cases are the golden files' |
| `81c9bb434`, #3237, #3374: `status` runs from `commands/` | struck: it moved names `status` shared with the gate out of it as they were |
| `80ec109a8`, #3453: `domain` split into its base and five areas | struck: it changed import lines alone |
| `3e6a9f790`, #3371: the gate walks the watch's row as the watch made it | `tests/test_s169_watch_row.py::test_s169_28_the_gate_walks_the_rows_the_watch_made` |
| `53a577262`, #3358: the gate's records moved to the core | `tests/test_s169_gate_records.py::test_s169_21_a_gate_writes_the_files_the_previous_release_wrote` |
| `381b81c63`, #3383: a `LAND_DUE` pull request a live session or a claim holds was handed again | `tests/test_gate_max_sessions.py::test_s116_7_the_queues_head_a_live_session_holds_is_never_handed_as_land_due`, `tests/test_gate_claims.py::test_s102_4_the_land_windows_head_another_holder_claims_is_taken_until_the_claim_lapses` |
| `29cad2781`, #2817, #2818, #3276: the gate's own `gh` calls run on the budget | `tests/test_s166_forge_spawns.py::test_s166_28_the_gates_login_read_and_the_component_read_go_through_forge_call` |
| `cf68d7fb1`, #3304: a build left for an ordering rule was not handed when its dependency closed | `tests/test_s168_ordering_hold.py::test_s168_4_a_tick_launches_b_once_a_closes_within_retry_hours_and_not_before` |
| `7ced82098`, #3220: `--walk` printed no listing while a session ran | `tests/test_gate_running_reads.py::test_a_dry_run_with_walk_lists_the_open_set_while_the_session_runs` |
| `d7034317c`, #3195: a real tick keeps its list read as the item cache's listing | `tests/test_s158_tick_keeps_listing.py::test_s158_38_after_a_tick_items_show_answers_from_its_listing_with_no_list_read` |
| `de4e90cce`, #3178: `items show` reads the gate's files without importing the gate | `tests/test_3178_items_show_closure.py::test_items_show_imports_no_gate_walk_claims_app_or_github` |
| `ed2465a29`, #3114: a time the item rules refuse ended the process | `tests/test_item_rules_boundary.py::test_3114_the_gates_tier_read_fails_on_it_with_exit_2_as_before` |
| `d78677546`, #3110: `waits-on` is read from the newest comments first, and older pages only when they hold none | `tests/test_3110_review_notes.py::test_3110_f3_waits_on_stops_at_the_newest_window_when_it_holds_the_pair`, `tests/test_3110_review_notes.py::test_3110_f3_waits_on_pages_back_when_the_newest_window_has_no_pair` |
| `508df925e`, #3086: dead code left by `status --item` and `queue` | struck: it deleted `dead_cause`, which nothing called any more |
| `76ed75e49`, #2960: a pull request's older comments were left unread, its readings comment among them | `tests/test_s160_slim_model.py::test_2960_the_reads_of_an_items_thread_ask_whether_it_holds_more` |
| `cafcd1343`, #2880: a usage limit's end left the ended session's claims standing | `tests/test_gate_limit_end_claims.py::test_s157_2_the_ending_tick_releases_every_claim_of_the_sessions_holder_and_leaves_another_holders` |
| `032d9f48c`, #2934: a login GitHub serves was refused by the gate's own pattern | `tests/test_2934_review_leftovers.py::test_the_gates_host_may_be_any_login_github_serves`, `tests/test_2934_review_leftovers.py::test_the_walk_reads_an_assignee_of_any_login_github_serves` |
| `0126517b2`, #2912: the item cache's types; the listing's verdict run writes no row | `tests/test_s141_listing.py::test_s141_5_the_verdicts_are_one_read_without_park_or_wait` |
| `dd2b23054`, #2839: the tick's record names every item, its holder and what comes next | `tests/test_s149_walk_items.py::test_s149_10_a_tick_that_didnt_walk_writes_the_issues_of_the_snapshot_alone`, `tests/test_s149_walk_items.py::test_s149_9_the_listing_carries_next_and_prints_it_after_the_decision` |
| `4160da26a`, #2851: a dry run's tier reads wrote in the state folder | `tests/test_s141_queue.py::test_s141_8_a_dry_runs_tier_reads_write_nothing_in_the_state_directory` |
| `8a7cdb10d`, #2770, #2771, #2772: the tiers and the sweep are read in process | `tests/test_s148_gate_reads_in_process.py::test_s148_10_a_tier_read_starts_no_process_for_the_watch_and_gives_typed_findings`, `tests/test_s148_gate_reads_in_process.py::test_s148_11_a_tier_read_that_raises_fails_the_tick_naming_the_tier_and_is_recorded` |
| `c85b3b059`, #2834: one type for an item's reference | `tests/test_item_ref_kind.py::test_s153_8_a_handed_hand_round_trips_its_waits_text` |
| `d4a2e6981`, #2850: a dry run with `--walk` lists every open item | `tests/test_s141_listing.py::test_s141_1_the_listing_prints_schema_first_and_one_record_per_open_item`, `tests/test_s141_listing.py::test_s141_6_the_text_by_holder_and_by_tier` |
| `7d726697e`, #2830: a label's case hid a pull request that waits on a person | `tests/test_label_name.py::test_s151_5_a_pull_request_labelled_needs_decision_in_any_case_waits_on_an_answer` |
| `2a09dd7b7`, #2765: the prompt names each script as a pinned command | `tests/test_gate_prompt_paths.py::test_2219_the_prompt_names_watch_state_as_a_pinned_command` |
| `c2b5a37f5`, #2731: the prompt names `decision ask` and `decision answer` | `tests/test_gate_headless.py::test_d21_the_interactive_prompt_ends_with_the_gate_paragraph_naming_the_login` |
| `e1c4bb5bd`, #2730: the prompt of an idle item names its wait's command | `tests/test_idle_wake.py::test_s092_9_the_line_holds_only_digits_the_gate_parsed` |
| `aeca174d1`, #2648, #2773: one model of a holder | struck: it changed the names of the holder's types in the walk and nothing a tick does |
| `a84be48d1`, #2656: a build row was handed though the start predicate held it | `tests/test_start.py::test_s130_12_a_held_build_row_is_neither_handed_nor_recorded`, `tests/test_start.py::test_s130_7_a_blocked_candidate_is_never_handed_as_a_stack` |
| `6e0760c00`, #2493: a network end and Claude's 403 read as an error | `tests/test_session_network_end.py::test_a_network_end_pauses_the_host_and_counts_toward_no_dead_streak`, `tests/test_session_network_end.py::test_an_api_403_reads_auth_and_pauses_the_host_with_no_credential_pause` |
| `d3edfbec4`, #2202, #2205, #2206: a headless session carries its own id | `tests/test_pr_origin_lines.py::test_s119_3_a_headless_session_carries_its_id_beside_the_gate_signal` |
| `4c045ff5e`, #2635: a move the pre-check saw waited for its window | `tests/test_gate_precheck_move.py::test_s138_12_a_move_runs_the_change_check_on_that_tick_whatever_checked_says` |
| `5b1d61af1`, #2572: a session could read a token file kept outside the config folder | `tests/test_gate_api_key_sandbox.py::test_s087_3_a_token_named_outside_the_folder_is_denied` |
| `e6f3c05e9`, #2651: a tier 6 tick's journal line counts each state | `tests/test_gate_states.py::test_s129_1_a_full_tier_6_read_writes_each_states_count` |
| `11b3a4ce5`, #2665: the decision line named tiers the walk skipped | `tests/test_walk_span.py::test_2665_span_names_each_run_of_tiers_read_and_each_gap` |
| `1d5c4f4c2`, #2633: a quiet line names the hands its pull requests wait on | `tests/test_gate_quiet_handed.py::test_s138_10_a_quiet_tick_names_the_hands_and_makes_no_read_for_them` |
| `9c3a97134`, #2632: a session's journal line says what it did | `tests/test_history_session_did.py::test_s138_2_summary_is_the_first_line_cleaned_and_cut` |
| `db7e238f7`, #2457: a parked issue slept on when its hold closed | `tests/test_gate_parked_holds.py::test_s092_19_an_issue_closed_after_the_cursor_that_a_kept_reading_links_walks_tier_6` |
| `eeb8a1471`, #2495: the lapsed claims of closed items piled up | `tests/test_gate_claims.py::test_s102_18_a_sweep_deletes_the_lapsed_claims_of_closed_items_and_keeps_the_rest` |
| `3d25d1e18`, #2486: the record names the issues the walk can't take | `tests/test_gate_not_taken.py::test_a_quiet_tick_names_the_issues_waiting_on_the_maintainer` |
| `252ebb2b2`, #2503: config upgrades and the permission notice ran on every sweep | `tests/test_proposed_on_change.py::test_s047_21_s060_16_the_first_tick_after_a_version_change_runs_both_once` |
| `7d78cb039`, #2419: the state labels' reconcile is gone | `tests/test_remove_state_labels.py::test_s131_4_a_sweep_tick_writes_no_labels_json` |
| `568d911d6`, #2482: a running tick renews its claims with the cached read token | `tests/test_gate_running_reads.py::test_s103_32_a_running_tick_with_a_claim_due_renews_it_with_the_cached_read_token` |
| `979609ef9`, #2590: a pull request that conflicts read idle | `tests/test_conflict_never_idle.py::test_2590_the_gate_hands_a_conflicting_pull_request_again_and_never_marks_it_idle` |
| `bbe8945b6`, #2492: a preflight refused for a cause of the host ran on every tick | `tests/test_gate_host_preflight.py::test_a_claude_auth_pause_on_one_credential_leaves_a_gate_on_another_running`, `tests/test_gate_host_preflight.py::test_s102_9_a_running_session_at_max_sessions_1_renews_its_claims_under_a_hosts_pause` |
| `bdf436c83`, #2488: the goal report, Direction proposals and goal plans left the gate | `tests/test_goal_report_sweep.py::test_2488_a_sweep_reads_no_goal_trigger`, `tests/test_watch_goal_report.py::test_s110_8_direction_due_is_in_no_tier_and_not_swept_while_plans_stays` |
| `36371b2c9`, #2497: the gate runs on the plugin's version, and no launch reads PyPI | `tests/test_gate_plugin.py::test_2497_no_launch_reads_pypi`, `tests/test_gate_switch.py::test_2497_the_tick_records_the_switch_in_tick_json_and_its_journal` |
| `790fee19f`, #2417: tiers 4 and 6 were read with no item due | `tests/test_tier_skip_every_repo.py::test_s131_1_whatever_state_labels_says_a_walk_with_no_item_due_skips_tiers_4_and_6` |
| `3bb63fde6`, #2487: the desktop notifier is gone | `tests/test_gate_waiting.py::test_s003_4_2487_the_first_blocked_tick_records_the_wait_and_sends_no_notification` |
| `29b54ba86`, #2502: the walk's scripts each read the config again | `tests/test_gate_config_once.py::test_2502_a_walk_tick_reads_the_config_once_and_hands_that_read_to_watch_state` |
| `d32e08195`, #2579: a pull request was not handed when what it waited on closed, or after a push | `tests/test_pr_waits_wake.py::test_s137_10_the_tick_recording_its_ok_end_is_a_change_once`, `tests/test_pr_waits_wake.py::test_s137_11_a_new_head_whose_checks_run_holds_and_the_line_names_it` |
| `ab31c2247`, #2581: a launch's journal line holds each subject's wait | `tests/test_gate_waits.py::test_s136_1_a_launch_line_carries_a_wait_per_subject_and_reads_nothing_more` |
| `220272aa1`, #2578: the change check reads when a waited item closed | `tests/test_pr_waits_readers.py::test_s137_6_each_items_closed_at_is_read_with_no_query_added` |
| `72caf00c9`, #2560: a key named through a link had its link left readable | `tests/test_gate_api_key_sandbox.py::test_s100_20_a_key_file_named_through_a_link_has_the_link_denied_too` |
| `fbc68bddd`, #2499: a tick beside a running session read GitHub | `tests/test_gate_running_reads.py::test_s103_31_a_running_tick_at_max_sessions_1_makes_no_github_request_and_mints_no_token` |
| `73d324f34`, #2484: the journal says why a tick checked, its phases and each session's end | `tests/test_gate_journal_why.py::test_s113_1_a_pre_check_move_says_why_it_checked_and_times_its_phases` |
| `ad33788eb`, #2483: a quiet gate ran the change check every hour | `tests/test_gate_precheck.py::test_s103_5_a_quiet_gate_runs_no_change_check_on_elapsed_time_alone` |
| `d5a64a9ce`, #2512: a tick asked git for its common folder hundreds of times | `tests/test_gitrepo_read.py::test_2512_the_state_folder_reads_gits_common_dir_once_per_instance` |
| `00a51adf1`, #2213: pauses and claim renewal cover every live session | `tests/test_gate_live_pauses.py::test_s116_14_under_the_cap_a_pause_decides_paused_naming_the_live_sessions_and_stops_none`, `tests/test_gate_live_pauses.py::test_s116_15_two_sessions_still_working_each_have_their_claims_renewed_then_each_released` |
| `7474edf31`, #2200: a change was lost when its launch stopped before a session started | `tests/test_s173_tick_deciding.py::test_a_check_that_fails_stops_the_launch_pauses_the_host_and_leaves_the_change_unread` |
| `8078fa257`, #2090: a session whose every GitHub call failed read as ended well | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `b31e3535d`, #2431: the walk reads triage states from the state table | `tests/test_state_table_readers.py::test_s127_4_walk_builds_tiers_4_and_6_from_the_table_in_place_order` |
| `4c3e2f6bf`, #2349: the label reconcile's own write woke an idle hand | struck: #2419 removed the reconcile and `labels.json`, so no write of its own is left to tell apart |
| `5e9a2593c`, #2340: a tick that launched two sessions journalled one end | `tests/test_gate_max_sessions.py::test_s116_8_a_tick_that_launched_two_sessions_journals_an_end_for_each` |
| `2b7836e40`, #2216: the record names every live session | `tests/test_gate_live_record.py::test_s116_16_a_launch_beside_a_live_session_lists_both_the_new_one_first` |
| `ae4b8d8ad`, #2214: a session has its own worktree above `max_sessions` 1 | `tests/test_gate_session_worktrees.py::test_s116_12_the_tick_that_records_a_sessions_end_removes_its_clean_landed_worktree`, `tests/test_gate_session_worktrees.py::test_s116_10_a_launch_whose_session_didnt_start_leaves_no_worktree` |
| `ab4266157`, #2212: `max_sessions` counts live sessions and launches one per item | `tests/test_gate_max_sessions.py::test_s116_8_with_room_r_the_walk_stops_at_r_untaken_items_and_launches_one_session_each_in_order` |
| `84d79268b`, #2211: `gate.json` holds every live launch, each checked on its own | `tests/test_gate_live_launches.py::test_s116_4_an_ended_live_launch_records_its_end_on_its_hands_releases_its_claims_and_leaves_live` |
| `77c47828a`, #2209: a maintainer's answer to an idle gate waited for the pre-check's window | `tests/test_gate_precheck_move.py::test_s138_12_a_move_runs_the_change_check_on_that_tick_whatever_checked_says` |
| `f33ca137b`, #2253: an API key ran without the sandbox | `tests/test_gate_api_key.py::test_s100_21_an_unsandboxed_key_gate_exits_2_naming_the_sandbox_and_never_opens_the_key` |
| `f818e9993`, #1672: `status --summary` names why a session died | struck: `dead_cause`, all it added to the gate, had no caller left and went with #3086 |
| `b7f24e205`, #2208: a walk with no item due reads neither tier 4 nor 6 | `tests/test_state_from_labels.py::test_s123_3_with_no_item_due_the_walk_reads_neither_tier_4_nor_6` |
| `d2c9d3325`, #2244: a pull request parked on a `Depends on` line slept on when its item changed | `tests/test_gate_parked_holds.py::test_s092_18_an_item_updated_after_the_cursor_walks_and_reads_tier_3` |
| `aefbd1150`, #2181: new build work was handed while too many items waited on an answer | `tests/test_start.py::test_s130_10_the_walk_at_the_limit_holds_build_rows_by_the_questions_clause`, `tests/test_questions_limit.py::test_s120_2_a_held_build_row_is_not_recorded_as_handed` |
| `f5d2c9fd7`, #2108: a session could read its gate's API key file | `tests/test_gate_api_key_sandbox.py::test_s100_20_an_unsandboxed_key_gates_session_has_the_key_file_denied` |
| `0ce95e7c3`, #1951: tier 6 read every open issue on each walk | `tests/test_gate_patch.py::test_s103_17_the_tier_6_command_carries_the_patch` |
| `291380f50`, #2106: a refused key or a spent credit was retried on every tick | `tests/test_gate_api_key_pause.py::test_s100_13_a_key_sessions_credit_end_pauses_the_key_and_counts_no_attempt` |
| `b4aa0be21`, #2117: a transient `gh` error failed the read | `tests/test_gh_call.py::test_2117_the_package_runs_a_502_read_once_more` |
| `c82c82c9d`, #1650: an item's trusted labels open what its session needs | `tests/test_sandbox_grant_labels.py::test_s087_22_a_trusted_users_label_opens_exactly_its_kind`, `tests/test_sandbox_grant_labels.py::test_s087_23_an_untrusted_or_unread_label_opens_nothing_and_the_session_starts` |
| `b148a6262`, #1534: the host and its settings are checked before a sandboxed launch | `tests/test_sandbox_preflight.py::test_s087_13_a_widening_settings_file_fails_the_tick_and_starts_no_session` |
| `b7ef05bd4`, #1649: local ports and the grant table | `tests/test_sandbox_grant.py::test_s087_26_on_linux_the_tick_launches_without_it_and_names_it` |
| `10a96fe05`, #2021: the sweep printed a stale goal report's line | struck: #2488 took the goal report out of the gate, and its line with it |
| `8f24e6498`, #1933: every gate swept at once, and a failed sweep ran again at once | `tests/test_gate_walk.py::test_s112_12_a_sweep_is_due_at_the_repos_phase_points`, `tests/test_gate_walk.py::test_s112_13_a_failed_sweep_writes_sweep_failed_json_and_keeps_sweep_json` |
| `39fe2cd0b`, #1950: a session starts from the gate's snapshot | `tests/test_gate_snapshot.py::test_s103_12_a_launch_writes_the_snapshot_before_the_session_starts` |
| `61e923ea1`, #1949: the pre-check comes before the change check | `tests/test_gate_precheck.py::test_s103_1_an_unchanged_pre_check_reads_nothing_else_and_is_quiet`, `tests/test_gate_precheck.py::test_s103_3_a_failed_pre_check_read_is_a_move` |
| `a71c0f38d`, #1657: an idle subject is handed once more after `idle_days` | `tests/test_idle_wake.py::test_s092_9_a_whole_item_names_each_subject_and_only_the_due_one_idle` |
| `229a7aa10`, #1965: the gate keeps a journal and each session's end | `tests/test_history.py::test_s113_1_a_quiet_tick_appends_its_record_with_its_end_and_no_findings`, `tests/test_history.py::test_s113_3_a_settled_tick_records_a_launched_sessions_end_once` |
| `868d10c9e`, #1839: the walk hands a goal due for a direction proposal | struck: #2488 took `DIRECTION_DUE` out of the walk's tiers and its sweep |
| `4ed99c7e3`, #1654: a tick reads as the App with its read token | `tests/test_gate_reads_as.py::test_s093_9_a_failed_mint_reads_as_the_host_with_the_same_decision_and_exit`, `tests/test_gate_reads_as.py::test_s093_3_a_headless_session_starts_without_the_token` |
| `ab1574cad`, #1688, #1743: a goal's id is an item of `status --item` | struck: it widened one parameter's type for `status --item`, which is gone (#3086) |
| `b702d72b0`, #1531: a headless session runs in the sandbox | `tests/test_sandbox_launch.py::test_s087_2_a_sandboxed_launch_passes_one_settings_json_with_the_env_and_the_sandbox` |
| `c4fe3de64`, #1554: an item whose session failed was handed again at once, without end | `tests/test_gate_backoff.py::test_s089_11_error_ends_back_off_15_minutes_1_hour_4_hours_then_retry_hours` |
| `028a30f4a`, #1555: an idle subject slept on when the item it waits on changed | `tests/test_gate_waits_on.py::test_s089_12_an_idle_subject_whose_waited_item_changed_since_its_hand_is_handed_again` |
| `7c21ad900`, #1553: a usage-limit pause held though there was room | `tests/test_gate_probe.py::test_s089_7_the_first_tick_whose_probe_shows_room_lifts_the_pause_and_launches` |
| `5b65ad071`, #1552: sessions started on a credential that was spent or refused | `tests/test_gate_pause.py::test_s089_5_a_limit_end_writes_its_credentials_pause_without_the_token`, `tests/test_gate_pause.py::test_s089_6_a_pause_counts_no_attempt_against_the_item_that_hit_it` |
| `b1decb614`, #1551: a hand whose session failed read idle | `tests/test_gate_ended_hands.py::test_s089_3_a_subject_whose_session_didnt_end_ok_is_handed_again_not_idle` |
| `581ade7c9`, #1550: `handed.json` holds how each session ended | `tests/test_gate_ends.py::test_s089_2_a_headless_tick_records_each_gone_sessions_end_on_its_hands` |
| `6c933feee`, #1458: the change check's query cost too much for GitHub | `tests/test_gate_walk.py::test_s046_3_the_change_check_costs_under_100_by_100_nodes` |
| `12bf1a1f2`, #1447: a question answered while its session ran was never handed again | `tests/test_gate_hands.py::test_1447_a_question_answered_while_its_session_ran_is_handed_on_the_next_tick` |
| `534d96842`, #1292: a check that failed on an unchanged head was no change | `tests/test_base_red_row.py::test_s079_7_a_check_failing_on_an_unchanged_head_makes_the_tick_walk` |
| `22465159a`, #1250: an expedite outcome's rows come first | `tests/test_expedite_order.py::test_s070_4_the_walk_hands_the_expedite_row_of_tier_6_first` |
| `061d95808`, #1224, #1258: `SPEC_DUE` and `FEEDBACK_DUE` start sessions | `tests/test_watch_feedback.py::test_s074_8_a_tick_takes_them_from_the_sweep_and_hands_the_first_not_handed` |
| `62d13022a`, #1314: `roles` in a session read the host's login though the gate gave its maintainer | `tests/test_roles.py::test_1314_the_gates_maintainer_is_read_before_the_host_login` |
| `4c3e8792c`, #1161: an item was handed again whole for one changed subject | `tests/test_gate_hands.py::test_s061_5_a_pull_request_that_changed_is_handed_again_and_its_hand_replaced`, `tests/test_gate_hands.py::test_s061_4_an_issue_unchanged_since_its_hand_is_idle` |
| `2c2bb2137`, #1050, #1166: a missing optional permission is one issue for the App's owner | `tests/test_permission_notice.py::test_s060_2_the_carriers_sweep_files_one_issue_in_its_own_repo` |
| `f99c6b5c9`, #1074: `[agents] verify` is checked at a launch | `tests/test_gate_verify.py::test_s064_6_a_headless_launch_checks_before_the_session_and_records_it` |
| `12ad8a52c`, #1103: the land window's queue was never drained | `tests/test_gate_walk.py::test_s056_12_land_due_comes_before_prs_open_and_only_when_land_isnt_observe`, `tests/test_gate_walk.py::test_s056_11_an_open_window_is_one_change_not_one_every_tick` |
| `484abbefd`, #1018: a headless session's `uv run` could start any program | `tests/test_gate_headless.py::test_d82_a_headless_session_without_an_app_carries_the_gate_signal` |
| `7d6cada1e`, #926: an answered pull request waited for `retry_hours` | `tests/test_gate_walk.py::test_926_a_handed_item_a_full_walk_misses_is_handed_again_when_it_returns` |
| `cc5a54812`, #914: the App's own draft was never resumed | `tests/test_gate_walk.py::test_914_an_agent_draft_is_an_item_only_when_land_isnt_observe` |
| `6617e85ec`, #904: the sweep proposes config upgrades | `tests/test_gate_upgrades.py::test_s047_1_a_sweep_opens_the_upgrade_issue_as_the_app_before_its_own_read` |
| `746080889`, #889: a branch's name could be read as an option of git | `tests/test_gate.py::test_889_refresh_passes_the_branch_to_git_only_inside_a_refspec` |
| `5fe32a76a`, #853: a person's assigned pull request was handed as work | `tests/test_gate_in_flight.py::test_853_a_persons_pull_request_is_in_flight_as_waiting_on_them` |
| `87dac1155`, #849: a relayed answer still read as waiting once its label was off | `tests/test_relayed_answer.py::test_the_walk_hands_a_decided_item_from_tier_6s_own_read` |
| `95bffaa5e`, #822: a session that wrote of an auth failure read as one | `tests/test_s173_session_logs.py::test_s173_9_each_recorded_log_reads_as_the_last_release_read_it` |
| `09cc6765b`, #818: a quiet line says what is in flight | `tests/test_gate_in_flight.py::test_s048_23_a_quiet_tick_with_no_change_runs_no_read_beyond_the_change_check` |
| `ad0d23a2e`, #816: a failing tick left no cause and exited 0 | `tests/test_gate_tick.py::test_s048_9_a_release_error_records_error_its_first_line_and_the_dry_run_fix`, `tests/test_gate_tick.py::test_s048_6_a_tick_a_release_error_ends_exits_2` |
| `98d6855df`, #815: a session whose log fell silent held the gate | `tests/test_gate_stalled.py::test_s048_19_a_log_silent_for_stall_minutes_makes_the_tick_stalled`, `tests/test_gate_stalled.py::test_s048_20_a_start_time_that_changed_since_the_first_read_is_never_signalled` |
| `63ab50533`, #763: a dry run listed a prune that wasn't due | `tests/test_gate_prune.py::test_s045_9_a_dry_run_tick_whose_prune_is_not_due_lists_nothing` |
| `2275e7069`, #762: a release run behind 100 CI runs was no change | `tests/test_gate_walk.py::test_s046_2_a_release_run_behind_100_newer_ci_runs_is_still_a_change` |
| `43192fa8f`, #757: one handed item kept every other from its turn | `tests/test_gate_walk.py::test_s046_14_a_handed_item_gives_way_and_every_item_handed_is_unchanged` |
| `e251ed474`, #741: a prune that failed failed the tick | `tests/test_gate_prune.py::test_s045_2_a_launch_tick_whose_prune_fails_still_launches`, `tests/test_gate_prune.py::test_s045_3_a_tick_that_fails_before_its_decision_prunes_nothing` |
| `4cdfc8492`, #501, #699: a session authenticates with a token from a file | `tests/test_gate_token.py::test_s035_2_a_headless_session_gets_the_token_without_its_newline_and_the_scrub` |
| `43914a778`, #694: the refresh moved to an old default branch, and a late App check signed with an old time | `tests/test_gate.py::test_refresh_694_moves_to_the_policys_branch_not_an_older_origin_head`, `tests/test_app.py::test_s004_4_694_a_check_10_minutes_into_the_tick_signs_with_the_calls_time` |
| `a47a43ec9`, #662: open pull requests are work by `[autonomy] land` | `tests/test_gate.py::test_s040_9_open_prs_follow_land_whatever_prs_says`, `tests/test_gate.py::test_s040_8_the_launch_prompt_names_each_agent_stages_level` |
| `a962601ff`, #553: `[agents] plugin_update` is refused | `tests/test_gate_plugin.py::test_s031_21_the_gate_changes_no_install_and_runs_no_plugin_update` |
| `42e3279d8`, #551: a lagging plugin install paused the gate | `tests/test_gate_plugin.py::test_s031_17_the_gates_own_lagging_cli_is_reported_with_its_fix_and_the_session_starts` |
| `f7d0bb4fe`, #548: the marketplace names the plugin's release | struck: it changed one comment of the gate and nothing a tick does |
| `e24623fab`, #417: a session started on a stale plugin | `tests/test_gate_plugin.py::test_with_no_install_the_session_starts_and_the_tick_says_so` |
| `051875f10`, #240: `plugin_update` left a local install behind | struck: the gate changes no install since #551 and #553, which removed the key |
| `8bc8c868a`, #247: a refresh failed on a worktree a session left on a branch | `tests/test_gate_prune.py::test_a_refresh_tick_detaches_the_gate_worktree_a_session_left_on_a_branch` |
| `a135e51b8`, #246: a headless session ended before its subagents did | `tests/test_gate_headless.py::test_246_a_headless_session_waits_for_its_background_subagents` |
| `dd1b62ccf`, #233: `plugin_update` updates the checkout's install once a day | struck: the gate changes no install since #551 and #553, which removed the key |
| `763c65174`, #143: a session writes as the App | `tests/test_gate_app.py::test_s004_6_a_launch_as_the_app_gets_the_bots_env_and_helpers`, `tests/test_gate_app.py::test_s004_6_helpers_that_cant_be_written_stop_and_start_nothing` |
| `f98202990`, #129: a session that waits on you was not recorded | `tests/test_gate_waiting.py::test_s003_4_2487_the_first_blocked_tick_records_the_wait_and_sends_no_notification` |
| `e4486d2f7`, #49: the gate launched on rows that need no agent | `tests/test_gate.py::test_the_gate_reads_the_rows_watch_state_prints` |
