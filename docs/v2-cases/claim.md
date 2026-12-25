# `claim`

A gate's tick claims, renews and releases by the same operation, so its cases are here too

## Cases

| Old test | Held by |
|---|---|
| `tests/test_claim_cli.py::test_s102_11_a_free_number_is_claimed_for_claim_minutes_as_a_new_holder` | `tests/test_claim.py::test_s102_11_a_claim_with_no_holder_named_prints_a_new_one` |
| `tests/test_claim_cli.py::test_s102_11_a_lapsed_claim_is_taken_over_with_minutes_and_the_environments_holder` | `tests/test_claim.py::test_s102_11_a_claim_that_holds_nothing_is_taken_over` |
| `tests/test_claim_cli.py::test_s102_11_another_holders_live_claim_exits_1_naming_it_and_writes_nothing` | `tests/test_claim.py::test_s102_11_the_holder_renews_by_the_flag_or_the_environment_and_the_flag_wins` |
| `tests/test_claim_cli.py::test_s102_11_the_live_claims_own_holder_renews_it` | `tests/test_claim.py::test_s102_11_the_holder_renews_by_the_flag_or_the_environment_and_the_flag_wins` |
| `tests/test_claim_cli.py::test_s102_11_holder_flag_wins_over_the_environment` | `tests/test_claim.py::test_s102_11_the_holder_renews_by_the_flag_or_the_environment_and_the_flag_wins` |
| `tests/test_claim_cli.py::test_s102_11_a_take_another_writer_beat_exits_1_naming_its_claim` | `tests/test_claim.py::test_s171_25_of_two_claims_at_once_one_wins_and_the_other_exits_1_naming_it` |
| `tests/test_claim_cli.py::test_s102_11_a_renewal_the_same_holder_beat_reads_as_its_own_claim` | `tests/test_claim.py::test_s102_11_a_renewal_the_same_holder_beat_reads_as_its_own_claim` |
| `tests/test_claim_cli.py::test_s102_12_release_ends_the_holders_claim_now` | `tests/test_claim.py::test_s102_12_release_ends_the_holders_own_live_claim_now` |
| `tests/test_claim_cli.py::test_s102_12_release_of_another_holders_live_claim_exits_1` | `tests/test_claim.py::test_s102_12_release_ends_the_holders_own_live_claim_now` |
| `tests/test_claim_cli.py::test_s102_12_release_with_no_live_claim_says_not_claimed` | `tests/test_claim.py::test_s102_12_release_ends_the_holders_own_live_claim_now` |
| `tests/test_claim_cli.py::test_s102_13_list_prints_the_live_claims_oldest_until_first_and_unreadable_ones` | `tests/test_claim.py::test_s102_13_list_shows_the_live_claims_and_the_unreadable_ones` |
| `tests/test_claim_cli.py::test_s102_13_list_json_prints_the_same_as_a_list` | `tests/test_claim.py::test_s102_13_list_shows_the_live_claims_and_the_unreadable_ones` |
| `tests/test_claim_cli.py::test_s102_14_a_malformed_number_exits_2_before_any_read` | `tests/test_claim.py::test_s102_14_a_misuse_exits_2_before_any_read` |
| `tests/test_claim_cli.py::test_s102_14_minutes_outside_15_to_1440_exit_2_before_any_read` | `tests/test_claim.py::test_s102_14_a_misuse_exits_2_before_any_read` |
| `tests/test_claim_cli.py::test_s102_14_release_without_a_holder_and_other_misuse_exit_2_before_any_read` | `tests/test_claim.py::test_s102_14_a_misuse_exits_2_before_any_read` |
| `tests/test_claim_cli.py::test_s102_15_claim_minutes_defaults_to_60_and_the_command_uses_the_configs` | `tests/test_claim.py::test_s102_15_the_lease_is_the_configs_claim_minutes` |
| `tests/test_claim_cli.py::test_s102_15_the_config_refuses_claim_minutes_that_isnt_an_integer_from_15_to_1440` | `tests/test_claim.py::test_s102_15_the_config_refuses_claim_minutes_that_isnt_an_integer_from_15_to_1440` |
| `tests/test_claim_cli.py::test_s102_11_writes_go_as_shipmill_gh_writes_them` | `tests/test_claim.py::test_s102_11_a_claim_is_written_as_the_config_chose_or_not_at_all` |
| `tests/test_claim_cli.py::test_s102_8_a_gate_on_a_repo_with_no_writer_of_claims_gets_no_hub` | `tests/test_claim.py::test_s102_8_a_gate_on_a_repo_no_agent_writes_to_has_no_claims` |
| `tests/test_claim_cli.py::test_2201_a_real_tick_reads_its_claims_as_its_reads_and_writes_them_as_shipmill_claim` | `tests/test_claim.py::test_2201_a_tick_reads_its_claims_as_its_reads_and_writes_them_as_shipmill_claim` |
| `tests/test_claim_cli.py::test_2201_a_tick_that_writes_no_claim_mints_no_write_token` | `tests/test_claim.py::test_2201_a_tick_that_writes_no_claim_asks_for_no_write_token` |
| `tests/test_claim_cli.py::test_s102_8_a_dry_run_gate_reads_the_claims_as_its_tick_reads_minting_no_write_token` | `tests/test_claim.py::test_2201_a_tick_that_writes_no_claim_asks_for_no_write_token` |
| `tests/test_claims.py::test_s102_1_a_take_creates_the_ref_at_a_parentless_claim_commit_of_three_lines` | `tests/test_claim.py::test_s102_1_a_claim_is_a_parentless_commit_and_a_renewal_its_child` |
| `tests/test_claims.py::test_s102_1_renew_take_over_and_release_move_the_ref_to_a_child_of_the_commit_read` | `tests/test_claim.py::test_s171_8_the_release_and_the_branch_read_and_write_each_others_claims` |
| `tests/test_claims.py::test_the_read_names_each_claim_and_a_message_that_isnt_one_as_unreadable` | `tests/test_claim.py::test_s102_13_list_shows_the_live_claims_and_the_unreadable_ones` |
| `tests/test_claims.py::test_a_message_that_isnt_the_three_lines_is_no_claim` | `tests/test_claim.py::test_a_message_that_isnt_the_three_lines_is_no_claim` |
| `tests/test_claims.py::test_a_claim_reads_back_from_its_message` | `tests/test_claim.py::test_a_claim_reads_back_from_its_message` |
| `tests/test_claims.py::test_s102_2_a_create_refused_with_422_reads_as_taken_and_writes_nothing_more` | `tests/test_claim.py::test_s171_25_of_two_claims_at_once_one_wins_and_the_other_exits_1_naming_it` |
| `tests/test_claims.py::test_s102_2_a_move_refused_with_the_tip_moved_elsewhere_reads_as_taken` | `tests/test_claim.py::test_s171_25_of_two_claims_at_once_one_wins_and_the_other_exits_1_naming_it` |
| `tests/test_claims.py::test_s102_2_a_failed_move_whose_tip_is_the_new_commit_landed` | `tests/test_claim.py::test_s102_2_a_write_that_landed_unanswered_reads_as_claimed` |
| `tests/test_claims.py::test_s102_2_a_failed_move_with_the_tip_still_read_raises_naming_the_ref` | `tests/test_claim.py::test_s102_2_a_failed_write_names_the_ref_and_the_holder_a_rerun_claims_as` |
| `tests/test_claims.py::test_s102_2_a_failed_move_whose_ref_is_gone_raises_naming_the_ref` | `tests/test_claim.py::test_s102_2_a_failed_write_names_the_ref_and_the_holder_a_rerun_claims_as` |
| `tests/test_claims.py::test_s102_2_another_failed_write_raises_naming_the_ref` | `tests/test_claim.py::test_s102_2_a_failed_write_names_the_ref_and_the_holder_a_rerun_claims_as` |
| `tests/test_claims.py::test_s102_2_a_failed_commit_on_a_move_raises_naming_the_ref` | `tests/test_claim.py::test_s102_2_a_failed_write_names_the_ref_and_the_holder_a_rerun_claims_as` |
| `tests/test_claims.py::test_only_the_holder_renews_or_releases_and_only_a_lapsed_claim_is_taken_over` | `tests/test_claim.py::test_s171_25_the_tick_claims_renews_and_releases_by_the_commands_write` |
| `tests/test_claims.py::test_an_unreadable_claim_holds_nothing_and_is_taken_over` | `tests/test_claim.py::test_s102_11_a_claim_that_holds_nothing_is_taken_over` |
| `tests/test_claims.py::test_a_malformed_value_is_refused` | `tests/test_claim.py::test_a_malformed_value_is_refused` |
| `tests/test_claims.py::test_until_is_the_minute_in_utc` | `tests/test_claim.py::test_until_is_the_minute_in_utc` |
| `tests/test_claims.py::test_a_ref_under_the_prefix_naming_no_number_is_refused` | `tests/test_claim.py::test_a_ref_that_names_no_number_is_refused` |
| `tests/test_claims.py::test_s102_18_deletes_the_lapsed_claims_of_numbers_not_open_in_one_call` | `tests/test_claim.py::test_s102_18_lapsed_claims_of_closed_items_are_deleted_at_their_tips_in_one_call` |
| `tests/test_claims.py::test_s102_18_an_unreadable_claim_is_kept_and_with_nothing_to_delete_nothing_is_called` | `tests/test_claim.py::test_s102_18_lapsed_claims_of_closed_items_are_deleted_at_their_tips_in_one_call` |
| `tests/test_claims.py::test_s102_18_a_claim_moved_since_the_read_is_never_deleted_and_the_others_still_are` | `tests/test_claim.py::test_s102_18_a_claim_moved_since_the_read_stays_and_the_others_go` |
| `tests/test_claims.py::test_s102_18_a_delete_github_refuses_is_a_line_and_raises_nothing` | `tests/test_claim.py::test_s102_18_a_claim_moved_since_the_read_stays_and_the_others_go` |
| `tests/test_claims.py::test_s102_18_deletes_100_refs_a_call` | `tests/test_claim.py::test_s102_18_100_refs_are_deleted_a_call` |
| `tests/test_github_claims.py::test_s102_1_a_take_posts_a_parentless_commit_on_the_empty_tree_and_creates_the_ref` | `tests/test_claim.py::test_s102_1_a_claim_is_a_parentless_commit_and_a_renewal_its_child` |
| `tests/test_github_claims.py::test_s102_1_a_renewal_moves_the_ref_with_update_refs_from_the_tip_read` | `tests/test_claim.py::test_s102_1_a_claim_is_a_parentless_commit_and_a_renewal_its_child` |
| `tests/test_github_claims.py::test_the_read_lists_the_refs_over_rest_and_reads_their_messages_in_one_query` | `tests/test_claim.py::test_s102_10_the_claims_are_one_paged_read_and_a_query_per_100` |
| `tests/test_github_claims.py::test_messages_are_read_a_query_per_100_commits` | `tests/test_claim.py::test_s102_10_the_claims_are_one_paged_read_and_a_query_per_100` |
| `tests/test_github_claims.py::test_s102_2_a_create_refused_with_422_reads_as_taken_and_writes_nothing_more` | `tests/test_claim.py::test_s171_25_of_two_claims_at_once_one_wins_and_the_other_exits_1_naming_it` |
| `tests/test_github_claims.py::test_s102_2_a_refused_update_refs_with_the_tip_moved_elsewhere_reads_as_taken` | `tests/test_claim.py::test_s171_25_of_two_claims_at_once_one_wins_and_the_other_exits_1_naming_it` |
| `tests/test_github_claims.py::test_s102_2_a_failed_update_refs_whose_tip_is_the_new_commit_landed` | `tests/test_claim.py::test_s102_2_a_write_that_landed_unanswered_reads_as_claimed` |
| `tests/test_github_claims.py::test_s102_2_a_failed_update_refs_with_the_tip_still_read_raises_naming_the_ref` | `tests/test_claim.py::test_s102_2_a_failed_write_names_the_ref_and_the_holder_a_rerun_claims_as` |
| `tests/test_github_claims.py::test_a_failed_update_refs_raises_ref_not_moved_with_what_github_said` | `tests/test_claim.py::test_s102_2_a_failed_write_names_the_ref_and_the_holder_a_rerun_claims_as` |
| `tests/test_github_claims.py::test_s102_2_another_failed_write_raises_naming_the_ref` | `tests/test_claim.py::test_s102_2_a_failed_write_names_the_ref_and_the_holder_a_rerun_claims_as` |
| `tests/test_github_claims.py::test_s102_2_a_failed_read_back_raises_naming_the_ref` | `tests/test_claim.py::test_s102_2_a_failed_write_names_the_ref_and_the_holder_a_rerun_claims_as` |
| `tests/test_github_claims.py::test_s102_16_a_claims_writes_call_only_git_commits_git_refs_and_update_refs` | `tests/test_claim.py::test_s102_16_a_claim_asks_only_for_commits_and_refs` |
| `tests/test_github_claims.py::test_the_repository_id_is_asked_once` | `tests/test_claim.py::test_s102_16_a_claim_asks_only_for_commits_and_refs` |
| `tests/test_github_claims.py::test_a_malformed_messages_answer_is_refused` | `tests/test_claim.py::test_a_malformed_answer_is_refused` |
| `tests/test_github_claims.py::test_an_object_that_isnt_a_commit_has_no_message` | `tests/test_claim.py::test_s102_13_list_shows_the_live_claims_and_the_unreadable_ones` |
| `tests/test_github_claims.py::test_s102_18_delete_refs_deletes_each_ref_at_its_tip_in_one_update_refs` | `tests/test_claim.py::test_s102_18_lapsed_claims_of_closed_items_are_deleted_at_their_tips_in_one_call` |
| `tests/test_github_claims.py::test_s102_18_a_delete_with_a_tip_that_moved_is_refused_and_deletes_nothing` | `tests/test_claim.py::test_s102_18_a_claim_moved_since_the_read_stays_and_the_others_go` |
| `tests/test_gate_claims.py::test_s102_10_the_claims_read_is_one_paged_rest_list_and_a_graphql_query_per_100` | `tests/test_claim.py::test_s102_10_the_claims_are_one_paged_read_and_a_query_per_100` |
| `tests/test_s161_live_at_write.py::test_s161_37_a_hold_filed_by_hand_since_the_listing_was_kept_writes_no_claim` | `tests/test_s161_live_at_write.py::test_s161_37_a_hold_filed_by_hand_since_the_listing_was_kept_writes_no_claim` |
| `tests/test_s161_live_at_write.py::test_s161_37_a_start_the_live_read_finds_free_is_claimed_and_its_rows_written` | `tests/test_s161_live_at_write.py::test_s161_37_a_start_the_live_read_finds_free_is_claimed_and_its_rows_written` |
| `tests/test_s161_live_at_write.py::test_s161_37_json_prints_the_take_that_holds_it` | `tests/test_s161_live_at_write.py::test_s161_37_a_hold_filed_by_hand_since_the_listing_was_kept_writes_no_claim` |
| `tests/test_s161_live_at_write.py::test_s161_38_a_pull_request_exits_2_after_the_read_of_n_writing_no_claim` | `tests/test_s161_live_at_write.py::test_s161_38_a_pull_request_is_refused_after_the_read_of_n_writing_no_claim` |
| `tests/test_s161_live_at_write.py::test_s161_38_release_or_list_with_build_exit_2_before_any_read` | `tests/test_claim.py::test_s102_14_a_misuse_exits_2_before_any_read` |
| `tests/test_s161_live_at_write.py::test_s161_38_the_holders_own_claim_holds_nothing_and_anothers_holds_it` | `tests/test_s161_live_at_write.py::test_s161_38_the_holders_own_claim_holds_nothing_and_anothers_holds_it` |
| `tests/test_s161_live_at_write.py::test_s161_38_json_with_build_prints_the_take_and_the_claim` | `tests/test_s161_live_at_write.py::test_s161_37_a_start_the_live_read_finds_free_is_claimed_and_its_rows_written` |
| `tests/test_s161_live_at_write.py::test_s161_38_claim_without_build_makes_no_start_read` | `tests/test_s161_live_at_write.py::test_s161_38_claim_without_build_makes_no_start_read` |
| `tests/test_s169_items_show.py::test_the_writes_that_read_the_graph_keep_the_old_reader` | struck: `claim --build` reads its settings by `policy.load`, as `items show` does |

