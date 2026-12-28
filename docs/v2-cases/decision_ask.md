# `decision ask`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_s150_ask_decide.py::test_s150_1_a_question_on_an_issue_is_composed_and_labelled` | `tests/test_decision_ask.py::test_s150_1_a_question_is_posted_with_its_label` |
| `tests/test_s150_ask_decide.py::test_s150_1_the_recommended_option_is_listed_first_and_json_prints_one_object` | `tests/test_decision_ask.py::test_s150_1_a_question_is_posted_with_its_label` |
| `tests/test_s150_ask_decide.py::test_s150_1_the_skills_other_question_shapes_compose_from_flags` | `tests/test_decision_ask.py::test_s150_1_a_recheck_a_refused_relay_and_details_are_written`, `tests/test_decision_ask.py::test_s150_1_a_proposed_verdict_stands_for_the_question` |
| `tests/test_s150_ask_decide.py::test_s150_1_a_dry_run_prints_the_question_and_writes_nothing` | `tests/test_decision_ask.py::test_s158_23_the_cached_item_follows_each_write_and_no_dry_run`, `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote` |
| `tests/test_s150_ask_decide.py::test_s150_2_a_question_on_a_pull_request_names_the_head_and_ci_it_read` | `tests/test_decision_ask.py::test_s150_2_a_question_names_the_head_and_what_ran_there` |
| `tests/test_s150_ask_decide.py::test_s150_2_a_pull_request_with_checks_running_or_failed_refuses` | `tests/test_decision_ask.py::test_1028_checks_running_or_failed_come_before_a_question` |
| `tests/test_s150_ask_decide.py::test_s150_3_each_rule_refuses_before_any_write` | `tests/test_decision_ask.py::test_s150_3_each_rule_refuses_before_any_write` |
| `tests/test_s150_ask_decide.py::test_s150_3_independent_rules_are_reported_together` | `tests/test_decision_ask.py::test_s150_3_every_broken_rule_is_told_at_once` |
| `tests/test_s150_ask_decide.py::test_s150_3_an_argument_refusal_and_the_rules_are_reported_together` | `tests/test_decision_ask.py::test_s150_3_every_broken_rule_is_told_at_once` |
| `tests/test_s150_ask_decide.py::test_s150_3_an_option_carrying_the_recommended_mark_is_refused` | `tests/test_decision_ask.py::test_s150_3_each_rule_refuses_before_any_write` |
| `tests/test_s150_ask_decide.py::test_s150_3_a_repeat_of_an_answered_question_refuses_naming_it` | `tests/test_decision_ask.py::test_2737_a_repeat_of_an_answered_question_is_refused` |
| `tests/test_s150_ask_decide.py::test_s150_4_a_new_issue_carries_the_question_and_the_label` | `tests/test_decision_ask.py::test_s150_4_a_new_issue_holds_the_question_and_its_labels` |
| `tests/test_s150_ask_decide.py::test_s150_5_a_label_that_fails_after_the_question_names_it_as_written` | `tests/test_decision_ask.py::test_s171_3_a_run_whose_label_failed_is_finished_by_the_same_command` |
| `tests/test_s150_ask_decide.py::test_s150_11_mention_marker_too_long_and_leak_refuse_before_any_write` | `tests/test_decision_ask.py::test_s150_3_each_rule_refuses_before_any_write`, `tests/test_decision_ask.py::test_s150_11_a_leak_is_refused_naming_no_value`, `tests/test_decision_decide.py::test_s150_11_every_broken_rule_refuses_before_any_write`, `tests/test_triage_verdict.py::test_s150_10_every_broken_rule_refuses_before_any_write` |
| `tests/test_s150_ask_decide.py::test_s150_11_a_mention_in_a_code_span_passes` | `tests/test_decision_ask.py::test_s150_11_a_mention_in_a_code_span_passes` |
| `tests/test_s150_ask_decide.py::test_s160_8_each_writer_parses_back_to_the_keys_it_was_given` | `tests/test_decision_ask.py::test_s160_8_the_pair_reads_back_as_the_keys_given` |
| `tests/test_answered_question.py::test_2737_decision_ask_refuses_a_repeat_of_an_answered_question` | `tests/test_decision_ask.py::test_2737_a_repeat_of_an_answered_question_is_refused` |
| `tests/test_answered_question.py::test_2737_decision_ask_posts_a_question_the_gate_may_still_need` | `tests/test_decision_ask.py::test_2737_a_question_the_gate_may_still_need_is_posted` |
| `tests/test_2934_review_leftovers.py::test_an_operation_that_wrote_then_failed_drops_its_items_row` | `tests/test_decision_ask.py::test_s158_23_the_cached_item_follows_each_write_and_no_dry_run` |
| `tests/test_2934_review_leftovers.py::test_a_cache_that_doesnt_open_after_a_write_leaves_the_writes_result` | `tests/test_relay_commands.py::test_s171_5_a_cache_that_cant_be_written_changes_neither_result_nor_code` |
| `tests/test_s158_settle.py::test_s158_23_a_dry_run_touches_nothing_and_drops_no_row` | `tests/test_decision_ask.py::test_s158_23_the_cached_item_follows_each_write_and_no_dry_run` |
| `tests/test_read_facts.py::test_s117_5_the_zone_is_the_newest_trusted_questions` | struck: nothing has read a question's zone this way since #3048, and S-117-5 is dropped with its reader |
| `tests/test_s158_settle.py::test_s158_23_no_operation_deletes_a_row_itself[asking]` | struck: `tests/test_v2_imports.py` lets no operation import the store |
| `tests/test_s158_write_through.py::test_s158_33_an_operations_write_shows_on_the_next_read_with_no_read_of_github` | `tests/test_decision_ask.py::test_s158_33_the_cached_item_shows_a_write_with_no_read_after_it` |
| `tests/test_s158_settle.py::test_s158_23_an_unregistered_operation_is_refused_by_the_shared_path` | `tests/test_writers_follow.py::test_s158_23_every_command_that_writes_has_a_run_here`, which finds the commands that write by their modules |

## Lost fixes

| Fix | Held by |
|---|---|
| #1028, a question asked before the checks finished | `tests/test_decision_ask.py::test_1028_checks_running_or_failed_come_before_a_question` |
| #3693, a question asked before the checks started | `tests/test_decision_ask.py::test_3693_a_head_whose_checks_have_not_started_is_not_asked_about` |
| #1312, #1484, a question no reader counts | `tests/test_decision_ask.py::test_s150_1_the_answer_command_reads_it_as_the_open_question` |
| #2737, an answered question asked again | `tests/test_decision_ask.py::test_2737_a_repeat_of_an_answered_question_is_refused` |
| #2815, a skipped check counted green | `tests/test_decision_ask.py::test_s150_2_a_question_names_the_head_and_what_ran_there` |
| #2934, a login that isn't one | `tests/test_2934_review_leftovers.py::test_ask_to_takes_any_login_github_serves` |
| #2968, a cancelled run a newer one replaced held the question | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote` |
| #3204, the cache follows a write | `tests/test_decision_ask.py::test_s158_23_the_cached_item_follows_each_write_and_no_dry_run` |
| #3225, a question still open asked again, with a second email | `tests/test_decision_ask.py::test_3225_s171_30_a_question_still_open_is_not_asked_over` |
| #3309, a text that cites an option by the number it had before the move | `tests/test_decision_ask.py::test_3309_a_text_that_cites_an_option_by_number_needs_the_order_kept` |
