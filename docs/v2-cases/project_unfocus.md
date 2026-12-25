# `project unfocus`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_moves.py::test_s108_2_each_move_posts_its_relay_and_moves_its_label` | `tests/test_project_moves.py::test_s108_2_a_move_posts_its_relay_and_moves_its_label` |
| `tests/test_moves.py::test_a_removing_move_creates_no_label` | `tests/test_project_moves.py::test_1828_a_label_of_another_case_is_there_and_a_move_that_removes_one_makes_none` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1828, a move that takes a label off made it first | `tests/test_project_moves.py::test_1828_a_label_of_another_case_is_there_and_a_move_that_removes_one_makes_none` |
| #2906, a move read the item's state again after its writes | `tests/test_relay_commands.py::test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write` |
