# `script chains path`

Moved in spec 171's slice 9 (S-171-21). Its walk is [`show`](script_chains_show.md)'s, whose page lists the reader's cases and fixes. The JSON is one
object with `ok`, `command`, `milestone`, `rows` and `notes`; a milestone with nothing open has no rows there,
and its text line stays

## Cases

| Old test | Held by |
|---|---|
| `tests/test_chain_views.py::test_s086_6_path_lists_the_milestone_and_what_it_waits_on_once_decision_and_maintainer_first` | `tests/test_chain_views.py::test_s086_6_path_lists_the_milestone_and_what_it_waits_on_once_decision_and_maintainer_first` |
| `tests/test_chain_views.py::test_s086_6_an_unknown_milestone_exits_2_naming_it` | `tests/test_chain_views.py::test_s086_6_an_unknown_milestone_exits_2_naming_it` |
| `tests/test_chain_views.py::test_s086_6_a_milestone_with_nothing_open_says_so_and_exits_0` | `tests/test_chain_views.py::test_s086_6_a_milestone_with_nothing_open_says_so_and_exits_0` |
| `tests/test_chain_views.py::test_s086_6_path_pages_the_milestones_and_the_milestones_issues` | `tests/test_chain_views.py::test_s086_6_path_pages_the_milestones_and_the_milestones_issues` |
| `tests/test_chain_views.py::test_s086_6_the_views_refuse_their_misuse_with_exit_2` | `tests/test_chain_views.py::test_s086_6_the_views_refuse_their_misuse_with_exit_2` |
| `tests/test_chain_views.py::test_s086_7_the_views_make_only_reads_through_gh` | `tests/test_chain_views.py::test_s086_7_the_views_make_only_reads_through_gh` |

## Lost fixes

| Fix | Held by |
|---|---|
| #1575, a milestone's path to release (S-086-6) | `tests/test_chain_views.py::test_s086_6_path_lists_the_milestone_and_what_it_waits_on_once_decision_and_maintainer_first` |
