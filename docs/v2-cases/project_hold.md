# `project hold`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_moves.py::test_s108_2_hold_answering_the_idle_question_takes_its_label_off_too` | `tests/test_project_moves.py::test_s108_2_an_answer_to_the_idle_question_takes_its_label_off` |
| `tests/test_moves.py::test_s108_12_hold_dry_run_says_the_idle_questions_label_comes_off` | `tests/test_relay_commands.py::test_s171_4_a_dry_run_shows_the_comment_and_writes_nothing` |
| `tests/test_moves.py::test_a_label_that_cant_be_created_writes_no_relay` | `tests/test_project_moves.py::test_1828_a_label_that_cant_be_made_posts_no_relay_unless_a_concurrent_run_made_it` |
| `tests/test_moves.py::test_a_label_the_repo_has_in_another_case_is_not_created` | `tests/test_project_moves.py::test_1828_a_label_of_another_case_is_there_and_a_move_that_removes_one_makes_none` |
| `tests/test_moves.py::test_through_the_cli_hold_creates_the_missing_label_then_relays_once` | `tests/test_project_moves.py::test_1828_a_label_the_repo_lacks_is_made_before_the_one_relay` |
| `tests/test_moves.py::test_through_the_cli_a_failed_label_create_exits_2_and_posts_no_relay` | `tests/test_project_moves.py::test_1828_a_label_that_cant_be_made_posts_no_relay_unless_a_concurrent_run_made_it` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1828, a label the repo lacks stopped the move after its relay | `tests/test_project_moves.py::test_1828_a_label_the_repo_lacks_is_made_before_the_one_relay`, `tests/test_project_moves.py::test_1828_a_label_of_another_case_is_there_and_a_move_that_removes_one_makes_none` |
| #2906, a move read the item's state again after its writes | `tests/test_relay_commands.py::test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write` |
