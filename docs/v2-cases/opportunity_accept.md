# `opportunity accept`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_answer.py::test_s107_7_an_accepted_opportunitys_goal` | `tests/test_opportunity_moves.py::test_s108_7_accept_names_the_goal_and_labels_it_planned` |
| `tests/test_answer.py::test_s107_7_an_opportunity_its_reader_wouldnt_count_is_refused` | `tests/test_opportunity_moves.py::test_s108_8_a_move_its_reader_wouldnt_count_is_refused` |
| `tests/test_moves.py::test_s108_7_accept_posts_the_relay_then_labels_it_planned` | `tests/test_opportunity_moves.py::test_s108_7_accept_names_the_goal_and_labels_it_planned` |
| `tests/test_moves.py::test_s108_7_accept_on_an_opportunity_planned_already_is_spec_107s_relay_alone` | `tests/test_opportunity_moves.py::test_s108_7_accept_on_a_planned_one_names_its_goal_alone` |
| `tests/test_moves.py::test_s108_8_an_accept_its_reader_wouldnt_count_is_refused` | `tests/test_opportunity_moves.py::test_s108_8_a_move_its_reader_wouldnt_count_is_refused` |
| `tests/test_moves.py::test_s108_8_an_accept_with_no_goal_is_refused` | `tests/test_opportunity_moves.py::test_s108_8_a_move_its_reader_wouldnt_count_is_refused` |
| `tests/test_moves.py::test_s108_11_an_opportunity_move_by_someone_else_is_refused` | `tests/test_relay_commands.py::test_s171_2_only_a_maintainers_words_on_one_line_are_recorded` |
| `tests/test_moves.py::test_an_accept_creates_planned_when_the_repo_lacks_it` | `tests/test_project_moves.py::test_1828_a_label_the_repo_lacks_is_made_before_the_one_relay`, the one step both kinds of move share |
| `tests/test_moves.py::test_s108_15_an_opportunity_move_prints_what_it_wrote_and_reads_no_state` | `tests/test_relay_commands.py::test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write` |
| `tests/test_moves.py::test_s108_15_spec_107s_answer_prints_its_url_alone` | `tests/test_read_facts.py::test_s131_6_a_move_prints_no_state_line_and_runs_no_label_command` |
| `tests/test_moves_accept_measure.py::test_s107_7_accept_naming_a_standing_measure_writes_the_relay_intake_reads` | `tests/test_opportunity_moves.py::test_s108_7_accept_names_the_goal_and_labels_it_planned` |
| `tests/test_moves_accept_measure.py::test_s108_8_accept_naming_a_standing_measure_posts_and_labels_it_planned` | `tests/test_opportunity_moves.py::test_s108_7_accept_names_the_goal_and_labels_it_planned` |
| `tests/test_moves_accept_measure.py::test_s108_8_a_met_dropped_no_kind_or_unknown_goal_still_exits_2` | `tests/test_opportunity_moves.py::test_s108_8_a_move_its_reader_wouldnt_count_is_refused` |
| `tests/test_moves_accept_measure.py::test_2404_the_open_goals_of_s107_7_still_leave_a_measure_out` | struck: it tested the goals `decision answer` was handed and never read, a function that is gone |
| `tests/test_s160_relay_markers.py::test_s160_31_an_opportunity_accept_is_one_relay_marker` | `tests/test_opportunity_moves.py::test_s108_7_accept_names_the_goal_and_labels_it_planned` |
| `tests/test_operations.py::test_s143_2_project_and_opportunity_moves_take_json` | `tests/test_opportunity_moves.py::test_s108_7_accept_names_the_goal_and_labels_it_planned` |

## Lost fixes

| Fix | Held by |
|---|---|
| #2404, a standing measure was refused as no open goal | `tests/test_opportunity_moves.py::test_s108_7_accept_names_the_goal_and_labels_it_planned` |
| #1828, a label the repo lacks stopped the move after its relay | `tests/test_project_moves.py::test_1828_a_label_the_repo_lacks_is_made_before_the_one_relay`, the one step both kinds of move share |
| #2906, a move read the item's state again after its writes | `tests/test_relay_commands.py::test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write` |
