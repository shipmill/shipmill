# `goal-plan answer`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_answer.py::test_s107_3_an_answer_on_several_lines_is_refused` | `tests/test_goal_plan_answer.py::test_s107_5_an_answer_the_plans_reader_wouldnt_count_is_refused` |
| `tests/test_answer.py::test_s107_4_a_plans_answers_read_as_intake_reads_them` | `tests/test_goal_plan_answer.py::test_s107_4_an_answer_is_one_marker_that_intake_reads` |
| `tests/test_answer.py::test_2960_a_decided_or_withdrawn_comment_by_the_host_is_no_plan_answer` | `tests/test_goal_plan_answer.py::test_2960_a_decided_or_withdrawn_comment_by_the_host_is_no_plan_answer` |
| `tests/test_answer.py::test_s107_4_a_held_plan_reads_held_with_its_wake_condition_in_status_item` | `tests/test_goal_plan_answer.py::test_s107_4_a_held_plan_reads_held_with_its_wake_condition` |
| `tests/test_answer.py::test_s107_5_a_plan_answer_its_reader_wouldnt_count_is_refused` | `tests/test_goal_plan_answer.py::test_s107_5_an_answer_the_plans_reader_wouldnt_count_is_refused` |
| `tests/test_answer.py::test_s107_8_a_wrong_maintainer_kind_or_flag_is_refused` | `tests/test_relay_commands.py::test_s171_2_only_a_maintainers_words_on_one_line_are_recorded`, `tests/test_goal_plan_answer.py::test_s107_5_an_answer_the_plans_reader_wouldnt_count_is_refused` |
| `tests/test_answer.py::test_s107_9_without_the_apps_key_it_exits_2_and_writes_nothing` | `tests/test_forge_writer.py::test_s171_6_the_app_without_its_key_is_refused_before_any_call` |
| `tests/test_answer.py::test_s107_9_with_identity_none_it_exits_2_with_the_owners_choice` | `tests/test_relay_commands.py::test_s107_9_a_repo_whose_owner_lets_no_agent_write_is_refused_before_any_call` |
| `tests/test_answer.py::test_s107_10_dry_run_prints_the_comment_and_the_label_step_and_writes_nothing` | `tests/test_relay_commands.py::test_s171_4_a_dry_run_shows_the_comment_and_writes_nothing` |
| `tests/test_answer.py::test_s107_11_the_protocols_name_the_command` | `tests/test_goal_plan_answer.py::test_s107_11_the_protocols_name_the_command` |
| `tests/test_s160_relay_markers.py::test_s160_31_a_plans_answer_is_one_relay_marker_intake_reads_as_before` | `tests/test_goal_plan_answer.py::test_s107_4_an_answer_is_one_marker_that_intake_reads` |
| `tests/test_s160_6_plan_pairs.py::test_s160_6_goal_plan_answer_accepts_no_pair_a_person_typed` | `tests/test_goal_plan_answer.py::test_3067_a_plan_pair_a_person_typed_is_no_plan_to_accept` |
| `tests/test_intake_plans_in_package.py::test_s148_6_answer_imports_the_package_module_and_loads_no_file` | struck: the module `answer.py` is gone, and `tests/test_v2_imports.py` holds what an operation imports |
| `tests/test_operations.py::test_s143_6_each_relay_refusal_carries_its_code` | `tests/test_goal_plan_answer.py::test_s107_5_an_answer_the_plans_reader_wouldnt_count_is_refused`, `tests/test_project_moves.py::test_s108_3_a_move_the_heads_reader_wouldnt_count_is_refused`, `tests/test_opportunity_moves.py::test_s108_8_a_move_its_reader_wouldnt_count_is_refused` |
| `tests/test_read_facts.py::test_s131_6_goal_plan_answer_prints_no_state_line_and_runs_no_label_command` | `tests/test_read_facts.py::test_s131_6_a_move_prints_no_state_line_and_runs_no_label_command` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1958, an answer given on no question | `tests/test_goal_plan_answer.py::test_s107_5_an_answer_the_plans_reader_wouldnt_count_is_refused` |
| #3226, one decision recorded twice | `tests/test_goal_plan_answer.py::test_3226_a_plan_answer_is_written_even_when_a_note_says_the_same`, `tests/test_goal_plan_answer.py::test_3226_the_same_answer_after_a_new_word_on_the_plan_is_written_anew`, `tests/test_goal_plan_answer.py::test_3226_an_accept_covers_the_body_it_was_given_on` |
| #2960, a send-back whose reason starts with another answer's word | `tests/test_goal_plan_answer.py::test_s107_4_an_answer_is_one_marker_that_intake_reads` |
| #3067, a plan pair a person typed was accepted | `tests/test_goal_plan_answer.py::test_3067_a_plan_pair_a_person_typed_is_no_plan_to_accept` |
| #2936, the writes that landed before a failure left the cache as it was | `tests/test_relay_commands.py::test_s171_5_the_caches_row_shows_the_writes_that_landed` |
