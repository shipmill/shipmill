# `project focus`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_moves.py::test_s108_2_each_move_posts_its_relay_and_moves_its_label` | `tests/test_project_moves.py::test_s108_2_a_move_posts_its_relay_and_moves_its_label` |
| `tests/test_moves.py::test_s108_3_a_move_on_the_wrong_item_is_refused` | `tests/test_project_moves.py::test_s108_3_a_move_the_heads_reader_wouldnt_count_is_refused` |
| `tests/test_moves.py::test_s108_4_a_move_its_head_already_made_or_cant_take_is_refused` | `tests/test_project_moves.py::test_s108_3_a_move_the_heads_reader_wouldnt_count_is_refused` |
| `tests/test_moves.py::test_s108_11_without_the_apps_key_it_exits_2_and_writes_nothing` | `tests/test_forge_writer.py::test_s171_6_the_app_without_its_key_is_refused_before_any_call` |
| `tests/test_moves.py::test_s108_11_with_identity_none_it_exits_2_with_the_owners_choice` | `tests/test_relay_commands.py::test_s107_9_a_repo_whose_owner_lets_no_agent_write_is_refused_before_any_call` |
| `tests/test_moves.py::test_through_the_cli_focus_posts_the_relay_then_the_label` | `tests/test_project_moves.py::test_s108_2_a_move_posts_its_relay_and_moves_its_label` |
| `tests/test_moves.py::test_s108_12_a_failed_label_step_names_it_and_the_relays_url` | `tests/test_relay_commands.py::test_s171_3_the_last_write_that_fails_is_the_one_a_retry_makes` |
| `tests/test_moves.py::test_s108_12_through_the_cli_a_failed_label_exits_with_ghs_code` | `tests/test_relay_commands.py::test_s171_3_the_last_write_that_fails_is_the_one_a_retry_makes`; the exit is 2, one code for a failed write (spec 171 section 5) |
| `tests/test_moves.py::test_dry_run_names_the_label_it_would_create_as_its_own_step` | `tests/test_project_moves.py::test_1828_a_label_the_repo_lacks_is_made_before_the_one_relay` |
| `tests/test_moves.py::test_s108_14_the_skills_and_the_flow_name_the_moves` | `tests/test_project_moves.py::test_s108_14_the_skills_and_the_flow_name_the_moves` |
| `tests/test_read_facts.py::test_s131_6_project_and_opportunity_print_no_state_line_and_run_no_label_command` | `tests/test_read_facts.py::test_s131_6_a_move_prints_no_state_line_and_runs_no_label_command` |
| `tests/test_operations.py::test_s143_2_project_and_opportunity_moves_take_json` | `tests/test_project_moves.py::test_s108_2_a_move_posts_its_relay_and_moves_its_label` |
| `tests/test_operations.py::test_s143_5_a_failed_read_is_refused_as_failed` | `tests/test_relay_commands.py::test_s171_3_a_first_write_that_may_have_landed_says_so_and_a_retry_finds_it` |
| `tests/test_app_gh_relay_question.py::test_1947_a_relay_a_spec_108_command_composed_reads_no_question` | `tests/test_relay_commands.py::test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write` |
| `tests/test_s158_settle.py::test_s158_7_a_lifecycle_moves_done_names_its_item` | `tests/test_relay_commands.py::test_s171_5_the_caches_row_shows_the_writes_that_landed` |
| `tests/test_s158_settle.py::test_s158_7_the_row_goes_after_the_moves_writes_and_the_move_reads_nothing_after_them` | `tests/test_relay_commands.py::test_s171_5_the_caches_row_shows_the_writes_that_landed`, `tests/test_relay_commands.py::test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1828, a label the repo lacks stopped the move after its relay | `tests/test_project_moves.py::test_1828_a_label_the_repo_lacks_is_made_before_the_one_relay` |
| #2906, a move read the item's state again after its writes | `tests/test_relay_commands.py::test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write` |
| #2936, the writes that landed before a failure left the cache as it was | `tests/test_relay_commands.py::test_s171_5_the_caches_row_shows_the_writes_that_landed` |
