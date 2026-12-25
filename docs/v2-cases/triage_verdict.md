# `triage verdict`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_s150_ask_decide.py::test_s150_9_an_implement_verdict_names_files_pr_gate_reads` | `tests/test_triage_verdict.py::test_s150_9_an_implement_verdict_names_the_files_the_merge_gate_reads` |
| `tests/test_s150_ask_decide.py::test_s150_9_a_proposed_plan_waits_on_its_person_with_the_label` | `tests/test_triage_verdict.py::test_s150_9_a_proposed_plan_waits_on_its_person_with_the_label` |
| `tests/test_s150_ask_decide.py::test_s150_10_each_rule_refuses_before_any_write` | `tests/test_triage_verdict.py::test_s150_10_every_broken_rule_refuses_before_any_write` |
| `tests/test_s150_ask_decide.py::test_s150_10_independent_rules_are_reported_together` | `tests/test_triage_verdict.py::test_s150_10_every_broken_rule_refuses_before_any_write` |
| `tests/test_cli_files_extend.py::test_triage_verdict_collects_every_repeated_files_flag` | `tests/test_triage_verdict.py::test_3069_a_repeated_files_flag_adds_its_paths` |
| `tests/test_cli_files_extend.py::test_triage_verdict_files_defaults_to_no_paths` | `tests/test_triage_verdict.py::test_s150_10_every_broken_rule_refuses_before_any_write` |
| `tests/test_s171_gate_files.py::test_3203_s171_14_triage_verdict_refuses_a_folder_without_its_slash` | `tests/test_triage_verdict.py::test_3335_3203_a_folder_named_without_its_slash_is_refused` |
| `tests/test_s171_gate_files.py::test_2829_s171_14_a_folder_with_its_slash_and_a_file_are_written` | `tests/test_triage_verdict.py::test_s150_9_an_implement_verdict_names_the_files_the_merge_gate_reads`, `tests/test_s171_gate_files.py::test_2829_s171_14_a_folder_with_its_slash_and_a_file_pass` |
| `tests/test_s171_gate_files.py::test_2829_s171_14_a_folder_is_read_on_the_default_branch` | `tests/test_triage_verdict.py::test_2829_a_folder_is_read_on_the_default_branch` |

## Lost fixes

| Fix | Held by |
|---|---|
| #2708, #2829, #3203, #3335, a `Files:` path the merge gate can't read as meant | `tests/test_triage_verdict.py::test_3335_3203_a_folder_named_without_its_slash_is_refused`, `tests/test_triage_verdict.py::test_s150_10_every_broken_rule_refuses_before_any_write` |
| #2986, the verdict as a marker pair | `tests/test_triage_verdict.py::test_s150_9_an_implement_verdict_names_the_files_the_merge_gate_reads` |
| #3069, a repeated `--files` kept its last paths alone | `tests/test_triage_verdict.py::test_3069_a_repeated_files_flag_adds_its_paths` |
