# `script chains show`

Moved in spec 171's slice 9 (S-171-21), with [`impact`](script_chains_impact.md), [`stalled`](script_chains_stalled.md) and
[`path`](script_chains_path.md); `scripts/chains.py` keeps `link` and `unlink` until slice 15. The tests keep their
names and run the moved command through `tests/chains_out.py`. The JSON is one object with `ok` and `command`:
`outcome`, `rows` as before, and `notes`, which held the line on stderr. A label list past its page is refused
as one "a chain does not page"

## Cases

| Old test | Held by |
|---|---|
| `tests/test_chain_cycles.py::test_s041_7_show_prints_cycle_with_the_shortest_loop_from_its_least_reference` | `tests/test_chain_cycles.py::test_s041_7_show_prints_cycle_with_the_shortest_loop_from_its_least_reference` |
| `tests/test_chain_cycles.py::test_s041_7_a_tie_goes_to_the_least_sequence_and_any_kind_of_hold_counts` | `tests/test_chain_cycles.py::test_s041_7_a_tie_goes_to_the_least_sequence_and_any_kind_of_hold_counts` |
| `tests/test_chain_cycles.py::test_s041_7_the_loop_search_is_deterministic` | `tests/test_chain_cycles.py::test_s041_7_the_loop_search_is_deterministic` |
| `tests/test_chain_cycles.py::test_s041_7_the_loop_search_stays_fast_on_a_dense_backlog` | `tests/test_chain_cycles.py::test_s041_7_the_loop_search_stays_fast_on_a_dense_backlog` |
| `tests/test_chain_cycles.py::test_s041_8_show_json_gives_the_cycle_and_null_for_every_other_row` | `tests/test_chain_cycles.py::test_s041_8_show_json_gives_the_cycle_and_null_for_every_other_row` |
| `tests/test_chain_cycles.py::test_s041_8_rows_off_a_cycle_keep_their_output_with_the_two_new_keys` | `tests/test_chain_cycles.py::test_s041_8_rows_off_a_cycle_keep_their_output_with_the_two_new_keys` |
| `tests/test_chain_cycles.py::test_s041_9_a_loop_through_a_closed_untrusted_or_unreadable_item_is_no_cycle` | `tests/test_chain_cycles.py::test_s041_9_a_loop_through_a_closed_untrusted_or_unreadable_item_is_no_cycle` |
| `tests/test_chain_impact.py::test_s086_1_a_direct_and_a_transitive_waiter_in_another_repo_count_once_each` | `tests/test_chain_impact.py::test_s086_1_a_direct_and_a_transitive_waiter_in_another_repo_count_once_each` |
| `tests/test_chain_impact.py::test_s086_1_a_waiter_two_paths_reach_counts_once_and_milestones_are_sorted_and_unique` | `tests/test_chain_impact.py::test_s086_1_a_waiter_two_paths_reach_counts_once_and_milestones_are_sorted_and_unique` |
| `tests/test_chain_impact.py::test_s086_1_an_items_own_cycle_counts_nothing_for_it` | `tests/test_chain_impact.py::test_s086_1_an_items_own_cycle_counts_nothing_for_it` |
| `tests/test_chain_impact.py::test_s086_2_untrusted_unreadable_and_closed_issues_add_nothing` | `tests/test_chain_impact.py::test_s086_2_untrusted_unreadable_and_closed_issues_add_nothing` |
| `tests/test_chain_impact.py::test_s086_3_waiting_for_reads_the_first_that_applies_in_order` | `tests/test_chain_impact.py::test_s086_3_waiting_for_reads_the_first_that_applies_in_order` |
| `tests/test_chain_impact.py::test_s086_3_waiting_for_of_items_that_are_no_open_issue` | `tests/test_chain_impact.py::test_s086_3_waiting_for_of_items_that_are_no_open_issue` |
| `tests/test_chain_impact.py::test_s086_3_idle_days_counts_from_the_newer_of_the_issue_and_its_open_closing_pull_request` | `tests/test_chain_impact.py::test_s086_3_idle_days_counts_from_the_newer_of_the_issue_and_its_open_closing_pull_request` |
| `tests/test_chain_impact.py::test_s086_the_table_and_the_other_fields_are_unchanged` | `tests/test_chain_impact.py::test_s086_the_table_and_the_other_fields_are_unchanged` |
| `tests/test_chains_show.py::test_s017_18_show_lists_every_item_it_waits_on_and_that_waits_on_it_each_once` | `tests/test_chains_show.py::test_s017_18_show_lists_every_item_it_waits_on_and_that_waits_on_it_each_once` |
| `tests/test_chains_show.py::test_s017_18_a_person_item_without_assignees_and_a_pull_request_it_names` | `tests/test_chains_show.py::test_s017_18_a_person_item_without_assignees_and_a_pull_request_it_names` |
| `tests/test_chains_show.py::test_s036_14_show_lists_a_role_item_as_a_person_s_item` | `tests/test_chains_show.py::test_s036_14_show_lists_a_role_item_as_a_person_s_item` |
| `tests/test_chains_show.py::test_s017_19_a_ready_item_in_a_repo_without_a_gate_is_no_gate_and_exits_1` | `tests/test_chains_show.py::test_s017_19_a_ready_item_in_a_repo_without_a_gate_is_no_gate_and_exits_1` |
| `tests/test_chains_show.py::test_s017_19_a_ready_item_in_a_repo_with_a_gate_exits_0` | `tests/test_chains_show.py::test_s017_19_a_ready_item_in_a_repo_with_a_gate_exits_0` |
| `tests/test_chains_show.py::test_a_config_the_reader_refuses_fails_rather_than_reads_as_no_gate` | `tests/test_chains_show.py::test_a_config_the_reader_refuses_fails_rather_than_reads_as_no_gate` |
| `tests/test_chains_show.py::test_the_config_is_read_through_the_contents_api_and_only_a_404_means_none` | `tests/test_chains_show.py::test_the_config_is_read_through_the_contents_api_and_only_a_404_means_none` |
| `tests/test_chains_show.py::test_an_item_it_cannot_read_is_one_row_and_the_chain_goes_on` | `tests/test_chains_show.py::test_an_item_it_cannot_read_is_one_row_and_the_chain_goes_on` |
| `tests/test_chains_show.py::test_show_exits_2_naming_the_reference` | `tests/test_chains_show.py::test_show_exits_2_naming_the_reference` |
| `tests/test_chains_show.py::test_any_other_graphql_error_fails_the_run` | `tests/test_chains_show.py::test_any_other_graphql_error_fails_the_run` |
| `tests/test_chains_show.py::test_several_starts_share_their_reads_a_query_holding_twenty` | `tests/test_chains_show.py::test_several_starts_share_their_reads_a_query_holding_twenty` |
| `tests/test_chains_show.py::test_a_forge_without_relations_walks_on_text_holds_with_one_note` | `tests/test_chains_show.py::test_a_forge_without_relations_walks_on_text_holds_with_one_note` |
| `tests/test_chains_show.py::test_ship_watch_reports_chain_no_gate_from_what_chains_show_prints` | `tests/test_chains_show.py::test_ship_watch_reports_chain_no_gate_from_what_chains_show_prints` |
| `tests/test_chains_show.py::test_s017_20_the_watch_never_reads_or_follows_an_outsiders_issue` | `tests/test_chains_show.py::test_s017_20_the_watch_never_reads_or_follows_an_outsiders_issue` |
| `tests/test_chains_show.py::test_trusted_only_follows_another_repos_issue_by_a_collaborator_of_the_origin` | `tests/test_chains_show.py::test_trusted_only_follows_another_repos_issue_by_a_collaborator_of_the_origin` |
| `tests/test_chains_show.py::test_trusted_only_with_starts_in_several_repos_trusts_whom_any_of_them_trusts` | `tests/test_chains_show.py::test_trusted_only_with_starts_in_several_repos_trusts_whom_any_of_them_trusts` |
| `tests/test_chains_show.py::test_without_trusted_only_no_standing_is_looked_up` | `tests/test_chains_show.py::test_without_trusted_only_no_standing_is_looked_up` |
| `tests/test_chains_show.py::test_a_malformed_author_login_fails_the_walk` | `tests/test_chains_show.py::test_a_malformed_author_login_fails_the_walk` |
| `tests/test_chains_show.py::test_an_enterprise_managed_users_login_is_checked_not_refused` | `tests/test_chains_show.py::test_an_enterprise_managed_users_login_is_checked_not_refused` |
| `tests/test_chains_show.py::test_the_collaborator_check_is_one_rest_call_and_only_a_404_means_no` | `tests/test_chains_show.py::test_the_collaborator_check_is_one_rest_call_and_only_a_404_means_no` |
| `tests/test_chains_show.py::test_show_with_trusted_only_reads_an_outsiders_issue_for_its_state_alone` | `tests/test_chains_show.py::test_show_with_trusted_only_reads_an_outsiders_issue_for_its_state_alone` |
| `tests/test_s153_chains_model.py::test_s153_7_every_other_key_line_and_exit_code_of_the_walks_views_is_as_on_main` | `tests/test_s153_chains_model.py::test_s153_7_every_other_key_line_and_exit_code_of_the_walks_views_is_as_on_main` |
| `tests/test_s153_chains_model.py::test_s153_6_an_untrusted_issue_reads_kind_issue_and_trusted_false_its_state_untrusted_as_on_main` | `tests/test_s153_chains_model.py::test_s153_6_an_untrusted_issue_reads_kind_issue_and_trusted_false_its_state_untrusted_as_on_main` |
| `tests/test_s153_chains_model.py::test_s153_6_an_unreadable_item_reads_kind_and_trusted_null_and_a_trusted_one_true` | `tests/test_s153_chains_model.py::test_s153_6_an_unreadable_item_reads_kind_and_trusted_null_and_a_trusted_one_true` |
| `tests/test_s153_chains_model.py::test_s153_5_the_moved_module_declares_no_reference_or_kind_of_its_own` | `tests/test_s153_chains_model.py::test_s153_5_the_moved_module_declares_no_reference_or_kind_of_its_own` |
| `tests/test_s153_chains_model.py::test_s153_5_a_reference_read_from_a_node_and_a_depends_on_line_is_the_model_s` | `tests/test_s153_chains_model.py::test_s153_5_a_reference_read_from_a_node_and_a_depends_on_line_is_the_model_s` |
| `tests/test_chains_e2e.py::test_s017_23_a_chain_across_three_repos_advances_with_the_person_acting_only_on_their_item` | `tests/test_chains_e2e.py::test_s017_23_a_chain_across_three_repos_advances_with_the_person_acting_only_on_their_item` |
| `tests/test_s160_pr_depends.py::test_s160_23_chains_show_reads_a_pull_requests_holds_as_pull_depends` | `tests/test_s160_pr_depends.py::test_s160_23_chains_show_reads_a_pull_requests_holds_as_pull_depends` |
| `tests/test_chains_upstream_setup_in_package.py::test_s148_9_each_moved_script_is_the_guard_and_the_shim` | `tests/test_chains_upstream_setup_in_package.py::test_s171_21_the_chains_script_holds_the_guard_and_the_command_alone` |
| `tests/test_chains_upstream_setup_in_package.py::test_s148_9_a_script_loaded_by_its_path_gets_the_package_modules_names` | struck: the script runs the commands and holds no name to read, as retro.py since slice 14 |
| `tests/test_script_commands.py::test_s148_1_a_commands_help_is_its_scripts` | `tests/test_script_chains_reads.py::test_s171_21_the_help_lists_the_writes_and_the_reads` |

