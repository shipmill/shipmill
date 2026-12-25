# `review record`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_review_record.py::test_s055_16_the_record_is_the_verdicts_marker_then_the_report_at_the_head` | `tests/test_review_record.py::test_s055_16_the_app_posts_a_comment_review_of_the_head`, `tests/test_review_record.py::test_s075_4_the_counts_follow_the_verdict_and_the_merge_gate_reads_both` |
| `tests/test_review_record.py::test_s055_16_a_head_that_isnt_40_hex_characters_exits_2_before_any_read` | `tests/test_review_record.py::test_s055_16_a_head_that_isnt_40_hex_characters_is_refused_before_any_read` |
| `tests/test_review_record.py::test_s055_16_a_head_that_isnt_the_prs_current_one_writes_nothing` | `tests/test_review_record.py::test_s055_16_a_head_that_isnt_the_current_one_writes_nothing` |
| `tests/test_review_record.py::test_s055_16_without_the_app_nothing_is_read_or_written` | `tests/test_review_record.py::test_s055_16_without_the_apps_key_nothing_is_read` |
| `tests/test_review_record.py::test_s055_16_a_report_that_cant_be_read_writes_nothing` | `tests/test_review_record.py::test_s118_6_each_option_is_required_and_a_verdict_is_merge_or_refuse` |
| `tests/test_review_record.py::test_s055_16_the_cli_posts_a_comment_review_at_the_head_as_the_app` | `tests/test_review_record.py::test_s055_16_the_app_posts_a_comment_review_of_the_head`, `tests/test_s171_replay.py::test_s171_31_review_record_writes_the_bytes_the_release_wrote` |
| `tests/test_review_record.py::test_s055_16_the_cli_refuses_a_moved_head_after_one_read` | `tests/test_review_record.py::test_s055_16_a_head_that_isnt_the_current_one_writes_nothing` |
| `tests/test_review_record.py::test_s055_16_without_the_apps_key_it_exits_2_before_any_gh_call` | `tests/test_review_record.py::test_s055_16_without_the_apps_key_nothing_is_read` |
| `tests/test_review_record.py::test_s055_16_without_app_id_it_exits_2_even_with_identity_host` | `tests/test_review_record.py::test_s055_16_without_app_id_it_is_refused_even_as_the_host` |
| `tests/test_review_record.py::test_s055_16_a_verdict_other_than_merge_or_refuse_is_refused_by_the_parser` | `tests/test_review_record.py::test_s118_6_each_option_is_required_and_a_verdict_is_merge_or_refuse` |
| `tests/test_review_record.py::test_s075_4_a_refusal_carries_the_findings_line_after_its_marker_keys_in_one_order` | `tests/test_review_record.py::test_s075_4_the_counts_follow_the_verdict_and_the_merge_gate_reads_both` |
| `tests/test_review_record.py::test_s075_4_without_a_report_the_body_ends_at_the_findings_line` | `tests/test_review_record.py::test_s075_4_the_counts_follow_the_verdict_and_the_merge_gate_reads_both` |
| `tests/test_review_record.py::test_s075_4_the_cli_posts_the_findings_line_after_the_refuse_marker` | `tests/test_review_record.py::test_s075_4_the_counts_follow_the_verdict_and_the_merge_gate_reads_both` |
| `tests/test_review_record.py::test_s075_5_a_malformed_findings_value_exits_2_naming_the_form_before_any_read` | `tests/test_review_record.py::test_s075_5_bad_findings_are_refused_before_any_read` |
| `tests/test_review_record.py::test_s075_5_a_negative_count_is_refused_when_built_directly` | struck: `Counts` is built from digits alone, and `Counts` itself still refuses a negative one |
| `tests/test_review_record.py::test_s075_5_a_verdict_the_counts_contradict_exits_2_before_any_read` | `tests/test_review_record.py::test_s075_5_bad_findings_are_refused_before_any_read`, `tests/test_review_record.py::test_s171_2_every_broken_argument_is_in_one_refusal` |
| `tests/test_review_record.py::test_s075_5_the_cli_exits_2_on_bad_findings_before_any_gh_call` | `tests/test_review_record.py::test_s171_2_every_broken_argument_is_in_one_refusal` |
| `tests/test_review_record.py::test_s075_6_without_findings_the_body_is_as_before` | `tests/test_review_record.py::test_s075_4_the_counts_follow_the_verdict_and_the_merge_gate_reads_both` |
| `tests/test_review_record.py::test_s075_6_an_overturned_refusal_records_merge_with_its_findings_line` | `tests/test_review_record.py::test_s075_4_the_counts_follow_the_verdict_and_the_merge_gate_reads_both` |
| `tests/test_review_record.py::test_s075_6_a_parsed_findings_value_is_taken_as_it_is` | struck: the operation takes the option's text alone |
| `tests/test_review_record.py::test_s083_11_the_landing_section_ends_the_body_and_the_marker_stays_first` | `tests/test_review_record.py::test_s075_4_the_counts_follow_the_verdict_and_the_merge_gate_reads_both` |
| `tests/test_review_record.py::test_s083_11_a_classify_that_fails_writes_nothing_and_runs_after_the_head_check` | `tests/test_review_record.py::test_s083_11_a_landing_that_cant_be_read_at_the_head_writes_nothing` |
| `tests/test_review_record.py::test_s083_11_the_cli_posts_the_landing_of_decide_classify_at_the_recorded_head` | `tests/test_review_record.py::test_s083_11_the_landing_is_the_lines_decide_classify_prints` |
| `tests/test_review_record.py::test_s083_11_when_classify_exits_2_review_record_exits_2_and_posts_nothing` | `tests/test_review_record.py::test_s083_11_a_landing_that_cant_be_read_at_the_head_writes_nothing` |
| `tests/test_review_record.py::test_s083_11_a_base_classify_cant_read_exits_2_and_posts_nothing` | `tests/test_review_record.py::test_s083_11_a_base_that_cant_be_read_writes_nothing` |
| `tests/test_review_record.py::test_s118_6_without_writer_the_parser_exits_2_before_any_gh_call` | `tests/test_review_record.py::test_s118_6_each_option_is_required_and_a_verdict_is_merge_or_refuse` |
| `tests/test_review_record.py::test_s118_6_a_writer_that_isnt_a_session_id_exits_2_before_any_gh_call` | `tests/test_review_record.py::test_s118_6_a_writer_that_is_no_session_id_is_refused_before_any_read` |
| `tests/test_review_record.py::test_s118_6_record_refuses_a_malformed_writer_before_any_read` | `tests/test_review_record.py::test_s118_6_a_writer_that_is_no_session_id_is_refused_before_any_read` |
| `tests/test_review_record.py::test_s118_7_a_writer_a_commit_names_exits_2_and_writes_nothing` | `tests/test_review_record.py::test_s118_7_a_writer_a_commit_names_writes_nothing` |
| `tests/test_review_record.py::test_s118_7_a_commits_read_that_fails_writes_nothing` | `tests/test_review_record.py::test_s118_7_commits_that_may_be_cut_or_cant_be_read_write_nothing` |
| `tests/test_review_record.py::test_s118_7_a_list_of_250_commits_may_be_cut_so_nothing_is_written` | `tests/test_review_record.py::test_s118_7_commits_that_may_be_cut_or_cant_be_read_write_nothing` |
| `tests/test_review_record.py::test_s118_7_the_cli_refuses_a_writer_that_pushed_and_posts_nothing` | `tests/test_review_record.py::test_s118_7_a_writer_a_commit_names_writes_nothing`, `tests/test_s171_replay.py::test_s171_31_review_record_writes_the_bytes_the_release_wrote` |
| `tests/test_review_record.py::test_s118_7_the_cli_posts_nothing_when_the_commits_read_fails` | `tests/test_review_record.py::test_s118_7_commits_that_may_be_cut_or_cant_be_read_write_nothing` |
| `tests/test_review_record.py::test_s118_8_the_writer_line_follows_the_findings_line_and_pr_gate_still_reads_the_counts` | `tests/test_review_record.py::test_s075_4_the_counts_follow_the_verdict_and_the_merge_gate_reads_both` |
| `tests/test_review_record.py::test_s118_8_without_findings_the_writer_line_follows_the_marker` | `tests/test_review_record.py::test_s075_4_the_counts_follow_the_verdict_and_the_merge_gate_reads_both` |
| `tests/test_leaks_check.py::test_s081_12_review_record_refuses_a_body_file_before_its_first_write` | `tests/test_review_record.py::test_s081_12_a_leak_in_the_report_is_refused_before_the_pull_request_is_read` |
| `tests/test_leaks_check.py::test_s081_12_review_record_refuses_a_token_in_any_repo` | `tests/test_review_record.py::test_s081_12_a_leak_in_the_report_is_refused_before_the_pull_request_is_read` |
| `tests/test_leaks_check.py::test_s081_12_review_record_with_a_clean_body_file_posts` | `tests/test_review_record.py::test_s081_12_a_leak_in_the_report_is_refused_before_the_pull_request_is_read` |
| `tests/test_s160_writer_guard.py::test_s160_3_review_record_passes_and_the_same_review_by_hand_is_refused` | `tests/test_review_record.py::test_s055_16_the_app_posts_a_comment_review_of_the_head`, `tests/test_s160_writer_guard.py::test_s160_3_a_review_record_by_hand_is_refused` |
| `tests/test_s160_writer_guard.py::test_s160_3_a_hand_pair_in_a_review_report_is_refused_on_review_records_route` | `tests/test_review_record.py::test_s171_2_every_broken_argument_is_in_one_refusal` |
| `tests/test_s160_writer_guard.py::test_s160_3_each_route_passes_its_own_kinds_on_create_and_later_edits` | struck: its `review` row alone, since the operation writes the pairs itself and no guard reads them |

## Lost fixes

None: no commit over `review_record.py` and `review_marks.py` is a fix. Each of the six built a spec's criteria (055, 075, 081, 083, 118 and 160), which the cases above hold.
