# `marker render`

Moved in spec 171's slice 10 (S-171-22) to `commands/marker_render.py`. It prints the pair bare on a terminal
and off one, as before; `--json` prints it as `pair` in one object. A refusal is the JSON failure object of
every command, exit 2, where it was a line on stderr.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_s160_verdict_markers.py::test_s160_3_marker_render_prints_a_pair_that_reads_back` | `tests/test_s160_verdict_markers.py::test_s160_3_marker_render_prints_a_pair_that_reads_back` |
| `tests/test_s160_verdict_markers.py::test_s160_3_marker_render_refuses_what_the_registry_refuses` | `tests/test_s160_verdict_markers.py::test_s160_3_marker_render_refuses_what_the_registry_refuses` |
| `tests/test_s160_verdict_markers.py::test_s150_12_marker_render_refuses_an_implement_verdict` | `tests/test_s160_verdict_markers.py::test_s150_12_marker_render_refuses_an_implement_verdict` |
| `tests/test_s160_item_markers.py::test_s160_3_marker_render_prints_an_item_pair_that_reads_back` | `tests/test_s160_item_markers.py::test_s160_3_marker_render_prints_an_item_pair_that_reads_back` |
| `tests/test_s160_item_markers.py::test_s160_3_marker_render_refuses_spec_for_by_hand` | `tests/test_s160_item_markers.py::test_s160_3_marker_render_refuses_spec_for_by_hand` |
| `tests/test_s160_plan_markers.py::test_s160_3_marker_render_prints_each_plan_pair_plan_marks_writes` | `tests/test_s160_plan_markers.py::test_s160_3_marker_render_prints_each_plan_pair_plan_marks_writes` |
| `tests/test_s160_plan_markers.py::test_s160_7_the_skills_print_every_plan_pair_with_marker_render` | `tests/test_s160_plan_markers.py::test_s160_7_the_skills_print_every_plan_pair_with_marker_render` |
| `tests/test_s160_plan_markers.py::test_s160_3_marker_render_refuses_a_work_list_of_no_w_ids` | `tests/test_s160_plan_markers.py::test_s160_3_marker_render_refuses_a_work_list_of_no_w_ids` |
| `tests/test_s160_config_markers.py::test_s160_7_marker_render_prints_the_direction_pair_and_refuses_the_operations_kinds` | `tests/test_s160_config_markers.py::test_s160_7_marker_render_prints_the_direction_pair_and_refuses_the_operations_kinds` |
| `tests/test_s160_marker_text.py::test_s160_9_marker_render_prints_the_kinds_a_session_writes` | `tests/test_s160_marker_text.py::test_s160_9_marker_render_prints_the_kinds_a_session_writes` |
| `tests/test_s160_marker_text.py::test_s160_9_marker_render_refuses_the_kinds_an_operation_alone_writes` | `tests/test_s160_marker_text.py::test_s160_9_marker_render_refuses_the_kinds_an_operation_alone_writes` |
| `tests/test_s160_pool_markers.py::test_s160_3_marker_render_prints_the_asks_and_refuses_the_pools_kinds` | `tests/test_s160_pool_markers.py::test_s160_3_marker_render_prints_the_asks_and_refuses_the_pools_kinds` |
| `tests/test_s160_release_markers.py::test_s160_3d_marker_render_refuses_the_release_kinds` | `tests/test_s160_release_markers.py::test_s160_3d_marker_render_refuses_the_release_kinds` |
| `tests/test_s160_thread_markers.py::test_s160_3_marker_render_prints_each_thread_kind_and_it_reads_back` | `tests/test_s160_thread_markers.py::test_s160_3_marker_render_prints_each_thread_kind_and_it_reads_back` |

## Lost fixes

| Fix | Held by |
|---|---|
| Spec 150, an implement verdict is `triage verdict`'s alone (D-177) | `tests/test_s160_verdict_markers.py::test_s150_12_marker_render_refuses_an_implement_verdict` |
| #3442, `item spec_for=` names `spec open` and `spec adopt` | `tests/test_s160_item_markers.py::test_s160_3_marker_render_refuses_spec_for_by_hand` |
