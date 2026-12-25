# `link`

Moved in spec 171's slice 15 (S-171-27). `src/shipmill/link.py` and `scripts/chains.py` are gone: the
operation is `ops/link.py`, and `unlink`, `wait`, `project check` and the pool's take link through it. The object
is flat: `other`, `error` and `lines` are new, and `comment`, `dry_run` and `label_removed`, always null or false,
are gone. A write that no identity in `[agents]` covers is refused, where the release wrote with plain gh in a
repo with no `[agents]`; `--as-host` writes that one call as the host's login, as `shipmill gh` has it (S-037-9, S-037-10)

## Cases

| Old test | Held by |
|---|---|
| `tests/test_3110_cli_bot_login.py::test_3110_link_passes_the_bot_login_read_with_its_own_environment` | `tests/test_s171_link.py::test_3117_only_the_apps_own_login_makes_a_text_shipmills` |
| `tests/test_3110_review_notes.py::test_3110_f1_run_link_passes_the_apps_bot_login` | `tests/test_s171_link.py::test_3117_only_the_apps_own_login_makes_a_text_shipmills` |
| `tests/test_3110_review_notes.py::test_3110_f1_run_json_passes_the_apps_bot_login` | `tests/test_s171_link.py::test_3117_only_the_apps_own_login_makes_a_text_shipmills` |
| `tests/test_3110_review_notes.py::test_3110_f1_the_bot_login_comes_from_the_checkouts_app` | `tests/test_s171_link.py::test_3117_only_the_apps_own_login_makes_a_text_shipmills` |
| `tests/test_3110_review_notes.py::test_3110_f2_a_stuck_cursor_prints_the_failure_object` | `tests/test_s171_link.py::test_3110_f2_a_cursor_that_sticks_is_a_failure_that_names_the_item` |
| `tests/test_3110_review_notes.py::test_3110_f2_a_stuck_cursor_in_the_cycle_walk_prints_the_failure_object` | `tests/test_s171_link.py::test_3110_f2_a_cursor_that_sticks_is_a_failure_that_names_the_item` |
| `tests/test_chain_cycles.py::test_s041_11_link_blocked_by_refuses_a_link_that_closes_a_cycle` | `tests/test_s171_link.py::test_s171_27_a_cycle_through_a_relation_and_a_record_is_refused_before_any_write` |
| `tests/test_chain_cycles.py::test_s041_11_link_child_refuses_a_child_that_already_waits_on_its_parent` | `tests/test_s171_link.py::test_s041_11_a_parent_may_not_take_as_child_an_item_that_waits_on_it` |
| `tests/test_chain_cycles.py::test_s041_11_link_blocked_by_refuses_a_part_held_on_its_own_parent` | `tests/test_s171_link.py::test_s171_27_a_cycle_through_a_relation_and_a_record_is_refused_before_any_write` |
| `tests/test_chain_cycles.py::test_s041_11_both_halves_in_place_on_a_cycle_are_refused_too` | `tests/test_s171_link.py::test_s171_27_a_cycle_through_a_relation_and_a_record_is_refused_before_any_write` |
| `tests/test_chain_cycles.py::test_s041_11_a_closed_hold_closes_no_cycle` | `tests/test_s171_link.py::test_s041_11_a_parent_may_not_take_as_child_an_item_that_waits_on_it` |
| `tests/test_chain_cycles.py::test_s041_11_product_child_refuses_a_cycle_reading_through_the_product_token` | `tests/test_s171_link.py::test_s041_11_a_parent_may_not_take_as_child_an_item_that_waits_on_it` |
| `tests/test_chain_integrity.py::test_s041_6_s160_23_a_relation_in_place_is_already_linked_whatever_the_lines_say` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_chains.py::test_s017_6_blocked_by_writes_the_relation_alone_and_again_changes_nothing` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_chains.py::test_s017_6_the_body_is_kept_byte_for_byte` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link_refused]` |
| `tests/test_chains.py::test_s017_6_a_relation_in_place_is_already_linked_and_a_line_is_no_link` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_chains.py::test_s017_6_a_plain_number_of_another_repo_or_a_pair_pasted_by_a_person_does_not_count` | `tests/test_s171_link.py::test_3117_only_the_apps_own_login_makes_a_text_shipmills` |
| `tests/test_chains.py::test_s017_6_blocked_by_is_paged` | `tests/test_s171_link.py::test_s017_6_a_relation_past_the_first_page_is_found_and_a_page_given_twice_fails` |
| `tests/test_chains.py::test_s017_7_child_adds_a_sub_issue_alone` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_chains.py::test_s017_8_a_forge_without_the_relation_still_gets_the_record` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link_refused]` |
| `tests/test_chains.py::test_s017_8_a_refused_cross_owner_link_still_gets_the_record` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link_refused]` |
| `tests/test_chains.py::test_s017_8_s160_23_a_refused_child_link_exits_2_with_no_record` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link_refused]` |
| `tests/test_chains.py::test_s017_9_bad_references_exit_2_naming_them_before_any_write` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_chains.py::test_a_rate_limit_is_a_gh_failure_not_a_refusal` | `tests/test_s171_link.py::test_s171_27_a_failed_call_is_no_refusal_and_writes_no_record` |
| `tests/test_chains.py::test_a_transient_error_on_the_relation_is_a_gh_failure_not_a_refusal` | `tests/test_s171_link.py::test_s171_27_a_failed_call_is_no_refusal_and_writes_no_record` |
| `tests/test_chains.py::test_s126_20_not_found_on_the_blocked_by_write_goes_text_only` | `tests/test_s171_link.py::test_s171_27_a_blocker_the_writing_token_cant_read_is_named` |
| `tests/test_chains.py::test_a_forbidden_relation_is_a_refusal` | `tests/test_s171_link.py::test_s017_8_a_forge_that_declines_the_relation_gets_the_record` |
| `tests/test_chains.py::test_s028_15_no_text_writes_the_relation_alone_and_leaves_the_body` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_chains.py::test_s028_15_no_text_fails_when_the_forge_refuses_the_relation` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link_refused]` |
| `tests/test_chains.py::test_s028_15_no_text_with_product_writes_the_sub_issue_alone_through_the_product_token` | `tests/test_s171_link.py::test_s171_27_a_product_link_writes_with_the_token_that_covers_it` |
| `tests/test_chains.py::test_s028_15_no_text_in_a_component_still_refuses_another_repo_before_any_write` | `tests/test_s171_link.py::test_s171_27_a_link_the_product_doesnt_allow_is_refused_before_any_read` |
| `tests/test_chains.py::test_the_script_runs_from_its_folder_and_refuses_a_malformed_reference_before_gh` | `tests/test_s171_link.py::test_s041_17_a_malformed_reference_is_refused_before_any_call` |
| `tests/test_chains.py::test_526_the_writer_is_shipmill_gh_with_agents_and_plain_gh_without` | struck: S-171-1: a write goes as `[agents]` says or is refused; none goes with plain gh, which S-171-27's changes list |
| `tests/test_chains.py::test_526_a_config_with_app_id_it_cannot_read_exits_2` | struck: the frame reads the settings for every command and refuses one it can't read, tested with it |
| `tests/test_chains.py::test_526_with_app_id_the_relation_and_the_body_edit_go_through_shipmill_gh` | `tests/test_s171_link.py::test_s171_27_a_component_links_its_own_items_as_the_app` |
| `tests/test_chains.py::test_s160_23_the_waits_on_comment_goes_through_shipmill_wait` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link_refused]` |
| `tests/test_chains.py::test_526_an_exit_2_from_shipmill_gh_stops_the_link_with_no_fallback` | `tests/test_s171_link.py::test_s171_27_a_failed_call_is_no_refusal_and_writes_no_record` |
| `tests/test_chains.py::test_the_body_edit_is_a_rest_patch_with_the_body_byte_for_byte_from_a_file` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link_refused]` |
| `tests/test_chains.py::test_main_takes_write_and_edit_together` | struck: the old module's own seam (its `run`, `write` and `edit` parameters) is gone with it |
| `tests/test_chains.py::test_526_run_from_a_checkout_with_app_id_the_script_writes_through_shipmill_gh` | `tests/test_s171_link.py::test_s171_27_a_component_links_its_own_items_as_the_app` |
| `tests/test_chains.py::test_s050_7_run_from_a_checkout_with_agents_but_no_app_id_the_write_stops_at_shipmill_gh` | struck: nothing runs `chains.py` as a process any more: the operation writes in process through the frame |
| `tests/test_chains.py::test_526_run_from_a_checkout_without_agents_the_script_writes_with_plain_gh` | struck: S-171-1: a write goes as `[agents]` says or is refused; none goes with plain gh, which S-171-27's changes list |
| `tests/test_chains.py::test_s038_11_a_component_refuses_another_repo_s_reference_before_any_write` | `tests/test_s171_link.py::test_s171_27_a_link_the_product_doesnt_allow_is_refused_before_any_read` |
| `tests/test_chains.py::test_s038_11_a_component_without_a_known_origin_refuses_every_link` | struck: the frame refuses a checkout with no GitHub origin for every command, so no component is judged without one |
| `tests/test_chains.py::test_s038_11_a_component_links_within_its_own_repo_as_before` | `tests/test_s171_link.py::test_s171_27_a_component_links_its_own_items_as_the_app` |
| `tests/test_chains.py::test_s038_29_product_child_writes_through_the_session_or_the_product_token_and_reads_a_listed_repo_with_it` | `tests/test_s171_link.py::test_s171_27_a_product_link_writes_with_the_token_that_covers_it`, `tests/test_s171_link.py::test_s171_27_a_listed_repo_is_read_with_its_own_token_and_the_home_as_the_host` |
| `tests/test_chains.py::test_s126_19_product_blocked_by_writes_through_the_product_token_and_reads_a_listed_repo_with_it` | `tests/test_s171_link.py::test_s171_27_a_product_link_writes_with_the_token_that_covers_it` |
| `tests/test_chains.py::test_s126_19_a_home_issue_already_blocked_by_a_private_listed_one_reads_already_linked` | `tests/test_s171_link.py::test_s171_27_a_private_blocker_the_host_cant_see_is_found_with_the_products_token` |
| `tests/test_chains.py::test_s126_20_not_found_names_the_issue_the_writing_token_can_t_read` | `tests/test_s171_link.py::test_s171_27_a_blocker_the_writing_token_cant_read_is_named` |
| `tests/test_chains.py::test_s126_20_not_found_without_the_product_names_both_issues` | `tests/test_s171_link.py::test_s171_27_a_blocker_the_writing_token_cant_read_is_named` |
| `tests/test_chains.py::test_s126_8_a_home_issue_s_private_listed_blocker_reads_through_its_product_token` | `tests/test_s171_link.py::test_s171_27_a_private_blocker_the_host_cant_see_is_found_with_the_products_token` |
| `tests/test_chains.py::test_s126_19_a_listed_issue_is_never_linked_as_blocked_by_a_home_one` | `tests/test_s171_link.py::test_s171_27_a_link_the_product_doesnt_allow_is_refused_before_any_read` |
| `tests/test_chains.py::test_s126_21_a_component_s_refusal_names_the_coordinator_s_product_link` | `tests/test_s171_link.py::test_s171_27_a_link_the_product_doesnt_allow_is_refused_before_any_read` |
| `tests/test_chains.py::test_s038_29_a_home_parent_of_another_owners_child_writes_through_the_session` | `tests/test_s171_link.py::test_s171_27_a_product_link_writes_with_the_token_that_covers_it` |
| `tests/test_chains.py::test_s038_29_a_shipmill_gh_exit_2_stops_the_link_with_no_plain_gh_fallback` | `tests/test_s171_link.py::test_s171_27_a_failed_call_is_no_refusal_and_writes_no_record` |
| `tests/test_chains.py::test_s038_29_product_exits_2_before_any_read_or_write_outside_the_product` | `tests/test_s171_link.py::test_s171_27_a_link_the_product_doesnt_allow_is_refused_before_any_read` |
| `tests/test_chains.py::test_s038_29_a_product_table_shipmill_refuses_is_refused_before_any_read` | struck: the policy reader refuses the table for every command, tested with it |
| `tests/test_chains.py::test_s038_29_the_products_repos_are_read` | `tests/test_s171_link.py::test_s171_27_a_product_link_writes_with_the_token_that_covers_it` |
| `tests/test_chains.py::test_s038_29_a_product_table_declared_twice_is_refused` | struck: the policy reader refuses the table for every command, tested with it |
| `tests/test_chains.py::test_s038_4_without_a_product_table_link_reads_no_origin_and_links_any_repo` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_chains.py::test_no_module_level_name_is_assigned_twice` | struck: a check of the deleted module's own source; ruff and mypy hold it |
| `tests/test_chains.py::test_the_child_links_queries_are_graphql_operations` | `tests/test_s171_link.py::test_s171_27_a_product_link_writes_with_the_token_that_covers_it` |
| `tests/test_chains_upstream_setup_in_package.py::test_s148_9_a_link_runs_chains_in_process` | struck: nothing runs `chains.py` as a process any more: the operation writes in process through the frame |
| `tests/test_chains_upstream_setup_in_package.py::test_s148_9_a_link_that_crashes_exits_1_with_its_traceback_as_the_process_did` | struck: nothing runs `chains.py` as a process any more: the operation writes in process through the frame |
| `tests/test_item_ref_kind.py::test_s153_8_link_and_unlink_refuse_as_they_did` | `tests/test_s171_link.py::test_s041_17_a_malformed_reference_is_refused_before_any_call` |
| `tests/test_item_ref_kind.py::test_s153_8_link_parses_to_an_item_ref` | `tests/test_s171_link.py::test_s171_27_a_product_link_writes_with_the_token_that_covers_it` |
| `tests/test_link_pr_waits.py::test_s137_1_a_pull_request_waits_on_a_pull_request_by_its_line_alone_and_again_nothing` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_link_pr_waits.py::test_s137_1_shipmill_link_passes_a_pull_request_target_through` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_link_pr_waits.py::test_s137_2_an_issue_on_a_pull_request_is_still_refused_before_any_write` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_link_pr_waits.py::test_s137_3_a_link_closing_a_cycle_through_pull_requests_is_refused` | `tests/test_s171_link.py::test_s137_3_a_cycle_through_pull_requests_is_refused_and_a_closed_one_ends_none` |
| `tests/test_link_pr_waits.py::test_s137_3_a_closed_pull_request_or_an_issue_ends_no_cycle_and_a_cycle_there_ends_the_walk` | `tests/test_s171_link.py::test_s137_3_a_cycle_through_pull_requests_is_refused_and_a_closed_one_ends_none` |
| `tests/test_plan_link_keeps_body.py::test_2100_a_link_on_a_goal_plan_writes_the_relation_alone` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_plan_link_keeps_body.py::test_2100_a_product_child_link_on_a_plan_writes_the_sub_issue_alone` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_plan_link_keeps_body.py::test_2100_a_refused_relation_on_a_plan_exits_2_with_nothing_written` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link_refused]` |
| `tests/test_plan_link_keeps_body.py::test_2100_an_ordinary_issue_and_a_pull_request_keep_their_body` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_plan_link_keeps_body.py::test_2100_an_accepted_filed_plan_linked_blocked_by_still_reads_filed` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_pool.py::test_s145_4_chains_link_runs_shipmill_links_chains_py_and_names_its_refusal` | `tests/test_pool.py::test_s145_10_a_refused_link_is_link_refused_and_a_failed_write_is_failed` |
| `tests/test_pr_waits_wake.py::test_s137_14_link_and_unlink_write_no_label_on_a_pull_request` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]`, `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_progress_wait.py::test_s147_9_chains_link_json_prints_the_state_and_codes` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_progress_wait.py::test_s147_9_chains_link_json_names_the_forges_refusal_beside_text_only` | `tests/test_s171_link.py::test_s017_8_a_forge_that_declines_the_relation_gets_the_record` |
| `tests/test_progress_wait.py::test_s147_9_a_component_link_to_another_repo_is_cross_repo` | `tests/test_s171_link.py::test_s171_27_a_link_the_product_doesnt_allow_is_refused_before_any_read` |
| `tests/test_progress_wait.py::test_s147_9_shipmill_link_json_prints_spec_143s_object_from_chains_object` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_s153_chains_model.py::test_s153_5_the_moved_module_declares_no_reference_or_kind_of_its_own` | struck: the module is gone; `tests/test_v2_names.py` lets no v2 module declare a second reference |
| `tests/test_s158_write_through.py::test_s158_34_chains_text_only_names_no_change_so_settle_drops_both_rows` | `tests/test_s171_link.py::test_s158_34_a_record_in_the_items_text_leaves_no_stale_row` |
| `tests/test_s160_6_plan_pairs.py::test_s160_6_chains_reads_an_unlabelled_issues_pair_in_shipmills_own_body_alone` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_s160_issue_depends.py::test_s160_23_s126_8_a_refused_link_writes_the_pair_on_shipmills_own_issue` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link_refused]` |
| `tests/test_s160_issue_depends.py::test_s160_23_s126_8_a_refused_link_posts_the_apps_waits_on_comment_on_a_persons_issue` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link_refused]` |
| `tests/test_s160_issue_depends.py::test_s126_20_a_relation_in_place_writes_no_record` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_s160_issue_depends.py::test_s160_23_link_never_reads_a_pasted_pair_as_shipmills_record` | `tests/test_s171_link.py::test_3117_only_the_apps_own_login_makes_a_text_shipmills` |
| `tests/test_s160_issue_depends.py::test_s160_23_link_migrate_is_gone` | `tests/test_s171_link.py::test_s041_17_a_malformed_reference_is_refused_before_any_call` |
| `tests/test_s160_issue_depends.py::test_3037_f1_with_the_app_a_persons_marked_body_gets_no_pair_and_triage_reads_the_wait` | `tests/test_s171_link.py::test_3117_only_the_apps_own_login_makes_a_text_shipmills` |
| `tests/test_s160_issue_depends.py::test_3037_f1_an_outsiders_pasted_waits_on_comment_never_stands_in_for_the_record` | `tests/test_s171_link.py::test_s160_23_a_pasted_waits_on_comment_is_no_record` |
| `tests/test_s160_pr_depends.py::test_s160_23_link_posts_the_waits_on_pair_on_shipmills_pull_request` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_s160_pr_depends.py::test_s160_23_link_writes_nothing_on_a_persons_pull_request` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_script_chains_reads.py::test_s171_21_each_read_runs_from_commands_and_the_old_module_knows_none` | struck: the old module is gone; `tests/test_v2_imports.py` holds each command in `commands/` |
| `tests/test_script_chains_reads.py::test_s171_21_the_writes_stay_with_the_old_module` | struck: they moved here |
| `tests/test_script_chains_reads.py::test_s171_21_the_help_lists_the_writes_and_the_reads` | struck: each command has its own `--help`, and the group's comes from the registry |
| `tests/test_shipmill_link.py::test_s041_17_link_and_unlink_run_chains_py_with_whole_references` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_shipmill_link.py::test_s041_17_its_output_and_exit_code_pass_through` | struck: nothing runs `chains.py` as a process any more: the operation writes in process through the frame |
| `tests/test_shipmill_link.py::test_s041_17_a_malformed_reference_is_refused_before_anything_runs` | `tests/test_s171_link.py::test_s041_17_a_malformed_reference_is_refused_before_any_call` |
| `tests/test_shipmill_link.py::test_s041_17_link_runs_the_real_chains_py` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_shipmill_link.py::test_s041_18_link_on_a_pull_request_writes_its_line_alone_and_again_nothing` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_shipmill_link.py::test_s041_18_a_pull_request_takes_no_relation` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_text_wait.py::test_s126_8_a_text_only_link_adds_text_wait_once` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link_refused]` |
| `tests/test_text_wait.py::test_s126_8_the_relation_that_records_the_last_record_removes_text_wait` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_text_wait.py::test_s126_8_a_record_still_unrecorded_keeps_text_wait` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_text_wait.py::test_s126_8_a_child_link_and_a_pull_request_never_touch_text_wait` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_text_wait.py::test_s126_8_main_with_write_and_edit_but_no_label_refuses_the_label_write` | struck: the old module's own seam (its `run`, `write` and `edit` parameters) is gone with it |
| `tests/test_text_wait.py::test_s126_9_the_label_is_written_in_the_link_call_through_the_writes_gh` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_text_wait.py::test_s126_9_the_label_writer_is_rest_and_a_failure_exits_2` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]` |
| `tests/test_s158_settle.py::test_s158_23_no_operation_deletes_a_row_itself[link]` | struck: `tests/test_v2_imports.py` lets no operation import the store |
| `tests/test_chains_upstream_setup_in_package.py::test_s148_9_a_command_calls_the_modules_main_loading_no_file[words1-usage: chains.py]` | struck: no module's main is left; `script chains` alone says it is no command, as `script fleet` does |

## Lost fixes

| Fix | Held by |
|---|---|
| #1836: `--child` read the parent with a query that wasn't GraphQL | `tests/test_s171_link.py::test_s171_27_a_product_link_writes_with_the_token_that_covers_it` |
| #715: a link that closes a cycle is refused before any write | `tests/test_s171_link.py::test_s171_27_a_cycle_through_a_relation_and_a_record_is_refused_before_any_write` |
| #2477, D-166: GitHub's NOT_FOUND on a blocker the token can't read goes `text only`, naming the issue | `tests/test_s171_link.py::test_s171_27_a_blocker_the_writing_token_cant_read_is_named` |
| #2599: a private listed blocker is read through the product's token | `tests/test_s171_link.py::test_s171_27_a_private_blocker_the_host_cant_see_is_found_with_the_products_token` |
| #2100: a goal plan's body keeps as accepted, and a refused relation on it writes nothing | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link]`, `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[link_refused]` |
| #3067: a pair counts only in shipmill's own text | `tests/test_s171_link.py::test_3117_only_the_apps_own_login_makes_a_text_shipmills` |
| #3037: an outsider's pasted waits-on comment is no record | `tests/test_s171_link.py::test_s160_23_a_pasted_waits_on_comment_is_no_record` |
| #3094, #3117: every caller says whose text is shipmill's own, the pool's take among them | `tests/test_s171_link.py::test_3117_only_the_apps_own_login_makes_a_text_shipmills` |
| #3110: a cursor that doesn't advance is a coded failure, never a loop | `tests/test_s171_link.py::test_3110_f2_a_cursor_that_sticks_is_a_failure_that_names_the_item` |
| #2117: a transient answer is retried and is never a refusal | `tests/test_s171_link.py::test_s171_27_a_failed_call_is_no_refusal_and_writes_no_record` |
| #1033: a home report takes a listed issue as its sub-issue with the product's token | `tests/test_s171_link.py::test_s171_27_a_product_link_writes_with_the_token_that_covers_it` |
| Found in review: with no identity set, a link is refused naming `--as-host`, which writes it as the host's login; `app_id` and `identity = "none"` refuse the flag | `tests/test_s171_link.py::test_s171_27_where_no_identity_is_set_a_link_is_refused_and_names_as_host`, `tests/test_s171_link.py::test_s171_27_as_host_writes_as_the_hosts_login_with_the_agent_marker`, `tests/test_s171_link.py::test_s171_27_as_host_never_outranks_the_repos_own_choice` |
| #3238, found now: each refusal has its own code, and no text on a public item names a private one | `tests/test_s171_link.py::test_s171_27_no_text_on_a_public_item_names_a_private_one` |
