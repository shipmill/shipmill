# `readings record`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_s160_reading_once.py::test_s160_10_record_writes_one_read_pair_and_its_visible_line_into_the_readings_comment` | `tests/test_s160_reading_once.py::test_s160_10_record_writes_one_read_pair_and_its_visible_line_into_the_readings_comment` |
| `tests/test_s160_reading_once.py::test_s160_10_record_replaces_the_line_of_the_same_text_and_keeps_the_others` | `tests/test_s160_reading_once.py::test_s160_10_record_replaces_the_line_of_the_same_text_and_keeps_the_others` |
| `tests/test_s160_reading_once.py::test_s160_10_record_drops_the_lines_of_texts_that_are_gone` | `tests/test_s160_reading_once.py::test_s160_10_record_drops_the_lines_of_texts_that_are_gone` |
| `tests/test_s160_reading_once.py::test_s160_10_record_refuses_a_key_the_registry_does_not_allow_for_read` | `tests/test_s160_reading_once.py::test_s160_10_record_refuses_a_key_the_registry_does_not_allow_for_read` |
| `tests/test_s160_reading_once.py::test_s160_10_record_refuses_a_text_that_is_not_there_or_is_shipmills_own_or_was_edited_since` | `tests/test_s160_reading_once.py::test_s160_10_record_refuses_a_text_that_is_not_there_or_is_shipmills_own_or_was_edited_since` |
| `tests/test_s160_reading_once.py::test_s160_10_a_dry_run_prints_the_comment_and_writes_nothing` | `tests/test_s160_reading_once.py::test_s160_10_a_dry_run_prints_the_comment_and_writes_nothing` |
| `tests/test_s160_reading_once.py::test_s160_10_a_readings_list_past_a_comment_continues_in_the_next` | `tests/test_s160_reading_once.py::test_s160_10_a_readings_list_past_a_comment_continues_in_the_next` |
| `tests/test_s160_reading_once.py::test_s160_15_a_second_reading_replaces_the_first_and_the_rule_follows_it` | `tests/test_s160_reading_once.py::test_s160_15_a_second_reading_replaces_the_first_and_the_rule_follows_it` |
| `tests/test_s160_reading_once.py::test_s160_10_record_settles_the_items_cache_row_through_the_shared_path` | `tests/test_readings_commands.py::test_s171_5_the_items_cache_row_follows_the_write_and_a_dry_run_leaves_it` |
| `tests/test_s158_settle.py::test_s158_23_each_operations_run_deletes_the_rows_of_the_items_it_touched` | `tests/test_readings_commands.py::test_s171_5_the_items_cache_row_follows_the_write_and_a_dry_run_leaves_it` for its `readings record` row |
| `tests/test_s160_writer_guard.py::test_s160_3_readings_records_own_comments_pass_on_create_and_on_their_patch` | `tests/test_readings_commands.py::test_s171_3_a_write_that_fails_after_another_is_named_and_a_rerun_finishes`, `tests/test_readings_commands.py::test_s171_23_record_posts_the_reading_and_show_prints_it`, `tests/test_s160_writer_guard.py::test_s160_3_a_readings_comment_written_or_changed_by_hand_is_refused` |

## Lost fixes

| Fix | Held by |
|---|---|
| #2966, a write that failed after another landed left no trace of the first | `tests/test_readings_commands.py::test_s171_3_a_write_that_fails_after_another_is_named_and_a_rerun_finishes` |
| #3004, a `readings` or `read` pair written by hand | `tests/test_s160_writer_guard.py::test_s160_3_a_readings_comment_written_or_changed_by_hand_is_refused` |
| #3204, the cache follows shipmill's own write | `tests/test_readings_commands.py::test_s171_5_the_items_cache_row_follows_the_write_and_a_dry_run_leaves_it` |
| #3015, an outsider's readings comment counted in the hold rules | `tests/test_s160_status_holds.py::test_3015_an_outsiders_readings_comment_holds_nothing_and_undoes_no_reading`, `tests/test_readings_commands.py::test_s171_23_an_outsiders_readings_comment_is_neither_shown_nor_edited` |
