# `pool take`

Moved in spec 171's slice 22 (S-171-37): the operation is `ops/pool_take.py`, which links by `ops/link.py`. The object is
flat, with `item`, `zone`, `zone_level` and `resumed`. The links or the close go first, then the record's event, the
comments and the label, and the record's body last: while the body lists a proposal whose event says it is taken, the
same command run again makes the steps that are left (S-171-3). See `pool_review.md` for what the three commands share

## Cases

| Old test | Held by |
|---|---|
| `tests/test_pool.py::test_s145_8_focus_no_goal_and_idle_goal_are_the_maintainers_moves` | `tests/test_pool.py::test_s145_8_focus_no_goal_and_idle_goal_are_the_maintainers_moves` |
| `tests/test_pool.py::test_s145_9_at_act_it_closes_with_the_duplicate_verdict` | `tests/test_pool.py::test_s145_9_at_act_it_closes_with_the_duplicate_verdict` |
| `tests/test_pool.py::test_s145_9_at_notify_and_at_ask_it_closes_with_the_decided_comment_and_label` | `tests/test_pool.py::test_s145_9_at_notify_and_at_ask_it_closes_with_the_decided_comment_and_label` |
| `tests/test_pool.py::test_s145_9_at_never_it_refuses_level_proposes` | `tests/test_pool.py::test_s145_9_at_never_it_refuses_level_proposes` |
| `tests/test_pool.py::test_s145_9_a_cluster_take_refuses_level_proposes_under_propose` | `tests/test_pool.py::test_s145_9_a_cluster_take_refuses_level_proposes_under_propose` |
| `tests/test_pool.py::test_s145_10_take_refuses_unknown_stale_and_declined_with_nothing_written` | `tests/test_pool.py::test_s145_10_take_refuses_unknown_stale_and_declined_with_nothing_written` |
| `tests/test_pool.py::test_s145_10_take_refuses_a_cluster_whose_links_are_there_already` | `tests/test_pool.py::test_s145_10_take_refuses_a_cluster_whose_links_are_there_already` |
| `tests/test_pool.py::test_s145_10_take_refuses_another_repositorys_item` | `tests/test_pool.py::test_s145_10_take_refuses_another_repositorys_item` |
| `tests/test_pool.py::test_s145_10_a_refused_link_is_link_refused_and_a_failed_write_is_failed` | `tests/test_pool.py::test_s145_10_a_refused_link_is_link_refused_and_a_failed_write_is_failed` |
| `tests/test_pool.py::test_s145_10_a_cycle_that_appeared_since_the_proposal_is_refused_before_any_link` | `tests/test_pool.py::test_s145_10_a_cycle_that_appeared_since_the_proposal_is_refused_before_any_link` |
| `tests/test_pool.py::test_s145_10_a_write_that_fails_after_others_landed_names_them` | `tests/test_pool.py::test_s145_10_a_write_that_fails_after_others_landed_names_them` |
| `tests/test_pool.py::test_s145_12_a_duplicate_the_app_closed_that_was_reopened_is_declined_until_it_changes` | `tests/test_pool.py::test_s145_12_a_duplicate_the_app_closed_that_was_reopened_is_declined_until_it_changes` |
| `tests/test_pool.py::test_s145_12_a_link_the_app_wrote_that_is_gone_declines_the_cluster` | `tests/test_pool.py::test_s145_12_a_link_the_app_wrote_that_is_gone_declines_the_cluster` |
| `tests/test_pool.py::test_s145_9_the_cited_line_is_quoted_in_a_code_span_so_it_mentions_no_one` | `tests/test_pool.py::test_s145_9_the_cited_line_is_quoted_in_a_code_span_so_it_mentions_no_one` |
| `tests/test_pool.py::test_s145_9_a_failure_after_the_close_finds_the_take_already_recorded` | `tests/test_pool.py::test_s145_9_a_failure_after_the_close_finds_the_take_already_recorded` |
| `tests/test_pool.py::test_s145_9_a_decided_comment_on_an_item_naming_a_cve_is_refused_before_any_write` | `tests/test_pool.py::test_s145_9_a_decided_comment_on_an_item_naming_a_cve_is_refused_before_any_write` |
| `tests/test_pool.py::test_s145_9_a_cluster_take_follows_the_implementation_zones_level` | `tests/test_pool.py::test_s145_9_a_cluster_take_follows_the_implementation_zones_level` |
| `tests/test_pool_held.py::test_s165_10_at_act_it_closes_as_not_planned_with_a_comment_naming_the_proposal` | `tests/test_pool_held.py::test_s165_10_at_act_it_closes_as_not_planned_with_a_comment_naming_the_proposal` |
| `tests/test_pool_held.py::test_s165_10_at_notify_and_at_ask_it_adds_the_decided_comment_and_label` | `tests/test_pool_held.py::test_s165_10_at_notify_and_at_ask_it_adds_the_decided_comment_and_label` |
| `tests/test_pool_held.py::test_s165_10_at_never_it_writes_nothing` | `tests/test_pool_held.py::test_s165_10_at_never_it_writes_nothing` |
| `tests/test_pool_held.py::test_s165_10_after_a_reopen_the_next_run_records_it_declined_undone_and_it_still_reads_held` | `tests/test_pool_held.py::test_s165_10_after_a_reopen_the_next_run_records_it_declined_undone_and_it_still_reads_held` |
| `tests/test_pool_held.py::test_s165_10_take_refuses_one_a_maintainers_plus_one_accepted_since` | `tests/test_pool_held.py::test_s165_10_take_refuses_one_a_maintainers_plus_one_accepted_since` |

## Lost fixes

| Fix | Held by |
|---|---|
| #2806, D-104, a decided comment on an item that names a CVE | `tests/test_pool.py::test_s145_9_a_decided_comment_on_an_item_naming_a_cve_is_refused_before_any_write` |
| #2986, the duplicate's verdict in prose alone | `tests/test_pool.py::test_s145_9_at_act_it_closes_with_the_duplicate_verdict` |
| #3094, #3112, a link that didn't say whose text is shipmill's own | `tests/test_s171_link.py::test_3117_only_the_apps_own_login_makes_a_text_shipmills` |
| #3324, an issue an open pull request closes taken as held | `tests/test_pool_held.py::test_s165_9_one_an_open_pull_request_closes_is_not_held_and_its_take_refuses` |
| #2776, a duplicate closed after its two issues were linked | `tests/test_s171_pool.py::test_2776_a_duplicate_linked_since_it_was_proposed_is_not_closed` |
| Found now: a take that failed after its first write could not be run again | `tests/test_s171_pool.py::test_s171_3_a_take_that_broke_at_any_write_is_finished_by_the_same_command` |
| Found now: a review between the two would have recorded the App's own close as taken by hand | `tests/test_s171_pool.py::test_s171_3_a_review_between_keeps_an_unfinished_take_open_and_writes_no_by_hand_line` |
