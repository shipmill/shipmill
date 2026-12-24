# `autonomy`

Spec 169's slice 23 (S-169-34). The old tests keep their files and names, and run the moved command.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_autonomy_cli.py::test_s040_4_autonomy_json_lists_every_stage_with_configured_effective_and_source` | `tests/test_autonomy_cli.py::test_s040_4_autonomy_json_lists_every_stage_with_configured_effective_and_source` |
| `tests/test_autonomy_cli.py::test_s040_4_the_hold_lowers_each_act_and_names_its_issues` | `tests/test_autonomy_cli.py::test_s040_4_the_hold_lowers_each_act_and_names_its_issues` |
| `tests/test_autonomy_cli.py::test_s040_4_the_text_form_prints_the_hold_then_a_row_per_stage` | `tests/test_autonomy_cli.py::test_s040_4_the_text_form_prints_the_hold_then_a_row_per_stage` |
| `tests/test_autonomy_cli.py::test_s040_4_a_hold_that_cannot_be_read_stops_it` | `tests/test_autonomy_cli.py::test_s040_4_a_hold_that_cannot_be_read_stops_it` |
| `tests/test_autonomy_cli.py::test_s040_5_autonomy_reads_the_config_at_the_ref_default_origin_head` | `tests/test_autonomy_cli.py::test_s040_5_autonomy_reads_the_config_at_the_ref_default_origin_head` |
| `tests/test_autonomy_cli.py::test_s040_5_a_ref_the_checkout_lacks_exits_2` | `tests/test_autonomy_cli.py::test_s040_5_a_ref_the_checkout_lacks_exits_2` |
| `tests/test_autonomy_cli.py::test_s040_5_a_malformed_config_at_the_ref_exits_2` | `tests/test_autonomy_cli.py::test_s040_5_a_malformed_config_at_the_ref_exits_2` |
| `tests/test_autonomy.py::test_s079_1_revert_outside_the_three_levels_exits_2` | `tests/test_autonomy.py::test_s079_1_revert_outside_the_three_levels_exits_2` |
| `tests/test_autonomy.py::test_s079_1_shipmill_autonomy_prints_the_revert_level_and_propose_under_the_hold` | `tests/test_autonomy.py::test_s079_1_shipmill_autonomy_prints_the_revert_level_and_propose_under_the_hold` |
| `tests/test_autonomy_prompt.py::test_s040_6_autonomy_command_and_decide_levels_read_the_prompt` | `tests/test_autonomy_prompt.py::test_s169_8_autonomy_and_decide_levels_read_no_level_from_the_prompt` (changed: `[autonomy]` alone sets a level, R-9) |
| `tests/test_refused_rows.py::test_s052_11_each_json_object_lists_the_refused_keys_and_none_without_one`, its `autonomy` case | `tests/test_s169_settings_readers.py::test_s169_34_a_config_with_a_removed_key_is_refused` (changed: refused, no longer listed) |

## Lost fixes

| Fix | Held by |
|---|---|
| `5e6f87cd9` (spec 052), a refused key stopped the whole read | struck: `policy.load` refuses each removed key (spec 166, R-4), and its upgrade ships before the first strict command (#3389) |
| `ca8b88a6d`, the refused keys missing from the JSON | `tests/test_s169_settings_readers.py::test_s169_34_a_malformed_sandbox_key_is_listed_and_the_rest_read` |
| #682, `land` read from `[agents] prompt` | struck: R-9, `[autonomy]` alone sets a level; the `agent-autonomy` upgrade writes it |
| #1363, `revert` missing from the stages | `tests/test_autonomy.py::test_s079_1_shipmill_autonomy_prints_the_revert_level_and_propose_under_the_hold` |
| `211edeee4`, a `deploy.<name>` naming no declared environment passed | `src/shipmill/policy/autonomy.py`: `require_environments`, which `policy.load` runs |
