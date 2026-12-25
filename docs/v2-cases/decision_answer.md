# `decision answer`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_answer.py::test_s107_1_an_option_posts_the_relay_takes_the_label_off_and_prints_the_url` | `tests/test_decision_answer.py::test_s171_1_an_option_posts_the_relay_takes_the_label_off_and_prints_one_flat_object`, `tests/test_decision_answer.py::test_s171_1_a_terminal_gets_the_comments_url` |
| `tests/test_answer.py::test_s107_2_the_relay_is_counted_by_every_reader` | `tests/test_decision_answer.py::test_s107_2_every_reader_counts_the_relay` |
| `tests/test_answer.py::test_s107_3_an_answer_no_question_counts_is_refused` | `tests/test_decision_answer.py::test_s107_3_an_answer_no_reader_counts_is_refused`; its rows on a plan and a project, `tests/test_goal_plan_answer.py::test_s107_5_an_answer_the_plans_reader_wouldnt_count_is_refused` and `tests/test_project_moves.py::test_s108_3_a_move_the_heads_reader_wouldnt_count_is_refused` |
| `tests/test_answer.py::test_s107_3_decision_answer_with_no_question_names_goal_plan_answer_on_a_plan` | `tests/test_decision_answer.py::test_s107_3_an_item_with_no_question_names_the_command_that_fits` |
| `tests/test_answer.py::test_s107_3_a_legacy_question_is_named_and_asked_again_not_noted` | `tests/test_decision_answer.py::test_s107_3_a_legacy_question_is_asked_again_and_a_persons_own_is_none` |
| `tests/test_answer.py::test_s107_3_a_persons_or_a_grammar_text_is_no_legacy_text` | `tests/test_decision_answer.py::test_s107_3_a_legacy_question_is_asked_again_and_a_persons_own_is_none` |
| `tests/test_answer_basis.py::test_1920_dry_run_prints_basis_round_right_after_the_answer_line` | `tests/test_relay_commands.py::test_s171_4_a_dry_run_shows_the_comment_and_writes_nothing` |
| `tests/test_answer_basis.py::test_1920_the_relay_marker_carries_the_basis_and_every_reader_counts_the_relay` | `tests/test_decision_answer.py::test_s107_2_every_reader_counts_the_relay` |
| `tests/test_answer_basis.py::test_1920_without_basis_the_relay_carries_none` | `tests/test_decision_answer.py::test_s107_2_every_reader_counts_the_relay` |
| `tests/test_answer_basis.py::test_1920_basis_on_a_plan_project_or_opportunity_answer_is_refused` | struck: `Basis` is a field of a question's answer alone, so no other answer can carry one |
| `tests/test_answer_basis.py::test_1920_a_basis_that_isnt_one_of_the_three_is_refused` | `tests/test_decision_answer.py::test_s107_3_an_answer_no_reader_counts_is_refused` |
| `tests/test_answer_basis.py::test_1920_the_cli_dry_run_with_basis_round_prints_the_basis_line` | `tests/test_relay_commands.py::test_s171_4_a_dry_run_shows_the_comment_and_writes_nothing` |
| `tests/test_answer_basis.py::test_1920_a_bad_basis_or_one_on_goal_plan_exits_2_before_any_read` | `tests/test_decision_answer.py::test_s107_3_an_answer_no_reader_counts_is_refused` |
| `tests/test_answered_question.py::test_2737_decision_answer_answers_a_question_without_the_label` | `tests/test_decision_answer.py::test_2737_the_relay_names_the_newest_question_that_stands_whatever_the_label` |
| `tests/test_answered_question.py::test_2737_decision_answer_skips_a_withdrawn_question` | `tests/test_decision_answer.py::test_2737_the_relay_names_the_newest_question_that_stands_whatever_the_label` |
| `tests/test_answered_question.py::test_2737_decision_answer_refuses_only_when_no_question_is_open` | `tests/test_decision_answer.py::test_s107_3_a_settled_question_is_no_open_one` |
| `tests/test_relay_names_question.py::test_2625_decision_answer_names_the_question_it_answers` | `tests/test_decision_answer.py::test_2737_the_relay_names_the_newest_question_that_stands_whatever_the_label` |
| `tests/test_relay_names_question.py::test_2625_decision_answer_without_the_questions_id_writes_no_line` | struck: REST gives every comment its id, so a question read has one |
| `tests/test_operations.py::test_s143_4_decision_answer_reports_every_independent_rule_at_once` | `tests/test_decision_answer.py::test_s171_2_every_broken_rule_is_in_one_refusal` |
| `tests/test_operations.py::test_s143_2_decision_answer_json_prints_one_result` | `tests/test_decision_answer.py::test_s171_1_an_option_posts_the_relay_takes_the_label_off_and_prints_one_flat_object` |
| `tests/test_operations.py::test_s143_3_decision_answer_raises_written_when_the_label_stays` | `tests/test_relay_commands.py::test_s171_3_a_label_that_fails_names_the_comment_and_a_retry_finishes` |
| `tests/test_read_facts.py::test_s131_6_decision_answer_prints_no_state_line_and_runs_no_label_command` | `tests/test_read_facts.py::test_s131_6_a_move_prints_no_state_line_and_runs_no_label_command`; with `[agents] state_labels` set, true or false, it now expects the refusal that names the key, and nothing written (D-220 (2), spec 171 choice 4) |
| `tests/test_s158_settle.py::test_s158_23_each_operations_run_deletes_the_rows_of_the_items_it_touched` | `tests/test_relay_commands.py::test_s171_5_the_caches_row_shows_the_writes_that_landed` for its `decision answer` row |

