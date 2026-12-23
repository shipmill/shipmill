# `window`

Spec 169's slice 23 (S-169-34). The old tests keep their files and names, and run the moved command.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_land_window.py::test_s056_1_a_malformed_section_exits_2_naming_the_key_and_doctor_fails_with_it` | `tests/test_land_window.py::test_s056_1_a_malformed_section_exits_2_naming_the_key_and_doctor_fails_with_it` |
| `tests/test_land_window.py::test_s056_2_window_json_reads_open_inside_an_open_entry_and_prints_closes` | `tests/test_land_window.py::test_s056_2_window_json_reads_open_inside_an_open_entry_and_prints_closes` |
| `tests/test_land_window.py::test_s056_2_window_json_reads_closed_outside_and_prints_opens` | `tests/test_land_window.py::test_s056_2_window_json_reads_closed_outside_and_prints_opens` |
| `tests/test_land_window.py::test_s056_2_without_the_section_window_prints_configured_false_and_reads_no_github` | `tests/test_land_window.py::test_s056_2_without_the_section_window_prints_configured_false_and_reads_no_github` |
| `tests/test_land_window.py::test_s056_2_window_reads_the_config_at_the_ref_never_the_working_tree` | `tests/test_land_window.py::test_s056_2_window_reads_the_config_at_the_ref_never_the_working_tree` |
| `tests/test_land_window.py::test_s056_2_the_text_form_prints_a_line_per_key` | `tests/test_land_window.py::test_s056_2_the_text_form_prints_a_line_per_key` |
| `tests/test_land_window.py::test_s056_3_next_merge_is_the_last_held_merge_plus_the_spacing` | `tests/test_land_window.py::test_s056_3_next_merge_is_the_last_held_merge_plus_the_spacing` |
| `tests/test_land_window.py::test_s056_3_next_merge_is_now_once_the_spacing_passed_or_is_0` | `tests/test_land_window.py::test_s056_3_next_merge_is_now_once_the_spacing_passed_or_is_0` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1120, GitHub asked where the config has no window | `tests/test_land_window.py::test_s056_2_without_the_section_window_prints_configured_false_and_reads_no_github` |
| #2844, a label's name compared with its case | `src/shipmill/policy/land_window.py`: `held` compares by `LabelName` |
