# `project stop`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_answer.py::test_s107_6_a_projects_answers_and_its_stop` | `tests/test_project_moves.py::test_s107_6_a_stop_gives_its_reason_to_intake` |
| `tests/test_answer.py::test_s107_6_a_stop_without_a_reason_and_a_closed_head_are_refused` | `tests/test_project_moves.py::test_s108_3_a_move_the_heads_reader_wouldnt_count_is_refused` |

## Lost fixes

| Fix | Held by |
|---|---|
| #3026, the reason was read from the relay's prose | `tests/test_project_moves.py::test_s107_6_a_stop_gives_its_reason_to_intake` |
| #2906, a move read the item's state again after its writes | `tests/test_relay_commands.py::test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write` |
