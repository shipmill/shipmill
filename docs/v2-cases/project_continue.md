# `project continue`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_answer.py::test_s107_6_a_projects_answers_and_its_stop` | `tests/test_project_moves.py::test_s108_2_a_move_posts_its_relay_and_moves_its_label` |
| `tests/test_answer.py::test_s107_6_a_project_answer_on_its_idle_question_takes_the_label_off` | `tests/test_project_moves.py::test_s108_2_an_answer_to_the_idle_question_takes_its_label_off` |
| `tests/test_answer.py::test_s107_6_a_stale_needs_decision_label_with_no_open_question_doesnt_block_the_answer` | `tests/test_project_moves.py::test_s108_2_an_answer_to_the_idle_question_takes_its_label_off` |
| `tests/test_s160_relay_markers.py::test_s160_31_a_project_answer_is_one_relay_marker` | `tests/test_project_moves.py::test_s108_2_a_move_posts_its_relay_and_moves_its_label` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1790, a stale `needs-decision` label with no question open blocked the answer | `tests/test_project_moves.py::test_s108_2_an_answer_to_the_idle_question_takes_its_label_off` |
| #2906, a move read the item's state again after its writes | `tests/test_relay_commands.py::test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write` |

## Changed cases

| Given | Before | Now | Test |
|---|---|---|---|
| `project continue` a second time, with no question asked in between | A second relay, whose comment restarted the head's idle clock | `already`, and nothing is written, so the clock runs on from the first (S-171-3) | `tests/test_project_moves.py::test_s171_3_changed_a_second_continue_posts_nothing` |
