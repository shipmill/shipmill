# `project add`

## Cases

| Old test | Held by |
|---|---|
| `tests/test_moves.py::test_s108_1_add_posts_the_relay_then_labels_the_issue_project` | `tests/test_project_moves.py::test_s108_2_a_move_posts_its_relay_and_moves_its_label` |
| `tests/test_moves.py::test_a_label_the_repo_lacks_is_created_before_the_one_relay` | `tests/test_project_moves.py::test_1828_a_label_the_repo_lacks_is_made_before_the_one_relay` |
| `tests/test_moves.py::test_s108_11_a_by_that_isnt_the_maintainer_is_refused` | `tests/test_relay_commands.py::test_s171_2_only_a_maintainers_words_on_one_line_are_recorded` |
| `tests/test_moves.py::test_s108_12_dry_run_prints_every_step_and_writes_nothing` | `tests/test_relay_commands.py::test_s171_4_a_dry_run_shows_the_comment_and_writes_nothing` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1828, a label the repo lacks stopped the move after its relay | `tests/test_project_moves.py::test_1828_a_label_the_repo_lacks_is_made_before_the_one_relay`, `tests/test_project_moves.py::test_1828_a_label_that_cant_be_made_posts_no_relay_unless_a_concurrent_run_made_it` |
| #1947, the comments were read twice | `tests/test_relay_commands.py::test_1947_a_run_reads_the_comments_once_and_nothing_after_its_first_write` |
| #2936, the writes that landed before a failure left the cache as it was | `tests/test_relay_commands.py::test_s171_5_the_caches_row_shows_the_writes_that_landed` |
