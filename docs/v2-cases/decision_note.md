# `decision note`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_decision_note.py::test_s144_1_through_the_cli_it_prints_the_url_alone` | `tests/test_relay_commands.py::test_s171_4_a_dry_run_shows_the_comment_and_writes_nothing`; the URL alone on a terminal is the runner's, `tests/test_decision_answer.py::test_s171_1_a_terminal_gets_the_comments_url` |
| `tests/test_decision_note.py::test_s144_2_dry_run_prints_the_comment_and_writes_nothing` | `tests/test_relay_commands.py::test_s171_4_a_dry_run_shows_the_comment_and_writes_nothing` |
| `tests/test_operations.py::test_s143_4_decision_note_and_veto_report_both_too` | `tests/test_decision_note.py::test_s144_2_an_open_question_is_answered_with_decision_answer` |
| `tests/test_operations.py::test_s143_2_note_and_veto_json_print_one_result` | `tests/test_decision_note.py::test_s144_1_a_note_posts_its_marker_by_choice_and_until_and_moves_no_label` |
| `tests/test_operations.py::test_s143_2_a_dry_run_json_carries_the_lines` | `tests/test_relay_commands.py::test_s171_4_a_dry_run_shows_the_comment_and_writes_nothing` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1958, a choice on an item with no question was relayed as an answer | `tests/test_decision_note.py::test_s144_5_a_relay_on_an_item_with_no_question_is_refused_once_naming_decision_note` |
| #3226, one decision recorded twice | `tests/test_decision_note.py::test_3226_a_note_that_repeats_the_newest_record_posts_nothing`, `tests/test_decision_note.py::test_3226_a_note_that_says_something_else_is_a_new_one` |
| #2960, a legacy text read as a note | `tests/test_decision_note.py::test_2960_a_legacy_note_reads_nothing` |
| #2936, the writes that landed before a failure left the cache as it was | `tests/test_relay_commands.py::test_s171_5_the_caches_row_shows_the_writes_that_landed` |
