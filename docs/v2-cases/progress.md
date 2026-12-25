# `progress`

`shipmill gh issue|pr comment <n> --status` runs the same operation, so its cases are here too

## Cases

| Old test | Held by |
|---|---|
| `tests/test_progress_wait.py::test_s147_1_three_progress_calls_run_one_create_then_two_edits` | `tests/test_progress.py::test_s171_24_both_commands_write_one_status_comment` |
| `tests/test_progress_wait.py::test_s147_1_a_dry_run_reads_the_comments_and_writes_nothing` | `tests/test_progress.py::test_s147_1_a_dry_run_shows_the_comment_and_writes_nothing` |
| `tests/test_progress_wait.py::test_s147_1_a_dry_run_finds_the_status_comment_by_the_rest_login` | `tests/test_progress.py::test_s147_1_a_dry_run_shows_the_comment_and_writes_nothing` |
| `tests/test_progress_wait.py::test_s147_2_mention_and_marker_refuse_together_with_nothing_written` | `tests/test_progress.py::test_s147_2_every_broken_rule_is_in_one_refusal_before_any_read` |
| `tests/test_progress_wait.py::test_s147_2_each_text_rule_refuses_before_any_write` | `tests/test_progress.py::test_s147_2_a_text_that_cant_be_written_is_refused` |
| `tests/test_progress_wait.py::test_s147_2_a_leak_refuses_naming_its_kind_and_never_the_term` | `tests/test_progress.py::test_s147_2_a_leak_names_its_kind_and_never_the_term` |
| `tests/test_progress_wait.py::test_s147_2_a_dry_run_runs_the_leak_check_too` | `tests/test_progress.py::test_s147_2_a_leak_names_its_kind_and_never_the_term` |
| `tests/test_progress_wait.py::test_s147_2_comments_that_cant_be_read_refuse_as_failed` | `tests/test_progress.py::test_s147_2_an_item_that_cant_be_read_is_refused_with_no_write` |
| `tests/test_progress_wait.py::test_s147_3_the_status_flag_writes_through_the_same_operation_and_refuses_with_codes` | `tests/test_progress.py::test_s171_24_both_commands_write_one_status_comment`, `tests/test_progress.py::test_s090_4_status_is_refused_with_no_write` |
| `tests/test_progress.py::test_s161_39_the_list_is_read_live_not_from_the_cache` | `tests/test_progress.py::test_s161_39_the_list_is_read_live_not_from_the_cache` |
| `tests/test_s161_live_at_write.py::test_s161_39_with_none_open_the_body_is_written_as_given` | `tests/test_progress.py::test_s161_39_with_nothing_open_the_text_stands_alone` |
| `tests/test_s161_live_at_write.py::test_s161_39_without_holds_progress_reads_nothing` | `tests/test_progress.py::test_s161_39_without_holds_no_graph_is_read` |
| `tests/test_s161_live_at_write.py::test_s161_39_the_list_names_an_unread_node_and_escapes_its_text` | `tests/test_progress.py::test_s161_39_an_unread_item_is_listed_with_why_on_one_line` |
| `tests/test_status_comment.py::test_s090_1_three_status_writes_run_one_create_then_two_edits` | `tests/test_progress.py::test_s171_24_both_commands_write_one_status_comment` |
| `tests/test_status_comment.py::test_s090_1_status_never_reaches_gh_and_reads_every_page` | `tests/test_progress.py::test_s090_3_the_writers_oldest_status_comment_is_edited` |
| `tests/test_status_comment.py::test_s090_1_a_url_names_the_item_and_its_repo` | `tests/test_progress.py::test_s090_1_a_url_names_the_item_and_an_app_key_and_as_host_reach_the_writer` |
| `tests/test_status_comment.py::test_s090_1_a_status_without_the_flag_still_posts_a_new_comment` | `tests/test_progress.py::test_s090_4_without_a_status_write_gh_gets_its_arguments_as_given` |
| `tests/test_status_comment.py::test_s090_2_the_body_is_the_marker_the_time_the_text_and_the_agent_marker` | `tests/test_progress.py::test_s171_24_both_commands_write_one_status_comment` |
| `tests/test_status_comment.py::test_s090_2_after_any_number_of_edits_one_updated_line_and_one_agent_marker` | `tests/test_progress.py::test_s171_24_both_commands_write_one_status_comment` |
| `tests/test_status_comment.py::test_s090_3_the_oldest_of_the_writers_own_is_edited_past_the_first_100` | `tests/test_progress.py::test_s090_3_the_writers_oldest_status_comment_is_edited` |
| `tests/test_status_comment.py::test_s090_3_a_marker_comment_not_the_writers_own_is_never_edited` | `tests/test_progress.py::test_s090_3_the_writers_oldest_status_comment_is_edited` |
| `tests/test_status_comment.py::test_s090_3_the_author_is_matched_whatever_its_case` | `tests/test_progress.py::test_s090_3_the_writers_oldest_status_comment_is_edited` |
| `tests/test_status_comment.py::test_s090_3_as_the_host_its_login_writes_and_finds_the_comment` | `tests/test_progress.py::test_s171_24_both_commands_write_one_status_comment` |
| `tests/test_status_comment.py::test_s090_3_with_as_host_the_hosts_login_writes` | `tests/test_progress.py::test_s090_1_a_url_names_the_item_and_an_app_key_and_as_host_reach_the_writer` |
| `tests/test_status_comment.py::test_s090_4_status_exits_2_with_no_write` | `tests/test_progress.py::test_s090_4_status_is_refused_with_no_write` |
| `tests/test_status_comment.py::test_s090_4_the_bare_login_is_named_and_refused_before_any_token` | `tests/test_progress.py::test_s147_2_every_broken_rule_is_in_one_refusal_before_any_read` |
| `tests/test_status_comment.py::test_s090_4_a_bare_mention_outside_a_code_span` | `tests/test_progress.py::test_s090_4_a_bare_mention_is_one_github_emails` |
| `tests/test_status_comment.py::test_s090_4_comments_that_cant_be_read_refuse_the_write` | `tests/test_progress.py::test_s147_2_an_item_that_cant_be_read_is_refused_with_no_write` |
| `tests/test_status_comment.py::test_s090_4_a_comments_read_that_isnt_comments_refuses` | struck: `forge.item_hub` reads every write command's thread, and its own tests hold what it refuses |
| `tests/test_status_comment.py::test_s090_4_a_host_login_that_cant_be_read_refuses` | struck: `forge.item_hub` reads the login of every write command |
| `tests/test_2934_review_leftovers.py::test_the_hosts_status_login_may_be_any_login_github_serves` | struck: `forge.item_hub` reads the login of every write command |
| `tests/test_status_comment.py::test_s090_4_with_product_it_is_refused` | `tests/test_progress.py::test_s090_4_status_is_refused_with_no_write` |
| `tests/test_status_comment.py::test_s090_4_with_help_gh_prints_its_help_and_writes_no_status` | `tests/test_progress.py::test_s090_4_without_a_status_write_gh_gets_its_arguments_as_given` |
| `tests/test_status_comment.py::test_s090_5_a_private_term_in_the_text_refuses_the_write` | `tests/test_progress.py::test_s147_2_a_leak_names_its_kind_and_never_the_term` |
| `tests/test_status_comment.py::test_s090_5_a_token_in_the_text_refuses_the_write_as_the_host` | `tests/test_progress.py::test_s147_2_a_leak_names_its_kind_and_never_the_term` |
| `tests/test_status_comment.py::test_s090_5_a_whole_body_over_the_limit_refuses_the_write` | `tests/test_progress.py::test_s147_2_a_text_that_cant_be_written_is_refused` |
| `tests/test_progress.py::test_s158_23_the_status_route_brings_the_cache_up_to_its_write` | `tests/test_progress.py::test_s158_23_the_status_route_brings_the_cache_up_to_its_write` |
| `tests/test_s158_settle.py::test_s158_23_each_operations_run_deletes_the_rows_of_the_items_it_touched` | `tests/test_progress.py::test_s158_23_the_status_route_brings_the_cache_up_to_its_write` for its `progress` row |
| `tests/test_s160_status_holds.py::test_s1_a_legacy_status_comment_is_not_found_so_the_next_write_creates_one` | `tests/test_progress.py::test_s1_a_legacy_status_comment_is_not_found_so_one_is_created` |
| `tests/test_s160_status_holds.py::test_s160_3_a_status_text_holding_a_status_pair_is_refused` | `tests/test_progress.py::test_s147_2_every_broken_rule_is_in_one_refusal_before_any_read` |
| `tests/test_s160_writer_guard.py::test_s160_3_status_creates_then_patches_its_comment_through_the_guard` | `tests/test_progress.py::test_s171_24_both_commands_write_one_status_comment` |
| `tests/test_s160_writer_guard.py::test_s160_3_a_status_text_holding_a_hand_pair_is_refused` | `tests/test_progress.py::test_s160_3_a_pair_its_own_command_writes_is_refused_and_the_words_alone_pass` |
| `tests/test_s160_writer_guard.py::test_s160_3_the_status_route_passes_its_grammar_pair_on_create_and_patch` | struck: the operation writes the pair itself, so no guard reads it |
| `tests/test_app_gh_relay_question.py::test_1947_a_status_comment_is_no_relay` | `tests/test_progress.py::test_s160_3_a_pair_its_own_command_writes_is_refused_and_the_words_alone_pass` |
| `tests/test_s158_write_through.py::test_s158_33_a_progress_comment_shows_on_the_next_read_with_no_request` | `tests/test_progress.py::test_s158_33_the_cached_item_shows_the_comment_created_then_edited` |
| `tests/test_s158_write_through.py::test_s158_34_a_progress_write_whose_answer_cant_be_read_drops_the_row` | `tests/test_progress.py::test_s158_34_a_write_whose_answer_cant_be_read_drops_the_row` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1947, a status comment read as a relay | `tests/test_progress.py::test_s160_3_a_pair_its_own_command_writes_is_refused_and_the_words_alone_pass` |
| #2934, a login GitHub serves that the mention rule missed | `tests/test_2934_review_leftovers.py::test_a_bare_mention_of_any_login_github_serves_is_caught` |
| #3014, a legacy status line read as the status comment | `tests/test_progress.py::test_s1_a_legacy_status_comment_is_not_found_so_one_is_created` |
| #3196, the holds read from the cache | `tests/test_progress.py::test_s161_39_the_list_is_read_live_not_from_the_cache` |
| #3204, the write left the item's cached row as it was | `tests/test_progress.py::test_s158_23_the_status_route_brings_the_cache_up_to_its_write` |
