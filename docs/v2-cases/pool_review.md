# `pool review`

Moved in spec 171's slice 22 (S-171-37). `src/shipmill/pool.py` and the old CLI's `_PoolHub` are gone: the operation is
`ops/pool_review.py`, over `ops/pool_record.py`, which the three pool commands share. The object is flat, and gives the
repo as `repo`. The fakes the old tests ran on, `Forge` and `Hub`, are `tests/pool_world.py`, and the tests that keep their names run
the operation on them; `tests/test_s171_pool.py` runs the command

## Cases

| Old test | Held by |
|---|---|
| `tests/test_pool.py::test_s145_2_the_fixture_proposes_2700_as_a_duplicate_of_2622_first_and_seeds_2727` | `tests/test_pool.py::test_s145_2_the_fixture_proposes_2700_as_a_duplicate_of_2622_first_and_seeds_2727` |
| `tests/test_pool.py::test_s145_19_an_accepted_opportunity_or_a_goal_plan_is_never_a_duplicate` | `tests/test_pool.py::test_s145_19_an_accepted_opportunity_or_a_goal_plan_is_never_a_duplicate` |
| `tests/test_pool.py::test_s145_19_the_fixture_proposes_2700_and_2622_as_its_only_duplicate` | `tests/test_pool.py::test_s145_19_the_fixture_proposes_2700_and_2622_as_its_only_duplicate` |
| `tests/test_pool.py::test_s145_3_twenty_shared_phrases_make_a_duplicate_the_newer_closed` | `tests/test_pool.py::test_s145_3_twenty_shared_phrases_make_a_duplicate_the_newer_closed` |
| `tests/test_pool.py::test_s145_3_fewer_than_twenty_shared_phrases_make_none` | `tests/test_pool.py::test_s145_3_fewer_than_twenty_shared_phrases_make_none` |
| `tests/test_pool.py::test_s145_3_a_phrase_a_third_open_item_holds_doesnt_count` | `tests/test_pool.py::test_s145_3_a_phrase_a_third_open_item_holds_doesnt_count` |
| `tests/test_pool.py::test_s145_3_the_older_is_closed_when_only_the_newer_has_an_open_pull_request` | `tests/test_pool.py::test_s145_3_the_older_is_closed_when_only_the_newer_has_an_open_pull_request` |
| `tests/test_pool.py::test_s145_3_a_joined_pair_is_never_a_duplicate` | `tests/test_pool.py::test_s145_3_a_joined_pair_is_never_a_duplicate` |
| `tests/test_pool.py::test_s145_3_each_issue_joins_one_duplicate_and_the_most_shared_ranks_first` | `tests/test_pool.py::test_s145_3_each_issue_joins_one_duplicate_and_the_most_shared_ranks_first` |
| `tests/test_pool.py::test_s145_3_fences_and_depends_lines_are_left_out` | `tests/test_pool.py::test_s145_3_fences_and_depends_lines_are_left_out` |
| `tests/test_pool.py::test_s145_6_focus_is_proposed_on_the_head_that_holds_three_when_none_is_in_focus` | `tests/test_pool.py::test_s145_6_focus_is_proposed_on_the_head_that_holds_three_when_none_is_in_focus` |
| `tests/test_pool.py::test_s145_6_focus_moves_only_at_twice_what_the_head_in_focus_holds` | `tests/test_pool.py::test_s145_6_focus_moves_only_at_twice_what_the_head_in_focus_holds` |
| `tests/test_pool.py::test_s145_6_a_held_head_takes_a_free_slot_or_holds_the_active_head_holding_fewest` | `tests/test_pool.py::test_s145_6_a_held_head_takes_a_free_slot_or_holds_the_active_head_holding_fewest` |
| `tests/test_pool.py::test_s145_6_with_no_slot_and_no_active_head_to_hold_no_focus_is_proposed` | `tests/test_pool.py::test_s145_6_with_no_slot_and_no_active_head_to_hold_no_focus_is_proposed` |
| `tests/test_pool.py::test_s145_6_items_inside_the_project_dont_count` | `tests/test_pool.py::test_s145_6_items_inside_the_project_dont_count` |
| `tests/test_pool.py::test_s145_7_an_open_goal_no_verdict_or_plan_serves_is_idle` | `tests/test_pool.py::test_s145_7_an_open_goal_no_verdict_or_plan_serves_is_idle` |
| `tests/test_pool.py::test_s145_7_a_pull_request_serving_only_goals_not_open_is_no_goal` | `tests/test_pool.py::test_s145_7_a_pull_request_serving_only_goals_not_open_is_no_goal` |
| `tests/test_pool.py::test_s145_7_without_a_direction_nothing_is_proposed_against_it` | `tests/test_pool.py::test_s145_7_without_a_direction_nothing_is_proposed_against_it` |
| `tests/test_pool.py::test_a_proposal_keeps_its_id_and_its_fingerprint_follows_its_evidence` | `tests/test_pool.py::test_a_proposal_keeps_its_id_and_its_fingerprint_follows_its_evidence` |
| `tests/test_pool.py::test_near_seeds_pair_issues_by_their_rare_code_spans_and_skip_joined_ones` | `tests/test_pool.py::test_near_seeds_pair_issues_by_their_rare_code_spans_and_skip_joined_ones` |
| `tests/test_pool.py::test_the_digest_lists_every_item_with_its_joins_pulls_and_spans` | `tests/test_pool.py::test_the_digest_lists_every_item_with_its_joins_pulls_and_spans` |
| `tests/test_pool.py::test_s145_16_triage_state_reads_the_record_as_a_proposal_never_as_work` | `tests/test_pool.py::test_s145_16_triage_state_reads_the_record_as_a_proposal_never_as_work` |
| `tests/test_pool.py::test_s145_16_an_outsiders_issue_with_the_label_is_work_to_triage` | `tests/test_pool.py::test_s145_16_an_outsiders_issue_with_the_label_is_work_to_triage` |
| `tests/test_pool.py::test_s145_1_review_json_is_one_object_with_every_key` | `tests/test_pool.py::test_s145_1_review_json_is_one_object_with_every_key` |
| `tests/test_pool.py::test_s145_2_review_on_the_fixture_proposes_2700_first_and_lists_2727_naming_2622` | `tests/test_pool.py::test_s145_2_review_on_the_fixture_proposes_2700_first_and_lists_2727_naming_2622` |
| `tests/test_pool.py::test_s145_11_the_first_run_that_writes_opens_the_record_then_each_run_rewrites_it` | `tests/test_pool.py::test_s145_11_the_first_run_that_writes_opens_the_record_then_each_run_rewrites_it` |
| `tests/test_pool.py::test_s145_11_a_run_adds_at_most_ten_new_and_the_record_holds_at_most_thirty` | `tests/test_pool.py::test_s145_11_a_run_adds_at_most_ten_new_and_the_record_holds_at_most_thirty` |
| `tests/test_pool.py::test_s145_12_a_decline_note_holds_until_the_fingerprint_it_names_changes` | `tests/test_pool.py::test_s145_12_a_decline_note_holds_until_the_fingerprint_it_names_changes` |
| `tests/test_pool.py::test_s145_12_a_decline_older_than_a_page_of_record_comments_still_holds` | `tests/test_pool.py::test_s145_12_a_decline_older_than_a_page_of_record_comments_still_holds` |
| `tests/test_pool.py::test_s145_12_a_decline_note_without_until_holds_whatever_the_fingerprint` | `tests/test_pool.py::test_s145_12_a_decline_note_without_until_holds_whatever_the_fingerprint` |
| `tests/test_pool.py::test_s145_13_with_nothing_changed_a_run_reads_two_queries_and_writes_nothing` | `tests/test_pool.py::test_s145_13_with_nothing_changed_a_run_reads_two_queries_and_writes_nothing` |
| `tests/test_pool.py::test_s145_13_a_comment_on_the_record_or_an_updated_item_is_a_change` | `tests/test_pool.py::test_s145_13_a_comment_on_the_record_or_an_updated_item_is_a_change` |
| `tests/test_pool.py::test_s145_14_a_full_read_costs_at_most_three_points_per_hundred_and_reads_no_rest` | `tests/test_pool.py::test_s145_14_a_full_read_costs_at_most_three_points_per_hundred_and_reads_no_rest` |
| `tests/test_pool.py::test_s145_14_a_run_stops_at_four_thousand_open_items_and_says_partial` | `tests/test_pool.py::test_s145_14_a_run_stops_at_four_thousand_open_items_and_says_partial` |
| `tests/test_pool.py::test_s145_14_the_cap_keeps_the_most_recently_updated_of_issues_and_pull_requests_alike` | `tests/test_pool.py::test_s145_14_the_cap_keeps_the_most_recently_updated_of_issues_and_pull_requests_alike` |
| `tests/test_pool.py::test_s145_14_exactly_the_cap_of_open_items_is_not_partial` | `tests/test_pool.py::test_s145_14_exactly_the_cap_of_open_items_is_not_partial` |
| `tests/test_pool.py::test_s145_15_under_observe_no_pool_command_writes` | `tests/test_pool.py::test_s145_15_under_observe_no_pool_command_writes` |
| `tests/test_pool.py::test_s145_15_dry_run_writes_nothing_at_any_level` | `tests/test_pool.py::test_s145_15_dry_run_writes_nothing_at_any_level` |
| `tests/test_pool.py::test_s145_17_with_product_a_run_reads_each_repo_with_its_reader_and_writes_only_home` | `tests/test_pool.py::test_s145_17_with_product_a_run_reads_each_repo_with_its_reader_and_writes_only_home` |
| `tests/test_pool.py::test_s145_1_through_the_cli_review_json_prints_one_object_and_exits_0` | `tests/test_s171_pool.py::test_s171_37_review_opens_the_record_and_prints_one_flat_object` |
| `tests/test_pool.py::test_s145_15_through_the_cli_dry_run_writes_nothing` | `tests/test_s171_pool.py::test_s145_15_a_dry_run_and_observe_write_nothing_and_need_no_identity` |
| `tests/test_pool.py::test_identity_none_exits_2_before_any_write` | `tests/test_s171_pool.py::test_s145_15_with_no_identity_or_no_settings_it_is_refused_before_any_read` |
| `tests/test_pool.py::test_s145_18_triage_has_the_review_the_pool_workflow_and_the_weekly_retro_runs_it` | `tests/test_pool.py::test_s145_18_triage_has_the_review_the_pool_workflow_and_the_weekly_retro_runs_it` |
| `tests/test_pool.py::test_s145_17_through_the_cli_a_component_is_read_with_the_product_token` | `tests/test_s171_pool.py::test_s145_17_a_component_is_read_with_the_products_token_and_never_written` |
| `tests/test_pool.py::test_s145_13_new_proposals_take_only_the_room_left_so_a_kept_one_is_never_cut` | `tests/test_pool.py::test_s145_13_new_proposals_take_only_the_room_left_so_a_kept_one_is_never_cut` |
| `tests/test_pool.py::test_s145_11_a_run_comment_someone_else_edited_last_is_ignored` | `tests/test_pool.py::test_s145_11_a_run_comment_someone_else_edited_last_is_ignored` |
| `tests/test_pool.py::test_s145_14_under_partial_an_unread_item_is_unknown_not_closed` | `tests/test_pool.py::test_s145_14_under_partial_an_unread_item_is_unknown_not_closed` |
| `tests/test_pool_held.py::test_s165_9_review_lists_every_self_found_issue_under_held_and_proposes_ten_least_recently_updated` | `tests/test_pool_held.py::test_s165_9_review_lists_every_self_found_issue_under_held_and_proposes_ten_least_recently_updated` |
| `tests/test_pool_held.py::test_s165_9_without_the_key_held_is_empty_and_nothing_is_proposed` | `tests/test_pool_held.py::test_s165_9_without_the_key_held_is_empty_and_nothing_is_proposed` |
| `tests/test_pool_held.py::test_s165_9_one_an_open_pull_request_closes_is_not_held_and_its_take_refuses` | `tests/test_pool_held.py::test_s165_9_one_an_open_pull_request_closes_is_not_held_and_its_take_refuses` |
| `tests/test_pool_held.py::test_s165_9_one_an_open_pull_request_builds_part_of_or_specifies_is_not_held_and_its_take_refuses` | `tests/test_pool_held.py::test_s165_9_one_an_open_pull_request_builds_part_of_or_specifies_is_not_held_and_its_take_refuses` |
| `tests/test_pool_held.py::test_s165_9_held_stale_shares_the_caps_so_the_record_never_holds_more_than_thirty` | `tests/test_pool_held.py::test_s165_9_held_stale_shares_the_caps_so_the_record_never_holds_more_than_thirty` |
| `tests/test_pool_held.py::test_s165_13_a_crossing_since_the_newest_run_is_no_unchanged_run_and_proposes_held_stale` | `tests/test_pool_held.py::test_s165_13_a_crossing_since_the_newest_run_is_no_unchanged_run_and_proposes_held_stale` |
| `tests/test_pool_held.py::test_s165_13_with_no_crossing_it_prints_unchanged_and_reads_only_the_record_and_the_list` | `tests/test_pool_held.py::test_s165_13_with_no_crossing_it_prints_unchanged_and_reads_only_the_record_and_the_list` |
| `tests/test_pool_held.py::test_s165_13_setting_or_unsetting_the_key_is_no_unchanged_run` | `tests/test_pool_held.py::test_s165_13_setting_or_unsetting_the_key_is_no_unchanged_run` |
| `tests/test_pool_held.py::test_s165_13_after_a_crossing_was_proposed_the_next_quiet_run_is_unchanged` | `tests/test_pool_held.py::test_s165_13_after_a_crossing_was_proposed_the_next_quiet_run_is_unchanged` |
| `tests/test_s160_pool_markers.py::test_s160_3_the_pool_review_passes_on_create_and_on_every_later_edit` | `tests/test_s171_pool.py::test_s171_37_the_commands_write_what_the_release_wrote` |
| `tests/test_s160_pool_markers.py::test_s160_3_the_same_pool_writes_off_its_route_are_refused` | struck: the pool writes through the v2 writer, not through `shipmill gh`, so it has no route there; a hand pair stays refused by `tests/test_s160_pool_markers.py` |

## Lost fixes

| Fix | Held by |
|---|---|
| #2844, a label compared with its case | `tests/test_label_name.py::test_s151_6_each_item_declaration_holds_its_labels_as_labels` |
| #3011, a legacy record or run read as the pool's | `tests/test_s160_pool_markers.py::test_s160_7_the_record_reader_skips_a_legacy_record_and_a_legacy_run` |
| #3444, a crossing of 30 days hidden by an unchanged run | `tests/test_pool_held.py::test_s165_13_a_crossing_since_the_newest_run_is_no_unchanged_run_and_proposes_held_stale` |
| #2776, the declines of a closed record lost | `tests/test_s171_pool.py::test_2776_the_declines_of_a_closed_record_still_hold` |
| #2776, a record body over GitHub's limit from long cited lines | `tests/test_s171_pool.py::test_2776_thirty_duplicates_that_cite_long_lines_fit_the_records_body` |
| #2776, every pair of a common code span compared | `tests/test_s171_pool.py::test_2776_near_finds_what_a_comparison_of_every_pair_finds` |
| Found now: a run comment that failed after the record's body left its proposals without a line | `tests/test_s171_pool.py::test_s171_3_a_review_whose_run_comment_failed_records_its_proposals_on_the_next_run` |
