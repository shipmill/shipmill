# `wait`

Moved in spec 171's slice 15 (S-171-28). `src/shipmill/wait.py` is gone, and `--linked` with it

One case changed: in a repo with no `[agents]`, 0.410.0 linked two issues with plain gh and then refused the
comment, so it never recorded a wait there. This refuses before any call
(`tests/test_s171_link.py::test_s171_27_a_wait_no_identity_allows_is_refused_before_it_links`). As the release never
wrote the comment there, `wait` takes no `--as-host`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_3110_cli_bot_login.py::test_3110_wait_passes_the_bot_login_read_with_its_own_environment` | `tests/test_s171_link.py::test_3117_only_the_apps_own_login_makes_a_text_shipmills` |
| `tests/test_progress_wait.py::test_s147_4_an_issue_waits_on_an_issue_link_then_hold` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[wait]` |
| `tests/test_progress_wait.py::test_3037_wait_linked_posts_the_hold_alone_for_chains_link` | struck: `--linked` is gone: `link` posts its record itself, through the same text |
| `tests/test_progress_wait.py::test_s147_5_a_pull_request_links_by_its_line_and_an_issue_on_a_pull_request_by_none` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[wait]` |
| `tests/test_progress_wait.py::test_s147_6_the_marker_names_the_item_as_github_spells_it` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[wait]` |
| `tests/test_progress_wait.py::test_s147_7_each_rule_refuses_before_any_write` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[wait]` |
| `tests/test_progress_wait.py::test_s147_7_a_cycle_chains_py_finds_refuses_before_the_hold` | `tests/test_s171_link.py::test_s171_27_a_cycle_through_a_relation_and_a_record_is_refused_before_any_write` |
| `tests/test_progress_wait.py::test_s147_7_another_repos_item_in_a_component_refuses_cross_repo` | `tests/test_s171_link.py::test_s171_27_a_link_the_product_doesnt_allow_is_refused_before_any_read` |
| `tests/test_progress_wait.py::test_s147_7_a_leak_in_why_refuses_before_the_link_and_the_hold` | `tests/test_s171_link.py::test_s147_7_a_why_no_text_may_hold_is_refused_before_the_link` |
| `tests/test_progress_wait.py::test_s147_7_a_subject_that_cant_be_read_still_reports_the_arguments_refusals` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[wait]` |
| `tests/test_progress_wait.py::test_s147_8_run_twice_it_reads_already_linked_and_posts_a_second_hold` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[wait]` |
| `tests/test_progress_wait.py::test_s147_13_a_pull_request_waiting_its_turn_writes_no_link` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[wait]` |
| `tests/test_progress_wait.py::test_s147_13_turn_misused_refuses_bad_arguments_before_any_write` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[wait]` |
| `tests/test_s158_write_through.py::test_s158_33_a_wait_shows_its_hold_and_link_on_the_next_read` | `tests/test_s171_link.py::test_s158_33_the_cache_shows_the_link_on_the_next_read` |
| `tests/test_s160_issue_depends.py::test_s160_23_shipmill_waits_own_link_posts_no_second_comment` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[wait_refused]` |
| `tests/test_s160_issue_depends.py::test_3037_f5_shipmill_waits_link_writes_no_pair_beside_its_comment` | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[wait_refused]` |
| `tests/test_s158_settle.py::test_s158_23_no_operation_deletes_a_row_itself[wait]` | struck: `tests/test_v2_imports.py` lets no operation import the store |

## Lost fixes

| Fix | Held by |
|---|---|
| #3110: the hold is posted knowing the App's login, read with its own environment | `tests/test_s171_link.py::test_3117_only_the_apps_own_login_makes_a_text_shipmills` |
| #3037: `wait`'s link writes no second record beside its hold | `tests/test_s171_replay.py::test_s171_8_a_command_writes_what_the_release_wrote[wait_refused]` |
| #2783's review: a leak in `--why` is refused before the link is made | `tests/test_s171_link.py::test_s147_7_a_why_no_text_may_hold_is_refused_before_the_link` |
| Found now (spec 171, section 7): the hold's comment failed after the link, and the link went unnamed | `tests/test_s171_link.py::test_s171_28_a_wait_whose_comment_fails_names_its_link_and_a_rerun_posts_it` |
