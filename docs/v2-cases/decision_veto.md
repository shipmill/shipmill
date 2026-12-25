# `decision veto`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_operations.py::test_s143_7_decision_veto_writes_a_relay_read_as_the_maintainers_veto` | `tests/test_decision_veto.py::test_s143_7_a_veto_is_one_relay_read_as_the_maintainers` |
| `tests/test_operations.py::test_s143_7_a_bare_veto_and_a_dry_run` | `tests/test_decision_veto.py::test_2960_a_legacy_veto_relay_is_no_veto`, `tests/test_relay_commands.py::test_s171_4_a_dry_run_shows_the_comment_and_writes_nothing` |
| `tests/test_operations.py::test_s143_7_a_veto_with_no_decided_marker_or_one_vetoed_already_is_refused` | `tests/test_decision_veto.py::test_s143_7_a_veto_with_no_decision_to_stop_is_refused`, `tests/test_decision_veto.py::test_s143_7_a_decision_vetoed_already_takes_no_second_veto`; the same veto again is `already` (S-171-3) |
| `tests/test_operations.py::test_2960_a_legacy_veto_relay_is_no_veto` | `tests/test_decision_veto.py::test_2960_a_legacy_veto_relay_is_no_veto` |
| `tests/test_operations.py::test_s143_4_decision_note_and_veto_report_both_too` | `tests/test_decision_veto.py::test_s143_7_a_veto_with_no_decision_to_stop_is_refused` |
| `tests/test_operations.py::test_s143_2_note_and_veto_json_print_one_result` | `tests/test_decision_veto.py::test_s143_7_a_veto_is_one_relay_read_as_the_maintainers` |
| `tests/test_operations.py::test_s143_3_a_refusal_json_prints_every_refusal_writes_nothing_and_exits_2` | `tests/test_decision_veto.py::test_s143_7_a_veto_with_no_decision_to_stop_is_refused` |
| `tests/test_operations.py::test_s143_3_without_json_each_refusal_line_starts_with_its_code` | `tests/test_operations.py::test_s143_1_refused_is_a_release_error_whose_fix_is_its_first_refusals` |

## Lost fixes

| Fix | Held by |
|---|---|
| #2960, a legacy text read as a veto | `tests/test_decision_veto.py::test_2960_a_legacy_veto_relay_is_no_veto` |
| #3033, a maintainer's typed veto was read from its text | `tests/test_decision_veto.py::test_s171_47_a_veto_the_maintainer_wrote_stands_as_one` |
| #3242, a refusal named D-103, which D-230 supersedes | `tests/test_operations.py::test_3242_no_code_names_a_superseded_rule` |
| #2936, the writes that landed before a failure left the cache as it was | `tests/test_relay_commands.py::test_s171_5_the_caches_row_shows_the_writes_that_landed` |
