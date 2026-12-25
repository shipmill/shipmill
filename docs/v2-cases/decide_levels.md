# `decide levels`

Spec 169's slice 23 (S-169-34). The old tests keep their files and names, and run the moved command.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_decide_cli.py::test_s030_5_levels_json_names_every_zone_with_its_level_floor_and_source` | `tests/test_decide_cli.py::test_s030_5_levels_json_names_every_zone_with_its_level_floor_and_source` |
| `tests/test_decide_cli.py::test_s030_5_levels_read_the_working_tree_or_the_ref` | `tests/test_decide_cli.py::test_s030_5_levels_read_origin_head_or_the_ref` (changed: the config at `origin/HEAD` by default, #3546) |
| `tests/test_decide_cli.py::test_s030_5_the_deploy_row_shows_its_most_held_back_environment` | `tests/test_decide_cli.py::test_s030_5_the_deploy_row_shows_its_most_held_back_environment` |
| `tests/test_decide_cli.py::test_s030_5_levels_text_form` | `tests/test_decide_cli.py::test_s030_5_levels_text_form` |
| `tests/test_decide_cli.py::test_s083_1_levels_json_gives_each_zone_its_earned_bound_or_null` | `tests/test_decide_cli.py::test_s083_1_levels_json_gives_each_zone_its_earned_bound_or_null` |
| `tests/test_decide_cli.py::test_s083_1_levels_text_shows_a_bound_under_its_zone` | `tests/test_decide_cli.py::test_s083_1_levels_text_shows_a_bound_under_its_zone` |
| `tests/test_decide_cli.py::test_s083_3_levels_list_area_record_after_protected_at_act` | `tests/test_decide_cli.py::test_s083_3_levels_list_area_record_after_protected_at_act` |
| `tests/test_decide_cli.py::test_s067_1_levels_json_lists_accepted_spec_right_after_scope_at_ask_with_floor_notify` | `tests/test_decide_cli.py::test_s067_1_levels_json_lists_accepted_spec_right_after_scope_at_ask_with_floor_notify` |
| `tests/test_decide_cli.py::test_s040_12_levels_list_triage_fix_and_land_from_autonomy_mapped_as_release_is` | `tests/test_decide_cli.py::test_s040_12_levels_list_triage_fix_and_land_from_autonomy_mapped_as_release_is` |
| `tests/test_decide_parts.py::test_s057_1_levels_json_lists_the_part_under_its_zone_and_no_paths_elsewhere` | `tests/test_decide_parts.py::test_s057_1_levels_json_lists_the_part_under_its_zone_and_no_paths_elsewhere` |
| `tests/test_decide_parts.py::test_s057_1_levels_text_prints_a_part_line_under_its_zone` | `tests/test_decide_parts.py::test_s057_1_levels_text_prints_a_part_line_under_its_zone` |
| `tests/test_decide_parts.py::test_s067_3_accepted_spec_under_paths_exits_2_saying_it_takes_no_paths` | `tests/test_decide_parts.py::test_s067_3_accepted_spec_under_paths_exits_2_saying_it_takes_no_paths` |
| `tests/test_autonomy_prompt.py::test_s040_6_autonomy_command_and_decide_levels_read_the_prompt` | `tests/test_autonomy_prompt.py::test_s169_8_autonomy_and_decide_levels_read_no_level_from_the_prompt` (changed: `[autonomy]` alone sets a level, R-9) |
| `tests/test_refused_rows.py::test_s052_11_each_json_object_lists_the_refused_keys_and_none_without_one`, its `decide_levels` case | `tests/test_s169_settings_readers.py::test_s169_34_a_config_with_a_removed_key_is_refused` (changed: refused, no longer listed) |

## Lost fixes

| Fix | Held by |
|---|---|
| `ca8b88a6d`, the refused keys missing from the JSON | `tests/test_s169_settings_readers.py::test_s169_34_a_malformed_sandbox_key_is_listed_and_the_rest_read` |
| `9ab6972a6`, `triage`, `fix` and `land` accepted in `[decisions]` | `src/shipmill/policy/decide.py`: the decisions' own parser, which `policy.load` runs |
| #682, `land` read from `[agents] prompt` | struck: R-9, `[autonomy]` alone sets a level; the `agent-autonomy` upgrade writes it |
