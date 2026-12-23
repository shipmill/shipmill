# `roles`

Spec 169's slice 23 (S-169-34). The old tests keep their files and names, and run the moved command.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_roles.py::test_s036_1_the_specs_table_loads_and_roles_json_prints_each_role` | `tests/test_roles.py::test_s036_1_the_specs_table_loads_and_roles_json_prints_each_role` |
| `tests/test_roles.py::test_s036_1_maintainer_is_present_when_the_table_doesnt_name_it` | `tests/test_roles.py::test_s036_1_maintainer_is_present_when_the_table_doesnt_name_it` |
| `tests/test_roles.py::test_s036_1_a_config_without_roles_loads_as_before_with_only_the_maintainer` | `tests/test_roles.py::test_s036_1_a_config_without_roles_loads_as_before_with_only_the_maintainer` |
| `tests/test_roles.py::test_s036_1_roles_prints_one_line_per_role_maintainer_first` | `tests/test_roles.py::test_s036_1_roles_prints_one_line_per_role_maintainer_first` |
| `tests/test_roles.py::test_s036_1_roles_flags_prints_the_role_arguments_triage_state_takes` | `tests/test_roles.py::test_s036_1_roles_flags_prints_the_role_arguments_triage_state_takes` |
| `tests/test_roles.py::test_s036_2_doctor_and_roles_exit_2_naming_agents_roles_and_the_key` | `tests/test_roles.py::test_s036_2_doctor_and_roles_exit_2_naming_agents_roles_and_the_key` |
| `tests/test_roles.py::test_s036_2_well_formed_fillers_are_accepted` | `tests/test_roles.py::test_s036_2_well_formed_fillers_are_accepted` |
| `tests/test_roles.py::test_s036_3_an_empty_role_resolves_to_the_maintainers_fillers_marked_fallback` | `tests/test_roles.py::test_s036_3_an_empty_role_resolves_to_the_maintainers_fillers_marked_fallback` |
| `tests/test_roles.py::test_s036_4_the_maintainer_is_the_hosts_gh_login` | `tests/test_roles.py::test_s036_4_the_maintainer_is_the_hosts_gh_login` |
| `tests/test_roles.py::test_s036_4_a_listed_maintainer_never_reads_the_login` | `tests/test_roles.py::test_s036_4_a_listed_maintainer_never_reads_the_login` |
| `tests/test_roles.py::test_s036_4_an_unreadable_login_exits_2` | `tests/test_roles.py::test_s036_4_an_unreadable_login_exits_2` |
| `tests/test_roles.py::test_s036_4_roles_exits_2_without_gh_when_the_maintainer_is_unset` | `tests/test_roles.py::test_s036_4_roles_exits_2_without_gh_when_the_maintainer_is_unset` |
| `tests/test_roles.py::test_1314_the_gates_maintainer_is_read_before_the_host_login` | `tests/test_roles.py::test_1314_the_gates_maintainer_is_read_before_the_host_login` |
| `tests/test_roles.py::test_1314_a_listed_maintainer_wins_over_the_gates` | `tests/test_roles.py::test_1314_a_listed_maintainer_wins_over_the_gates` |
| `tests/test_roles.py::test_1314_without_the_gates_maintainer_the_host_login_is_read` | `tests/test_roles.py::test_1314_without_the_gates_maintainer_the_host_login_is_read` |
| `tests/test_roles.py::test_1314_a_malformed_gate_maintainer_exits_2_naming_the_variable` | `tests/test_roles.py::test_1314_a_malformed_gate_maintainer_exits_2_naming_the_variable` |
| `tests/test_roles.py::test_1314_roles_runs_without_gh_in_a_gate_session` | `tests/test_roles.py::test_1314_roles_runs_without_gh_in_a_gate_session` |
| `tests/test_refused_rows.py::test_s052_11_each_json_object_lists_the_refused_keys_and_none_without_one`, its `roles` case | `tests/test_s169_settings_readers.py::test_s169_34_a_config_with_a_removed_key_is_refused` (changed: refused, no longer listed) |

## Lost fixes

| Fix | Held by |
|---|---|
| #1323, a gate session read `gh api user` though the gate names the maintainer | `tests/test_roles.py::test_1314_the_gates_maintainer_is_read_before_the_host_login` |
| `ca8b88a6d`, the refused keys missing from the JSON | `tests/test_s169_settings_readers.py::test_s169_34_a_malformed_sandbox_key_is_listed_and_the_rest_read` |
