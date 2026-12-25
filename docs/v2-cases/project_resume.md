# `project resume`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_moves.py::test_s108_4_resume_with_a_slot_free_starts_the_head` | `tests/test_project_moves.py::test_s108_4_resume_with_a_slot_free_starts_the_head` |
| `tests/test_moves.py::test_s108_4_a_move_its_head_already_made_or_cant_take_is_refused` | `tests/test_project_moves.py::test_s108_3_a_move_the_heads_reader_wouldnt_count_is_refused` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1815, a head with no open check issue was resumed to read idle | `tests/test_project_moves.py::test_s108_3_a_move_the_heads_reader_wouldnt_count_is_refused` |
| #2906, a move read the item's state again after its writes | `tests/test_relay_commands.py::test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write` |
