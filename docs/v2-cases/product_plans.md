# `product plans`

Moved in spec 169's slice 15 (S-169-26) to `commands/product_plans.py`, on `state intake`'s one `read`
(S-112-23). Its cases of the read token share `forge/person_reads.py` with `goals report`, whose tests hold them

## Cases

| Old test | Held by |
|---|---|
| `tests/test_goals_report.py::test_s112_23_product_plans_runs_intake_state_in_the_checkout` | `tests/test_state_intake.py::test_s112_23_product_plans_is_state_intakes_read_with_the_plans_and_goals` |
| `tests/test_goals_report.py::test_s112_23_product_plans_passes_bot_login_and_wip` | `tests/test_state_intake.py::test_s112_23_product_plans_takes_the_bots_login_and_the_wip_limit` |
| `tests/test_goals_report.py::test_the_scripts_ship_in_the_wheel_skills` | struck: `product plans` runs no script |
| `tests/test_goals_report.py::test_a_malformed_repo_exits_before_any_run` | `tests/test_state_intake.py::test_s169_26_product_plans_refuses_a_flag_it_cant_take` |
| `tests/test_goals_report.py::test_a_checkout_that_is_no_folder_exits_before_any_run` | `tests/test_state_intake.py::test_s169_26_product_plans_refuses_a_flag_it_cant_take` |
| `tests/test_read_as_app.py::test_s112_17_every_gh_read_and_script_gets_the_read_token` [product plans] | `tests/test_state_intake.py::test_s112_17_product_plans_reads_get_the_read_token_and_one_line_says_whose_they_are` |
| `tests/test_read_as_app.py::test_s112_18_the_login_reads_apart_and_os_environ_gains_no_token` [product plans] | `tests/test_goals_report.py::test_s112_17_goals_reports_reads_get_the_read_token_and_os_environ_gains_none` |
| `tests/test_read_as_app.py::test_s112_19_the_token_never_reaches_stdout_stderr_or_a_processs_arguments` [product plans] | `tests/test_state_intake.py::test_s112_17_product_plans_reads_get_the_read_token_and_one_line_says_whose_they_are` |
| `tests/test_read_as_app.py::test_s112_20_one_reads_as_line_and_the_same_stdout_as_app_as_host_and_without_app` [product plans] | `tests/test_state_intake.py::test_s112_17_product_plans_reads_get_the_read_token_and_one_line_says_whose_they_are` |
| `tests/test_read_as_app.py::test_s112_21_a_failed_mint_reads_as_the_host_with_the_same_stdout_and_exit_code` [product plans] | `tests/test_goals_report.py::test_s112_21_a_broader_token_is_refused_and_goals_report_reads_as_the_host` |

## Lost fixes

| Fix | Held by |
|---|---|
| #3415, a refused goal report whose reason was lost | `tests/test_state_intake.py::test_s169_26_a_report_of_no_direction_is_a_refusal` |
