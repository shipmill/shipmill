# `project check`

Moved in spec 171's slice 15 (S-171-28) from `moves.py`. No recording of the release's run is kept: its many
reads of the project's intake aren't in the stand-in, so the body is held to the old test's text

In a repo with no `[agents]`, 0.410.0 refused to file the check issue, its first write, so it takes no `--as-host`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_moves.py::test_s108_5_check_files_the_check_issue_and_links_it_to_the_head` | `tests/test_s171_project_check.py::test_s108_5_check_files_the_check_issue_and_links_it_to_the_head` |
| `tests/test_moves.py::test_s108_5_a_closed_check_issue_lets_a_new_one_be_filed` | `tests/test_s171_project_check.py::test_s108_5_a_closed_check_issue_lets_a_new_one_be_filed` |
| `tests/test_moves.py::test_s108_6_a_check_its_head_already_has_or_a_bad_title_or_file_is_refused` | `tests/test_s171_project_check.py::test_s108_6_a_check_its_head_cant_take_is_refused`, `tests/test_s171_project_check.py::test_s108_6_a_missing_file_and_every_bad_argument_are_refused_before_any_read` |
| `tests/test_moves.py::test_s108_6_a_missing_check_file_exits_2_before_any_read` | `tests/test_s171_project_check.py::test_s108_6_a_missing_file_and_every_bad_argument_are_refused_before_any_read` |
| `tests/test_moves.py::test_s108_12_a_failed_link_names_the_check_issues_url` | `tests/test_s171_project_check.py::test_s171_28_a_check_whose_link_fails_is_named_and_a_rerun_links_it_alone` |
| `tests/test_moves.py::test_s108_12_check_dry_run_prints_the_issue_and_the_link_and_writes_nothing` | `tests/test_s171_project_check.py::test_s108_12_a_dry_run_prints_every_step_and_writes_nothing` |
| `tests/test_moves.py::test_through_the_cli_check_files_the_issue_then_runs_chains_link` | `tests/test_s171_project_check.py::test_s108_5_check_files_the_check_issue_and_links_it_to_the_head` |

## Lost fixes

| Fix | Held by |
|---|---|
| #2936: a link that fails after the issue was filed names the issue | `tests/test_s171_project_check.py::test_s171_28_a_check_whose_link_fails_is_named_and_a_rerun_links_it_alone` |
| Found now: a rerun after that failure filed a second check issue | `tests/test_s171_project_check.py::test_s171_28_a_check_whose_link_fails_is_named_and_a_rerun_links_it_alone` |