## Lost fixes

| Fix | Held by |
|---|---|
| #1850, a plan with no question was sent to `decision note` | `tests/test_decision_answer.py::test_s107_3_an_item_with_no_question_names_the_command_that_fits` |
| #1920, the relay's basis | `tests/test_decision_answer.py::test_s107_2_every_reader_counts_the_relay` |
| #1958, an answer on an item with no question | `tests/test_decision_answer.py::test_s107_3_an_item_with_no_question_names_the_command_that_fits` |
| #2625, a relay that names another question than the open one | `tests/test_decision_answer.py::test_2737_the_relay_names_the_newest_question_that_stands_whatever_the_label` |
| #2737, a withdrawn question read as open, and an answered one asked again | `tests/test_decision_answer.py::test_s107_3_a_settled_question_is_no_open_one` |
| #3033, a typed reply that nothing read answered a question | `tests/test_decision_answer.py::test_2737_the_relay_names_the_newest_question_that_stands_whatever_the_label` |
| #3054, a legacy question read as none | `tests/test_decision_answer.py::test_s107_3_a_legacy_question_is_asked_again_and_a_persons_own_is_none` |
| #2936, the writes that landed before a failure left the cache as it was | `tests/test_relay_commands.py::test_s171_5_the_caches_row_shows_the_writes_that_landed` |
| #3226, one decision recorded twice | `tests/test_decision_answer.py::test_3226_the_same_answer_again_posts_nothing_and_another_is_refused` |

## Changed cases

| Given | Before | Now | Test |
|---|---|---|---|
| A question that asks again, at the same head, what the maintainer answered with the recommended option | Open: only what came after it was read | Settled by that answer (D-182), so `NO_OPEN_QUESTION` | `tests/test_decision_answer.py::test_2737_a_question_asked_again_at_the_same_head_is_settled_by_a_recommended_answer` |
| The same question at another head | Open | Open, as the merge gate holds it | `tests/test_decision_answer.py::test_2737_a_question_asked_again_at_another_head_takes_an_answer` |
| A relay after the question that names no maintainer or another question | Settled the question | Leaves it open (S-171-46) | `tests/test_decision_answer.py::test_2737_the_relay_names_the_newest_question_that_stands_whatever_the_label` |
