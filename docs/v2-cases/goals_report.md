# `goals report`

Moved in spec 169's slice 13 (S-169-24): `script retro gather --goals` on the same `read`, its GitHub
reads the App's (spec 112). The report's own cases are in [script_retro_gather.md](script_retro_gather.md)

## Cases

| Old test | Held by |
|---|---|
| `tests/test_goals_report.py::test_s112_22_goals_report_runs_retro_gather_with_the_checkout_default` | `tests/test_goals_report.py::test_s169_24_goals_report_is_the_gathers_goals_on_one_read` |
| `tests/test_goals_report.py::test_s112_22_goals_report_passes_checkout_and_each_bot` | `tests/test_goals_report.py::test_s112_22_goals_report_takes_a_checkout_and_each_bot` |
| `tests/test_goals_report.py::test_s112_22_main_runs_goals_report_through_the_state_runner` | struck: the command starts no script, so no runner stands between them |
| `tests/test_goals_report.py::test_a_malformed_repo_exits_before_any_run`, on `goals report` | `tests/test_retro_gather.py::test_s169_24_both_run_from_commands_and_refuse_a_bad_argument_before_any_read` |
| `tests/test_goals_report.py::test_a_checkout_that_is_no_folder_exits_before_any_run`, on `goals report` | `tests/test_goals_report.py::test_s169_24_goals_report_refuses_a_checkout_that_is_no_folder` |
| `tests/test_read_as_app.py::test_s112_17_every_gh_read_and_script_gets_the_read_token`, on `goals report` | `tests/test_goals_report.py::test_s112_17_goals_reports_reads_get_the_read_token_and_os_environ_gains_none` |
| `tests/test_read_as_app.py::test_s112_18_the_login_reads_apart_and_os_environ_gains_no_token`, on `goals report` | `tests/test_goals_report.py::test_s112_17_goals_reports_reads_get_the_read_token_and_os_environ_gains_none` |
| `tests/test_read_as_app.py::test_s112_19_the_token_never_reaches_stdout_stderr_or_a_processs_arguments`, on `goals report` | `tests/test_goals_report.py::test_s112_17_goals_reports_reads_get_the_read_token_and_os_environ_gains_none` |
| `tests/test_read_as_app.py::test_s112_20_one_reads_as_line_and_the_same_stdout_as_app_as_host_and_without_app`, on `goals report` | `tests/test_goals_report.py::test_s169_24_goals_report_is_the_gathers_goals_on_one_read`, `tests/test_goals_report.py::test_s112_20_goals_report_without_the_key_or_outside_git_reads_as_the_host_saying_why` |
| `tests/test_read_as_app.py::test_s112_21_a_failed_mint_reads_as_the_host_with_the_same_stdout_and_exit_code`, on `goals report` | `tests/test_goals_report.py::test_s112_21_a_broader_token_is_refused_and_goals_report_reads_as_the_host` |
| `tests/test_read_as_app.py::test_s112_20_goals_report_outside_git_with_an_app_reads_as_the_host` | `tests/test_goals_report.py::test_s112_20_goals_report_without_the_key_or_outside_git_reads_as_the_host_saying_why` |
| `tests/test_goals_help.py::test_goals_help_names_the_list_of_goals` | `tests/test_goals_help.py::test_goals_help_names_the_list_of_goals` |

## Lost fixes

| Fix | Held by |
|---|---|
| #3232, `goals --help` and the top of `shipmill --help` name the list of goals | `tests/test_goals_help.py::test_goals_help_names_the_list_of_goals`, `tests/test_goals_help.py::test_the_top_of_shipmill_help_has_a_goals_and_a_goal_plan_line` |
| #2801, the App's reads go through the budget's shim at the report's priority (D-124) | `tests/test_person_reads_budget.py::test_2801_an_app_read_command_runs_gh_through_the_report_budget`, on the shared `forge/person_reads.py` |
| The report's own fixes, #1876 and #1417 among them | `src/shipmill/commands/script_retro_gather.py` holds them, as [script_retro_gather.md](script_retro_gather.md) lists |