## Lost fixes

| Fix | Held by |
|---|---|
| #3299, a collaborator whose association reads NONE trusted by write access (D-223) | `tests/test_chains_show.py::test_trusted_only_follows_another_repos_issue_by_a_collaborator_of_the_origin` |
| #3112, a connection whose cursor stays put is refused, never read for ever | `tests/test_3110_review_notes.py::test_3110_f2_a_stuck_cursor_in_the_cycle_walk_prints_the_failure_object` |
| #3037, a wait recorded in shipmill's pair or the App's comment, and prose that holds nothing | `tests/test_chain_impact.py::test_s086_2_untrusted_unreadable_and_closed_issues_add_nothing` |
| #3032, a pull request waits on what its newest own pair names | `tests/test_s160_pr_depends.py::test_s160_23_chains_show_reads_a_pull_requests_holds_as_pull_depends` |
| #2887 and #2846, one reference and one kind, the read's trust apart | `tests/test_s153_chains_model.py::test_s153_5_a_reference_read_from_a_node_and_a_depends_on_line_is_the_model_s`, `tests/test_s153_chains_model.py::test_s153_6_an_untrusted_issue_reads_kind_issue_and_trusted_false_its_state_untrusted_as_on_main` |
| #2117, every `gh` call on the one path | `src/shipmill/forge/chain_reads.py`: `gh_graphql`, `gh_config` and `gh_collaborator` run through `gh_call` |
| #1540, what each item holds and waits for (S-086-1 to S-086-3) | `tests/test_chain_impact.py::test_s086_1_an_items_own_cycle_counts_nothing_for_it`, `tests/test_chain_impact.py::test_s086_3_waiting_for_reads_the_first_that_applies_in_order` |
| #715, a cycle read as BLOCKED | `tests/test_chain_cycles.py::test_s041_7_show_prints_cycle_with_the_shortest_loop_from_its_least_reference` |
| #650, an item labelled with a role read as an agent's | `tests/test_chains_show.py::test_s036_14_show_lists_a_role_item_as_a_person_s_item` |
| #355, trust judged by the item's own repo rather than the walk's | `tests/test_chains_show.py::test_trusted_only_with_starts_in_several_repos_trusts_whom_any_of_them_trusts` |
| #343, a ready item where no gate runs | `tests/test_chains_show.py::test_s017_19_a_ready_item_in_a_repo_without_a_gate_is_no_gate_and_exits_1` |
