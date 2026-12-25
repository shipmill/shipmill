# `pool propose cluster`

Moved in spec 171's slice 22 (S-171-37): the operation is `ops/pool_propose_cluster.py`. The object is flat. See
`pool_review.md` for what the three commands share

## Cases

| Old test | Held by |
|---|---|
| `tests/test_pool.py::test_s145_4_the_hand_moves_cluster_is_recorded_then_taken_as_the_three_links` | `tests/test_pool.py::test_s145_4_the_hand_moves_cluster_is_recorded_then_taken_as_the_three_links` |
| `tests/test_pool.py::test_s145_5_each_rule_refuses_with_nothing_written` | `tests/test_pool.py::test_s145_5_each_rule_refuses_with_nothing_written` |
| `tests/test_pool.py::test_s145_5_a_declined_cluster_is_refused` | `tests/test_pool.py::test_s145_5_a_declined_cluster_is_refused` |
| `tests/test_pool.py::test_s145_5_a_declined_cluster_is_refused_with_every_other_failing_rule` | `tests/test_pool.py::test_s145_5_a_declined_cluster_is_refused_with_every_other_failing_rule` |
| `tests/test_pool.py::test_s145_5_every_failing_rule_is_in_one_refusal` | `tests/test_pool.py::test_s145_5_every_failing_rule_is_in_one_refusal` |
| `tests/test_pool.py::test_s145_5_through_the_cli_a_refusal_exits_2_with_its_json` | `tests/test_s171_pool.py::test_s171_37_the_commands_write_what_the_release_wrote` |
| `tests/test_pool.py::test_s145_13_a_judged_cluster_at_the_cap_lapses_the_lowest_ranked_kept_one_with_an_event` | `tests/test_pool.py::test_s145_13_a_judged_cluster_at_the_cap_lapses_the_lowest_ranked_kept_one_with_an_event` |
| `tests/test_pool.py::test_s145_5_the_case_is_quoted_so_no_written_text_mentions_anyone` | `tests/test_pool.py::test_s145_5_the_case_is_quoted_so_no_written_text_mentions_anyone` |
| `tests/test_pool.py::test_s145_5_a_case_with_a_carriage_return_is_refused_with_nothing_written` | `tests/test_pool.py::test_s145_5_a_case_with_a_carriage_return_is_refused_with_nothing_written` |
| `tests/test_s160_pool_markers.py::test_s160_3_pool_propose_edits_the_run_comment_through_the_guard` | `tests/test_s171_pool.py::test_s171_37_the_commands_write_what_the_release_wrote` |

## Lost fixes

| Fix | Held by |
|---|---|
| #2775, a case's line break that splits the record's line | `tests/test_pool.py::test_s145_5_a_case_with_a_carriage_return_is_refused_with_nothing_written` |
| #2759, a decline left out of a refusal that names other rules | `tests/test_pool.py::test_s145_5_a_declined_cluster_is_refused_with_every_other_failing_rule` |
