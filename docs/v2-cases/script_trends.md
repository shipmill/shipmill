# `script trends`

Moved in spec 169's slice 12 (S-169-23); `scripts/trends.py` is gone, its bands in `domain.drift`, its
runs' read in `forge.run_reads`. The config is read whole and strictly, so a key `shipmill upgrade`
removes is refused

## Cases

| Old test | Held by |
|---|---|
| `tests/test_trends.py::test_s078_8_trends_py_reads_the_section_and_its_defaults` | `tests/test_trends.py::test_s078_8_the_command_reads_the_section_and_its_defaults` |
| `tests/test_trends.py::test_s078_8_trends_py_refuses_a_bad_section_naming_the_key` | `tests/test_trends.py::test_s078_8_a_bad_section_is_refused_naming_the_key` |
| `tests/test_trends.py::test_s078_8_the_310_reading_takes_a_plain_table_and_refuses_another_form` | struck: the package runs on Python 3.14 (D-185), and `policy.load` reads the config whole (S-169-23) |
| `tests/test_trends.py::test_s078_9_ci_pass_rate_and_flaky_reruns_count_the_bucket_s_runs` | `tests/test_trends.py::test_s078_9_ci_pass_rate_and_flaky_reruns_count_the_bucket_s_runs` |
| `tests/test_trends.py::test_s078_9_a_bucket_without_counted_runs_has_no_value` | `tests/test_trends.py::test_s078_9_a_bucket_without_counted_runs_has_no_value` |
| `tests/test_trends.py::test_s078_9_a_bucket_over_1000_runs_is_read_day_by_day` | `tests/test_trends.py::test_s078_9_a_bucket_over_1000_runs_is_read_day_by_day` |
| `tests/test_trends.py::test_s078_10_review_and_lead_time_equal_metrics_py_for_each_bucket_as_its_window` | `tests/test_trends.py::test_s078_10_review_and_lead_time_equal_script_metrics_for_each_bucket_as_its_window` |
| `tests/test_trends.py::test_s078_10_the_pull_request_series_read_once_over_the_span` | `tests/test_trends.py::test_s078_10_the_pull_request_series_read_once_over_the_span` |
| `tests/test_trends.py::test_s078_11_the_tier_is_the_worse_way_distance_in_sample_sigma` | `tests/test_trends.py::test_s078_11_the_tier_is_the_worse_way_distance_in_sample_sigma` |
| `tests/test_trends.py::test_s078_11_the_bands_are_the_configured_sigmas` | `tests/test_trends.py::test_s078_11_the_bands_are_the_configured_sigmas` |
| `tests/test_trends.py::test_s078_12_no_data_for_a_newest_bucket_without_a_value_or_a_short_baseline` | `tests/test_trends.py::test_s078_12_no_data_for_a_newest_bucket_without_a_value_or_a_short_baseline` |
| `tests/test_trends.py::test_s078_12_a_flat_baseline_reports_a_worse_bucket_and_passes_an_equal_or_better_one` | `tests/test_trends.py::test_s078_12_a_flat_baseline_reports_a_worse_bucket_and_passes_an_equal_or_better_one` |
| `tests/test_trends.py::test_s078_13_one_line_per_series_with_tier_values_and_a_diagnosis` | `tests/test_trends.py::test_s078_13_one_line_per_series_with_tier_values_and_a_diagnosis` |
| `tests/test_trends.py::test_s078_13_json_gives_each_series_its_buckets_values` | `tests/test_trends.py::test_s078_13_json_gives_each_series_its_buckets_values` |
| `tests/test_trends.py::test_s078_13_a_pull_request_series_names_its_3_longest_by_number_and_hours` | `tests/test_trends.py::test_s078_13_a_pull_request_series_names_its_3_longest_by_number_and_hours` |
| `tests/test_trends.py::test_s078_14_no_title_body_or_branch_name_is_printed` | `tests/test_trends.py::test_s078_14_no_title_body_or_branch_name_is_printed` |
| `tests/test_trends.py::test_s078_14_a_workflow_is_named_by_its_path_only_when_on_the_default_branch` | `tests/test_trends.py::test_s078_14_a_workflow_is_named_by_its_path_only_when_on_the_default_branch` |
| `tests/test_trends.py::test_s078_15_exit_0_with_and_without_a_drift` | `tests/test_trends.py::test_s078_15_exit_0_with_and_without_a_drift` |
| `tests/test_trends.py::test_s078_15_a_config_without_trends_exits_2_naming_the_fix_and_reads_nothing` | `tests/test_trends.py::test_s078_15_no_section_or_no_config_exits_2_naming_the_fix_and_reads_nothing` |
| `tests/test_trends.py::test_s078_15_a_failed_gh_read_exits_2_with_no_partial_report` | `tests/test_trends.py::test_s078_15_a_failed_gh_read_exits_2_with_no_partial_report` |
| `tests/test_trends.py::test_s078_15_a_day_over_1000_runs_exits_2_naming_it` | `tests/test_trends.py::test_s078_15_a_day_over_1000_runs_exits_2_naming_it` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1293, a series' newest bucket against its baseline, no outsider's text printed (D-16) | `tests/test_trends.py::test_s078_14_no_title_body_or_branch_name_is_printed` |
| #2828, every `gh` call on the one path (spec 155) | `tests/test_s166_forge_spawns.py::test_s166_28_no_gh_subprocess_outside_gh_call_and_the_named_exceptions` |
| #2849 and #2781, the script a guard and a shim, its logic in the package | `tests/test_ship_watch_scripts_in_package.py::test_s169_23_the_moved_scripts_hold_the_guard_and_the_command_alone` |
| #1401, a bucket over 1,000 runs read day by day, and a day over it refused | `tests/test_trends.py::test_s078_9_a_bucket_over_1000_runs_is_read_day_by_day`, `tests/test_trends.py::test_s078_15_a_day_over_1000_runs_exits_2_naming_it` |
