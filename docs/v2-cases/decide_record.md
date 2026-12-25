# `decide record`

Spec 171's slice 2 (S-171-9). The old tests keep their files and names, and run the moved command.

## Cases

| Old test | Held by |
|---|---|
| `tests/test_area_record.py::test_s083_4_a_bots_incident_raises_the_parent_directories_of_its_diff` | `tests/test_area_record.py::test_s083_4_a_bots_incident_raises_the_parent_directories_of_its_diff` |
| `tests/test_area_record.py::test_s083_4_a_file_at_the_root_raises_the_root_area` | `tests/test_area_record.py::test_s083_4_a_file_at_the_root_raises_the_root_area` |
| `tests/test_area_record.py::test_s083_4_to_dash_diffs_from_the_newest_earlier_tag_by_version_not_by_date` | `tests/test_area_record.py::test_s083_4_to_dash_diffs_from_the_newest_earlier_tag_by_version_not_by_date` |
| `tests/test_area_record.py::test_s083_4_the_same_issue_by_an_untrusted_person_raises_nothing` | `tests/test_area_record.py::test_s083_4_the_same_issue_by_an_untrusted_person_raises_nothing` |
| `tests/test_area_record.py::test_s083_4_a_trusted_persons_incident_counts` | `tests/test_area_record.py::test_s083_4_a_trusted_persons_incident_counts` |
| `tests/test_area_record.py::test_s083_4_an_incident_without_the_line_raises_nothing` | `tests/test_area_record.py::test_s083_4_an_incident_without_the_line_raises_nothing` |
| `tests/test_area_record.py::test_s160_d4_a_malformed_or_legacy_incident_line_raises_nothing_and_stops_no_read` | `tests/test_area_record.py::test_s160_d4_a_malformed_or_legacy_incident_line_raises_nothing_and_stops_no_read` |
| `tests/test_area_record.py::test_s083_4_a_tag_the_checkout_lacks_exits_2_naming_it` | `tests/test_area_record.py::test_s083_4_a_tag_the_checkout_lacks_exits_2_naming_it` |
| `tests/test_area_record.py::test_s083_4_the_incident_label_comes_from_operate` | `tests/test_area_record.py::test_s083_4_the_incident_label_comes_from_operate` |
| `tests/test_area_record.py::test_s083_4_gh_lists_issues_with_their_authors_and_skips_pull_requests` | `tests/test_area_record.py::test_s083_4_gh_lists_issues_with_their_authors_and_skips_pull_requests` |
| `tests/test_area_record.py::test_s083_5_one_clean_release_that_touched_the_area_reads_raised_1_of_3` | `tests/test_area_record.py::test_s083_5_one_clean_release_that_touched_the_area_reads_raised_1_of_3` |
| `tests/test_area_record.py::test_s083_5_three_clean_releases_clear_the_area_and_raised_areas_come_first` | `tests/test_area_record.py::test_s083_5_three_clean_releases_clear_the_area_and_raised_areas_come_first` |
| `tests/test_area_record.py::test_s083_5_a_later_tag_with_its_own_incident_is_not_counted` | `tests/test_area_record.py::test_s083_5_a_later_tag_with_its_own_incident_is_not_counted` |
| `tests/test_area_record.py::test_s083_5_clean_releases_1_clears_the_area_after_one` | `tests/test_area_record.py::test_s083_5_clean_releases_1_clears_the_area_after_one` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1599, a record that couldn't be read passed as no record | `tests/test_area_record_zone.py::test_s083_6_a_failed_issues_or_deployments_read_exits_2_naming_it_and_printing_no_area` |
| #2322, a push environment's incident, which names a commit, stopped the read | `tests/test_operate.py::test_s125_7_the_area_record_reads_a_commit_incident_and_raises_no_area` |
| #3042, a legacy incident line stopped the read | `tests/test_area_record.py::test_s160_d4_a_malformed_or_legacy_incident_line_raises_nothing_and_stops_no_read` |
| #3299, a maintainer whose association reads NONE taken for an outsider | `src/shipmill/ops/area_record.py`: `counted` |