## Lost fixes

| Fix | Held by |
|---|---|
| #2201, a tick read its claims with a write token | `tests/test_claim.py::test_2201_a_tick_reads_its_claims_as_its_reads_and_writes_them_as_shipmill_claim`, `tests/test_claim.py::test_2201_a_tick_that_writes_no_claim_asks_for_no_write_token` |
| #2495, the lapsed claims of closed items stayed for good | `tests/test_claim.py::test_s102_18_lapsed_claims_of_closed_items_are_deleted_at_their_tips_in_one_call` |
| #2860, a claim on a closed item listed as taken | `tests/test_claim.py::test_s102_13_list_leaves_out_the_claims_of_closed_items_by_one_read`, `tests/test_claim.py::test_s102_13_a_failed_read_of_the_items_lists_every_claim_and_says_so` |
| #2942, a limit's end left claims `gate.json` didn't name | `tests/test_gate_limit_end_claims.py::test_s157_2_the_ending_tick_releases_every_claim_of_the_sessions_holder_and_leaves_another_holders` |
| #3209, a renewal with `--build` held by its own claim | `tests/test_s161_live_at_write.py::test_s161_38_the_holders_own_claim_holds_nothing_and_anothers_holds_it` |
| #3217, a build claimed by hand without the live read | `tests/test_s161_skills_live_at_write.py::test_s161_42_resolve_claims_a_build_live_outside_the_gate_and_plainly_when_handed_one` |
| a renewal for the default hour cut a longer lease short | `tests/test_claim.py::test_s102_11_a_renewal_ends_a_longer_lease_sooner_only_when_minutes_ask_it` |
| a holder's renewal that lost to its own other one read as held | `tests/test_claim.py::test_s102_11_a_renewal_the_same_holder_beat_reads_as_its_own_claim` |
