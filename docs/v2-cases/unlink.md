# `unlink`

Moved in spec 171's slice 15 (S-171-27), with [`link`](link.md). The relation goes first, then the note that
says the link is gone, then shipmill's records and the label, so a run that fails after the note leaves the
records for the next to find.

One case changed: where GitHub declines to remove the relation and a record of the wait goes, 0.409.0 posted the
note, and this posts none, since the relation still holds the item
(`tests/test_s171_link.py::test_s171_27_a_relation_the_forge_wont_remove_loses_its_records_alone`)

## Cases

| Old test | Held by |
|---|---|
| `tests/test_chains.py::test_s126_8_unlink_reads_a_home_issue_s_private_listed_blocker_through_its_product_token` | `tests/test_s171_link.py::test_s171_27_a_private_blocker_the_host_cant_see_is_found_with_the_products_token` |
| `tests/test_chains.py::test_s126_8_unlink_posts_its_comment_before_a_failed_blocker_token_read` | `tests/test_s171_link.py::test_s171_27_an_unlink_that_fails_anywhere_is_finished_by_a_rerun` |
| `tests/test_chains.py::test_s126_8_unlink_reads_through_no_product_token_outside_a_home_blocked_by` | `tests/test_s171_link.py::test_s171_27_a_component_links_its_own_items_as_the_app` |
| `tests/test_link_pr_waits.py::test_s137_4_unlink_takes_a_pull_request_off_a_pull_requests_wait_and_again_not_linked` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_s160_issue_depends.py::test_s160_23_s126_8_unlink_takes_the_pair_off_and_text_wait_with_it` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_s160_issue_depends.py::test_s160_23_s126_8_unlink_deletes_the_apps_waits_on_comment` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_s160_issue_depends.py::test_s160_23_unlink_never_edits_a_persons_pasted_pair` | `tests/test_s171_link.py::test_s160_23_a_pasted_waits_on_comment_is_no_record` |
| `tests/test_s160_long_threads.py::test_3041_s160_23_chains_unlink_reads_a_long_thread_back` | `tests/test_s171_link.py::test_3041_unlink_reads_a_long_thread_back` |
| `tests/test_s160_pr_depends.py::test_s160_23_unlink_deletes_the_waits_on_comments_and_the_pull_request_holds_nothing` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_s160_pr_depends.py::test_s160_23_unlink_fails_closed_and_a_rerun_finishes_it` | `tests/test_s171_link.py::test_s171_27_an_unlink_that_fails_anywhere_is_finished_by_a_rerun` |
| `tests/test_s160_pr_depends.py::test_s160_23_unlink_of_an_item_the_newest_pair_doesnt_name_is_not_linked` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_shipmill_link.py::test_s041_19_unlink_removes_both_forms_and_again_nothing` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_shipmill_link.py::test_s041_19_unlink_leaves_a_depends_on_line_as_it_is` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_shipmill_link.py::test_s041_19_unlink_of_a_child_and_of_a_pull_request` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_shipmill_link.py::test_s041_19_unlinks_comment_takes_the_hold_up_so_triage_asks_no_link_again` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_shipmill_link.py::test_s041_19_a_refused_relation_with_nothing_to_remove_posts_nothing` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_text_wait.py::test_s126_8_unlink_removes_text_wait_with_the_last_unrecorded_record` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |
| `tests/test_text_wait.py::test_s126_8_unlink_keeps_text_wait_while_an_unrecorded_record_is_left` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[unlink]` |

## Lost fixes

| Fix | Held by |
|---|---|
| #2606: the note goes before the records and the label reads that may fail | `tests/test_s171_link.py::test_s171_27_an_unlink_that_fails_anywhere_is_finished_by_a_rerun` |
| #2604: a home issue's listed blockers are read through their token | `tests/test_s171_link.py::test_s171_27_a_private_blocker_the_host_cant_see_is_found_with_the_products_token` |
| #3041: a record buried in a long thread is found | `tests/test_s171_link.py::test_3041_unlink_reads_a_long_thread_back` |
| #3037: a person's pasted pair is never edited | `tests/test_s171_link.py::test_s160_23_a_pasted_waits_on_comment_is_no_record` |
