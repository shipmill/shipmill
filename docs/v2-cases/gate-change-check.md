# The change check: what the lift out of the old gate keeps

Spec 173 slice 11 (#3626) moves the change check out of `walk.py` and the gate's state read out of `gate.py`, and
the old gate runs on them. What GitHub answers is read in `forge/change_check.py`, what the tick makes of it stands
in `domain/gate/change_check.py`, the read behind the walk's port in `reconcile/state_read.py`, and the folder its
files go to in `store/tick_reads.py`

## Changed cases

None: no answer of GitHub reads differently. 65 cases were run through the state read of the published 0.415.1
wheel and are kept in `tests/fixtures/change_check/0.415.1.json`, each with every `gh` command it ran, whole and in
order, and the change it named or the text it was refused with: 78 commands in all. The old code
on `main` at ce2fa0a17, run on the same cases before the lift merged, gave the same. `tests/change_check_cases.py` says how to record
them again; `tests/test_s173_change_check.py::test_s173_15_the_change_check_asks_and_answers_as_0_415_1_did` runs them on this checkout

Two signatures change. `base_read` and `base_reading` take the cursor's last reading, not the cursor, whose type is
another slice's. The gate builds its state read with `gate.watch_state`, since the read itself takes ports

The tick's list read goes through the item cache (spec 166, S-4): `store.cache.read_listing` makes the one read,
keeps it and gives the tick its own listing. `tests/test_s173_listing_read.py` holds its rules, and
`tests/test_s173_left.py::test_s158_38_only_a_real_tick_lists_through_the_item_cache` that a dry run never asks the cache

Two things go, each with no caller but a test: `gate.state_failed`, and the `json`, `host` and `known` arguments of
`gate.watch_command`. What is left of the latter, the words after `state watch`, is `watch_words`

## Struck

A test this section leaves out stays as it was, but for its import lines

- `test_s169_30_state_failed_reads_ok`: `gate.state_failed` judged a child process's output, and none is left to
  judge since the watch is read in process (#2879)
- `test_s046_20_status_reads_every_section_without_a_tier_or_sweep`: `status` builds no words for the watch since
  spec 169's slice 20. `tests/test_watch_tiers.py::test_s046_20_the_full_report_still_reads_the_host_rows` holds S-046-20
- `test_s008_7_the_gate_reads_the_watch_by_watch_command` is now `tests/test_status.py::test_s008_7_the_gate_reads_the_watch_by_watch_words`

## Lost fixes

The fixes in `git log -L` over the lines that moved, each with what holds it after the lift

| Fix | Held by |
|---|---|
| #759, a tick checks for a change before it walks | `tests/test_s173_tick_changes.py::test_each_reason_alone_makes_the_tick_walk`, `tests/test_gate_walk.py::test_s046_3_the_change_check_is_one_query_and_one_runs_read_per_watched_workflow` |
| #767, each watched workflow's own runs are read, so a burst of others never hides one | `tests/test_gate_walk.py::test_s046_2_a_release_run_behind_100_newer_ci_runs_is_still_a_change` |
| #818, a quiet tick says what is in flight | `tests/test_gate_in_flight.py::test_s048_21_the_change_check_reads_the_last_10_commits_merged_pull_requests_in_one_query`, `tests/test_gate_in_flight.py::test_s048_22_open_pull_requests_group_by_their_heads_rollup` |
| #853, a person's pull request waits on that person, not to land | `tests/test_s173_gate_text.py::test_a_quiet_tick_names_every_open_pull_request_by_whom_it_waits_on` |
| #914, a draft is open, and an Enterprise Managed User's login is a login | `tests/test_s173_gate_text.py::test_a_quiet_tick_names_every_open_pull_request_by_whom_it_waits_on`, `tests/test_gate_in_flight.py::test_914_an_enterprise_managed_users_pull_request_never_fails_the_change_check` |
| #1134, the land window's opening is a change while a pull request is queued | `tests/test_gate_walk.py::test_s056_11_the_window_opening_since_the_cursor_is_a_change`, `tests/test_gate_walk.py::test_s056_11_next_merge_passing_since_the_cursor_while_open_is_a_change` |
| #1176, a subject past its retry is read for its `updatedAt`, 100 a query | `tests/test_gate_hands.py::test_s061_7_issue_updated_at_is_one_graphql_query_per_100` |
| #1443, a check that fails on an unchanged default head is a change | `tests/test_s173_tick_walking.py::test_the_default_branch_is_read_again_until_its_last_reading_was_green`, `tests/test_base_red_row.py::test_s079_7_the_last_reading_asks_for_another` |
| #1447, a question answered while its session ran frees the hand | `tests/test_gate_hands.py::test_1447_the_change_check_reads_when_needs_decision_last_came_off`, `tests/test_s173_tick_walking.py::test_a_pull_request_the_ended_session_left_a_question_on_loses_its_hand` |
| #1458, a page of 20, not 100, keeps the check at 2 points | `tests/test_gate_walk.py::test_s046_3_the_change_check_costs_2_points`, `tests/test_gate_walk.py::test_s046_3_more_than_20_open_pull_requests_are_read_over_pages` |
| #1568, an idle subject wakes when the item its marker names changed | `tests/test_s173_tick_walking.py::test_a_hand_past_retry_hours_reads_its_marker_and_turns_idle`, `tests/test_gate_waits_on.py::test_s089_12_the_newest_marker_by_the_bot_names_the_waited_item` |
| #1647, an item the token can't read fails no tick | `tests/test_gate_waits_on.py::test_s089_12_a_marker_naming_an_item_the_token_cant_read_wakes_nothing_and_fails_no_tick` |
| #1663, the items idle hands wait on are read in one query per 100 | `tests/test_parked_wakes.py::test_s092_4_the_change_check_reads_the_items_in_one_query_per_100` |
| #2131, a pull request that conflicts is never read idle | `tests/test_gate_in_flight.py::test_2131_a_missing_or_unexpected_mergeable_state_fails_the_change_check`, `tests/test_gate_in_flight.py::test_2131_the_change_check_reads_mergeable_in_its_one_query_and_leaves_it_out_of_the_signature` |
| #2155, each updated item keeps its `updatedAt` | `tests/test_s173_change_check.py::test_s173_15_the_change_check_asks_and_answers_as_0_415_1_did` |
| #2417, the open items are read in one paged query | `tests/test_state_from_labels.py::test_s123_1_the_list_read_is_one_paged_query_of_issues_and_pulls_with_labels_and_blockers` |
| #2457, an issue closed since the cursor wakes what it held | `tests/test_gate_walk.py::test_s092_19_the_change_check_lists_the_issues_closed_since_the_cursor_in_its_one_query` |
| #2484, the change check, each tier and the sweep are timed | `tests/test_s173_run_recording.py::test_the_walks_record_has_its_sweep_or_back_off_and_the_pre_check_with_or_without_a_walk` |
| #2502, a tier reads the config and the branch the tick read | `tests/test_gate_config_once.py::test_2502_the_config_copy_stays_out_of_the_flags_a_session_reads_by_hand`, `tests/test_gate_fetch_once.py::test_2502_the_walk_passes_the_branch_it_fetched_and_no_snapshot_flag_names_it` |
| #2584, a waited item's `closedAt` costs no query more | `tests/test_pr_waits_readers.py::test_s137_6_each_items_closed_at_is_read_with_no_query_added`, `tests/test_pr_waits_readers.py::test_s137_6_a_closed_item_without_its_closed_at_is_refused` |
| #2778, a stack's base is known by its head branch | `tests/test_start.py::test_s130_6_a_base_whose_head_branch_is_unread_or_unsafe_is_no_stack` |
| #2844, a label is compared in any case | `tests/test_label_name.py::test_s151_5_a_pull_request_labelled_needs_decision_in_any_case_waits_on_an_answer`, `tests/test_label_name.py::test_s151_5_an_updated_issue_labelled_needs_decision_in_any_case_is_asked` |
| #2846, a waited item is an `ItemRef` | `tests/test_item_ref_kind.py::test_s153_8_the_walk_ignores_a_marker_it_ignored_an_underscore_owner_among_them` |
| #2934, an assignee's login is read as GitHub serves it | `tests/test_2934_review_leftovers.py::test_the_remaining_login_checks_take_any_login_github_serves` |
| #3014, a waits-on record is its pair alone | `tests/test_gate_waits_on.py::test_s089_12_the_newest_marker_by_the_bot_names_the_waited_item` |
| #3032, a pull request's dependencies come from its reading and pairs | `tests/test_s160_pr_depends.py::test_s160_23_the_change_check_passes_what_each_pull_request_depends_on` |
| #3040, a tier 6 patch's drift lines name their issues | `tests/test_gate_patch.py::test_s103_21_drift_lines_name_their_issues` |
| #3041, a long thread is paged back | `tests/test_s160_long_threads.py::test_3041_s089_12_waits_on_reads_a_long_thread_back`, `tests/test_s160_long_threads.py::test_3041_s160_23_the_change_checks_pull_request_read_pages_a_long_thread_back` |
| #3110, the newest window's pair ends the read of a thread | `tests/test_3110_review_notes.py::test_3110_f3_waits_on_stops_at_the_newest_window_when_it_holds_the_pair`, `tests/test_3110_review_notes.py::test_3110_f3_the_newest_pair_wins_over_an_older_pages` |
| #3496, a cursor that stands fails the read | `tests/test_3496_whole_reads.py::test_3496_a_change_check_with_no_cursor_fails` |
