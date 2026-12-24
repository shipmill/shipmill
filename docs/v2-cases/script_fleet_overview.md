# `script fleet overview`

Moved in spec 169's slice 21 (S-169-32) to `commands/script_fleet_overview.py`, which runs `script fleet report`'s
and `script fleet queue`'s own reads on one clone per repo: the report over the fleet, then the queue

## Output

The text is the same. What changes around it:

| Case | Before | Now | Test |
|---|---|---|---|
| A stdout that is no terminal | the text | the object; `--text` for the text | `tests/test_script_fleet.py::test_s169_32_text_is_the_table_and_json_the_object` |
| The object | `report` and `queue`, each as its command's `--json` | the same, each its command's own object | `tests/test_script_fleet.py::test_s169_32_the_overview_is_the_two_commands_answers_on_one_clone_per_repo` |
| The order of the reads | a repo's report, then its queue, `--jobs` repos at once | every repo's report, then every repo's queue, `--jobs` at once in each | `tests/test_fleet_queue.py::test_1479_repos_are_read_concurrently_and_printed_in_the_fleet_files_order` |

## Cases

| Old test | Held by |
|---|---|
| `tests/test_fleet.py::test_1479_the_overview_reads_at_most_jobs_repos_at_once_and_keeps_their_order` | `tests/test_fleet.py::test_1479_the_overview_reads_at_most_jobs_repos_at_once_and_keeps_their_order` |
| `tests/test_fleet.py::test_1479_a_read_that_stops_the_run_stops_the_overview` | `tests/test_fleet.py::test_1479_a_read_that_stops_the_run_stops_the_overview` |
| `tests/test_fleet.py::test_1479_jobs_must_be_a_positive_number` | `tests/test_fleet.py::test_1479_jobs_must_be_a_positive_number` |
| `tests/test_fleet_queue.py::test_3446_a_repo_whose_check_prints_what_fleet_cant_read_is_its_repo_error_in_the_overview` | `tests/test_fleet_queue.py::test_3446_a_repo_whose_check_prints_what_fleet_cant_read_is_its_repo_error_in_the_overview` |
| `tests/test_fleet_queue.py::test_1479_overview_prints_the_reports_rows_and_the_queues_items_as_the_two_commands_apart` | `tests/test_fleet_queue.py::test_1479_overview_prints_the_reports_rows_and_the_queues_items_as_the_two_commands_apart` |
| `tests/test_fleet_queue.py::test_1479_overview_clones_each_repo_once_and_runs_both_watches_on_that_clone` | `tests/test_fleet_queue.py::test_1479_overview_clones_each_repo_once_and_runs_both_watches_on_that_clone` |
| `tests/test_fleet_queue.py::test_1479_a_repo_whose_read_fails_gets_its_error_rows_and_the_others_print` | `tests/test_fleet_queue.py::test_1479_a_repo_whose_read_fails_gets_its_error_rows_and_the_others_print` |
| `tests/test_fleet_queue.py::test_1479_repos_are_read_concurrently_and_printed_in_the_fleet_files_order` | `tests/test_fleet_queue.py::test_1479_repos_are_read_concurrently_and_printed_in_the_fleet_files_order` |
| `tests/test_fleet_queue.py::test_1479_the_fleet_section_documents_the_overview` | `tests/test_fleet_queue.py::test_1479_the_fleet_section_documents_the_overview` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1479, each repo cloned once for both reads | `tests/test_fleet_queue.py::test_1479_overview_clones_each_repo_once_and_runs_both_watches_on_that_clone` |
| #1479, the repos read concurrently in the fleet file's order | `tests/test_fleet_queue.py::test_1479_repos_are_read_concurrently_and_printed_in_the_fleet_files_order` |
| #3446, one repo's unreadable output in both halves | `tests/test_fleet_queue.py::test_3446_a_repo_whose_check_prints_what_fleet_cant_read_is_its_repo_error_in_the_overview` |
