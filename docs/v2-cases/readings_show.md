# `readings show`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_s160_reading_once.py::test_s160_16_show_prints_each_owed_text_with_its_keys_or_unread_and_json_carries_the_same` | `tests/test_s160_reading_once.py::test_s160_16_each_owed_text_comes_with_its_keys_or_none`, `tests/test_readings_commands.py::test_s160_16_a_terminal_gets_a_line_per_text_and_the_comments_url`, `tests/test_readings_commands.py::test_s171_23_record_posts_the_reading_and_show_prints_it` |
| `tests/test_s160_reading_once.py::test_s160_11_an_outsiders_another_bots_and_shipmills_own_texts_are_owed_nothing` | `tests/test_s160_reading_once.py::test_s160_11_an_outsiders_another_bots_and_shipmills_own_texts_are_owed_nothing` |
| `tests/test_s160_reading_once.py::test_s160_11_an_outsiders_readings_comment_where_no_app_is_set_binds_nothing` | `tests/test_s160_reading_once.py::test_s160_11_an_outsiders_readings_comment_where_no_app_is_set_binds_nothing` |
| `tests/test_s160_reading_once.py::test_s160_11_an_untrusted_assignees_comment_after_the_hand_off_is_owed_a_reading` | `tests/test_s160_reading_once.py::test_s160_11_an_untrusted_assignees_comment_after_the_hand_off_is_owed_a_reading` |
| `tests/test_s160_reading_once.py::test_s160_11_an_untrusted_assignees_reading_counts_for_done_alone` | `tests/test_s160_reading_once.py::test_s160_11_an_untrusted_assignees_reading_counts_for_done_alone` |
| `tests/test_s160_reading_once.py::test_s160_16_a_text_read_from_github_keeps_its_author_association_and_times` | `tests/test_s160_reading_once.py::test_s160_16_a_text_read_from_github_keeps_its_author_association_and_times` |

## Lost fixes

| Fix | Held by |
|---|---|
| #3036, an outside assignee's report after the hand-off was owed no reading | `tests/test_s160_reading_once.py::test_s160_11_an_untrusted_assignees_comment_after_the_hand_off_is_owed_a_reading` |
| #3521, a page of comments with no cursor read the first page again | `tests/test_readings_commands.py::test_every_page_of_the_comments_is_read_and_a_page_with_no_cursor_is_refused` |
